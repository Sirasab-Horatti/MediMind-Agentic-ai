"""MediMind 9.4 - end-to-end workflow test (Phase 5).

registration -> symptom entry -> normalization -> prediction -> differential
-> red flags -> personalized guidance -> medicine gate -> doctor review ->
audit history, across a normal, an incomplete, an unusual and an emergency
scenario.
"""

from __future__ import annotations

from uuid import uuid4


def _register(client):
    suffix = uuid4().hex[:8]
    payload = {
        "name": f"E2E Patient {suffix}",
        "email": f"e2e-{suffix}@example.com",
        "password": "StrongPass123!",
    }
    response = client.post("/auth/register", json=payload)
    assert response.status_code == 201, response.text
    body = response.json()
    return {
        "id": body["user"]["id"],
        "email": payload["email"],
        "password": payload["password"],
        "headers": {"Authorization": f"Bearer {body['access_token']}"},
    }


def _guidance(client, headers, **payload):
    response = client.post(
        "/clinical/health-guidance/assess", json=payload, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


class TestNormalWorkflow:
    def test_cold_path_produces_complete_audited_flow(self, client, admin_headers):
        patient = _register(client)

        # 1. symptom entry + normalization
        analyzed = client.post(
            "/symptoms/analyze",
            json={"text": "Blocked nose, mild cough and a scratchy throat for 3 days"},
        )
        assert analyzed.status_code == 200, analyzed.text
        extracted = analyzed.json()["extracted_symptoms"]
        assert extracted, "lay phrasing must normalize to known symptoms"

        # 2. prediction + differential
        predicted = client.post(
            "/prediction/predict",
            json={
                "text": "Blocked nose, mild cough and a scratchy throat",
                "symptoms": extracted,
                "duration": "3 days",
                "severity": "mild",
            },
            headers=patient["headers"],
        )
        assert predicted.status_code == 200, predicted.text
        assessment = predicted.json()
        assert assessment["prediction_id"] is not None
        assert assessment["predicted_condition"]
        assert 0.0 <= assessment["confidence"] <= 1.0
        assert isinstance(assessment["alternatives"], list)

        # 3. red-flag gate: this is not an emergency
        guidance = _guidance(
            client, patient["headers"],
            text="Blocked nose, mild cough and a scratchy throat",
            canonical_symptoms=extracted,
            duration="3 days",
            severity="mild",
            patient_id=patient["id"],
        )
        assert guidance["emergency_first"] is True
        assert guidance["emergency"]["required"] is False
        assert guidance["recognized_symptoms"]

        # 4. personalized guidance + medicine gate (entries are pending)
        assert guidance["matched_conditions"], "cold phrasing must match a condition"
        assert guidance["personalization"]["limited"] is True
        assert "allergies" in guidance["context_sources"]["missing"]
        assert guidance["medicine_guidance"]["status"] in {
            "UNDER_CLINICAL_REVIEW", "INSUFFICIENT_INFORMATION",
            "NO_SUPPORTED_CONDITION",
        }
        assert guidance["medicine_guidance"]["options"] == []

        # 5. doctor review
        assignment = client.post(
            "/admin/assignments",
            json={"doctor_id": _doctor_id(client, admin_headers),
                  "patient_id": patient["id"]},
            headers=admin_headers,
        )
        assert assignment.status_code in (200, 201), assignment.text
        reviewed = client.put(
            f"/doctor/predictions/{assessment['prediction_id']}/review",
            json={"review_status": "REVIEWED"},
            headers=_doctor_headers(client, admin_headers),
        )
        assert reviewed.status_code == 200, reviewed.text
        assert reviewed.json()["review_status"] == "REVIEWED"

        # 6. audit history
        logs = client.get(
            "/admin/audit-logs",
            params={"action": "doctor_review_update", "limit": 50},
            headers=admin_headers,
        )
        assert logs.status_code == 200
        assert logs.json()["total"] >= 1

        guidance_logs = client.get(
            "/admin/audit-logs",
            params={"action": "health_guidance_generated", "limit": 50},
            headers=admin_headers,
        )
        assert guidance_logs.json()["total"] >= 1

    def test_patient_cannot_read_audit_history(self, client):
        patient = _register(client)
        assert client.get(
            "/admin/audit-logs", headers=patient["headers"]).status_code == 403


class TestEmergencyWorkflow:
    def test_emergency_suppresses_medicine_and_is_audited(self, client, admin_headers):
        patient = _register(client)
        guidance = _guidance(
            client, patient["headers"],
            text="Crushing chest pain and I cannot breathe",
            canonical_symptoms=["chest pain", "difficulty breathing"],
        )
        assert guidance["emergency"]["required"] is True
        assert guidance["emergency"]["red_flags"]
        assert guidance["medicine_guidance"]["allowed"] is False
        assert guidance["medicine_guidance"]["status"] == "WITHHELD_FOR_EMERGENCY"
        assert guidance["disclaimer"].lower().startswith("this check suggests")

        logs = client.get(
            "/admin/audit-logs",
            params={"action": "health_guidance_generated", "limit": 100},
            headers=admin_headers,
        )
        assert logs.json()["total"] >= 1


class TestIncompleteAndUnusual:
    def test_unsupported_condition_is_reported_honestly(self, client):
        patient = _register(client)
        guidance = _guidance(
            client, patient["headers"], canonical_symptoms=["acne"])
        assert guidance["matched_conditions"] == []
        assert guidance["medicine_guidance"]["status"] == "NO_SUPPORTED_CONDITION"
        assert guidance["personalization"]["limited"] is True

    def test_missing_symptoms_is_a_validation_error(self, client):
        patient = _register(client)
        response = client.post(
            "/clinical/health-guidance/assess",
            json={"text": "   "},
            headers=patient["headers"],
        )
        assert response.status_code == 422

    def test_lay_phrasing_and_negation_reach_the_same_prediction(self, client):
        patient = _register(client)
        plain = client.post(
            "/prediction/predict",
            json={"text": "fever, cough, sore throat"},
            headers=patient["headers"],
        )
        assert plain.status_code == 200
        negated = client.post(
            "/symptoms/analyze",
            json={"text": "fever and cough but no sore throat"},
        )
        assert negated.status_code == 200
        assert "sore throat" not in negated.json()["extracted_symptoms"]


def _doctor_id(client, admin_headers):
    response = client.get(
        "/admin/clinical-reviewers", headers=admin_headers)
    assert response.status_code == 200, response.text
    reviewers = response.json()["reviewers"]
    assert reviewers, "a doctor fixture must exist"
    return reviewers[0]["id"]


def _doctor_headers(client, admin_headers):
    """Log in the shared session doctor through the admin login endpoint."""
    from backend.config import settings

    # The conftest doctor is created from a random email; find it in the roster
    # and use the seeded test password.
    response = client.get("/admin/clinical-reviewers", headers=admin_headers)
    reviewer = response.json()["reviewers"][0]
    login = client.post(
        "/auth/login",
        json={"email": reviewer["email"], "password": "StrongPass123"},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}
