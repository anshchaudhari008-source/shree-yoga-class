"""Admin private video link generation, management, WhatsApp sharing, and reset routes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from flask import Blueprint, flash, redirect, render_template, request, url_for
from sqlalchemy import func

from models import IST, Client, PrivateVideoLink, Video, db, utcnow
from models.private_link import AccessType, LinkStatus
from services.auth_service import admin_required, get_current_admin, get_site_settings
from services.link_service import (
    build_default_whatsapp_message,
    build_private_watch_url,
    build_whatsapp_share_url,
    create_private_link,
    reset_reissue_private_link,
    revoke_private_link,
    sync_expired_links,
)

links_bp = Blueprint("links", __name__, url_prefix="/admin/links")


def _compute_expiry(preset: str, custom_raw: str | None) -> datetime:
    now = utcnow()
    preset_days = {"1": 1, "3": 3, "7": 7, "15": 15, "30": 30}
    if preset in preset_days:
        return now + timedelta(days=preset_days[preset])
    if preset == "custom" and custom_raw:
        try:
            dt = datetime.fromisoformat(custom_raw.strip())
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=IST)
            dt = dt.astimezone(timezone.utc)
            if dt > now:
                return dt
        except ValueError:
            pass
    settings = get_site_settings()
    return now + timedelta(days=int(settings.default_expiry_days or 7))


@links_bp.route("/")
@admin_required
def list_links():
    sync_expired_links()
    status_filter = request.args.get("status", "all").upper()
    search = request.args.get("q", "").strip()

    query = PrivateVideoLink.query.join(Client).join(Video)
    if status_filter in {s.value for s in LinkStatus}:
        query = query.filter(PrivateVideoLink.status == status_filter)
    else:
        status_filter = "ALL"

    if search:
        like_term = f"%{search}%"
        query = query.filter(
            (Client.name.ilike(like_term))
            | (Client.phone.ilike(like_term))
            | (Video.title.ilike(like_term))
        )

    links = query.order_by(
        PrivateVideoLink.created_at.desc(), PrivateVideoLink.id.desc()
    ).all()

    admin = get_current_admin()
    site = get_site_settings()
    link_cards = []
    for link in links:
        watch_url = build_private_watch_url(link.token)
        wa_msg = build_default_whatsapp_message(
            client_name=link.client.name,
            private_url=watch_url,
            access_type=link.access_type,
            instructor_name=admin.full_name,
            website_name=site.website_name,
        )
        link_cards.append(
            {
                "link": link,
                "watch_url": watch_url,
                "whatsapp_url": build_whatsapp_share_url(link.client.phone, wa_msg),
            }
        )

    return render_template(
        "admin/links.html",
        link_cards=link_cards,
        status_filter=status_filter,
        search=search,
    )


@links_bp.route("/generate", methods=["GET", "POST"])
@admin_required
def generate_link():
    site = get_site_settings()
    videos = (
        Video.query.filter_by(status="active")
        .order_by(Video.created_at.desc(), Video.id.desc())
        .all()
    )
    clients = Client.query.order_by(Client.name.asc(), Client.id.desc()).all()
    count_rows = (
        db.session.query(PrivateVideoLink.client_id, func.count(PrivateVideoLink.id))
        .group_by(PrivateVideoLink.client_id)
        .all()
    )
    client_link_counts = {cid: int(cnt) for cid, cnt in count_rows}

    selected_video_id = request.args.get("video_id", type=int)
    selected_client_id = request.args.get("client_id", type=int)

    if request.method == "POST":
        client_mode = request.form.get("client_mode", "").strip().lower()
        client_id = request.form.get("client_id", type=int)
        client_name = request.form.get("client_name", "").strip()
        phone = request.form.get("phone", "").strip()
        external_client_id = request.form.get("external_client_id", "").strip()
        notes = request.form.get("notes", "").strip()
        video_id = request.form.get("video_id", type=int)
        expiry_preset = request.form.get("expiry_preset", str(site.default_expiry_days or 7))
        custom_expiry = request.form.get("custom_expiry", "").strip()
        access_type = request.form.get(
            "access_type",
            AccessType.ONE_TIME.value if site.default_one_time else AccessType.MULTI_WATCH.value,
        )

        video = db.session.get(Video, video_id) if video_id else None
        using_existing = bool(client_id) and client_mode != "new"
        selected_client = db.session.get(Client, client_id) if using_existing else None

        if using_existing and selected_client is None:
            flash("Selected client was not found. Please pick a client or add a new one.", "error")
            return (
                render_template(
                    "admin/generate_link.html",
                    videos=videos,
                    clients=clients,
                    client_link_counts=client_link_counts,
                    selected_video_id=video_id or selected_video_id,
                    selected_client_id=selected_client_id,
                    site=site,
                ),
                400,
            )

        if video is None or (not using_existing and (not client_name or not phone)):
            flash(
                "Please select an existing client (or enter a new client's name and phone) and choose a video.",
                "error",
            )
            return (
                render_template(
                    "admin/generate_link.html",
                    videos=videos,
                    clients=clients,
                    client_link_counts=client_link_counts,
                    selected_video_id=video_id or selected_video_id,
                    selected_client_id=client_id or selected_client_id,
                    site=site,
                ),
                400,
            )

        expires_at = _compute_expiry(expiry_preset, custom_expiry)
        link = create_private_link(
            video=video,
            client_id=selected_client.id if selected_client else None,
            client_name=selected_client.name if selected_client else client_name,
            client_phone=selected_client.phone if selected_client else phone,
            external_client_id=(
                selected_client.external_client_id if selected_client else (external_client_id or None)
            ),
            notes=None if selected_client else (notes or None),
            expires_at=expires_at,
            access_type=access_type,
            completion_threshold=site.completion_percentage,
        )
        flash("Private client link generated successfully.", "success")
        return redirect(url_for("links.link_detail", link_id=link.id))

    return render_template(
        "admin/generate_link.html",
        videos=videos,
        clients=clients,
        client_link_counts=client_link_counts,
        selected_video_id=selected_video_id,
        selected_client_id=selected_client_id,
        site=site,
    )


@links_bp.route("/<int:link_id>")
@admin_required
def link_detail(link_id: int):
    sync_expired_links()
    link = db.session.get(PrivateVideoLink, link_id)
    if link is None:
        flash("Private link not found.", "error")
        return redirect(url_for("links.list_links"))

    admin = get_current_admin()
    site = get_site_settings()
    watch_url = build_private_watch_url(link.token)
    whatsapp_message = build_default_whatsapp_message(
        client_name=link.client.name,
        private_url=watch_url,
        access_type=link.access_type,
        instructor_name=admin.full_name,
        website_name=site.website_name,
    )
    whatsapp_url = build_whatsapp_share_url(link.client.phone, whatsapp_message)
    sessions = link.watch_sessions.order_by(db.text("started_at DESC")).all()

    return render_template(
        "admin/link_detail.html",
        link=link,
        watch_url=watch_url,
        whatsapp_message=whatsapp_message,
        whatsapp_url=whatsapp_url,
        sessions=sessions,
    )


@links_bp.route("/<int:link_id>/revoke", methods=["POST"])
@admin_required
def revoke_link(link_id: int):
    link = db.session.get(PrivateVideoLink, link_id)
    if link is None:
        flash("Private link not found.", "error")
        return redirect(url_for("links.list_links"))

    revoke_private_link(link)
    flash(f"Private link for {link.client.name} has been revoked.", "info")
    return redirect(url_for("links.link_detail", link_id=link.id))


@links_bp.route("/<int:link_id>/reset", methods=["POST"])
@admin_required
def reset_link(link_id: int):
    link = db.session.get(PrivateVideoLink, link_id)
    if link is None:
        flash("Private link not found.", "error")
        return redirect(url_for("links.list_links"))

    new_link = reset_reissue_private_link(link)
    flash(
        f"Access reset! Old link is permanently invalid and a new private link has been issued for {new_link.client.name}.",
        "success",
    )
    return redirect(url_for("links.link_detail", link_id=new_link.id))


@links_bp.route("/<int:link_id>/delete", methods=["POST"])
@admin_required
def delete_link(link_id: int):
    """Explicit admin deletion of a private link record (never deletes the video or client)."""
    from services.activity_service import log_activity

    link = db.session.get(PrivateVideoLink, link_id)
    if link is None:
        flash("Private link not found.", "error")
        return redirect(url_for("links.list_links"))

    client_name = link.client.name
    video_title = link.video.title
    class_id = link.video.class_id
    video_id = link.video_id
    client_id = link.client_id

    db.session.delete(link)
    log_activity(
        "LINK_DELETED",
        f"Admin permanently deleted private link record for {client_name} ({video_title})",
        class_id=class_id,
        video_id=video_id,
        client_id=client_id,
    )
    db.session.commit()
    flash(f"Private link record for {client_name} deleted. Video and client records remain retained.", "info")
    return redirect(url_for("links.list_links"))
