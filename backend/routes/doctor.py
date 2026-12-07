"""
MediMind backend - doctor workspace routes (RBAC: DOCTOR / ADMIN).

    GET  /doctor/overview                      - workspace statistics
    GET  /doctor/patients                      - authorized patient list
    GET  /doctor/patients/{patient_id}         - full patient chart
    POST /doctor/patients/{patient_id}/notes   - add a clinical note
    PUT  /doctor/predictions/{id}/review       - set review status
    GET  /doctor/reports/{report_id}/pdf       - authorized patient report PDF

Security model:
  * every route requires the DOCTOR (or ADMIN) role - re-verified from the DB
  * every patient-scoped route verifies an explicit doctor-patient
    assignment (admins may inspect any record for administration)
  * patient access is audited
  * doctors can annotate review status but can NEVER modify the ML
    prediction itself (condition / confidence are immutable here)
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.database.connection import get_db
from backend.database.tables import (
    REVIEW_FLAGGED,
    REVIEW_PENDING,
    REVIEW_REVIEWED,
    ALL_REVIEW_STATUSES,
    DoctorAssignment,
    DoctorNote,
    Prediction,
    Report,
    SymptomRecord,
    User,
)
from backend.models.report import ReportDetail
from backend.routes.reports import _fetch_owned_report, _render_report_pdf, _to_detail
from backend.utils import audit
from backend.utils.authentication import doctor_can_access_patient, get_owned_patient, require_doctor
from backend.services import clinical_history as ch  # 8.0 §40

router = APIRouter(prefix="/doctor", tags=["Doctor Workspace"])


class NoteCreate(BaseModel):
    note_type: str = Field(default="clinical_review", pattern="^(clinical_review|follow_up)$")
    note_text: str = Field(min_length=3, max_length=4000)
    prediction_id: int | None = Field(default=None, ge=1)


class ReviewUpdate(BaseModel):
    review_status: str = Field(pattern="^(PENDING|REVIEWED|FLAGGED)$")


# ----------------------------------------------------------------------
# Overview
# ----------------------------------------------------------------------


@router.get("/overview")
def doctor_overview(
    db: Session = Depends(get_db),
    doctor: User = Depends(require_doctor),
):
    """Real workspace statistics for the doctor's dashboard."""
    assigned_ids_q = db.query(DoctorAssignment.patient_id).filter(
        DoctorAssignment.doctor_id == doctor.id
    )
    assigned_ids = [row[0] for row in assigned_ids_q.all()]

    predictions_q = db.query(Prediction).filter(Prediction.user_id.in_(assigned_ids))
    total_predictions = predictions_q.count()
    pending = predictions_q.filter(Prediction.review_status == REVIEW_PENDING).count()
    reviewed = predictions_q.filter(Prediction.review_status == REVIEW_REVIEWED).count()
    flagged = predictions_q.filter(Prediction.review_status == REVIEW_FLAGGED).count()

    recent = (
        db.query(Prediction)
        .filter(Prediction.user_id.in_(assigned_ids))
        .order_by(Prediction.created_at.desc())
        .limit(5)
        .all()
    )

    return {
        "assigned_patients": len(assigned_ids),
        "total_assessments": total_predictions,
        "pending_review": pending,
        "reviewed": reviewed,
        "flagged": flagged,
        "notes_written": db.query(DoctorNote).filter(DoctorNote.doctor_id == doctor.id).count(),
        "recent_assessments": [
            {
                "id": p.id,
                "patient_id": p.user_id,
                "patient_name": p.user.name if p.user else None,
                "condition": p.predicted_condition,
                "confidence": p.confidence,
                "review_status": p.review_status,
                "created_at": p.created_at,
            }
            for p in recent
        ],
    }


# ----------------------------------------------------------------------
# Patient list & detail
# ----------------------------------------------------------------------


@router.get("/patients")
def doctor_patients(
    search: str | None = Query(default=None, max_length=120),
    db: Session = Depends(get_db),
    doctor: User = Depends(require_doctor),
):
    """Directory of patients this doctor is authorized to see."""
    query = (
        db.query(User)
        .join(DoctorAssignment, DoctorAssignment.patient_id == User.id)
        .filter(DoctorAssignment.doctor_id == doctor.id, User.role == "PATIENT")
    )
    if search and search.strip():
        like = f"%{search.strip()}%"
        query = query.filter((User.name.ilike(like)) | (User.email.ilike(like)))

    patients = query.order_by(User.name).all()

    items = []
    for patient in patients:
        last_prediction = (
            db.query(Prediction)
            .filter(Prediction.user_id == patient.id)
            .order_by(Prediction.created_at.desc())
            .first()
        )
        pending_count = (
            db.query(Prediction)
            .filter(Prediction.user_id == patient.id, Prediction.review_status == REVIEW_PENDING)
            .count()
        )
        last_activity = max(
            (
                last_prediction.created_at if last_prediction else None,
                patient.created_at,
            ),
            key=lambda v: (v is not None, v),
        )
        items.append(
            {
                "id": patient.id,
                "name": patient.name,
                "email": patient.email,
                "age": patient.age,
                "gender": patient.gender,
                "last_assessment": (
                    {
                        "condition": last_prediction.predicted_condition,
                        "confidence": last_prediction.confidence,
                        "review_status": last_prediction.review_status,
                        "created_at": last_prediction.created_at,
                    }
                    if last_prediction
                    else None
                ),
                "pending_reviews": pending_count,
                "last_activity": last_activity,
            }
        )

    return {"total": len(items), "patients": items}


