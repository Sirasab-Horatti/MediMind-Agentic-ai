"""MediMind 13.1 - dataset audit, corroboration and contradiction safety.

These tests exercise safety behaviour, not diagnostic accuracy:

  * a multi-word fuzzy correction cannot introduce a new qualifier;
  * one approved rule alone cannot authorize a condition;
  * a reported negative test contradicts a condition it was supporting;
  * rejecting a supporting rule sends an approved profile back for revision;
  * the dataset audit reports measured gaps and review priority;
  * NEEDS_REVISION is a real, filterable review state.
"""

from __future__ import annotations

import uuid
from contextlib import contextmanager

from backend.database.tables import (
    Disease,
    DiseaseDiscriminator,
    RULE_REVIEW_NEEDS_REVISION,
    RULE_REVIEW_PENDING,
)
from nlp.symptom_normalizer import normalize_symptoms


@contextmanager
def _db():
    from backend.database import connection

    db = connection.SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _register(client) -> dict:
    suffix = uuid.uuid4().hex[:8]
    response = client.post(
        "/auth/register",
        json={
            "name": f"Audit User {suffix}",
            "email": f"audit-{suffix}@example.com",
            "password": "StrongPass123",
        },
    )
    assert response.status_code == 201, response.text
    return {"headers": {
        "Authorization": f"Bearer {response.json()['access_token']}"}}


def _malaria() -> dict:
    with _db() as db:
        disease = db.query(Disease).filter(
            Disease.canonical_name == "Malaria").one()
        rules = db.query(DiseaseDiscriminator).filter(
            DiseaseDiscriminator.disease_id == disease.id,
            DiseaseDiscriminator.finding_key.in_(
                ["exposure:malaria_endemic_travel", "chills"]),
        ).all()
        return {
            "id": disease.id,
            "rule_ids": [row.id for row in rules],
            "exposure_rule": next(
                row.id for row in rules
                if row.finding_key == "exposure:malaria_endemic_travel"),
        }


def _reset(malaria: dict) -> None:
    with _db() as db:
        for rule_id in malaria["rule_ids"]:
            rule = db.query(DiseaseDiscriminator).filter(
                DiseaseDiscriminator.id == rule_id).one()
            rule.review_status = RULE_REVIEW_PENDING
            rule.reviewed_by = None
            rule.reviewed_at = None
        disease = db.query(Disease).filter(Disease.id == malaria["id"]).one()
        disease.profile_status = RULE_REVIEW_PENDING
        disease.profile_reviewed_by = None
        disease.profile_reviewed_at = None
        db.commit()


def _approve(client, doctor_headers, ids):
    for rule_id in ids:
        response = client.post(
            f"/admin/clinical-knowledge/rules/{rule_id}/review",
            json={"decision": "APPROVE",
                  "note": "Reviewed against the cited national guidance."},
            headers=doctor_headers,
        )
        assert response.status_code == 200, response.text


def _assess(client, *, answers=None):
    """Fever + chills + headache in a 30-year-old, four days, travel yes."""
    user = _register(client)
    started = client.post(
        "/assessment/start",
        json={"text": "I have fever, chills and headache",
              "symptoms": ["fever", "chills", "headache"],
              "age": 30, "duration": "4 days"},
        headers=user["headers"],
    )
    assert started.status_code == 200, started.text
    start = started.json()
    if answers:
        answered = client.post(
            f"/assessment/{start['session_id']}/answers",
            json={"answers": answers},
            headers=user["headers"],
        )
        assert answered.status_code == 200, answered.text
    final = client.post(
        f"/assessment/{start['session_id']}/finalize",
        headers=user["headers"],
    )
    assert final.status_code == 200, final.text
    body = final.json()
    return body.get("patient_assessment") or body.get("assessment") or {}


def test_fuzzy_correction_cannot_invent_a_qualifier():
    result = normalize_symptoms("I have fever, headache")
    assert set(result["recognized"]) == {"fever", "headache"}
    assert "severe headache" not in result["recognized"]
    # A genuine misspelling of the qualifier is still repaired.
    repaired = normalize_symptoms("sever headache")
    assert repaired["recognized"] == ["severe headache"]
    # A curated variant must not also be fuzzy-matched to a different concept.
    # "tiredness" is 87.5% similar to "redness" but means fatigue only.
    tired = normalize_symptoms("I have fever, headache and tiredness")
    assert set(tired["recognized"]) == {"fever", "headache", "fatigue"}
    assert "redness" not in tired["recognized"]


