"""SiteSettings model storing editable website & default link preferences."""

from __future__ import annotations

from models import db, utcnow


class SiteSettings(db.Model):
    """Single-row configuration table editable from the Admin Settings page."""

    __tablename__ = "site_settings"

    id = db.Column(db.Integer, primary_key=True)
    website_name = db.Column(db.String(140), nullable=False, default="Shree Yoga Class")
    contact_number = db.Column(db.String(30), nullable=False, default="7977239767")
    logo_path = db.Column(db.String(255), nullable=False, default="images/logo.png")
    default_expiry_days = db.Column(db.Integer, nullable=False, default=7)
    default_one_time = db.Column(db.Boolean, nullable=False, default=True)
    completion_percentage = db.Column(db.Integer, nullable=False, default=90)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
