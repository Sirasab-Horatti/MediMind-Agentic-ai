"""
MediMind 12.0 - guided assessment and the strict prediction gate.

These tests encode the required behaviour, including every scenario from the
12.0 specification. They intentionally assert the *absence* of a condition
name where the evidence cannot support one; a regression that reintroduces an
unsupported prediction must fail here.
"""

from __future__ import annotations

import json
import uuid

from backend.database import connection
from backend.database.tables import MedicalReport, ReportObservation


def _register(client) -> dict:
    suffix = uuid.uuid4().hex[:8]
    email = f"assess-{suffix}@example.com"
    response = client.post(
        "/auth/register",
        json={"name": f"Assess {suffix}", "email": email, "password": "StrongPass123"},
    )
    assert response.status_code == 201, response.text
    token = response.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    me = client.get("/auth/me", headers=headers).json()
    return {"headers": headers, "email": email, "id": me["id"]}


def _start(client, headers, **overrides):
    payload = {
        "text": "I have fever and headache",
        "symptoms": ["fever", "headache"],
        **overrides,
    }
    response = client.post("/assessment/start", json=payload, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _add_report(user_id: int, *, observations=None, extraction_status="DONE") -> int:
    # Resolve the session factory at call time: the test fixture rebinds it
    # to the throwaway database, so an import-time symbol would point at the
    # real database.
    with connection.SessionLocal() as db:
        report = MedicalReport(
            user_id=user_id,
            report_type="OTHER",
            file_name="lab-report.txt",
            stored_name=f"stored-{uuid.uuid4().hex}.txt",
            file_type="text/plain",
            file_size=120,
            extraction_status=extraction_status,
        )
        db.add(report)
        db.flush()
        for row in observations or []:
            db.add(ReportObservation(
                report_id=report.id,
                patient_id=user_id,
                specialty_code="GENERAL",
                parameter_code=row["code"],
                parameter_name=row.get("name", row["code"]),
                value_text=row.get("value_text"),
                value_numeric=row.get("value_numeric"),
                unit=row.get("unit"),
                status=row.get("status"),
            ))
        db.commit()
        return report.id


# ----------------------------------------------------------------------
# Scenario 1 - fever + headache must not produce a named condition
# ----------------------------------------------------------------------

def test_fever_and_headache_asks_questions_and_names_no_condition(client):
    user = _register(client)
    body = _start(client, user["headers"])

    assert body["assessment_status"] == "NEEDS_MORE_INFORMATION"
    assert body["stage"] == "QUESTIONS"
    assert body["questions"], "ordinary follow-up questions should be offered"
    assert len(body["questions"]) <= 6

    # The mid-workflow payload contains no candidate list and no condition.
    assert "condition" not in body["assessment"]
    assert "possible_conditions" not in json.dumps(body)
    assert "leading_consideration" not in json.dumps(body)

    # The opening message explains the problem instead of naming a disease.
    assert "additional information" in body["assessment"]["patient_message"].lower()


def test_headache_alone_asks_about_onset_and_warning_signs(client):
    body = _start(
        client, _register(client)["headers"],
        text="I only have a headache",
        symptoms=["headache"],
    )
    assert body["assessment_status"] == "NEEDS_MORE_INFORMATION"
    assert body["stage"] == "QUESTIONS"
    prompts = " ".join(question["prompt"].lower() for question in body["questions"])
    assert "headache" in prompts
    assert "condition" not in body["assessment"]


# ----------------------------------------------------------------------
# Scenario 2/3 - answers are used, but cannot force a condition
# ----------------------------------------------------------------------

def test_answers_update_context_and_still_do_not_force_a_condition(client):
    user = _register(client)
    started = _start(client, user["headers"])

    answers = {
        question["id"]: "yes"
        for question in started["questions"]
        if question["kind"] in ("symptom", "exposure")
    }
    # Give the differentiating findings the specification describes.
    answers["q_joint_pain"] = "yes"
    answers["q_mosquito"] = "yes"
    answers["q_travel"] = "yes"

    response = client.post(
        f"/assessment/{started['session_id']}/answers",
        json={"answers": answers},
        headers=user["headers"],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["stage"] in ("QUESTIONS", "REPORTS")

    final = client.post(
        f"/assessment/{started['session_id']}/finalize",
        headers=user["headers"],
    ).json()

    # No rule is clinically approved yet, so even a plausible pattern must
    # not become a patient-facing condition.
    assert final["assessment_status"] == "INSUFFICIENT_INFORMATION"
    assert not final["assessment"].get("condition")
    assert "cannot reliably identify" in final["assessment"]["patient_message"]
    assert final["assessment"]["warning_signs"]
    assert final["assessment"]["next_steps"]


def test_skipped_answers_remain_unknown(client):
    user = _register(client)
    started = _start(client, user["headers"])
    first = started["questions"][0]["id"]
    body = client.post(
        f"/assessment/{started['session_id']}/answers",
        json={"answers": {first: "skip"}, "skipped": [first]},
        headers=user["headers"],
    ).json()
    assert first not in body["answers"]
    assert first in body["skipped_questions"]
    assert "condition" not in body["assessment"]


# ----------------------------------------------------------------------
# Scenario 5 - emergency overrides the ordinary flow
# ----------------------------------------------------------------------

def test_emergency_symptoms_skip_questions_and_are_urgent(client):
    body = _start(
        client, _register(client)["headers"],
        text="I have severe chest pain and difficulty breathing",
        symptoms=["chest pain", "shortness of breath"],
        severity="severe",
    )
    assert body["assessment_status"] == "EMERGENCY"
    assert body["stage"] == "ASSESSMENT"
    assert body["questions"] == []
    assert body["assessment"]["urgent"] is True
    assert not body["assessment"].get("condition")
    assert "108" in body["assessment"]["patient_message"]


# ----------------------------------------------------------------------
# Scenario 4 - report extraction requires confirmation
# ----------------------------------------------------------------------

def test_report_findings_need_confirmation_before_use(client):
    user = _register(client)
    started = _start(client, user["headers"], age=31, duration="3-7 days")
    report_id = _add_report(user["id"], observations=[
        {"code": "malaria_rdt", "value_text": "Positive", "status": "ABNORMAL"},
    ])

    linked = client.post(
        f"/assessment/{started['session_id']}/report",
        json={"report_id": report_id},
        headers=user["headers"],
    )
    assert linked.status_code == 200, linked.text
    body = linked.json()
    assert body["report"]["confirmed"] is False
    assert body["report"]["confirmation_required"] is True
    assert body["report"]["mapped_tests"]
    # Linking a report must not by itself name a condition.
    assert "condition" not in body["assessment"]

    confirmed = client.post(
        f"/assessment/{started['session_id']}/report/confirm",
        json={"confirmed": True},
        headers=user["headers"],
    ).json()
    assert confirmed["report"]["confirmed"] is True
    assert confirmed["stage"] == "REVIEW"

    final = client.post(
        f"/assessment/{started['session_id']}/finalize",
        headers=user["headers"],
    ).json()
    # A reported positive test may support a consideration, and it is still
    # presented as a possibility - never as a diagnosis.
    assert final["assessment_status"] == "POSSIBLE_CONDITION"
    condition = final["assessment"]["condition"]
    assert condition is not None
    assert condition["name"]
    assert "not a medical diagnosis" in final["assessment"]["disclaimer"].lower()
    assert final["assessment"]["checks"]


def test_unreadable_report_contributes_nothing(client):
    user = _register(client)
    started = _start(client, user["headers"])
    report_id = _add_report(user["id"], observations=[], extraction_status="FAILED")

    body = client.post(
        f"/assessment/{started['session_id']}/report",
        json={"report_id": report_id},
        headers=user["headers"],
    ).json()
    assert body["report"]["readable"] is False
    assert body["report"]["mapped_tests"] == []
    assert body["report"]["test_results"] == {}

    client.post(
        f"/assessment/{started['session_id']}/report/confirm",
        json={"confirmed": True},
        headers=user["headers"],
    )
    final = client.post(
        f"/assessment/{started['session_id']}/finalize",
        headers=user["headers"],
    ).json()
    assert final["assessment_status"] == "INSUFFICIENT_INFORMATION"
    assert not final["assessment"].get("condition")


def test_another_account_report_cannot_be_linked(client):
    owner = _register(client)
    other = _register(client)
    started = _start(client, other["headers"])
    report_id = _add_report(owner["id"], observations=[])
    response = client.post(
        f"/assessment/{started['session_id']}/report",
        json={"report_id": report_id},
        headers=other["headers"],
    )
    assert response.status_code == 404


# ----------------------------------------------------------------------
# Session privacy and resumability
# ----------------------------------------------------------------------

def test_session_is_owner_only(client, doctor_headers, admin_headers):
    user = _register(client)
    session_id = _start(client, user["headers"])["session_id"]

    assert client.get(f"/assessment/{session_id}", headers=doctor_headers).status_code == 404
    assert client.get(f"/assessment/{session_id}", headers=admin_headers).status_code == 404

    stranger = _register(client)
    assert client.get(f"/assessment/{session_id}", headers=stranger["headers"]).status_code == 404


def test_session_is_resumable_after_refresh(client):
    user = _register(client)
    session_id = _start(client, user["headers"])["session_id"]
    resumed = client.get(f"/assessment/{session_id}", headers=user["headers"])
    assert resumed.status_code == 200
    body = resumed.json()
    assert body["session_id"] == session_id
    assert body["stage"] == "QUESTIONS"
    assert body["questions"]
    assert "condition" not in body["assessment"]


def test_assessment_requires_authentication(client):
    assert client.post("/assessment/start", json={"text": "fever"}).status_code == 401


# ----------------------------------------------------------------------
# Legacy patient-facing routes must not bypass the gate
# ----------------------------------------------------------------------

def test_legacy_prediction_route_never_exposes_a_patient_condition(client):
    response = client.post(
        "/prediction/predict",
        json={"text": "I have fever and headache", "symptoms": ["fever", "headache"]},
    )
    assert response.status_code == 200
    body = response.json()

    # The model's statistical match is retained internally for the clinical
    # record, and explicitly marked as not patient-facing.
    assert body["model_output_is_patient_facing"] is False
    assert body["patient_assessment"] is not None
    assert body["patient_assessment"]["status"] != "POSSIBLE_CONDITION"
    assert body["leading_consideration"] is None
    assert "condition" not in body["patient_assessment"]


def test_chat_does_not_name_the_model_class(client):
    response = client.post(
        "/chat/message",
        json={
            "message": "",
            "collected_symptoms": ["fever", "headache"],
            "start_assessment": True,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["assessment"] is not None
    reply = body["reply"].lower()
    assert "malaria" not in reply
    assert "dengue" not in reply
    assert "chikungunya" not in reply
    assert body["assessment"]["assessment_status"] in (
        "NEEDS_MORE_INFORMATION", "INSUFFICIENT_INFORMATION",
    )
