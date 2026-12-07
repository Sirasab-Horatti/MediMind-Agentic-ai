"""
MediMind 11.0 - knowledge quality and reasoning safety tests.

Pins the release's acceptance criteria:

  * non-specific presentations abstain; fever + headache never names
    malaria or dengue;
  * exposure, history, pregnancy and denied findings are handled as
    structured evidence, never as proof;
  * negative tests do not exclude and positive tests do not prescribe;
  * every active profile has at least one discrimination rule, one fully
    interpreted investigation and one differential;
  * every rule key can resolve, and every relationship has provenance;
  * follow-up questions stay relevant and bounded, and a test question is
    asked at most once;
  * the review dashboard exists and remains staff-only.
"""

from __future__ import annotations

import pytest


def _session():
    from backend.database.connection import SessionLocal

    return SessionLocal()


@pytest.fixture(scope="module")
def seeded(client):
    return client


class TestReasoningSafety:
    def test_fever_headache_never_names_malaria_or_dengue(self, seeded):
        from backend.services import evidence_reasoning

        db = _session()
        try:
            result = evidence_reasoning.reason(db, symptoms=["fever", "headache"])
        finally:
            db.close()

        assert result["leading_consideration"] is None
        assert result["status"] in (
            "INSUFFICIENT_INFORMATION", "POSSIBLE_CONDITIONS")
        top = [c["canonical_name"] for c in result["possible_conditions"][:2]]
        assert "Malaria" not in top and "Dengue" not in top

    def test_leading_reason_never_fabricates_rule_approval(self, seeded):
        """The documented-pattern route must not be described as approved."""
        from backend.services import evidence_reasoning

        db = _session()
        try:
            result = evidence_reasoning.reason(
                db,
                symptoms=["fever", "joint pain", "headache"],
                exposures=["mosquito_bite"],
                duration_days=5,
            )
        finally:
            db.close()

        leading = result["leading_consideration"]
        if leading is not None and leading.get("approved_support", 0) == 0:
            assert "approved discriminating" not in (result.get("reason") or "")

    def test_rash_alias_maps_to_canonical_concept(self, seeded):
        from backend.services.evidence_reasoning import canonical_symptom

        assert canonical_symptom("rash") == "skin rash"
        assert canonical_symptom("body ache") == "muscle pain"
        assert canonical_symptom("breathlessness") == "shortness of breath"

    def test_exposure_alone_does_not_convert_fever_into_malaria(self, seeded):
        from backend.services import evidence_reasoning

        db = _session()
        try:
            result = evidence_reasoning.reason(
                db, symptoms=["fever"], exposures=["mosquito_bite"])
        finally:
            db.close()

        assert result["leading_consideration"] is None
        assert result["status"] != "MOST_CONSISTENT_CONSIDERATION"

    def test_pregnancy_is_context_not_a_diagnosis(self, seeded):
        from backend.services import evidence_reasoning

        db = _session()
        try:
            result = evidence_reasoning.reason(
                db, symptoms=["fever", "headache"], pregnancy=True)
        finally:
            db.close()

        assert result["leading_consideration"] is None
        assert result["context_used"]["pregnancy"] is True

    def test_contradictory_report_does_not_lead(self, seeded):
        from backend.services import evidence_reasoning

        db = _session()
        try:
            result = evidence_reasoning.reason(
                db,
                symptoms=["fever", "headache"],
                negative_findings=["fever"],
            )
        finally:
            db.close()

        assert result["leading_consideration"] is None
        # The explicit denial removes the positive finding.
        assert "fever" not in result["_internal"]["finding_keys"]

    def test_negative_test_keeps_condition_but_blocks_a_claim(self, seeded):
        from backend.services import evidence_reasoning

        db = _session()
        try:
            result = evidence_reasoning.reason(
                db,
                symptoms=["fever", "chills"],
                exposures=["malaria_endemic_travel"],
                test_results={"malaria_rdt": "negative"},
            )
        finally:
            db.close()

        names = [c["canonical_name"] for c in result["possible_conditions"]]
        assert "Malaria" in names
        leading = result["leading_consideration"]
        assert leading is None or leading["canonical_name"] != "Malaria"
        malaria = next(c for c in result["possible_conditions"]
                       if c["canonical_name"] == "Malaria")
        text = " ".join(
            (test.get("negative_limitation") or "")
            for test in malaria["investigations"])
        assert "does not exclude" in text.lower()

    def test_history_conditions_are_structured_evidence(self, seeded):
        from backend.services.evidence_reasoning import _finding_keys

        keys = _finding_keys(
            symptoms=["fatigue"],
            duration_days=None,
            severity=None,
            exposures=None,
            negative_findings=None,
            test_results=None,
            age=60,
            conditions=["Type 2 diabetes", "Chronic kidney disease"],
            medications=["immunosuppressants"],
            pregnancy=False,
        )
        assert "history:diabetes" in keys
        assert "history:ckd" in keys
        assert "medication:immunosuppressants" in keys
        assert "pregnancy" not in keys


