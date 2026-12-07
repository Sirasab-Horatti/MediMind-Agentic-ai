"""
MediMind 9.1 - disease intelligence, differential assessment & report linking.

Adds coverage for the 9.1 layer WITHOUT modifying the 9.0/8.5 suites:

  * symptom normalization (variants, misspellings, negation, Kannada/Hindi)
  * deterministic red-flag combinations (independent of any model)
  * differential assessment API (auth, ranking, missing info, urgency)
  * provenanced disease knowledge endpoint
  * report -> disease knowledge integration (verbatim values, honest gaps)
  * patient/report authorization and audit logging
"""

from __future__ import annotations

import uuid

import pytest

from backend.utils import audit


def _db():
    """Resolve SessionLocal AT CALL TIME so tests hit the swapped engine."""
    from backend.database.connection import SessionLocal

    return SessionLocal()


def _find_disease_id(name: str) -> int:
    from backend.database.tables import Disease

    with _db() as db:
        row = db.query(Disease).filter(Disease.canonical_name == name).first()
        assert row is not None, f"{name} must be seeded"
        return row.id


def _register(client) -> dict:
    suffix = uuid.uuid4().hex[:8]
    response = client.post(
        "/auth/register",
        json={
            "name": f"NineOne {suffix}",
            "email": f"nineone-{suffix}@example.com",
            "password": "TestPass123!",
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    return {
        "id": body["user"]["id"],
        "headers": {"Authorization": f"Bearer {body['access_token']}"},
    }


# ----------------------------------------------------------------------
# Recognition
# ----------------------------------------------------------------------

class TestSymptomNormalization:
    def test_variants_map_to_canonical_concepts(self):
        from nlp.symptom_normalizer import normalize_symptoms

        result = normalize_symptoms("pain in the chest and trouble breathing")
        assert "chest pain" in result["recognized"]
        assert "difficulty breathing" in result["recognized"]
        assert result["raw_text"] == "pain in the chest and trouble breathing"

    def test_misspellings_are_corrected(self):
        from nlp.symptom_normalizer import normalize_symptoms

        result = normalize_symptoms("fevr and cought with cheast pane")
        assert {"fever", "cough", "chest pain"} <= set(result["recognized"])
        assert any(v["method"] == "misspelling_correction"
                   for v in result["variants_found"])

    def test_negated_symptom_is_not_reported(self):
        from nlp.symptom_normalizer import normalize_symptoms

        result = normalize_symptoms("no chest pain, but fever and nausea")
        assert "chest pain" in result["negated"]
        assert "chest pain" not in result["recognized"]
        assert "fever" in result["recognized"]

    def test_kannada_chest_pain_and_breathing(self):
        from nlp.symptom_normalizer import normalize_symptoms

        result = normalize_symptoms(
            "ನನ್ನ ಎದೆಯಲ್ಲಿ ನೋವು ಮತ್ತು ಉಸಿರಾಟದ ತೊಂದರೆ ಇದೆ", "kn")
        assert "chest pain" in result["recognized"]
        assert "difficulty breathing" in result["recognized"]
        assert result["source_language"] == "kn"

    def test_hindi_chest_pain_and_breathing(self):
        from nlp.symptom_normalizer import normalize_symptoms

        result = normalize_symptoms(
            "मुझे सीने में दर्द और सांस लेने में तकलीफ है", "hi")
        assert "chest pain" in result["recognized"]
        assert "difficulty breathing" in result["recognized"]

    def test_upper_abdominal_burning_variant(self):
        from nlp.symptom_normalizer import normalize_symptoms

        result = normalize_symptoms("burning pain in upper abdomen and nausea")
        assert "upper abdominal pain" in result["recognized"]
        assert "nausea" in result["recognized"]

    def test_unknown_text_never_invents_a_symptom(self):
        from nlp.symptom_normalizer import normalize_symptoms

        result = normalize_symptoms("I feel generally unwell today")
        assert result["recognized"] == []


# ----------------------------------------------------------------------
# Deterministic red flags
# ----------------------------------------------------------------------

class TestRedFlagEngine:
    def test_chest_pain_with_breathing_difficulty_is_emergency(self):
        from backend.services import red_flag_engine

        flags = red_flag_engine.evaluate(["chest pain", "difficulty breathing"])
        assert any(f["rule_code"] == "RF.CHEST.BREATHING" for f in flags)
        assert all(f["independent_of_model"] for f in flags)

    def test_single_common_symptom_does_not_escalate(self):
        from backend.services import red_flag_engine

        assert red_flag_engine.evaluate(["cough"]) == []

    def test_severe_breathlessness_escalates_only_when_severe(self):
        from backend.services import red_flag_engine

        assert red_flag_engine.evaluate(["difficulty breathing"]) == []
        flags = red_flag_engine.evaluate(["difficulty breathing"], severity="severe")
        assert any(f["action"] == red_flag_engine.EMERGENCY for f in flags)

    def test_stroke_pattern(self):
        from backend.services import red_flag_engine

        flags = red_flag_engine.evaluate(["sudden weakness", "speech difficulty"])
        assert any(f["rule_code"] == "RF.STROKE.FAST" for f in flags)

    def test_crisis_language_uses_raw_text(self):
        from backend.services import red_flag_engine

        flags = red_flag_engine.evaluate([], "I want to end my life")
        assert any(f["rule_code"] == "RF.SELF_HARM.LANGUAGE" for f in flags)

    def test_catalogue_is_safe(self):
        from backend.services import red_flag_engine

        rules = red_flag_engine.rules_catalogue()
        assert len(rules) >= 10
        assert all(r["action"] in {"EMERGENCY_CARE", "URGENT_REVIEW",
                                   "PROMPT_PROFESSIONAL_REVIEW"} for r in rules)


# ----------------------------------------------------------------------
# Differential assessment API
# ----------------------------------------------------------------------

class TestDifferentialAPI:
    def test_requires_authentication(self, client):
        response = client.post(
            "/clinical/differential/assess", json={"text": "fever and cough"})
        assert response.status_code in (401, 403)

    def test_rejects_empty_input(self, client, auth_headers):
        response = client.post(
            "/clinical/differential/assess", json={}, headers=auth_headers)
        assert response.status_code == 422

    def test_returns_explainable_conditions(self, client, auth_headers):
        response = client.post(
            "/clinical/differential/assess",
            json={"text": "fever and cough"},
            headers=auth_headers,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["not_a_diagnosis"] is True
        assert body["ml_prediction_unchanged"] is True
        assert body["engine_version"] == "clinical-intelligence-13.8"
        assert body["limitations"]
        assert body["recognized_symptoms"]["canonical"]
        assert body["possible_conditions"]
        first = body["possible_conditions"][0]
        for key in ("supporting_symptoms", "knowledge_relevance", "ranking_score",
                    "missing_information", "why_it_appeared", "evidence_sources"):
            assert key in first
        assert 0.0 <= first["ranking_score"] <= 1.0
        # The model block never claims clinical probability.
        assert "confidence_vs_probability" in body["model"]

    def test_no_condition_without_supporting_evidence(self, client, auth_headers):
        """Every ranked condition must be backed by a matched symptom OR a
        model ranking - never a bare, unsupported guess."""
        response = client.post(
            "/clinical/differential/assess",
            json={"text": "headache"},
            headers=auth_headers,
        )
        assert response.status_code == 200
        for condition in response.json()["possible_conditions"]:
            assert condition["supporting_symptoms"] or condition["model_confidence"] is not None

    def test_multiple_symptoms_rank_the_matching_condition(self, client, auth_headers):
        response = client.post(
            "/clinical/differential/assess",
            json={"text": "fever, cough, night sweats and weight loss"},
            headers=auth_headers,
        )
        body = response.json()
        names = [c["canonical_name"] for c in body["possible_conditions"]]
        assert "Pulmonary tuberculosis" in names[:3]

    def test_similar_symptoms_produce_differential_list(self, client, auth_headers):
        response = client.post(
            "/clinical/differential/assess",
            json={"text": "burning pain in upper abdomen and nausea"},
            headers=auth_headers,
        )
        names = [c["canonical_name"] for c in response.json()["possible_conditions"]]
        assert "Gastritis" in names or "Peptic ulcer disease" in names

    def test_misspelled_input_is_recognized(self, client, auth_headers):
        response = client.post(
            "/clinical/differential/assess",
            json={"text": "fevr and cought with cheast pane"},
            headers=auth_headers,
        )
        canonical = response.json()["recognized_symptoms"]["canonical"]
        assert {"fever", "cough", "chest pain"} <= set(canonical)

    def test_kannada_input_reaches_the_engine(self, client, auth_headers):
        response = client.post(
            "/clinical/differential/assess",
            json={"text": "ನನ್ನ ಎದೆಯಲ್ಲಿ ನೋವು ಮತ್ತು ಉಸಿರಾಟದ ತೊಂದರೆ ಇದೆ",
                  "language": "kn"},
            headers=auth_headers,
        )
        body = response.json()
        assert {"chest pain", "difficulty breathing"} <= set(
            body["recognized_symptoms"]["canonical"])
        assert body["urgent_warning"] is True

    def test_severity_escalation_is_reported(self, client, auth_headers):
        response = client.post(
            "/clinical/differential/assess",
            json={"text": "shortness of breath", "severity": "severe"},
            headers=auth_headers,
        )
        body = response.json()
        assert body["urgent_warning"] is True
        assert any(f["action"] == "EMERGENCY_CARE" for f in body["red_flags"])

    def test_missing_context_is_reported_not_assumed(self, client, auth_headers):
        response = client.post(
            "/clinical/differential/assess",
            json={"text": "fever"},
            headers=auth_headers,
        )
        body = response.json()
        fields = {item["field"] for item in body["questions_to_ask"]}
        assert {"age", "sex", "duration", "severity"} <= fields
        assert body["context_used"]["age"] is None

    def test_lab_values_link_to_documented_findings(self, client, auth_headers):
        response = client.post(
            "/clinical/differential/assess",
            json={
                "text": "fatigue and breathlessness",
                "lab_values": [{"parameter_code": "hemoglobin", "value": 9.0,
                                 "unit": "g/dL"}],
            },
            headers=auth_headers,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["context_used"]["lab_values_provided"] == ["hemoglobin"]
        linked = [
            condition for condition in body["possible_conditions"]
            if condition["documented_lab_findings"]
        ]
        assert linked, "a supplied lab value must link to documented findings"
        finding = linked[0]["documented_lab_findings"][0]
        assert finding["value"] == 9.0
        assert finding["unit"] == "g/dL"

    def test_conflicting_symptoms_do_not_crash(self, client, auth_headers):
        response = client.post(
            "/clinical/differential/assess",
            json={"text": "diarrhea and constipation"},
            headers=auth_headers,
        )
        assert response.status_code == 200
        assert {"diarrhea", "constipation"} <= set(
            response.json()["recognized_symptoms"]["canonical"])

    def test_patient_context_requires_authorization(self, client, auth_headers):
        other = _register(client)
        response = client.post(
            "/clinical/differential/assess",
            json={"text": "fever", "patient_id": other["id"]},
            headers=auth_headers,
        )
        assert response.status_code == 403

    def test_own_patient_context_is_allowed(self, client, auth_headers):
        me = client.get("/auth/me", headers=auth_headers)
        assert me.status_code == 200
        own_id = me.json()["id"]
        response = client.post(
            "/clinical/differential/assess",
            json={"text": "fever and cough", "patient_id": own_id},
            headers=auth_headers,
        )
        assert response.status_code == 200
        assert response.json()["context_sources"]["patient_context"] is True

    def test_assessment_is_audited(self, client, auth_headers):
        from backend.database.tables import AuditLog

        client.post(
            "/clinical/differential/assess",
            json={"text": "fever and cough"},
            headers=auth_headers,
        )
        with _db() as db:
            row = db.query(AuditLog).filter(
                AuditLog.action == audit.ACTION_DIFFERENTIAL_ASSESSED
            ).order_by(AuditLog.id.desc()).first()
        assert row is not None
        assert row.event_metadata is not None
        # No symptom text may be persisted in the audit trail.
        assert "fever" not in (row.event_metadata or "")


# ----------------------------------------------------------------------
# Disease knowledge
# ----------------------------------------------------------------------

class TestDiseaseKnowledgeAPI:
    def test_knowledge_detail_has_provenance(self, client, auth_headers):
        disease_id = _find_disease_id("Pulmonary tuberculosis")
        response = client.get(
            f"/clinical/diseases/{disease_id}/knowledge", headers=auth_headers)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["canonical_name"] == "Pulmonary tuberculosis"
        assert body["symptoms"]
        assert any(s.get("source") for s in body["symptoms"])
        assert body["risk_factors"]
        assert body["note"]

    def test_unknown_disease_is_404(self, client, auth_headers):
        response = client.get(
            "/clinical/diseases/999999/knowledge", headers=auth_headers)
        assert response.status_code == 404

    def test_red_flag_catalogue_endpoint(self, client, auth_headers):
        response = client.get("/clinical/red-flags/rules", headers=auth_headers)
        assert response.status_code == 200
        body = response.json()
        assert body["combination_rules"]
        assert body["independent_of_model"] is True

    def test_knowledge_endpoints_require_auth(self, client):
        assert client.get("/clinical/red-flags/rules").status_code in (401, 403)
        assert client.get(
            "/clinical/report-integration/types").status_code in (401, 403)


# ----------------------------------------------------------------------
# Report integration
# ----------------------------------------------------------------------

class TestReportIntegration:
    def test_types_are_honest_about_analyzers(self, client, auth_headers):
        response = client.get(
            "/clinical/report-integration/types", headers=auth_headers)
        assert response.status_code == 200
        body = response.json()
        assert "CARDIAC" in body["report_types"]
        assert "implemented" in body["report_types"]["CARDIAC"]["analyzer"]
        assert "not implemented" in body["report_types"]["CBC"]["analyzer"]

    def test_observations_link_to_knowledge_without_reinterpreting(self, client, auth_headers):
        response = client.post(
            "/clinical/report-integration/analyze",
            json={
                "report_type": "RENAL",
                "observations": [
                    {"parameter_code": "creatinine", "value": 2.1, "unit": "mg/dL"},
                    {"parameter_code": "unknown_marker", "value": 9},
                ],
            },
            headers=auth_headers,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["supported"] is True
        used = {row["parameter_code"]: row for row in body["values_used"]}
        assert used["creatinine"]["value"] == 2.1
        assert used["creatinine"]["unit"] == "mg/dL"
        assert "unknown_marker" in body["unmapped_parameters"]
        names = [c["canonical_name"] for c in body["candidates"]]
        assert "Chronic kidney disease" in names

    def test_unsupported_type_performs_no_analysis(self, client, auth_headers):
        response = client.post(
            "/clinical/report-integration/analyze",
            json={"report_type": "OTHER", "observations": [
                {"parameter_code": "creatinine", "value": 2.1}]},
            headers=auth_headers,
        )
        assert response.status_code == 200
        body = response.json()
        assert body["supported"] is False
        assert body["candidates"] == []

    def test_requires_input_and_auth(self, client, auth_headers):
        assert client.post(
            "/clinical/report-integration/analyze",
            json={"observations": []},
            headers=auth_headers,
        ).status_code == 422
        assert client.post(
            "/clinical/report-integration/analyze",
            json={"observations": [{"parameter_code": "creatinine", "value": 1}]},
        ).status_code in (401, 403)

    def test_report_from_another_patient_is_forbidden(self, client, auth_headers):
        # A non-existent report must not leak existence either.
        response = client.post(
            "/clinical/report-integration/analyze",
            json={"report_id": 999999},
            headers=auth_headers,
        )
        assert response.status_code == 404

    def _make_report(self, owner_id: int, parameter_code: str, value: float, unit: str) -> int:
        from backend.database.tables import MedicalReport, ReportObservation

        with _db() as db:
            report = MedicalReport(
                user_id=owner_id,
                report_type="RENAL",
                file_name="renal.pdf",
                stored_name="opaque-renal.pdf",
                file_type="application/pdf",
                file_size=1024,
            )
            db.add(report)
            db.flush()
            db.add(ReportObservation(
                report_id=report.id,
                patient_id=owner_id,
                specialty_code="RENAL",
                parameter_code=parameter_code,
                parameter_name=parameter_code,
                value_numeric=value,
                unit=unit,
            ))
            db.commit()
            return report.id

    def test_stored_report_values_are_used_verbatim(self, client, auth_headers):
        me = client.get("/auth/me", headers=auth_headers).json()
        report_id = self._make_report(me["id"], "creatinine", 1.9, "mg/dL")

        response = client.post(
            "/clinical/report-integration/analyze",
            json={"report_id": report_id},
            headers=auth_headers,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["report_id"] == report_id
        assert body["values_used"][0]["parameter_code"] == "creatinine"
        assert body["values_used"][0]["value"] == 1.9
        assert body["values_used"][0]["unit"] == "mg/dL"
        assert any(c["canonical_name"] == "Chronic kidney disease"
                   for c in body["candidates"])

    def test_another_users_report_is_forbidden(self, client, auth_headers):
        other = _register(client)
        report_id = self._make_report(other["id"], "creatinine", 1.4, "mg/dL")

        response = client.post(
            "/clinical/report-integration/analyze",
            json={"report_id": report_id},
            headers=auth_headers,
        )
        assert response.status_code == 403


# ----------------------------------------------------------------------
# Evaluation artifacts (Phase 6)
# ----------------------------------------------------------------------

class TestEvaluationEvidence:
    def test_evaluation_suite_report_exists_and_is_not_promoted(self):
        import json
        from pathlib import Path

        path = Path("ml/models/evaluation_suite.json")
        assert path.exists(), "run ml/evaluation_suite.py first"
        report = json.loads(path.read_text(encoding="utf-8"))
        assert report["promotion"]["promoted"] is False
        assert report["models"]
        assert report["leakage"]["verdict"]
        for metrics in report["models"].values():
            assert 0.0 <= metrics["accuracy"] <= 1.0
            assert metrics["top3_accuracy"] is None or metrics["top3_accuracy"] <= 1.0
            assert "ece_top1" in metrics
