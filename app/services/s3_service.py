"""Pluggable file storage for booking attachments.

Two adapters:
- S3Storage: production path. Private bucket, Block Public Access,
  instance-role credentials via Boto3, short-lived presigned GET URLs.
- LocalStorage: clearly-documented LOCAL DEVELOPMENT adapter writing under
  the Flask instance path. It is NOT a simulation of S3 behaviour
  (no versioning, no presigning) and must never be presented as evidence
  of S3 integration.

Chosen via STORAGE_BACKEND env var ("s3" | "local").
"""
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

from flask import current_app


@dataclass
class StoredFile:
    storage_key: str
    content_type: str
    file_size: int
    backend: str


class UnsafeUpload(Exception):
    pass


class StorageError(Exception):
    """Backend storage failure with a user-safe message. Internal exception
    details are logged server-side only, never shown to users."""


_SAFE_EXT_RE = re.compile(r"^[a-z0-9]+$")


def _validate_upload(filename: str, stream) -> str:
    """Validate extension and size; return the sanitized extension."""
    if not filename or "." not in filename:
        raise UnsafeUpload("File must have an extension.")
    ext = filename.rsplit(".", 1)[1].lower()
    allowed = current_app.config["ALLOWED_EXTENSIONS"]
    if ext not in allowed or not _SAFE_EXT_RE.match(ext):
        raise UnsafeUpload(f"File type '.{ext}' is not allowed. Allowed: {', '.join(sorted(allowed))}.")
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(0)
    if size == 0:
        raise UnsafeUpload("Empty files are not accepted.")
    if size > current_app.config["MAX_UPLOAD_BYTES"]:
        raise UnsafeUpload(f"File exceeds the maximum size of {current_app.config['MAX_UPLOAD_BYTES']} bytes.")
    return ext


def _safe_key(ext: str) -> str:
    """Application-generated key; the uploaded filename is never trusted."""
    return f"attachments/{uuid.uuid4().hex}.{ext}"


class StorageBackend:
    name = "base"

    def store(self, stream, key: str, content_type: str) -> None:
        raise NotImplementedError

    def retrieve_stream(self, key: str):
        raise NotImplementedError

    def download_url(self, key: str) -> str | None:
        """Return a controlled-access URL, or None when the backend has no
        URL concept and the application must proxy the download itself."""
        return None

    def delete(self, key: str) -> None:
        """Remove a stored object (used for failed-transaction cleanup)."""
        raise NotImplementedError


