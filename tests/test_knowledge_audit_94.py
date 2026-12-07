"""MediMind 9.4 - clinical knowledge quality audit tests (Phase 4)."""

from __future__ import annotations

from backend.database.tables import MedicineEntry
from backend.services import clinical_knowledge_audit


def _session():
    from backend.database import connection

    return connection.SessionLocal()


def _run_audit():
    db = _session()
    try:
        return clinical_knowledge_audit.run(db)
    finally:
        db.close()


class TestQualityAuditEndpoint:
    def test_patient_and_doctor_cannot_read_audit(
            self, client, auth_headers, doctor_headers):
        assert client.get(
            "/admin/clinical-knowledge/quality-audit",
            headers=auth_headers).status_code == 403
        assert client.get(
            "/admin/clinical-knowledge/quality-audit",
            headers=doctor_headers).status_code == 403

    def test_admin_gets_provenanced_report(self, client, admin_headers):
        response = client.get(
            "/admin/clinical-knowledge/quality-audit", headers=admin_headers)
        assert response.status_code == 200, response.text
        report = response.json()

        assert report["audit_version"] == "clinical-knowledge-audit-10.0"
        assert report["sources"]["total"] > 0
        assert report["disease_mappings"]["diseases"] > 0
        assert report["medicines"]["total"] >= 2
        assert report["requested_by"] is not None

        severities = [row["severity"] for row in report["findings"]]
        assert severities == sorted(severities, key=lambda s: {"HIGH": 0, "MEDIUM": 1, "LOW": 2}[s])
        assert report["high_severity_count"] == severities.count("HIGH")
        assert report["medium_severity_count"] == severities.count("MEDIUM")
        assert report["low_severity_count"] == severities.count("LOW")

        assert "does not establish clinical correctness" in report["policy_note"]
        assert "ADMIN" in report["reviewers"]["policy"]
        assert report["conflicts"]["open"] >= 0

    def test_audit_does_not_expose_patient_data(self, client, admin_headers):
        text = client.get(
            "/admin/clinical-knowledge/quality-audit",
            headers=admin_headers).text
        assert "@example.com" not in text
        assert "password" not in text.lower()


class TestAuditChecks:
    def test_medicine_status_counts_match_database(self):
        report = _run_audit()
        db = _session()
        try:
            rows = db.query(MedicineEntry).all()
            expected = {}
            for row in rows:
                expected[row.approval_status] = expected.get(row.approval_status, 0) + 1
        finally:
            db.close()
        assert report["medicines"]["by_status"] == expected
        assert report["medicines"]["approved"] == expected.get("APPROVED", 0)
        assert report["medicines"]["patient_visible"] == [
            row.medicine_id for row in rows
            if row.approval_status == "APPROVED" and row.active
        ]

    def test_invalid_url_detection(self):
        assert clinical_knowledge_audit._url_valid("https://www.nhs.uk/conditions/x")
        assert not clinical_knowledge_audit._url_valid("not-a-url")
        assert not clinical_knowledge_audit._url_valid("ftp://example.org/x")
        assert not clinical_knowledge_audit._url_valid(None)

    def test_audit_flags_stale_completeness_not_a_fake_score(self):
        report = _run_audit()
        assert "score" not in report
        assert report["limitations"]
        assert any("citation" in line.lower() for line in report["limitations"])
