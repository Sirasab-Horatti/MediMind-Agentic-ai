"""
MediMind tests - REST API endpoints.

Covers the full demonstration flow end-to-end against the FastAPI app:
analysis, prediction + persistence, chat, reports (incl. PDF),
profile, history, authorisation and error cases.
"""

from __future__ import annotations

import uuid


def _register(client) -> dict:
    """Register a fresh user; returns {headers, email}."""
    suffix = uuid.uuid4().hex[:8]
    email = f"api-{suffix}@example.com"
    response = client.post(
        "/auth/register",
        json={"name": f"API User {suffix}", "email": email, "password": "StrongPass123"},
    )
    assert response.status_code == 201
    token = response.json()["access_token"]
    return {"headers": {"Authorization": f"Bearer {token}"}, "email": email}


# ----------------------------------------------------------------------
# System endpoints
# ----------------------------------------------------------------------


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] in ("ok", "degraded")
    assert body["model_loaded"] is True


def test_model_info_reports_real_metrics(client):
    response = client.get("/model/info")
    assert response.status_code == 200
    metrics = response.json()["metrics"]
    assert 0 <= metrics["accuracy"] <= 1


def test_symptom_vocabulary(client):
    response = client.get("/symptoms/vocabulary")
    assert response.status_code == 200
    symptoms = response.json()["symptoms"]
    assert len(symptoms) > 100
    assert "fever" in symptoms


# ----------------------------------------------------------------------
# Symptom analysis
# ----------------------------------------------------------------------


def test_analyze_extracts_symptoms(client):
    response = client.post(
        "/symptoms/analyze",
        json={"text": "I have fever, headache and nausea since last two days."},
    )
    assert response.status_code == 200
    body = response.json()
    assert {"fever", "headache", "nausea"}.issubset(set(body["extracted_symptoms"]))
    assert body["duration"] is not None


def test_analyze_handles_negation(client):
    response = client.post(
        "/symptoms/analyze", json={"text": "fever but no cough and no vomiting"}
    )
    body = response.json()
    assert "cough" in body["negated_symptoms"]
    assert "cough" not in body["extracted_symptoms"]


def test_analyze_rejects_short_text(client):
    response = client.post("/symptoms/analyze", json={"text": "ok"})
    assert response.status_code == 422


def test_analyze_handles_unknown_words(client):
    response = client.post("/symptoms/analyze", json={"text": "wibbly wobbly time wimey"})
    assert response.status_code == 200
    assert response.json()["extracted_symptoms"] == []
    assert response.json()["message"]


# ----------------------------------------------------------------------
# Prediction (full agent workflow)
# ----------------------------------------------------------------------


