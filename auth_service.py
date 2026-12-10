"""Admin authentication, session verification, and settings helpers."""

from __future__ import annotations

from datetime import timedelta
import secrets
from functools import wraps
from typing import Callable

from flask import abort, current_app, flash, g, redirect, request, session, url_for

from models import Admin, AdminSession, SiteSettings, db, utcnow
from models.private_link import ensure_utc
from services.activity_service import log_activity

ADMIN_SESSION_ID_KEY = "admin_user_id"
ADMIN_SESSION_VER_KEY = "admin_session_version"
ADMIN_SESSION_TOKEN_KEY = "admin_sid"


def get_site_settings() -> SiteSettings:
    """Fetch or initialize the singleton SiteSettings record."""
    settings = SiteSettings.query.first()
    if settings is None:
        settings = SiteSettings(
            website_name=current_app.config.get("SITE_NAME", "Shree Yoga Class"),
            contact_number=current_app.config.get("CONTACT_PHONE", "7977239767"),
            logo_path="images/logo.png",
            default_expiry_days=current_app.config.get("DEFAULT_LINK_EXPIRY_DAYS", 7),
            default_one_time=True,
            completion_percentage=current_app.config.get(
                "DEFAULT_COMPLETION_PERCENTAGE", 90
            ),
        )
        db.session.add(settings)
        db.session.commit()
    return settings


def ensure_bootstrap_admin() -> Admin:
    """Ensure the single instructor/admin account exists using environment config."""
    admin = Admin.query.first()
    if admin is not None:
        if (admin.qualification or "").strip() == "Yoga Instructor & Power Yoga Instructor":
            admin.qualification = current_app.config.get(
                "INSTRUCTOR_QUALIFICATION",
                "Yoga Instructor, Power Yoga Instructor & Face Yoga Instructor",
            )
            db.session.commit()
        return admin

    username = current_app.config.get("ADMIN_USERNAME", "bhagyashree").strip()
    email = current_app.config.get("ADMIN_EMAIL", "admin@shreeyogaclass.com").strip().lower()
    raw_password = current_app.config.get("ADMIN_PASSWORD", "")

    if not raw_password:
        raise RuntimeError(
            "ADMIN_PASSWORD environment variable must be set before initializing the admin account."
        )

    admin = Admin(
        username=username,
        email=email,
        full_name=current_app.config.get(
            "INSTRUCTOR_NAME", "Bhagyashree Nirmala Rajaram Gunjal"
        ),
        qualification=current_app.config.get(
            "INSTRUCTOR_QUALIFICATION",
            "Yoga Instructor, Power Yoga Instructor & Face Yoga Instructor",
        ),
        phone=current_app.config.get("CONTACT_PHONE", "7977239767"),
    )
    admin.set_password(raw_password)
    db.session.add(admin)
    db.session.commit()
    return admin


def get_current_admin() -> Admin | None:
    """Return authenticated Admin only if session ID, version, and DB AdminSession are valid."""
    if hasattr(g, "_cached_admin"):
        return g._cached_admin

    admin_id = session.get(ADMIN_SESSION_ID_KEY)
    session_ver = session.get(ADMIN_SESSION_VER_KEY)
    session_token = session.get(ADMIN_SESSION_TOKEN_KEY)
    if not admin_id or session_ver is None or not session_token:
        g._cached_admin = None
        return None

    admin = db.session.get(Admin, int(admin_id))
    if admin is None or admin.session_version != int(session_ver):
        session.clear()
        g._cached_admin = None
        return None

    db_session = AdminSession.query.filter_by(
        admin_id=admin.id, session_token=str(session_token), is_revoked=False
    ).first()
    if db_session is None:
        session.clear()
        g._cached_admin = None
        return None

    ua = request.headers.get("User-Agent", "") if request else ""
    if db_session.user_agent_hash and db_session.user_agent_hash != AdminSession.hash_user_agent(ua):
        db_session.is_revoked = True
        db.session.commit()
        session.clear()
        g._cached_admin = None
        return None

    exp = ensure_utc(db_session.expires_at)
    if exp is not None and exp <= utcnow():
        db_session.is_revoked = True
        db.session.commit()
        session.clear()
        g._cached_admin = None
        return None

    g._cached_admin = admin
    return admin


def authenticate_admin(identifier: str, password: str) -> Admin | None:
    """Verify admin credentials by username or email (server-side scrypt hash)."""
    ident = (identifier or "").strip()
    if not ident or not password:
        return None

    lowered = ident.lower()
    admin = Admin.query.filter(
        (db.func.lower(Admin.username) == lowered) | (db.func.lower(Admin.email) == lowered)
    ).first()
    if admin and admin.check_password(password):
        return admin
    return None


def login_admin(admin: Admin) -> None:
    """Establish a fresh, browser-session HTTP-only authenticated server-side admin session."""
    session.clear()
    # Non-permanent session cookie clears when the browser closes (requires login on reopen).
    session.permanent = False

    lifetime = current_app.config.get("ADMIN_SESSION_MAX_AGE") or timedelta(hours=12)
    token = secrets.token_urlsafe(32)
    ua = request.headers.get("User-Agent", "") if request else ""
    now = utcnow()

    db_sess = AdminSession(
        admin_id=admin.id,
        session_token=token,
        user_agent_hash=AdminSession.hash_user_agent(ua),
        created_at=now,
        last_seen_at=now,
        expires_at=now + lifetime,
        is_revoked=False,
    )
    db.session.add(db_sess)

    session[ADMIN_SESSION_ID_KEY] = admin.id
    session[ADMIN_SESSION_VER_KEY] = admin.session_version
    session[ADMIN_SESSION_TOKEN_KEY] = token

    admin.last_login_at = now
    log_activity("ADMIN_LOGIN", "Admin logged into Shree Yoga Class dashboard")
    db.session.commit()


def logout_admin() -> None:
    """Revoke only the current browser/device AdminSession server-side and clear session cookie."""
    token = session.get(ADMIN_SESSION_TOKEN_KEY)
    if token:
        db_sess = AdminSession.query.filter_by(session_token=str(token), is_revoked=False).first()
        if db_sess is not None:
            db_sess.is_revoked = True
            db.session.commit()
    session.clear()


def revoke_all_admin_sessions(admin: Admin) -> None:
    """Revoke every AdminSession across all devices and bump session_version."""
    admin.invalidate_all_sessions()
    AdminSession.query.filter_by(admin_id=admin.id, is_revoked=False).update(
        {"is_revoked": True}, synchronize_session=False
    )
    db.session.commit()


def admin_required(view_func: Callable) -> Callable:
    """Protect all /admin/* routes strictly for the single authenticated admin."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        admin = get_current_admin()
        if admin is None:
            if request.accept_mimetypes.best == "application/json" or request.is_json:
                abort(403)
            flash("Please sign in as the Shree Yoga Class administrator.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        return view_func(*args, **kwargs)

    return wrapped
