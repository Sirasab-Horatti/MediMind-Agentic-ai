"""
MediMind backend - report routes.

    GET  /reports            - list the user's reports
    GET  /reports/{id}       - full report content (owner-only)
    POST /reports/generate   - create a report from a stored prediction
    GET  /reports/{id}/pdf   - download the report as a formatted PDF
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from io import BytesIO

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.database.connection import get_db
from backend.database.tables import Alert, DoctorNote, MonitoringRecord, Prediction, Report, User
from backend.models.report import ReportDetail, ReportListResponse, ReportOut
from backend.utils.authentication import require_user

router = APIRouter(prefix="/reports", tags=["Reports"])


class ReportGenerateRequest(BaseModel):
    prediction_id: int


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------


def _build_report_content(report: Report, prediction: Prediction, db: Session) -> dict:
    """Structured report content stored as JSON in the database.

    4.0 reports include the explainability section, agent trail, recent
    monitoring observations, alerts and doctor review - all real records.
    """
    record = prediction.symptom_record
    user = report.user

    # Explainability - recompute from the persisted model input (real model)
    explanation = None
    try:
        from agents.diagnosis_agent import DiagnosisAgent
        from ml.explain import explain_prediction

        agent = DiagnosisAgent()
        explanation = explain_prediction(
            agent.model, agent.label_encoder, record.extracted_symptoms or ""
        )
    except Exception:  # noqa: BLE001 - report must generate even without model
        explanation = None

    # Recent monitoring observations (patient-entered, last 5)
    monitoring = (
        db.query(MonitoringRecord)
        .filter(MonitoringRecord.user_id == user.id)
        .order_by(MonitoringRecord.created_at.desc())
        .limit(5)
        .all()
    )

    # Active/related alerts for this prediction (or patient-wide, latest 5)
    alerts = (
        db.query(Alert)
        .filter(
            Alert.patient_id == user.id,
            or_(Alert.prediction_id == prediction.id, Alert.prediction_id.is_(None)),
        )
        .order_by(Alert.created_at.desc())
        .limit(5)
        .all()
    )

    # Doctor review state + professional notes on this prediction
    doctor_user = None
    if prediction.reviewed_by:
        doctor_user = db.query(User).filter(User.id == prediction.reviewed_by).first()
    notes = (
        db.query(DoctorNote)
        .filter(DoctorNote.prediction_id == prediction.id)
        .order_by(DoctorNote.created_at.desc())
        .all()
    )

    return {
        "report_id": report.id,
        "report_title": "MediMind Health Assessment Report",
        "report_subtitle": "Preliminary AI assessment - not a medical diagnosis",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model_version": {
            "model_name": prediction.model_name,
            "note": "Deployed model at the time of assessment",
        },
        "patient": {
            "name": user.name,
            "age": user.age,
            "gender": user.gender,
        },
        "assessment": {
            "symptom_text": record.symptom_text,
            "extracted_symptoms": json.loads(record.extracted_symptoms or "[]"),
            "duration": record.duration,
            "severity": record.severity,
        },
        "prediction": {
            "condition": prediction.predicted_condition,
            "confidence": prediction.confidence,
            "alternatives": json.loads(prediction.alternatives or "[]"),
            "model_name": prediction.model_name,
            "predicted_at": (
                prediction.created_at.isoformat() if prediction.created_at else None
            ),
        },
        "explanation": explanation,
        "agent_trail": {
            "pipeline": [
                "interaction_agent",
                "symptom_agent",
                "preprocessing_agent",
                "diagnosis_agent",
                "recommendation_agent",
            ],
            "note": "Sequential multi-agent workflow executed for this assessment.",
        },
        "monitoring": [
            {
                "recorded_at": m.created_at.isoformat() if m.created_at else None,
                "symptom_note": m.symptom_note,
                "temperature_c": m.temperature_c,
                "heart_rate": m.heart_rate,
                "systolic_bp": m.systolic_bp,
                "diastolic_bp": m.diastolic_bp,
                "blood_glucose": m.blood_glucose,
                "agent_status": m.agent_status,
                "data_source": "patient-entered",
            }
            for m in monitoring
        ],
        "alerts": [
            {
                "created_at": a.created_at.isoformat() if a.created_at else None,
                "type": a.alert_type,
                "severity": a.severity,
                "title": a.title,
                "status": a.status,
            }
            for a in alerts
        ],
        "doctor_review": {
            "review_status": prediction.review_status,
            "reviewed_by": doctor_user.name if doctor_user else None,
            "reviewed_at": (
                prediction.reviewed_at.isoformat() if prediction.reviewed_at else None
            ),
            "notes": [
                {
                    "note_type": n.note_type,
                    "note_text": n.note_text,
                    "doctor_name": n.doctor.name if n.doctor else None,
                    "created_at": n.created_at.isoformat() if n.created_at else None,
                }
                for n in notes
            ],
        },
        "disclaimer": (
            "MediMind provides an AI-based preliminary health assessment for "
            "educational and decision-support purposes. It is not a substitute "
            "for professional medical diagnosis, treatment, or emergency care. "
            "Monitoring values are patient-entered observations."
        ),
    }


def _fetch_owned_report(db: Session, report_id: int, user: User) -> Report:
    """Load a report enforcing user ownership (authorisation check)."""
    report = (
        db.query(Report)
        .filter(Report.id == report_id, Report.user_id == user.id)
        .first()
    )
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Report not found.",
        )
    return report


def _to_detail(report: Report) -> ReportDetail:
    """Convert a Report row to the ReportDetail response schema."""
    return ReportDetail(
        id=report.id,
        prediction_id=report.prediction_id,
        created_at=report.created_at,
        report_content=json.loads(report.report_content),
    )


# ----------------------------------------------------------------------
# Routes
# ----------------------------------------------------------------------


@router.get("", response_model=ReportListResponse)
def list_reports(
    skip: int = 0,
    limit: int = 20,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    """List the current user's reports, newest first."""
    query = (
        db.query(Report)
        .filter(Report.user_id == current_user.id)
        .order_by(Report.created_at.desc())
    )
    total = query.count()
    rows = query.offset(skip).limit(min(limit, 100)).all()
    return ReportListResponse(
        reports=[
            ReportOut(
                id=r.id,
                prediction_id=r.prediction_id,
                created_at=r.created_at,
                condition=r.prediction.predicted_condition,
                confidence=r.prediction.confidence,
                symptoms=json.loads(r.prediction.symptom_record.extracted_symptoms or "[]"),
            )
            for r in rows
        ],
        total=total,
    )


