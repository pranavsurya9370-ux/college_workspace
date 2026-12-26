from flask import Blueprint, request, jsonify, g
from app.extensions import db
from app.models.user import User
from app.services.validation import is_valid_email, clean_str
from app.utils.decorators import roles_required

users_bp = Blueprint("users", __name__, url_prefix="/api/users")

VALID_ROLES = {"admin", "coordinator", "student"}


@users_bp.get("")
@roles_required("admin")
def list_users():
    query = User.query

    role = (request.args.get("role") or "").strip().lower()
    if role in VALID_ROLES:
        query = query.filter(User.role == role)

    search = (request.args.get("search") or "").strip()
    if search:
        like = f"%{search}%"
        query = query.filter(
            db.or_(
                User.full_name.ilike(like),
                User.email.ilike(like),
                User.prn.ilike(like),
                User.department.ilike(like),
            )
        )

    users = query.order_by(User.created_at.desc(), User.id.desc()).all()
    return jsonify({
        "users": [u.to_dict() for u in users],
        "total": len(users),
        "counts": {
            "admin": User.query.filter_by(role="admin").count(),
            "coordinator": User.query.filter_by(role="coordinator").count(),
            "student": User.query.filter_by(role="student").count(),
            "active": User.query.filter_by(is_active=True).count(),
        },
    })


@users_bp.post("")
@roles_required("admin")
def create_user():
    data = request.get_json(silent=True) or {}
    full_name = clean_str(data.get("full_name"), 150)
    email = clean_str(data.get("email"), 150).lower()
    password = str(data.get("password") or "")
    role = clean_str(data.get("role") or "student", 30).lower()
    prn = clean_str(data.get("prn"), 60).upper()
    department = clean_str(data.get("department"), 120)
    academic_year = clean_str(data.get("academic_year"), 60)
    contact_number = clean_str(data.get("contact_number"), 30)

    errors = {}
    if not full_name:
        errors["full_name"] = "Full name is required."
    if not is_valid_email(email):
        errors["email"] = "A valid email address is required."
    elif User.query.filter_by(email=email).first():
        errors["email"] = "An account with this email already exists."
    min_len = 8 if role == "admin" else 6
    if len(password) < min_len:
        errors["password"] = f"Password must be at least {min_len} characters."
    if role not in VALID_ROLES:
        errors["role"] = "Role must be admin, coordinator, or student."
    if errors:
        return jsonify({"error": "Validation failed.", "fields": errors}), 400

    user = User(
        full_name=full_name,
        email=email,
        role=role,
        prn=prn or None,
        department=department or None,
        academic_year=academic_year or None,
        contact_number=contact_number or None,
        is_active=True,
    )
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return jsonify({"user": user.to_dict(), "message": "User account created."}), 201


@users_bp.patch("/<int:user_id>/role")
@roles_required("admin")
def update_user_role(user_id: int):
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"error": "User not found."}), 404

    data = request.get_json(silent=True) or {}
    new_role = clean_str(data.get("role"), 30).lower()
    if new_role not in VALID_ROLES:
        return jsonify({"error": "Invalid role."}), 400

    if user.id == g.current_user.id and new_role != "admin":
        return jsonify({"error": "You cannot remove your own Administrator role."}), 400

    if user.role == "admin" and new_role != "admin":
        if User.query.filter_by(role="admin", is_active=True).count() <= 1:
            return jsonify({"error": "At least one active administrator account is required."}), 400

    user.role = new_role
    db.session.commit()
    return jsonify({"user": user.to_dict(), "message": f"Role updated to {new_role}."})


@users_bp.patch("/<int:user_id>/status")
@roles_required("admin")
def update_user_status(user_id: int):
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"error": "User not found."}), 404

    data = request.get_json(silent=True) or {}
    if "is_active" not in data:
        return jsonify({"error": "is_active boolean is required."}), 400
    is_active = bool(data.get("is_active"))

    if user.id == g.current_user.id and not is_active:
        return jsonify({"error": "You cannot deactivate your own account."}), 400

    if user.role == "admin" and not is_active:
        if User.query.filter_by(role="admin", is_active=True).count() <= 1:
            return jsonify({"error": "Cannot deactivate the last active administrator."}), 400

    user.is_active = is_active
    db.session.commit()
    return jsonify({
        "user": user.to_dict(),
        "message": "Account activated." if is_active else "Account deactivated.",
    })
