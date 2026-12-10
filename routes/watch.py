"""Client private watch player, server-side heartbeat API, and signed video streaming."""

from __future__ import annotations

import hmac
import os
import re
from pathlib import Path

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from werkzeug.security import check_password_hash

from models import PrivateVideoLink, Video, WatchSession, db
from models.private_link import LinkStatus
from services.auth_service import get_site_settings
from services.intro_service import get_intro_settings, resolve_intro_photo_url
from services.link_service import (
    evaluate_watch_access,
    record_watch_progress,
    validate_link_status_for_intro,
)
from services.storage_service import (
    StorageProviderError,
    build_playback_source,
    create_r2_signed_url,
    create_supabase_signed_url,
    is_r2_configured,
    is_supabase_configured,
    sign_remote_media_url,
    verify_signed_local_stream_token,
)

watch_bp = Blueprint("watch", __name__)

RANGE_HEADER_RE = re.compile(r"bytes=(\d*)-(\d*)")
CLIENT_UNLOCKED_SESSION_KEY = "client_unlocked_links"


def _verify_client_video_password(raw_password: str) -> bool:
    """Validate client video password strictly server-side without exposing secrets."""
    submitted = raw_password or ""
    if not submitted:
        return False
    override_plain = current_app.config.get("CLIENT_VIDEO_PASSWORD", "")
    if override_plain:
        return hmac.compare_digest(submitted, override_plain)
    pw_hash = current_app.config.get("CLIENT_VIDEO_PASSWORD_HASH", "")
    return bool(pw_hash and check_password_hash(pw_hash, submitted))


def _is_client_video_unlocked(token: str) -> bool:
    unlocked = session.get(CLIENT_UNLOCKED_SESSION_KEY) or []
    return isinstance(unlocked, list) and token in unlocked


def _mark_client_video_unlocked(token: str) -> None:
    unlocked = list(session.get(CLIENT_UNLOCKED_SESSION_KEY) or [])
    if token not in unlocked:
        unlocked.append(token)
    if len(unlocked) > 20:
        unlocked = unlocked[-20:]
    session[CLIENT_UNLOCKED_SESSION_KEY] = unlocked
    session.modified = True


def _no_store_response(html: str, status_code: int = 200) -> Response:
    resp = make_response(html, status_code)
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp


@watch_bp.route("/watch/<token>")
def watch_video(token: str):
    """Step 1 of client flow: Show editable Owner Introduction Page before video playback."""
    site = get_site_settings()
    intro = get_intro_settings()
    outcome, link = validate_link_status_for_intro(token)

    if outcome == "INVALID":
        return _no_store_response(
            render_template("errors/link_invalid.html", site=site, intro=intro), 404
        )
    if outcome == "REVOKED":
        return _no_store_response(
            render_template("errors/link_revoked.html", site=site, link=link, intro=intro), 403
        )
    if outcome == "EXPIRED":
        return _no_store_response(
            render_template("errors/link_expired.html", site=site, link=link, intro=intro), 410
        )
    if outcome == "COMPLETED":
        return _no_store_response(
            render_template("errors/link_completed.html", site=site, link=link, intro=intro), 403
        )

    assert link is not None
    return _no_store_response(
        render_template(
            "client/intro.html",
            intro=intro,
            photo_url=resolve_intro_photo_url(intro.photo_path),
            qualifications=intro.qualifications,
            link=link,
            video=link.video,
            yoga_class=link.video.yoga_class,
            watch_play_url=url_for("watch.play_video", token=link.token),
            is_preview=False,
            site=site,
        ),
        200,
    )


