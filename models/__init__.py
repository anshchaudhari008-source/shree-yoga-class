"""SQLAlchemy extension and model exports."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()
IST = timezone(timedelta(hours=5, minutes=30), "IST")


def utcnow() -> datetime:
    """Return timezone-aware UTC datetime for database timestamps."""
    return datetime.now(timezone.utc)


def to_ist(dt: datetime | None) -> datetime | None:
    """Convert a UTC (or naive-UTC) datetime to Indian Standard Time (IST, UTC+05:30)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST)


from models.activity_log import ActivityLog  # noqa: E402, F401
from models.admin import Admin  # noqa: E402, F401
from models.admin_session import AdminSession  # noqa: E402, F401
from models.client import Client  # noqa: E402, F401
from models.intro_settings import IntroPageSettings  # noqa: E402, F401
from models.private_link import LinkStatus, PrivateVideoLink  # noqa: E402, F401
from models.site_settings import SiteSettings  # noqa: E402, F401
from models.video import Video  # noqa: E402, F401
from models.watch_session import WatchSession  # noqa: E402, F401
from models.yoga_class import YogaClass  # noqa: E402, F401
