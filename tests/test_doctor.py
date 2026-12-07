"""
MediMind 4.0 - Doctor workspace tests.

Verifies the clinical access-control invariants:

  * doctors only ever see patients explicitly assigned to them
  * unrelated patient charts are unreachable (403, never a data leak)
  * patient role is rejected on doctor endpoints
  * chart access and note creation are audited
  * review status can change but the ML prediction itself cannot be edited
  * doctors cannot review assessments of unauthorized patients
"""

from __future__ import annotations

import uuid

import pytest

# admin_headers comes from conftest (shared session admin bootstrapped once).


def _unique_email(prefix="user") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}@example.com"


@pytest.fixture(scope="module")
def doctor_headers(client):
    """This module registers its own doctor via a temporary invite code."""
    from backend.config import settings

    old_code = settings.DOCTOR_INVITE_CODE
    settings.DOCTOR_INVITE_CODE = "TEST-DOC-CODE-2"
    try:
        reg = client.post(
            "/auth/register",
            json={
                "name": "Dr. Rivera",
                "email": _unique_email("doc"),
                "password": "StrongPass123",
                "requested_role": "DOCTOR",
                "invite_code": "TEST-DOC-CODE-2",
            },
        )
        assert reg.status_code == 201, reg.text
    finally:
        settings.DOCTOR_INVITE_CODE = old_code
    return {"Authorization": f"Bearer {reg.json()['access_token']}"}


@pytest.fixture(scope="module")
def assigned_patient(client, admin_headers, doctor_headers):
    """A patient registered and assigned to the module's doctor."""
    reg = client.post(
        "/auth/register",
        json={"name": "Assigned Patient", "email": _unique_email("pat"), "password": "StrongPass123"},
    )
    assert reg.status_code == 201
    patient = reg.json()["user"]

    doctor = client.get("/auth/me", headers=doctor_headers).json()
    created = client.post(
        "/admin/assignments",
        json={"doctor_id": doctor["id"], "patient_id": patient["id"]},
        headers=admin_headers,
    )
    assert created.status_code == 201
    return patient


@pytest.fixture(scope="module")
def unassigned_patient(client):
    reg = client.post(
        "/auth/register",
        json={"name": "Unassigned Patient", "email": _unique_email("pat"), "password": "StrongPass123"},
    )
    assert reg.status_code == 201
    return reg.json()["user"]


