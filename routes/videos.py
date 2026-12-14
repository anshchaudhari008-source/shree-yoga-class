"""Admin video library, upload, edit, preview, and thumbnail serving routes."""

from __future__ import annotations

import secrets
from pathlib import Path

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from sqlalchemy import func

from models import PrivateVideoLink, Video, YogaClass, db
from services.activity_service import log_activity
from services.auth_service import admin_required
from services.storage_service import (
    StorageProviderError,
    StorageValidationError,
    build_playback_source,
    delete_stored_video,
    is_cloudflare_configured,
    is_r2_configured,
    is_supabase_configured,
    sign_remote_media_url,
    save_private_video,
    validate_and_save_thumbnail,
)

videos_bp = Blueprint("videos", __name__)


@videos_bp.route("/admin/videos")
@admin_required
def list_videos():
    class_filter = request.args.get("class_id", "all")
    search = request.args.get("q", "").strip()
    sort_by = request.args.get("sort", "newest")

    classes = YogaClass.query.order_by(YogaClass.sort_order.asc(), YogaClass.id.asc()).all()

    query = db.session.query(Video, func.count(PrivateVideoLink.id).label("links_cnt")).outerjoin(
        PrivateVideoLink, PrivateVideoLink.video_id == Video.id
    )

    selected_class_id = None
    if class_filter and class_filter != "all":
        try:
            selected_class_id = int(class_filter)
            query = query.filter(Video.class_id == selected_class_id)
        except ValueError:
            pass

    if search:
        query = query.filter(Video.title.ilike(f"%{search}%"))

    query = query.group_by(Video.id)

    if sort_by == "oldest":
        query = query.order_by(Video.created_at.asc(), Video.id.asc())
    elif sort_by == "most_used":
        query = query.order_by(func.count(PrivateVideoLink.id).desc(), Video.created_at.desc())
    else:
        sort_by = "newest"
        query = query.order_by(Video.created_at.desc(), Video.id.desc())

    rows = query.all()
    videos = [row[0] for row in rows]

    return render_template(
        "admin/videos.html",
        videos=videos,
        classes=classes,
        selected_class_id=selected_class_id,
        class_filter=class_filter,
        search=search,
        sort_by=sort_by,
    )


@videos_bp.route("/admin/videos/upload", methods=["GET", "POST"])
@admin_required
def upload_video():
    classes = YogaClass.query.order_by(YogaClass.sort_order.asc(), YogaClass.id.asc()).all()
    preselect_class_id = request.args.get("class_id", type=int)

    if request.method == "POST":
        is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"
        class_id = request.form.get("class_id", type=int)
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        duration_raw = request.form.get("duration_seconds", "").strip()

        def _fail(msg: str, status: int = 400):
            if is_ajax:
                return jsonify({"ok": False, "error": msg}), status
            flash(msg, "error")
            return (
                render_template(
                    "admin/video_upload.html",
                    classes=classes,
                    preselect_class_id=class_id or preselect_class_id,
                    storage_provider=current_app.config.get("VIDEO_STORAGE_PROVIDER", "local"),
                    cloudflare_ready=is_cloudflare_configured(),
                    r2_ready=is_r2_configured(),
                    supabase_ready=is_supabase_configured(),
                ),
                status,
            )

        yc = db.session.get(YogaClass, class_id) if class_id else None
        if yc is None:
            return _fail("Please select a valid yoga class.")
        if not title:
            return _fail("Please enter a video title.")

        duration_seconds = None
        if duration_raw:
            try:
                parsed = int(float(duration_raw))
                if parsed > 0:
                    duration_seconds = parsed
            except ValueError:
                pass

        thumb_path = yc.thumbnail_path
        thumb_file = request.files.get("thumbnail")
        if thumb_file and thumb_file.filename:
            try:
                saved_thumb = validate_and_save_thumbnail(thumb_file)
                if saved_thumb:
                    thumb_path = saved_thumb
            except StorageValidationError as exc:
                return _fail(str(exc))

        video_file = request.files.get("video")
        try:
            stored = save_private_video(video_file)
        except (StorageValidationError, StorageProviderError) as exc:
            return _fail(str(exc))

        video = Video(
            class_id=yc.id,
            title=title,
            description=description,
            thumbnail_path=thumb_path,
            storage_provider=stored["storage_provider"],
            storage_key=stored["storage_key"],
            original_filename=stored["original_filename"],
            mime_type=stored["mime_type"],
            file_size_bytes=stored["file_size_bytes"],
            duration_seconds=stored.get("duration_seconds") or duration_seconds,
            status="active",
            is_sample=False,
        )
        db.session.add(video)
        db.session.flush()
        log_activity(
            "VIDEO_UPLOADED",
            f"{yc.name} video uploaded: '{video.title}'",
            class_id=yc.id,
            video_id=video.id,
        )
        db.session.commit()

        redirect_url = url_for("classes.class_videos", class_id=yc.id)
        if is_ajax:
            return jsonify(
                {
                    "ok": True,
                    "message": "Video uploaded successfully",
                    "redirect_url": redirect_url,
                    "video_id": video.id,
                }
            )
        flash("Video uploaded successfully", "success")
        return redirect(redirect_url)

    return render_template(
        "admin/video_upload.html",
        classes=classes,
        preselect_class_id=preselect_class_id,
        storage_provider=current_app.config.get("VIDEO_STORAGE_PROVIDER", "local"),
        cloudflare_ready=is_cloudflare_configured(),
        r2_ready=is_r2_configured(),
        supabase_ready=is_supabase_configured(),
    )