@watch_bp.route("/watch/<token>/play", methods=["GET", "POST"])
def play_video(token: str):
    """Step 2-3 of client flow: Verify client video password, then load private player."""
    site = get_site_settings()
    intro = get_intro_settings()

    status_outcome, status_link = validate_link_status_for_intro(token)
    if status_outcome == "INVALID":
        return _no_store_response(
            render_template("errors/link_invalid.html", site=site, intro=intro), 404
        )
    if status_outcome == "REVOKED":
        return _no_store_response(
            render_template("errors/link_revoked.html", site=site, link=status_link, intro=intro), 403
        )
    if status_outcome == "EXPIRED":
        return _no_store_response(
            render_template("errors/link_expired.html", site=site, link=status_link, intro=intro), 410
        )
    if status_outcome == "COMPLETED":
        return _no_store_response(
            render_template("errors/link_completed.html", site=site, link=status_link, intro=intro), 403
        )

    assert status_link is not None
    if not _is_client_video_unlocked(token):
        error_message = None
        http_status = 200
        if request.method == "POST":
            entered = request.form.get("video_password", "")
            if _verify_client_video_password(entered):
                _mark_client_video_unlocked(token)
                return redirect(url_for("watch.play_video", token=status_link.token))
            error_message = "Incorrect video password. Please check the password and try again."
            http_status = 401

        return _no_store_response(
            render_template(
                "client/video_password.html",
                link=status_link,
                video=status_link.video,
                yoga_class=status_link.video.yoga_class,
                intro=intro,
                site=site,
                error_message=error_message,
            ),
            http_status,
        )

    outcome, link, watch_session, resume_at = evaluate_watch_access(
        token,
        user_agent=request.headers.get("User-Agent", ""),
        remote_addr=request.remote_addr or "",
    )

    if outcome == "INVALID":
        return _no_store_response(
            render_template("errors/link_invalid.html", site=site, intro=intro), 404
        )
    if outcome == "REVOKED":
        return _no_store_response(
            render_template("errors/link_revoked.html", site=site, link=link, intro=intro), 403
        )
    if outcome == "EXPIRED":
        return _no_store_response(
            render_template("errors/link_expired.html", site=site, link=link, intro=intro), 410
        )
    if outcome == "COMPLETED":
        return _no_store_response(
            render_template("errors/link_completed.html", site=site, link=link, intro=intro), 403
        )

    assert link is not None and watch_session is not None
    playback = build_playback_source(
        video=link.video,
        link_id=link.id,
        session_token=watch_session.session_token,
        is_admin_preview=False,
    )

    return _no_store_response(
        render_template(
            "client/watch.html",
            link=link,
            video=link.video,
            yoga_class=link.video.yoga_class,
            watch_session=watch_session,
            playback=playback,
            resume_at=resume_at,
            site=site,
            intro=intro,
        ),
        200,
    )


@watch_bp.route("/intro-photo/<path:filename>")
def serve_intro_photo(filename: str):
    """Serve uploaded owner introduction photo safely to client private links."""
    intro_dir = Path(current_app.config["INTRO_MEDIA_DIR"]).resolve()
    safe_name = Path(filename).name
    target = (intro_dir / safe_name).resolve()
    if target.parent == intro_dir and target.is_file():
        return send_from_directory(intro_dir, safe_name)
    try:
        signed = sign_remote_media_url(f"intro/{safe_name}", expires_in=600)
        if signed:
            return redirect(signed)
    except StorageProviderError:
        abort(404)
    abort(404)


@watch_bp.route("/api/watch/<token>/progress", methods=["POST"])
def report_progress(token: str):
    """Server-side playback heartbeat that enforces completion threshold."""
    data = request.get_json(silent=True) or {}
    session_token = str(data.get("session_token", "")).strip()
    if not session_token:
        return jsonify({"error": "Missing session token"}), 400

    try:
        current_time = float(data.get("current_time", 0.0) or 0.0)
        duration = float(data.get("duration", 0.0) or 0.0)
        delta_seconds = float(data.get("delta_seconds", 0.0) or 0.0)
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid timing values"}), 400

    ended = bool(data.get("ended", False))

    payload, status_code = record_watch_progress(
        token=token,
        session_token=session_token,
        current_time=current_time,
        duration=duration,
        delta_seconds=delta_seconds,
        ended=ended,
    )
    return jsonify(payload), status_code


