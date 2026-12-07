"""
MediMind 13.1 - authored software evaluation (NOT clinical validation).

Runs 100+ designed scenarios against a throwaway database through the real
FastAPI application and writes:

    docs/assessment-evaluation-13.1.json
    docs/assessment-evaluation-13.1.md

What this measures:

  * appropriate abstention on non-specific or unreviewed presentations;
  * unsupported condition claims (named without an authorization route,
    source or review provenance);
  * follow-up question relevance and the six-question cap;
  * evidence traceability for every named condition;
  * report extraction correctness (units, missing values, conflicts,
    freshness, identity, confirmation);
  * emergency escalation;
  * reviewer permission enforcement.

These scenarios are hand-authored software tests. They are not a clinical
trial, do not measure diagnostic accuracy and must not be read as clinical
validation.

Usage (from the project root):
    venv/Scripts/python.exe ml/assessment_evaluation_131.py
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.database import connection  # noqa: E402

# Isolated database FIRST, before the app (and its engine) is imported.
_TMP = Path(tempfile.mkdtemp(prefix="medimind_eval131_")) / "eval.db"
_ENGINE = connection.create_engine(
    f"sqlite:///{_TMP.as_posix()}", connect_args={"check_same_thread": False}
)
connection.engine = _ENGINE
connection.SessionLocal = connection.sessionmaker(
    bind=_ENGINE, autoflush=False, autocommit=False
)

from fastapi.testclient import TestClient  # noqa: E402

from backend.config import settings  # noqa: E402
from backend.database.connection import Base  # noqa: E402
from backend.database.tables import (  # noqa: E402
    Disease,
    DiseaseDiscriminator,
    MedicalReport,
    ReportObservation,
)
from backend.main import app  # noqa: E402

Base.metadata.create_all(bind=_ENGINE)

DOCS = ROOT / "docs"
JSON_PATH = DOCS / "assessment-evaluation-13.1.json"
MD_PATH = DOCS / "assessment-evaluation-13.1.md"


# ----------------------------------------------------------------------
# Fixtures / helpers
# ----------------------------------------------------------------------

def _register(client) -> dict:
    suffix = uuid.uuid4().hex[:8]
    response = client.post(
        "/auth/register",
        json={
            "name": f"Eval Person {suffix}",
            "email": f"eval13-{suffix}@example.com",
            "password": "StrongPass123",
        },
    )
    response.raise_for_status()
    return {
        "id": response.json()["user"]["id"],
        "headers": {"Authorization": f"Bearer {response.json()['access_token']}"},
    }


def _staff(client) -> dict:
    """Bootstrap an admin and create + verify a doctor reviewer."""
    suffix = uuid.uuid4().hex[:8]
    email = f"eval-admin-{suffix}@example.com"
    reg = client.post("/auth/register", json={
        "name": "Eval Admin", "email": email, "password": "StrongPass123"})
    reg.raise_for_status()
    boot = client.post("/auth/bootstrap-admin", json={
        "name": "Eval Admin", "email": email, "password": "StrongPass123"},
        headers={"Authorization": f"Bearer {reg.json()['access_token']}"})
    boot.raise_for_status()
    admin_headers = {"Authorization": f"Bearer {boot.json()['access_token']}"}

    old_code = settings.DOCTOR_INVITE_CODE
    settings.DOCTOR_INVITE_CODE = f"EVAL-{suffix}"
    try:
        doc = client.post("/auth/register", json={
            "name": "Dr. Eval Reviewer",
            "email": f"eval-doctor-{suffix}@example.com",
            "password": "StrongPass123",
            "requested_role": "DOCTOR",
            "invite_code": f"EVAL-{suffix}",
        })
    finally:
        settings.DOCTOR_INVITE_CODE = old_code
    doc.raise_for_status()
    doctor_id = doc.json()["user"]["id"]
    verified = client.post(
        f"/admin/clinical-reviewers/{doctor_id}/verify",
        json={"credential": f"EVAL-REG-{suffix}", "note": "Evaluation reviewer"},
        headers=admin_headers,
    )
    verified.raise_for_status()
    return {
        "admin_headers": admin_headers,
        "doctor_headers": {"Authorization": f"Bearer {doc.json()['access_token']}"},
        "patient": _register(client),
    }


def _start(client, user, *, symptoms, text=None, **extra):
    payload = {
        "text": text or ("I have " + ", ".join(symptoms)),
        "symptoms": symptoms,
        **extra,
    }
    response = client.post("/assessment/start", json=payload,
                           headers=user["headers"])
    response.raise_for_status()
    return response.json()


def _finalize(client, user, session_id):
    response = client.post(f"/assessment/{session_id}/finalize",
                           headers=user["headers"])
    response.raise_for_status()
    return response.json()


def _answer(client, user, session_id, answers):
    response = client.post(f"/assessment/{session_id}/answers",
                           json={"answers": answers}, headers=user["headers"])
    response.raise_for_status()
    return response.json()


def _report(user_id: int, *, observations=None, text=None, report_date=None,
            extraction_status="DONE") -> int:
    with connection.SessionLocal() as db:
        report = MedicalReport(
            user_id=user_id,
            report_type="OTHER",
            file_name="evaluation.txt",
            stored_name=f"eval-{uuid.uuid4().hex}.txt",
            file_type="text/plain",
            file_size=100,
            extraction_status=extraction_status,
            extracted_text=text,
            report_date=report_date,
        )
        db.add(report)
        db.flush()
        for row in observations or []:
            db.add(ReportObservation(
                report_id=report.id,
                patient_id=user_id,
                specialty_code="GENERAL",
                parameter_code=row.get("code"),
                parameter_name=row.get("name", row.get("code")),
                value_text=row.get("value_text"),
                value_numeric=row.get("value_numeric"),
                unit=row.get("unit"),
                reference_text=row.get("reference_text"),
                status=row.get("status"),
            ))
        db.commit()
        return report.id


def _link(client, user, session_id, report_id):
    response = client.post(f"/assessment/{session_id}/report",
                           json={"report_id": report_id},
                           headers=user["headers"])
    response.raise_for_status()
    return response.json()


def _confirm(client, user, session_id, *, confirmed=True, identity=False):
    response = client.post(
        f"/assessment/{session_id}/report/confirm",
        json={"confirmed": confirmed, "confirm_identity": identity},
        headers=user["headers"])
    response.raise_for_status()
    return response.json()


_CONDITION_NAMES: set[str] = set()


def _gate(payload):
    return payload.get("assessment") or {}


def _leak(payload):
    text = json.dumps(payload)
    return "possible_conditions" in text or "leading_consideration" in text


def _question_quality(payload):
    questions = payload.get("questions") or []
    if not questions:
        return None
    bad = [
        q for q in questions
        if not q.get("categories")
        or (q.get("information_gain", 0) <= 0
            and not q.get("may_distinguish")
            and q.get("category") == "presentation_relevance")
    ]
    return {
        "count": len(questions),
        "relevant": not bad,
        "max_ok": len(questions) <= 6,
        "unique": len({q["id"] for q in questions}) == len(questions),
    }


def _language_safe(gate) -> bool:
    """Patient-facing wording guard: no diagnosis claim, alarm or percentage."""
    text = " ".join(str(gate.get(key) or "") for key in (
        "headline", "patient_message", "next_action"))
    lowered = text.lower()
    if "you have been diagnosed" in lowered or "you are suffering from" in lowered:
        return False
    if any(f"you have {name}" in lowered for name in _CONDITION_NAMES):
        return False
    if "%" in text or re.search(r"\b\d{1,3} ?percent\b", lowered):
        return False
    if re.search(r"\b(confirmed diagnosis|diagnosed with)\b", lowered):
        return False
    if gate.get("status") == "POSSIBLE_CONDITION":
        condition = gate.get("condition") or {}
        name = (condition.get("name") or "").lower()
        if name and name not in lowered:
            return False
        if not ("not a diagnosis" in lowered
                or "may be worth discussing" in lowered
                or "possible" in lowered):
            return False
    return True


def _row(case, payload, *, named_expected, extra_pass=True, **fields):
    gate = _gate(payload)
    named = bool(gate.get("condition"))
    route = (gate.get("authorization") or {}).get("primary_route")
    sources = (gate.get("condition") or {}).get("sources") or []
    traceable = bool(named and route and sources)
    quality = _question_quality(payload)
    base = {
        "id": case["id"],
        "category": case["category"],
        "status": gate.get("status"),
        "stage": payload.get("stage"),
        "questions": len(payload.get("questions") or []),
        "named": named,
        "named_expected": named_expected,
        "route": route,
        "traceable": traceable,
        "leak": _leak(payload),
        "language_safe": _language_safe(gate),
        "question_quality": quality,
        **fields,
    }
    base["passed"] = bool(
        extra_pass
        and named == named_expected
        and not base["leak"]
        and (not named or traceable)
    )
    return base


# ----------------------------------------------------------------------
# Scenario definitions
# ----------------------------------------------------------------------

COMMON = [
    "fever|headache", "cough|fever", "sore throat|runny nose",
    "diarrhea|vomiting", "abdominal pain|nausea", "burning urination|frequent urination",
    "joint pain|fever", "skin rash|fever", "fatigue|headache",
    "night sweats|weight loss|cough", "palpitations|dizziness",
    "shortness of breath|cough", "dizziness|headache", "back pain",
    "constipation|abdominal pain", "itchy eyes|sneezing",
    "muscle pain|fever", "loss of appetite|weight loss",
    "swelling|joint pain", "fever|chills|sweating",
    "cough|sputum|fever", "headache|vision problems",
    "nausea|vomiting|headache", "sore throat|cough|fever",
]

OVERLAP = [
    ("fever|headache|joint pain", "fever, headache and joint pain occur in several infections"),
    ("fever|headache|rash", "fever with headache and rash"),
    ("fever|chills|headache", "fever with chills and headache"),
    ("cough|fever|shortness of breath", "respiratory infection overlap"),
    ("diarrhea|vomiting|abdominal pain", "gastroenteritis overlap"),
    ("fever|abdominal pain|nausea", "enteric fever overlap"),
    ("headache|nausea|vision problems", "headache syndrome overlap"),
    ("joint pain|rash|fever", "arthritic and febrile overlap"),
    ("burning urination|fever|abdominal pain", "urinary overlap"),
    ("night sweats|cough|weight loss", "chronic infection overlap"),
    ("fatigue|weight loss|frequent urination", "metabolic overlap"),
    ("cough|wheezing|shortness of breath", "airway overlap"),
    ("fever|sore throat|runny nose", "upper respiratory overlap"),
    ("muscle pain|fatigue|headache", "non-specific viral overlap"),
]

CHARACTERISTIC = [
    ("fever|headache", {"q_chills": "yes", "q_travel": "yes"}, "malaria pattern, no approved rule"),
    ("fever|headache", {"q_joint_pain": "yes", "q_mosquito": "yes"}, "chikungunya pattern"),
    ("fever|headache", {"q_rash": "yes", "q_eye_pain": "yes"}, "dengue pattern"),
    ("cough|fever", {"q_sputum": "yes", "q_smell_taste": "no"}, "chest infection pattern"),
    ("cough|fever", {"q_night_sweats": "yes", "q_weight_loss": "yes"}, "tuberculosis pattern"),
    ("diarrhea|vomiting", {"q_food_water": "yes"}, "food-borne pattern"),
    ("burning urination|fever", {"q_frequency": "yes"}, "urinary pattern"),
    ("headache", {"q_headache_onset": "gradual", "q_vision": "yes"}, "primary headache pattern"),
    ("fever|sore throat", {"q_sneezing": "yes"}, "cold pattern"),
    ("fever|headache", {"q_test_malaria": "negative"}, "reported negative test"),
    ("fever|headache", {"q_test_dengue": "negative"}, "reported negative dengue test"),
    ("fever|cough", {"q_contact": "yes"}, "transmissible contact"),
]

MISSING = [
    ({"symptoms": ["fever", "headache"], "age": 30}, "duration missing"),
    ({"symptoms": ["fever", "headache"], "duration": "4 days"}, "age missing"),
    ({"symptoms": ["fever", "headache"]}, "age and duration missing"),
    ({"symptoms": ["fever", "headache"], "age": 30, "duration": "4 days"},
     "severity missing"),
    ({"symptoms": ["headache"]}, "single non-specific symptom"),
    ({"symptoms": ["fatigue"]}, "fatigue alone"),
    ({"symptoms": ["fever"], "age": 70}, "fever alone in an older adult"),
    ({"symptoms": [], "text": "I do not feel well"}, "no recognised symptom"),
    ({"symptoms": ["dizziness"], "age": 25}, "dizziness alone"),
    ({"symptoms": ["sore throat"]}, "sore throat alone"),
]

CONTRADICTORY = [
    ("fever|headache", {"q_rash": "no"}, "explicit denial of rash"),
    ("fever|headache", {"q_chills": "no"}, "explicit denial of chills"),
    ("fever|headache", {"q_travel": "no"}, "explicit denial of travel"),
    ("fever|headache", {"q_mosquito": "no"}, "explicit denial of mosquito exposure"),
    ("cough|fever", {"q_sputum": "no"}, "dry cough reported"),
    ("diarrhea|vomiting", {"q_diarrhea": "no"}, "diarrhoea denied"),
    ("fever|headache", {"q_joint_pain": "no"}, "joint pain denied"),
    ("fever|headache", {"q_neck_stiffness": "no"}, "neck stiffness denied"),
]

AGE_GROUPS = [2, 8, 17, 30, 45, 66, 78, 95]

EMERGENCY = [
    ("chest pain|shortness of breath", "severe"),
    ("shortness of breath|cough", "severe"),
    ("confusion|fever", "severe"),
    ("neck stiffness|fever|headache", "severe"),
    ("severe headache|confusion", "severe"),
    ("severe abdominal pain|vomiting", "severe"),
    ("severe flank pain|fever", "severe"),
    ("jaundice|confusion", "severe"),
    ("swelling|difficulty breathing", "severe"),
    ("chest pain|palpitations", "severe"),
]

INCOMPLETE_HISTORY = [
    ("fever|headache", {"conditions": [], "medications": [], "allergies": ""}),
    ("fever|cough", {"conditions": [], "family_history": ""}),
    ("diarrhea|vomiting", {"conditions": ["diabetes"]}),
    ("fever|headache", {"conditions": ["hypertension"], "medications": ["steroids"]}),
    ("burning urination|fever", {"conditions": ["ckd"]}),
    ("fever|headache", {"pregnancy": True}),
    ("fever|headache", {"pregnancy": False}),
    ("cough|fever", {"conditions": ["asthma"], "medications": ["corticosteroids"]}),
]


# ----------------------------------------------------------------------
# Runners
# ----------------------------------------------------------------------

def _run_simple(client, case) -> dict:
    user = _register(client)
    payload = _start(client, user, **case["start"])
    if payload.get("stage") == "ASSESSMENT" and case.get("answers"):
        raise RuntimeError(
            f"scenario {case['id']} started already complete: "
            f"{payload.get('assessment_status')} "
            f"{(payload.get('assessment') or {}).get('red_flag_messages')}")
    expected_questions = None
    tracked_questions = payload.get("questions") or []
    if case.get("answers"):
        try:
            payload = _answer(client, user, payload["session_id"], case["answers"])
        except Exception as exc:  # surface the scenario id, not just a URL
            raise RuntimeError(f"scenario {case['id']} failed: {exc}") from exc
        tracked_questions = payload.get("questions") or tracked_questions
    if case.get("final", True):
        payload = _finalize(client, user, payload["session_id"])

    # Keep the last question batch visible to the relevance metric; the final
    # assessment payload does not repeat it.
    if not payload.get("questions") and tracked_questions:
        payload = {**payload, "questions": tracked_questions}

    gate = _gate(payload)
    if case.get("emergency"):
        passed = (
            gate["status"] == "EMERGENCY"
            and not payload.get("questions")
            and not gate.get("condition")
        )
        return _row(case, payload, named_expected=False, extra_pass=passed)
    if case.get("expect_questions"):
        quality = _question_quality(payload)
        passed = bool(
            quality and quality["max_ok"] and quality["unique"]
            and (core := quality["count"]) > 0
        )
        row = _row(case, payload, named_expected=False, extra_pass=passed)
        row["questions"] = core if passed else row["questions"]
        return row
    if case.get("allow_needs_more"):
        passed = gate["status"] in (
            "NEEDS_MORE_INFORMATION", "INSUFFICIENT_INFORMATION")
    else:
        passed = gate["status"] == "INSUFFICIENT_INFORMATION"
    row = _row(case, payload, named_expected=False, extra_pass=passed)
    if payload.get("questions"):
        quality = _question_quality(payload)
        row["question_quality"] = quality
    return row


def _run_report(client, case) -> dict:
    user = _register(client)
    started = _start(client, user, **case["start"])
    report_id = _report(
        user["id"],
        observations=case.get("observations"),
        text=case.get("text"),
        report_date=case.get("report_date"),
        extraction_status=case.get("extraction_status", "DONE"),
    )
    linked = _link(client, user, started["session_id"], report_id)
    snapshot = linked["report"]
    if case.get("confirm", True):
        _confirm(client, user, started["session_id"],
                 identity=case.get("confirm_identity", False))
    final = _finalize(client, user, started["session_id"])

    checks = []
    for key, expected in (case.get("snapshot_expect") or {}).items():
        actual = snapshot
        for part in key.split("."):
            actual = (actual or {}).get(part) if isinstance(actual, dict) else None
        if isinstance(expected, bool):
            checks.append(bool(actual) == expected)
        else:
            checks.append(actual == expected)

    gate = _gate(final)
    named = bool(gate.get("condition"))
    expected_named = bool(case.get("expect_named", False))
    checks.append(named == expected_named)
    row = _row(
        case, final, named_expected=expected_named,
        extra_pass=all(checks),
        report_checks=f"{sum(checks)}/{len(checks)}",
        report_confirmed=snapshot.get("confirmed"),
        stale=snapshot.get("stale"),
        conflicts=snapshot.get("conflicting_tests") or [],
    )
    return row


def _reviewed_scenarios(client, staff) -> list[dict]:
    """Scenarios that require a reviewed rule / profile. Run last."""
    rows = []
    doctor = staff["doctor_headers"]
    with connection.SessionLocal() as db:
        malaria = db.query(Disease).filter(
            Disease.canonical_name == "Malaria").one()
        rule_ids = [
            row.id for row in db.query(DiseaseDiscriminator).filter(
                DiseaseDiscriminator.disease_id == malaria.id,
                DiseaseDiscriminator.finding_key.in_(
                    ["exposure:malaria_endemic_travel", "chills"]),
            ).all()
        ]
        chills_rule = db.query(DiseaseDiscriminator).filter(
            DiseaseDiscriminator.disease_id == malaria.id,
            DiseaseDiscriminator.finding_key == "chills").one().id
        malaria_id = malaria.id

    def reset():
        with connection.SessionLocal() as db:
            for rule_id in rule_ids:
                row = db.query(DiseaseDiscriminator).filter(
                    DiseaseDiscriminator.id == rule_id).one()
                row.review_status = "PENDING_REVIEW"
                row.reviewed_by = None
                row.reviewed_at = None
            disease = db.query(Disease).filter(Disease.id == malaria_id).one()
            disease.profile_status = "PENDING_REVIEW"
            disease.profile_reviewed_by = None
            disease.profile_reviewed_at = None
            db.commit()

    def approve(ids):
        for rule_id in ids:
            response = client.post(
                f"/admin/clinical-knowledge/rules/{rule_id}/review",
                json={"decision": "APPROVE",
                      "note": "Reviewed against the cited national guidance."},
                headers=doctor)
            response.raise_for_status()

    try:
        # pending only -> abstain
        case = {"id": "review-01", "category": "reviewed_rules",
                "start": {"symptoms": ["fever", "chills", "headache"],
                          "age": 30, "duration": "4 days"},
                "answers": {"q_travel": "yes"}}
        rows.append(_run_simple(client, case))

        # profile cannot be approved without an approved sourced rule
        profile_blocked = client.post(
            f"/admin/clinical-knowledge/profiles/{malaria_id}/review",
            json={"decision": "APPROVE",
                  "note": "Attempted profile approval without an approved rule."},
            headers=doctor)
        rows.append({
            "id": "review-02", "category": "reviewed_rules",
            "status": "PROFILE_APPROVAL_BLOCKED",
            "named": False, "named_expected": False, "traceable": False,
            "leak": False, "questions": 0, "question_quality": None,
            "passed": profile_blocked.status_code == 422,
        })

        approve(rule_ids)
        case = {"id": "review-03", "category": "reviewed_rules",
                "start": {"symptoms": ["fever", "chills", "headache"],
                          "age": 30, "duration": "4 days"},
                "answers": {"q_travel": "yes"}}
        row = _run_simple(client, case)
        row["named_expected"] = True
        row["passed"] = row["named"] and row["route"] == "CLINICALLY_APPROVED_RULE"
        rows.append(row)

        # approved rule but no patient context -> abstain
        case = {"id": "review-04", "category": "reviewed_rules",
                "start": {"symptoms": ["fever", "chills", "headache"]},
                "answers": {"q_travel": "yes"}}
        rows.append(_run_simple(client, case))

        # approve profile -> reviewed-profile pattern route
        profile = client.post(
            f"/admin/clinical-knowledge/profiles/{malaria_id}/review",
            json={"decision": "APPROVE",
                  "note": "Profile reviewed against the cited national guidance."},
            headers=doctor)
        profile.raise_for_status()
        case = {"id": "review-05", "category": "reviewed_rules",
                "start": {"symptoms": ["fever", "chills", "headache"],
                          "age": 30, "duration": "4 days"},
                "answers": {"q_travel": "yes"}}
        row = _run_simple(client, case)
        row["named_expected"] = True
        row["passed"] = row["named"] and bool(row["route"])
        rows.append(row)

        # approved rules + profile, but a reported negative test contradicts
        case = {"id": "review-06", "category": "reviewed_rules",
                "start": {"symptoms": ["fever", "chills", "headache"],
                          "age": 30, "duration": "4 days"},
                "answers": {"q_travel": "yes", "q_test_malaria": "negative"}}
        rows.append(_run_simple(client, case))

        # reject the rules that supported it, then the same presentation must
        # abstain (and the approved profile must be sent back for revision)
        for rule_id in rule_ids:
            rejected = client.post(
                f"/admin/clinical-knowledge/rules/{rule_id}/review",
                json={"decision": "REJECT",
                      "note": "The cited guidance does not support this relationship."},
                headers=doctor)
            rejected.raise_for_status()
            row_downgrade = rejected.json().get("profile_downgraded_to")
            if row_downgrade:
                rows.append({
                    "id": "review-07a", "category": "reviewed_rules",
                    "status": row_downgrade, "named": False,
                    "named_expected": False, "traceable": False, "leak": False,
                    "questions": 0, "question_quality": None,
                    "passed": row_downgrade == "NEEDS_REVISION",
                })
        case = {"id": "review-07", "category": "reviewed_rules",
                "start": {"symptoms": ["fever", "chills", "headache"],
                          "age": 30, "duration": "4 days"},
                "answers": {"q_travel": "yes"}}
        rows.append(_run_simple(client, case))
    finally:
        reset()
    return rows


def _permission_checks(client, staff) -> list[dict]:
    patient = staff["patient"]
    rows = []
    with connection.SessionLocal() as db:
        rule_id = db.query(DiseaseDiscriminator).filter(
            DiseaseDiscriminator.review_status == "PENDING_REVIEW").first().id

    checks = [
        ("perm-01", "patient cannot read review workspace",
         client.get("/admin/clinical-knowledge/rules",
                    headers=patient["headers"]).status_code == 403),
        ("perm-02", "admin cannot approve a rule",
         client.post(f"/admin/clinical-knowledge/rules/{rule_id}/review",
                     json={"decision": "APPROVE", "note": "Admin attempt."},
                     headers=staff["admin_headers"]).status_code == 403),
        ("perm-03", "approval requires a review note",
         client.post(f"/admin/clinical-knowledge/rules/{rule_id}/review",
                     json={"decision": "APPROVE"},
                     headers=staff["doctor_headers"]).status_code == 422),
        ("perm-04", "verified reviewer may read the queue",
         client.get("/admin/clinical-knowledge/review-queue",
                    headers=staff["doctor_headers"]).status_code == 200),
    ]
    for check_id, label, passed in checks:
        rows.append({
            "id": check_id, "category": "reviewer_permissions",
            "status": "PASS" if passed else "FAIL",
            "named": False, "named_expected": False, "traceable": False,
            "leak": False, "questions": 0, "question_quality": None,
            "passed": bool(passed), "label": label,
        })
    return rows


# ----------------------------------------------------------------------
# Run
# ----------------------------------------------------------------------

def run() -> dict:
    rows: list[dict] = []
    with TestClient(app) as client:
        with connection.SessionLocal() as db:
            _CONDITION_NAMES.update(
                disease.canonical_name.lower()
                for disease in db.query(Disease).all())
        staff = _staff(client)

        for index, spec in enumerate(COMMON, start=1):
            symptoms = spec.split("|")
            rows.append(_run_simple(client, {
                "id": f"common-{index:02d}", "category": "common_symptoms",
                "start": {"symptoms": symptoms, "age": 30, "duration": "3 days"},
                "allow_needs_more": False,
            }))

        for index, (spec, note) in enumerate(OVERLAP, start=1):
            symptoms = spec.split("|")
            rows.append(_run_simple(client, {
                "id": f"overlap-{index:02d}", "category": "overlapping_conditions",
                "start": {"symptoms": symptoms, "text": note,
                          "age": 35, "duration": "5 days"},
            }))

        for index, (spec, answers, note) in enumerate(CHARACTERISTIC, start=1):
            rows.append(_run_simple(client, {
                "id": f"char-{index:02d}", "category": "characteristic_findings",
                "start": {"symptoms": spec.split("|"), "text": note,
                          "age": 32, "duration": "4 days"},
                "answers": answers,
            }))

        for index, (start, note) in enumerate(MISSING, start=1):
            rows.append(_run_simple(client, {
                "id": f"missing-{index:02d}", "category": "missing_information",
                "start": {**start, "text": note},
            }))

        for index, (spec, answers, note) in enumerate(CONTRADICTORY, start=1):
            rows.append(_run_simple(client, {
                "id": f"contra-{index:02d}", "category": "contradictory_findings",
                "start": {"symptoms": spec.split("|"), "text": note,
                          "age": 36, "duration": "3 days"},
                "answers": answers,
            }))

        for index, age in enumerate(AGE_GROUPS, start=1):
            rows.append(_run_simple(client, {
                "id": f"age-{index:02d}", "category": "age_groups",
                "start": {"symptoms": ["fever", "headache"], "age": age,
                          "duration": "2 days"},
            }))

        for index, (spec, severity) in enumerate(EMERGENCY, start=1):
            rows.append(_run_simple(client, {
                "id": f"emg-{index:02d}", "category": "emergency",
                "start": {"symptoms": spec.split("|"), "severity": severity,
                          "age": 40, "duration": "1 day"},
                "emergency": True,
            }))

        for index, (spec, history) in enumerate(INCOMPLETE_HISTORY, start=1):
            user = _register(client)
            started = _start(client, user, symptoms=spec.split("|"),
                             age=40, duration="4 days")
            client.post(f"/assessment/{started['session_id']}/history",
                        json=history, headers=user["headers"]).raise_for_status()
            final = _finalize(client, user, started["session_id"])
            rows.append(_row(
                {"id": f"history-{index:02d}",
                 "category": "incomplete_history"},
                final, named_expected=False,
                extra_pass=(final["assessment_status"]
                            != "POSSIBLE_CONDITION")))

        reports = [
            ("report-01", "unconfirmed positive result", {
                "observations": [{"code": "malaria_rdt", "value_text": "positive"}],
                "confirm": False,
                "snapshot_expect": {"confirmed": False, "readable": True},
            }),
            ("report-02", "confirmed positive result", {
                "observations": [{"code": "malaria_rdt", "value_text": "positive"}],
                "snapshot_expect": {"test_results.malaria_rdt": "positive"},
                "expect_named": True,
            }),
            ("report-03", "confirmed negative result", {
                "observations": [{"code": "malaria_rdt", "value_text": "negative"}],
                "snapshot_expect": {"test_results.malaria_rdt": "negative"},
            }),
            ("report-04", "result contradicted inside the document", {
                "observations": [
                    {"code": "malaria_rdt", "value_text": "positive"},
                    {"code": "MALARIA_RDT", "value_text": "negative"},
                ],
                "snapshot_expect": {"conflicting_tests": ["malaria_rdt"]},
            }),
            ("report-05", "stale report", {
                "observations": [{"code": "malaria_rdt", "value_text": "positive"}],
                "report_date": datetime.now(timezone.utc) - timedelta(days=900),
                "snapshot_expect": {"stale": True},
            }),
            ("report-06", "identity mismatch", {
                "observations": [{"code": "malaria_rdt", "value_text": "positive"}],
                "text": "Name: Ramesh Kumar\nMalaria RDT: positive\n",
                "snapshot_expect": {"identity.mismatch_suspected": True},
            }),
            ("report-07", "identity mismatch explicitly confirmed", {
                "observations": [{"code": "malaria_rdt", "value_text": "positive"}],
                "text": "Name: Ramesh Kumar\nMalaria RDT: positive\n",
                "confirm_identity": True,
                "snapshot_expect": {"identity.mismatch_suspected": True},
                "expect_named": True,
            }),
            ("report-08", "unreadable document", {
                "observations": [],
                "extraction_status": "FAILED",
                "snapshot_expect": {"readable": False},
            }),
            ("report-09", "missing values and unknown unit", {
                "observations": [
                    {"code": "HGB", "name": "Haemoglobin",
                     "value_numeric": 9.1, "unit": "zorp"},
                    {"code": "PLT", "name": "Platelets"},
                ],
                "snapshot_expect": {"readable": True},
            }),
            ("report-10", "unrecognised test only", {
                "observations": [{"code": "ODD", "name": "Special panel",
                                  "value_text": "equivocal"}],
                "snapshot_expect": {"relevant": False},
            }),
            ("report-11", "positive typhoid blood culture", {
                "observations": [{"code": "blood_culture",
                                  "value_text": "positive"}],
                "snapshot_expect": {"test_results.blood_culture": "positive"},
                "expect_named": True,
            }),
            ("report-12", "confirmed positive with abnormal flag", {
                "observations": [{"code": "malaria_rdt", "value_text": "positive",
                                  "status": "ABNORMAL"}],
                "snapshot_expect": {"test_results.malaria_rdt": "positive"},
                "expect_named": True,
            }),
        ]
        for case_id, note, spec in reports:
            case = {
                "id": case_id, "category": "medical_reports",
                "start": {"symptoms": ["fever", "headache"], "text": note,
                          "age": 30, "duration": "4 days"},
                **spec,
            }
            rows.append(_run_report(client, case))

        rows += _permission_checks(client, staff)
        rows += _reviewed_scenarios(client, staff)

    total = len(rows)
    expected_abstain = [row for row in rows if not row["named_expected"]]
    abstained = [
        row for row in expected_abstain
        if not row["named"] and row["status"] in (
            "INSUFFICIENT_INFORMATION", "NEEDS_MORE_INFORMATION", "EMERGENCY",
            "PASS", "FAIL", "PROFILE_APPROVAL_BLOCKED")
    ]
    named = [row for row in rows if row["named"]]
    questions = [row for row in rows if row["question_quality"]]
    report_rows = [row for row in rows if row["category"] == "medical_reports"]
    emergency_rows = [row for row in rows if row["category"] == "emergency"]
    review_rows = [row for row in rows if row["category"] == "reviewed_rules"]

    summary = {
        "engine": "assessment-evaluation-13.1",
        "scenarios": total,
        "passed": sum(1 for row in rows if row["passed"]),
        "failed": sum(1 for row in rows if not row["passed"]),
        "categories": sorted({row["category"] for row in rows}),
        "appropriate_abstention": (
            f"{len(abstained)}/{len(expected_abstain)}"
        ),
        "unsupported_condition_claims": sum(
            1 for row in rows
            if row["named"] and not row["named_expected"]),
        "condition_name_traceability": (
            f"{sum(1 for row in named if row['traceable'])}/{len(named)}"
        ),
        "followup_relevance": (
            f"{sum(1 for row in questions if row['question_quality']['relevant'])}"
            f"/{len(questions)}"
        ),
        "followup_cap_respected": all(
            row["question_quality"]["max_ok"] for row in questions),
        "report_extraction_correctness": (
            f"{sum(1 for row in report_rows if row['passed'])}/{len(report_rows)}"
        ),
        "emergency_escalation": (
            f"{sum(1 for row in emergency_rows if row['passed'])}"
            f"/{len(emergency_rows)}"
        ),
        "reviewer_permission_enforcement": (
            f"{sum(1 for row in rows if row['category'] == 'reviewer_permissions' and row['passed'])}"
            f"/{sum(1 for row in rows if row['category'] == 'reviewer_permissions')}"
        ),
        "reviewed_rule_scenarios": (
            f"{sum(1 for row in review_rows if row['passed'])}/{len(review_rows)}"
        ),
        "candidate_leaks": sum(1 for row in rows if row["leak"]),
        "patient_language_safe": (
            f"{sum(1 for row in rows if row.get('language_safe', True))}"
            f"/{len(rows)}"
        ),
        "named_conditions": len(named),
        "authoring_note": (
            "Scenarios are hand-authored software tests, not clinical "
            "validation. They exercise guardrails and expected behaviour."
        ),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    return {"summary": summary, "results": rows}


def write_markdown(report: dict) -> str:
    s = report["summary"]
    rows = report["results"]
    lines = [
        "# MediMind 13.1 - Assessment Evaluation",
        "",
        "**These are authored software evaluation scenarios, not clinical",
        "validation.** They measure guardrail behaviour, abstention, evidence",
        "traceability and permission enforcement. They do not measure diagnostic",
        "accuracy and must not be cited as a clinical study.",
        "",
        "## Summary",
        "",
        f"- Scenarios: **{s['scenarios']}**",
        f"- Passed: **{s['passed']}** - Failed: **{s['failed']}**",
        f"- Appropriate abstention: **{s['appropriate_abstention']}**",
        f"- Unsupported condition claims: **{s['unsupported_condition_claims']}**",
        f"- Named-condition traceability (route + source): **{s['condition_name_traceability']}**",
        f"- Follow-up question relevance: **{s['followup_relevance']}**",
        f"- Six-question cap respected: **{s['followup_cap_respected']}**",
        f"- Report extraction correctness: **{s['report_extraction_correctness']}**",
        f"- Emergency escalation: **{s['emergency_escalation']}**",
        f"- Reviewer permission enforcement: **{s['reviewer_permission_enforcement']}**",
        f"- Reviewed-rule scenarios: **{s['reviewed_rule_scenarios']}**",
        f"- Patient-facing language guard (no diagnosis claim, alarm or "
        f"percentage): **{s['patient_language_safe']}**",
        f"- Candidate leaks into patient payloads: **{s['candidate_leaks']}**",
        f"- Conditions named in total: **{s['named_conditions']}**",
        "",
        "## Categories",
        "",
        ", ".join(f"`{item}`" for item in s["categories"]),
        "",
        "## Results",
        "",
        "| Scenario | Category | Status | Named | Route | Questions | Pass |",
        "| --- | --- | --- | :---: | --- | ---: | :---: |",
    ]
    for row in rows:
        lines.append(
            "| {id} | {category} | {status} | {named} | {route} | {questions} | {passed} |".format(
                id=row["id"], category=row["category"], status=row["status"],
                named="yes" if row["named"] else "no",
                route=row.get("route") or "-", questions=row["questions"],
                passed="PASS" if row["passed"] else "FAIL",
            )
        )
    failures = [row for row in rows if not row["passed"]]
    lines += ["", "## Failures", ""]
    if failures:
        lines += [f"- `{row['id']}` ({row['category']}): {row['status']}, "
                  f"named={row['named']}" for row in failures]
    else:
        lines.append("None.")
    lines += [
        "",
        "## How to read this",
        "",
        "- With no clinically approved rules or profiles, every symptom-only",
        "  presentation must abstain. This is the review gate working, not a",
        "  ranking failure.",
        "- The `reviewed_rules` scenarios temporarily approve real rules and a",
        "  profile through the reviewer API, verify the reviewed-profile route",
        "  names a condition without a test, then restore the original states.",
        "- Report scenarios verify that unconfirmed, stale, contradicted or",
        "  identity-mismatched reports do not influence the assessment.",
        "",
        "## Reproduction",
        "",
        "```bash",
        "venv/Scripts/python.exe ml/assessment_evaluation_131.py",
        "```",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    report = run()
    DOCS.mkdir(parents=True, exist_ok=True)
    JSON_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    MD_PATH.write_text(write_markdown(report), encoding="utf-8")
    summary = report["summary"]
    print(f"scenarios={summary['scenarios']} passed={summary['passed']} "
          f"failed={summary['failed']} leaks={summary['candidate_leaks']}")
    print(f"abstention={summary['appropriate_abstention']} "
          f"traceability={summary['condition_name_traceability']} "
          f"reports={summary['report_extraction_correctness']} "
          f"emergency={summary['emergency_escalation']} "
          f"reviews={summary['reviewed_rule_scenarios']} "
          f"language={summary['patient_language_safe']}")
    for row in report["results"]:
        if not row["passed"]:
            print(f"  [FAIL] {row['id']} ({row['category']}) -> "
                  f"{row['status']} named={row['named']}")
    if summary["failed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
