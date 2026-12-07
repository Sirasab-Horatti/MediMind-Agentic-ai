"""
MediMind 6.0 - document extraction service.

Pipeline:

    bytes (PDF | text | image)
      -> text extraction (pypdf for PDFs; plain text passthrough)
      -> report-type classification (keyword scoring, conservative)
      -> cleaned, bounded text stored on the report row

Images are stored and previewable, but v1 performs NO OCR - there is no
bundled OCR engine, and the system never fabricates extracted values, so
image reports get an honest "extraction unavailable" status.

Only the cleaned, bounded text is stored (never raw OCR dumps, never the
raw binary). All processing is synchronous and bounded (page/char caps)
so a pathological document can't exhaust resources.
"""

from __future__ import annotations

import re

MAX_TEXT_CHARS = 120_000  # bounded cleaned text kept per report
MAX_PDF_PAGES = 25

# ----------------------------------------------------------------------
# Text extraction
# ----------------------------------------------------------------------


class DocumentExtractionError(Exception):
    """Raised when text cannot be extracted (honest failure, no fallback)."""


def extract_text(data: bytes, mime: str) -> str:
    """Extract bounded, cleaned text from document bytes.

    PDFs use pypdf (pure Python). Text files decode as UTF-8 (with a
    lenient latin-1 fallback for locally-produced files). Images raise
    DocumentExtractionError - the caller records the honest UNAVAILABLE
    extraction status.
    """
    if mime == "application/pdf":
        return _extract_pdf_text(data)
    if mime == "text/plain":
        return _clean_text(_decode_text(data))
    raise DocumentExtractionError(
        "Text extraction is not available for this document type. "
        "The image is stored securely; upload a PDF or text version of the "
        "report for automated extraction."
    )


