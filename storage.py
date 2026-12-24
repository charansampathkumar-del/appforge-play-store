from abc import ABC, abstractmethod
from dataclasses import dataclass
import os
from pathlib import Path
from typing import Any, Dict, Optional, Set
import uuid

import boto3
from botocore.config import Config as BotoConfig
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from config import Config


class StorageValidationError(ValueError):
    """Raised when an uploaded file fails extension, emptiness, or size validation."""


@dataclass
class StoredFile:
    relative_path: str
    size_bytes: int
    original_name: str


def validate_upload_metadata(
    filename: str,
    size_bytes: int,
    allowed_exts: Set[str],
    max_bytes: int,
) -> str:
    if not filename:
        raise StorageValidationError("No file was selected for upload.")
    safe_name = secure_filename(filename)
    if "." not in safe_name:
        raise StorageValidationError(f"File '{filename}' has no extension.")

    ext = safe_name.rsplit(".", 1)[1].lower()
    if ext not in allowed_exts:
        allowed_list = ", ".join(sorted(f".{e}" for e in allowed_exts))
        raise StorageValidationError(
            f"Invalid file type '.{ext}' for '{filename}'. Allowed: {allowed_list}."
        )
    if size_bytes <= 0:
        raise StorageValidationError(f"Uploaded file '{filename}' is empty.")
    if size_bytes > max_bytes:
        max_mb = max_bytes / (1024 * 1024)
        raise StorageValidationError(
            f"File '{filename}' exceeds the {max_mb:.0f} MB limit."
        )
    return safe_name


