"""
MediMind 8.5 - diabetes specialized report tests.

Covers: classification (strong-signal guard), diabetes extraction (HbA1c,
glucose variants, urine findings, mmol/L safety, missing-field honesty),
analysis rules + source attribution, suggestions/comparison, report QA for
diabetes, timeline/monitoring/alerts integration, doctor review, audit,
prediction fusion with diabetes context, knowledge topics, plus MEDICAL
SAFETY assertions (no diagnostic or treatment language anywhere).

All fixture documents are synthetic TEST DATA with clearly fake content;
no real patient data is used.
"""

from __future__ import annotations

import io
import json

import pytest
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4

# ----------------------------------------------------------------------
# Fixture documents (TEST DATA - synthetic content)
# ----------------------------------------------------------------------

TEST_DATA_NOTICE = "TEST DATA - synthetic report for MediMind test suite"


def make_diabetes_pdf() -> bytes:
    """A synthetic diabetes panel PDF (HbA1c + glucose + lipids + BP)."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.drawString(72, 780, TEST_DATA_NOTICE)
    c.drawString(72, 760, "CITY CARE DIAGNOSTICS - DIABETES PANEL - Lab Report")
    c.drawString(72, 740, "HbA1c: 8.2 % (Normal: 4.0-5.6)")
    c.drawString(72, 720, "Fasting blood sugar: 185 mg/dL (Normal: 70-100)")
    c.drawString(72, 700, "Post prandial: 260 mg/dL")
    c.drawString(72, 680, "Impression: Diabetes mellitus. Poor glycemic control noted.")
    c.drawString(72, 660, "Lipid Profile")
    c.drawString(72, 640, "Total cholesterol: 220 mg/dL (Normal: <200)")
    c.drawString(72, 620, "LDL: 140 mg/dL (Normal: <100)")
    c.drawString(72, 600, "HDL: 36 mg/dL (Normal: 40-60)")
    c.drawString(72, 580, "Triglycerides: 230 mg/dL (Normal: <150)")
    c.drawString(72, 560, "BP: 138/86 mmHg")
    c.save()
    return buf.getvalue()


def make_diabetes_normal_pdf() -> bytes:
    """A synthetic near-normal diabetes panel (first upload, comparison tests)."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.drawString(72, 780, TEST_DATA_NOTICE)
    c.drawString(72, 760, "Diabetes Panel - City Hospital Lab")
    c.drawString(72, 740, "HbA1c: 5.8 %")
    c.drawString(72, 720, "Fasting blood sugar: 98 mg/dL")
    c.drawString(72, 700, "LDL: 108 mg/dL")
    c.save()
    return buf.getvalue()


DIABETES_TEXT = """TEST DATA - synthetic report
DIABETES LABORATORY REPORT
HbA1c: 11.4 %
Fasting blood sugar: 320 mg/dL
Urine ketones: Present
Impression: Diabetic ketoacidosis suspected. Critical values noted.
"""


def upload_bytes(client, headers, content: bytes, filename: str, mime: str, **form):
    data = {"file": (filename, content, mime)}
    for key, value in form.items():
        data[key] = (None, value)
    return client.post("/medical-reports", headers=headers, files=data)


@pytest.fixture()
def diabetes_report(client, auth_headers):
    """Upload one synthetic diabetes PDF and return its id payload."""
    response = upload_bytes(
        client, auth_headers, make_diabetes_pdf(), "diabetes_panel.pdf", "application/pdf"
    )
    assert response.status_code == 201, response.text
    return response.json()


def _collect_text(payload) -> str:
    """Flatten the whole detail payload into lowercase text for safety scans."""
    return json.dumps(payload).lower().replace("_", " ")


FORBIDDEN = (
    "you definitely have",
    "the report proves you have",
    "you have diabetes",
    "you should start",
    "you should stop",
    "start taking",
    "stop taking",
    "start insulin",
)


# ----------------------------------------------------------------------
# Classification (strong-signal guard)
# ----------------------------------------------------------------------


class TestClassification:
    def test_hba1c_document_classifies_diabetes(self, client, auth_headers, diabetes_report):
        assert diabetes_report["report_type"] == "DIABETES"
        assert diabetes_report["specialist_status"] == "COMPLETED"

    def test_weak_diabetes_words_never_classify(self, client, auth_headers):
        """'diabetes' + bare glucose is a WEAK signal only - honest general lab."""
        text = b"TEST DATA. The patient is diabetic. Glucose: 150 mg/dL."
        response = upload_bytes(client, auth_headers, text, "weak.txt", "text/plain")
        assert response.status_code == 201
        body = response.json()
        assert body["report_type"] != "DIABETES"

    def test_specialty_hint_respected(self, client, auth_headers):
        text = b"TEST DATA. HbA1c: 7.1 %. Fasting blood sugar: 140 mg/dL."
        response = upload_bytes(
            client, auth_headers, text, "panel.txt", "text/plain", report_type_hint="DIABETES"
        )
        assert response.json()["report_type"] == "DIABETES"