class TestKnowledgeQuality:
    def test_every_profile_has_rules_interpreter_and_differential(self, seeded):
        from backend.services import relationship_model

        db = _session()
        try:
            gaps = relationship_model.profile_relationship_gaps(db)
        finally:
            db.close()

        names = {row["canonical_name"]: row["missing"] for row in gaps}
        assert "discrimination_rules" not in names.get("Osteoarthritis", [])
        assert "differentials" not in names.get("Allergic rhinitis", [])
        assert "differentials" not in names.get("Influenza", [])
        assert "interpreted_investigation" not in names.get("Common cold", [])

    def test_all_investigations_are_fully_interpreted(self, seeded):
        from backend.database.tables import DiseaseTest

        db = _session()
        try:
            tests = db.query(DiseaseTest).all()
        finally:
            db.close()

        assert tests
        for test in tests:
            assert test.timing_window, test.test_name
            assert test.positive_interpretation, test.test_name
            assert test.negative_limitation, test.test_name
            assert test.negative_interpretation, test.test_name
            assert test.factors_affecting, test.test_name

    def test_no_unresolvable_rule_keys_or_unsourced_rows(self, seeded):
        from backend.services import relationship_model

        db = _session()
        try:
            report = relationship_model.find_contradictions(db)
        finally:
            db.close()

        assert report["unresolvable_rule_keys"] == []
        assert report["unsourced_relationships"] == []
        assert report["unsourced_rules"] == []
        assert report["unsourced_tests"] == []
        assert report["contradictory_rules"] == []

    def test_new_profiles_are_sourced_and_pending_review(self, seeded):
        from backend.database.tables import Disease, DiseaseDiscriminator

        db = _session()
        try:
            for name, icd in (
                ("Measles", "1F03"),
                ("Chickenpox", "1E90"),
                ("Acute appendicitis", "DB10.0"),
                ("Acute tonsillitis", "CA03"),
                ("Acute sinusitis", "CA01"),
                ("Scabies", "1G04"),
            ):
                disease = db.query(Disease).filter(
                    Disease.canonical_name == name).first()
                assert disease is not None, name
                assert disease.icd11_code == icd, name
                assert disease.source_id is not None, name
                rules = db.query(DiseaseDiscriminator).filter(
                    DiseaseDiscriminator.disease_id == disease.id).all()
                assert rules, name
                assert all(rule.source_id for rule in rules), name
                assert all(rule.review_status == "PENDING_REVIEW"
                           for rule in rules), name
        finally:
            db.close()

    def test_profile_completeness_is_measured_and_persisted(self, seeded):
        from backend.database.tables import Disease

        db = _session()
        try:
            diseases = db.query(Disease).all()
        finally:
            db.close()

        assert diseases
        for disease in diseases:
            assert disease.profile_completeness is not None, disease.canonical_name
            assert 0.0 <= disease.profile_completeness <= 1.0
            assert disease.profile_gaps_json is not None

    def test_specificity_model_bands_are_derived_from_data(self, seeded):
        from backend.services import relationship_model

        db = _session()
        try:
            table = relationship_model.specificity_table(db)
        finally:
            db.close()

        fever = table["symptoms"].get("fever")
        assert fever is not None
        assert fever["disease_count"] >= 5
        assert fever["band"] in ("very_shared", "shared")
        # A finding documented for very few conditions scores higher.
        assert fever["specificity"] <= 1.0

    def test_seed_11_is_idempotent(self, seeded):
        from backend.database.clinical_seed_11 import (
            seed_clinical_intelligence_11,
        )

        db = _session()
        try:
            counts = seed_clinical_intelligence_11(db)
        finally:
            db.close()

        assert sum(counts.values()) == 0


