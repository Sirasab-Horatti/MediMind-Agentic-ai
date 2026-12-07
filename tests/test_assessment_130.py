"""MediMind 13.0 - clinical review workspace, improved gate and report safety.

These tests exercise behaviour, not diagnostic accuracy:

  * a condition is named only through a reported test, an approved rule or a
    reviewed-profile pattern;
  * pending/rejected rules never authorize anything;
  * review decisions are audited, filterable and permission-gated;
  * report evidence is used only when confirmed, current and identifiable;
  * follow-up questions carry discrimination metadata and can be corrected.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from contextlib import contextmanager

import pytest

from backend.database.tables import (
    Disease,
    DiseaseDiscriminator,
    MedicalReport,
    ReportObservation,
    RULE_REVIEW_PENDING,
)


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
            "name": f"Assessment User {suffix}",
            "email": f"a13-{suffix}@example.com",
            "password": "StrongPass123",
        },
    )
    assert response.status_code == 201, response.text
    return {
        "id": response.json()["user"]["id"],
        "headers": {"Authorization": f"Bearer {response.json()['access_token']}"},
    }


def _start(client, user, **payload):
    body = {"text": "I have fever and headache",
            "symptoms": ["fever", "headache"], **payload}
    response = client.post("/assessment/start", json=body, headers=user["headers"])
    assert response.status_code == 200, response.text
    return response.json()


def _final(client, user, session_id):
    response = client.post(
        f"/assessment/{session_id}/finalize", headers=user["headers"])
    assert response.status_code == 200, response.text
    return response.json()


def _malaria() -> Disease:
    with _db() as db:
        return db.query(Disease).filter(Disease.canonical_name == "Malaria").one()


def _rule_ids() -> list[int]:
    with _db() as db:
        malaria = db.query(Disease).filter(Disease.canonical_name == "Malaria").one()
        return [row.id for row in db.query(DiseaseDiscriminator).filter(
            DiseaseDiscriminator.disease_id == malaria.id,
            DiseaseDiscriminator.review_status == RULE_REVIEW_PENDING).all()]


def _set_rule(rule_id: int, status: str) -> None:
    with _db() as db:
        row = db.query(DiseaseDiscriminator).filter(
            DiseaseDiscriminator.id == rule_id).one()
        row.review_status = status
        row.reviewed_by = None
        row.reviewed_at = None
        db.commit()


def _set_profile(status: str) -> None:
    with _db() as db:
        disease = db.query(Disease).filter(Disease.canonical_name == "Malaria").one()
        disease.profile_status = status
        disease.profile_reviewed_by = None
        disease.profile_reviewed_at = None
        db.commit()


def _approve_rule_ids() -> list[int]:
    """Approve the malaria exposure + chills rules through the API."""
    with _db() as db:
        malaria = db.query(Disease).filter(Disease.canonical_name == "Malaria").one()
        rows = db.query(DiseaseDiscriminator).filter(
            DiseaseDiscriminator.disease_id == malaria.id,
            DiseaseDiscriminator.finding_key.in_(
                ["exposure:malaria_endemic_travel", "chills"]),
        ).all()
        return [row.id for row in rows]


def _make_report(user_id: int, *, observations=None, text=None,
                 report_date=None, extraction_status="DONE") -> int:
    with _db() as db:
        report = MedicalReport(
            user_id=user_id,
            report_type="OTHER",
            file_name="report.txt",
            stored_name=f"eval-{uuid.uuid4().hex}.txt",
            file_type="text/plain",
            file_size=100,
            extraction_status=extraction_status,
            extracted_text=text,
            report_date=report_date,
        )
        db.add(report)
        db.flush()
        for row in observations or []:
            db.add(ReportObservation(
                report_id=report.id,
                patient_id=user_id,
                specialty_code="GENERAL",
                parameter_code=row.get("code"),
                parameter_name=row.get("name", row.get("code")),
                value_text=row.get("value_text"),
                value_numeric=row.get("value_numeric"),
                unit=row.get("unit"),
                reference_text=row.get("reference_text"),
                status=row.get("status"),
            ))
        db.commit()
        return report.id


def _link(client, user, session_id: int, report_id: int):
    response = client.post(
        f"/assessment/{session_id}/report",
        json={"report_id": report_id},
        headers=user["headers"],
    )
    assert response.status_code == 200, response.text
    return response.json()


def _confirm(client, user, session_id: int, confirmed=True, identity=False):
    response = client.post(
        f"/assessment/{session_id}/report/confirm",
        json={"confirmed": confirmed, "confirm_identity": identity},
        headers=user["headers"],
    )
    assert response.status_code == 200, response.text
    return response.json()


# ----------------------------------------------------------------------
# 1. Clinical review workspace
# ----------------------------------------------------------------------

class TestReviewWorkspace:
    def test_pending_rules_are_filterable_and_detailed(
            self, client, doctor_headers):
        listing = client.get(
            "/admin/clinical-knowledge/rules?status=pending&limit=5",
            headers=doctor_headers).json()
        assert listing["counts"]["PENDING_REVIEW"] >= 1
        assert listing["can_approve"] is True
        rule = next(item for item in listing["rules"] if item["has_source"])

        detail = client.get(
            f"/admin/clinical-knowledge/rules/{rule['id']}",
            headers=doctor_headers).json()
        assert detail["condition"]["canonical_name"]
        assert detail["finding"]["label"]
        assert detail["source"]["url"]
        assert detail["affected_conditions"]
        assert detail["supporting_symptoms"]
        assert "checklist" in detail
        assert "review_history" in detail
        assert detail["permissions"]["can_approve"] is True

    def test_approved_rejected_and_retired_filters(self, client, doctor_headers):
        for status in ("approved", "rejected", "retired", "all"):
            response = client.get(
                f"/admin/clinical-knowledge/rules?status={status}&limit=1",
                headers=doctor_headers)
            assert response.status_code == 200, response.text
            assert response.json()["status_filter"] == status
        invalid = client.get(
            "/admin/clinical-knowledge/rules?status=maybe", headers=doctor_headers)
        assert invalid.status_code == 422

    def test_only_a_verified_doctor_can_approve(
            self, client, admin_headers, doctor_headers, auth_headers):
        rule_id = _rule_ids()[0]

        patient = client.get(
            "/admin/clinical-knowledge/rules", headers=auth_headers)
        assert patient.status_code == 403

        admin = client.post(
            f"/admin/clinical-knowledge/rules/{rule_id}/review",
            json={"decision": "APPROVE", "note": "Admin attempt to approve."},
            headers=admin_headers,
        )
        assert admin.status_code == 403

        missing_note = client.post(
            f"/admin/clinical-knowledge/rules/{rule_id}/review",
            json={"decision": "APPROVE"},
            headers=doctor_headers,
        )
        assert missing_note.status_code == 422

        approved = client.post(
            f"/admin/clinical-knowledge/rules/{rule_id}/review",
            json={"decision": "APPROVE",
                  "note": "Reviewed the relationship against the cited guidance."},
            headers=doctor_headers,
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["review_status"] == "APPROVED"

        history = client.get(
            f"/admin/clinical-knowledge/rules/{rule_id}/history",
            headers=doctor_headers).json()["history"]
        assert history[0]["new_status"] == "APPROVED"
        assert "cited guidance" in (history[0]["note"] or "")
        assert history[0]["clinical_reviewer_verified"] is True

        _set_rule(rule_id, RULE_REVIEW_PENDING)

    def test_rejection_is_distinct_from_retirement_and_needs_a_note(
            self, client, doctor_headers):
        with _db() as db:
            rule_id = db.query(DiseaseDiscriminator).filter(
                DiseaseDiscriminator.disease_id == _malaria().id,
                DiseaseDiscriminator.finding_key == "chills",
            ).one().id
        no_note = client.post(
            f"/admin/clinical-knowledge/rules/{rule_id}/review",
            json={"decision": "REJECT"},
            headers=doctor_headers,
        )
        assert no_note.status_code == 422

        rejected = client.post(
            f"/admin/clinical-knowledge/rules/{rule_id}/review",
            json={"decision": "REJECT",
                  "note": "Guidance does not support this relationship."},
            headers=doctor_headers,
        )
        assert rejected.status_code == 200, rejected.text
        assert rejected.json()["review_status"] == "REJECTED"

        filtered = client.get(
            "/admin/clinical-knowledge/rules?status=rejected&limit=200",
            headers=doctor_headers).json()
        assert rule_id in {row["id"] for row in filtered["rules"]}

        # A rejected rule must not support anything in the reasoning engine.
        from backend.services import evidence_reasoning

        with _db() as db:
            result = evidence_reasoning.reason(
                db, symptoms=["fever", "headache", "chills"],
                exposures=["malaria_endemic_travel"], duration_days=4)
        malaria = next(
            (row for row in result["possible_conditions"]
             if row["canonical_name"] == "Malaria"), None)
        if malaria is not None:
            assert "chills" not in {
                item["finding_key"] for item in malaria["discriminating_features"]
            }

        _set_rule(rule_id, RULE_REVIEW_PENDING)


# ----------------------------------------------------------------------
# 2. Improved gate
# ----------------------------------------------------------------------

class TestGateRoutes:
    def test_pending_rules_cannot_authorize_a_specific_pattern(self, client):
        user = _register(client)
        started = _start(
            client, user, age=30, duration="4 days",
            symptoms=["fever", "headache", "chills"],
        )
        final = _final(client, user, started["session_id"])
        assert final["assessment_status"] in (
            "INSUFFICIENT_INFORMATION", "NEEDS_MORE_INFORMATION")
        assert not final["assessment"].get("condition")
        authorization = final["assessment"]["authorization"]
        assert authorization["authorized"] is False
        assert authorization["routes"] == []
        assert authorization["blocked_by"]

    def test_reviewed_profile_pattern_names_a_condition_without_a_test(
            self, client, doctor_headers):
        rule_ids = []
        try:
            for rule_id in _approve_rule_ids():
                response = client.post(
                    f"/admin/clinical-knowledge/rules/{rule_id}/review",
                    json={"decision": "APPROVE",
                          "note": "Characteristic finding reviewed for this condition."},
                    headers=doctor_headers,
                )
                assert response.status_code == 200, response.text
                rule_ids.append(rule_id)

            malaria = _malaria()
            profile = client.post(
                f"/admin/clinical-knowledge/profiles/{malaria.id}/review",
                json={"decision": "APPROVE",
                      "note": "Profile reviewed against the cited national guidance."},
                headers=doctor_headers,
            )
            assert profile.status_code == 200, profile.text
            assert profile.json()["profile_status"] == "APPROVED"

            user = _register(client)
            started = _start(
                client, user, age=30, duration="4 days",
                symptoms=["fever", "chills", "headache"],
            )
            answers = {q["id"]: "yes" for q in started["questions"]
                       if q["kind"] == "exposure"}
            answers["q_travel"] = "yes"
            if answers:
                client.post(
                    f"/assessment/{started['session_id']}/answers",
                    json={"answers": answers}, headers=user["headers"])
            final = _final(client, user, started["session_id"])
            gate = final["assessment"]
            assert gate["status"] == "POSSIBLE_CONDITION", gate
            assert "REVIEWED_PROFILE_PATTERN" in gate["authorization"]["routes"]
            assert "REPORTED_TEST" not in gate["authorization"]["routes"]
            assert gate["condition"]["review"]["reviewed"] is True
            assert gate["condition"]["authorization_routes"]
        finally:
            for rule_id in rule_ids:
                _set_rule(rule_id, RULE_REVIEW_PENDING)
            _set_profile(RULE_REVIEW_PENDING)

    def test_abstention_explains_what_is_missing_without_probabilities(self, client):
        user = _register(client)
        started = _start(
            client, user, age=30, duration="4 days",
            symptoms=["fever", "headache", "chills"],
        )
        final = _final(client, user, started["session_id"])
        explanation = final["assessment"]["explanation"]
        assert explanation["no_numeric_probability"] is True
        assert explanation["not_a_diagnosis"] is True
        assert explanation["confidence_statement"]
        assert explanation["unknown_information"]
        assert "probability" not in str(
            final["assessment"]["condition"] if "condition" in
            final["assessment"] else "").lower()


# ----------------------------------------------------------------------
# 3. Report intelligence
# ----------------------------------------------------------------------

class TestReportIntelligence:
    def test_unconfirmed_report_changes_nothing(self, client):
        user = _register(client)
        started = _start(client, user, age=30, duration="4 days",
                         symptoms=["fever", "headache"])
        report_id = _make_report(
            user["id"],
            observations=[{"code": "MALARIA_RDT", "name": "Malaria RDT",
                           "value_text": "positive"}],
        )
        body = _link(client, user, started["session_id"], report_id)
        snapshot = body["report"]
        assert snapshot["confirmation_required"] is True
        assert snapshot["confirmed"] is False
        final = _final(client, user, started["session_id"])
        assert final["assessment_status"] != "POSSIBLE_CONDITION"

    def test_stale_report_results_are_not_used(self, client):
        user = _register(client)
        started = _start(client, user, age=30, duration="4 days",
                         symptoms=["fever", "headache"])
        old = datetime.now(timezone.utc) - timedelta(days=900)
        report_id = _make_report(
            user["id"], report_date=old,
            observations=[{"code": "MALARIA_RDT", "name": "Malaria RDT",
                           "value_text": "positive"}],
        )
        body = _link(client, user, started["session_id"], report_id)
        assert body["report"]["stale"] is True
        _confirm(client, user, started["session_id"])
        final = _final(client, user, started["session_id"])
        assert final["assessment_status"] != "POSSIBLE_CONDITION"

    def test_identity_mismatch_requires_explicit_confirmation(self, client):
        user = _register(client)
        started = _start(client, user, age=30, duration="4 days",
                         symptoms=["fever", "headache"])
        report_id = _make_report(
            user["id"],
            text="Name: Ramesh Kumar\nMalaria RDT: positive\n",
            observations=[{"code": "MALARIA_RDT", "name": "Malaria RDT",
                           "value_text": "positive"}],
        )
        body = _link(client, user, started["session_id"], report_id)
        assert body["report"]["identity"]["mismatch_suspected"] is True
        _confirm(client, user, started["session_id"])
        final = _final(client, user, started["session_id"])
        assert final["assessment_status"] != "POSSIBLE_CONDITION"

        _confirm(client, user, started["session_id"], identity=True)
        final = _final(client, user, started["session_id"])
        assert final["assessment_status"] == "POSSIBLE_CONDITION"
        assert final["assessment"]["authorization"]["primary_route"] == "REPORTED_TEST"

    def test_units_missing_values_and_unrecognised_tests_are_flagged(self, client):
        user = _register(client)
        started = _start(client, user, age=30, duration="4 days",
                         symptoms=["fever", "headache"])
        report_id = _make_report(
            user["id"],
            observations=[
                {"code": "HGB", "name": "Haemoglobin", "value_numeric": 9.1,
                 "status": "LOW"},
                {"code": "ODD_TEST", "name": "Some special panel",
                 "value_text": "equivocal"},
                {"code": "PLT", "name": "Platelets"},
            ],
        )
        body = _link(client, user, started["session_id"], report_id)
        snapshot = body["report"]
        assert snapshot["unit_issues"]
        assert "Platelets" in snapshot["missing_values"]
        assert "Some special panel" in snapshot["unrecognised_rows"]
        # Nothing was converted or invented.
        assert snapshot["extracted_rows"]

    def test_contradictory_results_are_not_positive_evidence(self, client):
        user = _register(client)
        started = _start(client, user, age=30, duration="4 days",
                         symptoms=["fever", "headache"])
        report_id = _make_report(
            user["id"],
            observations=[
                {"code": "MALARIA_RDT", "name": "Malaria RDT",
                 "value_text": "positive"},
                {"code": "malaria_rdt", "name": "Malaria RDT (repeat)",
                 "value_text": "negative"},
            ],
        )
        body = _link(client, user, started["session_id"], report_id)
        snapshot = body["report"]
        assert snapshot["conflicting_tests"] == ["malaria_rdt"]
        assert snapshot["note"].startswith("The document contains conflicting")
        _confirm(client, user, started["session_id"])
        final = _final(client, user, started["session_id"])
        assert final["assessment_status"] != "POSSIBLE_CONDITION"

    def test_ocr_reports_unavailability_honestly(self):
        from backend.services import report_ocr

        status = report_ocr.engine_status()
        assert set(status) >= {"available", "engine", "reason"}
        if not status["available"]:
            result = report_ocr.extract_image_text(b"\x89PNG", "image/png")
            assert result["available"] is False
            assert result["reliable"] is False
            assert result["text"] == ""
            assert result["reason"]


# ----------------------------------------------------------------------
# 4. Adaptive questions and corrections
# ----------------------------------------------------------------------

class TestQuestionsAndCorrections:
    def test_questions_carry_discrimination_metadata(self, client):
        user = _register(client)
        body = _start(client, user, age=30, duration="4 days")
        questions = body["questions"]
        assert 0 < len(questions) <= 6
        ids = [q["id"] for q in questions]
        assert len(ids) == len(set(ids))
        for question in questions:
            assert question["categories"]
            assert 0.0 <= question["information_gain"] <= 1.0
            assert question["prompt"]
        assert any(
            q["may_distinguish"] or q["category"] in (
                "emergency_symptom", "duration_and_progression",
                "characteristic_finding", "documented_finding")
            for q in questions
        )

    def test_answers_can_be_corrected_before_finalising(self, client):
        user = _register(client)
        started = _start(client, user, age=30, duration="4 days")
        question = next(
            q for q in started["questions"] if q["kind"] in ("symptom", "exposure"))
        first = client.post(
            f"/assessment/{started['session_id']}/answers",
            json={"answers": {question["id"]: "no"}},
            headers=user["headers"],
        )
        assert first.status_code == 200, first.text

        corrected = client.post(
            f"/assessment/{started['session_id']}/answers/correct",
            json={"answers": {question["id"]: "yes"}},
            headers=user["headers"],
        )
        assert corrected.status_code == 200, corrected.text
        body = corrected.json()
        assert question["id"] in body["corrected_questions"]
        assert body["answers"][question["id"]] == "yes"
        assert question["id"] not in body["skipped_questions"]

    def test_cannot_correct_a_completed_assessment(self, client):
        user = _register(client)
        started = _start(client, user, age=30, duration="4 days")
        _final(client, user, started["session_id"])
        response = client.post(
            f"/assessment/{started['session_id']}/answers/correct",
            json={"answers": {"q_chills": "yes"}},
            headers=user["headers"],
        )
        assert response.status_code == 409
