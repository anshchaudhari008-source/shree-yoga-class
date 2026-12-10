"""Authentication routes for the single Shree Yoga Class administrator."""

from __future__ import annotations

from urllib.parse import urljoin, urlparse

from flask import (
    Blueprint,
    current_app,
    flash,
    make_response,
    redirect,
    render_template,
    request,
    url_for,
)

from services.auth_service import (
    admin_required,
    authenticate_admin,
    get_current_admin,
    login_admin,
    logout_admin,
    revoke_all_admin_sessions,
)

auth_bp = Blueprint("auth", __name__)


def _is_safe_redirect_url(target: str | None) -> bool:
    if not target:
        return False
    ref_url = urlparse(request.host_url)
    test_url = urlparse(urljoin(request.host_url, target))
    return test_url.scheme in ("http", "https") and ref_url.netloc == test_url.netloc


def _handle_login():
    if get_current_admin() is not None:
        return redirect(url_for("admin.dashboard"))

    if request.method == "POST":
        identifier = request.form.get("identifier", "").strip()
        password = request.form.get("password", "")
        next_url = request.form.get("next") or request.args.get("next")

        admin = authenticate_admin(identifier, password)
        if admin is None:
            flash("Invalid email/username or password.", "error")
            return render_template("auth/login.html", identifier=identifier), 401

        login_admin(admin)
        flash(f"Welcome back, {admin.full_name}.", "success")
        if _is_safe_redirect_url(next_url):
            return redirect(next_url)
        return redirect(url_for("admin.dashboard"))

    return render_template("auth/login.html", identifier="")


@auth_bp.route("/")
def index():
    """Root entry: redirect authenticated admin to dashboard, otherwise to /login."""
    if get_current_admin() is not None:
        return redirect(url_for("admin.dashboard"))
    return redirect(url_for("auth.login"))


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    return _handle_login()


@auth_bp.route("/admin/login", methods=["GET", "POST"])
def admin_login_alias():
    if request.method == "GET":
        next_arg = request.args.get("next")
        if next_arg:
            return redirect(url_for("auth.login", next=next_arg))
        return redirect(url_for("auth.login"))
    return _handle_login()


@auth_bp.route("/admin/logout", methods=["POST"])
@admin_required
def logout():
    logout_admin()
    flash("You have been logged out securely.", "info")
    resp = make_response(redirect(url_for("auth.login")))
    cookie_name = current_app.config.get("SESSION_COOKIE_NAME", "session")
    resp.delete_cookie(cookie_name, path="/")
    return resp


@auth_bp.route("/admin/logout-all", methods=["POST"])
@admin_required
def logout_all_sessions():
    admin = get_current_admin()
    if admin is not None:
        revoke_all_admin_sessions(admin)
    logout_admin()
    flash("All active admin sessions have been signed out.", "info")
    resp = make_response(redirect(url_for("auth.login")))
    cookie_name = current_app.config.get("SESSION_COOKIE_NAME", "session")
    resp.delete_cookie(cookie_name, path="/")
    return resp
