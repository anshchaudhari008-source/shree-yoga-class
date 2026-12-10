"""Admin dashboard, analytics, and settings routes."""

from __future__ import annotations

from pathlib import Path

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

from models import PrivateVideoLink, Video, YogaClass, db
from services.activity_service import get_recent_activity, log_activity
from services.analytics_service import get_analytics_breakdown, get_dashboard_stats
from services.auth_service import admin_required, get_current_admin, get_site_settings
from services.link_service import build_private_watch_url
from services.storage_service import (
    StorageValidationError,
    is_cloudflare_configured,
    is_r2_configured,
    is_supabase_configured,
    validate_and_save_thumbnail,
)

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/")
@admin_bp.route("/dashboard")
@admin_required
def dashboard():
    stats = get_dashboard_stats()
    classes = YogaClass.query.order_by(YogaClass.sort_order.asc(), YogaClass.id.asc()).all()
    recent_videos = Video.query.order_by(Video.created_at.desc(), Video.id.desc()).limit(5).all()
    recent_links = (
        PrivateVideoLink.query.order_by(
            PrivateVideoLink.created_at.desc(), PrivateVideoLink.id.desc()
        )
        .limit(6)
        .all()
    )
    recent_activity = get_recent_activity(limit=8)
    recent_link_cards = [
        {"link": link, "watch_url": build_private_watch_url(link.token)}
        for link in recent_links
    ]

    return render_template(
        "admin/dashboard.html",
        stats=stats,
        classes=classes,
        recent_videos=recent_videos,
        recent_links=recent_links,
        recent_link_cards=recent_link_cards,
        recent_activity=recent_activity,
    )


@admin_bp.route("/analytics")
@admin_required
def analytics():
    data = get_analytics_breakdown()
    return render_template("admin/analytics.html", **data)


@admin_bp.route("/batches")
@admin_required
def batches_redirect():
    return redirect(url_for("classes.list_classes"))


@admin_bp.route("/upload")
@admin_required
def upload_redirect():
    return redirect(url_for("videos.upload_video"))


@admin_bp.route("/settings", methods=["GET", "POST"])
@admin_required
def settings():
    admin = get_current_admin()
    site = get_site_settings()

    if request.method == "POST":
        section = request.form.get("section", "profile")

        if section == "profile":
            full_name = request.form.get("full_name", "").strip()
            phone = request.form.get("phone", "").strip()
            qualification = request.form.get("qualification", "").strip()
            email = request.form.get("email", "").strip().lower()
            if not full_name or not phone:
                flash("Name and phone number are required.", "error")
                return redirect(url_for("admin.settings"))
            admin.full_name = full_name
            admin.phone = phone
            admin.qualification = qualification or admin.qualification
            if email:
                admin.email = email
            log_activity("SETTINGS_UPDATED", "Admin profile updated")
            db.session.commit()
            flash("Admin profile updated successfully.", "success")

        elif section == "password":
            current_pw = request.form.get("current_password", "")
            new_pw = request.form.get("new_password", "")
            confirm_pw = request.form.get("confirm_password", "")
            if not admin.check_password(current_pw):
                flash("Current password is incorrect.", "error")
                return redirect(url_for("admin.settings"))
            if len(new_pw) < 8:
                flash("New password must be at least 8 characters long.", "error")
                return redirect(url_for("admin.settings"))
            if new_pw != confirm_pw:
                flash("New password and confirmation do not match.", "error")
                return redirect(url_for("admin.settings"))
            admin.set_password(new_pw)
            log_activity("SETTINGS_UPDATED", "Admin password changed")
            from services.auth_service import login_admin, revoke_all_admin_sessions

            revoke_all_admin_sessions(admin)
            login_admin(admin)
            flash("Password updated and older sessions signed out.", "success")

        elif section == "website":
            website_name = request.form.get("website_name", "").strip()
            contact_number = request.form.get("contact_number", "").strip()
            if website_name:
                site.website_name = website_name
            if contact_number:
                site.contact_number = contact_number

            logo_file = request.files.get("logo")
            if logo_file and logo_file.filename:
                try:
                    saved_logo = validate_and_save_thumbnail(logo_file)
                    if saved_logo:
                        site.logo_path = saved_logo
                except StorageValidationError as exc:
                    flash(str(exc), "error")
                    return redirect(url_for("admin.settings"))

            log_activity("SETTINGS_UPDATED", "Website branding settings updated")
            db.session.commit()
            flash("Website settings saved.", "success")

        elif section == "video":
            try:
                expiry_days = int(request.form.get("default_expiry_days", "7"))
                completion_pct = int(request.form.get("completion_percentage", "90"))
            except ValueError:
                flash("Please enter valid numbers for expiry and completion percentage.", "error")
                return redirect(url_for("admin.settings"))

            site.default_expiry_days = max(1, min(365, expiry_days))
            site.completion_percentage = max(50, min(100, completion_pct))
            site.default_one_time = request.form.get("default_one_time") == "on"
            log_activity("SETTINGS_UPDATED", "Default video access policy updated")
            db.session.commit()
            flash("Video & private link defaults updated.", "success")

        return redirect(url_for("admin.settings"))

    return render_template(
        "admin/settings.html",
        admin=admin,
        site=site,
        storage_provider=current_app.config.get("VIDEO_STORAGE_PROVIDER", "local"),
        cloudflare_ready=is_cloudflare_configured(),
        r2_ready=is_r2_configured(),
        supabase_ready=is_supabase_configured(),
        sample_count=Video.query.filter_by(is_sample=True).count(),
    )


