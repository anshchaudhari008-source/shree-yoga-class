"""Admin user model with password hashing and session invalidation support."""

from __future__ import annotations

from werkzeug.security import check_password_hash, generate_password_hash

from models import db, utcnow


class Admin(db.Model):
    """Single administrator/instructor account for Shree Yoga Class."""

    __tablename__ = "admins"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email = db.Column(db.String(160), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    full_name = db.Column(
        db.String(160),
        nullable=False,
        default="Bhagyashree Nirmala Rajaram Gunjal",
    )
    qualification = db.Column(
        db.String(200),
        nullable=False,
        default="Yoga Instructor, Power Yoga Instructor & Face Yoga Instructor",
    )
    phone = db.Column(db.String(30), nullable=False, default="7977239767")
    # Incrementing session_version invalidates all active admin sessions immediately
    session_version = db.Column(db.Integer, nullable=False, default=1)
    last_login_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    def set_password(self, raw_password: str) -> None:
        self.password_hash = generate_password_hash(raw_password, method="scrypt")

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)

    def invalidate_all_sessions(self) -> None:
        self.session_version += 1
