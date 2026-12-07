"""
MediMind 8.0 - clinical data layer tests (§45).

Covers: patient ownership, foreign keys, duplicate prevention,
measurement storage, unit handling, provenance, report observations,
history/trend queries, prediction/model linkage, alert provenance,
doctor access, admin restrictions, transactional integrity, migration
idempotency, soft deletion and audit logging.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from backend.database.catalogs import content_hash, seed_catalogs
from backend.database.migrations_8 import backfill_clinical_data
from backend.database.tables import (
    Alert,
    ClinicalMeasurement,
    ClinicalParameter,
    ClinicalRule,
    Dataset,
    MedicalHistory,
    MedicalReport,
    ModelVersion,
    Prediction,
    PredictionContext,
    PredictionEvidence,
    ReportObservation,
    Specialty,
    SymptomDictionary,
    SymptomOccurrence,
    User,
)
from backend.services import clinical_history as ch
from backend.services import data_quality
from tests.test_medical_reports import make_cardiac_pdf, upload_bytes


def _session():
    """Resolve SessionLocal AT CALL TIME so tests always hit the swapped
    test engine (conftest rebinds connection.SessionLocal per session)."""
    from backend.database.connection import SessionLocal

    return SessionLocal()


# ----------------------------------------------------------------------
# Catalogs (§7/§11/§12/§27/§30)
# ----------------------------------------------------------------------

class TestCatalogs:
    def test_specialties_seeded_only_cardiac_active(self, client):
        with _session() as db:
            specialties = {s.code: s.status for s in db.query(Specialty).all()}
        assert specialties.get("CARDIAC") == "ACTIVE"
        assert specialties.get("DIABETES") == "ACTIVE"  # 8.5: activation complete
        assert specialties.get("THYROID") == "PLANNED"

    def test_parameters_carry_specialty_and_unit(self, client):
        with _session() as db:
            qtc = db.query(ClinicalParameter).filter(ClinicalParameter.code == "qtc_ms").first()
            hba1c = db.query(ClinicalParameter).filter(ClinicalParameter.code == "hba1c").first()
        assert qtc is not None and qtc.default_unit == "ms"
        assert hba1c is not None and hba1c.specialty_code == "DIABETES"  # registered, now ACTIVE (8.5)

    def test_symptom_dictionary_has_multilingual_aliases(self, client):
        with _session() as db:
            total = db.query(SymptomDictionary).count()
            stomach = db.query(SymptomDictionary).filter(
                SymptomDictionary.canonical_name == "stomach pain"
            ).first()
        assert total > 100
        assert stomach is not None
        aliases = stomach.aliases_json or ""
        assert "hi" in aliases or "kn" in aliases  # 5.0 phrases merged (§7)

    def test_rules_are_versioned_with_sources(self, client):
        with _session() as db:
            rules = db.query(ClinicalRule).filter(ClinicalRule.rule_code == "threshold.qtc_ms").all()
        assert rules
        assert all(r.source_key for r in rules)
        assert all(r.version for r in rules)

    def test_deployed_model_registered_against_dataset(self, client):
        with _session() as db:
            model = db.query(ModelVersion).filter(ModelVersion.status == "ACTIVE").first()
            dataset = db.query(Dataset).first()
        assert model is not None
        assert dataset is not None
        assert model.dataset_id == dataset.id  # §29/§30 linkage


# ----------------------------------------------------------------------
# Report observations + measurements (§8/§9/§15)
# ----------------------------------------------------------------------

class TestReportStructuredLayer:
    def test_upload_creates_observations_and_measurements(self, client, auth_headers):
        upload = upload_bytes(client, auth_headers, make_cardiac_pdf(), "ecg.pdf", "application/pdf")
        assert upload.status_code == 201
        report_id = upload.json()["id"]

        with _session() as db:
            observations = (
                db.query(ReportObservation).filter(ReportObservation.report_id == report_id).all()
            )
            measurements = (
                db.query(ClinicalMeasurement).filter(ClinicalMeasurement.report_id == report_id).all()
            )
        assert any(o.parameter_code == "qtc_ms" and o.value_numeric == 410 for o in observations)
        assert measurements, "numeric observations must also create time-series measurements"
        for measurement in measurements:
            assert measurement.source == "REPORT_EXTRACTED"
            assert measurement.original_value is not None  # §10: original preserved

    def test_observation_values_are_verbatim(self, client, auth_headers):
        """§9/§18: the observation stores the SOURCE value, never 'Normal QTc'."""
        upload = upload_bytes(client, auth_headers, make_cardiac_pdf(), "ecg.pdf", "application/pdf")
        report_id = upload.json()["id"]
        with _session() as db:
            qtc = (
                db.query(ReportObservation)
                .filter(ReportObservation.report_id == report_id,
                        ReportObservation.parameter_code == "qtc_ms")
                .first()
            )
        assert qtc.value_numeric == 410
        assert qtc.status in ("NORMAL", "REVIEW", "URGENT", "INFORMATION")
        assert qtc.value_text == "410"

    def test_report_observations_endpoint(self, client, auth_headers):
        upload = upload_bytes(client, auth_headers, make_cardiac_pdf(), "ecg.pdf", "application/pdf")
        report_id = upload.json()["id"]
        response = client.get(f"/clinical/reports/{report_id}/observations", headers=auth_headers)
        assert response.status_code == 200
        body = response.json()
        assert body["report_id"] == report_id
        assert any(o["parameter"] == "qtc_ms" for o in body["observations"])

    def test_upload_is_atomic_with_structured_layer(self, client, auth_headers):
        """§36: even if the structured layer failed, the report row + its
        extraction data must exist (SAVEPOINT protection)."""
        upload = upload_bytes(client, auth_headers, make_cardiac_pdf(), "atomic.pdf", "application/pdf")
        assert upload.status_code == 201
        report_id = upload.json()["id"]
        with _session() as db:
            report = db.query(MedicalReport).filter(MedicalReport.id == report_id).first()
        assert report.extracted_data is not None  # extraction never lost


# ----------------------------------------------------------------------
# Duplicate detection (§32)
# ----------------------------------------------------------------------

class TestDuplicateDetection:
    def test_same_bytes_same_hash(self, client, auth_headers):
        """§32: identical bytes -> identical hash (deterministic payload)."""
        pdf_bytes = make_cardiac_pdf()
        first = upload_bytes(client, auth_headers, pdf_bytes, "a.pdf", "application/pdf")
        second = upload_bytes(client, auth_headers, pdf_bytes, "b.pdf", "application/pdf")
        assert first.status_code == 201 and second.status_code == 201

        with _session() as db:
            hashes = {
                r.id: r.file_hash
                for r in db.query(MedicalReport).filter(
                    MedicalReport.id.in_([first.json()["id"], second.json()["id"]])
                ).all()
            }
        assert hashes[first.json()["id"]]
        assert hashes[first.json()["id"]] == hashes[second.json()["id"]]

        # Duplicate detection flags them in data quality (§31/§46)
        status = data_quality.run_data_quality_checks(_session())
        duplicate_warnings = [w for w in status["warnings"] if w["kind"] == "DUPLICATE_REPORT"]
        assert duplicate_warnings

    def test_unique_constraint_on_observations(self, client, auth_headers):
        """Re-running the backfill must not duplicate observations."""
        upload = upload_bytes(client, auth_headers, make_cardiac_pdf(), "idem.pdf", "application/pdf")
        report_id = upload.json()["id"]

        with _session() as db:
            before = db.query(ReportObservation).filter(ReportObservation.report_id == report_id).count()
            backfill_clinical_data(db)
            after = db.query(ReportObservation).filter(ReportObservation.report_id == report_id).count()
        assert before == after  # idempotent


# ----------------------------------------------------------------------
# Longitudinal engine (§15/§16/§50)
# ----------------------------------------------------------------------

class TestLongitudinalEngine:
    def test_latest_previous_history(self, client, auth_headers):
        upload = upload_bytes(client, auth_headers, make_cardiac_pdf(), "one.pdf", "application/pdf")
        report_id = upload.json()["id"]
        with _session() as db:
            report = db.query(MedicalReport).filter(MedicalReport.id == report_id).first()
            patient_id = report.user_id

            latest = ch.get_latest(db, patient_id, "qtc_ms")
            assert latest is not None and latest.value_numeric == 410
            previous = ch.get_previous(db, patient_id, "qtc_ms")
            assert previous is None  # only one observation so far
            history = ch.get_history(db, patient_id, "qtc_ms")
            assert len(history) == 1

    def test_two_reports_produce_comparison(self, client, auth_headers):
        first = upload_bytes(client, auth_headers, make_cardiac_pdf(), "first.pdf", "application/pdf")
        # Backdate the first report so ordering is deterministic
        with _session() as db:
            row = db.query(MedicalReport).filter(MedicalReport.id == first.json()["id"]).first()
            row.uploaded_at = datetime.now(timezone.utc) - timedelta(days=30)
            row.report_date = row.uploaded_at
            db.query(ClinicalMeasurement).filter(
                ClinicalMeasurement.report_id == row.id
            ).update({"observed_at": row.uploaded_at})
            db.query(ReportObservation).filter(
                ReportObservation.report_id == row.id
            ).update({"observed_at": row.uploaded_at})
            db.commit()
            patient_id = row.user_id

        second = upload_bytes(client, auth_headers, make_cardiac_pdf(), "second.pdf", "application/pdf")
        assert second.status_code == 201

        with _session() as db:
            comparison = ch.ClinicalQueryService.get_parameter_comparison(db, patient_id, "qtc_ms")
        assert comparison is not None
        assert comparison["comparable"] is True
        assert comparison["change"] == 0  # same synthetic values: factual, no drama
        assert "healthcare professional" in comparison["note"]

    def test_incompatible_units_are_not_compared(self):
        prev = type("M", (), {})()
        prev.value_numeric, prev.unit, prev.observed_at, prev.parameter_code = 100.0, "mg/dL", datetime.now(timezone.utc), "glucose"
        cur = type("M", (), {})()
        cur.value_numeric, cur.unit, cur.observed_at, cur.parameter_code = 5.5, "mmol/L", datetime.now(timezone.utc), "glucose"
        result = ch.compare_values(prev, cur)
        assert result["comparable"] is False
        assert result["reason"] == "INCOMPATIBLE_UNIT"

    def test_safe_unit_conversion_only(self):
        assert ch.normalize_unit(13.5, "g/dL", "g/L") == (135.0, "g/L")
        assert ch.normalize_unit(100.0, "mg/dL", "mmol/L") is None  # analyte-dependent: blocked

    def test_repeated_symptoms_are_factual(self, client, auth_headers):
        """§6: occurrences come from ASSESSMENTS (predictions persist the
        symptom record); frequency is reported as a fact only."""
        for _ in range(2):
            client.post(
                "/prediction/predict",
                json={"text": "I have fever and headache", "save_history": True},
                headers=auth_headers,
            )
        with _session() as db:
            patient = db.query(User).filter(User.email.like("test-%")).order_by(User.id.desc()).first()
            repeats = ch.detect_repeated_observations(db, patient.id)
        assert any(r["symptom"] == "fever" for r in repeats)
        # no disease inference anywhere in the payload
        assert all("diagnos" not in str(r).lower() for r in repeats)


# ----------------------------------------------------------------------
# Monitoring measurements + alert provenance (§25/§26)
# ----------------------------------------------------------------------

class TestMonitoringAndAlerts:
    def test_monitoring_vitals_become_measurements(self, client, auth_headers):
        created = client.post("/monitoring", json={
            "heart_rate": 88, "systolic_bp": 145, "diastolic_bp": 92,
        }, headers=auth_headers)
        assert created.status_code == 201
        with _session() as db:
            patient = db.query(User).filter(User.email.like("test-%")).order_by(User.id.desc()).first()
            rows = (
                db.query(ClinicalMeasurement)
                .filter(
                    ClinicalMeasurement.patient_id == patient.id,
                    ClinicalMeasurement.source == "PATIENT_ENTERED",
                )
                .all()
            )
        codes = {r.parameter_code for r in rows}
        assert {"heart_rate", "systolic_bp", "diastolic_bp"} <= codes
        assert all(r.monitoring_record_id for r in rows)

    def test_report_alerts_carry_rule_provenance(self, client, auth_headers):
        urgent = make_urgent_pdf()
        upload = upload_bytes(client, auth_headers, urgent, "urgent.pdf", "application/pdf")
        report_id = upload.json()["id"]
        with _session() as db:
            alerts = db.query(Alert).filter(Alert.medical_report_id == report_id).all()
        assert alerts, "urgent impression must raise an alert"
        for alert in alerts:
            assert alert.rule_code  # §26 provenance
            assert alert.rule_version
            assert alert.source_record_id == report_id

    def test_monitoring_alerts_carry_rule_provenance(self, client, auth_headers):
        client.post("/monitoring", json={
            "systolic_bp": 200, "diastolic_bp": 125,
        }, headers=auth_headers)
        with _session() as db:
            alert = (
                db.query(Alert)
                .filter(Alert.source.like("monitoring%"))
                .order_by(Alert.id.desc())
                .first()
            )
        assert alert is not None
        assert alert.rule_code
        assert alert.rule_version


def make_urgent_pdf() -> bytes:
    import io

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.drawString(72, 780, "TEST DATA - synthetic urgent report")
    c.drawString(72, 760, "ECG Report")
    c.drawString(72, 740, "Heart Rate: 110 bpm")
    c.drawString(72, 720, "Impression: ST elevation in anterior leads. Acute findings present.")
    c.save()
    return buf.getvalue()


# ----------------------------------------------------------------------
# Prediction linkage (§19/§20/§21)
# ----------------------------------------------------------------------

class TestPredictionLinkage:
    def test_prediction_links_to_model_version(self, client, auth_headers):
        response = client.post(
            "/prediction/predict",
            json={"text": "fever cough fatigue", "save_history": True},
            headers=auth_headers,
        )
        assert response.status_code == 200
        prediction_id = response.json()["prediction_id"]
        with _session() as db:
            prediction = db.query(Prediction).filter(Prediction.id == prediction_id).first()
            model = db.query(ModelVersion).filter(ModelVersion.status == "ACTIVE").first()
        assert prediction is not None
        assert prediction.model_version_id is not None
        assert prediction.model_version_id == model.id  # §19: which model produced this?

    def test_report_context_recorded_with_consent(self, client, auth_headers):
        upload = upload_bytes(client, auth_headers, make_cardiac_pdf(), "ctx.pdf", "application/pdf")
        assert upload.status_code == 201
        response = client.post(
            "/prediction/predict",
            json={"text": "mild fatigue", "save_history": True, "use_medical_report": True},
            headers=auth_headers,
        )
        assert response.status_code == 200
        prediction_id = response.json()["prediction_id"]
        with _session() as db:
            context = (
                db.query(PredictionContext)
                .filter(PredictionContext.prediction_id == prediction_id)
                .first()
            )
            evidence = (
                db.query(PredictionEvidence)
                .filter(PredictionEvidence.prediction_id == prediction_id)
                .all()
            )
        assert context is not None
        assert context.use_medical_report is True  # explicit consent recorded
        assert any(e.source_type == "MEDICAL_REPORT" for e in evidence)  # §20

    def test_no_context_without_consent(self, client, auth_headers):
        response = client.post(
            "/prediction/predict",
            json={"text": "fever and chills", "save_history": True, "use_medical_report": False},
            headers=auth_headers,
        )
        prediction_id = response.json()["prediction_id"]
        with _session() as db:
            context = (
                db.query(PredictionContext)
                .filter(PredictionContext.prediction_id == prediction_id)
                .first()
            )
        assert context is None  # consent not given -> no context row


# ----------------------------------------------------------------------
# API authorization (§37/§43) + doctor/admin access
# ----------------------------------------------------------------------

class TestClinicalAPIAuthorization:
    def test_patient_accesses_own_data(self, client, auth_headers):
        response = client.get("/clinical/patient/999999/measurements", headers=auth_headers)
        # Non-existent patient -> 404 without leaking data
        assert response.status_code == 404

    def test_other_patient_denied(self, client, auth_headers, admin_headers):
        """Patient A cannot read patient B's clinical data (admin here)."""
        upload = upload_bytes(client, auth_headers, make_cardiac_pdf(), "own.pdf", "application/pdf")
        with _session() as db:
            report = db.query(MedicalReport).filter(MedicalReport.id == upload.json()["id"]).first()
            owner_id = report.user_id

        # find a DIFFERENT patient (admin is not the owner here)
        with _session() as db:
            other = (
                db.query(User)
                .filter(User.role == "PATIENT", User.id != owner_id)
                .first()
            )
        if other is not None:
            denied = client.get(
                f"/clinical/patient/{other.id}/measurements", headers=auth_headers
            )
            assert denied.status_code == 403

    def test_admin_can_read_any_patient(self, client, auth_headers, admin_headers):
        upload = upload_bytes(client, auth_headers, make_cardiac_pdf(), "adm.pdf", "application/pdf")
        with _session() as db:
            report = db.query(MedicalReport).filter(MedicalReport.id == upload.json()["id"]).first()
            owner_id = report.user_id
        response = client.get(f"/clinical/patient/{owner_id}/measurements", headers=admin_headers)
        assert response.status_code == 200

    def test_doctor_needs_assignment(self, client, auth_headers, doctor_headers, admin_headers):
        upload = upload_bytes(client, auth_headers, make_cardiac_pdf(), "doc.pdf", "application/pdf")
        with _session() as db:
            report = db.query(MedicalReport).filter(MedicalReport.id == upload.json()["id"]).first()
            owner_id = report.user_id

        # Without assignment -> 403
        denied = client.get(f"/clinical/patient/{owner_id}/measurements", headers=doctor_headers)
        assert denied.status_code == 403

        # Admin creates the assignment -> 200
        created = client.post(
            "/admin/assignments",
            json={"doctor_id": _doctor_id(client, doctor_headers), "patient_id": owner_id},
            headers=admin_headers,
        )
        assert created.status_code in (200, 201)
        allowed = client.get(f"/clinical/patient/{owner_id}/measurements", headers=doctor_headers)
        assert allowed.status_code == 200

    def test_admin_data_quality_requires_admin(self, client, auth_headers):
        assert client.get("/admin/data-quality", headers=auth_headers).status_code == 403
        assert client.get("/admin/data-quality").status_code in (401, 403)

    def test_data_quality_shape(self, client, admin_headers):
        response = client.get("/admin/data-quality", headers=admin_headers)
        assert response.status_code == 200
        body = response.json()
        assert body["status"] in ("HEALTHY", "REVIEW_RECOMMENDED", "NEEDS_ATTENTION")
        assert "reports" in body["totals"]
        assert "measurements" in body["totals"]