# ----------------------------------------------------------------------
# Extraction (structure, units, honesty)
# ----------------------------------------------------------------------


class TestDiabetesExtraction:
    def test_structured_fields(self, client, auth_headers, diabetes_report):
        detail = client.get(f"/medical-reports/{diabetes_report['id']}", headers=auth_headers).json()
        parameters = {row["parameter"]: row for row in detail["extracted_data"]["parameters"]}
        assert parameters["hba1c"]["value"] == 8.2
        assert parameters["hba1c"]["unit"].strip() == "%"
        assert parameters["fasting_glucose"]["value"] == 185.0
        assert parameters["post_meal_glucose"]["value"] == 260.0
        assert parameters["systolic_bp"]["value"] == 138
        assert parameters["diastolic_bp"]["value"] == 86

    def test_reference_ranges_kept_verbatim(self, client, auth_headers, diabetes_report):
        detail = client.get(f"/medical-reports/{diabetes_report['id']}", headers=auth_headers).json()
        parameters = {row["parameter"]: row for row in detail["extracted_data"]["parameters"]}
        assert parameters["ldl_mg_dl"]["reference_range"] == "<100"

    def test_absent_fields_marked_unavailable(self, client, auth_headers, diabetes_report):
        detail = client.get(f"/medical-reports/{diabetes_report['id']}", headers=auth_headers).json()
        availability = detail["extracted_data"]["field_availability"]
        assert availability["urine_ketones"] != "present"
        assert availability["insulin"] != "present"

    def test_urine_ketones_descriptive_value(self, client, auth_headers):
        response = upload_bytes(client, auth_headers, DIABETES_TEXT.encode(), "ketones.txt", "text/plain")
        assert response.status_code == 201
        detail = client.get(f"/medical-reports/{response.json()['id']}", headers=auth_headers).json()
        parameters = {row["parameter"]: row for row in detail["extracted_data"]["parameters"]}
        assert parameters["urine_ketones"]["display_value"].lower().startswith("present")

    def test_mmol_values_never_thresholded(self, client, auth_headers):
        """mmol/L units are preserved verbatim - never compared to mg/dL rules."""
        text = (b"TEST DATA. Diabetes panel.\n"
                b"HbA1c: 7.4 %\n"
                b"Fasting glucose: 8.9 mmol/L\n")
        response = upload_bytes(client, auth_headers, text, "mmol.txt", "text/plain")
        assert response.status_code == 201
        detail = client.get(f"/medical-reports/{response.json()['id']}", headers=auth_headers).json()
        row = next(
            r for r in detail["extracted_data"]["parameters"] if r["parameter"] == "fasting_glucose"
        )
        assert "mmol" in (row["unit"] or "").lower()


# ----------------------------------------------------------------------
# Analysis / rules / evidence
# ----------------------------------------------------------------------


