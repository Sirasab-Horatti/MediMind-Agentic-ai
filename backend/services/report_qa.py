"""
MediMind 6.0 - controlled medical-report question answering.

Flow (spec section 21):

    User question -> intent detection -> identify report
      -> retrieve AUTHORIZED report data -> trusted evidence when needed
      -> compose answer (cited) -> response

Hard rules:
  * patient-specific answers come ONLY from the patient's own stored
    reports - never from generic model knowledge
  * generic MEDICAL-EDUCATION questions ("what does ejection fraction
    mean?") are answered from the built-in explanation glossary and
    clearly labelled as general information
  * when data is missing the answer says so - nothing is invented
  * answers may be localized via the existing 5.0 language service;
    medical VALUES are never altered by translation
"""

from __future__ import annotations

import json
import re

from sqlalchemy.orm import Session

from backend.database.tables import MedicalReport, User
from backend.utils import audit

# ----------------------------------------------------------------------
# Intent detection (keyword-based, conservative)
# ----------------------------------------------------------------------

INTENT_EXPLAIN_REPORT = "explain_report"
INTENT_PARAMETER_MEANING = "parameter_meaning"
INTENT_PREVIOUS_REPORT = "previous_report"
INTENT_CHANGES = "changes"
INTENT_IMPORTANT_FINDINGS = "important_findings"
INTENT_GENERIC = "generic"

_PATTERNS: list[tuple[str, re.Pattern]] = [
    (INTENT_CHANGES, re.compile(
        r"\b(what|which)\b.*\b(chang\w*|different|differ\w*|compare\w*)\b|\bcompare\w*\b.*\breport", re.I)),
    (INTENT_PREVIOUS_REPORT, re.compile(
        r"\b(previous|last|earlier|prior)\b.*\breport|\bshow\b.*\bcardiac reports?\b", re.I)),
    (INTENT_PARAMETER_MEANING, re.compile(
        r"\b(what|explain)\b.*\b(mean|means|meaning|is)\b.*\??$|\bejection fraction\b.*\bmean", re.I)),
    (INTENT_IMPORTANT_FINDINGS, re.compile(
        r"\b(important|serious|urgent|review)\b.*\bfinding|\bread\b.*\bfinding", re.I)),
    (INTENT_EXPLAIN_REPORT, re.compile(
        r"\bexplain\b.*\breport|\bsummar\w*\b.*\breport|\bmy (cardiac|heart|diabetes) report\b", re.I)),
]

# Term lookup: aliases -> canonical parameter key
TERM_ALIASES: dict[str, str] = {
    "ejection fraction": "ejection_fraction",
    "ef": "ejection_fraction",
    "heart rate": "heart_rate",
    "pulse": "heart_rate",
    "rhythm": "rhythm",
    "pr interval": "pr_interval_ms",
    "qrs": "qrs_duration_ms",
    "qtc": "qtc_ms",
    "qt": "qt_ms",
    "axis": "axis",
    "troponin": "troponin",
    "ldl": "ldl_mg_dl",
    "hdl": "hdl_mg_dl",
    "cholesterol": "total_cholesterol_mg_dl",
    "triglycerides": "triglycerides_mg_dl",
    "glucose": "glucose_mg_dl",
    "blood pressure": "systolic_bp",
    "bp": "systolic_bp",
    # 8.5 diabetes terms
    "hba1c": "hba1c",
    "hb a1c": "hba1c",
    "a1c": "hba1c",
    "glycated hemoglobin": "hba1c",
    "glycated haemoglobin": "hba1c",
    "fasting glucose": "fasting_glucose",
    "fasting blood sugar": "fasting_glucose",
    "fbs": "fasting_glucose",
    "random glucose": "random_glucose",
    "random blood sugar": "random_glucose",
    "rbs": "random_glucose",
    "post prandial": "post_meal_glucose",
    "postprandial": "post_meal_glucose",
    "post-meal glucose": "post_meal_glucose",
    "urine glucose": "urine_glucose",
    "urine sugar": "urine_glucose",
    "urine ketones": "urine_ketones",
    "ketones": "urine_ketones",
    "insulin": "insulin",
}


def detect_intent(question: str) -> str:
    for intent, pattern in _PATTERNS:
        if pattern.search(question):
            return intent
    return INTENT_GENERIC