@videos_bp.route("/admin/videos/<int:video_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_video(video_id: int):
    video = db.session.get(Video, video_id)
    if video is None:
        flash("Video not found.", "error")
        return redirect(url_for("videos.list_videos"))

    classes = YogaClass.query.order_by(YogaClass.sort_order.asc(), YogaClass.id.asc()).all()

    if request.method == "POST":
        class_id = request.form.get("class_id", type=int)
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        status = request.form.get("status", "active").strip().lower()
        duration_raw = request.form.get("duration_seconds", "").strip()

        yc = db.session.get(YogaClass, class_id) if class_id else None
        if yc is None or not title:
            flash("Valid class and video title are required.", "error")
            return render_template("admin/video_edit.html", video=video, classes=classes), 400

        thumb_file = request.files.get("thumbnail")
        if thumb_file and thumb_file.filename:
            try:
                saved_thumb = validate_and_save_thumbnail(thumb_file)
                if saved_thumb:
                    video.thumbnail_path = saved_thumb
            except StorageValidationError as exc:
                flash(str(exc), "error")
                return render_template("admin/video_edit.html", video=video, classes=classes), 400

        if duration_raw:
            try:
                video.duration_seconds = max(1, int(float(duration_raw)))
            except ValueError:
                pass

        video.class_id = yc.id
        video.title = title
        video.description = description
        video.status = status if status in {"active", "inactive"} else "active"
        log_activity(
            "VIDEO_UPDATED",
            f"Updated video '{video.title}'",
            class_id=yc.id,
            video_id=video.id,
        )
        db.session.commit()
        flash("Video updated successfully.", "success")
        return redirect(url_for("classes.class_videos", class_id=yc.id))

    return render_template("admin/video_edit.html", video=video, classes=classes)


@videos_bp.route("/admin/videos/<int:video_id>/preview")
@admin_required
def preview_video(video_id: int):
    video = db.session.get(Video, video_id)
    if video is None:
        flash("Video not found.", "error")
        return redirect(url_for("videos.list_videos"))

    playback = build_playback_source(
        video=video,
        link_id=None,
        session_token=f"admin-preview-{secrets.token_hex(8)}",
        is_admin_preview=True,
    )
    return render_template("admin/video_preview.html", video=video, playback=playback)


@videos_bp.route("/admin/videos/<int:video_id>/delete", methods=["POST"])
@admin_required
def delete_video(video_id: int):
    video = db.session.get(Video, video_id)
    if video is None:
        flash("Video not found.", "error")
        return redirect(url_for("videos.list_videos"))

    class_id = video.class_id
    title = video.title
    storage_provider = video.storage_provider
    storage_key = video.storage_key

    # Avoid deleting shared sample file if another sample video references it
    shared_refs = Video.query.filter(
        Video.storage_key == storage_key, Video.id != video.id
    ).count()

    db.session.delete(video)
    log_activity("VIDEO_DELETED", f"Deleted video '{title}'", class_id=class_id)
    db.session.commit()

    if shared_refs == 0:
        delete_stored_video(storage_provider, storage_key)

    flash(f"Video '{title}' deleted.", "success")
    next_target = request.form.get("next")
    if next_target == "class":
        return redirect(url_for("classes.class_videos", class_id=class_id))
    return redirect(url_for("videos.list_videos"))


@videos_bp.route("/media/thumbnail/<path:filename>")
@admin_required
def serve_uploaded_thumbnail(filename: str):
    """Serve admin-uploaded thumbnails safely (never serves videos)."""
    thumb_dir = Path(current_app.config["THUMBNAIL_DIR"]).resolve()
    safe_name = Path(filename).name
    target = (thumb_dir / safe_name).resolve()
    if target.parent == thumb_dir and target.is_file():
        return send_from_directory(thumb_dir, safe_name)
    try:
        signed = sign_remote_media_url(f"thumbnails/{safe_name}", expires_in=600)
        if signed:
            return redirect(signed)
    except StorageProviderError:
        abort(404)
    abort(404)
