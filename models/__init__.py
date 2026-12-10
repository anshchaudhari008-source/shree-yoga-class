"""SQLAlchemy extension and model exports."""

from __future__ import annotations

from datetime import datetime, timezone

from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def utcnow() -> datetime:
    """Return timezone-aware UTC datetime for database timestamps."""
    return datetime.now(timezone.utc)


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