def test_predict_without_auth_still_assesses(client):
    """Anonymous demo mode: assessment works, nothing is persisted."""
    response = client.post(
        "/prediction/predict",
        json={"text": "I have fever, severe headache and nausea for two days."},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["predicted_condition"]
    assert body["prediction_id"] is None


def test_predict_with_auth_persists(client):
    user = _register(client)
    response = client.post(
        "/prediction/predict",
        headers=user["headers"],
        json={"text": "I have fever, severe headache and nausea for two days."},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["prediction_id"] is not None
    assert body["symptom_record_id"] is not None
    assert body["disclaimer"]
    assert len(body["executed_agents"]) == 5


def test_predict_structured_symptoms(client):
    response = client.post(
        "/prediction/predict",
        json={"symptoms": ["fever", "joint pain", "fatigue"], "severity": "moderate"},
    )
    body = response.json()
    assert set(body["extracted_symptoms"]) == {"fever", "joint pain", "fatigue"}
    assert body["severity"] == "moderate"


def test_predict_with_gibberish_returns_guidance(client):
    response = client.post("/prediction/predict", json={"text": "qwerty qwerty"})
    body = response.json()
    assert body["predicted_condition"] is None
    assert body["recommendations"]  # user told what to do next


def test_predict_emergency_warning(client):
    response = client.post(
        "/prediction/predict",
        json={"text": "I have severe chest pain and difficulty breathing"},
    )
    body = response.json()
    assert body["emergency_warning"]
    assert "emergency" in body["emergency_warning"].lower()


def test_history_requires_auth(client):
    assert client.get("/prediction/history").status_code == 401


def test_history_returns_user_predictions(client):
    user = _register(client)
    client.post(
        "/prediction/predict",
        headers=user["headers"],
        json={"text": "I have fever, headache and fatigue for three days."},
    )
    response = client.get("/prediction/history", headers=user["headers"])
    assert response.status_code == 200
    body = response.json()
    assert body["total"] >= 1
    assert body["predictions"][0]["predicted_condition"]


# ----------------------------------------------------------------------
# Chat assistant
# ----------------------------------------------------------------------


def test_chat_greeting(client):
    response = client.post("/chat/message", json={"message": "hello"})
    body = response.json()
    assert body["intent"] == "greet"
    assert "assistant" in body["reply"].lower()


def test_chat_extracts_and_accumulates_symptoms(client):
    first = client.post("/chat/message", json={"message": "I have fever and headache"}).json()
    assert set(first["collected_symptoms"]) >= {"fever", "headache"}

    second = client.post(
        "/chat/message",
        json={"message": "now I also feel nauseous", "collected_symptoms": first["collected_symptoms"]},
    ).json()
    assert "nausea" in second["collected_symptoms"]
    assert "fever" in second["collected_symptoms"]


def test_chat_negation_removes_collected_symptom(client):
    first = client.post("/chat/message", json={"message": "I have fever and cough"}).json()
    assert "cough" in first["collected_symptoms"]

    second = client.post(
        "/chat/message",
        json={"message": "actually no cough", "collected_symptoms": first["collected_symptoms"]},
    ).json()
    assert "cough" not in second["collected_symptoms"]


def test_chat_start_assessment(client):
    response = client.post(
        "/chat/message",
        json={
            "message": "",
            "collected_symptoms": ["fever", "headache", "nausea"],
            "start_assessment": True,
        },
    )
    body = response.json()
    assert body["assessment"] is not None
    assert body["assessment"]["predicted_condition"]
    assert "not a diagnosis" in body["reply"].lower() or "preliminary" in body["reply"].lower()


# ----------------------------------------------------------------------
# Reports
# ----------------------------------------------------------------------


def test_reports_require_auth(client):
    assert client.get("/reports").status_code == 401


def test_generate_and_fetch_report(client):
    user = _register(client)
    predicted = client.post(
        "/prediction/predict",
        headers=user["headers"],
        json={"text": "I have fever, severe headache and nausea for two days."},
    ).json()

    generated = client.post(
        "/reports/generate", headers=user["headers"], json={"prediction_id": predicted["prediction_id"]}
    )
    assert generated.status_code == 201
    report = generated.json()
    assert report["report_content"]["prediction"]["condition"] == predicted["predicted_condition"]

    # Idempotent generation (same prediction -> same report)
    again = client.post(
        "/reports/generate", headers=user["headers"], json={"prediction_id": predicted["prediction_id"]}
    )
    assert again.json()["id"] == report["id"]

    detail = client.get(f"/reports/{report['id']}", headers=user["headers"])
    assert detail.status_code == 200
    assert detail.json()["report_content"]["disclaimer"]


def test_report_pdf_download(client):
    user = _register(client)
    predicted = client.post(
        "/prediction/predict",
        headers=user["headers"],
        json={"text": "I have fever, headache and mild cough for two days."},
    ).json()
    report = client.post(
        "/reports/generate", headers=user["headers"], json={"prediction_id": predicted["prediction_id"]}
    ).json()

    pdf = client.get(f"/reports/{report['id']}/pdf", headers=user["headers"])
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content[:5] == b"%PDF-"


def test_report_access_control_between_users(client):
    owner = _register(client)
    intruder = _register(client)

    predicted = client.post(
        "/prediction/predict",
        headers=owner["headers"],
        json={"text": "I have fever, headache and dizziness."},
    ).json()
    report = client.post(
        "/reports/generate", headers=owner["headers"], json={"prediction_id": predicted["prediction_id"]}
    ).json()

    # Another authenticated user cannot read the owner's report
    response = client.get(f"/reports/{report['id']}", headers=intruder["headers"])
    assert response.status_code == 404

    # The owner can
    ok = client.get(f"/reports/{report['id']}", headers=owner["headers"])
    assert ok.status_code == 200


def test_generate_report_for_unknown_prediction(client):
    user = _register(client)
    response = client.post(
        "/reports/generate", headers=user["headers"], json={"prediction_id": 999999}
    )
    assert response.status_code == 404


# ----------------------------------------------------------------------
# Profile
# ----------------------------------------------------------------------


def test_profile_get_and_update(client):
    user = _register(client)

    response = client.get("/profile", headers=user["headers"])
    assert response.status_code == 200

    updated = client.put(
        "/profile", headers=user["headers"], json={"name": "Renamed User", "age": 30, "gender": "Female"}
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["name"] == "Renamed User"
    assert body["age"] == 30
    assert body["gender"] == "Female"


def test_profile_update_rejects_invalid_age(client):
    user = _register(client)
    response = client.put("/profile", headers=user["headers"], json={"age": 500})
    assert response.status_code == 422


def test_profile_summary_counts(client):
    user = _register(client)
    client.post(
        "/prediction/predict", headers=user["headers"],
        json={"text": "I have fever, headache and fatigue."},
    )
    summary = client.get("/profile/summary", headers=user["headers"]).json()
    assert summary["total_assessments"] >= 1


# ----------------------------------------------------------------------
# Robustness
# ----------------------------------------------------------------------


def test_invalid_json_body(client):
    response = client.post(
        "/prediction/predict",
        content=b"{not json",
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert "detail" in response.json()
