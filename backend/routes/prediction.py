"""
MediMind backend - prediction routes.

    POST /prediction/predict  - full multi-agent assessment
    GET  /prediction/history  - the user's recent predictions
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from agents.graph import AgentGraph
from agents.state import AssessmentState
from ml.explain import explain_prediction
from backend.database.connection import get_db
from backend.database.tables import Prediction, SymptomRecord, User
from backend.models.prediction import AssessmentResponse, AlternativeCondition, PredictionRequest
from backend.utils.authentication import get_optional_user, require_user

router = APIRouter(prefix="/prediction", tags=["Prediction"])

# The ML model is loaded once and shared across requests
_assessment_graph: AgentGraph | None = None


def get_assessment_graph() -> AgentGraph:
    """Lazily build the full agent graph (loads the trained model)."""
    global _assessment_graph
    if _assessment_graph is None:
        _assessment_graph = AgentGraph(load_model=True)
    return _assessment_graph


@router.post("/predict", response_model=AssessmentResponse)
def predict(
    payload: PredictionRequest,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_optional_user),
):
    """Run the complete assessment workflow (agents + ML + guidance).

    Authenticated users automatically get the assessment stored in their
    history; anonymous callers (demo mode) get results without persistence.
    """
    graph = get_assessment_graph()

    # MediMind 5.0: canonicalize non-English text into the English phrasing
    # the agent pipeline understands, so a Kannada voice description and the
    # typed English equivalent reach the SAME ML model and produce the SAME
    # assessment. The original text is what gets persisted/displayed.
    from nlp.language_service import canonicalize

    canonical = canonicalize(payload.text, payload.language)

    # Build the workflow state from the request payload
    state = AssessmentState(
        user_message=canonical.translated_text,
        intent="auto",
        patient_age=payload.age,
        patient_gender=payload.gender,
    )
    state.selected_symptoms = list(payload.symptoms or [])
    state.selected_severity = payload.severity
    if payload.duration:
        state.duration = payload.duration  # structured form value wins

    graph.run(state)

    # Feature-based explanation from the real model (None when no
    # prediction could be made - never invented).
    explanation = None
    if state.model_input and state.predicted_condition and graph.diagnosis_agent is not None:
        try:
            explanation = explain_prediction(
                graph.diagnosis_agent.model,
                graph.diagnosis_agent.label_encoder,
                state.model_input,
            )
        except Exception:  # noqa: BLE001 - explanation must never break prediction
            explanation = None

    # ------------------------------------------------------------------
    # MediMind 12.0: the single patient-facing assessment gate
    # ------------------------------------------------------------------
    # The ML output above is an internal statistical match. Whether ANY
    # condition may be named to the patient is decided only here, by the
    # central gate over structured evidence. Legacy callers still receive
    # `predicted_condition` for the clinical record, but it is explicitly
    # marked as not patient-facing and is never rendered as the result.
    patient_assessment = _patient_assessment(
        db, payload, state, getattr(state, "selected_severity", None))
    assessment_status = (patient_assessment or {}).get("status")
    patient_message = (patient_assessment or {}).get("patient_message")
    leading_consideration = (patient_assessment or {}).get("condition")

    # ------------------------------------------------------------------
    # MediMind 6.0: document + symptom fusion (EXPLICIT consent required)
    # ------------------------------------------------------------------
    # The ML model input is NEVER modified with document values (it is a
    # symptom-vocabulary model). With the user's explicit YES, values from
    # their latest uploaded specialty report (cardiac or diabetes, 8.5) are
    # returned as clearly labelled document-sourced CONTEXT alongside the
    # assessment.
    report_available = False
    report_context = None
    # 9.0 §24: linked disease knowledge (assigned below; also used by the
    # early-return path so it is ALWAYS defined before any response)
    disease_link = None
    if current_user is not None:
        from backend.database.tables import MedicalReport
        from specialty_analyzers import IMPLEMENTED_SPECIALTIES

        report_query = db.query(MedicalReport).filter(
            MedicalReport.user_id == current_user.id,
            MedicalReport.report_type.in_(IMPLEMENTED_SPECIALTIES),
            MedicalReport.analysis_json.isnot(None),
        )
        if payload.medical_report_id:
            report_query = report_query.filter(MedicalReport.id == payload.medical_report_id)
        latest_report = report_query.order_by(MedicalReport.uploaded_at.desc()).first()
        report_available = latest_report is not None

        if payload.use_medical_report and latest_report is not None:
            from backend.utils import audit as audit_utils

            try:
                extracted = json.loads(latest_report.extracted_data or "{}")
                analysis = json.loads(latest_report.analysis_json or "{}")
            except (TypeError, ValueError):
                extracted, analysis = {}, {}
            rows = [
                {
                    "label": row.get("label", row.get("parameter")),
                    "value": row.get("display_value"),
                    "unit": row.get("unit"),
                }
                for row in (extracted.get("parameters") or [])[:6]
            ]
            if latest_report.report_type == "CARDIAC":
                context_label = "Values from your uploaded cardiac report (document-sourced)"
                fusion_note = (
                    "Context included at your request: values from your uploaded "
                    "cardiac report are shown alongside this assessment. Discuss the "
                    "combination with a qualified healthcare professional."
                )
            else:
                context_label = "Values from your uploaded diabetes report (document-sourced)"
                fusion_note = (
                    "Context included at your request: values from your uploaded "
                    "diabetes report are shown alongside this assessment. Discuss the "
                    "combination with a qualified healthcare professional."
                )
            report_context = {
                "report_id": latest_report.id,
                "report_date": (
                    (latest_report.report_date or latest_report.uploaded_at).isoformat()
                    if (latest_report.report_date or latest_report.uploaded_at) else None
                ),
                "label": context_label,
                "parameters": rows,
                "overall_flag": analysis.get("overall_flag"),
                "note": (
                    "These values come from the document you uploaded and were not "
                    "entered for this assessment. They are shown as context only - "
                    "they did not change the AI model's input."
                ),
            }
            if state.predicted_condition:
                state.recommendations.append(fusion_note)
            audit_utils.record_audit(
                db,
                action=audit_utils.ACTION_MEDICAL_REPORT_FUSION,
                user=current_user,
                resource_type="medical_report",
                resource_id=latest_report.id,
                metadata={"consent": "explicit", "report_type": latest_report.report_type},
            )

    if not state.extracted_symptoms or not state.predicted_condition:
        # Nothing meaningful to persist or display as an assessment
        return AssessmentResponse(
            extracted_symptoms=state.extracted_symptoms,
            negated_symptoms=state.negated_symptoms,
            duration=state.duration,
            severity=state.severity,
            precautions=[],
            recommendations=[
                "Describe your symptoms with more specific medical terms "
                "and try again."
            ],
            emergency_warning=state.emergency_warning,
            clarifications=state.clarifications,
            errors=state.errors,
            executed_agents=state.executed_agents,
            medical_report_context=report_context,
            medical_report_available=report_available,
            disease_knowledge_link=disease_link,
            assessment_status=assessment_status,
            patient_message=patient_message,
            leading_consideration=leading_consideration,
            patient_assessment=patient_assessment,
            model_output_is_patient_facing=False,
            model_top_match=(
                {
                    "condition": state.predicted_condition,
                    "confidence": state.confidence,
                    "used_for_patient_assessment": False,
                    "note": (
                        "Internal model output retained for the clinical record "
                        "and evaluation. It is not the patient-facing result."
                    ),
                }
                if state.predicted_condition else None
            ),
        )

    # ------------------------------------------------------------------
    # Persist the assessment for the logged-in user
    # ------------------------------------------------------------------
    symptom_record_id = None
    prediction_id = None
    created_at = None

    if current_user is not None:
        record = SymptomRecord(
            user_id=current_user.id,
            symptom_text=payload.text or state.model_input,
            extracted_symptoms=json.dumps(state.extracted_symptoms),
            duration=state.duration,
            severity=state.severity,
        )
        db.add(record)
        db.flush()  # assign record.id before referencing it

        prediction = Prediction(
            user_id=current_user.id,
            symptom_record_id=record.id,
            predicted_condition=state.predicted_condition,
            confidence=state.confidence,
            alternatives=json.dumps(state.alternative_conditions),
            model_name=state.model_name or "unknown",
            model_version_id=_active_model_version_id(db, state.model_name),
        )
        db.add(prediction)
        db.commit()
        db.refresh(prediction)

        # 8.0 §20/§21: prediction evidence + consent-preserving context
        try:
            _persist_prediction_evidence(db, prediction, state, report_context)
        except Exception:
            db.rollback()  # evidence layer must never break the assessment

        # 8.0 §6: longitudinal symptom occurrences (runtime write path)
        try:
            with db.begin_nested():
                _persist_symptom_occurrences(db, record, prediction.id)
                db.commit()
        except Exception:
            pass  # occurrence layer is best-effort

        symptom_record_id = record.id
        prediction_id = prediction.id
        created_at = prediction.created_at

    # 9.0 §24: link the ML prediction to provenanced disease knowledge.
    # The prediction stays the source of truth for its own output; this
    # adds read-only educational context and NEVER re-scores the model.
    try:
        from backend.services.clinical_recommendation_engine import disease_knowledge_link

        disease_link = disease_knowledge_link(
            db,
            predicted_condition=state.predicted_condition,
            confidence=state.confidence,
        )
    except Exception:
        disease_link = None  # knowledge linkage must never break predictions

    return AssessmentResponse(
        extracted_symptoms=state.extracted_symptoms,
        negated_symptoms=state.negated_symptoms,
        duration=state.duration,
        severity=state.severity,
        predicted_condition=state.predicted_condition,
        confidence=state.confidence,
        alternatives=[AlternativeCondition(**a) for a in state.alternative_conditions],
        model_name=state.model_name,
        precautions=state.precautions,
        recommendations=state.recommendations,
        emergency_warning=state.emergency_warning,
        clarifications=state.clarifications,
        errors=state.errors,
        executed_agents=state.executed_agents,
        symptom_record_id=symptom_record_id,
        prediction_id=prediction_id,
        created_at=created_at,
        explanation=explanation,
        medical_report_context=report_context,
        medical_report_available=report_available,
        disease_knowledge_link=disease_link,
        assessment_status=assessment_status,
        patient_message=patient_message,
        leading_consideration=leading_consideration,
        patient_assessment=patient_assessment,
        model_output_is_patient_facing=False,
        model_top_match=(
            {
                "condition": state.predicted_condition,
                "confidence": state.confidence,
                "used_for_patient_assessment": False,
                "note": (
                    "Internal model output retained for the clinical record "
                    "and evaluation. It is not the patient-facing result."
                ),
            }
            if state.predicted_condition else None
        ),
    )


def _patient_assessment(db: Session, payload: PredictionRequest, state,
                        severity: str | None) -> dict | None:
    """Run the 12.0 gate over the same inputs the agent pipeline used.

    A failure here must never surface the ML output as a result: if the gate
    cannot run, no patient-facing assessment is produced (which the UI shows
    as insufficient information, not as a condition).
    """
    try:
        from backend.services import assessment_gate, clinical_intelligence

        clinical = clinical_intelligence.assess(
            db,
            text=payload.text,
            language=payload.language,
            canonical_symptoms=state.extracted_symptoms,
            age=payload.age,
            sex=payload.gender,
            duration=state.duration,
            severity=state.severity or severity,
        )
        return assessment_gate.evaluate(clinical, final=True)
    except Exception:
        return None


def _persist_symptom_occurrences(db: Session, record, prediction_id: int | None) -> None:
    """8.0 §6: one occurrence row per recognized symptom, preserving the
    original phrasing; assessment linkage enables longitudinal queries."""
    import json as _json

    from backend.database.tables import SymptomOccurrence

    try:
        canonical = _json.loads(record.extracted_symptoms or "[]")
    except (TypeError, ValueError):
        canonical = []
    existing = {
        o.canonical_symptom
        for o in db.query(SymptomOccurrence)
        .filter(SymptomOccurrence.symptom_record_id == record.id)
        .all()
    }
    for symptom in canonical:
        name = str(symptom)[:120]
        if name in existing:
            continue
        db.add(SymptomOccurrence(
            patient_id=record.user_id,
            canonical_symptom=name,
            original_text=(record.symptom_text or "")[:500],
            language="en",
            duration=record.duration,
            severity=record.severity,
            negated=False,
            source="PATIENT_ENTERED",
            assessment_id=prediction_id,
            symptom_record_id=record.id,
        ))
    db.flush()


def _active_model_version_id(db: Session, model_name: str | None) -> int | None:
    """Resolve the ACTIVE model_versions row (8.0 §19); None is honest."""
    from backend.database.tables import ModelVersion

    row = db.query(ModelVersion).filter(ModelVersion.status == "ACTIVE").first()
    if row is not None:
        return row.id
    if model_name:
        row = (
            db.query(ModelVersion)
            .filter(ModelVersion.algorithm == model_name)
            .order_by(ModelVersion.created_at.desc())
            .first()
        )
        if row is not None:
            return row.id
    return None


def _persist_prediction_evidence(db, prediction, state, report_context: dict | None) -> None:
    """Store evidence rows (§20) + consent context (§21)."""
    from backend.database.tables import PredictionContext, PredictionEvidence

    for index, alternative in enumerate(getattr(state, "alternative_conditions", []) or []):
        db.add(PredictionEvidence(
            prediction_id=prediction.id,
            source_type="ML_ALTERNATIVE",
            source_id=None,
            reason=str(alternative.get("condition") or alternative) if isinstance(alternative, dict) else str(alternative),
            relevance=(alternative.get("confidence") if isinstance(alternative, dict) else None),
        ))
    if report_context and report_context.get("report_id"):
        db.add(PredictionContext(
            prediction_id=prediction.id,
            report_id=report_context["report_id"],
            use_medical_report=True,  # reached only when the 6.0 consent flag was set
            context_snapshot_json=json.dumps(
                {k: v for k, v in report_context.items() if k != "parameters"}, default=str
            ),
        ))
        db.add(PredictionEvidence(
            prediction_id=prediction.id,
            source_type="MEDICAL_REPORT",
            source_id=report_context["report_id"],
            reason="Report context shown with explicit patient consent (not model input)",
            relevance=None,
        ))
    db.commit()


@router.get("/history")
def history(
    skip: int = 0,
    limit: int = 10,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    """Return the user's recent predictions (newest first)."""
    query = (
        db.query(Prediction)
        .filter(Prediction.user_id == current_user.id)
        .order_by(Prediction.created_at.desc())
    )
    total = query.count()
    rows = query.offset(skip).limit(min(limit, 50)).all()

    return {
        "total": total,
        "predictions": [
            {
                "id": p.id,
                "predicted_condition": p.predicted_condition,
                "confidence": p.confidence,
                "model_name": p.model_name,
                "symptoms": json.loads(p.symptom_record.extracted_symptoms or "[]"),
                "symptom_text": p.symptom_record.symptom_text,
                "created_at": p.created_at,
            }
            for p in rows
        ],
    }