def detect_term(question: str) -> str | None:
    lowered = question.lower()
    for alias, parameter in TERM_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", lowered):
            return parameter
    return None


# ----------------------------------------------------------------------
# Multilingual answer fragments (values stay untranslated)
# ----------------------------------------------------------------------

FRAGMENTS: dict[str, dict[str, str]] = {
    "en": {
        "no_reports": "You have no medical reports uploaded yet. Open Medical Reports to upload one.",
        "no_cardiac": "No medical reports were found in your account.",
        "using_report": "Using your report from",
        "not_available": "Not available in the uploaded report.",
        "explain_intro": "Here is what your uploaded report documents:",
        "meaning_intro": "General medical information (not from your report):",
        "meaning_from_report": "From your latest report, your",
        "meaning_no_value": "You have no report documenting this value, so I cannot tell you YOUR result.",
        "changes_none": "No previous cardiac reports are available for comparison, so no changes can be described.",
        "changes_none_diabetes": "No previous diabetes reports are available for comparison, so no changes can be described.",
        "changes_intro": "Compared with your previous report:",
        "important_none": "No findings requiring professional review were identified in your latest cardiac report.",
        "important_none_diabetes": "No findings requiring professional review were identified in your latest diabetes report.",
        "important_intro": "Findings that require professional review:",
        "generic_note": "I can answer questions about YOUR uploaded reports. Try: \"Explain my cardiac report\", \"What does ejection fraction mean?\", \"What changed from my previous report?\", or \"Read the important findings\".",
        "citations": "Source",
        "disclaimer": "This is AI-generated decision support, not a medical diagnosis. Please discuss with a qualified healthcare professional.",
    },
}

_FALLBACK_LANGUAGE = "en"


def _fragments(language: str) -> dict[str, str]:
    """English fragments, overlaid with the requested language when known.

    MediMind 5.0's VoiceContext keeps the string dictionaries client-side;
    the backend stays conservative: unknown languages fall back to English
    and medical VALUES are never part of any translation.
    """
    return FRAGMENTS.get(language, FRAGMENTS[_FALLBACK_LANGUAGE])


def _latest_report(db: Session, user: User, report_type: str | None = None,
                   report_id: int | None = None) -> MedicalReport | None:
    query = db.query(MedicalReport).filter(MedicalReport.user_id == user.id)
    if report_id:
        return query.filter(MedicalReport.id == report_id).first()
    if report_type:
        query = query.filter(MedicalReport.report_type == report_type)
    return query.order_by(MedicalReport.uploaded_at.desc()).first()


def _latest_report_for_parameter(db: Session, user: User, parameter: str,
                                 owning_specialty: str | None,
                                 report_id: int | None) -> MedicalReport | None:
    """Latest report of the parameter's specialty that actually documents it.

    Prefers the exact report_id (ownership is enforced by callers); falls
    back to scanning the user's own reports of the owning specialty
    newest-first and returning one whose extraction documents the
    parameter. Never returns another user's report.
    """
    if report_id:
        return (
            db.query(MedicalReport)
            .filter(MedicalReport.user_id == user.id, MedicalReport.id == report_id)
            .first()
        )
    candidates = (
        db.query(MedicalReport)
        .filter(
            MedicalReport.user_id == user.id,
            MedicalReport.report_type == (owning_specialty or "CARDIAC"),
            MedicalReport.extracted_data.isnot(None),
        )
        .order_by(MedicalReport.uploaded_at.desc())
        .limit(10)
        .all()
    )
    for report in candidates:
        try:
            extracted = json.loads(report.extracted_data or "{}")
        except (TypeError, ValueError):
            continue
        for row in extracted.get("parameters", []):
            if row.get("parameter") == parameter:
                return report
    return None


def _report_date_label(report: MedicalReport) -> str:
    stamp = report.report_date or report.uploaded_at
    return stamp.strftime("%d %b %Y") if stamp else "the uploaded report"


def _format_value(row: dict) -> str:
    value = row.get("display_value") or row.get("value") or ""
    unit = row.get("unit") or ""
    if unit and not str(value).endswith(unit):
        return f"{value} {unit}".strip()
    return str(value)


# ----------------------------------------------------------------------
# Public entry point
# ----------------------------------------------------------------------


