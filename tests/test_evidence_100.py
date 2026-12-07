"""
MediMind 10.0 - evidence-based clinical intelligence tests.

These tests pin the behaviour that matters clinically:

  * non-specific presentations must not produce a named condition;
  * a reported positive test supports a consideration but is never treatment;
  * a negative test is never treated as proof of absence;
  * an explicitly denied feature counts as negative evidence;
  * an unreviewed rule cannot support a leading consideration;
  * emergency screening runs before any ordinary question;
  * the existing 9.1 response contract is preserved.
"""

from __future__ import annotations

import pytest


def _session():
    # Imported inside the helper so the test engine swap always applies.
    from backend.database.connection import SessionLocal

    return SessionLocal()


@pytest.fixture(scope="module")
def seeded(client):
    """Starting the TestClient runs init_db(), which seeds the 10.0 batch."""
    return client


# ----------------------------------------------------------------------
# Reasoning engine
# ----------------------------------------------------------------------

class TestEvidenceReasoning:
    def test_fever_and_headache_abstains(self, seeded):
        from backend.services import evidence_reasoning

        db = _session()
        try:
            result = evidence_reasoning.reason(db, symptoms=["fever", "headache"])
        finally:
            db.close()

        assert result["status"] in ("INSUFFICIENT_INFORMATION", "POSSIBLE_CONDITIONS")
        assert result["insufficient_to_identify_likely_condition"] is True
        assert result["leading_consideration"] is None
        names = [c["canonical_name"] for c in result["possible_conditions"]]
        assert "Malaria" not in names[:1]
        assert "Dengue" not in names[:1]
        assert result["headline"] == "Insufficient information to identify a likely condition"

    def test_positive_test_is_evidence_not_treatment(self, seeded):
        from backend.services import evidence_reasoning

        db = _session()
        try:
            result = evidence_reasoning.reason(
                db,
                symptoms=["fever", "chills", "headache"],
                exposures=["malaria_endemic_travel"],
                duration_days=4,
                test_results={"malaria_rdt": "positive"},
            )
        finally:
            db.close()

        assert result["status"] == "TEST_SUPPORTED_CONSIDERATION"
        assert result["leading_consideration"]["canonical_name"] == "Malaria"
        assert "not a diagnosis" in result["leading_consideration"]["caveat"].lower()
        assert result["safety"]["no_treatment_advice"] is True

    def test_negative_test_does_not_exclude(self, seeded):
        from backend.services import evidence_reasoning

        db = _session()
        try:
            result = evidence_reasoning.reason(
                db,
                symptoms=["fever", "chills"],
                exposures=["malaria_endemic_travel"],
                duration_days=4,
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
        caveats = " ".join(
            (test.get("negative_limitation") or "")
            for test in malaria["investigations"]
        )
        assert "does not exclude" in caveats.lower()

    def test_explicit_denial_counts_as_negative_evidence(self, seeded):
        from backend.services import evidence_reasoning

        db = _session()
        try:
            result = evidence_reasoning.reason(
                db,
                symptoms=["vomiting", "nausea", "abdominal pain"],
                negative_findings=["diarrhea"],
            )
        finally:
            db.close()

        leading = result["leading_consideration"]
        assert leading is None or leading["canonical_name"] != "Acute gastroenteritis"

    def test_silence_is_not_treated_as_absence(self, seeded):
        from backend.services import evidence_reasoning

        db = _session()
        try:
            with_silence = evidence_reasoning.reason(db, symptoms=["fever"])
            with_denial = evidence_reasoning.reason(
                db, symptoms=["fever"], negative_findings=["rash"])
        finally:
            db.close()

        silent_dengue = next(
            (c for c in with_silence["possible_conditions"]
             if c["canonical_name"] == "Dengue"), None)
        denied_dengue = next(
            (c for c in with_denial["possible_conditions"]
             if c["canonical_name"] == "Dengue"), None)
        if denied_dengue is not None:
            assert "No rash reported" in " ".join(
                denied_dengue["not_supporting_findings"]) or "skin rash" in " ".join(
                denied_dengue["not_supporting_findings"])
        # Dengue may or may not be listed; what must not happen is an invented
        # denial when the user never denied anything.
        if silent_dengue is not None:
            assert not any(
                "skin rash" in str(item) for item in silent_dengue["not_supporting_findings"])

    def test_pending_rule_cannot_support_leading_verdict(self, seeded):
        from backend.database.tables import Disease, DiseaseDiscriminator
        from backend.services import evidence_reasoning

        db = _session()
        try:
            malaria = db.query(Disease).filter(
                Disease.canonical_name == "Malaria").first()
            rule = db.query(DiseaseDiscriminator).filter(
                DiseaseDiscriminator.disease_id == malaria.id,
                DiseaseDiscriminator.finding_key == "chills",
            ).first()
            assert rule is not None
            assert rule.review_status == "PENDING_REVIEW"

            before = evidence_reasoning.reason(
                db, symptoms=["fever", "headache", "chills"],
                exposures=["malaria_endemic_travel"], duration_days=4)
            assert before["status"] != "MOST_CONSISTENT_CONSIDERATION"

            rule.review_status = "APPROVED"
            db.flush()
            after = evidence_reasoning.reason(
                db, symptoms=["fever", "headache", "chills"],
                exposures=["malaria_endemic_travel"], duration_days=4)
            assert after["status"] == "MOST_CONSISTENT_CONSIDERATION"
            assert after["leading_consideration"]["canonical_name"] == "Malaria"
        finally:
            db.rollback()
            db.close()


# ----------------------------------------------------------------------
# Follow-up engine
# ----------------------------------------------------------------------

class TestFollowUpEngine:
    def test_emergency_screen_precedes_questions(self, seeded):
        from backend.services import followup_engine

        db = _session()
        try:
            result = followup_engine.select_questions(
                db, symptoms=["chest pain"], text="chest pain")
        finally:
            db.close()

        assert result["screening"] == "EMERGENCY"
        assert result["questions"] == []
        assert result["red_flags"]

    def test_questions_are_relevant_and_bounded(self, seeded):
        from backend.services import evidence_reasoning, followup_engine

        db = _session()
        try:
            reasoning = evidence_reasoning.reason(db, symptoms=["fever", "headache"])
            result = followup_engine.select_questions(
                db, symptoms=["fever", "headache"],
                candidates=reasoning["_internal"]["candidates"])
        finally:
            db.close()

        assert result["screening"] == "ROUTINE"
        assert 0 < len(result["questions"]) <= 6
        ids = [q["id"] for q in result["questions"]]
        assert len(ids) == len(set(ids))
        # Never ask about a symptom already reported.
        assert all(q["key"] != "fever" for q in result["questions"])
        # Safety questions never take the whole list.
        assert len([q for q in result["questions"]
                    if q["kind"] == "red_flag"]) <= 2
        assert all(q["why"] and q["source_key"] for q in result["questions"])

    def test_answers_become_structured_findings(self, seeded):
        from backend.services import followup_engine

        result = followup_engine.apply_answers({
            "q_fever_duration": "5",
            "q_chills": "yes",
            "q_travel": "yes",
            "q_rash": "no",
            "q_test_malaria": "positive",
            "not_a_question": "yes",
        })

        assert result["duration_days"] == 5
        assert "chills" in result["symptoms"]
        assert "malaria_endemic_travel" in result["exposures"]
        assert "skin rash" in result["negative_findings"]
        assert result["test_results"]["malaria_rdt"] == "positive"
        assert "not_a_question" in result["ignored"]
        assert result["escalate"] is False

    def test_red_flag_answer_escalates(self, seeded):
        from backend.services import followup_engine

        result = followup_engine.apply_answers({"q_breathing": "yes"})
        assert result["escalate"] is True
        assert "difficulty breathing" in result["symptoms"]


# ----------------------------------------------------------------------
# API contract
# ----------------------------------------------------------------------

class TestEvidenceAPI:
    def test_assessment_exposes_verdict_without_probability(self, client, auth_headers):
        response = client.post(
            "/clinical/differential/assess",
            json={"text": "fever and headache"},
            headers=auth_headers,
        )
        assert response.status_code == 200, response.text
        body = response.json()

        # 9.1 contract preserved
        assert body["not_a_diagnosis"] is True
        assert body["possible_conditions"]
        assert body["recognized_symptoms"]["canonical"]

        evidence = body["evidence_assessment"]
        assert evidence["status"] in ("INSUFFICIENT_INFORMATION", "POSSIBLE_CONDITIONS")
        assert evidence["insufficient_to_identify_likely_condition"] is True
        assert evidence["leading_consideration"] is None
        assert "probability" not in evidence["headline"].lower()
        assert body["model"]["top_match_used_for_verdict"] is False

    def test_test_result_drives_test_supported_status(self, client, auth_headers):
        response = client.post(
            "/clinical/differential/assess",
            json={
                "canonical_symptoms": ["fever", "chills", "headache"],
                "exposures": ["malaria_endemic_travel"],
                "duration_days": 4,
                "test_results": {"malaria_rdt": "positive"},
            },
            headers=auth_headers,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["assessment_status"] == "TEST_SUPPORTED_CONSIDERATION"
        assert body["evidence_assessment"]["leading_consideration"][
            "canonical_name"] == "Malaria"

    def test_answers_are_applied_through_the_api(self, client, auth_headers):
        response = client.post(
            "/clinical/differential/assess",
            json={
                "canonical_symptoms": ["fever", "headache"],
                "answers": {
                    "q_chills": "yes",
                    "q_travel": "yes",
                    "q_fever_duration": "5",
                },
            },
            headers=auth_headers,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert set(body["follow_up_answers_applied"]) >= {
            "q_chills", "q_travel", "q_fever_duration"}
        assert "malaria_endemic_travel" in body["context_used"]["exposures"]
        assert body["context_used"]["duration_days"] == 5
        # Still not a diagnosis, even with the extra context.
        assert body["not_a_diagnosis"] is True

    def test_emergency_follow_up_returns_no_questions(self, client, auth_headers):
        response = client.post(
            "/clinical/differential/assess",
            json={"canonical_symptoms": ["chest pain", "difficulty breathing"]},
            headers=auth_headers,
        )
        body = response.json()
        assert body["urgent_warning"] is True
        assert body["follow_up"]["screening"] == "EMERGENCY"
        assert body["follow_up"]["questions"] == []


# ----------------------------------------------------------------------
# Review gate endpoints + knowledge integrity
# ----------------------------------------------------------------------

class TestReviewGate:
    def test_queue_reports_pending_rules(self, client, admin_headers):
        response = client.get(
            "/admin/clinical-knowledge/review-queue", headers=admin_headers)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["rules"]["total"] >= 70
        assert body["rules"]["pending_review"] >= 1
        assert body["profiles"]["total"] >= 41

    def test_admin_cannot_approve_clinical_rule(self, client, admin_headers):
        listing = client.get(
            "/admin/clinical-knowledge/discriminators?status=PENDING_REVIEW",
            headers=admin_headers,
        ).json()
        rule_id = listing["rules"][0]["id"]
        response = client.post(
            f"/admin/clinical-knowledge/discriminators/{rule_id}/review",
            json={"decision": "APPROVE", "note": "admin attempt"},
            headers=admin_headers,
        )
        assert response.status_code == 403

    def test_verified_doctor_can_approve_and_it_is_audited(
            self, client, doctor_headers, admin_headers):
        listing = client.get(
            "/admin/clinical-knowledge/discriminators?status=PENDING_REVIEW",
            headers=doctor_headers,
        ).json()
        rule = next(r for r in listing["rules"] if r["source"])
        response = client.post(
            f"/admin/clinical-knowledge/discriminators/{rule['id']}/review",
            json={"decision": "APPROVE", "note": "Reviewed against cited guidance"},
            headers=doctor_headers,
        )
        assert response.status_code == 200, response.text
        assert response.json()["review_status"] == "APPROVED"

        # Restore so ordering never affects other tests.
        client.post(
            f"/admin/clinical-knowledge/discriminators/{rule['id']}/review",
            json={"decision": "PENDING_REVIEW"},
            headers=doctor_headers,
        )

    def test_patient_cannot_read_review_queue(self, client, auth_headers):
        response = client.get(
            "/admin/clinical-knowledge/review-queue", headers=auth_headers)
        assert response.status_code == 403


class TestKnowledgeIntegrity:
    def test_malaria_profile_is_sourced_and_interpreted(self, seeded):
        from backend.database.tables import (
            Disease,
            DiseaseDiscriminator,
            DiseaseTest,
        )

        db = _session()
        try:
            malaria = db.query(Disease).filter(
                Disease.canonical_name == "Malaria").first()
            assert malaria is not None
            assert malaria.icd11_code == "1F4Z"
            assert malaria.source_id is not None

            tests = db.query(DiseaseTest).filter(
                DiseaseTest.disease_id == malaria.id).all()
            keys = {test.test_key for test in tests}
            assert {"malaria_rdt", "blood_smear"} <= keys
            for test in tests:
                assert test.timing_window
                assert test.positive_interpretation
                assert "does not exclude" in (test.negative_limitation or "").lower()

            rules = db.query(DiseaseDiscriminator).filter(
                DiseaseDiscriminator.disease_id == malaria.id).all()
            assert len(rules) >= 5
            assert all(rule.source_id for rule in rules)
            assert all(rule.review_status == "PENDING_REVIEW" for rule in rules)
        finally:
            db.close()

    def test_seeding_is_idempotent(self, seeded):
        from backend.database.clinical_seed_10 import seed_clinical_intelligence_10
        from backend.database.tables import Disease, DiseaseDiscriminator

        db = _session()
        try:
            before = (db.query(Disease).count(), db.query(DiseaseDiscriminator).count())
            counts = seed_clinical_intelligence_10(db)
            after = (db.query(Disease).count(), db.query(DiseaseDiscriminator).count())
        finally:
            db.close()

        assert before == after
        assert sum(counts.values()) == 0

    def test_coverage_and_quality_audit(self, client, admin_headers):
        response = client.get(
            "/admin/clinical-knowledge/quality-audit", headers=admin_headers)
        assert response.status_code == 200, response.text
        body = response.json()
        evidence = body["evidence"]
        coverage = evidence["coverage"]
        assert coverage["totals"]["diseases"] >= 41
        assert coverage["totals"]["complete_profiles"] >= 1
        assert evidence["quality"]["totals"]["rules"] >= 70
        assert evidence["ml_coverage"]["ml_classes"] == 66
        assert evidence["ml_coverage"]["labels_without_profile"] >= 0
