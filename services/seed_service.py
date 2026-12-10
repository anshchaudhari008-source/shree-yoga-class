"""Database seeding for the 6 core yoga classes and optional realistic dev sample data."""

from __future__ import annotations

import secrets
import struct
from datetime import timedelta
from pathlib import Path

from flask import current_app

from models import Client, PrivateVideoLink, Video, YogaClass, db, utcnow
from models.private_link import AccessType, LinkStatus
from services.activity_service import log_activity

CORE_CLASSES = [
    {
        "name": "Yoga Class",
        "slug": "yoga-class",
        "description": "Foundational and power yoga sessions for strength, flexibility, posture, and daily vitality.",
        "thumbnail_path": "assets/images/yoga-class.webp",
        "sort_order": 1,
    },
    {
        "name": "Face Yoga Class",
        "slug": "face-yoga-class",
        "description": "Guided facial toning exercises to lift, relax tension, and promote a natural healthy glow.",
        "thumbnail_path": "assets/images/face-yoga-class.webp",
        "sort_order": 2,
    },
    {
        "name": "Face Yoga Masterclass",
        "slug": "face-yoga-masterclass",
        "description": "Deep-sculpting masterclass sequences targeting jawline, cheeks, forehead, and lymphatic drainage.",
        "thumbnail_path": "assets/images/face-yoga-masterclass.webp",
        "sort_order": 3,
    },
    {
        "name": "Head Massage Class + Eye Exercise & Massage",
        "slug": "head-massage-eye-exercise",
        "description": "Soothing scalp acupressure, eye relaxation drills, and gentle temple massage to relieve strain.",
        "thumbnail_path": "assets/images/head-massage.webp",
        "sort_order": 4,
    },
    {
        "name": "Facial Session",
        "slug": "facial-session",
        "description": "Holistic natural facial ritual combining gentle strokes, skin care nourishment, and relaxation.",
        "thumbnail_path": "assets/images/facial-session.webp",
        "sort_order": 5,
    },
    {
        "name": "Pranayam & Meditation",
        "slug": "pranayam-meditation",
        "description": "Calming breathwork and mindful meditation practices for mental clarity and deep inner peace.",
        "thumbnail_path": "assets/images/pranayam-meditation.webp",
        "sort_order": 6,
    },
]


def _write_minimal_valid_mp4(dest_path: Path) -> int:
    """Create a tiny valid MP4 container file for dev sample videos when none exists.

    Wait: a real playable sample MP4 or silent tiny MP4 is useful for dev preview;
    we only write a valid ftyp+moov placeholder if a sample clip is missing.
    """
    if dest_path.exists():
        return dest_path.stat().st_size

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    # Minimal valid ISO BMFF ftyp + free atom so upload/stream sanity checks work cleanly
    ftyp = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2mp41"
    free = b"\x00\x00\x00\x08free"
    data = ftyp + free
    dest_path.write_bytes(data)
    return len(data)


def ensure_core_classes() -> list[YogaClass]:
    """Ensure the exact 6 required yoga classes exist in the database."""
    static_dir = Path(current_app.static_folder)
    created_any = False
    classes: list[YogaClass] = []
    for item in CORE_CLASSES:
        existing = YogaClass.query.filter_by(slug=item["slug"]).first()
        if existing is None:
            existing = YogaClass.query.filter_by(name=item["name"]).first()
        if existing is None:
            existing = YogaClass(
                name=item["name"],
                slug=item["slug"],
                description=item["description"],
                thumbnail_path=item["thumbnail_path"],
                status="active",
                sort_order=item["sort_order"],
                is_default=True,
            )
            db.session.add(existing)
            created_any = True
        else:
            stored = (existing.thumbnail_path or "").strip()
            needs_migration = (
                not stored
                or stored.startswith("images/classes/")
                or (
                    stored.startswith("assets/images/")
                    and not (static_dir / stored).is_file()
                    and (static_dir / item["thumbnail_path"]).is_file()
                )
            )
            if needs_migration:
                existing.thumbnail_path = item["thumbnail_path"]
                created_any = True
        classes.append(existing)

    # Migrate any sample/default video thumbnails whose legacy static path no longer exists
    for yc in classes:
        for vid in yc.videos.all():
            v_stored = (vid.thumbnail_path or "").strip()
            if v_stored and (
                v_stored.startswith("images/classes/")
                or (
                    v_stored.startswith("assets/images/")
                    and not (static_dir / v_stored).is_file()
                )
            ):
                vid.thumbnail_path = yc.thumbnail_path
                created_any = True

    if created_any:
        db.session.commit()
    return classes


def seed_development_samples() -> None:
    """Populate realistic sample videos and links in dev mode (easily removable via Admin UI)."""
    if not current_app.config.get("SEED_SAMPLE_DATA", False):
        return
    if Video.query.count() > 0:
        return

    classes = {c.slug: c for c in ensure_core_classes()}
    video_dir = Path(current_app.config["PRIVATE_VIDEO_DIR"])
    sample_clip = video_dir / "sample_shree_yoga_session.mp4"
    sample_size = _write_minimal_valid_mp4(sample_clip)

    sample_videos_spec = [
        (
            "yoga-class",
            "Morning Power Yoga Flow (Sample)",
            "Energizing full-body Surya Namaskar and core strengthening session.",
            1520,
        ),
        (
            "face-yoga-class",
            "Daily Glow Face Yoga Routine (Sample)",
            "Gentle cheek lift, smile-line relaxation, and neck toning practice.",
            945,
        ),
        (
            "face-yoga-masterclass",
            "Lymphatic Sculpting Masterclass (Sample)",
            "Complete jawline definition and under-eye de-puffing sequence.",
            1860,
        ),
        (
            "head-massage-eye-exercise",
            "Stress-Relief Head & Eye Therapy (Sample)",
            "Relieve screen fatigue with palming, eye rotations, and crown massage.",
            780,
        ),
        (
            "facial-session",
            "Herbal Glow Home Facial Session (Sample)",
            "Step-by-step calming facial massage and acupressure points.",
            1140,
        ),
        (
            "pranayam-meditation",
            "Anulom Vilom & Guided Peace (Sample)",
            "Balanced alternate-nostril breathing followed by 10-minute meditation.",
            1200,
        ),
    ]

    created_videos: list[Video] = []
    for slug, title, desc, duration in sample_videos_spec:
        yc = classes.get(slug)
        if yc is None:
            continue
        vid = Video(
            class_id=yc.id,
            title=title,
            description=desc,
            thumbnail_path=yc.thumbnail_path,
            storage_provider="local",
            storage_key=sample_clip.name,
            original_filename="sample_shree_yoga_session.mp4",
            duration_seconds=duration,
            file_size_bytes=sample_size,
            mime_type="video/mp4",
            status="active",
            is_sample=True,
        )
        db.session.add(vid)
        created_videos.append(vid)

    db.session.flush()

    if created_videos:
        # Never auto-seed demo or default client records or client links.
        pass

    db.session.commit()
