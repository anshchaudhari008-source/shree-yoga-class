"""Application configuration classes for development, testing, and production."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _normalize_database_url(raw_url: str | None, instance_dir: Path) -> str:
    """Normalize DATABASE_URL for SQLAlchemy (supports SQLite and PostgreSQL)."""
    if not raw_url:
        return f"sqlite:///{(instance_dir / 'database.db').as_posix()}"

    url = raw_url.strip()
    # Handle Heroku/Render style postgres:// URLs cleanly for SQLAlchemy 2 + psycopg3
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://") and "+psycopg" not in url:
        url = "postgresql+psycopg://" + url[len("postgresql://") :]
    elif url.startswith("sqlite:///") and not url.startswith("sqlite:////"):
        rel_path = url[len("sqlite:///") :]
        # Keep relative sqlite paths anchored in instance/ unless already absolute on Windows
        if len(rel_path) < 2 or rel_path[1] != ":":
            return f"sqlite:///{(instance_dir / rel_path).as_posix()}"
    return url


class BaseConfig:
    """Shared defaults across all environments."""

    BASE_DIR = BASE_DIR
    INSTANCE_DIR = BASE_DIR / "instance"
    UPLOAD_ROOT_DIR = Path(os.environ.get("UPLOAD_ROOT_DIR") or (BASE_DIR / "uploads"))
    PRIVATE_VIDEO_DIR = UPLOAD_ROOT_DIR / "videos"
    THUMBNAIL_DIR = UPLOAD_ROOT_DIR / "thumbnails"
    INTRO_MEDIA_DIR = UPLOAD_ROOT_DIR / "intro"

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-insecure-secret-change-in-prod")
    APP_BASE_URL = (
        os.environ.get("APP_BASE_URL") or os.environ.get("RENDER_EXTERNAL_URL") or ""
    ).strip().rstrip("/")

    SQLALCHEMY_DATABASE_URI = _normalize_database_url(
        os.environ.get("DATABASE_URL"), INSTANCE_DIR
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    # Bootstrap admin credentials (never hardcoded in logic; read from env)
    ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "bhagyashree")
    ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@shreeyogaclass.com")
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")

    # Client private-video unlock password (stored hashed; never exposed in frontend)
    CLIENT_VIDEO_PASSWORD_HASH = os.environ.get(
        "CLIENT_VIDEO_PASSWORD_HASH",
        "scrypt:32768:8:1$CMa2zWyfWMNC06Ui$22a38f1787745fc2f357717243a69e8b5abf1835d085e52888a878e7503bf8e15c1a31045589d5ff5826c10af70e5de583a361ab3bd71a10015acb613e785f22",
    )
    CLIENT_VIDEO_PASSWORD = os.environ.get("CLIENT_VIDEO_PASSWORD", "")

    # Branding defaults
    SITE_NAME = os.environ.get("SITE_NAME", "Shree Yoga Class")
    INSTRUCTOR_NAME = os.environ.get(
        "INSTRUCTOR_NAME", "Bhagyashree Nirmala Rajaram Gunjal"
    )
    INSTRUCTOR_QUALIFICATION = os.environ.get(
        "INSTRUCTOR_QUALIFICATION",
        "Yoga Instructor, Power Yoga Instructor & Face Yoga Instructor",
    )
    CONTACT_PHONE = os.environ.get("CONTACT_PHONE", "7977239767")

    # Cookie & CSRF security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = os.environ.get("SESSION_COOKIE_SAMESITE", "Lax")
    SESSION_COOKIE_SECURE = _as_bool(os.environ.get("SESSION_COOKIE_SECURE"), False)
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = int(os.environ.get("WTF_CSRF_TIME_LIMIT", "3600"))

    # Rate limiting
    RATELIMIT_STORAGE_URI = os.environ.get("RATE_LIMIT_STORAGE_URI", "memory://")
    RATELIMIT_HEADERS_ENABLED = True

    # Upload & Video Storage
    VIDEO_STORAGE_PROVIDER = os.environ.get("VIDEO_STORAGE_PROVIDER", "local").lower()
    MAX_VIDEO_UPLOAD_MB = int(os.environ.get("MAX_VIDEO_UPLOAD_MB", "500"))
    MAX_THUMBNAIL_UPLOAD_MB = int(os.environ.get("MAX_THUMBNAIL_UPLOAD_MB", "10"))
    MAX_CONTENT_LENGTH = MAX_VIDEO_UPLOAD_MB * 1024 * 1024
    ALLOWED_VIDEO_EXTENSIONS = {"mp4", "webm", "mov", "m4v"}
    ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
    SIGNED_STREAM_TTL_SECONDS = int(os.environ.get("SIGNED_STREAM_TTL_SECONDS", "120"))

    # Cloudflare Stream (production)
    CLOUDFLARE_ACCOUNT_ID = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "")
    CLOUDFLARE_API_TOKEN = os.environ.get("CLOUDFLARE_API_TOKEN", "")
    CLOUDFLARE_STREAM_CUSTOMER_SUBDOMAIN = os.environ.get(
        "CLOUDFLARE_STREAM_CUSTOMER_SUBDOMAIN", ""
    )
    CLOUDFLARE_STREAM_KEY_ID = os.environ.get("CLOUDFLARE_STREAM_KEY_ID", "")
    CLOUDFLARE_STREAM_JWK = os.environ.get("CLOUDFLARE_STREAM_JWK", "")

    # Supabase Private Storage (free persistent cloud storage)
    SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    SUPABASE_SERVICE_ROLE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    SUPABASE_STORAGE_BUCKET = os.environ.get(
        "SUPABASE_STORAGE_BUCKET", "shree-yoga-media"
    ).strip()

    # Cloudflare R2 / Backblaze B2 / S3 Private Storage (10 GB free, supports 100-500 MB+ videos)
    R2_ACCOUNT_ID = (
        os.environ.get("R2_ACCOUNT_ID") or os.environ.get("CLOUDFLARE_ACCOUNT_ID") or ""
    ).strip()
    R2_ACCESS_KEY_ID = os.environ.get("R2_ACCESS_KEY_ID", "").strip()
    R2_SECRET_ACCESS_KEY = os.environ.get("R2_SECRET_ACCESS_KEY", "").strip()
    R2_BUCKET_NAME = os.environ.get("R2_BUCKET_NAME", "shree-yoga-media").strip()

    S3_ENDPOINT_URL = os.environ.get("S3_ENDPOINT_URL", "").strip().rstrip("/")
    S3_REGION = os.environ.get("S3_REGION", "").strip()
    S3_ACCESS_KEY_ID = (os.environ.get("S3_ACCESS_KEY_ID") or R2_ACCESS_KEY_ID).strip()
    S3_SECRET_ACCESS_KEY = (
        os.environ.get("S3_SECRET_ACCESS_KEY") or R2_SECRET_ACCESS_KEY
    ).strip()
    S3_BUCKET_NAME = (os.environ.get("S3_BUCKET_NAME") or R2_BUCKET_NAME).strip()

    # One-time watch policy
    DEFAULT_LINK_EXPIRY_DAYS = int(os.environ.get("DEFAULT_LINK_EXPIRY_DAYS", "7"))
    DEFAULT_COMPLETION_PERCENTAGE = int(
        os.environ.get("DEFAULT_COMPLETION_PERCENTAGE", "90")
    )
    MAX_SESSION_RESTARTS = int(os.environ.get("MAX_SESSION_RESTARTS", "5"))
    SEED_SAMPLE_DATA = _as_bool(os.environ.get("SEED_SAMPLE_DATA"), False)


class DevelopmentConfig(BaseConfig):
    DEBUG = True
    TESTING = False


class ProductionConfig(BaseConfig):
    DEBUG = False
    TESTING = False
    SESSION_COOKIE_SECURE = _as_bool(os.environ.get("SESSION_COOKIE_SECURE"), True)
    SEED_SAMPLE_DATA = _as_bool(os.environ.get("SEED_SAMPLE_DATA"), False)


class TestingConfig(BaseConfig):
    TESTING = True
    DEBUG = False
    WTF_CSRF_ENABLED = True
    RATELIMIT_ENABLED = False
    SEED_SAMPLE_DATA = False
    SESSION_COOKIE_SECURE = False


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
}


def get_config_class(env_name: str | None = None) -> type[BaseConfig]:
    key = (env_name or os.environ.get("FLASK_ENV", "development")).strip().lower()
    return CONFIG_MAP.get(key, DevelopmentConfig)
