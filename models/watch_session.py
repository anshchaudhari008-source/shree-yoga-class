"""WatchSession model tracking playback heartbeats and interruption recovery."""

from __future__ import annotations

from models import db, utcnow


class WatchSession(db.Model):
    """Tracks an individual viewing attempt for a PrivateVideoLink."""

    __tablename__ = "watch_sessions"

    id = db.Column(db.Integer, primary_key=True)
    link_id = db.Column(
        db.Integer,
        db.ForeignKey("private_video_links.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    session_token = db.Column(db.String(128), unique=True, nullable=False, index=True)
    started_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    last_heartbeat_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    ended_at = db.Column(db.DateTime(timezone=True), nullable=True)

    max_position_seconds = db.Column(db.Float, nullable=False, default=0.0)
    duration_seconds = db.Column(db.Float, nullable=False, default=0.0)
    progress_pct = db.Column(db.Float, nullable=False, default=0.0)
    watched_seconds = db.Column(db.Float, nullable=False, default=0.0)

    user_agent_hash = db.Column(db.String(64), nullable=True)
    ip_hash = db.Column(db.String(64), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    link = db.relationship("PrivateVideoLink", back_populates="watch_sessions")
