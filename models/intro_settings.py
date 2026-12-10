"""Editable Private Link Introduction Page settings stored permanently in database."""

from __future__ import annotations

import json

from models import db, utcnow

DEFAULT_QUALIFICATIONS = [
    "Yoga Instructor",
    "Power Yoga Instructor",
    "Face Yoga Instructor",
]

DEFAULT_ABOUT_ME = (
    "Namaste! I am Bhagyashree Nirmala Rajaram Gunjal, a dedicated Yoga, Power Yoga, "
    "and Face Yoga Instructor committed to helping you build strength, flexibility, "
    "radiance, and inner peace from the comfort of your home."
)

DEFAULT_DESCRIPTION = (
    "Find a quiet, comfortable space with your yoga mat ready. Take a few slow, deep "
    "breaths and follow each posture mindfully at your own pace."
)


class IntroPageSettings(db.Model):
    """Singleton database configuration for the Client Private Link Introduction Page."""

    __tablename__ = "intro_page_settings"

    id = db.Column(db.Integer, primary_key=True)
    photo_path = db.Column(
        db.String(255), nullable=False, default="assets/images/owner.jpg"
    )
    brand_name = db.Column(db.String(140), nullable=False, default="Shree Yoga Class")
    owner_name = db.Column(
        db.String(160), nullable=False, default="Bhagyashree Nirmala Rajaram Gunjal"
    )
    qualifications_json = db.Column(
        db.Text, nullable=False, default=lambda: json.dumps(DEFAULT_QUALIFICATIONS)
    )
    mobile_number = db.Column(db.String(30), nullable=False, default="7977239767")
    welcome_message = db.Column(
        db.String(240),
        nullable=False,
        default="Welcome to Your Personal Yoga Session",
    )
    about_me = db.Column(db.Text, nullable=False, default=DEFAULT_ABOUT_ME)
    description = db.Column(db.Text, nullable=False, default=DEFAULT_DESCRIPTION)
    button_text = db.Column(db.String(80), nullable=False, default="Watch Your Video")
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    @property
    def qualifications(self) -> list[str]:
        try:
            items = json.loads(self.qualifications_json or "[]")
            if isinstance(items, list):
                return [str(x).strip() for x in items if str(x).strip()]
        except (ValueError, TypeError):
            pass
        return list(DEFAULT_QUALIFICATIONS)

    @qualifications.setter
    def qualifications(self, items: list[str]) -> None:
        cleaned = [str(x).strip() for x in (items or []) if str(x).strip()]
        self.qualifications_json = json.dumps(cleaned)