@router.get("/{report_id}", response_model=ReportDetail)
def get_report(
    report_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    """Return one report with full structured content (owner-only)."""
    report = _fetch_owned_report(db, report_id, current_user)
    return _to_detail(report)


@router.post("/generate", response_model=ReportDetail, status_code=status.HTTP_201_CREATED)
def generate_report(
    payload: ReportGenerateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    """Create a report from one of the user's own predictions."""
    prediction = (
        db.query(Prediction)
        .filter(
            Prediction.id == payload.prediction_id,
            Prediction.user_id == current_user.id,
        )
        .first()
    )
    if prediction is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Prediction not found. Run an assessment first.",
        )

    # Idempotent: return the existing report instead of duplicating
    existing = (
        db.query(Report)
        .filter(Report.prediction_id == prediction.id, Report.user_id == current_user.id)
        .first()
    )
    if existing is not None:
        return _to_detail(existing)

    report = Report(
        user_id=current_user.id,
        prediction_id=prediction.id,
        report_content="{}",  # placeholder; filled after we have the row
    )
    db.add(report)
    db.flush()  # assign report.id and wire relationships

    # Now that relationships are loaded, build and store the real content
    report.report_content = json.dumps(_build_report_content(report, prediction, db))
    db.commit()
    db.refresh(report)
    return _to_detail(report)


@router.get("/{report_id}/pdf")
def download_report_pdf(
    report_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    """Download one of the user's reports as a formatted PDF."""
    report = _fetch_owned_report(db, report_id, current_user)
    content = json.loads(report.report_content)

    pdf_bytes = _render_report_pdf(content)
    filename = f"medimind_report_{report.id}.pdf"
    return StreamingResponse(
        BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ----------------------------------------------------------------------
# PDF rendering (reportlab; imported lazily so the API works without it)
# ----------------------------------------------------------------------


def _render_report_pdf(content: dict) -> bytes:
    """Render the structured report content into a professional PDF."""
    try:
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_CENTER
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import cm
        from reportlab.platypus import (
            HRFlowable,
            Paragraph,
            SimpleDocTemplate,
            Spacer,
            Table,
            TableStyle,
        )
    except ImportError as exc:  # pragma: no cover
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="PDF generation is unavailable on this server.",
        ) from exc

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4,
        leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.5 * cm, bottomMargin=1.5 * cm,
        title=content.get("report_title", "MediMind Report"),
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle", parent=styles["Title"], fontSize=20, textColor=colors.HexColor("#0f766e")
    )
    heading_style = ParagraphStyle(
        "ReportHeading", parent=styles["Heading2"], fontSize=13,
        textColor=colors.HexColor("#0f766e"), spaceBefore=14, spaceAfter=4,
    )
    body_style = styles["BodyText"]
    small_style = ParagraphStyle(
        "Small", parent=styles["BodyText"], fontSize=8.5, textColor=colors.HexColor("#4b5563")
    )

    story = []

    # Header
    story.append(Paragraph("MediMind", title_style))
    story.append(Paragraph(
        content.get("report_subtitle", "Agentic AI-Based Intelligent Health Assessment"),
        ParagraphStyle("Sub", parent=body_style, alignment=TA_CENTER, fontSize=10,
                       textColor=colors.HexColor("#6b7280")),
    ))
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#0f766e")))
    story.append(Spacer(1, 10))

    patient = content.get("patient", {})
    assessment = content.get("assessment", {})
    prediction = content.get("prediction", {})
    explanation = content.get("explanation") or {}
    doctor_review = content.get("doctor_review") or {}
    monitoring = content.get("monitoring") or []
    alerts = content.get("alerts") or []

    # Patient & metadata table
    model_version = (content.get("model_version") or {}).get("model_name", "-")
    meta_rows = [
        ["Patient", patient.get("name", "-")],
        ["Age", str(patient.get("age") or "-")],
        ["Gender", patient.get("gender") or "-"],
        ["Report ID", str(content.get("report_id", "-"))],
        ["Report generated", content.get("generated_at", "-")[:19].replace("T", " ")],
        ["Model version", model_version],
    ]
    meta_table = Table(meta_rows, colWidths=[4.5 * cm, 11 * cm])
    meta_table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(meta_table)

    # Assessment section
    story.append(Paragraph("Reported Symptoms", heading_style))
    symptoms = assessment.get("extracted_symptoms") or []
    story.append(Paragraph(
        ", ".join(symptoms) if symptoms else "No structured symptoms recorded.",
        body_style,
    ))
    details_rows = [
        ["Description", assessment.get("symptom_text") or "-"],
        ["Duration", assessment.get("duration") or "Not specified"],
        ["Severity", (assessment.get("severity") or "Not specified").title()],
    ]
    details_table = Table(details_rows, colWidths=[4.5 * cm, 11 * cm])
    details_table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(details_table)

    # Prediction section
    story.append(Paragraph("AI Model Assessment (Preliminary)", heading_style))
    confidence = prediction.get("confidence")
    confidence_text = f"{confidence * 100:.1f}%" if confidence is not None else "N/A"
    pred_rows = [
        ["Possible condition", prediction.get("condition") or "-"],
        ["Model confidence", confidence_text],
        ["Model", prediction.get("model_name") or "-"],
    ]
    alternatives = prediction.get("alternatives") or []
    if alternatives:
        alt_text = ", ".join(
            f"{a.get('condition')} ({a.get('probability', 0) * 100:.1f}%)"
            for a in alternatives
        )
        pred_rows.append(["Alternative possibilities", alt_text])
    pred_table = Table(pred_rows, colWidths=[4.5 * cm, 11 * cm])
    pred_table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f0fdfa")),
    ]))
    story.append(pred_table)

    # Explainability section
    if explanation:
        story.append(Paragraph("Why did the system produce this assessment?", heading_style))
        summary = explanation.get("summary")
        if summary:
            story.append(Paragraph(summary, body_style))
        supporting = explanation.get("supporting_evidence") or []
        if supporting:
            rows = [["Symptom term", "Contribution", "TF-IDF value"]]
            for item in supporting[:6]:
                rows.append([
                    str(item.get("feature", "")),
                    f"{item.get('contribution', 0):.4f}",
                    f"{item.get('tfidf_value', 0):.4f}",
                ])
            table = Table(rows, colWidths=[7 * cm, 4 * cm, 4 * cm])
            table.setStyle(TableStyle([
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d1d5db")),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f0fdfa")),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
            ]))
            story.append(table)
        story.append(Paragraph(explanation.get("limitations", ""), small_style))

    # Monitoring observations (patient-entered)
    if monitoring:
        story.append(Paragraph("Recent Monitoring Observations (patient-entered)", heading_style))
        rows = [["Recorded", "Temp \u00b0C", "Heart rate", "Blood pressure", "Glucose mg/dL", "Status"]]
        for m in monitoring[:5]:
            rows.append([
                (m.get("recorded_at") or "")[:16].replace("T", " "),
                str(m.get("temperature_c") or "-"),
                str(m.get("heart_rate") or "-"),
                (
                    f"{m.get('systolic_bp')}/{m.get('diastolic_bp')}"
                    if m.get("systolic_bp") and m.get("diastolic_bp")
                    else "-"
                ),
                str(m.get("blood_glucose") or "-"),
                str(m.get("agent_status") or "OK"),
            ])
        table = Table(rows, colWidths=[3.2 * cm, 1.8 * cm, 2.2 * cm, 2.8 * cm, 2.6 * cm, 2.2 * cm])
        table.setStyle(TableStyle([
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d1d5db")),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f0fdfa")),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
        ]))
        story.append(table)

    # Alerts
    if alerts:
        story.append(Paragraph("Health Alerts", heading_style))
        for a in alerts[:5]:
            story.append(Paragraph(
                f"[{(a.get('created_at') or '')[:16].replace('T', ' ')}] "
                f"({a.get('severity', '')}) {a.get('title', '')} - status: {a.get('status', '')}",
                body_style,
            ))

    # Doctor review
    story.append(Paragraph("Doctor Review", heading_style))
    review_rows = [
        ["Review status", doctor_review.get("review_status") or "PENDING"],
        ["Reviewed by", doctor_review.get("reviewed_by") or "Not yet reviewed"],
    ]
    review_table = Table(review_rows, colWidths=[4.5 * cm, 11 * cm])
    review_table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(review_table)
    for note in doctor_review.get("notes") or []:
        label = "Follow-up recommendation" if note.get("note_type") == "follow_up" else "Clinical review note"
        who = f" - {note.get('doctor_name')}" if note.get("doctor_name") else ""
        story.append(Paragraph(f"{label}{who}:", body_style))
        story.append(Paragraph(note.get("note_text", ""), body_style))

    # Agent trail
    agent_trail = (content.get("agent_trail") or {}).get("pipeline") or []
    if agent_trail:
        story.append(Paragraph("Agent Execution Trail", heading_style))
        story.append(Paragraph(" \u2192 ".join(agent_trail), body_style))

    # Disclaimer
    story.append(Spacer(1, 16))
    story.append(HRFlowable(width="100%", thickness=0.75, color=colors.HexColor("#d1d5db")))
    story.append(Spacer(1, 6))
    story.append(Paragraph("Important medical disclaimer", heading_style))
    story.append(Paragraph(content.get("disclaimer", ""), small_style))

    doc.build(story)
    return buffer.getvalue()
