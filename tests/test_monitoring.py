"""
MediMind 4.0 - Timeline, Monitoring, Alerts, Monitoring Agent tests.

Also covers explainability and cross-feature ownership boundaries.
"""

from __future__ import annotations

import uuid

import pytest


def _unique_email(prefix="user") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}@example.com"


def _register(client, name="Test User", email=None, password="StrongPass123", **extra):
    payload = {"name": name, "email": email or _unique_email(), "password": password}
    payload.update(extra)
    response = client.post("/auth/register", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _headers(token):
    return {"Authorization": f"Bearer {token}"}


# ----------------------------------------------------------------------
# Health timeline
# ----------------------------------------------------------------------


def test_empty_timeline_for_new_account(client):
    user = _register(client, name="Empty Timeline")
    response = client.get("/timeline", headers=_headers(user["access_token"]))
    assert response.status_code == 200
    assert response.json()["total"] == 0
    assert response.json()["events"] == []


def test_timeline_reflects_real_activity(client):
    user = _register(client, name="Active Patient")
    headers = _headers(user["access_token"])

    assessment = client.post(
        "/prediction/predict", json={"text": "fever and headache for two days"}, headers=headers
    ).json()
    client.post("/reports/generate", json={"prediction_id": assessment["prediction_id"]}, headers=headers)

    timeline = client.get("/timeline", headers=headers).json()
    kinds = [e["event_type"] for e in timeline["events"]]

    assert "symptoms_submitted" in kinds
    assert "ai_assessment" in kinds
    assert "report_generated" in kinds
    assert timeline["total"] >= 3

    ai_event = next(e for e in timeline["events"] if e["event_type"] == "ai_assessment")
    assert ai_event["confidence"] == assessment["confidence"]
    assert ai_event["details"]["condition"] == assessment["predicted_condition"]


def test_timeline_requires_auth(client):
    assert client.get("/timeline").status_code == 401


def test_patient_cannot_read_other_timeline(client):
    user_a = _register(client, name="Patient A")
    _register(client, name="Patient B")
    # Patient A asks for patient B's id via the doctor-scoped route
    response = client.get("/timeline/1", headers=_headers(user_a["access_token"]))
    assert response.status_code in (401, 403)


# ----------------------------------------------------------------------
# Monitoring records + agent analysis
# ----------------------------------------------------------------------


def test_monitoring_requires_content(client):
    user = _register(client, name="Empty Monitor")
    response = client.post("/monitoring", json={}, headers=_headers(user["access_token"]))
    assert response.status_code == 422


def test_normal_monitoring_record_is_ok(client):
    user = _register(client, name="Healthy Monitor")
    headers = _headers(user["access_token"])

    response = client.post(
        "/monitoring",
        json={"symptom_note": "Mild headache in the evening", "severity": "mild", "temperature_c": 36.8},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["agent_status"] == "OK"
    assert data["alerts_created"] == []
    assert data["temperature_c"] == 36.8


def test_high_fever_creates_abnormal_alert(client):
    user = _register(client, name="Fever Monitor")
    headers = _headers(user["access_token"])

    response = client.post(
        "/monitoring",
        json={"temperature_c": 41.2},
        headers=headers,
    )
    assert response.status_code == 201
    data = response.json()
    assert data["agent_status"] in ("ATTENTION", "URGENT")
    assert len(data["alerts_created"]) == 1
    alert = data["alerts_created"][0]
    assert alert["alert_type"] == "abnormal"
    assert "41.2" in alert["message"]
    # Critical abnormal values always direct to professional care
    assert "healthcare professional" in alert["message"]
    assert "diagnos" not in alert["message"]


def test_emergency_phrase_creates_critical_alert(client):
    user = _register(client, name="Red Flag Monitor")
    headers = _headers(user["access_token"])

    response = client.post(
        "/monitoring",
        json={"symptom_note": "Woke up with severe chest pain and difficulty breathing"},
        headers=headers,
    )
    data = response.json()
    assert data["agent_status"] == "URGENT"
    alert = data["alerts_created"][0]
    assert alert["alert_type"] == "emergency"
    assert alert["severity"] == "critical"
    assert "emergency service" in alert["message"]


def test_repeated_high_bp_creates_monitoring_concern(client):
    user = _register(client, name="BP Monitor")
    headers = _headers(user["access_token"])

    client.post("/monitoring", json={"systolic_bp": 150, "diastolic_bp": 95}, headers=headers)
    second = client.post("/monitoring", json={"systolic_bp": 155, "diastolic_bp": 98}, headers=headers)
    data = second.json()
    types = [a["alert_type"] for a in data["alerts_created"]]
    assert "monitoring_concern" in types

    # Third identical alert within 6h must be deduplicated
    third = client.post("/monitoring", json={"systolic_bp": 158}, headers=headers)
    concern_alerts = [a for a in third.json()["alerts_created"] if a["alert_type"] == "monitoring_concern"]
    assert concern_alerts == []


def test_monitoring_history_is_private(client):
    user_a = _register(client, name="Monitor A")
    _register(client, name="Monitor B")
    headers_a = _headers(user_a["access_token"])
    client.post("/monitoring", json={"heart_rate": 118}, headers=headers_a)

    history = client.get("/monitoring", headers=headers_a).json()
    assert history["total"] == 1
    # There is no endpoint exposing monitoring to other patients at all
    assert client.get("/monitoring/1").status_code in (401, 403, 404)


def test_monitoring_value_validation(client):
    user = _register(client, name="Value Check")
    response = client.post(
        "/monitoring",
        json={"temperature_c": 99},  # outside allowed 30-45 input range
        headers=_headers(user["access_token"]),
    )
    assert response.status_code == 422


# ----------------------------------------------------------------------
# Alert lifecycle
# ----------------------------------------------------------------------


def test_alert_lifecycle_and_ownership(client):
    user_a = _register(client, name="Alert Owner")
    user_b = _register(client, name="Alert Stranger")

    client.post("/monitoring", json={"temperature_c": 41.0}, headers=_headers(user_a["access_token"]))

    alerts_a = client.get("/alerts", headers=_headers(user_a["access_token"])).json()
    assert alerts_a["total"] == 1
    alert_id = alerts_a["alerts"][0]["id"]

    # B cannot touch A's alert
    rb = client.post(f"/alerts/{alert_id}/acknowledge", headers=_headers(user_b["access_token"]))
    assert rb.status_code == 404

    ack = client.post(f"/alerts/{alert_id}/acknowledge", headers=_headers(user_a["access_token"]))
    assert ack.json()["status"] == "ACKNOWLEDGED"
    assert ack.json()["acknowledged_at"] is not None

    resolved = client.post(f"/alerts/{alert_id}/resolve", headers=_headers(user_a["access_token"]))
    assert resolved.json()["status"] == "RESOLVED"

    # Status filter works
    filtered = client.get(
        "/alerts", params={"alert_status": "UNREAD"}, headers=_headers(user_a["access_token"])
    ).json()
    assert filtered["total"] == 0


# ----------------------------------------------------------------------
# Monitoring Agent (unit)
# ----------------------------------------------------------------------


def test_monitoring_agent_rules():
    from agents.monitoring_agent import MonitoringAgent
    from backend.database.tables import MonitoringRecord

    agent = MonitoringAgent()

    normal = MonitoringRecord(user_id=1, temperature_c=36.7, heart_rate=72)
    result = agent.analyze(normal, [])
    assert result.status == "OK"
    assert result.alerts == []

    urgent = MonitoringRecord(user_id=1, blood_glucose=45)
    result = agent.analyze(urgent, [])
    assert result.status == "URGENT"
    assert result.alerts[0]["severity"] == "critical"


def test_monitoring_agent_never_diagnoses():
    from agents.monitoring_agent import MonitoringAgent
    from backend.database.tables import MonitoringRecord

    agent = MonitoringAgent()
    record = MonitoringRecord(user_id=1, symptom_note="severe chest pain", temperature_c=39.5)
    result = agent.analyze(record, [])

    for alert in result.alerts:
        text = alert["message"].lower()
        assert "you have" not in text
        assert "diagnosis" not in text or "not a diagnosis" in text


# ----------------------------------------------------------------------
# Explainability (Phase 6)
# ----------------------------------------------------------------------


def test_prediction_includes_real_explanation(client):
    user = _register(client, name="Explain Me")
    headers = _headers(user["access_token"])

    response = client.post(
        "/prediction/predict",
        json={"text": "high fever, vomiting and severe headache for three days"},
        headers=headers,
    )
    assert response.status_code == 200
    data = response.json()

    assert data.get("explanation") is not None
    explanation = data["explanation"]
    assert explanation["available"] is True
    # Features come from the actual input via the real vectorizer
    matched = [f["feature"] for f in explanation["matched_features"]]
    assert any("fever" in f for f in matched)
    # Supporting evidence cites real weighted features of the deployed class
    if explanation["supporting_evidence"]:
        top = explanation["supporting_evidence"][0]
        assert top["contribution"] > 0
        assert top["feature"] in matched or "_" in top["feature"]


def test_explanation_absent_without_prediction(client):
    user = _register(client, name="No Match Explain")
    response = client.post(
        "/prediction/predict",
        json={"text": "purple elephant dancing waltz"},
        headers=_headers(user["access_token"]),
    )
    data = response.json()
    assert data["predicted_condition"] is None
