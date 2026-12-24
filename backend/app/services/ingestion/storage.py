"""Secure PDF upload validation, streaming SHA-256 hashing, and user-isolated storage."""

from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
import uuid

from fastapi import UploadFile

from app.core.config import settings

PDF_MAGIC_BYTES = b"%PDF-"
READ_CHUNK_SIZE = 1024 * 1024  # 1 MiB streaming buffer
ALLOWED_MIME_TYPES = {
    "application/pdf",
    "application/x-pdf",
    "application/octet-stream",  # tolerated only when .pdf extension & %PDF- magic bytes match
    "",
}
_INVALID_FILENAME_CHARS_RE = re.compile(r"[^\w.\- ()]+")


class FileValidationError(Exception):
    """Raised when an uploaded file fails type, signature, emptiness, or size validation."""

    def __init__(self, message: str, code: str = "INVALID_FILE") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


@dataclass
class SavedUpload:
    stored_filename: str
    original_filename: str
    relative_path: str
    absolute_path: Path
    mime_type: str
    file_size_bytes: int
    file_hash: str


def sanitize_display_filename(filename: str | None) -> str:
    """Strip paths and unsafe characters from user-supplied filename for safe display."""
    raw = Path(filename or "document.pdf").name
    cleaned = _INVALID_FILENAME_CHARS_RE.sub("_", raw).strip(" .")
    if not cleaned:
        cleaned = "document.pdf"
    if not cleaned.lower().endswith(".pdf"):
        cleaned = f"{cleaned}.pdf"
    return cleaned[:200]


def get_user_upload_dir(user_id: str) -> Path:
    base = settings.resolved_upload_dir.resolve()
    user_dir = (base / user_id).resolve()
    if base not in user_dir.parents:
        raise ValueError("Resolved user upload path escapes configured upload directory.")
    user_dir.mkdir(parents=True, exist_ok=True)
    return user_dir


async def save_validated_pdf(upload: UploadFile, user_id: str) -> SavedUpload:
    """Validate and stream-save a PDF under a UUID filename isolated by user_id."""
    raw_name = (upload.filename or "").strip()
    if not raw_name.lower().endswith(".pdf"):
        raise FileValidationError(
            "Only PDF files (.pdf) are supported.", code="UNSUPPORTED_FILE_TYPE"
        )

    content_type = (upload.content_type or "").split(";")[0].strip().lower()
    if content_type not in ALLOWED_MIME_TYPES:
        raise FileValidationError(
            f"Unsupported MIME type '{content_type}'. Expected application/pdf.",
            code="UNSUPPORTED_MIME_TYPE",
        )

    display_name = sanitize_display_filename(raw_name)
    stored_filename = f"{uuid.uuid4().hex}.pdf"
    user_dir = get_user_upload_dir(user_id)
    target_path = (user_dir / stored_filename).resolve()

    max_bytes = settings.max_upload_size_bytes
    hasher = hashlib.sha256()
    total_bytes = 0
    header_bytes = b""

    try:
        with target_path.open("wb") as out_file:
            while True:
                chunk = await upload.read(READ_CHUNK_SIZE)
                if not chunk:
                    break

                if len(header_bytes) < len(PDF_MAGIC_BYTES):
                    needed = len(PDF_MAGIC_BYTES) - len(header_bytes)
                    header_bytes += chunk[:needed]

                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise FileValidationError(
                        f"File exceeds maximum allowed size of {settings.max_upload_size_mb} MB.",
                        code="FILE_TOO_LARGE",
                    )

                hasher.update(chunk)
                out_file.write(chunk)

        if total_bytes == 0:
            raise FileValidationError("Uploaded file is empty.", code="EMPTY_FILE")

        if not header_bytes.startswith(PDF_MAGIC_BYTES):
            raise FileValidationError(
                "Invalid file signature. File does not appear to be a real PDF document.",
                code="INVALID_PDF_SIGNATURE",
            )
    except Exception:
        if target_path.exists():
            target_path.unlink(missing_ok=True)
        raise
    finally:
        await upload.close()

    relative_path = f"{user_id}/{stored_filename}"
    return SavedUpload(
        stored_filename=stored_filename,
        original_filename=display_name,
        relative_path=relative_path,
        absolute_path=target_path,
        mime_type="application/pdf",
        file_size_bytes=total_bytes,
        file_hash=hasher.hexdigest(),
    )


def resolve_stored_file(relative_or_abs_path: str) -> Path:
    """Safely resolve a stored document path inside upload_dir (guards path traversal)."""
    base = settings.resolved_upload_dir.resolve()
    candidate = Path(relative_or_abs_path)
    resolved = candidate.resolve() if candidate.is_absolute() else (base / candidate).resolve()
    if base not in resolved.parents:
        raise ValueError("Stored file path escapes upload directory.")
    return resolved


def delete_stored_file(file_path: str) -> bool:
    """Delete a stored PDF file from disk if it exists within the configured upload root."""
    try:
        resolved = resolve_stored_file(file_path)
    except ValueError:
        return False
    if resolved.exists() and resolved.is_file():
        resolved.unlink(missing_ok=True)
        return True
    return False