class StorageBackend(ABC):
    """Abstraction for file persistence (Local disk or Cloudflare R2)."""

    is_cloud: bool = False

    @abstractmethod
    def save_file(
        self,
        file_storage: FileStorage,
        folder: str,
        allowed_exts: Set[str],
        max_bytes: int,
    ) -> StoredFile:
        raise NotImplementedError

    @abstractmethod
    def save_bytes(
        self,
        data: bytes,
        folder: str,
        filename: str,
        content_type: str = "application/octet-stream",
    ) -> str:
        raise NotImplementedError

    @abstractmethod
    def delete_file(self, relative_path: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def resolve_local_path(self, relative_path: str) -> Optional[Path]:
        raise NotImplementedError

    @abstractmethod
    def public_url(self, relative_path: str) -> str:
        raise NotImplementedError

    def generate_presigned_upload(
        self,
        folder: str,
        filename: str,
        content_type: str,
        size_bytes: int,
        allowed_exts: Set[str],
        max_bytes: int,
    ) -> Dict[str, Any]:
        raise NotImplementedError("Presigned uploads are only supported on cloud storage.")

    def get_download_url(self, relative_path: str, download_filename: str) -> Optional[str]:
        return None

    def get_used_bytes(self) -> int:
        return 0


class LocalStorageBackend(StorageBackend):
    is_cloud = False

    def __init__(self, upload_root: Path):
        self.upload_root = upload_root.resolve()
        for sub in ("apks", "icons", "screenshots", "videos", "banners"):
            (self.upload_root / sub).mkdir(parents=True, exist_ok=True)

    def save_file(
        self,
        file_storage: FileStorage,
        folder: str,
        allowed_exts: Set[str],
        max_bytes: int,
    ) -> StoredFile:
        if not file_storage or not file_storage.filename:
            raise StorageValidationError("No file was selected for upload.")
        stream = file_storage.stream
        stream.seek(0, os.SEEK_END)
        size_bytes = stream.tell()
        stream.seek(0)

        safe_name = validate_upload_metadata(
            file_storage.filename, size_bytes, allowed_exts, max_bytes
        )
        if self.get_used_bytes() + size_bytes > Config.MAX_STORAGE_BYTES:
            max_gb = Config.MAX_STORAGE_BYTES / (1024 * 1024 * 1024)
            raise StorageValidationError(
                f"Storage limit reached ({max_gb:.0f} GB max). Delete unused apps to free space."
            )
        unique_name = f"{uuid.uuid4().hex[:10]}_{safe_name}"
        target_dir = self.upload_root / folder
        target_dir.mkdir(parents=True, exist_ok=True)
        dest_path = target_dir / unique_name
        file_storage.save(dest_path)
        return StoredFile(
            relative_path=f"{folder}/{unique_name}",
            size_bytes=size_bytes,
            original_name=safe_name,
        )

    def save_bytes(
        self,
        data: bytes,
        folder: str,
        filename: str,
        content_type: str = "application/octet-stream",
    ) -> str:
        rel = f"{folder}/{filename}"
        dest = self.upload_root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return rel

    def delete_file(self, relative_path: str) -> None:
        if not relative_path:
            return
        target = self.resolve_local_path(relative_path)
        if target and target.is_file():
            try:
                target.unlink()
            except OSError:
                pass

    def resolve_local_path(self, relative_path: str) -> Optional[Path]:
        if not relative_path:
            return None
        candidate = (self.upload_root / relative_path).resolve()
        try:
            candidate.relative_to(self.upload_root)
        except ValueError:
            return None
        return candidate

    def public_url(self, relative_path: str) -> str:
        return f"/uploads/{relative_path}" if relative_path else ""

    def get_used_bytes(self) -> int:
        total = 0
        if not self.upload_root.exists():
            return 0
        for p in self.upload_root.rglob("*"):
            if p.is_file():
                try:
                    total += p.stat().st_size
                except OSError:
                    pass
        return total


class R2StorageBackend(StorageBackend):
    """Cloudflare R2 S3-compatible storage backend with presigned browser uploads."""

    is_cloud = True

    def __init__(
        self,
        account_id: str,
        access_key_id: str,
        secret_access_key: str,
        bucket_name: str,
        public_url_base: str = "",
    ):
        self.bucket = bucket_name
        self.public_url_base = public_url_base.rstrip("/")
        self.client = boto3.client(
            "s3",
            endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com",
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            region_name="auto",
            config=BotoConfig(signature_version="s3v4"),
        )

    def save_file(
        self,
        file_storage: FileStorage,
        folder: str,
        allowed_exts: Set[str],
        max_bytes: int,
    ) -> StoredFile:
        if not file_storage or not file_storage.filename:
            raise StorageValidationError("No file was selected for upload.")
        stream = file_storage.stream
        stream.seek(0, os.SEEK_END)
        size_bytes = stream.tell()
        stream.seek(0)

        safe_name = validate_upload_metadata(
            file_storage.filename, size_bytes, allowed_exts, max_bytes
        )
        if self.get_used_bytes() + size_bytes > Config.MAX_STORAGE_BYTES:
            max_gb = Config.MAX_STORAGE_BYTES / (1024 * 1024 * 1024)
            raise StorageValidationError(
                f"Storage limit reached ({max_gb:.0f} GB max). Delete unused apps to free space."
            )
        key = f"{folder}/{uuid.uuid4().hex[:10]}_{safe_name}"
        content_type = file_storage.mimetype or "application/octet-stream"
        self.client.upload_fileobj(
            stream,
            self.bucket,
            key,
            ExtraArgs={"ContentType": content_type},
        )
        return StoredFile(relative_path=key, size_bytes=size_bytes, original_name=safe_name)

    def save_bytes(
        self,
        data: bytes,
        folder: str,
        filename: str,
        content_type: str = "application/octet-stream",
    ) -> str:
        key = f"{folder}/{filename}"
        self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
        return key

    def delete_file(self, relative_path: str) -> None:
        if not relative_path:
            return
        try:
            self.client.delete_object(Bucket=self.bucket, Key=relative_path)
        except Exception:
            pass

    def resolve_local_path(self, relative_path: str) -> Optional[Path]:
        return None

    def public_url(self, relative_path: str) -> str:
        if not relative_path:
            return ""
        if self.public_url_base:
            return f"{self.public_url_base}/{relative_path.lstrip('/')}"
        return self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": relative_path},
            ExpiresIn=3600,
        )

    def generate_presigned_upload(
        self,
        folder: str,
        filename: str,
        content_type: str,
        size_bytes: int,
        allowed_exts: Set[str],
        max_bytes: int,
    ) -> Dict[str, Any]:
        safe_name = validate_upload_metadata(filename, size_bytes, allowed_exts, max_bytes)
        key = f"{folder}/{uuid.uuid4().hex[:10]}_{safe_name}"
        ct = content_type or "application/octet-stream"
        upload_url = self.client.generate_presigned_url(
            "put_object",
            Params={"Bucket": self.bucket, "Key": key, "ContentType": ct},
            ExpiresIn=900,
        )
        return {
            "upload_url": upload_url,
            "key": key,
            "public_url": self.public_url(key),
            "filename": safe_name,
            "size_bytes": size_bytes,
            "content_type": ct,
        }

    def get_download_url(self, relative_path: str, download_filename: str) -> Optional[str]:
        if not relative_path:
            return None
        safe_dl = secure_filename(download_filename) or "app.apk"
        return self.client.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": self.bucket,
                "Key": relative_path,
                "ResponseContentType": "application/vnd.android.package-archive",
                "ResponseContentDisposition": f'attachment; filename="{safe_dl}"',
            },
            ExpiresIn=300,
        )


def get_storage_backend() -> StorageBackend:
    if Config.STORAGE_BACKEND == "r2":
        if not Config.r2_configured():
            raise ValueError(
                "STORAGE_BACKEND is 'r2', but R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, "
                "R2_SECRET_ACCESS_KEY, or R2_BUCKET_NAME is missing."
            )
        return R2StorageBackend(
            account_id=Config.R2_ACCOUNT_ID,
            access_key_id=Config.R2_ACCESS_KEY_ID,
            secret_access_key=Config.R2_SECRET_ACCESS_KEY,
            bucket_name=Config.R2_BUCKET_NAME,
            public_url_base=Config.R2_PUBLIC_URL,
        )
    if Config.STORAGE_BACKEND == "local":
        return LocalStorageBackend(Config.UPLOAD_ROOT)
    raise ValueError(f"Unsupported STORAGE_BACKEND: {Config.STORAGE_BACKEND}")
