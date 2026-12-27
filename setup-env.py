"""Safe, idempotent local environment setup helper for College Workspace ERP.

- Generates cryptographically secure SECRET_KEY, JWT_SECRET_KEY, and CERTIFICATE_API_KEY
  ONLY if missing/empty.
- Never overwrites existing valid keys.
- Ensures Event Manager and Certificate Automation share matching JWT_SECRET_KEY
  and CERTIFICATE_API_KEY.
- Never prints actual secret values.
"""

from pathlib import Path
import secrets

ROOT = Path(__file__).resolve().parent
ROOT_ENV = ROOT / ".env"
EM_ENV = ROOT / "Event_management" / ".env"
CA_ENV = ROOT / "certificate-automation" / ".env"


def read_env_map(path: Path) -> tuple[list[str], dict[str, str]]:
    if not path.is_file():
        return [], {}
    lines = path.read_text(encoding="utf-8").splitlines()
    mapping = {}
    for line in lines:
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k, v = s.split("=", 1)
            mapping[k.strip()] = v.strip()
    return lines, mapping


def upsert_env(path: Path, updates: dict[str, str]) -> list[str]:
    lines, existing = read_env_map(path)
    changed = []
    new_lines = []
    seen = set()

    for line in lines:
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k = s.split("=", 1)[0].strip()
            if k in updates:
                seen.add(k)
                if not existing.get(k):
                    new_lines.append(f"{k}={updates[k]}")
                    changed.append(k)
                    continue
        new_lines.append(line)

    additions = [f"{k}={v}" for k, v in updates.items() if k not in seen and k not in existing]
    if additions:
        if new_lines and new_lines[-1].strip():
            new_lines.append("")
        new_lines.append("# Added by setup-env.py (DO NOT COMMIT)")
        new_lines.extend(additions)
        changed.extend(k for k in updates if k not in seen and k not in existing)

    if changed or not path.exists():
        path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    return changed


def main() -> None:
    _, root_kv = read_env_map(ROOT_ENV)
    _, em_kv = read_env_map(EM_ENV)
    _, ca_kv = read_env_map(CA_ENV)

    # Reuse any existing valid key first (never overwrite valid secrets!)
    secret_key = root_kv.get("SECRET_KEY") or em_kv.get("SECRET_KEY") or secrets.token_hex(32)
    jwt_secret = (
        root_kv.get("JWT_SECRET_KEY")
        or em_kv.get("JWT_SECRET_KEY")
        or ca_kv.get("JWT_SECRET_KEY")
        or secrets.token_hex(32)
    )
    cert_api_key = (
        root_kv.get("CERTIFICATE_API_KEY")
        or em_kv.get("CERTIFICATE_API_KEY")
        or ca_kv.get("CERTIFICATE_API_KEY")
        or secrets.token_hex(24)
    )

    root_defaults = {
        "SECRET_KEY": secret_key,
        "JWT_SECRET_KEY": jwt_secret,
        "CERTIFICATE_API_KEY": cert_api_key,
        "CORS_ORIGINS": "http://localhost:8080,http://127.0.0.1:8080",
        "AUTH_COOKIE_SECURE": "false",
        "AUTH_COOKIE_SAMESITE": "Lax",
        "AUTH_COOKIE_NAME": "college_erp_token",
        "JWT_EXPIRES_HOURS": "12",
        "DATABASE_URL": "sqlite:///event_manager.db",
        "MAX_UPLOAD_MB": "32",
        "MAX_SIGNATURE_MB": "2",
        "SMTP_HOST": "smtp.gmail.com",
        "SMTP_PORT": "465",
        "SMTP_TIMEOUT": "30",
        "PORTAL_PORT": "8080",
    }
    em_defaults = {
        "SECRET_KEY": secret_key,
        "JWT_SECRET_KEY": jwt_secret,
        "CERTIFICATE_API_KEY": cert_api_key,
    }
    ca_defaults = {
        "JWT_SECRET_KEY": jwt_secret,
        "CERTIFICATE_API_KEY": cert_api_key,
        "AUTH_REQUIRED": "true",
    }

    for label, path, defaults in (
        ("root .env", ROOT_ENV, root_defaults),
        ("Event_management/.env", EM_ENV, em_defaults),
        ("certificate-automation/.env", CA_ENV, ca_defaults),
    ):
        updated = upsert_env(path, defaults)
        if updated:
            print(f"Updated {label} with missing keys: {', '.join(updated)} (values hidden)")
        else:
            print(f"{label}: all required keys already set — no changes made.")


if __name__ == "__main__":
    main()