def _latest_observations(db: Session, patient_id: int, limit: int = 40) -> list[dict]:
    """8.0 §40: newest report observations for the doctor chart."""
    from backend.database.tables import ReportObservation

    rows = (
        db.query(ReportObservation)
        .filter(ReportObservation.patient_id == patient_id)
        .order_by(ReportObservation.observed_at.desc(), ReportObservation.id.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "parameter": row.parameter_code,
            "parameter_name": row.parameter_name,
            "value": row.value_numeric if row.value_numeric is not None else row.value_text,
            "unit": row.unit,
            "reference_text": row.reference_text,
            "status": row.status,
            "specialty": row.specialty_code,
            "report_id": row.report_id,
            "observed_at": row.observed_at.isoformat() if row.observed_at else None,
        }
        for row in rows
    ]


def _prediction_to_dict(p: Prediction) -> dict:
    return {
        "id": p.id,
        "condition": p.predicted_condition,
        "confidence": p.confidence,
        "alternatives": json.loads(p.alternatives or "[]"),
        "model_name": p.model_name,
        "review_status": p.review_status,
        "reviewed_at": p.reviewed_at,
        "reviewed_by": p.reviewed_by,
        "symptom_text": p.symptom_record.symptom_text if p.symptom_record else None,
        "extracted_symptoms": (
            json.loads(p.symptom_record.extracted_symptoms or "[]") if p.symptom_record else []
        ),
        "duration": p.symptom_record.duration if p.symptom_record else None,
        "severity": p.symptom_record.severity if p.symptom_record else None,
        "created_at": p.created_at,
    }


@router.get("/patients/{patient_id}")
def doctor_patient_detail(
    patient_id: int,
    request: Request,
    db: Session = Depends(get_db),
    doctor: User = Depends(require_doctor),
):
    """Full patient chart for an authorized patient (audited access)."""
    patient = get_owned_patient(patient_id, current_user=doctor, db=db)

    audit.record_audit(
        db,
        action=audit.ACTION_PATIENT_ACCESS,
        user=doctor,
        resource_type="patient",
        resource_id=patient.id,
        ip_address=audit.client_ip(request),
        metadata={"view": "chart"},
    )

    predictions = (
        db.query(Prediction)
        .filter(Prediction.user_id == patient.id)
        .order_by(Prediction.created_at.desc())
        .limit(50)
        .all()
    )
    notes = (
        db.query(DoctorNote)
        .filter(DoctorNote.patient_id == patient.id)
        .order_by(DoctorNote.created_at.desc())
        .limit(50)
        .all()
    )
    reports = (
        db.query(Report)
        .filter(Report.user_id == patient.id)
        .order_by(Report.created_at.desc())
        .limit(50)
        .all()
    )

    return {
        "patient": {
            "id": patient.id,
            "name": patient.name,
            "email": patient.email,
            "age": patient.age,
            "gender": patient.gender,
            "member_since": patient.created_at,
        },
        "predictions": [_prediction_to_dict(p) for p in predictions],
        "notes": [
            {
                "id": n.id,
                "note_type": n.note_type,
                "note_text": n.note_text,
                "prediction_id": n.prediction_id,
                "doctor_name": n.doctor.name if n.doctor else None,
                "created_at": n.created_at,
            }
            for n in notes
        ],
        "reports": [
            {
                "id": r.id,
                "created_at": r.created_at,
                "condition": r.prediction.predicted_condition if r.prediction else None,
            }
            for r in reports
        ],
        # 8.0 §40: structured clinical layers in the doctor chart. Every
        # item is linked and provenance-labelled - observations carry their
        # source (REPORT_EXTRACTED etc.), never an AI interpretation.
        "medical_reports": ch.ClinicalQueryService.get_report_history(db, patient.id, limit=10),
        "observations": _latest_observations(db, patient.id, limit=40),
        "measurements": ch.ClinicalQueryService.get_latest_cardiac_values(db, patient.id),
        "repeated_symptoms": ch.detect_repeated_observations(db, patient.id, limit=8),
        "medical_history": ch.ClinicalQueryService.get_medical_history(db, patient.id),
        "recent_alerts": ch.ClinicalQueryService.get_recent_alerts(db, patient.id, limit=5),
    }


# ----------------------------------------------------------------------
# Clinical notes & review status
# ----------------------------------------------------------------------


