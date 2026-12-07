"""
MediMind 6.0 - specialized medical report tests.

Covers (spec sections 29/30): upload, invalid/oversized files, ownership,
RBAC, report type detection, cardiac extraction, missing values, units,
reference ranges, impression extraction, evidence lookup, specialized
suggestions, multilingual QA, timeline integration, monitoring
integration, alerts, doctor review, audit logs - plus MEDICAL SAFETY
assertions (no diagnostic or treatment language anywhere in generated
output).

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


def make_cardiac_pdf() -> bytes:
    """A synthetic cardiac report PDF (ECG + lipids + BP)."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.drawString(72, 780, TEST_DATA_NOTICE)
    c.drawString(72, 760, "CITY CARE DIAGNOSTICS - CARDIOLOGY - ECG Report")
    c.drawString(72, 740, "Heart Rate: 72 bpm (Normal: 60-100)")
    c.drawString(72, 720, "Rhythm: Sinus rhythm")
    c.drawString(72, 700, "PR interval: 160 ms")
    c.drawString(72, 680, "QRS duration: 90 ms")
    c.drawString(72, 660, "QTc: 410 ms")
    c.drawString(72, 640, "Impression: Sinus rhythm. Left ventricular hypertrophy noted.")
    c.drawString(72, 620, "Lipid Profile")
    c.drawString(72, 600, "Total cholesterol: 230 mg/dL (Normal: <200)")
    c.drawString(72, 580, "LDL: 150 mg/dL (Normal: <100)")
    c.drawString(72, 560, "HDL: 38 mg/dL (Normal: 40-60)")
    c.drawString(72, 540, "Triglycerides: 210 mg/dL (Normal: <150)")
    c.drawString(72, 520, "BP: 145/92 mmHg")
    c.save()
    return buf.getvalue()


