from pathlib import Path
from flask import Flask, jsonify, send_from_directory
from flask_cors import CORS
from sqlalchemy import text
from config import Config
from app.extensions import db
from app.utils.errors import register_error_handlers


def _validate_runtime_secrets(app: Flask) -> None:
    """Fail closed at startup in production when required runtime secrets are missing."""
    if app.config.get("TESTING"):
        return
    if not app.config.get("ENFORCE_RUNTIME_SECRETS", False):
        return

    missing = []
    too_short = []
    for key in ("SECRET_KEY", "JWT_SECRET_KEY", "CERTIFICATE_API_KEY"):
        val = str(app.config.get(key) or "").strip()
        if not val:
            missing.append(key)
        elif len(val) < 16:
            too_short.append(key)

    if missing or too_short:
        parts = []
        if missing:
            parts.append(f"Missing required runtime secret(s): {', '.join(missing)}")
        if too_short:
            parts.append(f"Secret(s) must be at least 16 characters: {', '.join(too_short)}")
        raise RuntimeError(
            "Event Manager refused to start due to insecure runtime configuration. "
            + "; ".join(parts)
            + ". Set these as Runtime Environment Variables in Coolify or your root .env."
        )


def create_app(config_class=Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_class)
    _validate_runtime_secrets(app)

    db.init_app(app)
    CORS(
        app,
        resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}},
        supports_credentials=True,
    )

    # Register blueprints
    from app.routes import (
        auth_bp,
        events_bp,
        registrations_bp,
        participants_bp,
        coordinators_bp,
        dashboard_bp,
        reports_bp,
        certificate_bp,
        settings_bp,
        users_bp,
        feedback_bp,
        payments_bp,
    )

    from app.workspace import configure_workspace
    configure_workspace(app)
    app.register_blueprint(auth_bp)
    app.register_blueprint(events_bp)
    app.register_blueprint(registrations_bp)
    app.register_blueprint(participants_bp)
    app.register_blueprint(coordinators_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(certificate_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(users_bp)
    app.register_blueprint(feedback_bp)
    app.register_blueprint(payments_bp)

    register_error_handlers(app)

    @app.get("/api/health")
    def health():
        try:
            db.session.execute(text("SELECT 1"))
            return jsonify({"status": "ok", "service": "event-manager-api", "database": "ok"}), 200
        except Exception:
            app.logger.exception("Health check database probe failed")
            return jsonify({"status": "error", "service": "event-manager-api", "database": "unavailable"}), 503

    # Serve built React frontend from the same origin when frontend/dist exists
    frontend_dist = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
    if frontend_dist.is_dir():
        dist_str = str(frontend_dist)

        @app.get("/", defaults={"path": ""})
        @app.get("/<path:path>")
        def serve_spa(path: str):
            if path.startswith("api/"):
                return jsonify({"error": "API endpoint not found."}), 404
            candidate = frontend_dist / path
            if path and candidate.is_file():
                return send_from_directory(dist_str, path)
            return send_from_directory(dist_str, "index.html")

    with app.app_context():
        # Ensure tables exist (safe & idempotent; SQLite and PostgreSQL compatible)
        from app import models  # noqa: F401
        db.create_all()

    return app
