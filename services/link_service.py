"""Private video link lifecycle, one-time watch state machine, and WhatsApp helper."""

from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from flask import current_app, request, url_for

from models import Client, PrivateVideoLink, Video, WatchSession, db, utcnow
from models.private_link import AccessType, LinkStatus, ensure_utc
from services.activity_service import log_activity
from services.auth_service import get_site_settings


def generate_secure_token() -> str:
    """Generate a cryptographically random 256-bit URL-safe token."""
    return secrets.token_urlsafe(32)


def _hash_client_meta(value: str | None) -> str:
    if not value:
        return ""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalize_phone_digits(raw_phone: str) -> str:
    """Extract digits for WhatsApp links, defaulting 10-digit Indian numbers to 91."""
    digits = re.sub(r"\D", "", raw_phone or "")
    if len(digits) == 10:
        return f"91{digits}"
    if digits.startswith("0") and len(digits) == 11:
        return f"91{digits[1:]}"
    return digits


def build_default_whatsapp_message(
    *,
    client_name: str,
    private_url: str,
    access_type: str = AccessType.ONE_TIME.value,
    instructor_name: str = "Bhagyashree Nirmala Rajaram Gunjal",
    website_name: str = "Shree Yoga Class",
) -> str:
    access_note = (
        "This link is personal to you and can be used only once."
        if access_type == AccessType.ONE_TIME.value
        else "This link is personal to you and valid until its expiry date."
    )
    return (
        f"Namaste {client_name} 🙏\n\n"
        f"Your {website_name} video is ready.\n\n"
        f"Please use the private link below to watch your session:\n\n"
        f"{private_url}\n\n"
        f"{access_note}\n\n"
        f"Thank you,\n"
        f"{instructor_name}\n"
        f"{website_name}"
    )


def build_whatsapp_share_url(phone: str, message: str) -> str:
    digits = normalize_phone_digits(phone)
    encoded = quote(message, safe="")
    if digits:
        return f"https://wa.me/{digits}?text={encoded}"
    return f"https://wa.me/?text={encoded}"


def build_private_watch_url(token: str) -> str:
    """Build full external watch URL using current host when APP_BASE_URL is local/unset."""
    base = current_app.config.get("APP_BASE_URL", "").strip().rstrip("/")
    rel = url_for("watch.watch_video", token=token)
    is_loopback_base = base.startswith("http://127.0.0.1") or base.startswith("http://localhost")
    if base and not is_loopback_base:
        return f"{base}{rel}"
    try:
        return request.url_root.rstrip("/") + rel
    except RuntimeError:
        return f"{base}{rel}" if base else rel


def normalize_lookup_phone(raw_phone: str) -> str:
    """Return canonical digits for client matching (normalizes 10-digit Indian numbers)."""
    digits = re.sub(r"\D", "", raw_phone or "")
    if len(digits) == 12 and digits.startswith("91"):
        return digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        return digits[1:]
    return digits


def find_existing_client(
    *,
    client_id: int | None = None,
    phone: str = "",
    external_client_id: str | None = None,
) -> Client | None:
    """Find an existing permanently saved client by ID, external ID, or normalized phone."""
    if client_id is not None:
        return db.session.get(Client, client_id)

    clean_ext = (external_client_id or "").strip() or None
    if clean_ext:
        by_ext = Client.query.filter_by(external_client_id=clean_ext).first()
        if by_ext is not None:
            return by_ext

    clean_phone = (phone or "").strip()
    if not clean_phone:
        return None

    exact = Client.query.filter_by(phone=clean_phone).first()
    if exact is not None:
        return exact

    norm_target = normalize_lookup_phone(clean_phone)
    if norm_target:
        for candidate in Client.query.all():
            if normalize_lookup_phone(candidate.phone) == norm_target:
                return candidate
    return None


def get_or_create_client(
    *,
    name: str = "",
    phone: str = "",
    external_client_id: str | None = None,
    notes: str | None = None,
    client_id: int | None = None,
) -> Client:
    """Reuse an existing permanent client without altering saved name/phone, or create a new one."""
    if client_id is not None:
        existing = db.session.get(Client, client_id)
        if existing is None:
            raise ValueError("Selected client was not found.")
        return existing

    clean_name = name.strip()
    clean_phone = phone.strip()
    clean_ext = (external_client_id or "").strip() or None
    clean_notes = (notes or "").strip() or None

    client = find_existing_client(
        phone=clean_phone,
        external_client_id=clean_ext,
    )

    if client is None:
        client = Client(
            name=clean_name,
            phone=clean_phone,
            external_client_id=clean_ext,
            notes=clean_notes,
        )
        db.session.add(client)
        db.session.flush()
        log_activity(
            "CLIENT_CREATED",
            f"New client saved: {client.name} ({client.phone})",
            client_id=client.id,
        )
    else:
        if clean_ext and not client.external_client_id:
            client.external_client_id = clean_ext
        if clean_notes and not client.notes:
            client.notes = clean_notes
    return client


