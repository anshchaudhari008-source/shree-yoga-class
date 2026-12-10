"""ActivityLog model for auditing admin actions and client playback events."""

from __future__ import annotations

from models import db, utcnow


class ActivityLog(db.Model):
    """Audit trail displayed in the dashboard Recent Activity feed and analytics."""

    __tablename__ = "activity_logs"

    id = db.Column(db.Integer, primary_key=True)
    action_type = db.Column(db.String(50), nullable=False, index=True)
    message = db.Column(db.String(280), nullable=False)
    class_id = db.Column(
        db.Integer, db.ForeignKey("yoga_classes.id", ondelete="SET NULL"), nullable=True
    )
    video_id = db.Column(
        db.Integer, db.ForeignKey("videos.id", ondelete="SET NULL"), nullable=True
    )
    client_id = db.Column(
        db.Integer, db.ForeignKey("clients.id", ondelete="SET NULL"), nullable=True
    )
    link_id = db.Column(
        db.Integer,
        db.ForeignKey("private_video_links.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )
