"""Private yoga video model."""

from __future__ import annotations

from models import db, utcnow


class Video(db.Model):
    """Private video belonging to a yoga class."""

    __tablename__ = "videos"

    id = db.Column(db.Integer, primary_key=True)
    class_id = db.Column(
        db.Integer, db.ForeignKey("yoga_classes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title = db.Column(db.String(180), nullable=False, index=True)
    description = db.Column(db.Text, nullable=True)
    thumbnail_path = db.Column(db.String(255), nullable=True)
    storage_provider = db.Column(db.String(40), nullable=False, default="local")
    # For local storage: filename inside private uploads/videos/. For Cloudflare Stream: video UID.
    storage_key = db.Column(db.String(255), nullable=False)
    original_filename = db.Column(db.String(255), nullable=True)
    duration_seconds = db.Column(db.Integer, nullable=True)
    file_size_bytes = db.Column(db.BigInteger, nullable=True)
    mime_type = db.Column(db.String(80), nullable=False, default="video/mp4")
    status = db.Column(db.String(20), nullable=False, default="active")
    is_sample = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    yoga_class = db.relationship("YogaClass", back_populates="videos")
    private_links = db.relationship(
        "PrivateVideoLink",
        back_populates="video",
        cascade="all, delete-orphan",
        lazy="dynamic",
    )

    @property
    def formatted_duration(self) -> str:
        if not self.duration_seconds or self.duration_seconds <= 0:
            return "—"
        mins, secs = divmod(int(self.duration_seconds), 60)
        hours, mins = divmod(mins, 60)
        if hours:
            return f"{hours}:{mins:02d}:{secs:02d}"
        return f"{mins}:{secs:02d}"

    @property
    def link_count(self) -> int:
        return self.private_links.count()