def _decode_text(data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1", errors="replace")


def _extract_pdf_text(data: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - dependency guard
        raise DocumentExtractionError(
            "PDF text extraction is unavailable on this server."
        ) from exc
    try:
        import io
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001 - encrypted/corrupt PDFs
        raise DocumentExtractionError(
            "The PDF could not be read (it may be corrupted or password-protected)."
        ) from exc

    pages_text: list[str] = []
    for page in reader.pages[:MAX_PDF_PAGES]:
        try:
            pages_text.append(page.extract_text() or "")
        except Exception:  # noqa: BLE001 - skip unreadable pages
            pages_text.append("")
    combined = "\n\n".join(part for part in pages_text if part.strip())
    cleaned = _clean_text(combined)
    if not cleaned:
        raise DocumentExtractionError(
            "No selectable text was found in the PDF (it may be a scanned image). "
            "Text extraction is not available for scanned documents yet."
        )
    return cleaned


def _clean_text(text: str) -> str:
    """Normalize whitespace and cap length (bounded storage, no raw dumps)."""
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()[:MAX_TEXT_CHARS]


# ----------------------------------------------------------------------
# Report type classification (keyword scoring - conservative)
# ----------------------------------------------------------------------

_CLASSIFICATION_SIGNALS: dict[str, dict[str, tuple[tuple[str, int], ...]]] = {
    # 8.5: diabetes needs a strong diabetes-specific marker (HbA1c,
    # fasting/random/post-meal glucose, urine ketones, insulin). A bare
    # "glucose" value is a WEAK signal only - it never classifies a
    # document as DIABETES on its own.
    "DIABETES": {
        "strong": (
            ("hba1c", 6), ("hb a1c", 6), ("glycated haemoglobin", 6),
            ("glycated hemoglobin", 6), ("glycosylated haemoglobin", 6),
            ("fasting blood sugar", 5), ("fasting plasma glucose", 5),
            ("fasting glucose", 5), ("fbs", 4), ("random blood sugar", 5),
            ("random glucose", 5), ("rbs", 4), ("post prandial", 5),
            ("postprandial", 5), ("ppbs", 4), ("pp sugar", 4),
            ("urine ketones", 4), ("ketonuria", 4), ("fasting insulin", 4),
            ("diabetes panel", 5), ("diabetic profile", 5),
        ),
        "weak": (
            ("diabetes", 2), ("diabetic", 2), ("glucose", 1),
            ("blood sugar", 2), ("insulin", 1), ("ketones", 2),
            ("urine sugar", 2), ("polyuria", 1), ("polydipsia", 1),
        ),
    },
    "CARDIAC": {
        "strong": (
            ("ecg", 6), ("e.c.g", 6), ("ekg", 6), ("electrocardiogram", 6),
            ("echocardiogram", 6), ("echo report", 5), ("ejection fraction", 5),
            ("troponin", 4), ("pr interval", 4), ("qrs", 4), ("qtc", 4),
            ("2d echo", 5), ("ecg report", 5),
        ),
        "weak": (
            ("rhythm", 2), ("sinus", 2), ("lipid profile", 1), ("cholesterol", 1),
            ("tmt", 2), ("angiography", 2), ("angina", 1), ("bp", 1),
        ),
    },
    "CBC": {
        "strong": (
            ("complete blood count", 6), ("cbc", 5), ("hemoglobin", 3),
            ("wbc", 3), ("platelet", 3), ("rbc count", 3), ("haemoglobin", 3),
        ),
        "weak": (("blood count", 2), ("mcv", 2), ("neutrophils", 1)),
    },
    "RENAL": {
        "strong": (
            ("creatinine", 4), ("egfr", 5), ("blood urea", 4), ("kidney function", 5),
            ("serum creatinine", 5),
        ),
        "weak": (("urea", 2), ("uric acid", 1)),
    },
    "LIVER": {
        "strong": (
            ("liver function", 5), ("sgpt", 4), ("sgot", 4), ("bilirubin", 4),
            ("alt ", 2), ("ast ", 2), ("lft", 4), ("alkaline phosphatase", 3),
        ),
        "weak": (("albumin", 1), ("ggt", 2)),
    },
    "GENERAL_LAB": {
        "strong": (
            ("lipid profile", 4), ("laboratory report", 2), ("lab report", 2),
            ("pathology report", 3), ("blood report", 2),
        ),
        "weak": (("cholesterol", 1), ("glucose", 1), ("test name", 1), ("reference value", 1)),
    },
}


def classify_report_type(text: str) -> dict:
    """Classify the report type from document text.

    Returns ``{"report_type", "classification_confidence", "signals"}``.
    CARDIAC only wins when it has real cardiac signal; generic lab words
    alone never classify a document as CARDIAC. No signal -> OTHER.
    """
    if not text:
        return {"report_type": "OTHER", "classification_confidence": 0.0, "signals": []}

    lowered = text.lower()
    scores: dict[str, int] = {}
    signals: list[dict] = []

    for report_type, groups in _CLASSIFICATION_SIGNALS.items():
        score = 0
        for group_weight in ("strong", "weak"):
            for term, weight in groups.get(group_weight, ()):
                if term in lowered:
                    score += weight
                    signals.append({"term": term, "report_type": report_type,
                                    "weight": weight, "strength": group_weight})
        if score:
            scores[report_type] = score

    if not scores:
        return {"report_type": "OTHER", "classification_confidence": 0.0, "signals": []}

    best_type = max(scores, key=lambda k: scores[k])
    total = sum(scores.values())
    confidence = round(min(1.0, scores[best_type] / max(total, 1)), 2) if total else 0.0

    # Guard: cardiac needs a strong cardiac marker, not just cholesterol
    if best_type == "CARDIAC":
        strong_hit = any(
            s["report_type"] == "CARDIAC" and s["strength"] == "strong" for s in signals
        )
        if not strong_hit:
            generic = scores.get("GENERAL_LAB", 0)
            best_type = "GENERAL_LAB" if generic else "OTHER"
            confidence = 0.3
            return {
                "report_type": best_type,
                "classification_confidence": confidence,
                "signals": signals,
            }

    # Guard (8.5 §4): diabetes needs a strong diabetes-specific marker -
    # a passing mention of "diabetes"/"glucose" never classifies alone.
    if best_type == "DIABETES":
        strong_hit = any(
            s["report_type"] == "DIABETES" and s["strength"] == "strong" for s in signals
        )
        if not strong_hit:
            generic = scores.get("GENERAL_LAB", 0)
            best_type = "GENERAL_LAB" if generic else "OTHER"
            confidence = 0.3
            return {
                "report_type": best_type,
                "classification_confidence": confidence,
                "signals": signals,
            }

    return {
        "report_type": best_type,
        "classification_confidence": confidence,
        "signals": signals[:12],
    }


# ----------------------------------------------------------------------
# Section helpers (shared by analyzers)
# ----------------------------------------------------------------------

IMPRESSION_HEADING = re.compile(
    r"^\s*(impression|conclusion|interpretation|summary)\s*:?\s*$",
    re.IGNORECASE | re.MULTILINE,
)
IMPRESSION_INLINE = re.compile(
    r"(impression|conclusion|interpretation|summary)\s*[:\-]\s*(.+)",
    re.IGNORECASE,
)


def extract_impression(text: str) -> dict | None:
    """Pull the physician impression/conclusion section VERBATIM.

    The returned text is attributed to the source document - MediMind
    never rewrites or extends it. Bounded to 800 characters.
    """
    if not text:
        return None

    heading = IMPRESSION_HEADING.search(text)
    if heading:
        remainder = text[heading.end():].strip()
        # Stop at the next ALL-CAPS-ish section heading or double blank line
        stop = re.search(r"\n\s*[A-Z][A-Z \-/()]{3,}\s*:?\s*\n", remainder)
        section = remainder[: stop.start()] if stop else remainder
        section = section.strip()
        if section:
            return {"text": section[:800], "section": heading.group(1).title(),
                    "located": True}

    inline = IMPRESSION_INLINE.search(text)
    if inline:
        return {"text": inline.group(2).strip()[:800],
                "section": inline.group(1).title(), "located": True}

    return None
