import time
from urllib.parse import urlsplit, parse_qs

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app import create_app
from app.extensions import db
from app.models.user import User
from app.workspace import CLIENT, CALLBACK, ISSUER
from config import TestConfig

START = "/api/auth/workspace"
END = START + "/callback"
ERROR = "/login?workspace_error=1"


@pytest.fixture
def flow(monkeypatch):
    monkeypatch.setenv("WORKSPACE_SSO", "true")
    app = create_app(TestConfig)
    provider = app.extensions["authlib.integrations.flask_client"].workspace
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    public.update(kid="test", use="sig", alg="RS256")
    metadata = dict(issuer=ISSUER, authorization_endpoint=ISSUER + "/auth",
                    token_endpoint=ISSUER + "/token", jwks={"keys": [public]},
                    id_token_signing_alg_values_supported=["RS256"])
    monkeypatch.setattr(provider, "load_server_metadata", lambda: metadata)
    monkeypatch.setattr(provider, "fetch_jwk_set", lambda **kw: metadata["jwks"])
    client = app.test_client()

    def start(**updates):
        r = client.get(START)
        assert r.status_code == 302
        query = parse_qs(urlsplit(r.location).query)
        assert query["redirect_uri"] == [CALLBACK]
        assert query["code_challenge_method"] == ["S256"]
        now = int(time.time())
        claims = dict(iss=ISSUER, sub="person", aud=CLIENT, exp=now+120, iat=now,
                      email="Student@example.org", email_verified=True,
                      nonce=query["nonce"][0], role="admin")
        claims.update(updates)

        def exchange(**kwargs):
            assert kwargs["code_verifier"]
            return {"access_token": "test", "id_token": jwt.encode(
                claims, key, algorithm="RS256", headers={"kid": "test"})}

        monkeypatch.setattr(provider, "fetch_access_token", exchange)
        return END + "?code=code&state=" + query["state"][0]

    with app.app_context():
        yield client, start
        db.session.remove()
        db.drop_all()


def test_student_and_replay(flow):
    client, start = flow
    url = start()
    result = client.get(url)
    assert result.location == "/events#workspace-session"
    assert "HttpOnly" in result.headers["Set-Cookie"]
    assert "Secure" in result.headers["Set-Cookie"]
    assert client.get("/api/auth/me").json["user"]["role"] == "student"
    assert client.get(url).location == ERROR
    assert client.get(start()).location == result.location
    assert User.query.count() == 1
    assert client.get(start(sub="other")).location == ERROR
    assert client.get(start(email="other@example.org")).location == ERROR


@pytest.mark.parametrize("role", ["admin", "coordinator", "student"])
def test_existing(flow, role):
    client, start = flow
    user = User(email="student@example.org", full_name="User", role=role, password_hash="unused")
    db.session.add(user)
    db.session.commit()
    r = client.get(start())
    assert r.location.startswith("/events" if role == "student" else "/admin/dashboard")
    assert client.get("/api/auth/me").json["user"]["role"] == role
    user.is_active = False
    db.session.commit()
    assert client.get(start()).location == ERROR


@pytest.mark.parametrize("bad", [dict(email_verified=False), dict(nonce="wrong"),
    dict(iss="https://other.example"), dict(aud="wrong"), dict(exp=1), dict(email="")])
def test_invalid(flow, bad):
    client, start = flow
    assert client.get(start(**bad)).location == ERROR
    assert User.query.count() == 0
    assert client.get("/api/auth/me").status_code == 401