def answer_report_question(db: Session, user: User | None, question: str,
                           report_id: int | None, language: str = "en") -> dict:
    """Answer one controlled report question. Never fabricates."""
    language = language or "en"
    frag = _fragments(language)
    intent = detect_intent(question)
    parameter = detect_term(question)

    # Anonymous users get generic guidance only (no data leak possible)
    if user is None:
        return {
            "intent": intent,
            "answer": (
                "Please log in and upload a medical report first - I can only "
                "discuss reports stored in your own account."
            ),
            "report_id": None,
            "citations": [],
            "disclaimer": frag["disclaimer"],
            "language": language,
        }

    if intent == INTENT_PARAMETER_MEANING and parameter:
        return _answer_parameter_meaning(db, user, parameter, report_id, language, frag)

    if intent == INTENT_CHANGES:
        return _answer_changes(db, user, report_id, language, frag)

    if intent == INTENT_PREVIOUS_REPORT:
        return _answer_previous_report(db, user, language, frag)

    if intent == INTENT_IMPORTANT_FINDINGS:
        return _answer_important_findings(db, user, report_id, language, frag)

    if intent == INTENT_EXPLAIN_REPORT or intent == INTENT_GENERIC:
        return _answer_explain_report(db, user, report_id, language, frag, question)

    return _answer_explain_report(db, user, report_id, language, frag, question)


# ----------------------------------------------------------------------
# Intent handlers
# ----------------------------------------------------------------------


def _answer_parameter_meaning(db: Session, user: User, parameter: str,
                              report_id: int | None, language: str, frag: dict) -> dict:
    """Explain a medical term; include the patient's value ONLY from their
    report. 8.5: looks across ALL implemented specialties - the term's
    home specialty explains it, and the user's OWN report documenting
    that parameter provides the personal value (never the other way)."""
    from specialty_analyzers import IMPLEMENTED_SPECIALTIES

    label = None
    explanation = None
    owning_specialty = None
    for specialty in IMPLEMENTED_SPECIALTIES:
        if specialty == "CARDIAC":
            from specialty_analyzers.cardiac_report_analyzer import EXPLANATIONS, FIELD_LABELS
        elif specialty == "DIABETES":
            from specialty_analyzers.diabetes_report_analyzer import EXPLANATIONS, FIELD_LABELS
        else:  # pragma: no cover - future specialties
            continue
        if parameter in FIELD_LABELS:
            label = FIELD_LABELS[parameter]
            explanation = EXPLANATIONS.get(parameter)
            owning_specialty = specialty
            break
    label = label or parameter.replace("_", " ").title()
    report = _latest_report_for_parameter(db, user, parameter, owning_specialty, report_id)

    citations: list[dict] = [{
        "source": "MediMind patient-education glossary (built-in)",
        "note": "General information - not specific to your health",
    }]

    if report is None or not report.extracted_data:
        explanation_text = explanation or f"{label}: {frag['not_available']}"
        answer = (
            f"{frag['meaning_intro']} {explanation_text} "
            f"{frag['meaning_no_value']}"
        )
        return {
            "intent": "parameter_meaning", "answer": answer, "report_id": None,
            "citations": citations, "disclaimer": frag["disclaimer"], "language": language,
        }

    try:
        extracted = json.loads(report.extracted_data or "{}")
    except (TypeError, ValueError):
        extracted = {}
    rows = {row.get("parameter"): row for row in extracted.get("parameters", []) if row.get("parameter")}
    row = rows.get(parameter)
    if row:
        answer = (
            f"{frag['meaning_intro']} {explanation or label + ':'} "
            f"{frag['meaning_from_report']} report ({_report_date_label(report)}) documents "
            f"{label.lower()} as {_format_value(row)}"
            + (f" (reference on report: {row.get('reference_range')})" if row.get("reference_range") else "")
            + "."
        )
    else:
        answer = (
            f"{frag['meaning_intro']} {label}: {explanation or ''} "
            f"{frag['not_available']} "
            f"Your latest report ({_report_date_label(report)}) does not document this value."
        )
    return {
        "intent": "parameter_meaning",
        "answer": answer,
        "report_id": report.id,
        "citations": citations,
        "disclaimer": frag["disclaimer"],
        "language": language,
    }