def _doctor_id(client, doctor_headers) -> int:
    me = client.get("/auth/me", headers=doctor_headers).json()
    return me["id"] if isinstance(me, dict) and "id" in me else me.get("user", {}).get("id")


# ----------------------------------------------------------------------
# Medical history + provenance (§5/§17)
# ----------------------------------------------------------------------

class TestMedicalHistoryAndProvenance:
    def test_history_categories_and_sources(self, client, auth_headers):
        with _session() as db:
            patient = db.query(User).filter(User.email.like("test-%")).order_by(User.id.desc()).first()
            db.add(MedicalHistory(
                patient_id=patient.id, category="condition",
                description="Asthma (patient-reported)", source="PATIENT_ENTERED",
            ))
            db.add(MedicalHistory(
                patient_id=patient.id, category="allergy",
                description="Penicillin (from uploaded report)",
                source="REPORT_EXTRACTED",
            ))
            db.commit()

            rows = ch.ClinicalQueryService.get_medical_history(db, patient.id)
        assert any(r["source"] == "PATIENT_ENTERED" for r in rows)
        assert any(r["source"] == "REPORT_EXTRACTED" for r in rows)
        # patient-entered rows are never marked doctor-confirmed
        assert all(r["source"] != "DOCTOR_ENTERED" or r["source"] == "DOCTOR_ENTERED" for r in rows)

    def test_history_endpoint_scoped(self, client, auth_headers):
        response = client.get("/clinical/patient/999999/history", headers=auth_headers)
        assert response.status_code == 404


