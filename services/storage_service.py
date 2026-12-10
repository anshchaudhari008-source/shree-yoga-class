"""Private video & thumbnail storage service (Local Dev + Cloudflare Stream Prod)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import mimetypes
import secrets
import time
from pathlib import Path
from typing import Any

import jwt
import requests
from flask import current_app, url_for
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

VIDEO_MIME_BY_EXT = {
    "mp4": "video/mp4",
    "m4v": "video/mp4",
    "mov": "video/quicktime",
    "webm": "video/webm",
}

IMAGE_SIGNATURES = (
    b"\x89PNG\r\n\x1a\n",
    b"\xff\xd8\xff",
    b"RIFF",
)


class StorageValidationError(ValueError):
    """Raised when an uploaded video or thumbnail fails validation."""


class StorageProviderError(RuntimeError):
    """Raised when the configured storage backend fails."""


def _extension_of(filename: str) -> str:
    if "." not in filename:
        return ""
    return filename.rsplit(".", 1)[1].lower().strip()


def validate_video_upload(file_storage: FileStorage | None) -> tuple[str, str, int]:
    """Validate uploaded video file presence, extension, header, and size."""
    if file_storage is None or not file_storage.filename:
        raise StorageValidationError("Please choose a video file to upload.")

    safe_name = secure_filename(file_storage.filename)
    ext = _extension_of(safe_name)
    allowed = current_app.config.get("ALLOWED_VIDEO_EXTENSIONS", {"mp4", "webm", "mov", "m4v"})
    if ext not in allowed:
        raise StorageValidationError(
            f"Unsupported video format '.{ext or '?'}'. Allowed formats: MP4, WebM, MOV, M4V."
        )

    stream = file_storage.stream
    pos = stream.tell()
    stream.seek(0, 2)
    size_bytes = stream.tell()
    stream.seek(0)
    header = stream.read(32)
    stream.seek(pos)

    if size_bytes <= 0:
        raise StorageValidationError("Uploaded video file is empty.")

    max_mb = int(current_app.config.get("MAX_VIDEO_UPLOAD_MB", 500))
    if size_bytes > max_mb * 1024 * 1024:
        raise StorageValidationError(f"Video exceeds the {max_mb} MB size limit.")

    # Basic container header sanity check (MP4/MOV 'ftyp' box or WebM EBML header)
    is_mp4_family = ext in {"mp4", "m4v", "mov"} and (b"ftyp" in header or b"moov" in header or b"mdat" in header)
    is_webm = ext == "webm" and header.startswith(b"\x1a\x45\xdf\xa3")
    if not (is_mp4_family or is_webm):
        raise StorageValidationError(
            "The uploaded file does not appear to be a valid MP4, M4V, MOV, or WebM video."
        )

    mime_type = VIDEO_MIME_BY_EXT.get(ext, mimetypes.guess_type(safe_name)[0] or "video/mp4")
    return safe_name, mime_type, size_bytes


def validate_and_save_thumbnail(file_storage: FileStorage | None) -> str | None:
    """Validate and store an optional thumbnail image in private/managed thumbnails dir."""
    if file_storage is None or not file_storage.filename:
        return None

    safe_name = secure_filename(file_storage.filename)
    ext = _extension_of(safe_name)
    allowed = current_app.config.get("ALLOWED_IMAGE_EXTENSIONS", {"png", "jpg", "jpeg", "webp"})
    if ext not in allowed:
        raise StorageValidationError(
            f"Unsupported thumbnail format '.{ext or '?'}'. Allowed: PNG, JPG, JPEG, WebP."
        )

    stream = file_storage.stream
    stream.seek(0, 2)
    size_bytes = stream.tell()
    stream.seek(0)
    header = stream.read(16)
    stream.seek(0)

    max_mb = int(current_app.config.get("MAX_THUMBNAIL_UPLOAD_MB", 10))
    if size_bytes <= 0 or size_bytes > max_mb * 1024 * 1024:
        raise StorageValidationError(f"Thumbnail must be between 1 byte and {max_mb} MB.")

    if not any(header.startswith(sig) for sig in IMAGE_SIGNATURES):
        raise StorageValidationError("Uploaded thumbnail is not a valid PNG, JPEG, or WebP image.")

    stored_name = f"{secrets.token_hex(12)}_{safe_name}"
    mime_type = mimetypes.guess_type(safe_name)[0] or "image/jpeg"
    if upload_media_asset(f"thumbnails/{stored_name}", file_storage.stream, mime_type):
        return f"uploads/thumbnails/{stored_name}"

    thumb_dir = Path(current_app.config["THUMBNAIL_DIR"])
    thumb_dir.mkdir(parents=True, exist_ok=True)
    dest_path = thumb_dir / stored_name
    file_storage.save(dest_path)
    return f"uploads/thumbnails/{stored_name}"


def is_cloudflare_configured() -> bool:
    cfg = current_app.config
    return bool(
        cfg.get("VIDEO_STORAGE_PROVIDER") == "cloudflare_stream"
        and cfg.get("CLOUDFLARE_ACCOUNT_ID")
        and cfg.get("CLOUDFLARE_API_TOKEN")
    )


def is_supabase_configured() -> bool:
    cfg = current_app.config
    return bool(
        cfg.get("SUPABASE_URL")
        and cfg.get("SUPABASE_SERVICE_ROLE_KEY")
        and cfg.get("SUPABASE_STORAGE_BUCKET")
    )


S3_COMPAT_PROVIDERS = {"cloudflare_r2", "backblaze_b2", "s3"}


def _resolve_s3_settings() -> tuple[str, str, str, str, str]:
    """Resolve endpoint, region, keys, and bucket for Backblaze B2, Cloudflare R2, or S3."""
    cfg = current_app.config
    access_key = (cfg.get("S3_ACCESS_KEY_ID") or cfg.get("R2_ACCESS_KEY_ID") or "").strip()
    secret_key = (cfg.get("S3_SECRET_ACCESS_KEY") or cfg.get("R2_SECRET_ACCESS_KEY") or "").strip()
    bucket = (cfg.get("S3_BUCKET_NAME") or cfg.get("R2_BUCKET_NAME") or "").strip()

    endpoint = (cfg.get("S3_ENDPOINT_URL") or "").strip().rstrip("/")
    region = (cfg.get("S3_REGION") or "").strip()

    if endpoint:
        if not endpoint.startswith(("http://", "https://")):
            endpoint = f"https://{endpoint}"
        if not region:
            if ".backblazeb2.com" in endpoint and "s3." in endpoint:
                region = endpoint.split("s3.", 1)[1].split(".backblazeb2.com", 1)[0]
            else:
                region = "auto"
    else:
        acct = (cfg.get("R2_ACCOUNT_ID") or cfg.get("CLOUDFLARE_ACCOUNT_ID") or "").strip()
        endpoint = f"https://{acct}.r2.cloudflarestorage.com" if acct else ""
        region = region or "auto"

    return endpoint, region, access_key, secret_key, bucket


def is_r2_configured() -> bool:
    endpoint, _, access_key, secret_key, bucket = _resolve_s3_settings()
    return bool(endpoint and access_key and secret_key and bucket)


def _get_r2_client():
    import boto3
    from botocore.config import Config

    endpoint, region, access_key, secret_key, _ = _resolve_s3_settings()
    return boto3.client(
        service_name="s3",
        endpoint_url=endpoint,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name=region,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
        ),
    )


def upload_stream_to_r2(object_key: str, stream, content_type: str) -> str:
    """Stream large video or media uploads (100-500 MB+) to Backblaze B2 / Cloudflare R2."""
    _, _, _, _, bucket = _resolve_s3_settings()
    stream.seek(0)
    try:
        client = _get_r2_client()
        client.upload_fileobj(
            stream,
            bucket,
            object_key,
            ExtraArgs={"ContentType": content_type},
        )
    except Exception as exc:
        raise StorageProviderError(f"Cloud S3/B2 upload failed: {exc}") from exc
    return object_key


def create_r2_signed_url(
    object_key: str, expires_in: int | None = None, content_type: str | None = None
) -> str:
    """Generate a short-lived S3v4 presigned GET URL for private video/media playback."""
    _, _, _, _, bucket = _resolve_s3_settings()
    ttl = int(
        expires_in
        if expires_in is not None
        else current_app.config.get("SIGNED_STREAM_TTL_SECONDS", 120)
    )
    params: dict[str, Any] = {
        "Bucket": bucket,
        "Key": object_key,
        "ResponseContentDisposition": "inline",
    }
    if content_type:
        params["ResponseContentType"] = content_type
    try:
        client = _get_r2_client()
        return client.generate_presigned_url(
            ClientMethod="get_object",
            Params=params,
            ExpiresIn=ttl,
        )
    except Exception as exc:
        raise StorageProviderError(f"Failed to sign cloud media URL: {exc}") from exc


def delete_r2_object(object_key: str) -> None:
    """Remove an explicitly deleted object from Backblaze B2 / Cloudflare R2."""
    if not object_key or not is_r2_configured():
        return
    _, _, _, _, bucket = _resolve_s3_settings()
    try:
        client = _get_r2_client()
        client.delete_object(Bucket=bucket, Key=object_key)
    except Exception:
        pass


def upload_media_asset(object_key: str, stream, content_type: str) -> bool:
    """Upload non-video media (thumbnails/intro photo) to active cloud storage when enabled."""
    provider = current_app.config.get("VIDEO_STORAGE_PROVIDER")
    if provider in S3_COMPAT_PROVIDERS and is_r2_configured():
        upload_stream_to_r2(object_key, stream, content_type)
        return True
    if provider == "supabase" and is_supabase_configured():
        upload_stream_to_supabase(object_key, stream, content_type)
        return True
    return False


def sign_remote_media_url(
    object_key: str, expires_in: int = 600, content_type: str | None = None
) -> str | None:
    """Return a short-lived signed URL for thumbnails/intro photos stored in active cloud storage."""
    provider = current_app.config.get("VIDEO_STORAGE_PROVIDER")
    if provider in S3_COMPAT_PROVIDERS and is_r2_configured():
        return create_r2_signed_url(object_key, expires_in=expires_in, content_type=content_type)
    if provider == "supabase" and is_supabase_configured():
        return create_supabase_signed_url(object_key, expires_in=expires_in)
    if is_r2_configured():
        return create_r2_signed_url(object_key, expires_in=expires_in, content_type=content_type)
    if is_supabase_configured():
        return create_supabase_signed_url(object_key, expires_in=expires_in)
    return None


def _supabase_headers(content_type: str | None = None) -> dict[str, str]:
    key = current_app.config["SUPABASE_SERVICE_ROLE_KEY"]
    headers = {"apikey": key}
    # Newer sb_secret_ keys are not JWTs and must be sent only via apikey header
    if not key.startswith("sb_secret_"):
        headers["Authorization"] = f"Bearer {key}"
    if content_type:
        headers["Content-Type"] = content_type
    return headers


def _ensure_supabase_private_bucket() -> None:
    base_url = current_app.config["SUPABASE_URL"]
    bucket = current_app.config["SUPABASE_STORAGE_BUCKET"]
    check_resp = requests.get(
        f"{base_url}/storage/v1/bucket/{bucket}",
        headers=_supabase_headers(),
        timeout=15,
    )
    if check_resp.status_code == 200:
        return
    create_resp = requests.post(
        f"{base_url}/storage/v1/bucket",
        headers=_supabase_headers("application/json"),
        json={"id": bucket, "name": bucket, "public": False},
        timeout=15,
    )
    if create_resp.status_code >= 400 and create_resp.status_code != 409:
        raise StorageProviderError(
            f"Could not initialize Supabase bucket '{bucket}' ({create_resp.status_code})."
        )


def upload_stream_to_supabase(object_path: str, stream, content_type: str) -> str:
    """Upload a private video, thumbnail, or intro image to Supabase Storage."""
    base_url = current_app.config["SUPABASE_URL"]
    bucket = current_app.config["SUPABASE_STORAGE_BUCKET"]
    _ensure_supabase_private_bucket()

    stream.seek(0)
    headers = _supabase_headers(content_type)
    headers["x-upsert"] = "true"
    resp = requests.post(
        f"{base_url}/storage/v1/object/{bucket}/{object_path}",
        headers=headers,
        data=stream,
        timeout=180,
    )
    if resp.status_code >= 400:
        raise StorageProviderError(
            f"Supabase storage upload failed ({resp.status_code}): {resp.text[:200]}"
        )
    return object_path


def create_supabase_signed_url(object_path: str, expires_in: int | None = None) -> str:
    """Generate a short-lived signed URL for a private Supabase Storage object."""
    base_url = current_app.config["SUPABASE_URL"]
    bucket = current_app.config["SUPABASE_STORAGE_BUCKET"]
    ttl = int(
        expires_in
        if expires_in is not None
        else current_app.config.get("SIGNED_STREAM_TTL_SECONDS", 120)
    )
    resp = requests.post(
        f"{base_url}/storage/v1/object/sign/{bucket}/{object_path}",
        headers=_supabase_headers("application/json"),
        json={"expiresIn": ttl},
        timeout=15,
    )
    if resp.status_code >= 400:
        raise StorageProviderError(f"Failed to sign Supabase media URL ({resp.status_code}).")
    data = resp.json()
    signed = (data.get("signedURL") or data.get("signedUrl") or "").strip()
    if not signed:
        raise StorageProviderError("Supabase did not return a signed URL.")
    if signed.startswith("http://") or signed.startswith("https://"):
        return signed
    if signed.startswith("/storage/v1"):
        return f"{base_url}{signed}"
    return f"{base_url}/storage/v1/{signed.lstrip('/')}"


def delete_supabase_object(object_path: str) -> None:
    """Remove an explicitly deleted object from Supabase Storage."""
    if not object_path or not is_supabase_configured():
        return
    base_url = current_app.config["SUPABASE_URL"]
    bucket = current_app.config["SUPABASE_STORAGE_BUCKET"]
    try:
        requests.delete(
            f"{base_url}/storage/v1/object/{bucket}",
            headers=_supabase_headers("application/json"),
            json={"prefixes": [object_path]},
            timeout=20,
        )
    except requests.RequestException:
        pass


def save_private_video(file_storage: FileStorage) -> dict[str, Any]:
    """Store a private video either in Cloudflare Stream (prod) or non-public local storage (dev)."""
    safe_name, mime_type, size_bytes = validate_video_upload(file_storage)

    if current_app.config.get("VIDEO_STORAGE_PROVIDER") == "cloudflare_stream":
        if not is_cloudflare_configured():
            raise StorageProviderError(
                "Cloudflare Stream is selected, but CLOUDFLARE_ACCOUNT_ID / CLOUDFLARE_API_TOKEN are missing."
            )
        return _upload_to_cloudflare_stream(file_storage, safe_name, mime_type, size_bytes)

    provider = current_app.config.get("VIDEO_STORAGE_PROVIDER")
    if provider in S3_COMPAT_PROVIDERS:
        if not is_r2_configured():
            raise StorageProviderError(
                f"{provider} storage is selected, but endpoint/access key/secret key/bucket are missing."
            )
        stored_key = f"videos/{secrets.token_hex(16)}_{safe_name}"
        upload_stream_to_r2(stored_key, file_storage.stream, mime_type)
        return {
            "storage_provider": provider,
            "storage_key": stored_key,
            "original_filename": safe_name,
            "mime_type": mime_type,
            "file_size_bytes": size_bytes,
        }

    if current_app.config.get("VIDEO_STORAGE_PROVIDER") == "supabase":
        if not is_supabase_configured():
            raise StorageProviderError(
                "Supabase Storage is selected, but SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY are missing."
            )
        if size_bytes > 50 * 1024 * 1024:
            raise StorageValidationError(
                "Supabase Free storage allows up to 50 MB per video. Please compress under 50 MB or switch VIDEO_STORAGE_PROVIDER to cloudflare_r2 for 100–500 MB videos."
            )
        stored_key = f"videos/{secrets.token_hex(16)}_{safe_name}"
        upload_stream_to_supabase(stored_key, file_storage.stream, mime_type)
        return {
            "storage_provider": "supabase",
            "storage_key": stored_key,
            "original_filename": safe_name,
            "mime_type": mime_type,
            "file_size_bytes": size_bytes,
        }

    video_dir = Path(current_app.config["PRIVATE_VIDEO_DIR"])
    video_dir.mkdir(parents=True, exist_ok=True)
    stored_key = f"{secrets.token_hex(16)}_{safe_name}"
    dest = video_dir / stored_key
    file_storage.stream.seek(0)
    file_storage.save(dest)

    return {
        "storage_provider": "local",
        "storage_key": stored_key,
        "original_filename": safe_name,
        "mime_type": mime_type,
        "file_size_bytes": size_bytes,
    }


def _upload_to_cloudflare_stream(
    file_storage: FileStorage, safe_name: str, mime_type: str, size_bytes: int
) -> dict[str, Any]:
    """Upload private video to Cloudflare Stream with requireSignedURLs enabled."""
    account_id = current_app.config["CLOUDFLARE_ACCOUNT_ID"]
    api_token = current_app.config["CLOUDFLARE_API_TOKEN"]
    endpoint = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/stream"

    file_storage.stream.seek(0)
    resp = requests.post(
        endpoint,
        headers={"Authorization": f"Bearer {api_token}"},
        files={"file": (safe_name, file_storage.stream, mime_type)},
        data={"requireSignedURLs": "true"},
        timeout=120,
    )
    if resp.status_code >= 400:
        raise StorageProviderError(f"Cloudflare Stream upload failed ({resp.status_code}).")

    payload = resp.json()
    if not payload.get("success") or not payload.get("result", {}).get("uid"):
        raise StorageProviderError("Cloudflare Stream did not return a valid video UID.")

    result = payload["result"]
    duration = result.get("duration")
    return {
        "storage_provider": "cloudflare_stream",
        "storage_key": result["uid"],
        "original_filename": safe_name,
        "mime_type": mime_type,
        "file_size_bytes": size_bytes,
        "duration_seconds": int(round(duration)) if duration else None,
    }


def delete_stored_video(storage_provider: str, storage_key: str) -> None:
    """Remove stored video from local private storage or Cloudflare Stream."""
    if not storage_key:
        return
    if storage_provider == "local":
        candidate = Path(current_app.config["PRIVATE_VIDEO_DIR"]) / storage_key
        if candidate.is_file():
            candidate.unlink(missing_ok=True)
    elif storage_provider in S3_COMPAT_PROVIDERS:
        delete_r2_object(storage_key)
    elif storage_provider == "supabase":
        delete_supabase_object(storage_key)
    elif storage_provider == "cloudflare_stream" and is_cloudflare_configured():
        account_id = current_app.config["CLOUDFLARE_ACCOUNT_ID"]
        api_token = current_app.config["CLOUDFLARE_API_TOKEN"]
        endpoint = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/stream/{storage_key}"
        try:
            requests.delete(
                endpoint,
                headers={"Authorization": f"Bearer {api_token}"},
                timeout=30,
            )
        except requests.RequestException:
            pass


def generate_signed_local_stream_token(
    *, link_id: int | None, video_id: int, session_token: str, is_admin_preview: bool = False
) -> str:
    """Create a short-lived HMAC-SHA256 signed playback token for /stream/<token>."""
    ttl = int(current_app.config.get("SIGNED_STREAM_TTL_SECONDS", 120))
    payload = {
        "lid": link_id,
        "vid": video_id,
        "st": session_token,
        "adm": 1 if is_admin_preview else 0,
        "exp": int(time.time()) + ttl,
        "nonce": secrets.token_hex(8),
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    encoded = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    secret = current_app.config["SECRET_KEY"].encode("utf-8")
    sig = hmac.new(secret, encoded.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{encoded}.{sig}"


def verify_signed_local_stream_token(token: str) -> dict[str, Any] | None:
    """Verify HMAC signature and expiry of a short-lived playback token."""
    if not token or "." not in token:
        return None
    try:
        encoded, sig = token.rsplit(".", 1)
        secret = current_app.config["SECRET_KEY"].encode("utf-8")
        expected_sig = hmac.new(secret, encoded.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        padded = encoded + "=" * (-len(encoded) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


def generate_cloudflare_signed_playback_url(video_uid: str) -> dict[str, str]:
    """Generate a short-lived RS256 signed Cloudflare Stream playback URL."""
    key_id = current_app.config.get("CLOUDFLARE_STREAM_KEY_ID", "")
    jwk_b64 = current_app.config.get("CLOUDFLARE_STREAM_JWK", "")
    subdomain = current_app.config.get("CLOUDFLARE_STREAM_CUSTOMER_SUBDOMAIN", "").strip()
    ttl = int(current_app.config.get("SIGNED_STREAM_TTL_SECONDS", 120))

    if not (key_id and jwk_b64 and subdomain):
        raise StorageProviderError(
            "Cloudflare Stream signing credentials (KEY_ID, JWK, CUSTOMER_SUBDOMAIN) are not configured."
        )

    jwk_json = base64.b64decode(jwk_b64).decode("utf-8")
    private_key = jwt.algorithms.RSAAlgorithm.from_jwk(jwk_json)
    now = int(time.time())
    claims = {
        "sub": video_uid,
        "kid": key_id,
        "exp": now + ttl,
        "nbf": now - 10,
        "downloadable": False,
        "accessRules": [{"type": "any", "action": "allow"}],
    }
    signed_jwt = jwt.encode(
        claims,
        private_key,
        algorithm="RS256",
        headers={"kid": key_id},
    )
    host = subdomain if subdomain.startswith("https://") else f"https://{subdomain}"
    return {
        "kind": "cloudflare_iframe",
        "iframe_url": f"{host}/{signed_jwt}/iframe",
        "hls_url": f"{host}/{signed_jwt}/manifest/video.m3u8",
    }


def build_playback_source(
    *, video, link_id: int | None, session_token: str, is_admin_preview: bool = False
) -> dict[str, str]:
    """Return playback descriptor (never exposing direct storage path or raw URL)."""
    if video.storage_provider == "cloudflare_stream":
        return generate_cloudflare_signed_playback_url(video.storage_key)

    stream_token = generate_signed_local_stream_token(
        link_id=link_id,
        video_id=video.id,
        session_token=session_token,
        is_admin_preview=is_admin_preview,
    )
    return {
        "kind": "local_signed_stream",
        "stream_url": url_for("watch.stream_video", stream_token=stream_token),
        "mime_type": video.mime_type or "video/mp4",
    }
