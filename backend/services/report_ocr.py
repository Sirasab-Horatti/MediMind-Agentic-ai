"""
MediMind 13.0 - optional, conservative OCR for image reports.

Design rules:

  * OCR is optional. If no OCR engine is installed, the report is stored and
    the extraction status says so honestly - nothing is invented.
  * Only text the engine actually returns is used. There is no dictionary
    correction, no unit guessing and no value completion.
  * Low-confidence output is not returned as usable text. A poor photograph
    produces an unusable result, not a fabricated one.
  * Bounded input: file size, decoded pixel count and output length are all
    capped before any text reaches the extraction pipeline.

The engine is discovered at call time so a deployment can install
``pytesseract`` plus the Tesseract binary without code changes.
"""

from __future__ import annotations

import io
import shutil

MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 20_000_000
MAX_TEXT_CHARS = 20_000
MIN_WORD_CONFIDENCE = 40
MIN_PAGE_CONFIDENCE = 60

_SUPPORTED_MIME = {"image/png", "image/jpeg", "image/jpg", "image/webp"}


def engine_status() -> dict:
    """Report whether a real OCR engine is usable, without raising."""
    if shutil.which("tesseract") is None:
        return {
            "available": False,
            "engine": None,
            "reason": (
                "OCR is not available on this server because no OCR engine "
                "is installed. Image reports are stored securely but their "
                "contents are not read automatically. "
                "Upload a PDF or text version for automated extraction."
            ),
        }
    try:
        import pytesseract  # noqa: F401
    except Exception:  # noqa: BLE001 - optional dependency
        return {
            "available": False,
            "engine": None,
            "reason": (
                "The Tesseract binary is present but the Python binding is not "
                "installed, so image text is not read automatically."
            ),
        }
    return {
        "available": True,
        "engine": "tesseract",
        "reason": "Local OCR engine available.",
    }


def extract_image_text(data: bytes, mime: str | None) -> dict:
    """Return extracted text plus an honest quality assessment.

    The result always has the same keys, so the caller never has to guess:

        available, reliable, text, confidence, engine, reason, word_count
    """
    result = {
        "available": False,
        "reliable": False,
        "text": "",
        "confidence": None,
        "engine": None,
        "reason": "",
        "word_count": 0,
    }
    status = engine_status()
    result["available"] = status["available"]
    result["engine"] = status["engine"]
    result["reason"] = status["reason"]
    if not status["available"]:
        return result
    if (mime or "").lower() not in _SUPPORTED_MIME:
        result["reason"] = "This image format is not supported for OCR."
        return result
    if not data:
        result["reason"] = "The uploaded file was empty."
        return result
    if len(data) > MAX_IMAGE_BYTES:
        result["reason"] = "The image is too large for safe OCR processing."
        return result

    try:
        import pytesseract
        from PIL import Image

        image = Image.open(io.BytesIO(data))
        image.load()
        width, height = image.size
        if width * height > MAX_PIXELS:
            result["reason"] = "The image dimensions are too large for safe OCR."
            return result
        if image.mode not in ("L", "RGB"):
            image = image.convert("RGB")
        payload = pytesseract.image_to_data(
            image, lang="eng", config="--psm 6", output_type=pytesseract.Output.DICT,
        )
    except Exception:  # noqa: BLE001 - OCR must never crash an upload
        result["reason"] = "The image could not be processed by the OCR engine."
        return result

    words: list[str] = []
    confidences: list[float] = []
    lines: dict[tuple, list[str]] = {}
    for index, raw_text in enumerate(payload.get("text") or []):
        cleaned = (raw_text or "").strip()
        if not cleaned:
            continue
        try:
            confidence = float((payload.get("conf") or [])[index])
        except (TypeError, ValueError, IndexError):
            confidence = -1.0
        if confidence < MIN_WORD_CONFIDENCE:
            continue
        words.append(cleaned)
        confidences.append(confidence)
        key = (
            (payload.get("block_num") or [0] * (index + 1))[index],
            (payload.get("par_num") or [0] * (index + 1))[index],
            (payload.get("line_num") or [0] * (index + 1))[index],
        )
        lines.setdefault(key, []).append(cleaned)

    text = "\n".join(" ".join(items) for _key, items in lines.items())
    text = text[:MAX_TEXT_CHARS].strip()
    mean = round(sum(confidences) / len(confidences), 1) if confidences else 0.0
    result.update({
        "text": text,
        "confidence": mean,
        "word_count": len(words),
        "reliable": bool(text) and mean >= MIN_PAGE_CONFIDENCE,
    })
    if not text:
        result["reason"] = (
            "No readable text was found in the image. The document may be "
            "blurred, cropped or a photograph of a screen."
        )
    elif mean < MIN_PAGE_CONFIDENCE:
        result["reason"] = (
            "The image text was too unclear to use reliably. Nothing from this "
            "document was used as evidence."
        )
    else:
        result["reason"] = "Text recognised locally from the image."
    return result


__all__ = [
    "engine_status",
    "extract_image_text",
    "MAX_IMAGE_BYTES",
    "MIN_PAGE_CONFIDENCE",
]
