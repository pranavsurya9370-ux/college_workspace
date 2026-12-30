"""Sign in through the same Keycloak realm as Department Workspace."""
import os
import secrets
from datetime import timedelta

from authlib.integrations.flask_client import OAuth
from flask import redirect, request, session
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.user import User
from app.routes.auth import _auth_response
from app.services.auth_service import create_access_token
from app.services.validation import is_valid_email

ISSUER = "https://login.xplain.in/realms/department"
CALLBACK = "https://event.xplain.in/api/auth/workspace/callback"
CLIENT = "department-events"


class WorkspaceIdentity(db.Model):
    __tablename__ = "workspace_identities"
    subject = db.Column(db.String(255), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"),
                        unique=True, nullable=False)


def resolve_user(claims):
    sub = claims.get("sub")
    email = claims.get("email")
    if (claims.get("email_verified") is not True or not isinstance(sub, str)
            or not sub.strip() or len(sub) > 255 or not isinstance(email, str)):
        return None
    email = email.strip().lower()
    if len(email) > 150 or not is_valid_email(email):
        return None
    link = db.session.get(WorkspaceIdentity, sub)
    if link:
        user = db.session.get(User, link.user_id)
        return user if user and user.is_active and user.email.lower() == email else None

    user = User.query.filter(db.func.lower(User.email) == email).one_or_none()
    if user:
        if not user.is_active or WorkspaceIdentity.query.filter_by(user_id=user.id).first():
            return None
    else:
        name = str(claims.get("name") or "").strip() or email.split("@")[0]
        user = User(full_name=name[:150], email=email, role="student")
        user.set_password(secrets.token_urlsafe(48))
        db.session.add(user)
        db.session.flush()
    db.session.add(WorkspaceIdentity(subject=sub, user_id=user.id))
    db.session.commit()
    return user


def configure_workspace(app):
    enabled = os.getenv("WORKSPACE_SSO", "").strip().lower() == "true"
    app.config["WORKSPACE_SSO"] = enabled
    if not enabled:
        return
    app.config.update(SESSION_COOKIE_NAME="__Host-event_oidc", SESSION_COOKIE_SECURE=True,
                      SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                      PERMANENT_SESSION_LIFETIME=timedelta(minutes=10),
                      AUTH_COOKIE_SECURE=True)
    provider = OAuth(app).register(
        name="workspace", client_id=CLIENT,
        server_metadata_url=ISSUER + "/.well-known/openid-configuration",
        client_kwargs={"scope": "openid profile email", "code_challenge_method": "S256",
                       "token_endpoint_auth_method": "none", "default_timeout": 10},
    )

    def failure():
        session.clear()
        return redirect("/login?workspace_error=1", code=303)

    @app.get("/api/auth/workspace")
    def workspace_login():
        session.clear()
        try:
            return provider.authorize_redirect(CALLBACK)
        except Exception as exc:
            app.logger.warning("Workspace login unavailable (%s)", type(exc).__name__)
            return failure()

    @app.get("/api/auth/workspace/callback")
    def workspace_callback():
        if not request.args.get("state") or not request.args.get("code"):
            return failure()
        try:
            token = provider.authorize_access_token(
                claims_options={"iss": {"essential": True, "value": ISSUER},
                                "aud": {"essential": True, "value": CLIENT}})
            claims = token["userinfo"] if token.get("id_token") else {}
        except Exception as exc:
            app.logger.warning("Workspace login rejected (%s)", type(exc).__name__)
            return failure()
        session.clear()
        try:
            user = resolve_user(claims)
        except IntegrityError:
            db.session.rollback()
            return failure()
        if not user:
            return failure()
        path = "/admin/dashboard" if user.role in ("admin", "coordinator") else "/events"
        response = _auth_response({}, create_access_token(user))
        response.status_code = 303
        response.headers["Location"] = path + "#workspace-session"
        response.set_data(b"")
        return response

    @app.after_request
    def protect_workspace_redirect(response):
        if request.path.startswith("/api/auth/workspace"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["Referrer-Policy"] = "no-referrer"
        return response
