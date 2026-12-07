"""
MediMind 13.4 - patient-friendly guidance and adaptive questions.

These tests use the isolated test database from ``conftest``. They verify
behaviour, not wording drift: the six guidance sections always exist, a
"mild" label needs an answered safety screen, emergency screening wins,
question counts stay bounded, and no medicine or dose is ever generated.
"""

from __future__ import annotations

import json
import re

from backend.database.connection import SessionLocal
from backend.services import followup_engine, patient_guidance

DISEASE_NAMES = [
    "malaria", "dengue", "typhoid", "influenza", "covid", "pneumonia",
    "tuberculosis", "meningitis", "chikungunya", "stroke", "hepatitis",
]

GUIDANCE_SECTIONS = [
    "symptom_summary",
    "preliminary_assessment",
    "what_this_may_mean",
    "what_you_can_do",
    "when_to_seek_medical_attention",
    "limitations",
]


def _start(client, headers, **overrides):
    payload = {
        "text": "I have a mild fever and a slight headache",
        "symptoms": ["fever", "headache"],
        "age": 30,
        "gender": "Female",
        "severity": "mild",
        "duration": "1-2 days",
    }
    payload.update(overrides)
    response = client.post("/assessment/start", json=payload, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _answer_all_no(client, headers, body):
    """Answer every offered question 'no' until questions are exhausted."""
    current = body
    for _ in range(3):
        if current["stage"] != "QUESTIONS" or not current.get("questions"):
            break
        answers = {
            question["id"]: "no"
            for question in current["questions"]
            if question["kind"] != "test"
        }
        skipped = [
            question["id"]
            for question in current["questions"]
            if question["kind"] == "test"
        ]
        response = client.post(
            f"/assessment/{current['session_id']}/answers",
            json={"answers": answers, "skipped": skipped},
            headers=headers,
        )
        assert response.status_code == 200, response.text
        current = response.json()
    return current


def _finish(client, headers, body):
    current = body
    if current["stage"] == "QUESTIONS":
        current = _answer_all_no(client, headers, current)
    if current["stage"] == "REPORTS":
        response = client.post(
            f"/assessment/{current['session_id']}/report/skip", headers=headers)
        assert response.status_code == 200, response.text
        current = response.json()
    assert current["stage"] == "REVIEW", current
    response = client.post(
        f"/assessment/{current['session_id']}/finalize", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


# ----------------------------------------------------------------------
# Question intelligence
# ----------------------------------------------------------------------

class TestAdaptiveQuestions:
    def test_simple_presentation_asks_at_most_three(self, client, auth_headers):
        body = _start(client, auth_headers)
        assert body["assessment_status"] == "NEEDS_MORE_INFORMATION"
        assert len(body["questions"]) <= 3
        guidance = body["assessment"]["patient_guidance"]
        assert guidance["category"] == patient_guidance.CATEGORY_MORE_INFORMATION
        assert guidance["questions_to_answer"]

    def test_duration_already_given_is_not_asked_again(self, client, auth_headers):
        body = _start(client, auth_headers, duration="1-2 days")
        ids = [question["id"] for question in body["questions"]]
        assert "q_fever_duration" not in ids
        assert "q_symptom_duration" not in ids

    def test_answered_questions_are_not_repeated(self, client, auth_headers):
        body = _start(client, auth_headers)
        first = body["questions"][0]["id"]
        response = client.post(
            f"/assessment/{body['session_id']}/answers",
            json={"answers": {first: "no"}},
            headers=auth_headers,
        )
        assert response.status_code == 200, response.text
        ids = [question["id"] for question in response.json()["questions"]]
        assert first not in ids

    def test_emergency_screening_returns_no_questions(self):
        result = followup_engine.select_questions(
            None,
            symptoms=["chest pain", "difficulty breathing"],
            severity="severe",
        )
        assert result["screening"] == "EMERGENCY"
        assert result["questions"] == []
        assert result["question_limit"] == 0

    def test_question_counts_are_bounded_by_complexity(self):
        db = SessionLocal()
        try:
            simple = followup_engine.select_questions(
                db, symptoms=["fever", "headache"], severity="mild")
            complex_case = followup_engine.select_questions(
                db,
                symptoms=["fever", "cough", "vomiting", "headache"],
                severity="severe",
            )
        finally:
            db.close()
        assert simple["complexity"] == "SIMPLE"
        assert simple["question_limit"] == 3
        assert len(simple["questions"]) <= 3
        assert simple["max_rounds"] == 1
        assert complex_case["complexity"] == "COMPLEX"
        assert len(complex_case["questions"]) <= 6

    def test_questions_carry_patient_friendly_rationale(self, client, auth_headers):
        body = _start(client, auth_headers)
        for question in body["questions"]:
            rationale = question["why_patient"].lower()
            assert rationale
            assert not any(name in rationale for name in DISEASE_NAMES)


# ----------------------------------------------------------------------
# Guidance categories
# ----------------------------------------------------------------------

class TestGuidanceCategories:
    def test_completed_mild_flow_ends_with_low_concern_guidance(
            self, client, auth_headers):
        body = _start(client, auth_headers)
        final = _finish(client, auth_headers, body)
        assert final["completed"] is True
        guidance = final["assessment"]["patient_guidance"]
        assert guidance["category"] == patient_guidance.CATEGORY_MILD
        assert guidance["warning_screen"]["status"] == patient_guidance.WARNING_DENIED
        for section in GUIDANCE_SECTIONS:
            assert section in guidance
        assert guidance["what_you_can_do"], "mild guidance must include self-care"
        assert guidance["completion"]["complete"] is True
        assert "condition" not in final["assessment"]
        assert guidance["condition_named"] is False

    def test_unanswered_warning_screen_is_not_low_concern(self, client, auth_headers):
        body = _start(client, auth_headers)
        # Skip every question so no warning sign is explicitly denied.
        response = client.post(
            f"/assessment/{body['session_id']}/answers",
            json={"answers": {}, "skipped": [q["id"] for q in body["questions"]]},
            headers=auth_headers,
        )
        assert response.status_code == 200, response.text
        skipped = response.json()
        assert skipped["stage"] == "REPORTS"
        final = _finish(client, auth_headers, skipped)
        guidance = final["assessment"]["patient_guidance"]
        assert guidance["category"] == patient_guidance.CATEGORY_MORE_INFORMATION
        assert guidance["warning_screen"]["status"] == patient_guidance.WARNING_NOT_ASSESSED

    def test_emergency_overrides_routine_guidance(self, client, auth_headers):
        body = _start(
            client, auth_headers,
            text="I have chest pain and cannot breathe",
            symptoms=["chest pain", "difficulty breathing"],
            severity="severe",
            duration="1 day",
        )
        assert body["assessment_status"] == "EMERGENCY"
        assert body["questions"] == []
        guidance = body["assessment"]["patient_guidance"]
        assert guidance["category"] == patient_guidance.CATEGORY_URGENT
        assert guidance["warning_screen"]["status"] == patient_guidance.WARNING_REPORTED
        assert guidance["what_you_can_do"] == []
        assert guidance["completion"]["complete"] is True

    def test_moderate_severity_recommends_review(self, client, auth_headers):
        body = _start(client, auth_headers, severity="moderate")
        final = _finish(client, auth_headers, body)
        guidance = final["assessment"]["patient_guidance"]
        assert guidance["category"] == patient_guidance.CATEGORY_REVIEW
        assert guidance["what_you_can_do"]

    def test_prolonged_symptoms_recommend_review(self, client, auth_headers):
        body = _start(
            client, auth_headers,
            text="I have had a cough for three weeks",
            symptoms=["cough"],
            duration="1-4 weeks",
        )
        final = _finish(client, auth_headers, body)
        guidance = final["assessment"]["patient_guidance"]
        assert guidance["category"] == patient_guidance.CATEGORY_REVIEW


# ----------------------------------------------------------------------
# Warning-sign state machine
# ----------------------------------------------------------------------

class TestWarningScreen:
    @staticmethod
    def _clinical(negatives=None, flags=None):
        return {
            "evidence_assessment": {
                "context_used": {"explicit_negative_findings": negatives or []},
            },
            "red_flags": flags or [],
        }

    def test_reported_wins_over_denied(self):
        result = patient_guidance.warning_screen(
            self._clinical(
                negatives=["chest pain"],
                flags=[{"action": "EMERGENCY_CARE", "symptom": "difficulty breathing"}],
            ),
            ["fever"],
        )
        assert result["status"] == patient_guidance.WARNING_REPORTED
        assert result["reported"]

    def test_denied_requires_an_explicit_no(self):
        result = patient_guidance.warning_screen(
            self._clinical(negatives=["difficulty breathing"]), ["fever"])
        assert result["status"] == patient_guidance.WARNING_DENIED
        assert "difficulty breathing" in result["denied"]

    def test_absence_of_answers_is_not_assessed(self):
        result = patient_guidance.warning_screen(self._clinical(), ["fever"])
        assert result["status"] == patient_guidance.WARNING_NOT_ASSESSED
        assert result["denied"] == []
        assert "never treated as a negative finding" in result["explanation"]


# ----------------------------------------------------------------------
# Safety of generated text
# ----------------------------------------------------------------------

class TestGuidanceTextSafety:
    def test_no_medicine_dose_or_prescription_in_self_care(self, client, auth_headers):
        body = _start(client, auth_headers)
        final = _finish(client, auth_headers, body)
        guidance = final["assessment"]["patient_guidance"]
        text = " ".join(
            f"{item['text']} {item.get('reason', '')}"
            for item in guidance["what_you_can_do"]
        ).lower()
        assert not re.search(r"\b\d+(\.\d+)?\s*(mg|ml|g|tablet|capsule|dose)\b", text)
        for word in ("antibiotic", "prescribe", "prescription", "paracetamol",
                     "ibuprofen", "take a medicine"):
            assert word not in text

    def test_no_disease_name_leaks_without_authorization(self, client, auth_headers):
        body = _start(client, auth_headers)
        final = _finish(client, auth_headers, body)
        payload = json.dumps(final["assessment"]["patient_guidance"]).lower()
        assert not any(name in payload for name in DISEASE_NAMES)

    def test_every_category_states_uncertainty(self, client, auth_headers):
        for severity, expected in (
            ("mild", patient_guidance.CATEGORY_MILD),
            ("moderate", patient_guidance.CATEGORY_REVIEW),
        ):
            body = _start(client, auth_headers, severity=severity)
            final = _finish(client, auth_headers, body)
            guidance = final["assessment"]["patient_guidance"]
            assert guidance["category"] == expected
            assert guidance["not_a_diagnosis"] is True
            assert guidance["no_probability"] is True
            assert guidance["limitations"]


# ----------------------------------------------------------------------
# Duration parsing
# ----------------------------------------------------------------------

def test_duration_labels_are_read_without_guessing():
    assert patient_guidance.parse_duration_days("1-2 days") == 2
    assert patient_guidance.parse_duration_days("Less than a day") == 1
    assert patient_guidance.parse_duration_days("1-4 weeks") == 28
    assert patient_guidance.parse_duration_days("1-6 months") == 180
    assert patient_guidance.parse_duration_days("a while") is None
    assert patient_guidance.parse_duration_days(None) is None
