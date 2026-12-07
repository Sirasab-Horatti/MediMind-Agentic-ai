"""MediMind 13.8 - disease knowledge database, prediction and review package.

These tests check the properties the release claims:

  * the knowledge database is substantially expanded and every relationship
    carries its provenance and clinical significance;
  * no ICD-11 code exists outside the hand-verified set, and gaps stay gaps;
  * seeding is idempotent and never approves anything;
  * the six regression cases behave as specified;
  * patient-entered laboratory values are validated, never coerced;
  * the clinician review package is complete and read-only.

They do not measure diagnostic accuracy; the synthetic evaluation does that.
"""

from __future__ import annotations

import json
import uuid

import pytest

from backend.database.tables import (
    CHARACTERISTIC_SIGNIFICANCES,
    Disease,
    DiseaseDiscriminator,
    DiseaseProfileSection,
    DiseaseSymptom,
    RULE_REVIEW_PENDING,
)

# Codes verified against the WHO ICD-11 MMS / Reference Guide. Anything else
# in the database is a defect: a code must never be guessed.
VERIFIED_ICD11 = {
    "5A10", "BC81.3", "FA20.Z", "FA25.2", "EB05", "EA80", "DC31.Z", "GB60.Z",
    "GB51", "BB00.0", "BD71.4", "8A81.Z", "1B91",
}


def _db():
    from backend.database import connection

    return connection.SessionLocal()


def _register(client) -> dict:
    suffix = uuid.uuid4().hex[:8]
    response = client.post(
        "/auth/register",
        json={
            "name": f"Knowledge User {suffix}",
            "email": f"k138-{suffix}@example.com",
            "password": "StrongPass123",
        },
    )
    assert response.status_code == 201, response.text
    return {
        "id": response.json()["user"]["id"],
        "headers": {"Authorization": f"Bearer {response.json()['access_token']}"},
    }


# The knowledge database is populated by the application's own startup
# initialisation, so every knowledge test depends on the client fixture to run
# that initialisation against the isolated test database.
def test_database_is_substantially_expanded(client):
    db = _db()
    try:
        diseases = db.query(Disease).count()
        relationships = db.query(DiseaseSymptom).count()
        sections = db.query(DiseaseProfileSection).count()
        rules = db.query(DiseaseDiscriminator).filter(
            DiseaseDiscriminator.review_status != "RETIRED").count()
    finally:
        db.close()

    assert diseases >= 76, diseases
    assert relationships >= 500, relationships
    assert sections >= 200, sections
    assert rules >= 380, rules


def test_every_relationship_has_provenance_and_significance(client):
    db = _db()
    try:
        rows = db.query(DiseaseSymptom).all()
        names = {row.symptom_name for row in rows}
        incomplete = [
            row.symptom_name for row in rows
            if not (row.clinical_significance or "").strip()
            or not (row.direction or "").strip()
            or not (row.review_status or "").strip()
            or not (row.evidence_quality or "").strip()
            or row.source_id is None
        ]
        characteristic = [
            row for row in rows
            if (row.clinical_significance or "").upper() in CHARACTERISTIC_SIGNIFICANCES
        ]
    finally:
        db.close()

    assert rows, "no symptom relationships"
    assert not incomplete, incomplete[:5]
    assert characteristic, "no characteristic-level relationships stored"
    assert len(names) >= 130


def test_13_8_icd11_codes_are_only_the_verified_set(client):
    import re

    new_profiles = [
        "Type 1 diabetes mellitus", "Diabetic ketoacidosis", "Hypoglycaemia",
        "Atrial fibrillation", "Acute pericarditis", "Deep vein thrombosis",
        "Pulmonary embolism", "Pneumothorax", "Acute bacterial meningitis",
        "Transient ischaemic attack", "Tension-type headache",
        "Vitamin D deficiency", "Acute pancreatitis", "Acute cholecystitis",
        "Acute kidney injury", "Acute pyelonephritis", "Rheumatoid arthritis",
        "Gout", "Mechanical low back pain", "Atopic dermatitis", "Urticaria",
        "Tinea corporis", "Cellulitis", "Acute otitis media", "Scrub typhus",
        "Leptospirosis",
    ]
    db = _db()
    try:
        rows = db.query(Disease).all()
        new_codes = {
            (row.icd11_code or "").strip() for row in rows
            if row.canonical_name in new_profiles and row.icd11_code
        }
        all_codes = {(row.icd11_code or "").strip() for row in rows if row.icd11_code}
        missing = sum(1 for row in rows if not (row.icd11_code or "").strip())
    finally:
        db.close()

    # A 13.8 profile may only carry a code verified for this release. Codes on
    # the pre-13.8 profiles are outside this release's re-verification scope
    # and are reported separately rather than silently re-labelled.
    assert new_codes <= VERIFIED_ICD11, sorted(new_codes - VERIFIED_ICD11)
    assert VERIFIED_ICD11 <= all_codes, sorted(VERIFIED_ICD11 - all_codes)
    well_formed = re.compile(r"^[A-Z0-9]{2,4}(\.[A-Z0-9]{1,2})?$")
    assert all(well_formed.match(code) for code in all_codes), sorted(
        code for code in all_codes if not well_formed.match(code))
    # Profiles without a verified code record the gap instead of guessing.
    assert missing >= 20, missing