@watch_bp.route("/api/watch/<token>/refresh-stream", methods=["POST"])
def refresh_stream_url(token: str):
    """Issue a fresh short-lived signed stream URL if the watch session is still authorized."""
    data = request.get_json(silent=True) or {}
    session_token = str(data.get("session_token", "")).strip()

    link = PrivateVideoLink.query.filter_by(token=token).first()
    if link is None:
        return jsonify({"error": "Invalid link"}), 404
    if link.effective_status not in {LinkStatus.ACTIVE.value, LinkStatus.WATCHING.value}:
        return jsonify({"error": "Playback no longer permitted", "status": link.effective_status}), 403

    ws = WatchSession.query.filter_by(
        link_id=link.id, session_token=session_token, is_active=True
    ).first()
    if ws is None:
        return jsonify({"error": "Watch session inactive"}), 403

    playback = build_playback_source(
        video=link.video,
        link_id=link.id,
        session_token=ws.session_token,
        is_admin_preview=False,
    )
    return jsonify({"ok": True, "playback": playback}), 200


@watch_bp.route("/stream/<stream_token>")
def stream_video(stream_token: str):
    """Stream private local video via signed short-lived token + live DB authorization."""
    payload = verify_signed_local_stream_token(stream_token)
    if payload is None:
        abort(403)

    video_id = payload.get("vid")
    link_id = payload.get("lid")
    session_token = payload.get("st", "")
    is_admin_preview = bool(payload.get("adm"))

    video = db.session.get(Video, int(video_id)) if video_id else None
    if video is None or video.storage_provider not in {"local", "supabase", "cloudflare_r2", "backblaze_b2", "s3"}:
        abort(404)

    if is_admin_preview:
        from services.auth_service import get_current_admin

        if get_current_admin() is None:
            abort(403)
    else:
        if not link_id:
            abort(403)
        link = db.session.get(PrivateVideoLink, int(link_id))
        if link is None or link.video_id != video.id:
            abort(403)
        if link.effective_status not in {LinkStatus.ACTIVE.value, LinkStatus.WATCHING.value}:
            abort(403)
        ws = WatchSession.query.filter_by(
            link_id=link.id, session_token=session_token, is_active=True
        ).first()
        if ws is None:
            abort(403)

    if video.storage_provider in {"cloudflare_r2", "backblaze_b2", "s3"}:
        if not is_r2_configured():
            abort(503)
        try:
            return redirect(create_r2_signed_url(video.storage_key, content_type=video.mime_type))
        except StorageProviderError:
            abort(502)

    if video.storage_provider == "supabase":
        if not is_supabase_configured():
            abort(503)
        try:
            return redirect(create_supabase_signed_url(video.storage_key))
        except StorageProviderError:
            abort(502)

    video_dir = Path(current_app.config["PRIVATE_VIDEO_DIR"]).resolve()
    safe_key = Path(video.storage_key).name
    file_path = (video_dir / safe_key).resolve()
    if file_path.parent != video_dir or not file_path.is_file():
        abort(404)

    file_size = file_path.stat().st_size
    mime_type = video.mime_type or "video/mp4"
    range_header = request.headers.get("Range")

    if range_header:
        match = RANGE_HEADER_RE.match(range_header.strip())
        if not match:
            return Response(status=416)
        start_str, end_str = match.groups()
        start = int(start_str) if start_str else 0
        end = int(end_str) if end_str else file_size - 1
        if start >= file_size or end < start:
            return Response(status=416)
        end = min(end, file_size - 1)
        length = end - start + 1

        def generate_chunk(path: Path, offset: int, count: int):
            chunk_size = 256 * 1024
            with open(path, "rb") as fh:
                fh.seek(offset)
                remaining = count
                while remaining > 0:
                    data = fh.read(min(chunk_size, remaining))
                    if not data:
                        break
                    remaining -= len(data)
                    yield data

        resp = Response(
            generate_chunk(file_path, start, length),
            status=206,
            mimetype=mime_type,
            direct_passthrough=True,
        )
        resp.headers["Content-Range"] = f"bytes {start}-{end}/{file_size}"
        resp.headers["Content-Length"] = str(length)
    else:
        def generate_full(path: Path):
            chunk_size = 256 * 1024
            with open(path, "rb") as fh:
                while True:
                    data = fh.read(chunk_size)
                    if not data:
                        break
                    yield data

        resp = Response(
            generate_full(file_path),
            status=200,
            mimetype=mime_type,
            direct_passthrough=True,
        )
        resp.headers["Content-Length"] = str(file_size)

    resp.headers["Accept-Ranges"] = "bytes"
    resp.headers["Content-Disposition"] = "inline"
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp
