"""
MediMind 9.2 - Safe medicine & healthcare guidance tests.

Covers the clinical-safety contract:

  * only the five enabled conditions produce guidance
  * healthcare suggestions are returned before medicine information
  * fever is a symptom, not a standalone disease
  * medicine retrieval is approval-gated
  * allergy / contraindication / interaction / age / pregnancy checks
  * missing information is reported, never guessed
  * emergencies suppress medicine suggestions
  * antibiotics are never suggested
  * no dose is ever generated without verification + approval
  * doctor/admin approval writes review history + audit entries
"""

from __future__ import annotations

import json
import uuid

import pytest

from backend.utils import audit

SUPPORTED = {
    "common_cold", "mild_fever", "headache", "simple_sore_throat",
    "mild_seasonal_allergy",
}


def _db():
    from backend.database.connection import SessionLocal

    return SessionLocal()


def _medicine(code: str):
    from backend.database.tables import MedicineEntry

    with _db() as db:
        row = db.query(MedicineEntry).filter(
            MedicineEntry.medicine_id == code).first()
        assert row is not None, f"{code} must be seeded"
        return {
            "pk": row.id,
            "code": row.medicine_id,
            "status": row.approval_status,
            "source_id": row.source_id,
        }


def _force_status(code: str, status: str) -> None:
    from backend.database.tables import MedicineEntry

    with _db() as db:
        row = db.query(MedicineEntry).filter(
            MedicineEntry.medicine_id == code).first()
        row.approval_status = status
        db.commit()


def _approve(client, doctor_headers, code: str, comments="Reviewed against cited sources."):
    _force_status(code, "PENDING_CLINICAL_REVIEW")
    row = _medicine(code)
    response = client.post(
        f"/admin/medicines/{row['pk']}/review",
        json={"decision": "APPROVED", "comments": comments},
        headers=doctor_headers,
    )
    assert response.status_code == 200, response.text
    return response.json()


def _full_context(**overrides) -> dict:
    payload = {
        "age": 30,
        "sex": "male",
        "weight_kg": 70,
        "allergies": "none known",
        "existing_conditions": "none",
        "current_medications": "none",
        "pregnant": False,
        "breastfeeding": False,
        "liver_problems": False,
        "kidney_problems": False,
    }
    payload.update(overrides)
    return payload


def _assess(client, headers, symptoms, **overrides):
    payload = {"canonical_symptoms": symptoms, **_full_context(**overrides)}
    response = client.post(
        "/clinical/health-guidance/assess", json=payload, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _find(items, code):
    return next(
        (item for item in items if item["medicine_id"] == code), None)


class TestHealthcareSuggestions:
    def test_only_five_conditions_are_enabled(self, client, auth_headers):
        response = client.get(
            "/clinical/health-guidance/conditions", headers=auth_headers)
        assert response.status_code == 200
        keys = {row["condition_key"] for row in response.json()["conditions"]}
        assert keys == SUPPORTED

    def test_common_cold_healthcare_suggestions(self, client, auth_headers):
        data = _assess(client, auth_headers, ["runny nose", "sneezing", "sore throat"])
        cold = next(
            group for group in data["healthcare_suggestions"]
            if group["condition_key"] == "common_cold"
        )
        text = " ".join(
            item["text"] for category in cold["categories"]
            for item in category["items"]
        ).lower()
        assert "rest" in text
        assert "fluid" in text
        assert "saline" in text
        assert cold["categories"][0]["category"] == "SELF_CARE"

    def test_fever_healthcare_suggestions(self, client, auth_headers):
        data = _assess(client, auth_headers, ["fever"])
        fever = next(
            group for group in data["healthcare_suggestions"]
            if group["condition_key"] == "mild_fever"
        )
        text = " ".join(
            item["text"] for category in fever["categories"]
            for item in category["items"]
        ).lower()
        assert "temperature" in text
        assert "fluids" in text
        assert fever["is_symptom_not_disease"] is True

    def test_fever_is_not_presented_as_a_disease(self, client, auth_headers):
        data = _assess(client, auth_headers, ["fever"])
        fever = next(
            row for row in data["matched_conditions"]
            if row["condition_key"] == "mild_fever"
        )
        assert fever["disease_id"] is None
        assert "symptom" in fever["description"].lower()

    def test_healthcare_suggestions_precede_medicine_information(
            self, client, auth_headers):
        data = _assess(client, auth_headers, ["runny nose", "sneezing"])
        keys = list(data.keys())
        assert keys.index("healthcare_suggestions") < keys.index("medicine_guidance")
        assert keys[0] == "emergency_first"

    def test_headache_suggestions_include_urgent_care_advice(
            self, client, auth_headers):
        data = _assess(client, auth_headers, ["headache"])
        seek = [
            item["text"] for group in data["healthcare_suggestions"]
            for category in group["categories"]
            if category["category"] == "WHEN_TO_SEEK"
            for item in category["items"]
        ]
        assert any("urgent" in text.lower() for text in seek)


class TestMedicineApprovalGate:
    def test_unapproved_medicine_is_not_listed(self, client, auth_headers):
        _force_status("MED-PARACETAMOL-ORAL", "PENDING_CLINICAL_REVIEW")
        _force_status("MED-SALINE-NASAL", "PENDING_CLINICAL_REVIEW")
        response = client.get(
            "/clinical/health-guidance/medicines", headers=auth_headers)
        assert response.status_code == 200
        codes = {row["medicine_id"] for row in response.json()["medicines"]}
        assert "MED-PARACETAMOL-ORAL" not in codes
        assert "MED-SALINE-NASAL" not in codes

    def test_unapproved_medicine_produces_review_message(
            self, client, auth_headers):
        _force_status("MED-PARACETAMOL-ORAL", "PENDING_CLINICAL_REVIEW")
        data = _assess(client, auth_headers, ["headache"])
        guidance = data["medicine_guidance"]
        assert guidance["allowed"] is False
        assert guidance["status"] in ("UNDER_CLINICAL_REVIEW", "INSUFFICIENT_INFORMATION")
        assert guidance["options"] == []

    def test_approved_medicine_is_retrievable(
            self, client, auth_headers, doctor_headers):
        _approve(client, doctor_headers, "MED-PARACETAMOL-ORAL")
        response = client.get(
            "/clinical/health-guidance/medicines", headers=auth_headers)
        assert response.status_code == 200
        paracetamol = _find(response.json()["medicines"], "MED-PARACETAMOL-ORAL")
        assert paracetamol is not None
        assert paracetamol["approval_status"] == "APPROVED"
        assert paracetamol["dosage_information"] is None
        assert paracetamol["source"]["organization"]

    def test_patient_cannot_review_medicines(self, client, auth_headers):
        row = _medicine("MED-PARACETAMOL-ORAL")
        response = client.post(
            f"/admin/medicines/{row['pk']}/review",
            json={"decision": "APPROVED", "comments": None},
            headers=auth_headers,
        )
        assert response.status_code == 403

    def test_approval_requires_a_cited_source(self, client, doctor_headers):
        suffix = uuid.uuid4().hex[:6]
        created = client.post(
            "/admin/medicines",
            json={
                "medicine_id": f"MED-NOSOURCE-{suffix}",
                "generic_name": f"Uncited {suffix}",
                "active_ingredient": "Test ingredient",
                "condition_keys": ["headache"],
            },
            headers=doctor_headers,
        )
        assert created.status_code == 201, created.text
        pk = created.json()["id"]
        submitted = client.post(
            f"/admin/medicines/{pk}/submit-review", headers=doctor_headers)
        assert submitted.status_code == 422  # no official source URL
        response = client.post(
            f"/admin/medicines/{pk}/review",
            json={"decision": "APPROVED", "comments": None},
            headers=doctor_headers,
        )
        assert response.status_code == 422

    def test_doctor_approval_and_audit_logging(
            self, client, doctor_headers, doctor_account):
        from backend.database.tables import AuditLog, MedicineReview

        _approve(client, doctor_headers, "MED-PARACETAMOL-ORAL")
        row = _medicine("MED-PARACETAMOL-ORAL")
        with _db() as db:
            reviews = db.query(MedicineReview).filter(
                MedicineReview.medicine_id == row["pk"]).all()
            assert reviews, "review history must be stored"
            latest = reviews[-1]
            assert latest.new_status == "APPROVED"
            assert latest.reviewer_id == doctor_account["id"]
            entry = db.query(type(latest)).first()  # keep session simple
            logs = db.query(AuditLog).filter(
                AuditLog.action == audit.ACTION_MEDICINE_REVIEWED,
                AuditLog.resource_id == str(row["pk"]),
            ).all()
            assert logs, "review must be audited"
            metadata = json.loads(logs[-1].event_metadata or "{}")
            assert metadata.get("new_status") == "APPROVED"
            assert "comments" not in metadata  # metadata only

    def test_rejected_medicine_is_not_patient_visible(self, client, doctor_headers):
        _force_status("MED-SALINE-NASAL", "PENDING_CLINICAL_REVIEW")
        row = _medicine("MED-SALINE-NASAL")
        response = client.post(
            f"/admin/medicines/{row['pk']}/review",
            json={"decision": "REJECTED", "comments": "Source needs re-verification."},
            headers=doctor_headers,
        )
        assert response.status_code == 200
        assert response.json()["new_status"] == "REJECTED"
        with _db() as db:
            from backend.database.tables import MedicineEntry

            entry = db.query(MedicineEntry).filter(
                MedicineEntry.id == row["pk"]).first()
            assert entry.approval_status == "REJECTED"


class TestPatientSafetyChecks:
    def test_patient_allergy_detection(self, client, auth_headers, doctor_headers):
        _approve(client, doctor_headers, "MED-PARACETAMOL-ORAL")
        data = _assess(client, auth_headers, ["headache"], allergies="paracetamol")
        item = _find(data["medicine_guidance"]["not_suggested"], "MED-PARACETAMOL-ORAL")
        assert item is not None
        assert item["status"] == "CONTRAINDICATED"
        assert any(check["kind"] == "ALLERGY" for check in item["safety_checks"])
        assert _find(data["medicine_guidance"]["options"], "MED-PARACETAMOL-ORAL") is None

    def test_contraindication_detection(self, client, auth_headers, doctor_headers):
        _approve(client, doctor_headers, "MED-PARACETAMOL-ORAL")
        data = _assess(
            client, auth_headers, ["headache"],
            existing_conditions="chronic liver disease",
        )
        item = _find(data["medicine_guidance"]["not_suggested"], "MED-PARACETAMOL-ORAL")
        assert item is not None
        assert any(check["kind"] == "CONTRAINDICATION" for check in item["safety_checks"])

    def test_missing_patient_information_is_not_guessed(
            self, client, auth_headers, doctor_headers):
        _approve(client, doctor_headers, "MED-PARACETAMOL-ORAL")
        response = client.post(
            "/clinical/health-guidance/assess",
            json={"canonical_symptoms": ["headache"]},
            headers=auth_headers,
        )
        assert response.status_code == 200
        data = response.json()
        item = _find(data["medicine_guidance"]["not_assessed"], "MED-PARACETAMOL-ORAL")
        assert item is not None
        assert item["status"] == "INSUFFICIENT_INFORMATION"
        fields = {gap["field"] for gap in item["missing_information"]}
        assert {"age", "allergies", "existing_conditions", "current_medications"} <= fields
        assert data["patient_safety"]["information_used"]["age"] is None

    def test_drug_interaction_warning(self, client, auth_headers, doctor_headers):
        _approve(client, doctor_headers, "MED-PARACETAMOL-ORAL")
        data = _assess(
            client, auth_headers, ["headache"], current_medications="warfarin")
        item = _find(data["medicine_guidance"]["not_suggested"], "MED-PARACETAMOL-ORAL")
        assert item is not None
        assert item["status"] == "INTERACTION_RISK"
        assert any(check["kind"] == "INTERACTION" for check in item["safety_checks"])

    def test_pediatric_safety(self, client, auth_headers, doctor_headers):
        _approve(client, doctor_headers, "MED-PARACETAMOL-ORAL")
        data = _assess(
            client, auth_headers, ["headache"],
            age=8, sex="male", weight_kg=25,
        )
        item = _find(data["medicine_guidance"]["not_suggested"], "MED-PARACETAMOL-ORAL")
        assert item is not None
        assert any(check["kind"] == "AGE" for check in item["safety_checks"])
        assert _find(data["medicine_guidance"]["options"], "MED-PARACETAMOL-ORAL") is None

    def test_pregnancy_status_missing_is_reported(
            self, client, auth_headers, doctor_headers):
        _approve(client, doctor_headers, "MED-PARACETAMOL-ORAL")
        data = _assess(
            client, auth_headers, ["headache"],
            sex="female", pregnant=None, breastfeeding=None,
        )
        item = _find(data["medicine_guidance"]["not_assessed"], "MED-PARACETAMOL-ORAL")
        assert item is not None
        assert "pregnancy_status" in {
            gap["field"] for gap in item["missing_information"]}

    def test_pregnancy_precaution_is_returned(
            self, client, auth_headers, doctor_headers):
        _approve(client, doctor_headers, "MED-PARACETAMOL-ORAL")
        data = _assess(
            client, auth_headers, ["headache"],
            sex="female", pregnant=True, breastfeeding=False,
        )
        option = _find(data["medicine_guidance"]["options"], "MED-PARACETAMOL-ORAL")
        assert option is not None
        assert "pregnan" in option["pregnancy_precaution"].lower()
        assert option["dosage"] is None

    def test_emergency_red_flag_suppresses_medicine(
            self, client, auth_headers, doctor_headers):
        _approve(client, doctor_headers, "MED-PARACETAMOL-ORAL")
        response = client.post(
            "/clinical/health-guidance/assess",
            json={"text": "chest pain and difficulty breathing", **_full_context()},
            headers=auth_headers,
        )
        assert response.status_code == 200
        data = response.json()
        assert data["emergency"]["required"] is True
        assert data["emergency_first"] is True
        assert data["medicine_guidance"]["status"] == "WITHHELD_FOR_EMERGENCY"
        assert data["medicine_guidance"]["options"] == []

    def test_antibiotic_is_never_suggested(
            self, client, auth_headers, doctor_headers):
        suffix = uuid.uuid4().hex[:6]
        source = _medicine("MED-PARACETAMOL-ORAL")["source_id"]
        created = client.post(
            "/admin/medicines",
            json={
                "medicine_id": f"MED-AMOX-{suffix}",
                "generic_name": f"Amoxicillin {suffix}",
                "active_ingredient": "Amoxicillin",
                "condition_keys": ["common_cold"],
                "approved_usage": "Antibiotic - never appropriate for an uncomplicated viral cold.",
                "source_id": source,
                "source_organization": "Test source",
                "official_source_url": "https://example.org/source",
                "required_context": ["age"],
                "is_antibiotic": True,
            },
            headers=doctor_headers,
        )
        assert created.status_code == 201, created.text
        pk = created.json()["id"]
        assert client.post(
            f"/admin/medicines/{pk}/submit-review", headers=doctor_headers
        ).status_code == 200
        approved = client.post(
            f"/admin/medicines/{pk}/review",
            json={"decision": "APPROVED", "comments": "Approved for exclusion test."},
            headers=doctor_headers,
        )
        assert approved.status_code == 200, approved.text

        data = _assess(client, auth_headers, ["runny nose", "sneezing"])
        item = _find(data["medicine_guidance"]["not_suggested"], f"MED-AMOX-{suffix}")
        assert item is not None
        assert item["status"] == "NOT_SUGGESTED"
        assert any(check["kind"] == "POLICY" for check in item["safety_checks"])
        assert item["generic_name"] not in {
            option["generic_name"] for option in data["medicine_guidance"]["options"]
        }


class TestDosageSafety:
    def test_unverified_dosage_cannot_be_approved(self, client, doctor_headers):
        suffix = uuid.uuid4().hex[:6]
        source = _medicine("MED-PARACETAMOL-ORAL")["source_id"]
        created = client.post(
            "/admin/medicines",
            json={
                "medicine_id": f"MED-DOSE-{suffix}",
                "generic_name": f"Dose Test {suffix}",
                "active_ingredient": "Test ingredient",
                "condition_keys": ["headache"],
                "source_id": source,
                "official_source_url": "https://example.org/dose-source",
                "dosage_information": "500 mg every 6 hours",
                "dosage_verified": False,
            },
            headers=doctor_headers,
        )
        assert created.status_code == 201, created.text
        pk = created.json()["id"]
        client.post(f"/admin/medicines/{pk}/submit-review", headers=doctor_headers)
        response = client.post(
            f"/admin/medicines/{pk}/review",
            json={"decision": "APPROVED", "comments": None},
            headers=doctor_headers,
        )
        assert response.status_code == 422
        assert "verified" in response.json()["detail"].lower()

    def test_dosage_is_withheld_even_if_status_is_forced(self, client, auth_headers):
        """Defence in depth: an APPROVED row with unverified dose still shows none."""
        from backend.database.tables import MedicineEntry

        suffix = uuid.uuid4().hex[:6]
        with _db() as db:
            entry = MedicineEntry(
                medicine_id=f"MED-FORCED-{suffix}",
                generic_name=f"Forced Dose {suffix}",
                active_ingredient="Test ingredient",
                approval_status="APPROVED",
                dosage_information="1000 mg now",
                dosage_verified=False,
                active=True,
                source_id=_medicine("MED-PARACETAMOL-ORAL")["source_id"],
                official_source_url="https://example.org/forced",
            )
            db.add(entry)
            db.commit()
            pk = entry.id
            # Link it to the headache condition so it would otherwise appear.
            from backend.database.tables import MedicineConditionLink, SupportedCondition

            condition = db.query(SupportedCondition).filter(
                SupportedCondition.condition_key == "headache").first()
            db.add(MedicineConditionLink(medicine_id=pk, condition_id=condition.id))
            db.commit()

        try:
            response = client.get(
                "/clinical/health-guidance/medicines", headers=auth_headers)
            item = _find(response.json()["medicines"], f"MED-FORCED-{suffix}")
            assert item is not None
            assert item["dosage_information"] is None
            assert "no dose" in item["dosage_note"].lower()
        finally:
            # A leaked APPROVED entry would appear in later assessments.
            from backend.database.tables import MedicineConditionLink

            with _db() as db:
                db.query(MedicineConditionLink).filter(
                    MedicineConditionLink.medicine_id == pk).delete()
                db.query(MedicineEntry).filter(
                    MedicineEntry.id == pk).delete()
                db.commit()

    def test_no_seeded_medicine_contains_a_dose(self):
        from backend.database.tables import MedicineEntry

        with _db() as db:
            rows = db.query(MedicineEntry).filter(
                MedicineEntry.medicine_id.in_(
                    ["MED-PARACETAMOL-ORAL", "MED-SALINE-NASAL"])).all()
            assert rows
            assert all(row.dosage_information is None for row in rows)
            assert all(row.dosage_verified is False for row in rows)


# ======================================================================
# MediMind 9.3 - symptom variants, personalization, validation, priority
# ======================================================================

VARIANTS = [
    ("blocked nose", "nasal congestion"),
    ("watery nose", "runny nose"),
    ("mild cough", "cough"),
    ("high temperature", "fever"),
    ("feeling feverish", "fever"),
    ("chills", "chills"),
    ("body pain", "body ache"),
    ("weakness", "weakness"),
    ("head pain", "headache"),
    ("heavy head", "headache"),
    ("pain around forehead", "headache"),
    ("throat pain", "sore throat"),
    ("difficulty swallowing", "difficulty swallowing"),
    ("throat irritation", "sore throat"),
]


class TestSymptomVariants93:
    @pytest.mark.parametrize("text,canonical", VARIANTS)
    def test_variant_maps_to_existing_canonical(self, text, canonical):
        from nlp.symptom_extractor import load_symptom_vocabulary
        from nlp.symptom_normalizer import normalize_symptoms

        result = normalize_symptoms(text)
        assert result["recognized"] == [canonical]
        # The target must be an existing dataset concept, not a new symptom.
        assert canonical in load_symptom_vocabulary()

    @pytest.mark.parametrize("text,canonical", VARIANTS[:6])
    def test_legacy_extractor_agrees(self, text, canonical):
        from nlp.symptom_extractor import extract_symptoms

        assert canonical in extract_symptoms(text)

    def test_variants_do_not_create_duplicates(self):
        from nlp.symptom_normalizer import normalize_symptoms

        result = normalize_symptoms("runny nose and a watery nose")
        assert result["recognized"] == ["runny nose"]

    def test_variant_match_is_explained(self):
        from nlp.symptom_normalizer import normalize_symptoms

        result = normalize_symptoms("i have a blocked nose")
        assert result["variants_found"]
        assert result["variants_found"][0]["method"] == "variant_map"

    def test_negated_variant_is_not_reported(self):
        from nlp.symptom_normalizer import normalize_symptoms

        assert "nasal congestion" not in normalize_symptoms(
            "no blocked nose")["recognized"]

    def test_cold_variants_produce_common_cold_guidance(
            self, client, auth_headers):
        response = client.post(
            "/clinical/health-guidance/assess",
            json={"text": "blocked nose, sneezing and mild cough"},
            headers=auth_headers,
        )
        assert response.status_code == 200, response.text
        data = response.json()
        assert "nasal congestion" in data["recognized_symptoms"]
        keys = {row["condition_key"] for row in data["matched_conditions"]}
        assert "common_cold" in keys
        assert len(data["healthcare_suggestions"]) > 0


class TestPersonalization93:
    def test_personalization_is_between_advice_and_medicine(
            self, client, auth_headers):
        data = _assess(client, auth_headers, ["runny nose", "sneezing"])
        keys = list(data.keys())
        assert keys.index("healthcare_suggestions") < keys.index("personalized_advice")
        assert keys.index("personalized_advice") < keys.index("medicine_guidance")

    def test_missing_information_limits_personalization(
            self, client, auth_headers):
        response = client.post(
            "/clinical/health-guidance/assess",
            json={"canonical_symptoms": ["headache"]},
            headers=auth_headers,
        )
        data = response.json()
        personal = data["personalization"]
        assert personal["limited"] is True
        fields = {gap["field"] for gap in personal["missing_information"]}
        assert {"age", "duration", "allergies", "existing_conditions",
                "current_medications"} <= fields
        assert "limited" in personal["summary"].lower()

    def test_complete_information_removes_the_limit(
            self, client, auth_headers):
        data = _assess(
            client, auth_headers, ["runny nose", "sneezing"],
            duration="2 days", severity="mild", weight_kg=70,
        )
        assert data["personalization"]["limited"] is False
        assert "duration" in data["personalization"]["information_used"]
        assert data["personalization"]["duration_days"] == 2

    def test_long_cold_duration_is_escalated(self, client, auth_headers):
        data = _assess(
            client, auth_headers, ["runny nose", "sneezing"], duration="12 days")
        text = " ".join(item["text"] for item in data["personalized_advice"])
        assert "10 days" in text
        assert "doctor" in text.lower() or "medical advice" in text.lower()

    def test_long_fever_duration_is_escalated(self, client, auth_headers):
        data = _assess(client, auth_headers, ["fever"], duration="4 days")
        text = " ".join(item["text"] for item in data["personalized_advice"])
        assert "fever" in text.lower()
        assert "4 days" in text or "doctor" in text.lower()

    def test_child_advice_is_age_specific(self, client, auth_headers):
        data = _assess(
            client, auth_headers, ["runny nose", "sneezing"],
            age=0, sex="male", weight_kg=None,
        )
        text = " ".join(item["text"] for item in data["personalized_advice"]).lower()
        assert "honey" in text
        assert "under 16" in text

    def test_pregnancy_is_reflected(self, client, auth_headers):
        data = _assess(
            client, auth_headers, ["headache"],
            sex="female", pregnant=True, breastfeeding=False,
        )
        text = " ".join(item["text"] for item in data["personalized_advice"]).lower()
        assert "pregnant" in text
        assert "pregnancy_status" in data["personalization"]["information_used"]

    def test_liver_and_kidney_are_reflected(self, client, auth_headers):
        data = _assess(
            client, auth_headers, ["headache"],
            liver_problems=True, kidney_problems=True,
        )
        text = " ".join(item["text"] for item in data["personalized_advice"]).lower()
        assert "liver" in text
        assert "kidney" in text

    def test_duration_parser_is_conservative(self):
        from backend.services.health_guidance import parse_duration_days

        assert parse_duration_days("2 days") == 2
        assert parse_duration_days("two weeks") == 14
        assert parse_duration_days("about a month") == 30
        assert parse_duration_days("since yesterday") is None
        assert parse_duration_days(None) is None


class TestMedicineValidation93:
    def test_both_entries_pass_evidence_completeness(
            self, client, doctor_headers):
        response = client.get("/admin/medicines", headers=doctor_headers)
        assert response.status_code == 200
        rows = {row["medicine_id"]: row for row in response.json()["medicines"]}
        for code in ("MED-PARACETAMOL-ORAL", "MED-SALINE-NASAL"):
            validation = rows[code]["clinical_validation"]
            assert validation["status"] == "PASS"
            assert validation["checks_passed"] == validation["checks_total"]
            assert validation["checks_total"] >= 12

    def test_entries_record_all_required_safety_fields(self):
        from backend.database.tables import (
            MedicineContraindication, MedicineEntry,
        )

        with _db() as db:
            for code in ("MED-PARACETAMOL-ORAL", "MED-SALINE-NASAL"):
                row = db.query(MedicineEntry).filter(
                    MedicineEntry.medicine_id == code).first()
                assert row.source_id is not None
                assert row.official_source_url.startswith("https://")
                assert row.evidence_publication_date is not None
                assert row.allergy_warnings_json
                assert row.contraindications_json
                assert row.interaction_warnings_json
                assert row.pregnancy_precaution
                assert row.breastfeeding_precaution
                assert row.liver_precaution
                assert row.kidney_precaution
                assert row.age_restriction
                assert row.dosage_information is None
                assert row.dosage_verified is False
                assert db.query(MedicineContraindication).filter(
                    MedicineContraindication.medicine_id == row.id).count() >= 1

    def test_seed_never_auto_approves(self):
        from backend.database.medicine_seed import MEDICINE_SEEDS

        codes = {seed["medicine_id"] for seed in MEDICINE_SEEDS}
        assert codes == {"MED-PARACETAMOL-ORAL", "MED-SALINE-NASAL"}
        assert all(seed.get("approval_status") is None for seed in MEDICINE_SEEDS)
        assert all("dosage_information" not in seed for seed in MEDICINE_SEEDS)

    def test_validation_reports_a_gap_for_a_missing_url(
            self, client, doctor_headers):
        suffix = uuid.uuid4().hex[:6]
        created = client.post(
            "/admin/medicines",
            json={
                "medicine_id": f"MED-NOURL-{suffix}",
                "generic_name": f"No URL {suffix}",
                "active_ingredient": "Test ingredient",
                "condition_keys": ["headache"],
            },
            headers=doctor_headers,
        )
        assert created.status_code == 201, created.text
        validation = created.json()["clinical_validation"]
        assert validation["status"] == "ATTENTION_REQUIRED"
        failed = {c["key"] for c in validation["checks"] if not c["passed"]}
        assert "official_source_url" in failed
        assert "registered_source" in failed


class TestEmergencyPriority93:
    EMERGENCIES = [
        {"text": "severe difficulty breathing", "severity": "severe"},
        {"text": "chest pain"},
        {"text": "confusion"},
        {"text": "severe dehydration"},
        {"text": "sudden severe headache"},
        {"text": "fever and confusion"},
        {"text": "fever with a stiff neck"},
        {"text": "I cannot breathe"},
    ]

    @pytest.mark.parametrize("payload", EMERGENCIES)
    def test_emergency_always_wins(
            self, client, auth_headers, doctor_headers, payload):
        _approve(client, doctor_headers, "MED-PARACETAMOL-ORAL")
        response = client.post(
            "/clinical/health-guidance/assess",
            json={**payload, **_full_context()},
            headers=auth_headers,
        )
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["emergency"]["required"] is True
        assert data["emergency"]["messages"], "an explicit warning is required"
        medicine = data["medicine_guidance"]
        assert medicine["status"] == "WITHHELD_FOR_EMERGENCY"
        assert medicine["options"] == []
        assert medicine["not_assessed"] == []
        assert medicine["not_suggested"] == []
        keys = list(data.keys())
        assert keys[0] == "emergency_first"
        assert keys.index("emergency") < keys.index("healthcare_suggestions")

    def test_emergency_does_not_remove_healthcare_advice(
            self, client, auth_headers):
        data = _assess(client, auth_headers, ["fever", "confusion"])
        assert data["emergency"]["required"] is True
        assert data["healthcare_suggestions"], "advice must still be available"
        assert "urgent" in (data["emergency"]["instructions"] or "").lower()

    def test_moderate_fever_is_not_escalated_as_emergency(
            self, client, auth_headers):
        data = _assess(client, auth_headers, ["fever"], severity="mild")
        assert data["emergency"]["required"] is False

    def test_red_flag_rule_catalogue_includes_new_rules(self):
        from backend.services.red_flag_engine import rules_catalogue

        codes = {rule["rule_code"] for rule in rules_catalogue()}
        assert {"RF.CHEST.PAIN.ALONE", "RF.CONFUSION.NEW",
                "RF.DEHYDRATION.SEVERE", "RF.HEADACHE.SUDDEN",
                "RF.FEVER.CONFUSION"} <= codes


class TestAdminReview93:
    def test_patient_cannot_list_or_review(self, client, auth_headers):
        assert client.get("/admin/medicines", headers=auth_headers).status_code == 403
        row = _medicine("MED-PARACETAMOL-ORAL")
        assert client.get(
            f"/admin/medicines/{row['pk']}/history",
            headers=auth_headers).status_code == 403

    def test_approval_requires_verified_clinician_and_history_is_append_only(
            self, client, admin_headers, admin_account, doctor_account,
            doctor_headers):
        _force_status("MED-SALINE-NASAL", "PENDING_CLINICAL_REVIEW")
        row = _medicine("MED-SALINE-NASAL")

        # 9.4: administrator permissions are not clinical authority.
        denied = client.post(
            f"/admin/medicines/{row['pk']}/review",
            json={"decision": "APPROVED", "comments": "Admin attempt."},
            headers=admin_headers,
        )
        assert denied.status_code == 403
        assert "administrator permissions" in denied.json()["detail"].lower()

        response = client.post(
            f"/admin/medicines/{row['pk']}/review",
            json={"decision": "APPROVED", "comments": "Sources checked."},
            headers=doctor_headers,
        )
        assert response.status_code == 200, response.text
        assert response.json()["clinical_reviewer_verified"] is True
        history = client.get(
            f"/admin/medicines/{row['pk']}/history", headers=admin_headers)
        assert history.status_code == 200
        body = history.json()
        assert body["current_status"] == "APPROVED"
        assert body["count"] >= 1
        assert body["reviews"][0]["reviewer_id"] == doctor_account["id"]

        # Safety withdrawal remains an administrative action.
        retired = client.post(
            f"/admin/medicines/{row['pk']}/review",
            json={"decision": "RETIRED", "comments": "Superseded for test."},
            headers=admin_headers,
        )
        assert retired.status_code == 200, retired.text
        later = client.get(
            f"/admin/medicines/{row['pk']}/history", headers=admin_headers).json()
        assert later["count"] == body["count"] + 1
        assert later["current_status"] == "RETIRED"
        states = {(r["previous_status"], r["new_status"]) for r in later["reviews"]}
        assert ("PENDING_CLINICAL_REVIEW", "APPROVED") in states
        assert ("APPROVED", "RETIRED") in states

    def test_reject_and_retire_require_comments(self, client, doctor_headers):
        _force_status("MED-SALINE-NASAL", "PENDING_CLINICAL_REVIEW")
        row = _medicine("MED-SALINE-NASAL")
        rejected = client.post(
            f"/admin/medicines/{row['pk']}/review",
            json={"decision": "REJECTED", "comments": None},
            headers=doctor_headers,
        )
        assert rejected.status_code == 422
        approved = client.post(
            f"/admin/medicines/{row['pk']}/review",
            json={"decision": "APPROVED", "comments": "Checked."},
            headers=doctor_headers,
        )
        assert approved.status_code == 200, approved.text
        retired = client.post(
            f"/admin/medicines/{row['pk']}/review",
            json={"decision": "RETIRED", "comments": None},
            headers=doctor_headers,
        )
        assert retired.status_code == 422

    def test_review_actions_are_audited(self, client, doctor_headers):
        from backend.database.tables import AuditLog

        row = _medicine("MED-PARACETAMOL-ORAL")
        _force_status("MED-PARACETAMOL-ORAL", "PENDING_CLINICAL_REVIEW")
        approved = client.post(
            f"/admin/medicines/{row['pk']}/review",
            json={"decision": "APPROVED", "comments": "Audited."},
            headers=doctor_headers,
        )
        assert approved.status_code == 200, approved.text
        with _db() as db:
            logs = db.query(AuditLog).filter(
                AuditLog.action == audit.ACTION_MEDICINE_REVIEWED,
                AuditLog.resource_id == str(row["pk"]),
            ).all()
            assert logs
            metadata = json.loads(logs[-1].event_metadata or "{}")
            assert metadata["new_status"] == "APPROVED"
            assert "comments" not in metadata