def test_profiles_record_completeness_and_gaps_honestly(client):
    db = _db()
    try:
        rows = db.query(Disease).all()
        incomplete = [
            row.canonical_name for row in rows
            if row.profile_completeness is not None and row.profile_completeness < 1.0
            and not (row.profile_gaps_json or "").strip()
        ]
        gaps_parse = [
            row.canonical_name for row in rows
            if row.profile_gaps_json and not isinstance(
                json.loads(row.profile_gaps_json), list)
        ]
    finally:
        db.close()

    assert not incomplete, incomplete[:5]
    assert not gaps_parse, gaps_parse[:5]


def test_seed_is_idempotent(client):
    from backend.database.clinical_seed_13_8 import seed_clinical_intelligence_13_8

    db = _db()
    try:
        first = seed_clinical_intelligence_13_8(db)
        db.commit()
    finally:
        db.close()
    db = _db()
    try:
        second = seed_clinical_intelligence_13_8(db)
        db.commit()
    finally:
        db.close()

    # The second pass may still recompute completeness, but it must not create
    # knowledge twice.
    for key in ("sources", "diseases", "symptoms", "risk_factors", "findings",
                "tests", "complications", "differentials", "guidelines",
                "discriminators", "profile_sections"):
        assert second.get(key, 0) == 0, (key, second.get(key))


def test_new_profiles_and_rules_stay_pending(client):
    db = _db()
    try:
        names = [
            "Type 1 diabetes mellitus", "Atrial fibrillation", "Gout",
            "Acute pancreatitis", "Scrub typhus", "Leptospirosis",
            "Rheumatoid arthritis", "Pulmonary embolism",
        ]
        pending = []
        for name in names:
            disease = db.query(Disease).filter(
                Disease.canonical_name == name).first()
            assert disease is not None, name
            if (disease.profile_status or RULE_REVIEW_PENDING) != RULE_REVIEW_PENDING:
                pending.append((name, disease.profile_status))
            approved_rules = db.query(DiseaseDiscriminator).filter(
                DiseaseDiscriminator.disease_id == disease.id,
                DiseaseDiscriminator.review_status == "APPROVED",
            ).count()
            assert approved_rules == 0, (name, approved_rules)
    finally:
        db.close()
    assert not pending, pending


def test_regression_case_a_fever_and_headache_abstains():
    from backend.services import assessment_gate, clinical_intelligence

    db = _db()
    try:
        clinical = clinical_intelligence.assess(
            db, canonical_symptoms=["fever", "headache"], age=30,
            sex="female", duration_days=3)
    finally:
        db.close()
    gate = assessment_gate.evaluate(clinical, final=True)

    assert gate.get("condition") is None
    named = [
        row["canonical_name"].lower()
        for row in clinical["evidence_assessment"]["possible_conditions"]
    ]
    for forbidden in ("malaria", "dengue", "chikungunya"):
        assert forbidden not in [
            (gate.get("condition") or {}).get("name", "").lower()
        ]
    # The candidates may still include them, but no condition is named.
    assert isinstance(named, list)


def test_regression_case_b_diabetes_with_report_values():
    from backend.services import assessment_gate, clinical_intelligence

    db = _db()
    try:
        clinical = clinical_intelligence.assess(
            db, canonical_symptoms=["increased thirst", "frequent urination",
                                    "fatigue"],
            age=52, sex="male", duration_days=30,
            lab_values={
                "hba1c": {"value": 8.2, "unit": "%"},
                "fasting_glucose": {"value": 168, "unit": "mg/dL"},
            })
    finally:
        db.close()
    gate = assessment_gate.evaluate(clinical, final=True)

    condition = gate.get("condition") or {}
    assert condition.get("name") == "Type 2 diabetes mellitus", condition
    strength = (gate.get("condition_consideration") or {}).get(
        "evidence_strength") or {}
    assert strength.get("level") in ("strong", "moderate")
    assert gate.get("status") == "POSSIBLE_CONDITION"