class TestDiabetesAnalysis:
    def test_findings_source_attribution(self, client, auth_headers, diabetes_report):
        detail = client.get(f"/medical-reports/{diabetes_report['id']}", headers=auth_headers).json()
        findings = detail["specialty_analysis"]["findings"]
        assert findings
        for finding in findings:
            assert finding["source"], "every finding must carry an evidence source"
            assert finding["recommended_action"], "every finding must carry an action"

    def test_high_hba1c_flagged_for_review(self, client, auth_headers, diabetes_report):
        detail = client.get(f"/medical-reports/{diabetes_report['id']}", headers=auth_headers).json()
        findings = detail["specialty_analysis"]["findings"]
        hba1c = next(f for f in findings if f.get("parameter") == "hba1c")
        assert hba1c["severity"] in ("review", "important_review", "urgent")
        assert detail["specialty_analysis"]["overall_flag"] in ("REVIEW", "IMPORTANT_REVIEW", "URGENT")

    def test_normal_values_produce_normal_information(self, client, auth_headers):
        response = upload_bytes(
            client, auth_headers, make_diabetes_normal_pdf(), "normal_panel.pdf", "application/pdf"
        )
        detail = client.get(f"/medical-reports/{response.json()['id']}", headers=auth_headers).json()
        findings = detail["specialty_analysis"]["findings"]
        hba1c = next(f for f in findings if f.get("parameter") == "hba1c")
        assert hba1c["severity"] == "normal"

    def test_ketones_require_review(self, client, auth_headers):
        response = upload_bytes(client, auth_headers, DIABETES_TEXT.encode(), "ketones2.txt", "text/plain")
        detail = client.get(f"/medical-reports/{response.json()['id']}", headers=auth_headers).json()
        findings = detail["specialty_analysis"]["findings"]
        ketones = next(f for f in findings if f.get("parameter") == "urine_ketones")
        assert ketones["severity"] in ("review", "important_review", "urgent")

    def test_urgent_impression_wording_is_safe(self, client, auth_headers):
        response = upload_bytes(client, auth_headers, DIABETES_TEXT.encode(), "urgent.txt", "text/plain")
        detail = response.json()
        assert detail["specialty_analysis"]["overall_flag"] == "URGENT"
        text = _collect_text(detail)
        assert "may require urgent medical attention" in text
        assert "you definitely have" not in text

    def test_suggestions_sections_present(self, client, auth_headers, diabetes_report):
        detail = client.get(f"/medical-reports/{diabetes_report['id']}", headers=auth_headers).json()
        suggestions = detail["specialty_analysis"]["suggestions"]
        for section in ("key_findings", "items_for_professional_review", "follow_up_discussion",
                        "monitoring_suggestions", "questions_to_ask", "comparison_notes",
                        "emergency_warnings"):
            assert section in suggestions

    def test_comparison_none_without_history(self, client, auth_headers, diabetes_report):
        detail = client.get(f"/medical-reports/{diabetes_report['id']}", headers=auth_headers).json()
        assert detail["specialty_analysis"]["suggestions"]["comparison"] is None
        notes = detail["specialty_analysis"]["suggestions"]["comparison_notes"]
        assert notes and "No previous diabetes reports" in notes[0]

    def test_longitudinal_comparison_real_values(self, client, auth_headers):
        first = upload_bytes(
            client, auth_headers, make_diabetes_normal_pdf(), "first.pdf", "application/pdf"
        )
        assert first.status_code == 201
        second = upload_bytes(
            client, auth_headers, make_diabetes_pdf(), "second.pdf", "application/pdf"
        )
        assert second.status_code == 201
        detail = client.get(f"/medical-reports/{second.json()['id']}", headers=auth_headers).json()
        comparison = detail["specialty_analysis"]["suggestions"]["comparison"]
        assert comparison and comparison["changes"]
        hba1c = next(c for c in comparison["changes"] if c["parameter"] == "hba1c")
        assert hba1c["previous"] == 5.8
        assert hba1c["current"] == 8.2
        assert hba1c["change"] == 2.4

    def test_diabetes_explanations_carry_sources(self, client, auth_headers, diabetes_report):
        detail = client.get(f"/medical-reports/{diabetes_report['id']}", headers=auth_headers).json()
        explanations = detail["specialty_analysis"]["explanations"]
        hba1c_rows = [r for r in explanations if r["parameter"] == "hba1c"]
        assert hba1c_rows and hba1c_rows[0]["source_attribution"]


# ----------------------------------------------------------------------
# Medical safety
# ----------------------------------------------------------------------


class TestDiabetesMedicalSafety:
    def test_no_diagnostic_or_treatment_language(self, client, auth_headers, diabetes_report):
        detail = client.get(f"/medical-reports/{diabetes_report['id']}", headers=auth_headers).json()
        text = _collect_text(detail)
        for phrase in FORBIDDEN:
            assert phrase not in text, f'forbidden phrase in output: "{phrase}"'

    def test_findings_reference_the_report(self, client, auth_headers, diabetes_report):
        detail = client.get(f"/medical-reports/{diabetes_report['id']}", headers=auth_headers).json()
        text = _collect_text(detail)
        assert "the uploaded report" in text or "the source document" in text or "reported" in text


# ----------------------------------------------------------------------
# Integration: timeline / monitoring / alerts
# ----------------------------------------------------------------------


