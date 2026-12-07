"""
MediMind 12.0 - guided, resumable assessment workflow.

The workflow turns the existing clinical engines into a staged conversation:

    SYMPTOMS -> QUESTIONS -> REPORTS -> REVIEW -> ASSESSMENT

Nothing here predicts a disease. Every stage recomputes structured evidence
with ``clinical_intelligence.assess`` (which composes the 11.0 reasoning
engine) and passes the result to the single patient-facing gate in
``assessment_gate``. Until that gate authorizes a condition, no condition
name is returned to the client at all - not in a question, not in a summary,
not in a "possibility" list.

Design constraints implemented here:

  * emergency screening runs before any ordinary question;
  * at most six ordinary questions per round, at most two rounds;
  * a skipped question stays UNKNOWN and is never sent to the engine as an
    absent finding;
  * an uploaded report is only used after the patient confirms that the
    extracted findings are theirs and relate to these symptoms;
  * no test value is invented: unrecognised text stays text, and an
    unreadable report contributes nothing;
  * the session is resumable and owner-only.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from backend.database.tables import (
    AssessmentSession,
    DiseaseFinding,
    MedicalReport,
    Prediction,
    ReportObservation,
    User,
    STAGE_ASSESSMENT,
    STAGE_QUESTIONS,
    STAGE_REPORTS,
    STAGE_REVIEW,
    STAGE_SYMPTOMS,
    SymptomRecord,
)
from backend.services import assessment_gate
from backend.services import clinical_intelligence
from backend.services import evidence_reasoning
from backend.services import followup_engine
from backend.services import health_guidance
from backend.services.patient_context import collect_patient_context

ENGINE_VERSION = "assessment-workflow-13.8"

# 13.8 - patient-entered laboratory values.
#
# A patient may type a value that is printed on their own report. Only a small
# allow-list of parameters is accepted, each with one expected unit and a
# plausibility window; anything else is ignored rather than guessed or
# converted. A value outside the stored reference band supports a finding, a
# value inside it contradicts, and a value with no stored band only counts
# when the patient states the laboratory flagged it as abnormal. Nothing here
# creates a diagnosis - the gate still decides.
LAB_ENTRY_RULES = {
    "hba1c": {
        "label": "HbA1c", "unit": "%", "min": 3.0, "max": 20.0,
        "abnormal": "high",
    },
    "fasting_glucose": {
        "label": "Fasting glucose", "unit": "mg/dL", "min": 20.0, "max": 600.0,
        "abnormal": "high",
    },
    "random_glucose": {
        "label": "Random glucose", "unit": "mg/dL", "min": 20.0, "max": 800.0,
        "abnormal": "high",
    },
    "hemoglobin": {
        "label": "Haemoglobin", "unit": "g/dL", "min": 2.0, "max": 25.0,
        "abnormal": "low",
    },
    "troponin": {
        "label": "Troponin", "unit": "ng/mL", "min": 0.0, "max": 100.0,
        "abnormal": "high",
    },
}

MAX_QUESTIONS_PER_ROUND = 6
MAX_QUESTION_ROUNDS = 2

# A report older than this is shown, kept and explained, but its results are
# not used as current evidence. Acute tests (RDT, NS1, PCR) are time-bound.
REPORT_STALE_AFTER_DAYS = 365

# Units the extraction pipeline understands. An unrecognised unit is shown
# verbatim and flagged; it is never silently converted.
RECOGNISED_UNITS = {
    "%", "g/dl", "g/l", "mg/dl", "mg/l", "mmol/l", "umol/l", "µmol/l",
    "u/l", "iu/l", "miu/l", "ng/ml", "pg/ml", "mg/l", "meq/l", "mmol/mol",
    "/ul", "/µl", "/hpf", "/lpf", "10^3/ul", "10^3/µl", "10^6/ul",
    "10^6/µl", "copies/ml", "mm/hr", "mm/h", "seconds", "ratio", "index",
}

_UNIT_ALIASES = {
    "g/dl": "g/dl", "gm/dl": "g/dl", "g/l": "g/l",
    "mg/dl": "mg/dl", "mg%": "mg/dl",
    "mmol/l": "mmol/l", "umol/l": "umol/l", "µmol/l": "umol/l",
    "u/l": "u/l", "iu/l": "iu/l", "miu/l": "miu/l", "miu/ml": "miu/l",
    "ng/ml": "ng/ml", "pg/ml": "pg/ml", "meq/l": "meq/l",
    "/ul": "/ul", "/µl": "/ul", "cells/ul": "/ul", "cells/µl": "/ul",
    "10^3/ul": "10^3/ul", "10^3/µl": "10^3/ul",
    "10^6/ul": "10^6/ul", "10^6/µl": "10^6/ul",
    "copies/ml": "copies/ml", "mm/hr": "mm/h", "mm/h": "mm/h",
}

STEP_OF_STAGE = {
    STAGE_SYMPTOMS: 1,
    STAGE_QUESTIONS: 2,
    STAGE_REPORTS: 3,
    STAGE_REVIEW: 4,
    STAGE_ASSESSMENT: 5,
}

STEP_LABELS = [
    {"step": 1, "label": "Symptoms"},
    {"step": 2, "label": "Follow-up questions"},
    {"step": 3, "label": "Reports & history"},
    {"step": 4, "label": "Review"},
    {"step": 5, "label": "Assessment"},
]

_SKIP_VALUES = {"", "skip", "skipped", "unknown", "not sure", "maybe", "prefer not to say"}


# ----------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------

def _loads(value, default):
    try:
        parsed = json.loads(value) if value else default
    except (TypeError, ValueError):
        return default
    return parsed if isinstance(parsed, type(default)) else default


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _symptoms(session: AssessmentSession) -> list[str]:
    return [str(item) for item in _loads(session.symptoms_json, []) if str(item).strip()]


def _context(session: AssessmentSession) -> dict:
    return _loads(session.context_json, {})


def _answers(session: AssessmentSession) -> dict:
    return _loads(session.answers_json, {})


def _skipped(session: AssessmentSession) -> list[str]:
    return [str(item) for item in _loads(session.skipped_json, [])]


def _report(session: AssessmentSession) -> dict | None:
    value = _loads(session.report_json, {})
    return value or None


def get_session(db: Session, session_id: str) -> AssessmentSession | None:
    return (
        db.query(AssessmentSession)
        .filter(AssessmentSession.session_id == session_id)
        .first()
    )


# ----------------------------------------------------------------------
# Evidence recomputation
# ----------------------------------------------------------------------

def _report_is_usable(report: dict) -> bool:
    """A report contributes evidence only when every safeguard is satisfied."""
    if not report.get("confirmed") or not report.get("readable"):
        return False
    if report.get("stale"):
        return False
    identity = report.get("identity") or {}
    if identity.get("mismatch_suspected") and not identity.get("confirmed_by_patient"):
        return False
    return True


def _confirmed_report_tests(session: AssessmentSession) -> dict:
    report = _report(session) or {}
    if not _report_is_usable(report):
        return {}
    tests = dict(report.get("test_results") or {})
    # A result contradicted by another result for the same test is not usable
    # as positive evidence until a professional resolves it.
    for key in report.get("conflicting_tests") or []:
        tests.pop(key, None)
    return tests


def _confirmed_report_labs(session: AssessmentSession) -> dict | None:
    report = _report(session) or {}
    if not _report_is_usable(report) or not report.get("relevant"):
        return None
    return dict(report.get("lab_values") or {})


def _patient_entered_labs(session: AssessmentSession) -> dict:
    """Validated patient-entered values from the history step.

    Re-validated on read as well as on write, so a stored context can never
    smuggle an out-of-range value or an unexpected unit into the engine.
    """
    raw = _context(session).get("lab_values") or {}
    if not isinstance(raw, dict):
        return {}
    clean: dict[str, dict] = {}
    for code, entry in raw.items():
        rule = LAB_ENTRY_RULES.get(code)
        if rule is None or not isinstance(entry, dict):
            continue
        try:
            value = float(entry.get("value"))
        except (TypeError, ValueError):
            continue
        if value != value or not (rule["min"] <= value <= rule["max"]):
            continue
        if str(entry.get("unit") or "").strip().lower() != rule["unit"].lower():
            continue
        abnormal = entry.get("abnormal")
        clean[code] = {
            "value": value,
            "unit": rule["unit"],
            "abnormal": bool(abnormal) if abnormal is not None else None,
            "source": "PATIENT_ENTERED",
        }
    return clean


def _test_conflicts(session: AssessmentSession) -> list[dict]:
    """Conflicts between a previously reported test and the confirmed report."""
    context = _context(session)
    history_tests = dict(context.get("test_results") or {})
    report_tests = _confirmed_report_tests(session)
    conflicts = []
    for key, history_value in history_tests.items():
        report_value = report_tests.get(key)
        if report_value and report_value != history_value:
            conflicts.append({
                "test": key,
                "note": (
                    f"Conflicting results for {key}: you previously reported "
                    f"{history_value}, and the confirmed report says "
                    f"{report_value}. Neither is used as positive evidence."
                ),
            })
    return conflicts


def evaluate_session(db: Session, session: AssessmentSession) -> dict:
    """Run the clinical engines over everything the patient has provided."""
    context = _context(session)
    answers = _answers(session)
    history_tests = dict(context.get("test_results") or {})
    report_tests = _confirmed_report_tests(session)
    test_results = {**history_tests, **report_tests}
    report = _report(session) or {}

    previous_diagnoses = list(context.get("previous_diagnoses") or [])
    conditions = list(context.get("conditions") or [])
    for item in previous_diagnoses:
        if item not in conditions:
            conditions.append(item)

    # A confirmed report takes precedence over a typed value for the same
    # parameter; both are real, and the document is the more authoritative copy.
    lab_values = {
        **_patient_entered_labs(session),
        **(_confirmed_report_labs(session) or {}),
    } or None

    clinical = clinical_intelligence.assess(
        db,
        text=context.get("text") or None,
        language=context.get("language") or "en",
        canonical_symptoms=_symptoms(session),
        age=context.get("age"),
        sex=context.get("sex"),
        duration=context.get("duration"),
        severity=context.get("severity"),
        duration_days=context.get("duration_days"),
        medical_history=context.get("medical_history"),
        family_history=context.get("family_history"),
        existing_conditions=context.get("conditions"),
        lab_values=lab_values,
        negative_findings=context.get("negative_findings"),
        exposures=context.get("exposures"),
        test_results=test_results or None,
        conditions=conditions or None,
        medications=context.get("medications"),
        pregnancy=context.get("pregnancy"),
        answers=answers or None,
        extra_context={
            "allergies": list(context.get("allergies") or []),
            "previous_diagnoses": previous_diagnoses,
            "conditions": conditions,
            "medications": list(context.get("medications") or []),
            "prior_reports_used": int(bool(report.get("confirmed"))),
            "answered_questions": bool(answers),
            "report_used": bool(report.get("confirmed")),
            "report_stale": bool(report.get("stale")),
            "report_identity_unresolved": bool(
                (report.get("identity") or {}).get("mismatch_suspected")
                and not (report.get("identity") or {}).get("confirmed_by_patient")
            ),
            "report_low_quality": bool(report.get("low_quality")),
        },
    )
    # Transparency: conflicts are attached to the clinical result so the gate
    # can refuse a test-supported condition and explain why.
    clinical["test_conflicts"] = _test_conflicts(session)
    clinical["report_conflicts"] = list(report.get("conflicts") or [])
    return clinical


# ----------------------------------------------------------------------
# Questions
# ----------------------------------------------------------------------

def _remaining_questions(db: Session, session: AssessmentSession, clinical: dict) -> list[dict]:
    follow = clinical.get("follow_up") or {}
    if follow.get("screening") == "EMERGENCY":
        return []
    skipped = set(_skipped(session))
    answered = set(_answers(session))
    questions = []
    for question in follow.get("questions") or []:
        question_id = question.get("id")
        if not question_id or question_id in skipped or question_id in answered:
            continue
        questions.append(question)
    return questions[:MAX_QUESTIONS_PER_ROUND]


# ----------------------------------------------------------------------
# Report extraction
# ----------------------------------------------------------------------

def _report_rows(report: MedicalReport) -> list[dict]:
    """Structured, verbatim rows from the stored extraction (never invented)."""
    rows: list[dict] = []
    if report.extracted_data:
        data = _loads(report.extracted_data, {})
        for item in (data.get("parameters") or [])[:40]:
            if not isinstance(item, dict):
                continue
            name = item.get("label") or item.get("parameter") or item.get("name")
            value = item.get("display_value")
            if value is None:
                value = item.get("value")
            unit = item.get("unit")
            if name is None and value is None:
                continue
            rows.append({
                "name": str(name) if name is not None else None,
                "value": str(value) if value is not None else None,
                "unit": str(unit) if unit else None,
                "reference_range": item.get("reference_range") or item.get("reference"),
                "status": item.get("status") or item.get("flag"),
                "source": "extracted document text",
            })
    return rows


def _observation_rows(db: Session, report: MedicalReport) -> list[dict]:
    observed = (
        db.query(ReportObservation)
        .filter(ReportObservation.report_id == report.id)
        .limit(80)
        .all()
    )
    rows = []
    for row in observed:
        value = row.value_numeric if row.value_numeric is not None else row.value_text
        rows.append({
            "name": row.parameter_name or row.parameter_code,
            "code": row.parameter_code,
            "value": value,
            "value_text": row.value_text,
            "unit": row.unit,
            "reference_range": row.reference_text,
            "status": row.status,
            "source": "structured observation",
        })
    return rows


def _relevant_to_candidates(db: Session, clinical: dict, lab_values: dict) -> bool:
    if not lab_values:
        return False
    disease_ids = [
        row.get("disease_id") for row in clinical.get("possible_conditions") or []
        if row.get("disease_id")
    ][:8]
    if not disease_ids:
        return False
    found = (
        db.query(DiseaseFinding.id)
        .filter(
            DiseaseFinding.disease_id.in_(disease_ids),
            DiseaseFinding.parameter_code.in_(list(lab_values.keys())),
        )
        .first()
    )
    return found is not None


def _aware(value):
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _report_freshness(report: MedicalReport) -> dict:
    when = _aware(report.report_date or report.uploaded_at)
    if when is None:
        return {
            "report_date": None, "age_days": None, "stale": False,
            "note": "The report date could not be read; it is treated as current "
                    "only if you confirm it.",
        }
    age_days = max(0, (datetime.now(timezone.utc) - when).days)
    stale = age_days > REPORT_STALE_AFTER_DAYS
    return {
        "report_date": when.date().isoformat(),
        "age_days": age_days,
        "stale": stale,
        "note": (
            f"This report is {age_days} days old. Acute test results from an "
            "older report are not used as current evidence; discuss them with "
            "a professional." if stale else
            f"Report dated {when.date().isoformat()}."
        ),
    }


def _identity_check(report: MedicalReport, account_name: str | None) -> dict:
    """Compare a name printed on the document with the account holder.

    This is a safety prompt, never an automatic match: a detected mismatch
    blocks the report from being used until the patient explicitly confirms
    it is theirs.
    """
    text = report.extracted_text or ""
    match = re.search(
        r"(?im)^\s*(?:patient\s+)?name\s*[:\-]\s*([A-Za-z][A-Za-z.\-' ]{2,60})",
        text,
    )
    document_name = match.group(1).strip() if match else None
    if not document_name:
        return {
            "document_name_detected": False,
            "mismatch_suspected": False,
            "confirmed_by_patient": False,
            "note": (
                "No patient name was found on the document. Please confirm the "
                "extracted findings belong to you."
            ),
        }
    if not account_name:
        return {
            "document_name_detected": True,
            "mismatch_suspected": False,
            "confirmed_by_patient": False,
            "note": "A patient name was found on the document. Confirm it is yours.",
        }
    ignore = {"mr", "mrs", "ms", "dr", "master", "miss", "s", "o", "d", "w",
              "name", "patient", "age", "sex", "male", "female"}
    document_tokens = set(re.findall(r"[a-z]+", document_name.lower())) - ignore
    account_tokens = set(re.findall(r"[a-z]+", account_name.lower())) - ignore
    mismatch = bool(document_tokens and account_tokens
                    and not (document_tokens & account_tokens))
    return {
        "document_name_detected": True,
        "mismatch_suspected": mismatch,
        "confirmed_by_patient": False,
        "note": (
            "The name on this document does not match your account name. Do not "
            "confirm these findings unless you are certain the report is yours."
            if mismatch else
            "The name found on the document is consistent with your account."
        ),
    }


def _unit_issues(rows: list[dict]) -> list[str]:
    """Flag units that are missing or not recognised. Nothing is converted."""
    issues: list[str] = []
    for row in rows:
        value = row.get("value")
        numeric = isinstance(value, (int, float)) or (
            isinstance(value, str) and re.fullmatch(r"\s*-?\d+(\.\d+)?\s*", value)
        )
        if not numeric:
            continue
        raw_unit = (row.get("unit") or "").strip()
        key = raw_unit.lower()
        if not key:
            issues.append(
                f"{row.get('name') or 'A value'}: no unit was recorded. The value "
                "is shown exactly as extracted and was not converted."
            )
        elif key not in _UNIT_ALIASES and key not in RECOGNISED_UNITS:
            issues.append(
                f"{row.get('name') or 'A value'}: the unit '{raw_unit}' is not "
                "recognised. It is shown unchanged and was not converted."
            )
    return issues[:8]


def build_report_snapshot(db: Session, report: MedicalReport, clinical: dict) -> dict:
    """Extract, resolve and relevance-check one uploaded report.

    The snapshot is returned for patient confirmation. It is NOT used as
    evidence until ``confirmed`` is true. It never fabricates a value: rows
    without a value are listed as missing, unrecognised tests stay
    unrecognised, and units are shown verbatim.
    """
    data = _loads(report.extracted_data, {})
    quality = data.get("document_quality") or data.get("_document_quality") or None
    rows = _observation_rows(db, report) or _report_rows(report)
    test_results: dict[str, str] = {}
    lab_values: dict[str, dict] = {}
    mapped_tests: list[dict] = []
    conflicts: list[dict] = []
    conflicting_tests: list[str] = []
    missing_values: list[str] = []
    unrecognised: list[str] = []

    for row in rows:
        code = row.get("code") or row.get("name")
        text_value = row.get("value_text")
        if text_value is None and isinstance(row.get("value"), str):
            text_value = row.get("value")
        if row.get("value") in (None, "") and not text_value:
            if row.get("name"):
                missing_values.append(str(row["name"]))
            continue
        resolved = evidence_reasoning.resolve_test_result(code, text_value)
        if resolved is not None:
            test_key, result = resolved
            previous = test_results.get(test_key)
            if previous is None:
                test_results[test_key] = result
                mapped_tests.append({
                    "test": test_key,
                    "result": result,
                    "reported_as": row.get("name"),
                    "value": row.get("value"),
                })
            elif previous != result:
                if test_key not in conflicting_tests:
                    conflicting_tests.append(test_key)
                conflicts.append({
                    "test": test_key,
                    "note": (
                        f"The document contains two different results for "
                        f"{test_key} ({previous} and {result}); neither is used "
                        "as positive evidence."
                    ),
                })
        else:
            raw_text = str(text_value or "").strip()
            if raw_text and row.get("name") and len(unrecognised) < 12:
                unrecognised.append(str(row["name"]))
        value = row.get("value")
        if isinstance(value, (int, float)) and row.get("code"):
            lab_values[row["code"]] = {"value": float(value), "unit": row.get("unit")}

    relevant = bool(test_results) or _relevant_to_candidates(db, clinical, lab_values)
    readable = report.extraction_status == "DONE" or bool(rows)
    abnormal = [
        row for row in rows
        if str(row.get("status") or "").upper() in ("HIGH", "LOW", "ABNORMAL", "URGENT", "REVIEW")
    ]
    freshness = _report_freshness(report)
    account_name = (
        db.query(User.name).filter(User.id == report.user_id).scalar()
    )
    identity = _identity_check(report, account_name)
    low_quality = bool(
        quality and quality.get("available") is False
    ) or bool(
        quality and quality.get("reliable") is False
    )

    if not readable:
        note = (
            "The document could not be read reliably, so nothing from it was "
            "used as evidence. You can continue without it."
        )
    elif freshness["stale"]:
        note = (
            "This report is old enough that its acute results are not used as "
            "current evidence. You can still discuss it with a professional."
        )
    elif identity["mismatch_suspected"]:
        note = (
            "The document appears to name a different person. It will not be "
            "used unless you explicitly confirm it is your report."
        )
    elif conflicting_tests:
        note = (
            "The document contains conflicting results for the same test. "
            "Neither is used as positive evidence; a professional should review it."
        )
    elif not test_results and not relevant:
        note = (
            "The extracted values could not be linked to your current symptoms "
            "with the curated knowledge base, so they were not used as evidence. "
            "Please discuss the report with a healthcare professional."
        )
    else:
        note = (
            "Check that these extracted findings belong to you and relate to "
            "your current symptoms before they are used. A report is supporting "
            "evidence only - it never establishes a diagnosis on its own."
        )

    return {
        "report_id": report.id,
        "report_type": report.report_type,
        "report_date": (
            (report.report_date or report.uploaded_at).isoformat()
            if (report.report_date or report.uploaded_at) else None
        ),
        "file_name_saved": bool(report.file_name),  # display name is not echoed
        "readable": readable,
        "confirmed": False,
        "confirmation_required": True,
        "relevant": relevant,
        "extracted_rows": rows[:24],
        "abnormal_rows": abnormal[:12],
        "mapped_tests": mapped_tests,
        "test_results": test_results,
        "lab_values": lab_values,
        "conflicting_tests": conflicting_tests,
        "conflicts": conflicts,
        "missing_values": missing_values[:12],
        "unrecognised_rows": unrecognised,
        "unit_issues": _unit_issues(rows),
        "freshness": freshness,
        "stale": freshness["stale"],
        "stale_tests": sorted(test_results) if freshness["stale"] else [],
        "identity": identity,
        "quality": quality,
        "low_quality": low_quality,
        "note": note,
        "belongs_to": "uploaded to your account",
    }


# ----------------------------------------------------------------------
# Review block
# ----------------------------------------------------------------------

def _answer_label(value) -> str:
    if isinstance(value, bool):
        return "Yes" if value else "No"
    text = str(value).strip()
    if text.lower() in ("yes", "no"):
        return text.capitalize()
    if text.lower() == "not done":
        return "Not done"
    return text


def _review(db: Session, session: AssessmentSession, gate: dict) -> dict:
    context = _context(session)
    answers = _answers(session)
    answered = []
    for question_id, value in answers.items():
        described = followup_engine.describe_question(question_id)
        if described is None:
            continue
        answered.append({
            "question_id": question_id,
            "prompt": described["prompt"],
            "answer": _answer_label(value),
            "why": described["why"],
        })
    report = _report(session) or {}
    return {
        "symptoms": _symptoms(session),
        "age": context.get("age"),
        "sex": context.get("sex"),
        "duration": context.get("duration"),
        "severity": context.get("severity"),
        "conditions": list(context.get("conditions") or []),
        "medications": list(context.get("medications") or []),
        "allergies": list(context.get("allergies") or []),
        "family_history": context.get("family_history"),
        "pregnancy": context.get("pregnancy"),
        "exposures": list(context.get("exposures") or []),
        "previous_tests": dict(context.get("test_results") or {}),
        "laboratory_values": dict(context.get("lab_values") or {}),
        "laboratory_values_rejected": list(
            context.get("lab_values_rejected") or []),
        "answers": answered,
        "skipped_questions": _skipped(session),
        "report": {
            "report_id": report.get("report_id"),
            "report_type": report.get("report_type"),
            "confirmed": bool(report.get("confirmed")),
            "readable": report.get("readable"),
            "relevant": report.get("relevant"),
            "mapped_tests": report.get("mapped_tests") or [],
            "freshness": report.get("freshness"),
            "stale": bool(report.get("stale")),
            "identity": report.get("identity"),
            "quality": report.get("quality"),
            "note": report.get("note"),
        } if report else None,
        "previous_diagnoses": list(context.get("previous_diagnoses") or []),
        "missing_information": gate["missing_information"],
        "note": (
            "Skipped questions stay unknown. Nothing you left blank is treated "
            "as an absent symptom."
        ),
    }


# ----------------------------------------------------------------------
# 13.5 - medicine & care guidance for the result screen
# ----------------------------------------------------------------------

_MEDICINE_MESSAGES = {
    "NO_SUPPORTED_CONDITION": (
        "No specific medicine recommendation is available from this "
        "assessment. A healthcare professional can advise whether medication "
        "is necessary."
    ),
    "UNDER_CLINICAL_REVIEW": (
        "Medicine information for these symptoms is awaiting clinical review. "
        "Nothing is shown until an authorised professional approves it."
    ),
    "INSUFFICIENT_INFORMATION": (
        "Medicine entries exist, but suitability cannot be assessed from the "
        "available information. Nothing is being recommended."
    ),
    "WITHHELD_FOR_SEVERITY": (
        "Severe symptoms were reported, so medicine suitability needs a "
        "professional assessment first."
    ),
    "WITHHELD_FOR_WARNING_SIGNS": (
        "Warning signs were detected, so medicine information is withheld "
        "pending professional review."
    ),
    "WITHHELD_FOR_EMERGENCY": (
        "Medicine information is not shown during an emergency. Seek urgent "
        "care now."
    ),
    "UNAVAILABLE": (
        "Medicine guidance could not be generated for this assessment. A "
        "doctor or pharmacist can advise directly."
    ),
}

_MEDICINE_STATUS_LABELS = {
    "NO_SUPPORTED_CONDITION": "No specific medicine guidance",
    "UNDER_CLINICAL_REVIEW": "Awaiting clinical review",
    "INSUFFICIENT_INFORMATION": "More information needed",
    "WITHHELD_FOR_SEVERITY": "Withheld - professional review first",
    "WITHHELD_FOR_WARNING_SIGNS": "Withheld - warning signs",
    "WITHHELD_FOR_EMERGENCY": "Withheld - emergency care first",
    "UNAVAILABLE": "Unavailable",
}

_POLICY_NOTE = (
    "This is medicine information, not a prescription. MediMind never "
    "suggests antibiotics, never recommends a medicine for everyone, and "
    "never provides a dose you can act on without professional advice."
)


def _medicine_option(item: dict) -> dict:
    """Compact, patient-safe view of one approved medicine entry."""
    precautions = []
    for key in ("contraindications", "allergy_warnings"):
        precautions.extend(str(value) for value in item.get(key) or [])
    return {
        "generic_name": item.get("generic_name"),
        "active_ingredient": item.get("active_ingredient"),
        "related_conditions": item.get("related_conditions") or [],
        "may_relieve": item.get("may_relieve") or [],
        "approved_usage": item.get("approved_usage"),
        "intended_population": item.get("intended_population"),
        "precautions": precautions[:6],
        "pregnancy_precaution": item.get("pregnancy_precaution"),
        "breastfeeding_precaution": item.get("breastfeeding_precaution"),
        "age_restriction": item.get("age_restriction"),
        # Only present when verified, sourced and professionally approved.
        "dosage": item.get("dosage"),
        "dosage_note": item.get("dosage_note"),
        "sources": item.get("sources") or [],
        "not_a_prescription": True,
    }


def _medicine_guidance(db: Session, session: AssessmentSession, gate: dict) -> dict:
    """Reuse the 9.2 medicine-safety engine; never invent a recommendation."""
    if gate.get("status") == assessment_gate.STATUS_EMERGENCY:
        return {
            "status": "WITHHELD_FOR_EMERGENCY",
            "status_label": "Medicine guidance withheld",
            "allowed": False,
            "options": [],
            "general_precautions": [],
            "missing_information": [],
            "message": _MEDICINE_MESSAGES["WITHHELD_FOR_EMERGENCY"],
            "policy_note": _POLICY_NOTE,
            "not_a_prescription": True,
        }

    context = _context(session)
    try:
        stored = (
            collect_patient_context(db, session.user_id) or {}
        ).get("context") or {}
    except Exception:  # profile lookup must never block a result
        stored = {}

    def pick(key):
        value = context.get(key)
        if value in (None, "", []):
            return stored.get(key)
        return value

    try:
        result = health_guidance.assess(
            db,
            text=context.get("text") or None,
            canonical_symptoms=_symptoms(session),
            age=pick("age"),
            sex=pick("sex"),
            duration=context.get("duration"),
            severity=context.get("severity"),
            allergies=pick("allergies"),
            existing_conditions=pick("existing_conditions"),
            current_medications=pick("current_medications"),
            pregnant=context.get("pregnancy"),
            liver_problems=context.get("liver_problems"),
            kidney_problems=context.get("kidney_problems"),
        )
    except Exception:  # medicine info is additive, never a reason to fail
        block = {
            "status": "UNAVAILABLE",
            "status_label": "Medicine guidance unavailable",
            "allowed": False,
            "options": [],
            "general_precautions": [],
            "missing_information": [],
            "message": _MEDICINE_MESSAGES["UNAVAILABLE"],
            "policy_note": _POLICY_NOTE,
            "not_a_prescription": True,
        }
        return block

    medicine = result.get("medicine_guidance") or {}
    status = medicine.get("status") or "NO_SUPPORTED_CONDITION"
    missing = [
        {
            "field": item.get("field"),
            "label": item.get("label"),
            "question": item.get("question"),
        }
        for item in (result.get("patient_safety") or {}).get("missing_information") or []
    ]
    options = [_medicine_option(item) for item in medicine.get("options") or []]
    return {
        "status": status,
        "status_label": (
            medicine.get("status_label")
            if medicine.get("options") else
            _MEDICINE_STATUS_LABELS.get(status)
        ),
        # Nothing can be "allowed" when no option survived the safety checks.
        "allowed": bool(medicine.get("allowed")) and bool(options),
        "options": options,
        "general_precautions": medicine.get("general_precautions") or [],
        "missing_information": missing[:6],
        "message": (
            None if medicine.get("options") else
            _MEDICINE_MESSAGES.get(status)
            or medicine.get("blocked_reason")
        ),
        "source_count": len(result.get("sources") or []),
        "consult_pharmacist": bool(medicine.get("consult_pharmacist", True)),
        "policy_note": _POLICY_NOTE,
        "not_a_prescription": True,
    }


def _attach_medicine(db: Session, session: AssessmentSession, gate: dict) -> dict:
    guidance = gate.get("patient_guidance")
    if not guidance or "medicine_guidance" in guidance:
        return gate
    block = _medicine_guidance(db, session, gate)
    if (guidance.get("category") == "MORE_INFORMATION_NEEDED"
            and block.get("status") == "NO_SUPPORTED_CONDITION"):
        block["status_label"] = "More information needed"
        block["message"] = (
            "This assessment does not yet have enough information to discuss "
            "a specific medicine. Answer the outstanding questions, and ask a "
            "pharmacist or doctor about anything you are considering."
        )
    guidance["medicine_guidance"] = block
    return gate


# ----------------------------------------------------------------------
# Response state
# ----------------------------------------------------------------------

def _state(db: Session, session: AssessmentSession, clinical: dict,
           gate: dict | None = None, *, final: bool = False) -> dict:
    if gate is None:
        gate = assessment_gate.evaluate(clinical, final=final)
    if (gate.get("patient_guidance") or {}).get("final"):
        _attach_medicine(db, session, gate)
    questions = []
    if session.stage == STAGE_QUESTIONS and gate["status"] == assessment_gate.STATUS_NEEDS_MORE_INFORMATION:
        questions = _remaining_questions(db, session, clinical)

    # The patient-safe block. It contains no candidate list and no model label
    # until the gate authorizes exactly one condition.
    public_gate = {key: value for key, value in gate.items()}

    return {
        "session_id": session.session_id,
        "stage": session.stage,
        "step": STEP_OF_STAGE.get(session.stage, 1),
        "steps": STEP_LABELS,
        "question_round": session.question_round,
        "max_question_rounds": MAX_QUESTION_ROUNDS,
        "symptoms": _symptoms(session),
        "context": {
            key: value for key, value in _context(session).items()
            if key not in ("text", "language")
        },
        "answers": _answers(session),
        "skipped_questions": _skipped(session),
        "questions": questions,
        "assessment_status": gate["status"],
        "assessment": public_gate if session.stage == STAGE_ASSESSMENT else _flow_block(gate),
        "review": _review(db, session, gate) if session.stage in (STAGE_REVIEW, STAGE_ASSESSMENT) else None,
        "report": _report(session),
        "prediction_id": session.prediction_id,
        "engine_version": session.engine_version,
        "completed": session.stage == STAGE_ASSESSMENT,
    }


def _flow_block(gate: dict) -> dict:
    """Mid-workflow subset: status, message and checks only.

    Deliberately excludes the candidate/differential data, so the UI has
    nothing it could accidentally render as a predicted disease.
    """
    return {
        "status": gate["status"],
        "headline": gate["headline"],
        "patient_message": gate["patient_message"],
        "next_action": gate["next_action"],
        "urgent": gate["urgent"],
        "red_flag_messages": gate["red_flag_messages"],
        "missing_information": gate["missing_information"],
        "information_collected": gate["information_collected"],
        "checks": gate["checks"],
        "authorization": gate.get("authorization"),
        "explanation": gate.get("explanation"),
        "patient_guidance": gate.get("patient_guidance"),
        "warning_signs": gate["warning_signs"],
        "limitations": gate["limitations"],
        "disclaimer": gate["disclaimer"],
    }


# ----------------------------------------------------------------------
# Public actions
# ----------------------------------------------------------------------

def start(db: Session, user_id: int, *, text: str = "", symptoms: list[str] | None = None,
          age: int | None = None, sex: str | None = None, severity: str | None = None,
          duration: str | None = None, language: str = "en") -> dict:
    session = AssessmentSession(
        session_id=str(uuid.uuid4()),
        user_id=user_id,
        stage=STAGE_QUESTIONS,
        symptoms_json=json.dumps(list(dict.fromkeys(
            [str(item).strip().lower() for item in (symptoms or []) if str(item).strip()]
        ))),
        context_json=json.dumps({
            "text": (text or "")[:2000],
            "language": language or "en",
            "age": age,
            "sex": sex,
            "severity": severity,
            "duration": duration,
        }),
        answers_json="{}",
        skipped_json="[]",
        engine_version=ENGINE_VERSION,
    )
    db.add(session)
    db.flush()

    clinical = evaluate_session(db, session)
    gate = assessment_gate.evaluate(clinical, final=False)
    session.assessment_json = json.dumps(gate)

    # Stage routing. Emergency screening always wins, then the gate decides
    # whether ordinary questions can still change the assessment.
    if gate["status"] == assessment_gate.STATUS_EMERGENCY:
        # The session closes immediately, so the guidance it stores is final.
        gate = assessment_gate.evaluate(clinical, final=True)
        session.assessment_json = json.dumps(gate)
        session.stage = STAGE_ASSESSMENT
        session.completed_at = _now()
    elif _remaining_questions(db, session, clinical):
        session.stage = STAGE_QUESTIONS
    else:
        session.stage = STAGE_REPORTS

    db.commit()
    db.refresh(session)
    return _state(db, session, clinical, gate)


def load(db: Session, session: AssessmentSession) -> dict:
    if session.stage == STAGE_ASSESSMENT and session.assessment_json:
        gate = _loads(session.assessment_json, {})
        # Older stored results predate 13.5 medicine guidance; attach it lazily.
        if gate.get("patient_guidance") is not None:
            _attach_medicine(db, session, gate)
        return {
            "session_id": session.session_id,
            "stage": session.stage,
            "step": STEP_OF_STAGE[session.stage],
            "steps": STEP_LABELS,
            "question_round": session.question_round,
            "symptoms": _symptoms(session),
            "context": _context(session),
            "answers": _answers(session),
            "skipped_questions": _skipped(session),
            "questions": [],
            "assessment_status": gate.get("status"),
            "assessment": gate,
            "review": _review(db, session, gate) if gate else None,
            "report": _report(session),
            "prediction_id": session.prediction_id,
            "engine_version": session.engine_version,
            "completed": True,
        }
    clinical = evaluate_session(db, session)
    gate = assessment_gate.evaluate(
        clinical, final=session.stage == STAGE_ASSESSMENT)
    return _state(db, session, clinical, gate)


def submit_answers(db: Session, session: AssessmentSession,
                   answers: dict | list | None, skipped: list[str] | None = None) -> dict:
    pairs: list[tuple[str, object]] = []
    if isinstance(answers, dict):
        pairs = list(answers.items())
    else:
        for item in answers or []:
            if isinstance(item, dict) and item.get("question_id"):
                pairs.append((str(item["question_id"]), item.get("answer")))

    stored = _answers(session)
    skip_ids = set(str(item) for item in (skipped or []))
    for question_id, raw in pairs:
        value = raw
        if isinstance(value, str) and value.strip().lower() in _SKIP_VALUES:
            skip_ids.add(question_id)
            stored.pop(question_id, None)
            continue
        if value is None:
            skip_ids.add(question_id)
            stored.pop(question_id, None)
            continue
        stored[question_id] = value
        skip_ids.discard(question_id)

    session.answers_json = json.dumps(stored)
    session.skipped_json = json.dumps(sorted(skip_ids))
    session.question_round = min(MAX_QUESTION_ROUNDS, session.question_round + 1)
    db.flush()

    clinical = evaluate_session(db, session)
    gate = assessment_gate.evaluate(clinical, final=False)
    session.assessment_json = json.dumps(gate)

    # 13.4 - a simple presentation gets one round of questions, not two. The
    # engine declares how many rounds its own complexity allows.
    max_rounds = int(
        (clinical.get("follow_up") or {}).get("max_rounds")
        or MAX_QUESTION_ROUNDS
    )

    if gate["status"] == assessment_gate.STATUS_EMERGENCY:
        gate = assessment_gate.evaluate(clinical, final=True)
        session.assessment_json = json.dumps(gate)
        session.stage = STAGE_ASSESSMENT
        session.completed_at = _now()
    elif gate["status"] == assessment_gate.STATUS_POSSIBLE_CONDITION:
        session.stage = STAGE_REPORTS
    elif (session.question_round < max_rounds
          and _remaining_questions(db, session, clinical)):
        session.stage = STAGE_QUESTIONS
    else:
        session.stage = STAGE_REPORTS

    db.commit()
    db.refresh(session)
    return _state(db, session, clinical, gate)


def correct_answers(db: Session, session: AssessmentSession,
                    answers: dict | list | None) -> dict:
    """Let the patient correct answers already given.

    Corrections are allowed until the assessment is finalised. A corrected
    answer replaces the old one; a correction to "skip" restores UNKNOWN.
    The evidence and questions are recomputed from scratch, so a corrected
    answer can change the questions asked next.
    """
    pairs: list[tuple[str, object]] = []
    if isinstance(answers, dict):
        pairs = list(answers.items())
    else:
        for item in answers or []:
            if isinstance(item, dict) and item.get("question_id"):
                pairs.append((str(item["question_id"]), item.get("answer")))

    stored = _answers(session)
    skip_ids = set(_skipped(session))
    corrected: list[str] = []
    for question_id, raw in pairs:
        if followup_engine.describe_question(question_id) is None:
            continue
        value = raw
        if value is None or (isinstance(value, str)
                             and value.strip().lower() in _SKIP_VALUES):
            skip_ids.add(question_id)
            stored.pop(question_id, None)
        else:
            stored[question_id] = value
            skip_ids.discard(question_id)
        corrected.append(question_id)

    if not corrected:
        return load(db, session)

    session.answers_json = json.dumps(stored)
    session.skipped_json = json.dumps(sorted(skip_ids))
    db.flush()

    clinical = evaluate_session(db, session)
    gate = assessment_gate.evaluate(clinical, final=False)
    session.assessment_json = json.dumps(gate)
    if gate["status"] == assessment_gate.STATUS_EMERGENCY:
        gate = assessment_gate.evaluate(clinical, final=True)
        session.assessment_json = json.dumps(gate)
        session.stage = STAGE_ASSESSMENT
        session.completed_at = _now()
    db.commit()
    db.refresh(session)
    state = _state(db, session, clinical, gate)
    state["corrected_questions"] = corrected
    return state


def save_history(db: Session, session: AssessmentSession, payload: dict) -> dict:
    context = _context(session)

    # 13.8 - optional patient-entered laboratory values. Invalid values are
    # dropped (never clamped or converted) and reported back to the client.
    if "lab_values" in payload:
        raw_labs = payload.get("lab_values") or {}
        accepted: dict[str, dict] = {}
        rejected: list[dict] = []
        if isinstance(raw_labs, dict):
            for code, entry in raw_labs.items():
                rule = LAB_ENTRY_RULES.get(str(code))
                if rule is None or not isinstance(entry, dict):
                    continue
                if entry.get("value") in (None, ""):
                    continue
                try:
                    value = float(entry.get("value"))
                except (TypeError, ValueError):
                    rejected.append({"code": code, "reason": "not a number"})
                    continue
                supplied_unit = str(entry.get("unit") or "").strip().lower()
                if supplied_unit != rule["unit"].lower():
                    # Never convert or assume a unit: the value is meaningless
                    # without the unit the laboratory reported.
                    rejected.append({
                        "code": code,
                        "reason": f"unit must be {rule['unit']}",
                    })
                    continue
                if not (rule["min"] <= value <= rule["max"]):
                    rejected.append({
                        "code": code,
                        "reason": (
                            f"outside the accepted range {rule['min']}-{rule['max']} "
                            f"{rule['unit']}"
                        ),
                    })
                    continue
                abnormal = entry.get("abnormal")
                accepted[str(code)] = {
                    "value": value,
                    "unit": rule["unit"],
                    "abnormal": bool(abnormal) if abnormal is not None else None,
                    "source": "PATIENT_ENTERED",
                }
        context["lab_values"] = accepted
        context["lab_values_rejected"] = rejected

    def _clean_list(value):
        if value is None:
            return None
        if isinstance(value, str):
            items = [item.strip() for item in value.split(",")]
        else:
            items = [str(item).strip() for item in value]
        return [item for item in items if item]

    for field in ("conditions", "medications", "allergies"):
        cleaned = _clean_list(payload.get(field))
        if cleaned is not None:
            context[field] = cleaned

    if payload.get("family_history") is not None:
        context["family_history"] = str(payload["family_history"])[:500]
    if payload.get("pregnancy") is not None:
        context["pregnancy"] = bool(payload["pregnancy"])

    previous_diagnoses = _clean_list(payload.get("previous_diagnoses"))
    if previous_diagnoses is not None:
        context["previous_diagnoses"] = previous_diagnoses

    # Travel is a structured exposure, never a diagnosis.
    exposures = list(context.get("exposures") or [])
    travel = payload.get("travel_endemic")
    if travel is True and "malaria_endemic_travel" not in exposures:
        exposures.append("malaria_endemic_travel")
    if travel is False:
        exposures = [item for item in exposures if item != "malaria_endemic_travel"]
    if payload.get("exposures"):
        for item in _clean_list(payload["exposures"]) or []:
            if item not in exposures:
                exposures.append(item)
    context["exposures"] = exposures

    previous = payload.get("previous_tests")
    if isinstance(previous, dict):
        resolved: dict[str, str] = {}
        for name, value in previous.items():
            pair = evidence_reasoning.resolve_test_result(name, value)
            if pair is not None:
                resolved[pair[0]] = pair[1]
        context["test_results"] = resolved

    session.context_json = json.dumps(context)
    db.flush()

    clinical = evaluate_session(db, session)
    gate = assessment_gate.evaluate(clinical, final=False)
    session.assessment_json = json.dumps(gate)
    if gate["status"] == assessment_gate.STATUS_EMERGENCY:
        gate = assessment_gate.evaluate(clinical, final=True)
        session.assessment_json = json.dumps(gate)
    session.stage = (
        STAGE_ASSESSMENT if gate["status"] == assessment_gate.STATUS_EMERGENCY
        else STAGE_REVIEW
    )
    if session.stage == STAGE_ASSESSMENT:
        session.completed_at = _now()
    db.commit()
    db.refresh(session)
    return _state(db, session, clinical, gate)


def attach_report(db: Session, session: AssessmentSession, report: MedicalReport) -> dict:
    clinical = evaluate_session(db, session)
    snapshot = build_report_snapshot(db, report, clinical)
    session.report_json = json.dumps(snapshot)
    session.stage = STAGE_REPORTS
    db.commit()
    db.refresh(session)
    gate = assessment_gate.evaluate(clinical, final=False)
    return _state(db, session, clinical, gate)


def confirm_report(db: Session, session: AssessmentSession, *, confirmed: bool,
                   confirm_identity: bool = False) -> dict:
    report = _report(session)
    if report is None:
        return load(db, session)
    identity = dict(report.get("identity") or {})
    if confirm_identity:
        identity["confirmed_by_patient"] = True
    report["identity"] = identity
    report["confirmed"] = bool(confirmed)
    report["confirmation_required"] = False
    session.report_json = json.dumps(report)
    db.flush()

    clinical = evaluate_session(db, session)
    gate = assessment_gate.evaluate(clinical, final=False)
    session.assessment_json = json.dumps(gate)
    if gate["status"] == assessment_gate.STATUS_EMERGENCY:
        gate = assessment_gate.evaluate(clinical, final=True)
        session.assessment_json = json.dumps(gate)
    session.stage = (
        STAGE_ASSESSMENT if gate["status"] == assessment_gate.STATUS_EMERGENCY
        else STAGE_REVIEW
    )
    if session.stage == STAGE_ASSESSMENT:
        session.completed_at = _now()
    db.commit()
    db.refresh(session)
    return _state(db, session, clinical, gate)


def skip_report(db: Session, session: AssessmentSession) -> dict:
    session.report_json = json.dumps({
        "skipped": True,
        "confirmed": False,
        "confirmation_required": False,
        "note": "You chose to continue without a medical report.",
    })
    db.flush()
    clinical = evaluate_session(db, session)
    gate = assessment_gate.evaluate(clinical, final=False)
    session.assessment_json = json.dumps(gate)
    session.stage = STAGE_REVIEW
    db.commit()
    db.refresh(session)
    return _state(db, session, clinical, gate)


def finalize(db: Session, session: AssessmentSession) -> dict:
    clinical = evaluate_session(db, session)
    gate = assessment_gate.evaluate(clinical, final=True)
    _attach_medicine(db, session, gate)

    session.stage = STAGE_ASSESSMENT
    session.assessment_json = json.dumps(gate)
    session.completed_at = _now()
    if gate["status"] == assessment_gate.STATUS_POSSIBLE_CONDITION:
        _persist_gated_prediction(db, session, gate)
    db.commit()
    db.refresh(session)
    return _state(db, session, clinical, gate, final=True)


def _persist_gated_prediction(db: Session, session: AssessmentSession,
                              gate: dict) -> None:
    """Store the gated possible condition for history/reports.

    Only reached when the gate authorizes a condition, so the stored name is
    never a raw model top match. No confidence is stored: the gate result is
    not a probability.
    """
    if session.prediction_id:
        return
    context = _context(session)
    condition = (gate.get("condition") or {}).get("name")
    if not condition:
        return
    symptoms = _symptoms(session)
    record = SymptomRecord(
        user_id=session.user_id,
        symptom_text=(context.get("text") or ", ".join(symptoms))[:2000],
        extracted_symptoms=json.dumps(symptoms),
        duration=context.get("duration"),
        severity=context.get("severity"),
    )
    db.add(record)
    db.flush()
    prediction = Prediction(
        user_id=session.user_id,
        symptom_record_id=record.id,
        predicted_condition=condition,
        confidence=None,
        alternatives=json.dumps([]),
        model_name="evidence-gated-assessment-12.0",
    )
    db.add(prediction)
    db.flush()
    session.prediction_id = prediction.id
    session.stage = STAGE_ASSESSMENT


__all__ = [
    "start",
    "load",
    "submit_answers",
    "correct_answers",
    "save_history",
    "attach_report",
    "confirm_report",
    "skip_report",
    "finalize",
    "evaluate_session",
    "build_report_snapshot",
    "get_session",
    "ENGINE_VERSION",
    "MAX_QUESTIONS_PER_ROUND",
    "MAX_QUESTION_ROUNDS",
]