def _answer_explain_report(db: Session, user: User, report_id: int | None,
                           language: str, frag: dict, question: str) -> dict:
    from specialty_analyzers import IMPLEMENTED_SPECIALTIES

    report = _latest_report(db, user, None, report_id)
    if report is None:
        return {"intent": "explain_report", "answer": frag["no_reports"],
                "report_id": None, "citations": [],
                "disclaimer": frag["disclaimer"], "language": language}

    if report.report_type not in IMPLEMENTED_SPECIALTIES or not report.analysis_json:
        answer = (
            f"Your latest report ({_report_date_label(report)}) is a "
            f"{report.report_type} document. Specialized analysis for this report "
            "type is not yet available, so I can only confirm it is stored securely."
        )
        return {"intent": "explain_report", "answer": answer, "report_id": report.id,
                "citations": [], "disclaimer": frag["disclaimer"], "language": language}

    try:
        extracted = json.loads(report.extracted_data or "{}")
        analysis = json.loads(report.analysis_json or "{}")
    except (TypeError, ValueError):
        extracted, analysis = {}, {}
    rows = extracted.get("parameters", [])
    specialty_label = (report.report_type or "").lower()
    if not rows:
        answer = (
            f"Your latest {specialty_label} report ({_report_date_label(report)}) was processed, "
            f"but no structured {specialty_label} values could be identified in it. You can "
            "download the original and share it with your healthcare professional."
        )
        return {"intent": "explain_report", "answer": answer, "report_id": report.id,
                "citations": [], "disclaimer": frag["disclaimer"], "language": language}

    parts = [f"{frag['using_report']} {_report_date_label(report)}:"]
    parts.append(frag["explain_intro"])
    for row in rows[:8]:
        parts.append(f"- {row.get('label', row.get('parameter'))}: {_format_value(row)}")
    if extracted.get("impression"):
        parts.append(
            f"- The report's own impression states: \"{extracted['impression'][:200]}\" "
            "(reported by the source document)."
        )
    findings = analysis.get("findings", [])
    review_items = [f for f in findings if f.get("severity") in ("review", "important_review", "urgent")]
    if review_items:
        parts.append(
            f"{len(review_items)} item(s) require professional review - open the report "
            "in Medical Reports for the full details and sources."
        )
    citations = _evidence_citations(db, analysis, report.report_type)
    return {
        "intent": "explain_report",
        "answer": "\n".join(parts),
        "report_id": report.id,
        "citations": citations,
        "disclaimer": frag["disclaimer"],
        "language": language,
    }


def _answer_previous_report(db: Session, user: User, language: str, frag: dict) -> dict:
    reports = (
        db.query(MedicalReport)
        .filter(
            MedicalReport.user_id == user.id,
            MedicalReport.report_type.in_(["CARDIAC", "DIABETES"]),
        )
        .order_by(MedicalReport.uploaded_at.desc())
        .limit(3)
        .all()
    )
    if not reports:
        return {"intent": "previous_report", "answer": frag["no_cardiac"],
                "report_id": None, "citations": [],
                "disclaimer": frag["disclaimer"], "language": language}
    lines = ["Your reports (newest first):"]
    for index, report in enumerate(reports, start=1):
        lines.append(f"{index}. {_report_date_label(report)} - status: {report.status}"
                     f"{' (reviewed by a doctor)' if report.review_status == 'REVIEWED' else ''}")
    return {
        "intent": "previous_report",
        "answer": "\n".join(lines),
        "report_id": reports[0].id,
        "citations": [],
        "disclaimer": frag["disclaimer"],
        "language": language,
    }


def _latest_specialized_report(db: Session, user: User,
                               report_id: int | None) -> MedicalReport | None:
    """Latest report from ANY implemented specialty (8.5).

    Prefers the exact report_id (ownership checked); otherwise scans the
    user's own reports newest-first and returns the first one that has
    analysis JSON. When the question names a specialty explicitly
    ("my cardiac report" / "my diabetes report"), the caller should use
    ``_latest_report`` with that type - this helper is the generic path.
    """
    if report_id:
        row = (
            db.query(MedicalReport)
            .filter(MedicalReport.user_id == user.id, MedicalReport.id == report_id)
            .first()
        )
        if row is not None:
            return row
    return (
        db.query(MedicalReport)
        .filter(
            MedicalReport.user_id == user.id,
            MedicalReport.report_type.in_(["CARDIAC", "DIABETES"]),
            MedicalReport.analysis_json.isnot(None),
        )
        .order_by(MedicalReport.uploaded_at.desc())
        .first()
    )