def sync_expired_links() -> int:
    """Mark ACTIVE/WATCHING links past expiry as EXPIRED in the database."""
    now = utcnow()
    candidates = PrivateVideoLink.query.filter(
        PrivateVideoLink.status.in_([LinkStatus.ACTIVE.value, LinkStatus.WATCHING.value]),
        PrivateVideoLink.expires_at <= now,
    ).all()

    count = 0
    for link in candidates:
        link.status = LinkStatus.EXPIRED.value
        for ws in link.watch_sessions.filter_by(is_active=True).all():
            ws.is_active = False
            ws.ended_at = now
        log_activity(
            "LINK_EXPIRED",
            f"Private link expired for {link.client.name} ({link.video.title})",
            class_id=link.video.class_id,
            video_id=link.video_id,
            client_id=link.client_id,
            link_id=link.id,
        )
        count += 1

    if count:
        db.session.commit()
    return count


def create_private_link(
    *,
    video: Video,
    expires_at: datetime,
    client_id: int | None = None,
    client_name: str = "",
    client_phone: str = "",
    external_client_id: str | None = None,
    notes: str | None = None,
    access_type: str = AccessType.ONE_TIME.value,
    completion_threshold: int | None = None,
    parent_link_id: int | None = None,
    reset_count: int = 0,
    log_action: str = "LINK_GENERATED",
) -> PrivateVideoLink:
    """Create a cryptographically random private video link for a specific client."""
    settings = get_site_settings()
    threshold = (
        int(completion_threshold)
        if completion_threshold is not None
        else int(settings.completion_percentage or 90)
    )
    threshold = max(50, min(100, threshold))

    client = get_or_create_client(
        client_id=client_id,
        name=client_name,
        phone=client_phone,
        external_client_id=external_client_id,
        notes=notes,
    )

    exp_utc = ensure_utc(expires_at)
    if exp_utc is None or exp_utc <= utcnow():
        exp_utc = utcnow() + timedelta(days=int(settings.default_expiry_days or 7))

    link = PrivateVideoLink(
        token=generate_secure_token(),
        video_id=video.id,
        client_id=client.id,
        access_type=(
            access_type
            if access_type in {AccessType.ONE_TIME.value, AccessType.MULTI_WATCH.value}
            else AccessType.ONE_TIME.value
        ),
        status=LinkStatus.ACTIVE.value,
        completion_threshold=threshold,
        expires_at=exp_utc,
        parent_link_id=parent_link_id,
        reset_count=reset_count,
    )
    db.session.add(link)
    db.session.flush()

    action_label = (
        f"Private link reissued for {client.name} ({video.title})"
        if log_action == "LINK_RESET"
        else f"Private link generated for {client.name} ({video.title})"
    )
    log_activity(
        log_action,
        action_label,
        class_id=video.class_id,
        video_id=video.id,
        client_id=client.id,
        link_id=link.id,
    )
    db.session.commit()
    return link


def validate_link_status_for_intro(token: str) -> tuple[str, PrivateVideoLink | None]:
    """Validate a private token for the Introduction Page without starting playback yet."""
    link = PrivateVideoLink.query.filter_by(token=token).first()
    if link is None:
        return ("INVALID", None)

    now = utcnow()
    if link.status == LinkStatus.REVOKED.value:
        return ("REVOKED", link)
    if link.status == LinkStatus.COMPLETED.value:
        return ("COMPLETED", link)
    if link.status == LinkStatus.EXPIRED.value or link.is_expired_now:
        if link.status != LinkStatus.EXPIRED.value:
            link.status = LinkStatus.EXPIRED.value
            for ws in link.watch_sessions.filter_by(is_active=True).all():
                ws.is_active = False
                ws.ended_at = now
            log_activity(
                "LINK_EXPIRED",
                f"Private link expired for {link.client.name} ({link.video.title})",
                class_id=link.video.class_id,
                video_id=link.video_id,
                client_id=link.client_id,
                link_id=link.id,
            )
            db.session.commit()
        return ("EXPIRED", link)

    return ("ALLOWED", link)