def test_dataset_audit_reports_gaps_and_priority(client, doctor_headers):
    response = client.get(
        "/admin/clinical-knowledge/dataset-audit", headers=doctor_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["engine_version"] == "dataset-audit-13.1"
    summary = body["summary"]
    assert summary["conditions"] >= 40
    assert 0 < summary["average_completeness"] <= 1
    assert summary["rules_total"] >= 200
    assert body["profile_elements"]
    assert body["profiles"]
    order = [row["priority"]["score"] for row in body["profiles"]]
    assert order == sorted(order, reverse=True)
    assert any("Typical duration and progression" in
               [item["label"] for item in row["missing"]]
               for row in body["profiles"])


def test_needs_revision_is_filterable_and_audited(client, doctor_headers):
    malaria = _malaria()
    rule_id = malaria["exposure_rule"]
    try:
        response = client.post(
            f"/admin/clinical-knowledge/rules/{rule_id}/review",
            json={"decision": "NEEDS_REVISION",
                  "note": "Finding key should distinguish recent travel."},
            headers=doctor_headers,
        )
        assert response.status_code == 200, response.text
        assert response.json()["review_status"] == RULE_REVIEW_NEEDS_REVISION

        listing = client.get(
            "/admin/clinical-knowledge/rules?status=needs_revision",
            headers=doctor_headers).json()
        assert listing["status_filter"] == "needs_revision"
        assert any(row["id"] == rule_id for row in listing["rules"])
        assert listing["counts"]["NEEDS_REVISION"] >= 1

        detail = client.get(
            f"/admin/clinical-knowledge/rules/{rule_id}",
            headers=doctor_headers).json()
        assert detail["review"]["status"] == RULE_REVIEW_NEEDS_REVISION
        assert any("should distinguish" in (item["note"] or "")
                   for item in detail["review_history"])
        assert detail["priority"]["band"] in ("high", "medium", "routine")
        assert "risk_factors" in detail
        assert "supporting_evidence" in detail
        assert "missing_information" in detail
    finally:
        _reset(malaria)


def test_one_approved_rule_alone_cannot_authorize(client, doctor_headers):
    malaria = _malaria()
    try:
        _approve(client, doctor_headers, [malaria["exposure_rule"]])
        gate = _assess(client, answers={"q_travel": "yes"})
        assert gate.get("condition") is None
        assert gate["status"] in (
            "INSUFFICIENT_INFORMATION", "NEEDS_MORE_INFORMATION")
    finally:
        _reset(malaria)


def test_negative_test_blocks_supported_condition(client, doctor_headers):
    malaria = _malaria()
    try:
        _approve(client, doctor_headers, malaria["rule_ids"])
        profile = client.post(
            f"/admin/clinical-knowledge/profiles/{malaria['id']}/review",
            json={"decision": "APPROVE",
                  "note": "Reviewed against the cited national guidance."},
            headers=doctor_headers,
        )
        assert profile.status_code == 200, profile.text

        gate = _assess(client, answers={
            "q_travel": "yes", "q_test_malaria": "negative"})
        assert gate.get("condition") is None
    finally:
        _reset(malaria)


def test_rejecting_a_supporting_rule_downgrades_the_profile(
        client, doctor_headers):
    malaria = _malaria()
    try:
        _approve(client, doctor_headers, malaria["rule_ids"])
        profile = client.post(
            f"/admin/clinical-knowledge/profiles/{malaria['id']}/review",
            json={"decision": "APPROVE",
                  "note": "Reviewed against the cited national guidance."},
            headers=doctor_headers,
        )
        assert profile.status_code == 200, profile.text

        rejected = client.post(
            f"/admin/clinical-knowledge/rules/{malaria['rule_ids'][0]}/review",
            json={"decision": "REJECT",
                  "note": "The cited source does not support this finding."},
            headers=doctor_headers,
        )
        assert rejected.status_code == 200, rejected.text
        assert rejected.json()["profile_downgraded_to"] == (
            RULE_REVIEW_NEEDS_REVISION)
    finally:
        _reset(malaria)