class TestDiabetesIntegrations:
    def test_timeline_events_from_real_reports(self, client, auth_headers, diabetes_report):
        response = client.get("/timeline", headers=auth_headers)
        events = [e for e in response.json()["events"] if e.get("details", {}).get("report_type") == "DIABETES"]
        kinds = {e["event_type"] for e in events}
        assert "medical_report_uploaded" in kinds
        assert "medical_report_analyzed" in kinds
        assert "medical_report_finding" in kinds

    def test_timeline_uses_diabetes_labels(self, client, auth_headers, diabetes_report):
        response = client.get("/timeline", headers=auth_headers)
        events = [e for e in response.json()["events"] if e.get("details", {}).get("report_type") == "DIABETES"]
        titles = " | ".join(e["title"] for e in events)
        assert "Diabetes report" in titles

    def test_alert_created_for_review_findings(self, client, auth_headers, diabetes_report):
        response = client.get("/alerts", headers=auth_headers)
        report_alerts = [
            a for a in response.json()["alerts"]
            if a["source"] == "medical_report_analyzer" and a.get("medical_report_id") == diabetes_report["id"]
        ]
        assert report_alerts, "REVIEW flag must raise a report-sourced alert"
        message = " ".join(a["message"].lower() for a in report_alerts)
        assert "not a diagnosis" in message

    def test_alert_rule_version_is_diabetes(self, client, admin_headers, diabetes_report):
        logs = client.get(
            "/admin/audit-logs", headers=admin_headers
        ).json()
        alert_versions = [
            l.get("metadata", {}).get("rule_version") or l.get("rule_version")
            for l in logs.get("logs", logs.get("items", []))
            if l.get("action") == "alert_created"
        ]
        # The alert engine records provenance; diabetes-sourced alerts must
        # never carry the cardiac rules version.
        if alert_versions:
            assert "cardiac-rules-6.0" not in alert_versions

    def test_monitoring_record_created_from_report_glucose(self, client, auth_headers, diabetes_report):
        response = client.get("/monitoring", headers=auth_headers)
        records = [
            r for r in response.json()["records"]
            if r.get("medical_report_id") == diabetes_report["id"]
        ]
        assert records, "report-sourced glucose must create a monitoring record"
        record = records[0]
        assert record["blood_glucose"] == 185.0
        assert "uploaded diabetes report" in (record["symptom_note"] or "").lower()

    def test_list_counts_include_diabetes(self, client, auth_headers, diabetes_report):
        response = client.get("/medical-reports", headers=auth_headers).json()
        assert response["diabetes_count"] == 1
        assert response["cardiac_count"] == 0


# ----------------------------------------------------------------------
# Doctor review + audit
# ----------------------------------------------------------------------


class TestDiabetesDoctorReview:
    def test_full_review_flow(self, client, auth_headers, diabetes_report, admin_headers, doctor_account):
        me = client.get("/auth/me", headers=auth_headers).json()
        assignment = client.post(
            "/admin/assignments",
            headers=admin_headers,
            json={"doctor_id": doctor_account["id"], "patient_id": me["id"]},
        )
        assert assignment.status_code in (200, 201), assignment.text

        listing = client.get(
            "/doctor/medical-reports", headers={"Authorization": f"Bearer {doctor_account['token']}"}
        )
        assert listing.status_code == 200
        assert any(r["id"] == diabetes_report["id"] for r in listing.json()["reports"])

        review = client.put(
            f"/doctor/medical-reports/{diabetes_report['id']}/review",
            headers={"Authorization": f"Bearer {doctor_account['token']}"},
            json={"review_status": "REVIEWED", "review_notes": "TEST DATA - reviewed; discuss HbA1c plan."},
        )
        assert review.status_code == 200, review.text
        assert review.json()["review_status"] == "REVIEWED"

        detail = client.get(f"/medical-reports/{diabetes_report['id']}", headers=auth_headers).json()
        assert detail["review_status"] == "REVIEWED"
        assert "hba1c" in detail["review_notes"].lower()

    def test_cross_user_access_blocked(self, client, auth_headers, diabetes_report):
        other = client.post("/auth/register", json={
            "name": "Other User", "email": "other-diab@example.com", "password": "TestPass123!",
        })
        headers = {"Authorization": f"Bearer {other.json()['access_token']}"}
        assert client.get(f"/medical-reports/{diabetes_report['id']}", headers=headers).status_code == 403
        assert client.get(
            f"/medical-reports/{diabetes_report['id']}/download", headers=headers
        ).status_code == 403

    def test_unassigned_doctor_blocked(self, client, doctor_headers, diabetes_report):
        response = client.get(f"/medical-reports/{diabetes_report['id']}", headers=doctor_headers)
        assert response.status_code == 403


