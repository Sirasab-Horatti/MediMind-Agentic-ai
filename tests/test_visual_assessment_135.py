"""MediMind 13.5 - visual result contract and gated medicine guidance.

These tests assert behaviour, not diagnosis:

  * the guidance block exposes structured findings (reported / denied /
    not assessed / unknown) for the visual dashboard;
  * a medicine is only shown when an APPROVED entry passes every safety
    check, and never with a generated dose;
  * pending entries, allergies and emergencies never produce a medicine
    recommendation;
  * no confidence, probability or ML label is present in the patient block.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from backend.database.tables import MedicineEntry


def _db():
    from backend.database import connection

    return connection.SessionLocal()


def _register(client) -> dict:
    suffix = uuid.uuid4().hex[:8]
    response = client.post(
        "/auth/register",
        json={
            "name": f"Visual User {suffix}",
            "email": f"v135-{suffix}@example.com",
            "password": "StrongPass123",
        },
    )
    assert response.status_code == 201, response.text
    return {
        "id": response.json()["user"]["id"],
        "headers": {"Authorization": f"Bearer {response.json()['access_token']}"},
    }


def _start(client, user, **payload):
    body = {
        "text": "I have a mild fever, headache and tiredness",
        "symptoms": ["mild fever", "headache", "fatigue"],
        "age": 30,
        "sex": "female",
        "severity": "mild",
        "duration": "1-2 days",
        **payload,
    }
    response = client.post("/assessment/start", json=body, headers=user["headers"])
    assert response.status_code == 200, response.text
    return response.json()


def _answer_all(client, user, session_id, answer="no"):
    state = client.get(
        f"/assessment/{session_id}", headers=user["headers"]).json()
    questions = state.get("questions") or []
    if not questions:
        return state
    response = client.post(
        f"/assessment/{session_id}/answers",
        json={"answers": {item["id"]: answer for item in questions}},
        headers=user["headers"],
    )
    assert response.status_code == 200, response.text
    return response.json()


def _skip_report(client, user, session_id):
    response = client.post(
        f"/assessment/{session_id}/report/skip", headers=user["headers"])
    assert response.status_code == 200, response.text
    return response.json()


def _finalize(client, user, session_id):
    response = client.post(
        f"/assessment/{session_id}/finalize", headers=user["headers"])
    assert response.status_code == 200, response.text
    return response.json()


def _finish(client, user, session_id):
    state = _answer_all(client, user, session_id)
    if state.get("stage") == "QUESTIONS":
        state = _answer_all(client, user, session_id)
    state = _skip_report(client, user, session_id)
    return _finalize(client, user, session_id), state


def _approve_paracetamol():
    db = _db()
    try:
        row = db.query(MedicineEntry).filter(
            MedicineEntry.medicine_id == "MED-PARACETAMOL-ORAL").one()
        row.approval_status = "APPROVED"
        row.reviewed_by = None
        row.reviewed_at = datetime.now(timezone.utc)
        db.commit()
    finally:
        db.close()


def _restore_paracetamol():
    db = _db()
    try:
        row = db.query(MedicineEntry).filter(
            MedicineEntry.medicine_id == "MED-PARACETAMOL-ORAL").one()
        row.approval_status = "PENDING_CLINICAL_REVIEW"
        row.reviewed_at = None
        db.commit()
    finally:
        db.close()


def _guidance(body) -> dict:
    guidance = (body.get("assessment") or {}).get("patient_guidance")
    assert guidance, "the result must include patient_guidance"
    return guidance


class TestVisualResultContract:
    def test_structured_findings_distinguish_each_state(self, client):
        user = _register(client)
        started = _start(client, user)
        final, _ = _finish(client, user, started["session_id"])
        guidance = _guidance(final)

        assert guidance["category"] == "MILD_LOW_CONCERN"
        assert guidance["next_step_short"] == "Monitor your symptoms at home"

        findings = guidance["findings"]
        assert any("fever" in item for item in findings["reported_symptoms"])
        assert findings["warning_state"] == "DENIED"
        assert "difficulty breathing" in findings["explicitly_denied"]
        assert findings["duration_days"] == 2
        assert findings["severity"] == "mild"
        # Nothing is invented: only what the patient supplied is reported.
        assert "chest pain" not in findings["reported_symptoms"]
        assert any(
            "exact cause" in item.lower()
            for item in findings["unknown"]
        )

    def test_skipped_warning_questions_are_not_assessed(self, client):
        user = _register(client)
        started = _start(client, user)
        state = client.get(
            f"/assessment/{started['session_id']}", headers=user["headers"]).json()
        ids = {item["id"] for item in state.get("questions") or []}
        response = client.post(
            f"/assessment/{started['session_id']}/answers",
            json={"answers": {}, "skipped": sorted(ids)},
            headers=user["headers"],
        )
        assert response.status_code == 200, response.text
        _skip_report(client, user, started["session_id"])
        final = _finalize(client, user, started["session_id"])
        guidance = _guidance(final)

        assert guidance["category"] != "MILD_LOW_CONCERN"
        assert guidance["findings"]["warning_state"] == "NOT_ASSESSED"
        assert guidance["findings"]["not_assessed_warning_signs"]

    def test_no_confidence_or_probability_is_exposed(self, client):
        user = _register(client)
        started = _start(client, user)
        final, _ = _finish(client, user, started["session_id"])
        guidance = _guidance(final)

        assert guidance["no_probability"] is True
        assert guidance["not_a_diagnosis"] is True
        dumped = json.dumps(guidance).lower()
        assert "confidence" not in dumped
        assert "%" not in dumped


class TestMedicineGuidance:
    def test_pending_entries_are_never_shown(self, client):
        # Other test modules may leave a seeded medicine approved; this test
        # is about the pending state, so put the entry back explicitly.
        _restore_paracetamol()
        user = _register(client)
        started = _start(client, user)
        final, _ = _finish(client, user, started["session_id"])
        medicine = _guidance(final)["medicine_guidance"]

        assert medicine["options"] == []
        assert medicine["allowed"] is False
        assert medicine["status"] == "UNDER_CLINICAL_REVIEW"
        assert "awaiting clinical review" in medicine["message"].lower()
        assert medicine["not_a_prescription"] is True

    def test_approved_entry_still_requires_every_safety_field(self, client):
        _approve_paracetamol()
        try:
            user = _register(client)
            started = _start(client, user)
            _skip_report(client, user, started["session_id"])
            client.post(
                f"/assessment/{started['session_id']}/history",
                json={
                    "allergies": [],
                    "conditions": [],
                    "medications": [],
                    "pregnancy": False,
                },
                headers=user["headers"],
            )
            final = _finalize(client, user, started["session_id"])
            medicine = _guidance(final)["medicine_guidance"]

            # Liver and kidney status are not collected by this workflow, so
            # suitability is honestly reported as unassessable.
            assert medicine["options"] == []
            assert medicine["status"] == "INSUFFICIENT_INFORMATION"
            labels = {item["label"] for item in medicine["missing_information"]}
            assert "Liver problems" in labels
            assert "Kidney problems" in labels
        finally:
            _restore_paracetamol()

    def test_emergency_withholds_medicine_and_keeps_urgency(self, client):
        user = _register(client)
        started = _start(
            client, user,
            text="I have severe chest pain and difficulty breathing",
            symptoms=["chest pain", "difficulty breathing"],
            severity="severe",
        )
        assert started["assessment_status"] == "EMERGENCY"
        guidance = started["assessment"]["patient_guidance"]
        assert guidance["category"] == "URGENT_MEDICAL_ATTENTION"
        medicine = guidance["medicine_guidance"]
        assert medicine["status"] == "WITHHELD_FOR_EMERGENCY"
        assert medicine["options"] == []
        assert "urgent care" in medicine["message"].lower()

    def test_allergy_removes_an_otherwise_approved_option(self, client):
        """Engine-level check: an explicit allergy match withholds the entry."""
        from backend.services import health_guidance

        _approve_paracetamol()
        db = _db()
        try:
            result = health_guidance.assess(
                db,
                canonical_symptoms=["fever", "headache"],
                age=30,
                sex="female",
                severity="mild",
                allergies=["paracetamol"],
                existing_conditions=[],
                current_medications=[],
                pregnant=False,
                liver_problems=False,
                kidney_problems=False,
            )
        finally:
            db.close()
            _restore_paracetamol()

        medicine = result["medicine_guidance"]
        assert medicine["allowed"] is True
        assert medicine["options"] == []
        assert medicine["not_suggested"], "the allergy match must be recorded"
        assert any(
            "allergy" in check["kind"].lower()
            for item in medicine["not_suggested"]
            for check in item["safety_checks"]
        )

    def test_fully_assessed_approved_entry_is_information_only(self, client):
        from backend.services import health_guidance

        _approve_paracetamol()
        db = _db()
        try:
            result = health_guidance.assess(
                db,
                canonical_symptoms=["fever", "headache"],
                age=30,
                sex="female",
                severity="mild",
                allergies=["none known"],
                existing_conditions=["none"],
                current_medications=["none"],
                pregnant=False,
                liver_problems=False,
                kidney_problems=False,
            )
        finally:
            db.close()
            _restore_paracetamol()

        medicine = result["medicine_guidance"]
        assert medicine["allowed"] is True
        assert medicine["options"], "an approved entry should be assessed"
        option = medicine["options"][0]
        assert option["generic_name"] == "Paracetamol"
        assert option["not_a_prescription"] is True
        # No dose is ever generated: it exists only if verified + approved.
        assert option["dosage"] is None
        assert "no dose" in option["dosage_note"].lower()
        assert "dose" in option["dosage_policy"].lower()
        assert result["not_a_prescription"] is True


class TestFourVisualCategories:
    """Phase 10: every colour-coded category is reachable and well formed."""

    def _finish_skipping(self, client, user, started):
        state = client.get(
            f"/assessment/{started['session_id']}", headers=user["headers"]).json()
        ids = sorted(item["id"] for item in state.get("questions") or [])
        client.post(
            f"/assessment/{started['session_id']}/answers",
            json={"answers": {}, "skipped": ids},
            headers=user["headers"],
        )
        _skip_report(client, user, started["session_id"])
        return _finalize(client, user, started["session_id"])

    def test_all_four_categories_render_the_full_contract(self, client):
        cases = [
            ({"severity": "moderate", "duration": "10 days"}, "answer",
             "MEDICAL_REVIEW_RECOMMENDED"),
            ({"symptoms": ["chest pain", "difficulty breathing"],
              "text": "I have severe chest pain and difficulty breathing",
              "severity": "severe", "duration": "1 day"}, "answer",
             "URGENT_MEDICAL_ATTENTION"),
            ({}, "answer", "MILD_LOW_CONCERN"),
            ({}, "skip", "MORE_INFORMATION_NEEDED"),
        ]
        seen = set()
        for payload, mode, expected in cases:
            user = _register(client)
            started = _start(client, user, **payload)
            if started["assessment_status"] == "EMERGENCY":
                final = started
            elif mode == "skip":
                final = self._finish_skipping(client, user, started)
            else:
                final, _ = _finish(client, user, started["session_id"])
            guidance = _guidance(final)

            assert guidance["category"] == expected
            seen.add(guidance["category"])
            for key in (
                "headline", "what_this_may_mean", "next_step_short",
                "findings", "medicine_guidance",
                "when_to_seek_medical_attention", "limitations",
            ):
                assert guidance.get(key), f"{expected} is missing {key}"
            # Emergency results have no self-care by design; the dashboard
            # shows emergency actions instead. Every other category must
            # carry concrete next steps.
            if expected != "URGENT_MEDICAL_ATTENTION":
                assert guidance["what_you_can_do"], expected
            # Colour is never a probability, and nothing is invented.
            dumped = json.dumps(guidance).lower()
            assert "confidence" not in dumped
            assert "%" not in dumped
            assert guidance["medicine_guidance"]["not_a_prescription"] is True
        assert seen == {
            "MILD_LOW_CONCERN", "MORE_INFORMATION_NEEDED",
            "MEDICAL_REVIEW_RECOMMENDED", "URGENT_MEDICAL_ATTENTION",
        }
