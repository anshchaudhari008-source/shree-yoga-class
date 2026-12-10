"""Private video link model with server-side one-time watch state machine."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum

from models import db, utcnow


class LinkStatus(str, Enum):
    ACTIVE = "ACTIVE"
    WATCHING = "WATCHING"
    COMPLETED = "COMPLETED"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"


class AccessType(str, Enum):
    ONE_TIME = "ONE_TIME"
    MULTI_WATCH = "MULTI_WATCH"


def ensure_utc(dt: datetime | None) -> datetime | None:
    """Normalize SQLite naive datetimes to UTC-aware datetimes."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class PrivateVideoLink(db.Model):
    """Cryptographically random private access link assigned to a single client and video."""

    __tablename__ = "private_video_links"

    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(128), unique=True, nullable=False, index=True)
    video_id = db.Column(
        db.Integer, db.ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    client_id = db.Column(
        db.Integer, db.ForeignKey("clients.id", ondelete="CASCADE"), nullable=False, index=True
    )
    access_type = db.Column(
        db.String(30), nullable=False, default=AccessType.ONE_TIME.value
    )
    status = db.Column(
        db.String(20), nullable=False, default=LinkStatus.ACTIVE.value, index=True
    )
    completion_threshold = db.Column(db.Integer, nullable=False, default=90)

    expires_at = db.Column(db.DateTime(timezone=True), nullable=False, index=True)
    first_opened_at = db.Column(db.DateTime(timezone=True), nullable=True)
    last_activity_at = db.Column(db.DateTime(timezone=True), nullable=True)
    completed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    revoked_at = db.Column(db.DateTime(timezone=True), nullable=True)

    max_progress_pct = db.Column(db.Float, nullable=False, default=0.0)
    max_position_seconds = db.Column(db.Float, nullable=False, default=0.0)
    cumulative_watched_seconds = db.Column(db.Float, nullable=False, default=0.0)
    restart_count = db.Column(db.Integer, nullable=False, default=0)
    reset_count = db.Column(db.Integer, nullable=False, default=0)
    parent_link_id = db.Column(
        db.Integer, db.ForeignKey("private_video_links.id", ondelete="SET NULL"), nullable=True
    )
    is_sample = db.Column(db.Boolean, nullable=False, default=False)

    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    video = db.relationship("Video", back_populates="private_links")
    client = db.relationship("Client", back_populates="private_links")
    watch_sessions = db.relationship(
        "WatchSession",
        back_populates="link",
        cascade="all, delete-orphan",
        lazy="dynamic",
    )

    @property
    def is_expired_now(self) -> bool:
        exp = ensure_utc(self.expires_at)
        return exp is not None and exp <= utcnow()

    @property
    def effective_status(self) -> str:
        """Compute current status taking expiry into account."""
        if self.status in {LinkStatus.COMPLETED.value, LinkStatus.REVOKED.value, LinkStatus.EXPIRED.value}:
            return self.status
        if self.is_expired_now:
            return LinkStatus.EXPIRED.value
        return self.status
