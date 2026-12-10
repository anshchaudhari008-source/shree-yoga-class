"""Client model (no login account; tracked for private link assignment)."""

from __future__ import annotations

from models import db, utcnow


class Client(db.Model):
    """Client receiving private one-time yoga video links via WhatsApp."""

    __tablename__ = "clients"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(140), nullable=False, index=True)
    phone = db.Column(db.String(30), nullable=False, index=True)
    external_client_id = db.Column(db.String(80), nullable=True, index=True)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    private_links = db.relationship(
        "PrivateVideoLink",
        back_populates="client",
        cascade="all, delete-orphan",
        lazy="dynamic",
    )