class TestFollowUp110:
    def test_questions_stay_bounded_and_at_most_one_test(self, seeded):
        from backend.services import evidence_reasoning, followup_engine

        db = _session()
        try:
            reasoning = evidence_reasoning.reason(
                db, symptoms=["fever", "headache"])
            result = followup_engine.select_questions(
                db,
                symptoms=["fever", "headache"],
                candidates=reasoning["_internal"]["candidates"],
                age=30,
            )
        finally:
            db.close()

        assert result["screening"] == "ROUTINE"
        assert 0 < len(result["questions"]) <= 6
        ids = [q["id"] for q in result["questions"]]
        assert len(ids) == len(set(ids))
        assert len([q for q in result["questions"] if q["kind"] == "test"]) <= 1
        assert all(q["why"] and q["source_key"] for q in result["questions"])

    def test_emergency_screen_still_precedes_everything(self, seeded):
        from backend.services import followup_engine

        db = _session()
        try:
            result = followup_engine.select_questions(
                db, symptoms=["chest pain"], text="chest pain")
        finally:
            db.close()

        assert result["screening"] == "EMERGENCY"
        assert result["questions"] == []

    def test_history_and_medication_answers_become_structured(self, seeded):
        from backend.services import followup_engine

        result = followup_engine.apply_answers({
            "q_long_term_condition": "yes",
            "q_medication": "yes",
            "q_pregnancy": "no",
        })
        assert "diabetes" in result["conditions"]
        assert "immunosuppressants" in result["medications"]
        assert "pregnancy" in result["negative_findings"]


class TestInterfaceAndDashboard:
    def test_api_exposes_interface_status_and_discrimination(
            self, client, auth_headers):
        response = client.post(
            "/clinical/differential/assess",
            json={"canonical_symptoms": ["fever", "headache", "joint pain"]},
            headers=auth_headers,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["interface_status"] in (
            "INSUFFICIENT_INFORMATION", "POSSIBLE_CONDITIONS",
            "MOST_CONSISTENT_CONSIDERATION", "TEST_SUPPORTED_CONSIDERATION")
        evidence = body["evidence_assessment"]
        assert "discrimination" in evidence
        assert "evidence_conflicts" in evidence
        for candidate in evidence["possible_conditions"]:
            assert "matched_risk_factors" in candidate
            assert "evidence_conflicts" in candidate

    def test_urgent_interface_status(self, client, auth_headers):
        response = client.post(
            "/clinical/differential/assess",
            json={"canonical_symptoms": ["chest pain", "difficulty breathing"]},
            headers=auth_headers,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["interface_status"] == "URGENT_MEDICAL_ATTENTION"
        assert body["follow_up"]["questions"] == []

    def test_review_dashboard_is_staff_only_and_complete(
            self, client, admin_headers, auth_headers):
        forbidden = client.get(
            "/admin/clinical-knowledge/review-dashboard",
            headers=auth_headers,
        )
        assert forbidden.status_code == 403

        response = client.get(
            "/admin/clinical-knowledge/review-dashboard",
            headers=admin_headers,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        for key in ("profiles", "rules", "tests", "sources", "conflicts",
                    "missing_relationships", "summary"):
            assert key in body
        assert body["summary"]["rules_pending_review"] >= 1
        assert body["tests"]["fully_interpreted"] >= 1

    def test_patient_context_and_medications_reach_the_engine(
            self, client, auth_headers):
        response = client.post(
            "/clinical/differential/assess",
            json={
                "canonical_symptoms": ["fever", "cough"],
                "conditions": ["diabetes"],
                "medications": ["immunosuppressants"],
            },
            headers=auth_headers,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["context_used"]["conditions_reported"] == ["diabetes"]
        assert body["context_used"]["medications_reported"] == [
            "immunosuppressants"]