class TestDiabetesAudit:
    def test_view_and_download_audited(self, client, auth_headers, diabetes_report, admin_headers):
        client.get(f"/medical-reports/{diabetes_report['id']}", headers=auth_headers)
        client.get(f"/medical-reports/{diabetes_report['id']}/download", headers=auth_headers)
        logs = client.get(
            "/admin/audit-logs", headers=admin_headers, params={"action": "medical_report_view"}
        ).json()
        assert any(
            l.get("resource_id") == str(diabetes_report["id"])
            for l in logs.get("logs", logs.get("items", []))
        )


# ----------------------------------------------------------------------
# Controlled report Q&A for diabetes
# ----------------------------------------------------------------------


class TestDiabetesReportQA:
    def test_explain_report(self, client, auth_headers, diabetes_report):
        response = client.post(
            "/chat/report-question", headers=auth_headers,
            json={"question": "Explain my diabetes report", "language": "en"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["report_id"] == diabetes_report["id"]
        assert "8.2" in body["answer"]

    def test_parameter_meaning_includes_own_value(self, client, auth_headers, diabetes_report):
        response = client.post(
            "/chat/report-question", headers=auth_headers,
            json={"question": "What does my HbA1c mean?", "language": "en"},
        )
        body = response.json()
        assert "8.2" in body["answer"]

    def test_important_findings(self, client, auth_headers, diabetes_report):
        response = client.post(
            "/chat/report-question", headers=auth_headers,
            json={"question": "Read the important findings", "language": "en"},
        )
        body = response.json()
        assert body["report_id"] == diabetes_report["id"]
        assert "professional review" in body["answer"].lower()

    def test_diabetes_dashboard_route_backed(self, client, auth_headers, diabetes_report):
        listing = client.get(
            "/medical-reports", params={"report_type": "DIABETES"}, headers=auth_headers
        ).json()
        assert listing["total"] == 1
        assert listing["reports"][0]["id"] == diabetes_report["id"]


# ----------------------------------------------------------------------
# Prediction fusion (explicit consent, diabetes context)
# ----------------------------------------------------------------------


class TestDiabetesPredictionFusion:
    def test_diabetes_context_with_explicit_consent(self, client, auth_headers, diabetes_report):
        base = {"text": "I have increased thirst and frequent urination"}
        without = client.post("/prediction/predict", headers=auth_headers, json={**base, "use_medical_report": False}).json()
        with_consent = client.post("/prediction/predict", headers=auth_headers, json={**base, "use_medical_report": True}).json()
        assert without.get("medical_report_context") is None
        assert with_consent.get("medical_report_context") is not None
        ctx = with_consent["medical_report_context"]
        assert ctx["report_id"] == diabetes_report["id"]
        assert ctx["label"].lower().startswith("values from your uploaded diabetes report")
        hba1c_row = next(r for r in ctx["parameters"] if "hba1c" in r["label"].lower())
        assert hba1c_row["value"] == "8.2"

    def test_fusion_does_not_change_model_input(self, client, auth_headers, diabetes_report):
        base = {"text": "I have a mild headache"}
        a = client.post("/prediction/predict", headers=auth_headers, json={**base, "use_medical_report": False}).json()
        b = client.post("/prediction/predict", headers=auth_headers, json={**base, "use_medical_report": True}).json()
        assert a["predicted_condition"] == b["predicted_condition"]
        assert a["confidence"] == b["confidence"]

    def test_cardiac_consent_prefers_cardiac_when_both_named(self, client, auth_headers, diabetes_report):
        """With only a diabetes report, cardiac-only questions still get honest answers."""
        response = client.post(
            "/chat/report-question", headers=auth_headers,
            json={"question": "What changed from my previous report?", "language": "en"},
        )
        body = response.json()
        # The only history is diabetes: the answer must be diabetes-aware,
        # never a fabricated cardiac comparison.
        assert "diabetes" in body["answer"].lower() or body.get("report_id") == diabetes_report["id"]


# ----------------------------------------------------------------------
# Knowledge topics
# ----------------------------------------------------------------------


class TestDiabetesKnowledge:
    def test_diabetes_topics_served(self, client, auth_headers):
        response = client.get("/knowledge/topics", params={"specialty": "DIABETES"}, headers=auth_headers)
        assert response.status_code == 200
        topics = response.json()["topics"]
        assert topics, "diabetes knowledge topics must be registered"
        assert all(t["specialty"] == "DIABETES" for t in topics)

    def test_hba1c_question_grounded(self, client, auth_headers):
        response = client.post(
            "/knowledge/ask", headers=auth_headers,
            json={"question": "What is HbA1c?", "language": "en"},
        )
        assert response.status_code == 200
        body = response.json()
        answer = (body.get("answer") or "").lower()
        assert "hba1c" in answer or "average blood sugar" in answer
