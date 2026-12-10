"""Audit activity logging service."""

from __future__ import annotations

from models import ActivityLog, db


def log_activity(
    action_type: str,
    message: str,
    *,
    class_id: int | None = None,
    video_id: int | None = None,
    client_id: int | None = None,
    link_id: int | None = None,
    commit: bool = False,
) -> ActivityLog:
    """Create an ActivityLog entry for dashboard and analytics visibility."""
    entry = ActivityLog(
        action_type=action_type,
        message=message[:280],
        class_id=class_id,
        video_id=video_id,
        client_id=client_id,
        link_id=link_id,
    )
    db.session.add(entry)
    if commit:
        db.session.commit()
    return entry


def get_recent_activity(limit: int = 12) -> list[ActivityLog]:
    return (
        ActivityLog.query.order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
        .limit(limit)
        .all()
    )