def evaluate_watch_access(
    token: str, *, user_agent: str = "", remote_addr: str = ""
) -> tuple[str, PrivateVideoLink | None, WatchSession | None, float]:
    """Server-side authorization & state transition when a client opens /watch/<token>."""
    link = PrivateVideoLink.query.filter_by(token=token).first()
    if link is None:
        return ("INVALID", None, None, 0.0)

    now = utcnow()

    if link.status == LinkStatus.REVOKED.value:
        return ("REVOKED", link, None, 0.0)

    if link.status == LinkStatus.COMPLETED.value:
        return ("COMPLETED", link, None, 0.0)

    if link.status == LinkStatus.EXPIRED.value or link.is_expired_now:
        if link.status != LinkStatus.EXPIRED.value:
            link.status = LinkStatus.EXPIRED.value
            for ws in link.watch_sessions.filter_by(is_active=True).all():
                ws.is_active = False
                ws.ended_at = now
            log_activity(
                "LINK_EXPIRED",
                f"Private link expired for {link.client.name} ({link.video.title})",
                class_id=link.video.class_id,
                video_id=link.video_id,
                client_id=link.client_id,
                link_id=link.id,
            )
            db.session.commit()
        return ("EXPIRED", link, None, 0.0)

    # ACTIVE or WATCHING
    max_restarts = int(current_app.config.get("MAX_SESSION_RESTARTS", 5))

    if link.status == LinkStatus.ACTIVE.value:
        link.status = LinkStatus.WATCHING.value
        link.first_opened_at = now
        link.last_activity_at = now
        log_activity(
            "VIDEO_OPENED",
            f"Client {link.client.name} started watching '{link.video.title}'",
            class_id=link.video.class_id,
            video_id=link.video_id,
            client_id=link.client_id,
            link_id=link.id,
        )
    elif link.status == LinkStatus.WATCHING.value:
        # Interruption recovery: allow resuming if interrupted before completion,
        # while capping repeated restarts to prevent one-time watch abuse.
        if link.access_type == AccessType.ONE_TIME.value:
            link.restart_count += 1
            if link.restart_count > max_restarts:
                link.status = LinkStatus.COMPLETED.value
                link.completed_at = now
                for ws in link.watch_sessions.filter_by(is_active=True).all():
                    ws.is_active = False
                    ws.ended_at = now
                log_activity(
                    "VIDEO_COMPLETED",
                    f"Session limit reached for {link.client.name} ({link.video.title}); marked completed",
                    class_id=link.video.class_id,
                    video_id=link.video_id,
                    client_id=link.client_id,
                    link_id=link.id,
                )
                db.session.commit()
                return ("COMPLETED", link, None, 0.0)
        link.last_activity_at = now

    # Deactivate prior open sessions so only the current active watch session can stream/report
    for old_ws in link.watch_sessions.filter_by(is_active=True).all():
        old_ws.is_active = False
        old_ws.ended_at = now

    watch_session = WatchSession(
        link_id=link.id,
        session_token=generate_secure_token(),
        started_at=now,
        last_heartbeat_at=now,
        max_position_seconds=link.max_position_seconds,
        duration_seconds=float(link.video.duration_seconds or 0),
        progress_pct=link.max_progress_pct,
        user_agent_hash=_hash_client_meta(user_agent),
        ip_hash=_hash_client_meta(remote_addr),
        is_active=True,
    )
    db.session.add(watch_session)
    db.session.commit()

    resume_at = float(link.max_position_seconds or 0.0)
    return ("ALLOWED", link, watch_session, resume_at)


def record_watch_progress(
    *,
    token: str,
    session_token: str,
    current_time: float,
    duration: float,
    delta_seconds: float = 0.0,
    ended: bool = False,
) -> tuple[dict, int]:
    """Server-side playback heartbeat handler enforcing one-time completion."""
    link = PrivateVideoLink.query.filter_by(token=token).first()
    if link is None:
        return ({"error": "Invalid link", "status": "INVALID", "completed": False}, 404)

    now = utcnow()

    if link.status == LinkStatus.REVOKED.value:
        return ({"error": "Link revoked", "status": "REVOKED", "completed": True}, 403)

    if link.status == LinkStatus.COMPLETED.value:
        return (
            {
                "status": LinkStatus.COMPLETED.value,
                "completed": True,
                "progress_pct": link.max_progress_pct,
            },
            200,
        )

    if link.is_expired_now or link.status == LinkStatus.EXPIRED.value:
        link.status = LinkStatus.EXPIRED.value
        db.session.commit()
        return ({"error": "Link expired", "status": "EXPIRED", "completed": True}, 403)

    watch_session = WatchSession.query.filter_by(
        link_id=link.id, session_token=session_token, is_active=True
    ).first()
    if watch_session is None:
        return (
            {
                "error": "Watch session is no longer active. Please reload or contact instructor.",
                "status": "SESSION_SUPERSEDED",
                "completed": False,
            },
            409,
        )

    safe_duration = max(0.0, float(duration or 0.0))
    safe_time = max(0.0, float(current_time or 0.0))
    safe_delta = max(0.0, min(30.0, float(delta_seconds or 0.0)))

    if safe_duration > 0 and not link.video.duration_seconds:
        link.video.duration_seconds = int(round(safe_duration))

    if safe_duration > 0:
        progress_pct = min(100.0, (safe_time / safe_duration) * 100.0)
    elif ended:
        progress_pct = 100.0
    else:
        progress_pct = link.max_progress_pct

    if ended:
        progress_pct = 100.0

    watch_session.last_heartbeat_at = now
    watch_session.duration_seconds = safe_duration or watch_session.duration_seconds
    watch_session.max_position_seconds = max(watch_session.max_position_seconds, safe_time)
    watch_session.progress_pct = max(watch_session.progress_pct, progress_pct)
    watch_session.watched_seconds += safe_delta

    link.last_activity_at = now
    link.max_position_seconds = max(link.max_position_seconds, safe_time)
    link.max_progress_pct = max(link.max_progress_pct, progress_pct)
    link.cumulative_watched_seconds += safe_delta

    # Server-side completion enforcement (never trusts client-only checks alone)
    threshold = float(link.completion_threshold or 90)
    abuse_watch_cap = (
        link.access_type == AccessType.ONE_TIME.value
        and safe_duration > 10.0
        and link.cumulative_watched_seconds >= (safe_duration * 1.5)
    )
    should_complete = (
        link.access_type == AccessType.ONE_TIME.value
        and (ended or link.max_progress_pct >= threshold or abuse_watch_cap)
    )

    if should_complete:
        link.status = LinkStatus.COMPLETED.value
        link.completed_at = now
        link.max_progress_pct = max(link.max_progress_pct, 100.0 if ended else threshold)
        for ws in link.watch_sessions.filter_by(is_active=True).all():
            ws.is_active = False
            ws.ended_at = now
        log_activity(
            "VIDEO_COMPLETED",
            f"{link.client.name} completed '{link.video.title}'",
            class_id=link.video.class_id,
            video_id=link.video_id,
            client_id=link.client_id,
            link_id=link.id,
        )

    db.session.commit()

    return (
        {
            "status": link.status,
            "completed": link.status == LinkStatus.COMPLETED.value,
            "progress_pct": round(link.max_progress_pct, 1),
        },
        200,
    )


def revoke_private_link(link: PrivateVideoLink) -> None:
    """Immediately revoke a private link so it cannot be watched."""
    now = utcnow()
    link.status = LinkStatus.REVOKED.value
    link.revoked_at = now
    for ws in link.watch_sessions.filter_by(is_active=True).all():
        ws.is_active = False
        ws.ended_at = now
    log_activity(
        "LINK_REVOKED",
        f"Private link revoked for {link.client.name} ({link.video.title})",
        class_id=link.video.class_id,
        video_id=link.video_id,
        client_id=link.client_id,
        link_id=link.id,
    )
    db.session.commit()


def reset_reissue_private_link(
    old_link: PrivateVideoLink, *, expiry_days: int | None = None
) -> PrivateVideoLink:
    """Invalidate the old link and issue a brand-new ACTIVE private link for the same client/video."""
    settings = get_site_settings()
    now = utcnow()

    old_link.status = LinkStatus.REVOKED.value
    old_link.revoked_at = now
    for ws in old_link.watch_sessions.filter_by(is_active=True).all():
        ws.is_active = False
        ws.ended_at = now

    days = int(expiry_days if expiry_days is not None else (settings.default_expiry_days or 7))
    new_expiry = now + timedelta(days=max(1, days))

    return create_private_link(
        video=old_link.video,
        client_id=old_link.client_id,
        expires_at=new_expiry,
        access_type=old_link.access_type,
        completion_threshold=old_link.completion_threshold,
        parent_link_id=old_link.id,
        reset_count=old_link.reset_count + 1,
        log_action="LINK_RESET",
    )
