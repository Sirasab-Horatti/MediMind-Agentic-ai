"""MediMind 9.4 - patient profile integration tests (Phase 3).

Covers: no invented values, review/update, medical-history fallback,
automatic self-context reuse by guidance, cross-account isolation and the
existing patient-access guard.
"""

from __future__ import annotations

from contextlib import contextmanager

from backend.database.tables import AuditLog, MedicalHistory, User


@contextmanager
def _db():
    # Resolve at call time: conftest rebinds SessionLocal to the test engine.
    from backend.database import connection

    db = connection.SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _me(client, headers) -> dict:
    response = client.get("/auth/me", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _register(client, label: str):
    from uuid import uuid4

    suffix = uuid4().hex[:8]
    payload = {
        "name": f"{label} {suffix}",
        "email": f"{label.lower()}-{suffix}@example.com",
        "password": "StrongPass123!",
    }
    response = client.post("/auth/register", json=payload)
    assert response.status_code == 201, response.text
    return (
        payload["email"],
        {"Authorization": f"Bearer {response.json()['access_token']}"},
        response.json()["user"]["id"],
    )


class TestHealthContext:
    def test_fresh_account_reports_every_field_missing(self, client, auth_headers):
        context = client.get("/profile/health-context", headers=auth_headers).json()
        assert context["reused"] == []
        assert set(context["missing"]) == {
            "age", "sex", "allergies", "existing_conditions", "current_medications",
        }
        assert all(
            not field["provided"] and field["source"] == "not_provided"
            for field in context["fields"].values()
        )
        assert context["previous_assessments"]["count"] == 0
        assert "never" in context["note"].lower()

    def test_patient_can_update_and_review_context(self, client, auth_headers):
        payload = {
            "age": 34,
            "sex": "Female",
            "allergies": ["penicillin", "latex"],
            "existing_conditions": ["asthma"],
            "current_medications": ["salbutamol inhaler"],
        }
        response = client.put(
            "/profile/health-context", json=payload, headers=auth_headers)
        assert response.status_code == 200, response.text
        context = response.json()

        assert context["context"]["age"] == 34
        assert context["context"]["sex"] == "Female"
        assert context["context"]["allergies"] == ["penicillin", "latex"]
        assert context["context"]["existing_conditions"] == ["asthma"]
        assert context["missing"] == []
        assert context["fields"]["allergies"]["source"] == "patient_profile"

        me = _me(client, auth_headers)
        with _db() as db:
            logs = db.query(AuditLog).filter(
                AuditLog.user_id == me["id"],
                AuditLog.action == "profile_update",
            ).all()
        assert logs, "health-context update must be audited"

    def test_update_only_changes_supplied_fields(self, client, auth_headers):
        client.put(
            "/profile/health-context",
            json={"allergies": ["penicillin"], "existing_conditions": ["asthma"]},
            headers=auth_headers,
        )
        updated = client.put(
            "/profile/health-context",
            json={"allergies": ["sulfa"]},
            headers=auth_headers,
        ).json()
        assert updated["context"]["allergies"] == ["sulfa"]
        assert updated["context"]["existing_conditions"] == ["asthma"]

    def test_medical_history_is_reused_when_snapshot_is_empty(
            self, client, auth_headers):
        me = _me(client, auth_headers)
        with _db() as db:
            db.add(MedicalHistory(
                patient_id=me["id"],
                category="allergy",
                description="shellfish",
                status="ACTIVE",
            ))
            db.commit()

        context = client.get("/profile/health-context", headers=auth_headers).json()
        assert context["context"]["allergies"] == ["shellfish"]
        assert context["fields"]["allergies"]["source"] == "medical_history"

    def test_empty_lists_clear_the_snapshot(self, client, auth_headers):
        client.put(
            "/profile/health-context",
            json={"allergies": ["penicillin"]},
            headers=auth_headers,
        )
        cleared = client.put(
            "/profile/health-context", json={"allergies": []}, headers=auth_headers
        ).json()
        assert cleared["context"]["allergies"] is None
        assert cleared["fields"]["allergies"]["source"] == "not_provided"

    def test_invalid_entries_are_rejected(self, client, auth_headers):
        too_many = client.put(
            "/profile/health-context",
            json={"allergies": [f"item-{i}" for i in range(31)]},
            headers=auth_headers,
        )
        assert too_many.status_code == 422
        too_long = client.put(
            "/profile/health-context",
            json={"allergies": ["x" * 201]},
            headers=auth_headers,
        )
        assert too_long.status_code == 422

    def test_other_account_cannot_alter_context(self, client, auth_headers):
        client.put(
            "/profile/health-context",
            json={"allergies": ["penicillin"]},
            headers=auth_headers,
        )
        _email, other_headers, _other_id = _register(client, "Other")
        client.put(
            "/profile/health-context",
            json={"allergies": ["peanuts"]},
            headers=other_headers,
        )
        own = client.get("/profile/health-context", headers=auth_headers).json()
        other = client.get("/profile/health-context", headers=other_headers).json()
        assert own["context"]["allergies"] == ["penicillin"]
        assert other["context"]["allergies"] == ["peanuts"]


class TestGuidanceReuse:
    def test_patient_context_is_reused_without_retyping(self, client, auth_headers):
        client.put(
            "/profile/health-context",
            json={
                "age": 29,
                "sex": "Male",
                "allergies": ["penicillin"],
                "existing_conditions": ["asthma"],
                "current_medications": ["salbutamol inhaler"],
            },
            headers=auth_headers,
        )
        me = _me(client, auth_headers)

        response = client.post(
            "/clinical/health-guidance/assess",
            json={
                "canonical_symptoms": ["cough", "nasal congestion"],
                "patient_id": me["id"],
            },
            headers=auth_headers,
        )
        assert response.status_code == 200, response.text
        body = response.json()

        assert body["context_sources"]["patient_context"] is True
        assert set(body["context_sources"]["reused"]) >= {
            "age", "sex", "allergies", "existing_conditions", "current_medications",
        }
        assert body["personalization"]["patient_context"]["reused"]
        assert body["personalization"]["patient_context"]["sources"]["allergies"] == (
            "patient_profile")
        assert body["patient_safety"]["information_used"]["allergies_provided"] is True
        assert body["patient_safety"]["information_used"]["existing_conditions_provided"] is True

    def test_patient_self_context_is_used_implicitly(self, client, auth_headers):
        client.put(
            "/profile/health-context",
            json={"age": 41, "allergies": ["penicillin"]},
            headers=auth_headers,
        )
        body = client.post(
            "/clinical/health-guidance/assess",
            json={"canonical_symptoms": ["cough"]},
            headers=auth_headers,
        ).json()
        assert body["context_sources"]["patient_context"] is True
        assert body["context_sources"]["self_context"] is True
        assert "allergies" in body["context_sources"]["reused"]

    def test_missing_context_is_reported_not_assumed(self, client, auth_headers):
        body = client.post(
            "/clinical/health-guidance/assess",
            json={"canonical_symptoms": ["cough"]},
            headers=auth_headers,
        ).json()
        assert body["context_sources"]["self_context"] is True
        assert "allergies" in body["context_sources"]["missing"]
        assert body["personalization"]["patient_context"]["missing"]
        assert body["patient_safety"]["information_used"]["allergies_provided"] is False

    def test_unassigned_doctor_cannot_use_patient_context(
            self, client, auth_headers, doctor_headers):
        me = _me(client, auth_headers)
        response = client.post(
            "/clinical/health-guidance/assess",
            json={"canonical_symptoms": ["cough"], "patient_id": me["id"]},
            headers=doctor_headers,
        )
        assert response.status_code == 403

    def test_previous_assessment_count_is_reported(self, client, auth_headers):
        response = client.post(
            "/prediction/predict",
            json={"text": "fever and cough", "symptoms": ["fever", "cough"]},
            headers=auth_headers,
        )
        assert response.status_code == 200, response.text
        context = client.get("/profile/health-context", headers=auth_headers).json()
        assert context["previous_assessments"]["count"] >= 1
        assert context["previous_assessments"]["last"]["predicted_condition"]
