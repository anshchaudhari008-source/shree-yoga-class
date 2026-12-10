"""Service helpers for the editable Private Link Introduction Page."""

from __future__ import annotations

import mimetypes
import secrets
from pathlib import Path

from flask import current_app, url_for
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from models import IntroPageSettings, db
from models.intro_settings import (
    DEFAULT_ABOUT_ME,
    DEFAULT_DESCRIPTION,
    DEFAULT_QUALIFICATIONS,
)
from services.storage_service import (
    IMAGE_SIGNATURES,
    StorageValidationError,
    is_supabase_configured,
    upload_stream_to_supabase,
)


def get_intro_settings() -> IntroPageSettings:
    """Fetch or initialize the persistent singleton IntroPageSettings row."""
    intro = IntroPageSettings.query.first()
    if intro is None:
        intro = IntroPageSettings(
            photo_path="assets/images/owner.jpg",
            brand_name=current_app.config.get("SITE_NAME", "Shree Yoga Class"),
            owner_name=current_app.config.get(
                "INSTRUCTOR_NAME", "Bhagyashree Nirmala Rajaram Gunjal"
            ),
            mobile_number=current_app.config.get("CONTACT_PHONE", "7977239767"),
            welcome_message="Welcome to Your Personal Yoga Session",
            about_me=DEFAULT_ABOUT_ME,
            description=DEFAULT_DESCRIPTION,
            button_text="Watch Your Video",
        )
        intro.qualifications = list(DEFAULT_QUALIFICATIONS)
        db.session.add(intro)
        db.session.commit()
    return intro


def save_intro_photo(file_storage: FileStorage | None) -> str | None:
    """Validate and save a replacement owner photo in INTRO_MEDIA_DIR."""
    if file_storage is None or not file_storage.filename:
        return None

    safe_name = secure_filename(file_storage.filename)
    ext = safe_name.rsplit(".", 1)[1].lower().strip() if "." in safe_name else ""
    allowed = current_app.config.get("ALLOWED_IMAGE_EXTENSIONS", {"png", "jpg", "jpeg", "webp"})
    if ext not in allowed:
        raise StorageValidationError(
            f"Unsupported image format '.{ext or '?'}'. Allowed: PNG, JPG, JPEG, WebP."
        )

    stream = file_storage.stream
    stream.seek(0, 2)
    size_bytes = stream.tell()
    stream.seek(0)
    header = stream.read(16)
    stream.seek(0)

    max_mb = int(current_app.config.get("MAX_THUMBNAIL_UPLOAD_MB", 10))
    if size_bytes <= 0 or size_bytes > max_mb * 1024 * 1024:
        raise StorageValidationError(f"Photo must be between 1 byte and {max_mb} MB.")

    if not any(header.startswith(sig) for sig in IMAGE_SIGNATURES):
        raise StorageValidationError("Uploaded file is not a valid PNG, JPEG, or WebP image.")

    stored_name = f"{secrets.token_hex(12)}_{safe_name}"
    if current_app.config.get("VIDEO_STORAGE_PROVIDER") == "supabase" and is_supabase_configured():
        mime_type = mimetypes.guess_type(safe_name)[0] or "image/jpeg"
        upload_stream_to_supabase(f"intro/{stored_name}", file_storage.stream, mime_type)
        return f"uploads/intro/{stored_name}"

    intro_dir = Path(current_app.config["INTRO_MEDIA_DIR"])
    intro_dir.mkdir(parents=True, exist_ok=True)
    dest = intro_dir / stored_name
    file_storage.save(dest)
    return f"uploads/intro/{stored_name}"


def resolve_intro_photo_url(photo_path: str | None) -> str:
    """Resolve the public-for-client URL of the owner photo."""
    target = (photo_path or "").strip() or "assets/images/owner.jpg"
    if target.startswith("uploads/intro/"):
        fname = target.split("uploads/intro/", 1)[1]
        return url_for("watch.serve_intro_photo", filename=fname)
    return url_for("static", filename=target)
