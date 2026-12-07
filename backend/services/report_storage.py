"""
MediMind 6.0 - secure storage for uploaded medical report documents.

Design (privacy first):

  * Files are stored OUTSIDE any web-served directory, under
    ``uploads/medical_reports/{user_id}/{uuid}.{ext}``.
  * On-disk names are opaque UUIDs - the user's original file name is
    kept as metadata ONLY (sanitized for display), never used for paths.
  * Every read/write/delete goes through this module, so paths can never
    be user-controlled (no traversal, no absolute paths).
  * Documents are served exclusively through an authorized FastAPI
    endpoint after an ownership/assignment check + audit entry - never
    via a static file mount or public URL.
  * Safe deletion removes the file first, then lets the DB row cascade.

OCR note: image documents are stored and previewable, but v1 performs no
OCR (no bundled OCR engine). The system says so honestly instead of
fabricating extracted values.
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path

from backend.config import settings

# MIME types accepted for upload (validated against the FIRST bytes of
# the actual file too - see sniffing in the upload route).
PDF_MIME = "application/pdf"
TEXT_MIME = "text/plain"
IMAGE_MIMES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
}
SUPPORTED_MIMES = {PDF_MIME, TEXT_MIME, *IMAGE_MIMES.keys()}

# Human-readable support matrix for the UI / API metadata
FORMAT_SUPPORT = {
    "pdf": {
        "mime": PDF_MIME,
        "label": "PDF report",
        "extraction": "supported",
    },
    "txt": {
        "mime": TEXT_MIME,
        "label": "Plain text report",
        "extraction": "supported",
    },
    "png": {
        "mime": "image/png",
        "label": "PNG image (stored & previewable - text extraction not available yet)",
        "extraction": "unavailable",
    },
    "jpg": {
        "mime": "image/jpeg",
        "label": "JPEG image (stored & previewable - text extraction not available yet)",
        "extraction": "unavailable",
    },
}

_PDF_MAGIC = b"%PDF-"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_JPEG_MAGIC = b"\xff\xd8\xff"

_STORAGE_ROOT: Path | None = None


def storage_root() -> Path:
    """Root directory for all medical report files (created on demand)."""
    global _STORAGE_ROOT
    if _STORAGE_ROOT is None:
        _STORAGE_ROOT = Path(settings.MEDICAL_REPORTS_DIR).resolve()
    _STORAGE_ROOT.mkdir(parents=True, exist_ok=True)
    return _STORAGE_ROOT


def user_dir(user_id: int) -> Path:
    """The storage folder for one user's reports (never user-named)."""
    if not isinstance(user_id, int) or user_id <= 0:
        raise ValueError("Invalid user id for report storage.")
    path = storage_root() / str(user_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def sanitize_display_name(name: str) -> str:
    """Original file name kept for display only - sanitized, length-capped.

    The value is NEVER used to build a filesystem path (opaque UUIDs are),
    but we still neutralize control characters and path separators so it
    renders safely in the UI and audit metadata.
    """
    cleaned = re.sub(r"[^\w .()\[\]-]", "_", (name or "").strip())
    cleaned = re.sub(r"_+", "_", cleaned).strip("._")
    return cleaned[:200] or "report"


def sniff_file_type(data: bytes, declared_mime: str) -> str | None:
    """Return the ACTUAL supported type by magic bytes, else None.

    The declared MIME type is not trusted for acceptance decisions; when
    content inspection is inconclusive (e.g. .txt has no signature), the
    declared type is accepted only for text/plain.
    """
    if data.startswith(_PDF_MAGIC):
        return PDF_MIME
    if data.startswith(_PNG_MAGIC):
        return "image/png"
    if data.startswith(_JPEG_MAGIC):
        return "image/jpeg"
    if declared_mime == TEXT_MIME:
        # Text has no reliable signature: require it to decode as UTF-8
        # (strict) and contain no NUL bytes, which indicate binary data.
        if b"\x00" not in data[:4096]:
            try:
                data[:65536].decode("utf-8")
                return TEXT_MIME
            except UnicodeDecodeError:
                return None
    return None


def save_report_file(user_id: int, data: bytes, actual_mime: str) -> tuple[str, Path]:
    """Persist one report document. Returns (stored_name, absolute_path)."""
    ext = {PDF_MIME: ".pdf", TEXT_MIME: ".txt", **IMAGE_MIMES}.get(actual_mime)
    if ext is None:
        raise ValueError("Unsupported file type for storage.")
    stored_name = f"{uuid.uuid4().hex}{ext}"
    destination = user_dir(user_id) / stored_name
    # Defense in depth: the resolved path must stay inside the user dir
    if destination.parent.resolve() != user_dir(user_id).resolve():
        raise ValueError("Resolved storage path escaped the user directory.")
    destination.write_bytes(data)
    return stored_name, destination


def read_report_file(user_id: int, stored_name: str) -> bytes:
    """Read a stored report after verifying the path is inside the user dir."""
    directory = user_dir(user_id)
    candidate = (directory / stored_name).resolve()
    if candidate.parent != directory.resolve() or not candidate.is_file():
        raise FileNotFoundError("Report file not found.")
    return candidate.read_bytes()


def delete_report_file(user_id: int, stored_name: str) -> bool:
    """Delete a stored report; returns True when a file was removed."""
    try:
        directory = user_dir(user_id)
        candidate = (directory / stored_name).resolve()
        if candidate.parent != directory.resolve() or not candidate.is_file():
            return False
        candidate.unlink()
        return True
    except (OSError, ValueError):
        return False


def max_file_size_bytes() -> int:
    return max(1, settings.MEDICAL_REPORT_MAX_SIZE_MB) * 1024 * 1024
