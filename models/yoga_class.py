"""Yoga class category model."""

from __future__ import annotations

from models import db, utcnow


class YogaClass(db.Model):
    """Yoga class category (starts with 6 core categories, extensible by admin)."""

    __tablename__ = "yoga_classes"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(140), unique=True, nullable=False, index=True)
    slug = db.Column(db.String(160), unique=True, nullable=False, index=True)
    description = db.Column(db.Text, nullable=True)
    thumbnail_path = db.Column(db.String(255), nullable=True)
    status = db.Column(db.String(20), nullable=False, default="active")
    sort_order = db.Column(db.Integer, nullable=False, default=100)
    is_default = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    videos = db.relationship(
        "Video",
        back_populates="yoga_class",
        cascade="all, delete-orphan",
        lazy="dynamic",
    )

    @property
    def video_count(self) -> int:
        return self.videos.count()