class LocalStorage(StorageBackend):
    """Development-only adapter storing bytes under instance/uploads."""

    name = "local"

    def _root(self) -> Path:
        root = Path(current_app.instance_path) / current_app.config["LOCAL_STORAGE_DIR"]
        root.mkdir(parents=True, exist_ok=True)
        return root

    def _resolve(self, key: str) -> Path:
        # Guard against path traversal: key must stay under the root.
        root = self._root().resolve()
        path = (root / key).resolve()
        if not path.is_relative_to(root):
            raise UnsafeUpload("Invalid storage key.")
        return path

    def store(self, stream, key: str, content_type: str) -> None:
        path = self._resolve(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(path, "wb") as fh:
                fh.write(stream.read())
        except OSError as exc:
            current_app.logger.error("local storage write failed for %s: %s", key, exc)
            raise StorageError("File storage is temporarily unavailable. Your booking was not submitted.")

    def retrieve_stream(self, key: str):
        try:
            return open(self._resolve(key), "rb")
        except FileNotFoundError:
            raise StorageError("The stored file is no longer available.")
        except OSError as exc:
            current_app.logger.error("local storage read failed for %s: %s", key, exc)
            raise StorageError("File storage is temporarily unavailable.")

    def delete(self, key: str) -> None:
        try:
            self._resolve(key).unlink(missing_ok=True)
        except OSError as exc:
            current_app.logger.warning("local storage cleanup failed for %s: %s", key, exc)


class S3Storage(StorageBackend):
    name = "s3"

    def _client(self):
        import boto3

        # Credentials resolve through the standard AWS chain: on EC2 this is
        # the attached LabInstanceProfile; locally, temporary credentials
        # from AWS Details. Nothing is hardcoded.
        return boto3.client("s3", region_name=current_app.config["S3_REGION"])

    def _bucket(self) -> str:
        bucket = current_app.config["S3_BUCKET"]
        if not bucket:
            # Startup validation normally catches this; kept as a guard.
            current_app.logger.error("S3 storage selected but S3_BUCKET is empty")
            raise StorageError("File storage is misconfigured. Please contact the lab staff.")
        return bucket

    def _guard(self, action: str, key: str, fn):
        """Run an S3 call, converting SDK failures into user-safe
        StorageErrors. Only key + error code are logged: never credentials."""
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            return fn()
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "Unknown")
            current_app.logger.error("S3 %s failed for %s: %s", action, key, code)
            if code in ("NoSuchKey", "404"):
                raise StorageError("The stored file is no longer available.")
            raise StorageError("File storage is temporarily unavailable. Please retry.")
        except BotoCoreError as exc:
            current_app.logger.error("S3 %s failed for %s: %s", action, key, type(exc).__name__)
            raise StorageError("File storage is temporarily unavailable. Please retry.")

    def store(self, stream, key: str, content_type: str) -> None:
        bucket = self._bucket()
        self._guard("put_object", key, lambda: self._client().put_object(
            Bucket=bucket,
            Key=key,
            Body=stream.read(),
            ContentType=content_type,
            ServerSideEncryption="AES256",
        ))

    def retrieve_stream(self, key: str):
        bucket = self._bucket()
        obj = self._guard("get_object", key, lambda: self._client().get_object(Bucket=bucket, Key=key))
        return obj["Body"]

    def download_url(self, key: str) -> str | None:
        bucket = self._bucket()
        # Short-lived presigned GET; expiry kept small because Learner Lab
        # credentials expire with the session.
        return self._guard("presigned_url", key, lambda: self._client().generate_presigned_url(
            "get_object",
            Params={"Bucket": bucket, "Key": key},
            ExpiresIn=current_app.config["PRESIGNED_URL_TTL_SECONDS"],
        ))

    def delete(self, key: str) -> None:
        # Best-effort cleanup of a stored object whose DB transaction failed.
        # With versioning enabled this leaves a delete marker + prior versions
        # (documented in docs/AWS_DEPLOYMENT.md); lifecycle rules can prune.
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            self._client().delete_object(Bucket=self._bucket(), Key=key)
        except (ClientError, BotoCoreError) as exc:
            current_app.logger.warning("S3 cleanup failed for %s: %s", key, type(exc).__name__)
        except StorageError:
            pass


def get_backend() -> StorageBackend:
    backend = current_app.config["STORAGE_BACKEND"]
    if backend == "s3":
        if not current_app.config.get("S3_BUCKET"):
            raise StorageError("File storage is misconfigured (S3_BUCKET not set).")
        return S3Storage()
    if backend == "local":
        return LocalStorage()
    raise RuntimeError(f"Unknown STORAGE_BACKEND: {backend}")


def save_upload(file_storage) -> StoredFile:
    """Validate and store a werkzeug FileStorage; returns metadata for the
    Attachment row. Caller must persist the metadata in the same transaction."""
    content_type = (file_storage.mimetype or "application/octet-stream")[:120]
    ext = _validate_upload(file_storage.filename, file_storage.stream)
    key = _safe_key(ext)
    backend = get_backend()
    backend.store(file_storage.stream, key, content_type)
    file_storage.stream.seek(0, os.SEEK_END)
    size = file_storage.stream.tell()
    return StoredFile(storage_key=key, content_type=content_type, file_size=size, backend=backend.name)


def discard_upload(stored: StoredFile) -> None:
    """Best-effort removal of a stored object whose database transaction
    failed, so storage and PostgreSQL do not drift apart. Never raises."""
    try:
        backend = get_backend()
        if backend.name == stored.backend:
            backend.delete(stored.storage_key)
    except Exception as exc:  # cleanup is advisory; the error path continues
        current_app.logger.warning("upload cleanup failed for %s: %s", stored.storage_key, type(exc).__name__)