@router.post("/patients/{patient_id}/notes", status_code=status.HTTP_201_CREATED)
def add_note(
    patient_id: int,
    payload: NoteCreate,
    request: Request,
    db: Session = Depends(get_db),
    doctor: User = Depends(require_doctor),
):
    """Add a clinical review / follow-up note for an authorized patient."""
    patient = get_owned_patient(patient_id, current_user=doctor, db=db)

    if payload.prediction_id is not None:
        prediction = (
            db.query(Prediction)
            .filter(
                Prediction.id == payload.prediction_id,
                Prediction.user_id == patient.id,
            )
            .first()
        )
        if prediction is None:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                "Prediction not found for this patient.",
            )

    note = DoctorNote(
        doctor_id=doctor.id,
        patient_id=patient.id,
        prediction_id=payload.prediction_id,
        note_type=payload.note_type,
        note_text=payload.note_text.strip(),
    )
    db.add(note)
    db.commit()
    db.refresh(note)

    audit.record_audit(
        db,
        action=audit.ACTION_NOTE_CREATE,
        user=doctor,
        resource_type="doctor_note",
        resource_id=note.id,
        ip_address=audit.client_ip(request),
        metadata={"patient_id": patient.id, "note_type": note.note_type},
    )

    return {
        "id": note.id,
        "note_type": note.note_type,
        "note_text": note.note_text,
        "prediction_id": note.prediction_id,
        "doctor_name": doctor.name,
        "created_at": note.created_at,
    }


@router.put("/predictions/{prediction_id}/review")
def update_review_status(
    prediction_id: int,
    payload: ReviewUpdate,
    request: Request,
    db: Session = Depends(get_db),
    doctor: User = Depends(require_doctor),
):
    """Set the doctor review status on a patient's assessment.

    Only the review metadata changes - the ML prediction (condition,
    confidence, alternatives) is immutable by design.
    """
    prediction = db.query(Prediction).filter(Prediction.id == prediction_id).first()
    if prediction is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Prediction not found.")

    if not doctor_can_access_patient(db, doctor, prediction.user_id):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "You are not authorized to review this patient's assessments.",
        )

    old_status = prediction.review_status
    prediction.review_status = payload.review_status
    if payload.review_status in (REVIEW_REVIEWED, REVIEW_FLAGGED):
        prediction.reviewed_by = doctor.id
        from datetime import datetime, timezone

        prediction.reviewed_at = datetime.now(timezone.utc)
    db.commit()

    audit.record_audit(
        db,
        action=audit.ACTION_REVIEW_UPDATE,
        user=doctor,
        resource_type="prediction",
        resource_id=prediction.id,
        ip_address=audit.client_ip(request),
        metadata={
            "patient_id": prediction.user_id,
            "old_status": old_status,
            "new_status": payload.review_status,
        },
    )

    return {
        "id": prediction.id,
        "review_status": prediction.review_status,
        "reviewed_by": prediction.reviewed_by,
        "reviewed_at": prediction.reviewed_at,
    }


# ----------------------------------------------------------------------
# Patient reports (doctor view)
# ----------------------------------------------------------------------


@router.get("/reports/{report_id}", response_model=ReportDetail)
def doctor_report_detail(
    report_id: int,
    request: Request,
    db: Session = Depends(get_db),
    doctor: User = Depends(require_doctor),
):
    """Read-only access to an authorized patient's report content."""
    report = db.query(Report).filter(Report.id == report_id).first()
    if report is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found.")

    if not doctor_can_access_patient(db, doctor, report.user_id):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "You are not authorized to access this patient's reports.",
        )

    audit.record_audit(
        db,
        action=audit.ACTION_PATIENT_ACCESS,
        user=doctor,
        resource_type="report",
        resource_id=report.id,
        ip_address=audit.client_ip(request),
        metadata={"patient_id": report.user_id, "view": "report_detail"},
    )
    return _to_detail(report)


@router.get("/reports/{report_id}/pdf")
def doctor_report_pdf(
    report_id: int,
    request: Request,
    db: Session = Depends(get_db),
    doctor: User = Depends(require_doctor),
):
    """Download an authorized patient's report PDF (audited)."""
    report = db.query(Report).filter(Report.id == report_id).first()
    if report is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found.")

    if not doctor_can_access_patient(db, doctor, report.user_id):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "You are not authorized to access this patient's reports.",
        )

    audit.record_audit(
        db,
        action=audit.ACTION_PATIENT_ACCESS,
        user=doctor,
        resource_type="report",
        resource_id=report.id,
        ip_address=audit.client_ip(request),
        metadata={"patient_id": report.user_id, "view": "report_pdf"},
    )

    content = json.loads(report.report_content)
    pdf_bytes = _render_report_pdf(content)
    filename = f"medimind_report_{report.id}.pdf"
    return StreamingResponse(
        _bytes_io(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _bytes_io(data: bytes):
    from io import BytesIO

    return BytesIO(data)