def make_ecg_normal_pdf() -> bytes:
    """A synthetic NORMAL ECG report (first upload, for comparison tests)."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.drawString(72, 780, TEST_DATA_NOTICE)
    c.drawString(72, 760, "ECG Report - City Hospital")
    c.drawString(72, 740, "Heart Rate: 76 bpm")
    c.drawString(72, 720, "Rhythm: Sinus rhythm")
    c.drawString(72, 700, "LDL: 110 mg/dL (Normal: <100)")
    c.save()
    return buf.getvalue()


CARDIAC_TEXT = """TEST DATA - synthetic report
CARDIOLOGY CONSULT NOTE
Heart Rate: 88 bpm
Ejection fraction: 45 %
Troponin: 0.9 ng/mL (reference <0.04)
Impression: ST elevation in anterior leads. Acute findings present.
"""


def unit_tests_marker() -> str:
    return TEST_DATA_NOTICE


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------


def upload_bytes(client, headers, content: bytes, filename: str, mime: str, **form):
    data = {"file": (filename, content, mime)}
    for key, value in form.items():
        data[key] = (None, value)
    return client.post("/medical-reports", headers=headers, files=data)


@pytest.fixture()
def cardiac_report(client, auth_headers):
    """Upload one synthetic cardiac PDF and return its id."""
    response = upload_bytes(client, auth_headers, make_cardiac_pdf(), "ecg_report.pdf", "application/pdf")
    assert response.status_code == 201, response.text
    return response.json()


# ----------------------------------------------------------------------
# Upload & validation
# ----------------------------------------------------------------------


class TestUpload:
    def test_upload_cardiac_pdf_runs_pipeline(self, client, auth_headers, cardiac_report):
        assert cardiac_report["report_type"] == "CARDIAC"
        assert cardiac_report["status"] in ("ANALYZED", "REVIEW_REQUIRED")
        assert cardiac_report["extraction_status"] == "DONE"
        assert cardiac_report["specialist_status"] == "COMPLETED"

    def test_specialties_capability_matrix(self, client, auth_headers):
        """8.5: CARDIAC + DIABETES implemented; remaining specialties honest."""
        response = client.get("/medical-reports/specialties", headers=auth_headers)
        assert response.status_code == 200
        by_type = {s["report_type"]: s["implemented"] for s in response.json()["specialties"]}
        assert by_type["CARDIAC"] is True
        assert by_type["DIABETES"] is True
        for report_type in ("RENAL", "LIVER", "CBC", "GENERAL_LAB"):
            assert by_type[report_type] is False

    def test_invalid_file_rejected(self, client, auth_headers):
        response = upload_bytes(
            client, auth_headers, b"MZ\x90\x00not-a-report", "payload.exe", "application/octet-stream"
        )
        assert response.status_code == 415

    def test_empty_file_rejected(self, client, auth_headers):
        response = upload_bytes(client, auth_headers, b"", "empty.pdf", "application/pdf")
        assert response.status_code == 422

    def test_oversized_file_rejected(self, client, auth_headers):
        from backend.config import settings

        oversized = b"%PDF-1.4\n" + b"A" * (settings.MEDICAL_REPORT_MAX_SIZE_MB * 1024 * 1024)
        response = upload_bytes(client, auth_headers, oversized, "big.pdf", "application/pdf")
        assert response.status_code == 413

    def test_fake_extension_rejected(self, client, auth_headers):
        """A text file named .pdf is caught by content sniffing."""
        response = upload_bytes(client, auth_headers, b"hello world", "fake.pdf", "application/pdf")
        assert response.status_code == 415

    def test_upload_requires_auth(self, client):
        response = upload_bytes(client, {}, make_cardiac_pdf(), "x.pdf", "application/pdf")
        assert response.status_code in (401, 403)

    def test_image_stored_but_honestly_not_extracted(self, client, auth_headers):
        # Minimal 1x1 PNG (TEST DATA)
        png = bytes.fromhex(
            "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
            "0000000a49444154789c6300010000050001"
            "0d0a2db4"
        )
        response = upload_bytes(client, auth_headers, png, "scan.png", "image/png")
        assert response.status_code == 201
        body = response.json()
        assert body["extraction_status"] == "UNAVAILABLE"
        assert "not available" in (body.get("processing_error") or "").lower()


# ----------------------------------------------------------------------
# Ownership / RBAC
# ----------------------------------------------------------------------


class TestOwnershipAndRBAC:
    def test_cross_user_detail_blocked(self, client, auth_headers, cardiac_report):
        other = client.post("/auth/register", json={
            "name": "Other User", "email": "other-mr@example.com", "password": "TestPass123!",
        })
        headers = {"Authorization": f"Bearer {other.json()['access_token']}"}
        response = client.get(f"/medical-reports/{cardiac_report['id']}", headers=headers)
        assert response.status_code == 403

    def test_cross_user_download_blocked(self, client, auth_headers, cardiac_report):
        other = client.post("/auth/register", json={
            "name": "Other User 2", "email": "other-mr2@example.com", "password": "TestPass123!",
        })
        headers = {"Authorization": f"Bearer {other.json()['access_token']}"}
        response = client.get(f"/medical-reports/{cardiac_report['id']}/download", headers=headers)
        assert response.status_code == 403

    def test_patient_cannot_access_doctor_endpoints(self, client, auth_headers, cardiac_report):
        response = client.get("/doctor/medical-reports", headers=auth_headers)
        assert response.status_code == 403
        response = client.put(
            f"/doctor/medical-reports/{cardiac_report['id']}/review",
            headers=auth_headers, json={"review_status": "REVIEWED"},
        )
        assert response.status_code == 403

    def test_admin_can_view_but_not_delete(self, client, admin_headers, cardiac_report):
        response = client.get(f"/medical-reports/{cardiac_report['id']}", headers=admin_headers)
        assert response.status_code == 200
        delete_attempt = client.delete(f"/medical-reports/{cardiac_report['id']}", headers=admin_headers)
        assert delete_attempt.status_code == 404  # owner-scoped

    def test_unassigned_doctor_blocked(self, client, doctor_headers, cardiac_report):
        response = client.get(f"/medical-reports/{cardiac_report['id']}", headers=doctor_headers)
        assert response.status_code == 403


# ----------------------------------------------------------------------
# Cardiac extraction (structure, units, ranges, impression)
# ----------------------------------------------------------------------


class TestCardiacExtraction:
    def test_structured_fields(self, client, auth_headers, cardiac_report):
        detail = client.get(f"/medical-reports/{cardiac_report['id']}", headers=auth_headers).json()
        parameters = {row["parameter"]: row for row in detail["extracted_data"]["parameters"]}
        assert parameters["heart_rate"]["value"] == 72.0
        assert parameters["heart_rate"]["unit"].lower().startswith("bpm")
        assert parameters["ldl_mg_dl"]["value"] == 150.0
        assert parameters["systolic_bp"]["value"] == 145
        assert parameters["diastolic_bp"]["value"] == 92
        assert "mg/dL" in (parameters["ldl_mg_dl"]["unit"] or "mg/dL").replace("mg/dl", "mg/dL")

    def test_reference_ranges_kept_verbatim(self, client, auth_headers, cardiac_report):
        detail = client.get(f"/medical-reports/{cardiac_report['id']}", headers=auth_headers).json()
        parameters = {row["parameter"]: row for row in detail["extracted_data"]["parameters"]}
        assert parameters["ldl_mg_dl"]["reference_range"] == "<100"

    def test_impression_extracted_and_attributed(self, client, auth_headers, cardiac_report):
        detail = client.get(f"/medical-reports/{cardiac_report['id']}", headers=auth_headers).json()
        extracted = detail["extracted_data"]
        assert "hypertrophy" in (extracted.get("impression") or "").lower()
        # The impression row is labelled as coming from the source document
        explanations = detail["specialty_analysis"]["explanations"]
        impression_rows = [r for r in explanations if r["parameter"] == "impression"]
        assert impression_rows and impression_rows[0]["status"].startswith("Reported by the source document")

    def test_absent_fields_marked_unavailable(self, client, auth_headers, cardiac_report):
        detail = client.get(f"/medical-reports/{cardiac_report['id']}", headers=auth_headers).json()
        availability = detail["extracted_data"]["field_availability"]
        assert availability["ejection_fraction"] != "present"
        assert availability["troponin"] != "present"

    def test_non_cardiac_gets_honest_unavailable(self, client, auth_headers):
        text = b"TEST DATA - CBC report. Hemoglobin: 13.5 g/dL. WBC: 7.0."
        response = upload_bytes(client, auth_headers, text, "cbc.txt", "text/plain")
        assert response.status_code == 201
        body = response.json()
        assert body["report_type"] in ("CBC", "GENERAL_LAB")
        assert body["specialist_status"] == "NOT_AVAILABLE"
        assert "not yet available" in body["specialty_analysis"]["message"].lower()

    def test_cardiac_requires_strong_signal(self, client, auth_headers):
        """Cholesterol alone must not classify as CARDIAC."""
        text = b"TEST DATA. Cholesterol: 180 mg/dL."
        response = upload_bytes(client, auth_headers, text, "lipids.txt", "text/plain")
        body = response.json()
        assert body["report_type"] != "CARDIAC"


# ----------------------------------------------------------------------
# Rules / evidence / suggestions
# ----------------------------------------------------------------------


class TestAnalysis:
    def test_findings_source_attribution(self, client, auth_headers, cardiac_report):
        detail = client.get(f"/medical-reports/{cardiac_report['id']}", headers=auth_headers).json()
        findings = detail["specialty_analysis"]["findings"]
        assert findings
        for finding in findings:
            assert finding["source"], "every finding must carry an evidence source"
            assert finding["recommended_action"], "every finding must carry an action"

    def test_out_of_range_value_flagged(self, client, auth_headers, cardiac_report):
        detail = client.get(f"/medical-reports/{cardiac_report['id']}", headers=auth_headers).json()
        findings = detail["specialty_analysis"]["findings"]
        ldl = next(f for f in findings if f.get("parameter") == "ldl_mg_dl")
        assert ldl["severity"] in ("review", "important_review", "urgent")
        assert detail["specialty_analysis"]["overall_flag"] in ("REVIEW", "IMPORTANT_REVIEW", "URGENT")

    def test_suggestions_sections_present(self, client, auth_headers, cardiac_report):
        detail = client.get(f"/medical-reports/{cardiac_report['id']}", headers=auth_headers).json()
        suggestions = detail["specialty_analysis"]["suggestions"]
        for section in ("key_findings", "items_for_professional_review", "follow_up_discussion",
                        "monitoring_suggestions", "questions_to_ask", "comparison_notes",
                        "emergency_warnings"):
            assert section in suggestions

    def test_comparison_none_without_history(self, client, auth_headers, cardiac_report):
        detail = client.get(f"/medical-reports/{cardiac_report['id']}", headers=auth_headers).json()
        assert detail["specialty_analysis"]["suggestions"]["comparison"] is None
        assert "No previous cardiac reports" in detail["specialty_analysis"]["suggestions"]["comparison_notes"][0]

    def test_longitudinal_comparison_real_values(self, client, auth_headers):
        first = upload_bytes(client, auth_headers, make_ecg_normal_pdf(), "first.pdf", "application/pdf")
        assert first.status_code == 201
        second = upload_bytes(client, auth_headers, make_cardiac_pdf(), "second.pdf", "application/pdf")
        assert second.status_code == 201
        detail = client.get(f"/medical-reports/{second.json()['id']}", headers=auth_headers).json()
        comparison = detail["specialty_analysis"]["suggestions"]["comparison"]
        assert comparison and comparison["changes"]
        ldl = next(c for c in comparison["changes"] if c["parameter"] == "ldl_mg_dl")
        assert ldl["previous"] == 110.0
        assert ldl["current"] == 150.0
        assert ldl["change"] == 40.0

    def test_evidence_library_seeded_and_listed(self, client, auth_headers):
        response = client.get("/medical-reports/evidence", headers=auth_headers)
        assert response.status_code == 200
        sources = response.json()["sources"]
        assert response.json()["total"] >= 10
        aha = next(s for s in sources if s["source_key"] == "aha_acc_2007_ecg_standardization")
        assert aha["organization"]
        assert aha["url"].startswith("http")


# ----------------------------------------------------------------------
# Medical safety (spec section 30)
# ----------------------------------------------------------------------


FORBIDDEN = (
    "you definitely have",
    "the report proves you have",
    "you have heart disease",
    "you should start",
    "you should stop",
    "start taking",
    "stop taking",
)


def _collect_text(payload) -> str:
    """Flatten the whole detail payload into lowercase text for safety scans."""
    return json.dumps(payload).lower().replace("_", " ")


class TestMedicalSafety:
    def test_no_diagnostic_or_treatment_language(self, client, auth_headers, cardiac_report):
        detail = client.get(f"/medical-reports/{cardiac_report['id']}", headers=auth_headers).json()
        text = _collect_text(detail)
        for phrase in FORBIDDEN:
            assert phrase not in text, f'forbidden phrase in output: "{phrase}"'

    def test_urgent_wording_is_safe(self, client, auth_headers):
        """ST elevation in the impression produces the SAFE urgent wording."""
        response = upload_bytes(client, auth_headers, CARDIAC_TEXT.encode(), "urgent.txt", "text/plain")
        detail = response.json()
        assert detail["specialty_analysis"]["overall_flag"] == "URGENT"
        text = _collect_text(detail)
        assert "may require urgent medical attention" in text
        assert "you definitely have" not in text

    def test_findings_reference_the_report(self, client, auth_headers, cardiac_report):
        detail = client.get(f"/medical-reports/{cardiac_report['id']}", headers=auth_headers).json()
        text = _collect_text(detail)
        assert "the uploaded report" in text or "the source document" in text or "reported" in text


# ----------------------------------------------------------------------
# Timeline / monitoring / alerts integration
# ----------------------------------------------------------------------


class TestIntegrations:
    def test_timeline_events_from_real_reports(self, client, auth_headers, cardiac_report):
        response = client.get("/timeline", headers=auth_headers)
        kinds = {event["event_type"] for event in response.json()["events"]}
        assert "medical_report_uploaded" in kinds
        assert "medical_report_analyzed" in kinds
        assert "medical_report_finding" in kinds

    def test_alert_created_for_review_findings(self, client, auth_headers, cardiac_report):
        response = client.get("/alerts", headers=auth_headers)
        report_alerts = [a for a in response.json()["alerts"] if a["source"] == "medical_report_analyzer"]
        assert report_alerts, "REVIEW flag must raise a report-sourced alert"
        message = " ".join(a["message"].lower() for a in report_alerts)
        assert "not a diagnosis" in message

    def test_urgent_report_raises_critical_alert(self, client, auth_headers):
        response = upload_bytes(client, auth_headers, CARDIAC_TEXT.encode(), "urgent2.txt", "text/plain")
        detail = response.json()
        alerts = client.get("/alerts", headers=auth_headers).json()["alerts"]
        urgent = [a for a in alerts if a.get("medical_report_id") == detail["id"]]
        assert urgent and any(a["severity"] == "critical" for a in urgent)

    def test_monitoring_record_created_from_report_vitals(self, client, auth_headers, cardiac_report):
        response = client.get("/monitoring", headers=auth_headers)
        records = [r for r in response.json()["records"] if r.get("medical_report_id") == cardiac_report["id"]]
        assert records, "report-sourced vitals must create a monitoring record"
        record = records[0]
        assert record["heart_rate"] == 72
        assert record["systolic_bp"] == 145
        assert "uploaded cardiac report" in (record["symptom_note"] or "").lower()

    def test_no_duplicate_monitoring_on_reread(self, client, auth_headers, cardiac_report):
        first = client.get("/monitoring", headers=auth_headers).json()["records"]
        count = len([r for r in first if r.get("medical_report_id") == cardiac_report["id"]])
        # Re-listing must not duplicate; the pipeline runs once per upload.
        second = client.get("/monitoring", headers=auth_headers).json()["records"]
        assert len([r for r in second if r.get("medical_report_id") == cardiac_report["id"]]) == count


# ----------------------------------------------------------------------
# Doctor review
# ----------------------------------------------------------------------


class TestDoctorReview:
    def test_full_review_flow(self, client, auth_headers, cardiac_report, admin_headers, doctor_account):
        # Admin assigns the doctor to the uploader (fresh user each run)
        me = client.get("/auth/me", headers=auth_headers).json()
        assignment = client.post(
            "/admin/assignments",
            headers=admin_headers,
            json={"doctor_id": doctor_account["id"], "patient_id": me["id"]},
        )
        assert assignment.status_code in (200, 201), assignment.text

        listing = client.get("/doctor/medical-reports", headers={"Authorization": f"Bearer {doctor_account['token']}"})
        assert listing.status_code == 200
        assert any(r["id"] == cardiac_report["id"] for r in listing.json()["reports"])

        review = client.put(
            f"/doctor/medical-reports/{cardiac_report['id']}/review",
            headers={"Authorization": f"Bearer {doctor_account['token']}"},
            json={"review_status": "REVIEWED", "review_notes": "TEST DATA - reviewed; discuss lipids at next visit."},
        )
        assert review.status_code == 200, review.text
        assert review.json()["review_status"] == "REVIEWED"

        # Patient sees the doctor review
        detail = client.get(f"/medical-reports/{cardiac_report['id']}", headers=auth_headers).json()
        assert detail["review_status"] == "REVIEWED"
        assert "discuss lipids" in detail["review_notes"]

        # Timeline gains the review event
        kinds = {e["event_type"] for e in client.get("/timeline", headers=auth_headers).json()["events"]}
        assert "medical_report_reviewed" in kinds


# ----------------------------------------------------------------------
# Audit logging
# ----------------------------------------------------------------------


class TestAudit:
    def test_access_audit_entries(self, client, auth_headers, cardiac_report, admin_headers):
        me = client.get("/auth/me", headers=auth_headers).json()
        client.get(f"/medical-reports/{cardiac_report['id']}", headers=auth_headers)
        client.get(f"/medical-reports/{cardiac_report['id']}/download", headers=auth_headers)

        logs = client.get(
            "/admin/audit-logs", headers=admin_headers,
            params={"action": "medical_report_view"},
        ).json()
        actions_view = [l for l in logs.get("logs", logs.get("items", [])) if l.get("resource_id") == str(cardiac_report["id"])]
        assert actions_view, "medical_report_view must be audited"

        logs = client.get(
            "/admin/audit-logs", headers=admin_headers,
            params={"action": "medical_report_download"},
        ).json()
        actions_download = [l for l in logs.get("logs", logs.get("items", [])) if l.get("resource_id") == str(cardiac_report["id"])]
        assert actions_download, "medical_report_download must be audited"

    def test_delete_audited_and_file_removed(self, client, auth_headers, admin_headers):
        response = upload_bytes(client, auth_headers, make_cardiac_pdf(), "todelete.pdf", "application/pdf")
        report = response.json()
        deleted = client.delete(f"/medical-reports/{report['id']}", headers=auth_headers)
        assert deleted.status_code == 200
        assert deleted.json()["file_removed"] is True
        # detail now 404
        assert client.get(f"/medical-reports/{report['id']}", headers=auth_headers).status_code == 404
        # audit entry exists
        logs = client.get("/admin/audit-logs", headers=admin_headers, params={"action": "medical_report_delete"}).json()
        assert any(l.get("resource_id") == str(report["id"]) for l in logs.get("logs", logs.get("items", [])))


# ----------------------------------------------------------------------
# Controlled report Q&A
# ----------------------------------------------------------------------


class TestReportQA:
    def test_explain_report(self, client, auth_headers, cardiac_report):
        response = client.post(
            "/chat/report-question", headers=auth_headers,
            json={"question": "Explain my cardiac report", "language": "en"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["report_id"] == cardiac_report["id"]
        assert "72" in body["answer"]  # real extracted value cited

    def test_parameter_meaning_includes_own_value(self, client, auth_headers, cardiac_report):
        response = client.post(
            "/chat/report-question", headers=auth_headers,
            json={"question": "What does my LDL mean?", "language": "en"},
        )
        body = response.json()
        assert "150" in body["answer"]

    def test_changes_honest_when_no_history(self, client, auth_headers, cardiac_report):
        response = client.post(
            "/chat/report-question", headers=auth_headers,
            json={"question": "What changed from my previous report?", "language": "en"},
        )
        body = response.json()
        assert "No previous cardiac reports" in body["answer"]

    def test_generic_medical_term_without_report(self, client, auth_headers):
        """A user with NO reports gets honest 'no data' answers, never fabrication."""
        response = client.post(
            "/chat/report-question", headers=auth_headers,
            json={"question": "What does ejection fraction mean?", "language": "en"},
        )
        body = response.json()
        assert body["report_id"] is None
        assert "cannot tell you your result" in body["answer"].lower() or "no report documenting" in body["answer"].lower()

    def test_language_field_accepted_values_not_mangled(self, client, auth_headers, cardiac_report):
        """Multilingual request: values stay in English/verbatim, framing localized."""
        response = client.post(
            "/chat/report-question", headers=auth_headers,
            json={"question": "Explain my cardiac report", "language": "kn"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["language"] == "kn"
        assert "72" in body["answer"]  # medical values NEVER translated


# ----------------------------------------------------------------------
# Prediction fusion (explicit consent)
# ----------------------------------------------------------------------


class TestPredictionFusion:
    def test_context_only_with_explicit_consent(self, client, auth_headers, cardiac_report):
        base = {"text": "I have chest pain and shortness of breath"}
        without = client.post("/prediction/predict", headers=auth_headers, json={**base, "use_medical_report": False}).json()
        with_consent = client.post("/prediction/predict", headers=auth_headers, json={**base, "use_medical_report": True}).json()
        assert without.get("medical_report_context") is None
        assert with_consent.get("medical_report_context") is not None
        ctx = with_consent["medical_report_context"]
        assert ctx["report_id"] == cardiac_report["id"]
        assert ctx["label"].lower().startswith("values from your uploaded cardiac report")
        heart_row = next(r for r in ctx["parameters"] if "heart rate" in r["label"].lower())
        assert heart_row["value"] == "72"

    def test_fusion_does_not_change_model_input(self, client, auth_headers, cardiac_report):
        base = {"text": "I have a headache and mild fever"}
        a = client.post("/prediction/predict", headers=auth_headers, json={**base, "use_medical_report": False}).json()
        b = client.post("/prediction/predict", headers=auth_headers, json={**base, "use_medical_report": True}).json()
        # The ML prediction itself must be identical - document values are
        # context only and NEVER enter the model input.
        assert a["predicted_condition"] == b["predicted_condition"]
        assert a["confidence"] == b["confidence"]

    def test_availability_flag_without_consent(self, client, auth_headers, cardiac_report):
        response = client.post(
            "/prediction/predict", headers=auth_headers,
            json={"text": "mild fever since two days", "use_medical_report": False},
        ).json()
        assert response["medical_report_available"] is True