def _assessment(client, headers, text="fever and headache for two days"):
    response = client.post(
        "/prediction/predict",
        json={"text": text},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()


# ----------------------------------------------------------------------
# Role enforcement
# ----------------------------------------------------------------------


def test_patient_cannot_access_doctor_endpoints(client):
    reg = client.post(
        "/auth/register",
        json={"name": "Plain Patient", "email": _unique_email("pp"), "password": "StrongPass123"},
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    assert client.get("/doctor/overview", headers=headers).status_code == 403
    assert client.get("/doctor/patients", headers=headers).status_code == 403


def test_anonymous_cannot_access_doctor_endpoints(client):
    assert client.get("/doctor/overview").status_code == 401
    assert client.get("/doctor/patients").status_code == 401


# ----------------------------------------------------------------------
# Assignment-based visibility
# ----------------------------------------------------------------------


def test_patient_list_only_shows_assigned(client, doctor_headers, assigned_patient, unassigned_patient):
    response = client.get("/doctor/patients", headers=doctor_headers)
    assert response.status_code == 200
    ids = [p["id"] for p in response.json()["patients"]]
    assert assigned_patient["id"] in ids
    assert unassigned_patient["id"] not in ids


def test_doctor_can_view_assigned_patient_chart(client, doctor_headers, assigned_patient):
    response = client.get(f"/doctor/patients/{assigned_patient['id']}", headers=doctor_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["patient"]["id"] == assigned_patient["id"]
    assert "predictions" in data and "notes" in data and "reports" in data


def test_doctor_cannot_view_unassigned_patient(client, doctor_headers, unassigned_patient):
    response = client.get(f"/doctor/patients/{unassigned_patient['id']}", headers=doctor_headers)
    assert response.status_code == 403


def test_patient_detail_access_is_audited(client, doctor_headers, admin_headers, assigned_patient):
    client.get(f"/doctor/patients/{assigned_patient['id']}", headers=doctor_headers)
    logs = client.get(
        "/admin/audit-logs",
        params={"action": "doctor_patient_access"},
        headers=admin_headers,
    )
    assert logs.status_code == 200
    entries = logs.json()["logs"]
    assert any(
        str(e["resource_id"]) == str(assigned_patient["id"]) and e["resource_type"] == "patient"
        for e in entries
    )


# ----------------------------------------------------------------------
# Assessments, notes and review status
# ----------------------------------------------------------------------


def test_doctor_sees_patient_assessment_and_can_add_note(
    client, doctor_headers, admin_headers, assigned_patient
):
    assessment = _assessment(client, {"Authorization": f"Bearer {_patient_token(client, assigned_patient['email'])}"})
    assert assessment["prediction_id"] is not None

    chart = client.get(f"/doctor/patients/{assigned_patient['id']}", headers=doctor_headers)
    conditions = [p["condition"] for p in chart.json()["predictions"]]
    assert assessment["predicted_condition"] in conditions

    note = client.post(
        f"/doctor/patients/{assigned_patient['id']}/notes",
        json={
            "note_type": "clinical_review",
            "note_text": "Preliminary AI assessment reviewed; recommend monitoring symptoms.",
            "prediction_id": assessment["prediction_id"],
        },
        headers=doctor_headers,
    )
    assert note.status_code == 201, note.text

    chart_after = client.get(f"/doctor/patients/{assigned_patient['id']}", headers=doctor_headers)
    assert any(n["id"] == note.json()["id"] for n in chart_after.json()["notes"])

    logs = client.get(
        "/admin/audit-logs", params={"action": "doctor_note_create"}, headers=admin_headers
    )
    assert logs.status_code == 200
    assert logs.json()["total"] >= 1


def _patient_token(client, email):
    """Log a patient back in to run their own assessment."""
    response = client.post(
        "/auth/login", json={"email": email, "password": "StrongPass123"}
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def test_review_status_updates_but_prediction_is_immutable(
    client, doctor_headers, assigned_patient
):
    token = _patient_token(client, assigned_patient["email"])
    assessment = _assessment(client, {"Authorization": f"Bearer {token}"})
    prediction_id = assessment["prediction_id"]

    updated = client.put(
        f"/doctor/predictions/{prediction_id}/review",
        json={"review_status": "REVIEWED"},
        headers=doctor_headers,
    )
    assert updated.status_code == 200
    assert updated.json()["review_status"] == "REVIEWED"
    assert updated.json()["reviewed_at"] is not None

    # The ML output itself stays exactly what the model produced
    chart = client.get(f"/doctor/patients/{assigned_patient['id']}", headers=doctor_headers)
    prediction = next(
        p for p in chart.json()["predictions"] if p["id"] == prediction_id
    )
    assert prediction["condition"] == assessment["predicted_condition"]
    assert prediction["confidence"] == assessment["confidence"]
    assert prediction["model_name"] == assessment["model_name"]


def test_doctor_cannot_review_unauthorized_prediction(
    client, doctor_headers, unassigned_patient
):
    token = _patient_token(client, unassigned_patient["email"])
    assessment = _assessment(client, {"Authorization": f"Bearer {token}"})

    response = client.put(
        f"/doctor/predictions/{assessment['prediction_id']}/review",
        json={"review_status": "REVIEWED"},
        headers=doctor_headers,
    )
    assert response.status_code == 403


def test_note_validation_rejects_short_text(client, doctor_headers, assigned_patient):
    response = client.post(
        f"/doctor/patients/{assigned_patient['id']}/notes",
        json={"note_type": "clinical_review", "note_text": "ok"},
        headers=doctor_headers,
    )
    assert response.status_code == 422