@admin_bp.route("/clear-sample-data", methods=["POST"])
@admin_required
def clear_sample_data():
    """Remove seeded sample videos, links, watch sessions, and orphan demo clients."""
    from models import Client, WatchSession

    sample_video_ids = [v.id for v in Video.query.filter_by(is_sample=True).all()]
    sample_links = PrivateVideoLink.query.filter(
        (PrivateVideoLink.is_sample.is_(True))
        | (PrivateVideoLink.video_id.in_(sample_video_ids) if sample_video_ids else False)
    ).all()
    for link in sample_links:
        WatchSession.query.filter_by(link_id=link.id).delete(synchronize_session=False)
        db.session.delete(link)

    for vid in Video.query.filter_by(is_sample=True).all():
        db.session.delete(vid)

    db.session.flush()
    for client in Client.query.all():
        if client.private_links.count() == 0:
            db.session.delete(client)

    sample_file = Path(current_app.config["PRIVATE_VIDEO_DIR"]) / "sample_shree_yoga_session.mp4"
    if sample_file.is_file():
        sample_file.unlink(missing_ok=True)

    log_activity("SAMPLE_DATA_CLEARED", "Development sample videos, clients, and links removed")
    db.session.commit()
    flash("Sample development videos, clients, and links removed.", "success")
    return redirect(url_for("admin.settings"))


@admin_bp.route("/activity/<int:log_id>/delete", methods=["POST"])
@admin_required
def delete_activity(log_id: int):
    """Permanently delete a single activity record requested by Admin."""
    from models import ActivityLog

    entry = db.session.get(ActivityLog, log_id)
    if entry is not None:
        db.session.delete(entry)
        db.session.commit()
        flash("Activity record deleted.", "info")

    target = request.form.get("next")
    if target == "analytics":
        return redirect(url_for("admin.analytics"))
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/settings/introduction", methods=["GET", "POST"])
@admin_required
def intro_editor():
    """Admin editor for the Client Private Link Introduction Page."""
    from services.intro_service import (
        get_intro_settings,
        resolve_intro_photo_url,
        save_intro_photo,
    )

    intro = get_intro_settings()

    if request.method == "POST":
        brand_name = request.form.get("brand_name", "").strip()
        owner_name = request.form.get("owner_name", "").strip()
        mobile_number = request.form.get("mobile_number", "").strip()
        welcome_message = request.form.get("welcome_message", "").strip()
        about_me = request.form.get("about_me", "").strip()
        description = request.form.get("description", "").strip()
        button_text = request.form.get("button_text", "").strip()
        quals = [q.strip() for q in request.form.getlist("qualifications[]") if q.strip()]

        if not brand_name or not owner_name or not mobile_number or not welcome_message or not button_text:
            flash("Brand name, owner name, mobile number, welcome message, and watch button text are required.", "error")
            return (
                render_template(
                    "admin/intro_editor.html",
                    intro=intro,
                    photo_url=resolve_intro_photo_url(intro.photo_path),
                ),
                400,
            )

        photo_file = request.files.get("owner_photo")
        if photo_file and photo_file.filename:
            try:
                saved_photo = save_intro_photo(photo_file)
                if saved_photo:
                    intro.photo_path = saved_photo
            except StorageValidationError as exc:
                flash(str(exc), "error")
                return (
                    render_template(
                        "admin/intro_editor.html",
                        intro=intro,
                        photo_url=resolve_intro_photo_url(intro.photo_path),
                    ),
                    400,
                )

        intro.brand_name = brand_name
        intro.owner_name = owner_name
        intro.mobile_number = mobile_number
        intro.welcome_message = welcome_message
        intro.about_me = about_me
        intro.description = description
        intro.button_text = button_text
        intro.qualifications = quals

        log_activity("SETTINGS_UPDATED", "Private link introduction page updated")
        db.session.commit()
        flash("Introduction page updated successfully.", "success")
        return redirect(url_for("admin.intro_editor"))

    return render_template(
        "admin/intro_editor.html",
        intro=intro,
        photo_url=resolve_intro_photo_url(intro.photo_path),
    )


@admin_bp.route("/settings/introduction/preview", methods=["GET", "POST"])
@admin_required
def intro_preview():
    """Live preview of the Client Private Link Introduction Page (supports unsaved form data)."""
    from types import SimpleNamespace
    from services.intro_service import get_intro_settings, resolve_intro_photo_url

    saved = get_intro_settings()
    if request.method == "POST":
        quals = [q.strip() for q in request.form.getlist("qualifications[]") if q.strip()]
        preview_data_url = request.form.get("preview_photo_data", "").strip()
        if preview_data_url.startswith("data:image/"):
            photo_url = preview_data_url
        else:
            photo_url = resolve_intro_photo_url(saved.photo_path)

        intro_obj = SimpleNamespace(
            brand_name=request.form.get("brand_name", "").strip() or saved.brand_name,
            owner_name=request.form.get("owner_name", "").strip() or saved.owner_name,
            mobile_number=request.form.get("mobile_number", "").strip() or saved.mobile_number,
            welcome_message=request.form.get("welcome_message", "").strip() or saved.welcome_message,
            about_me=request.form.get("about_me", "").strip(),
            description=request.form.get("description", "").strip(),
            button_text=request.form.get("button_text", "").strip() or saved.button_text,
        )
        qualifications = quals
    else:
        intro_obj = saved
        qualifications = saved.qualifications
        photo_url = resolve_intro_photo_url(saved.photo_path)

    sample_video = SimpleNamespace(title="Face Yoga & Relaxation Session (Preview)")
    sample_class = SimpleNamespace(name="Face Yoga Class")
    return render_template(
        "client/intro.html",
        intro=intro_obj,
        photo_url=photo_url,
        qualifications=qualifications,
        link=None,
        video=sample_video,
        yoga_class=sample_class,
        watch_play_url="#",
        is_preview=True,
        site=get_site_settings(),
    )