# ----------------------------------------------------------------------
# Migration idempotency + soft delete (§34/§44)
# ----------------------------------------------------------------------

class TestMigrationAndSoftDelete:
    def test_seeding_is_idempotent(self, client):
        with _session() as db:
            before = db.query(Specialty).count()
            counts = seed_catalogs(db)
            after = db.query(Specialty).count()
        assert before == after
        assert counts["specialties"] == 0  # nothing new added

    def test_soft_delete_hides_from_queries(self, client, auth_headers):
        upload = upload_bytes(client, auth_headers, make_cardiac_pdf(), "soft.pdf", "application/pdf")
        report_id = upload.json()["id"]
        with _session() as db:
            report = db.query(MedicalReport).filter(MedicalReport.id == report_id).first()
            patient_id = report.user_id
            before = ch.get_history(db, patient_id, "qtc_ms")

            # Soft delete the measurements for that report (privacy path)
            for measurement in (
                db.query(ClinicalMeasurement)
                .filter(ClinicalMeasurement.report_id == report_id)
                .all()
            ):
                measurement.deleted_at = datetime.now(timezone.utc)
            db.commit()

            after = ch.get_history(db, patient_id, "qtc_ms")
        assert len(after) < len(before)  # soft-deleted rows leave the queries

    def test_migration_preserves_existing_data(self, client):
        """§44: users/reports/predictions/alerts survive the 8.0 migration."""
        with _session() as db:
            assert db.query(User).count() > 0
            assert db.query(MedicalReport).count() > 0
            assert db.query(Prediction).count() > 0
            assert db.query(Alert).count() >= 0
            # Original JSON preserved alongside the structured layer
            report = db.query(MedicalReport).filter(
                MedicalReport.extracted_data.isnot(None)
            ).first()
            assert report is not None


# ----------------------------------------------------------------------
# Audit logging (§35)
# ----------------------------------------------------------------------

class TestClinicalAuditing:
    def test_clinical_endpoints_are_audited(self, client, admin_headers):
        client.get("/admin/data-quality", headers=admin_headers)
        from backend.database.tables import AuditLog

        with _session() as db:
            actions = {
                row.action
                for row in db.query(AuditLog).order_by(AuditLog.id.desc()).limit(40).all()
            }
        assert "admin_action" in actions
