"""Dashboard & Analytics aggregation queries."""

from __future__ import annotations

from sqlalchemy import func

from models import Client, PrivateVideoLink, Video, YogaClass, db
from models.private_link import LinkStatus
from services.activity_service import get_recent_activity
from services.link_service import sync_expired_links


def get_dashboard_stats() -> dict:
    """Compute core summary counts for Dashboard and Analytics."""
    sync_expired_links()

    total_videos = Video.query.count()
    total_clients = Client.query.count()
    total_links = PrivateVideoLink.query.count()
    active_links = PrivateVideoLink.query.filter(
        PrivateVideoLink.status.in_([LinkStatus.ACTIVE.value, LinkStatus.WATCHING.value])
    ).count()
    watching_links = PrivateVideoLink.query.filter_by(
        status=LinkStatus.WATCHING.value
    ).count()
    completed_links = PrivateVideoLink.query.filter_by(
        status=LinkStatus.COMPLETED.value
    ).count()
    expired_links = PrivateVideoLink.query.filter_by(
        status=LinkStatus.EXPIRED.value
    ).count()
    revoked_links = PrivateVideoLink.query.filter_by(
        status=LinkStatus.REVOKED.value
    ).count()

    return {
        "total_videos": total_videos,
        "total_clients": total_clients,
        "total_links": total_links,
        "active_links": active_links,
        "watching_links": watching_links,
        "used_links": completed_links,
        "completed_links": completed_links,
        "expired_links": expired_links,
        "revoked_links": revoked_links,
    }


def get_analytics_breakdown() -> dict:
    """Return full analytics dataset: KPIs, most viewed classes, most used videos, recent logs."""
    stats = get_dashboard_stats()

    # Most viewed classes (ordered by total links & completed views)
    class_rows = (
        db.session.query(
            YogaClass,
            func.count(PrivateVideoLink.id).label("link_count"),
        )
        .outerjoin(Video, Video.class_id == YogaClass.id)
        .outerjoin(PrivateVideoLink, PrivateVideoLink.video_id == Video.id)
        .group_by(YogaClass.id)
        .order_by(func.count(PrivateVideoLink.id).desc(), YogaClass.sort_order.asc())
        .all()
    )
    most_viewed_classes = [
        {
            "yoga_class": yc,
            "video_count": yc.video_count,
            "link_count": int(cnt or 0),
        }
        for yc, cnt in class_rows
    ]

    # Most used videos
    video_rows = (
        db.session.query(
            Video,
            func.count(PrivateVideoLink.id).label("link_count"),
        )
        .outerjoin(PrivateVideoLink, PrivateVideoLink.video_id == Video.id)
        .group_by(Video.id)
        .order_by(func.count(PrivateVideoLink.id).desc(), Video.created_at.desc())
        .limit(8)
        .all()
    )
    most_used_videos = [
        {"video": vid, "link_count": int(cnt or 0)} for vid, cnt in video_rows
    ]

    return {
        "stats": stats,
        "most_viewed_classes": most_viewed_classes,
        "most_used_videos": most_used_videos,
        "recent_activity": get_recent_activity(limit=20),
    }