def _answer_changes(db: Session, user: User, report_id: int | None,
                    language: str, frag: dict) -> dict:
    from specialty_analyzers import IMPLEMENTED_SPECIALTIES

    # Prefer the specialty the question names, else newest analyzed report
    report = None
    for specialty in ("CARDIAC", "DIABETES"):
        if specialty not in IMPLEMENTED_SPECIALTIES:
            continue
        report = _latest_report(db, user, specialty, report_id)
        if report is not None:
            break
    report = report or _latest_specialized_report(db, user, report_id)
    if report is None or not report.analysis_json:
        return {"intent": "changes", "answer": frag["no_cardiac"], "report_id": None,
                "citations": [], "disclaimer": frag["disclaimer"], "language": language}
    try:
        analysis = json.loads(report.analysis_json or "{}")
    except (TypeError, ValueError):
        analysis = {}
    comparison = (analysis.get("suggestions") or {}).get("comparison") or {}
    changes = comparison.get("changes") or []
    if not changes:
        changes_none = (
            frag["changes_none_diabetes"]
            if (report.report_type or "").upper() == "DIABETES" else frag["changes_none"]
        )
        answer = (
            f"{changes_none} "
            f"Your latest {(report.report_type or '').lower()} report is from {_report_date_label(report)}."
        )
    else:
        parts = [f"{frag['changes_intro']}"]
        for change in changes[:6]:
            parts.append(
                f"- {change['label']}: previous {change['previous']} {change['unit']}, "
                f"current {change['current']} {change['unit']} "
                f"(change {change['change']:+g} {change['unit']})."
            )
        parts.append(
            "MediMind does not label these changes as improving or worsening - "
            "please discuss them with your healthcare professional."
        )
        answer = "\n".join(parts)
    return {
        "intent": "changes",
        "answer": answer,
        "report_id": report.id,
        "citations": _evidence_citations(db, analysis, report.report_type),
        "disclaimer": frag["disclaimer"],
        "language": language,
    }


def _answer_important_findings(db: Session, user: User, report_id: int | None,
                               language: str, frag: dict) -> dict:
    report = _latest_specialized_report(db, user, report_id)
    if report is None or not report.analysis_json:
        return {"intent": "important_findings", "answer": frag["no_cardiac"],
                "report_id": None, "citations": [],
                "disclaimer": frag["disclaimer"], "language": language}
    try:
        analysis = json.loads(report.analysis_json or "{}")
    except (TypeError, ValueError):
        analysis = {}
    findings = [f for f in analysis.get("findings", [])
                if f.get("severity") in ("review", "important_review", "urgent")]
    if not findings:
        answer = (
            frag["important_none_diabetes"]
            if (report.report_type or "").upper() == "DIABETES" else frag["important_none"]
        )
    else:
        parts = [frag["important_intro"]]
        for finding in findings[:6]:
            parts.append(f"- {finding['finding']}: {finding['reason']}")
        parts.append(
            "Please discuss these findings with a qualified healthcare professional."
        )
        answer = "\n".join(parts)
    return {
        "intent": "important_findings",
        "answer": answer,
        "report_id": report.id,
        "citations": _evidence_citations(db, analysis, report.report_type),
        "disclaimer": frag["disclaimer"],
        "language": language,
    }


def _evidence_citations(db: Session, analysis: dict,
                        report_type: str | None = None) -> list[dict]:
    """Resolve the evidence source keys used by findings to library metadata."""
    if (report_type or "").upper() == "DIABETES":
        from medical_rules.diabetes_rules import source_attribution
    else:
        from medical_rules.cardiac_rules import source_attribution

    keys: list[str] = []
    for finding in analysis.get("findings", []):
        key = finding.get("source")
        if key and key not in keys:
            keys.append(key)
    if not keys:
        return []
    from backend.database.tables import EvidenceSource

    rows = db.query(EvidenceSource).filter(EvidenceSource.source_key.in_(keys)).all()
    by_key = {row.source_key: row for row in rows}
    citations = []
    for key in keys[:4]:
        row = by_key.get(key)
        citations.append({
            "source": source_attribution(key),
            "source_key": key,
            "organization": row.organization if row else None,
            "document_title": row.document_title if row else None,
            "version": row.version if row else None,
            "url": row.url if row else None,
        })
    return citations
