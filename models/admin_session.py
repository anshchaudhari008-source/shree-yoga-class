"""Server-side AdminSession model for per-device session tracking and revocation."""

from __future__ import annotations

import hashlib

from models import db, utcnow


class AdminSession(db.Model):
    """Represents an authenticated server-side admin session for a specific browser/device."""

    __tablename__ = "admin_sessions"

    id = db.Column(db.Integer, primary_key=True)
    admin_id = db.Column(
        db.Integer,
        db.ForeignKey("admins.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    session_token = db.Column(db.String(128), unique=True, nullable=False, index=True)
    user_agent_hash = db.Column(db.String(64), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    last_seen_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    expires_at = db.Column(db.DateTime(timezone=True), nullable=False, index=True)
    is_revoked = db.Column(db.Boolean, nullable=False, default=False, index=True)

    @staticmethod
    def hash_user_agent(ua: str | None) -> str:
        return hashlib.sha256((ua or "").encode("utf-8")).hexdigest()
