"""Shree Yoga Class - Private Yoga Video Platform application factory."""

from __future__ import annotations

from datetime import timedelta, timezone
from pathlib import Path

from flask import Flask, jsonify, redirect, request, url_for
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf.csrf import CSRFProtect
from werkzeug.middleware.proxy_fix import ProxyFix

from config import get_config_class
from models import db
from routes.admin import admin_bp
from routes.auth import auth_bp
from routes.classes import classes_bp
from routes.clients import clients_bp
from routes.errors import register_error_handlers
from routes.links import links_bp
from routes.videos import videos_bp
from routes.watch import watch_bp
from services.auth_service import (
    ensure_bootstrap_admin,
    get_current_admin,
    get_site_settings,
)
from services.intro_service import get_intro_settings
from services.seed_service import ensure_core_classes, seed_development_samples

csrf = CSRFProtect()
limiter = Limiter(key_func=get_remote_address)


def create_app(env_name: str | None = None, config_overrides: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    cfg_class = get_config_class(env_name)
    app.config.from_object(cfg_class)
    if config_overrides:
        app.config.update(config_overrides)

    app.permanent_session_lifetime = timedelta(days=7)

    # Ensure required local directories exist
    Path(app.config["INSTANCE_DIR"]).mkdir(parents=True, exist_ok=True)
    Path(app.config["PRIVATE_VIDEO_DIR"]).mkdir(parents=True, exist_ok=True)
    Path(app.config["THUMBNAIL_DIR"]).mkdir(parents=True, exist_ok=True)
    Path(app.config["INTRO_MEDIA_DIR"]).mkdir(parents=True, exist_ok=True)

    # Initialize extensions
    db.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)

    # Register Blueprints & Error Handlers
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(classes_bp)
    app.register_blueprint(clients_bp)
    app.register_blueprint(videos_bp)
    app.register_blueprint(links_bp)
    app.register_blueprint(watch_bp)
    register_error_handlers(app)

    # Apply strict rate limits on sensitive endpoints
    limiter.limit("10 per minute")(app.view_functions["auth.login"])
    limiter.limit("10 per minute")(app.view_functions["auth.admin_login_alias"])
    limiter.limit("60 per minute")(app.view_functions["watch.watch_video"])
    limiter.limit("60 per minute")(app.view_functions["watch.play_video"])
    limiter.limit("120 per minute")(app.view_functions["watch.report_progress"])

    @app.template_filter("local_dt")
    def format_local_datetime(dt, fmt: str = "%d %b %Y, %I:%M %p") -> str:
        """Convert stored UTC datetime to actual local system timezone for display."""
        if dt is None:
            return "—"
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone().strftime(fmt)

    @app.context_processor
    def inject_branding():
        """Make Shree Yoga Class branding & asset helpers available to all templates."""
        try:
            site = get_site_settings()
            admin = get_current_admin()
        except Exception:
            site = None
            admin = None

        def media_url(stored_path: str | None, fallback: str = "assets/images/yoga-class.webp") -> str:
            target = (stored_path or fallback).strip().replace("\\", "/")
            if target.startswith("uploads/thumbnails/"):
                fname = target.split("uploads/thumbnails/", 1)[1]
                return url_for("videos.serve_uploaded_thumbnail", filename=fname)
            if target.startswith("assets/images/") and target.lower().endswith(".jpg"):
                static_root = Path(app.static_folder)
                if not (static_root / target).is_file():
                    webp_candidate = target[:-4] + ".webp"
                    if (static_root / webp_candidate).is_file():
                        target = webp_candidate
            return url_for("static", filename=target)

        try:
            css_path = Path(app.static_folder) / "css" / "styles.css"
            asset_v = str(int(css_path.stat().st_mtime)) if css_path.is_file() else "1"
        except Exception:
            asset_v = "1"

        return {
            "site_settings": site,
            "current_admin": admin,
            "media_url": media_url,
            "asset_v": asset_v,
            "brand": {
                "name": site.website_name if site else app.config["SITE_NAME"],
                "instructor": admin.full_name if admin else app.config["INSTRUCTOR_NAME"],
                "qualification": admin.qualification if admin else app.config["INSTRUCTOR_QUALIFICATION"],
                "phone": site.contact_number if site else app.config["CONTACT_PHONE"],
                "logo": site.logo_path if site else "images/logo.png",
            },
        }

    @app.before_request
    def enforce_admin_authentication():
        """Server-side authentication gate protecting all /admin/*, /media/*, and /api/admin/* endpoints."""
        path = request.path or "/"
        is_admin_surface = (
            path == "/admin"
            or path.startswith("/admin/")
            or path.startswith("/media/")
            or path.startswith("/api/admin/")
        )
        if not is_admin_surface:
            return None

        if request.endpoint in {"auth.login", "auth.admin_login_alias"} or path in {"/login", "/admin/login"}:
            return None

        if get_current_admin() is not None:
            return None

        wants_json = (
            path.startswith("/api/")
            or request.headers.get("X-Requested-With") == "XMLHttpRequest"
            or (
                request.accept_mimetypes.best == "application/json"
                and "text/html" not in request.headers.get("Accept", "")
            )
        )
        if wants_json:
            return jsonify({"error": "Authentication required"}), 401
        return redirect(url_for("auth.login", next=path))

    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if (
            request.path == "/"
            or request.path.startswith("/watch/")
            or request.path.startswith("/admin/")
            or request.path.startswith("/media/")
            or request.path.startswith("/api/admin/")
            or request.path in {"/admin", "/login"}
        ):
            response.headers.setdefault("X-Robots-Tag", "noindex, nofollow")
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private, max-age=0"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        return response

    with app.app_context():
        db.create_all()
        ensure_bootstrap_admin()
        get_site_settings()
        get_intro_settings()
        ensure_core_classes()
        seed_development_samples()
        if not app.config.get("TESTING", False):
            db.engine.dispose()

    @app.cli.command("sync-admin")
    def sync_admin_command():
        """Sync admin username, email, and password from .env into the database."""
        from models import Admin

        username = app.config.get("ADMIN_USERNAME", "").strip()
        email = app.config.get("ADMIN_EMAIL", "").strip().lower()
        password = app.config.get("ADMIN_PASSWORD", "")
        if not username or not email or not password:
            raise SystemExit("ADMIN_USERNAME, ADMIN_EMAIL, and ADMIN_PASSWORD must be set in .env")

        admin = Admin.query.first()
        if admin is None:
            admin = Admin(username=username, email=email)
            db.session.add(admin)
        else:
            admin.username = username
            admin.email = email
            admin.invalidate_all_sessions()
        admin.set_password(password)
        db.session.commit()
        print(f"Admin synced: username={admin.username}, email={admin.email}")

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=app.config.get("DEBUG", False))