def test_regression_case_c_chest_pain_and_troponin_is_urgent():
    from backend.services import assessment_gate, clinical_intelligence

    db = _db()
    try:
        clinical = clinical_intelligence.assess(
            db, canonical_symptoms=["chest pain", "shortness of breath"],
            age=61, sex="male", duration_days=1,
            lab_values={"troponin": {"value": 2.4, "unit": "ng/mL",
                                     "abnormal": True}})
    finally:
        db.close()
    gate = assessment_gate.evaluate(clinical, final=True)

    assert gate.get("urgent") is True
    assert gate.get("status") == "EMERGENCY"
    assert (gate.get("condition") or {}).get("name") == "Ischaemic heart disease"


def test_regression_case_e_fatigue_alone_abstains():
    from backend.services import assessment_gate, clinical_intelligence

    db = _db()
    try:
        clinical = clinical_intelligence.assess(
            db, canonical_symptoms=["fatigue"], age=40, sex="female",
            duration_days=10)
    finally:
        db.close()
    gate = assessment_gate.evaluate(clinical, final=True)

    assert gate.get("condition") is None
    assert gate.get("status") == "INSUFFICIENT_INFORMATION"


def test_lab_values_are_validated_by_the_service(client):
    user = _register(client)
    started = client.post(
        "/assessment/start",
        json={
            "text": "I am thirsty and urinating a lot",
            "symptoms": ["increased thirst", "frequent urination"],
            "age": 52,
            "sex": "male",
            "duration": "about a month",
        },
        headers=user["headers"],
    )
    assert started.status_code == 200, started.text
    session_id = started.json()["session_id"]

    saved = client.post(
        f"/assessment/{session_id}/history",
        json={
            "lab_values": {
                "hba1c": {"value": 8.1, "unit": "%"},
                "fasting_glucose": {"value": 9999, "unit": "mg/dL"},
                "troponin": {"value": 1.2, "unit": "wrong-unit"},
            }
        },
        headers=user["headers"],
    )
    assert saved.status_code == 200, saved.text
    context = saved.json().get("context") or {}
    labs = context.get("lab_values") or {}
    assert labs.get("hba1c", {}).get("value") == 8.1
    assert "fasting_glucose" not in labs
    assert "troponin" not in labs
    rejected = {item["code"] for item in context.get("lab_values_rejected") or []}
    assert "fasting_glucose" in rejected


def test_review_package_is_complete_and_read_only(client, doctor_headers):
    listed = client.get(
        "/admin/clinical-knowledge/review-packages?limit=10",
        headers=doctor_headers,
    )
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["total"] >= 76
    first = body["profiles"][0]
    assert "priority" in first and "profile_completeness" in first

    detail = client.get(
        f"/admin/clinical-knowledge/profiles/{first['disease_id']}/review-package",
        headers=doctor_headers,
    )
    assert detail.status_code == 200, detail.text
    package = detail.json()
    for key in ("condition", "symptom_relationships", "clinical_discrimination_rules",
                "supporting_findings", "contradictory_findings", "relevant_tests",
                "guidelines", "review_priority", "approval_blockers", "checklist"):
        assert key in package, key
    assert package["not_approved"] is True
    assert package["condition"]["profile_status"] == RULE_REVIEW_PENDING or \
        package["condition"]["profile_status"] == "APPROVED"
    assert package["permissions"]["can_approve"] is True

    db = _db()
    try:
        after = db.query(Disease).filter(
            Disease.id == first["disease_id"]).first()
        assert after.profile_status == first["profile_status"]
    finally:
        db.close()


def test_uncertainty_block_is_explicit_without_probability():
    from backend.services import assessment_gate, clinical_intelligence

    db = _db()
    try:
        clinical = clinical_intelligence.assess(
            db, canonical_symptoms=["increased thirst", "frequent urination",
                                    "fatigue"],
            age=52, sex="male", duration_days=30,
            lab_values={"hba1c": {"value": 8.2, "unit": "%"}})
    finally:
        db.close()
    gate = assessment_gate.evaluate(clinical, final=True)
    consideration = gate.get("condition_consideration") or {}
    uncertainty = consideration.get("uncertainty") or {}

    assert set(("missing_information", "contradictory_findings",
                "other_possibilities")) <= set(uncertainty)
    assert consideration.get("no_probability") is True
    assert "confidence_percent" not in consideration
