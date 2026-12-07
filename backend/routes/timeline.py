"""
MediMind backend - health timeline routes.

    GET /timeline       - the caller's own chronological health events
    GET /timeline/{id}  - authorized doctor access to one patient's timeline

Events are assembled from REAL records only (symptom submissions, AI
predictions, reports, doctor notes). Nothing is synthesised: an account
with no history returns an empty list.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from backend.database.connection import get_db
from backend.database.tables import (
    DoctorNote,
    MedicalReport,
    Prediction,
    Report,
    SymptomRecord,
    User,
)
from backend.utils import audit
from backend.utils.authentication import doctor_can_access_patient, require_doctor, require_user

router = APIRouter(prefix="/timeline", tags=["Health Timeline"])


def _event(
    kind: str,
    created_at,
    title: str,
    description: str,
    *,
    status_label: str | None = None,
    confidence: float | None = None,
    resource_id: int | None = None,
    link: str | None = None,
    actor: str | None = None,
    details: dict | None = None,
) -> dict:
    return {
        "event_type": kind,
        "timestamp": created_at,
        "title": title,
        "description": description,
        "status": status_label,
        "confidence": confidence,
        "resource_id": resource_id,
        "link": link,
        "actor": actor,
        "details": details or {},
    }


def _timeline_for(db: Session, patient: User) -> list[dict]:
    """Collect every stored event type for one patient, newest first."""
    events: list[dict] = []

    for record in (
        db.query(SymptomRecord)
        .filter(SymptomRecord.user_id == patient.id)
        .order_by(SymptomRecord.created_at.desc())
        .limit(200)
        .all()
    ):
        symptoms = json.loads(record.extracted_symptoms or "[]")
        events.append(
            _event(
                "symptoms_submitted",
                record.created_at,
                "Symptoms reported",
                f"Reported: {(record.symptom_text or '')[:140]}",
                status_label=f"{len(symptoms)} symptom(s) detected",
                resource_id=record.id,
                details={
                    "extracted_symptoms": symptoms,
                    "duration": record.duration,
                    "severity": record.severity,
                },
            )
        )

    for prediction in (
        db.query(Prediction)
        .filter(Prediction.user_id == patient.id)
        .order_by(Prediction.created_at.desc())
        .limit(200)
        .all()
    ):
        events.append(
            _event(
                "ai_assessment",
                prediction.created_at,
                "AI preliminary assessment",
                f"Possible condition based on reported symptoms: {prediction.predicted_condition}",
                status_label=prediction.review_status,
                confidence=prediction.confidence,
                resource_id=prediction.id,
                link="/prediction",
                details={
                    "model_name": prediction.model_name,
                    "condition": prediction.predicted_condition,
                    "alternatives": json.loads(prediction.alternatives or "[]"),
                    "symptom_record_id": prediction.symptom_record_id,
                },
            )
        )

    for report in (
        db.query(Report)
        .filter(Report.user_id == patient.id)
        .order_by(Report.created_at.desc())
        .limit(200)
        .all()
    ):
        condition = report.prediction.predicted_condition if report.prediction else None
        events.append(
            _event(
                "report_generated",
                report.created_at,
                "Assessment report generated",
                f"Report for {condition or 'assessment'} stored and available as PDF.",
                resource_id=report.id,
                link=f"/reports/{report.id}",
                details={"prediction_id": report.prediction_id, "condition": condition},
            )
        )

    for note in (
        db.query(DoctorNote)
        .filter(DoctorNote.patient_id == patient.id)
        .order_by(DoctorNote.created_at.desc())
        .limit(200)
        .all()
    ):
        events.append(
            _event(
                "doctor_note",
                note.created_at,
                "Professional note added",
                (note.note_text or "")[:160],
                status_label=note.note_type,
                resource_id=note.id,
                actor=note.doctor.name if note.doctor else "Healthcare professional",
                details={
                    "doctor_name": note.doctor.name if note.doctor else None,
                    "note_type": note.note_type,
                    "prediction_id": note.prediction_id,
                    "note_text": note.note_text,
                },
            )
        )

    # MediMind 6.0: uploaded medical reports (+ analysis / findings / review)
    for report in (
        db.query(MedicalReport)
        .filter(MedicalReport.user_id == patient.id)
        .order_by(MedicalReport.uploaded_at.desc())
        .limit(200)
        .all()
    ):
        is_cardiac = report.report_type == "CARDIAC"
        is_diabetes = report.report_type == "DIABETES"
        label = (
            "Cardiac report" if is_cardiac
            else ("Diabetes report" if is_diabetes else "Medical report")
        )
        events.append(
            _event(
                "medical_report_uploaded",
                report.uploaded_at,
                f"{label} uploaded",
                f"{report.file_name} stored securely and processed.",
                status_label=report.status,
                resource_id=report.id,
                link=f"/medical-reports/{report.id}",
                details={
                    "report_type": report.report_type,
                    "file_type": report.file_type,
                    "extraction_status": report.extraction_status,
                    "specialist_status": report.specialist_status,
                },
            )
        )
        analysis = None
        if report.analysis_json:
            try:
                analysis = json.loads(report.analysis_json)
            except (TypeError, ValueError):
                analysis = None
        if analysis:
            events.append(
                _event(
                    "medical_report_analyzed",
                    report.uploaded_at,
                    f"{label} analyzed",
                    "Specialized analysis completed from the uploaded document.",
                    status_label=analysis.get("overall_flag"),
                    resource_id=report.id,
                    link=f"/medical-reports/{report.id}",
                    details={
                        "report_type": report.report_type,
                        "overall_flag": analysis.get("overall_flag"),
                    },
                )
            )
            findings = analysis.get("findings") or []
            flagged = [f for f in findings if f.get("severity") in ("review", "important_review", "urgent")]
            if flagged:
                events.append(
                    _event(
                        "medical_report_finding",
                        report.uploaded_at,
                        "Cardiac finding detected" if is_cardiac
                        else (
                            "Diabetes finding detected" if is_diabetes
                            else "Report finding detected"
                        ),
                        f"{len(flagged)} finding(s) require professional review.",
                        status_label=analysis.get("overall_flag"),
                        resource_id=report.id,
                        link=f"/medical-reports/{report.id}",
                        details={
                            "report_type": report.report_type,
                            "finding_count": len(flagged),
                            "overall_flag": analysis.get("overall_flag"),
                        },
                    )
                )
        if report.review_status == "REVIEWED":
            reviewer = db.query(User).filter(User.id == report.reviewed_by).first()
            events.append(
                _event(
                    "medical_report_reviewed",
                    report.reviewed_at or report.uploaded_at,
                    f"{label} reviewed by doctor",
                    (report.review_notes or "Reviewed by a healthcare professional.")[:160],
                    status_label="REVIEWED",
                    resource_id=report.id,
                    link=f"/medical-reports/{report.id}",
                    actor=reviewer.name if reviewer else "Healthcare professional",
                    details={
                        "report_type": report.report_type,
                        "doctor_name": reviewer.name if reviewer else None,
                        "review_notes": report.review_notes,
                    },
                )
            )

    events.sort(key=lambda e: e["timestamp"], reverse=True)
    return events


@router.get("")
def my_timeline(
    limit: int = Query(default=100, ge=1, le=300),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    """The caller's own timeline (real events only)."""
    events = _timeline_for(db, current_user)
    return {"total": len(events), "events": events[:limit]}


@router.get("/{patient_id}")
def patient_timeline(
    patient_id: int,
    request: Request,
    db: Session = Depends(get_db),
    doctor: User = Depends(require_doctor),
):
    """Doctor/admin view of an authorized patient's timeline (audited)."""
    patient = db.query(User).filter(User.id == patient_id, User.role == "PATIENT").first()
    if patient is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found.")

    if not doctor_can_access_patient(db, doctor, patient.id):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "You are not authorized to access this patient's timeline.",
        )

    audit.record_audit(
        db,
        action=audit.ACTION_PATIENT_ACCESS,
        user=doctor,
        resource_type="patient",
        resource_id=patient.id,
        ip_address=audit.client_ip(request),
        metadata={"view": "timeline"},
    )

    events = _timeline_for(db, patient)
    return {
        "patient": {"id": patient.id, "name": patient.name},
        "total": len(events),
        "events": events,
    }
