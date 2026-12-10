"""Admin permanent client management, search, and private-link history routes."""

from __future__ import annotations

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from sqlalchemy import func

from models import Client, PrivateVideoLink, db
from services.activity_service import log_activity
from services.auth_service import admin_required
from services.link_service import (
    build_private_watch_url,
    find_existing_client,
    normalize_lookup_phone,
    sync_expired_links,
)

clients_bp = Blueprint("clients", __name__, url_prefix="/admin/clients")


def _build_client_summaries(clients: list[Client]) -> list[dict]:
    if not clients:
        return []

    client_ids = [c.id for c in clients]
    count_rows = (
        db.session.query(PrivateVideoLink.client_id, func.count(PrivateVideoLink.id))
        .filter(PrivateVideoLink.client_id.in_(client_ids))
        .group_by(PrivateVideoLink.client_id)
        .all()
    )
    link_counts = {cid: int(cnt) for cid, cnt in count_rows}

    recent_links = (
        PrivateVideoLink.query.filter(PrivateVideoLink.client_id.in_(client_ids))
        .order_by(PrivateVideoLink.created_at.desc(), PrivateVideoLink.id.desc())
        .all()
    )
    latest_by_client: dict[int, PrivateVideoLink] = {}
    for link in recent_links:
        if link.client_id not in latest_by_client:
            latest_by_client[link.client_id] = link

    return [
        {
            "client": c,
            "link_count": link_counts.get(c.id, 0),
            "latest_link": latest_by_client.get(c.id),
        }
        for c in clients
    ]


@clients_bp.route("/")
@admin_required
def list_clients():
    sync_expired_links()
    search = request.args.get("q", "").strip()

    query = Client.query
    if search:
        like_term = f"%{search}%"
        query = query.filter(
            (Client.name.ilike(like_term))
            | (Client.phone.ilike(like_term))
            | (Client.external_client_id.ilike(like_term))
        )

    clients = query.order_by(Client.name.asc(), Client.id.desc()).all()
    total_clients = Client.query.count()
    client_rows = _build_client_summaries(clients)

    return render_template(
        "admin/clients.html",
        client_rows=client_rows,
        total_clients=total_clients,
        search=search,
    )


@clients_bp.route("/add", methods=["POST"])
@clients_bp.route("/new", methods=["GET", "POST"])
@admin_required
def add_client():
    if request.method == "GET":
        return redirect(url_for("clients.list_clients") + "#addClientSection")

    name = request.form.get("name", "").strip()
    phone = request.form.get("phone", "").strip()
    external_client_id = request.form.get("external_client_id", "").strip() or None
    notes = request.form.get("notes", "").strip() or None

    if not name or not phone:
        flash("Client name and mobile number are required.", "error")
        return redirect(url_for("clients.list_clients"))

    existing = find_existing_client(phone=phone, external_client_id=external_client_id)
    if existing is not None:
        flash(
            f"Client '{existing.name}' ({existing.phone}) is already saved in the database — reused existing record instead of creating a duplicate.",
            "info",
        )
        return redirect(url_for("clients.client_detail", client_id=existing.id))

    client = Client(
        name=name,
        phone=phone,
        external_client_id=external_client_id,
        notes=notes,
    )
    db.session.add(client)
    db.session.flush()
    log_activity(
        "CLIENT_CREATED",
        f"New client saved: {client.name} ({client.phone})",
        client_id=client.id,
    )
    db.session.commit()
    flash(f"Client '{client.name}' saved permanently.", "success")
    return redirect(url_for("clients.list_clients"))


@clients_bp.route("/<int:client_id>")
@admin_required
def client_detail(client_id: int):
    sync_expired_links()
    client = db.session.get(Client, client_id)
    if client is None:
        flash("Client record not found.", "error")
        return redirect(url_for("clients.list_clients"))

    links = client.private_links.order_by(
        PrivateVideoLink.created_at.desc(), PrivateVideoLink.id.desc()
    ).all()
    link_history = [
        {"link": link, "watch_url": build_private_watch_url(link.token)}
        for link in links
    ]
    return render_template(
        "admin/client_detail.html",
        client=client,
        link_history=link_history,
    )


@clients_bp.route("/<int:client_id>/edit", methods=["POST"])
@admin_required
def edit_client(client_id: int):
    client = db.session.get(Client, client_id)
    if client is None:
        flash("Client record not found.", "error")
        return redirect(url_for("clients.list_clients"))

    name = request.form.get("name", "").strip()
    phone = request.form.get("phone", "").strip()
    external_client_id = request.form.get("external_client_id", "").strip() or None
    notes = request.form.get("notes", "").strip() or None

    if not name or not phone:
        flash("Client name and mobile number are required.", "error")
        return redirect(url_for("clients.client_detail", client_id=client.id))

    norm_phone = normalize_lookup_phone(phone)
    for other in Client.query.filter(Client.id != client.id).all():
        if norm_phone and normalize_lookup_phone(other.phone) == norm_phone:
            flash(
                f"Another saved client ('{other.name}') already uses mobile number {other.phone}.",
                "error",
            )
            return redirect(url_for("clients.client_detail", client_id=client.id))
        if external_client_id and other.external_client_id == external_client_id:
            flash(
                f"Another saved client ('{other.name}') already uses Client ID '{external_client_id}'.",
                "error",
            )
            return redirect(url_for("clients.client_detail", client_id=client.id))

    client.name = name
    client.phone = phone
    client.external_client_id = external_client_id
    client.notes = notes
    log_activity(
        "CLIENT_UPDATED",
        f"Updated client record: {client.name} ({client.phone})",
        client_id=client.id,
    )
    db.session.commit()
    flash(f"Client '{client.name}' updated permanently.", "success")
    return redirect(url_for("clients.client_detail", client_id=client.id))


@clients_bp.route("/<int:client_id>/delete", methods=["POST"])
@admin_required
def delete_client(client_id: int):
    """Explicit admin deletion of a client record (uploaded video files remain untouched)."""
    client = db.session.get(Client, client_id)
    if client is None:
        flash("Client record not found.", "error")
        return redirect(url_for("clients.list_clients"))

    client_name = client.name
    client_phone = client.phone
    db.session.delete(client)
    log_activity(
        "CLIENT_DELETED",
        f"Admin permanently deleted client: {client_name} ({client_phone})",
    )
    db.session.commit()
    flash(
        f"Client '{client_name}' permanently deleted. Videos remain safely stored.",
        "info",
    )
    return redirect(url_for("clients.list_clients"))


@clients_bp.route("/search")
@admin_required
def search_clients_json():
    """Fast admin-protected JSON search endpoint for client selectors."""
    q = request.args.get("q", "").strip()
    query = Client.query
    if q:
        like_term = f"%{q}%"
        query = query.filter(
            (Client.name.ilike(like_term))
            | (Client.phone.ilike(like_term))
            | (Client.external_client_id.ilike(like_term))
        )
    matches = query.order_by(Client.name.asc(), Client.id.desc()).limit(250).all()
    summaries = _build_client_summaries(matches)
    return jsonify(
        {
            "clients": [
                {
                    "id": item["client"].id,
                    "name": item["client"].name,
                    "phone": item["client"].phone,
                    "external_client_id": item["client"].external_client_id or "",
                    "link_count": item["link_count"],
                }
                for item in summaries
            ]
        }
    )
