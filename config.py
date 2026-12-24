import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


class Config:
    SITE_NAME = (
        os.environ.get("SITE_NAME")
        or os.environ.get("NEXT_PUBLIC_SITE_NAME")
        or "AppForge Store"
    )
    SITE_URL = os.environ.get("SITE_URL", "").strip().rstrip("/")
    GOOGLE_SITE_VERIFICATION = os.environ.get("GOOGLE_SITE_VERIFICATION", "").strip()

    SECRET_KEY = (
        os.environ.get("SESSION_SECRET")
        or os.environ.get("SECRET_KEY")
        or "dev-secret-change-in-production"
    )
    ADMIN_PASSWORD = (
        os.environ.get("ADMIN_PASSWORD")
        or os.environ.get("ADMIN_PASSCODE")
        or "Ch994586"
    )
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = (
        os.environ.get("SESSION_COOKIE_SECURE", "").lower() in {"1", "true", "yes"}
        or bool(os.environ.get("RENDER"))
    )

    DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
    DATABASE_PATH = Path(os.environ.get("DATABASE_PATH", BASE_DIR / "store.db"))
    UPLOAD_ROOT = Path(os.environ.get("UPLOAD_ROOT", BASE_DIR / "uploads"))

    # Cloudflare R2 configuration
    R2_ACCOUNT_ID = os.environ.get("R2_ACCOUNT_ID", "").strip()
    R2_ACCESS_KEY_ID = os.environ.get("R2_ACCESS_KEY_ID", "").strip()
    R2_SECRET_ACCESS_KEY = os.environ.get("R2_SECRET_ACCESS_KEY", "").strip()
    R2_BUCKET_NAME = os.environ.get("R2_BUCKET_NAME", "").strip()
    R2_PUBLIC_URL = os.environ.get("R2_PUBLIC_URL", "").strip()

    @classmethod
    def r2_configured(cls) -> bool:
        return all(
            [
                cls.R2_ACCOUNT_ID,
                cls.R2_ACCESS_KEY_ID,
                cls.R2_SECRET_ACCESS_KEY,
                cls.R2_BUCKET_NAME,
            ]
        )

    STORAGE_BACKEND = os.environ.get("STORAGE_BACKEND", "").strip().lower() or (
        "r2"
        if all(
            [
                os.environ.get("R2_ACCOUNT_ID"),
                os.environ.get("R2_ACCESS_KEY_ID"),
                os.environ.get("R2_SECRET_ACCESS_KEY"),
                os.environ.get("R2_BUCKET_NAME"),
            ]
        )
        else "local"
    )

    # Self-hosted storage quota: 10 GB default
    MAX_STORAGE_BYTES = int(os.environ.get("MAX_STORAGE_BYTES", 10 * 1024 * 1024 * 1024))

    # Max request payload: 250 MB (local fallback; R2 uses direct presigned browser uploads)
    MAX_CONTENT_LENGTH = int(os.environ.get("MAX_CONTENT_LENGTH", 250 * 1024 * 1024))

    MAX_APK_SIZE_BYTES = 200 * 1024 * 1024  # 200 MB
    MAX_IMAGE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
    MAX_VIDEO_SIZE_BYTES = 100 * 1024 * 1024  # 100 MB

    ALLOWED_APK_EXTENSIONS = {"apk"}
    ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "svg"}
    ALLOWED_VIDEO_EXTENSIONS = {"mp4", "webm"}

    CATEGORIES = ["Games", "Productivity", "Tools", "Entertainment", "Social"]
    SORT_OPTIONS = ["featured", "newest", "downloads"]

    HOST = os.environ.get("HOST", "0.0.0.0" if os.environ.get("PORT") else "127.0.0.1")
    PORT = int(os.environ.get("PORT", 5000))
    DEBUG = os.environ.get("FLASK_DEBUG", "0" if os.environ.get("RENDER") else "1") == "1"
