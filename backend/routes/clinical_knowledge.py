"""
MediMind 9.0 - Global Clinical Knowledge & Evidence-Grounded Decision
Support APIs (spec sections 29/30/35/38/39/41).

    GET  /clinical/diseases                     disease master list (filtered)
    GET  /clinical/diseases/{id}                full knowledge model (§28)
    GET  /clinical/diseases/{id}/symptoms       provenanced symptom links
    GET  /clinical/diseases/{id}/risk-factors   structured risk factors
    GET  /clinical/diseases/{id}/findings       clinical findings
    GET  /clinical/diseases/{id}/tests          investigations (discussion only)
    GET  /clinical/diseases/{id}/complications  known complications
    GET  /clinical/diseases/{id}/red-flags      red-flag associations
    GET  /clinical/diseases/{id}/evidence       guideline/evidence links
    GET  /clinical/diseases/search              multilingual + ICD + fuzzy (§42)
    POST /clinical/recommendations/assess       structured assessment (§30)
    POST /clinical/recommendations/{id}/review  doctor verdict (§35)
    GET  /clinical/population-statistics        WHO layer, labelled (§41)
    POST /admin/clinical-knowledge/who/sync     admin WHO GHO sync (§3)
    GET  /admin/clinical-knowledge              knowledge center (§38)
    POST /admin/clinical-knowledge/documents/{id}/transition  approval flow (§20)

Safety invariants carried through every endpoint:
  * Output is a set of POSSIBLE considerations - never a diagnosis.
  * The LLM is never the source of truth; the structured DB is (§23).
  * Population statistics are never personal risk (§41).
  * New clinical guidance never auto-activates (§20).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database.connection import get_db
from backend.database.tables import (
    ClinicalRedFlag,
    ClinicalReferenceRange,
    ClinicalRule,
    ClinicalSource,
    Disease,
    DiseaseComplication,
    DiseaseCode,
    DiseaseDifferential,
    DiseaseEvidenceLink,
    DiseaseFinding,
    DiseaseGuideline,
    DiseaseRiskFactor,
    DiseaseSpecialtyLink,
    DiseaseSymptom,
    DiseaseTest,
    GuidelineConflict,
    HospitalKnowledgeEntry,
    IngestionDocument,
    PopulationHealthStatistic,
    RecommendationReview,
    SOURCE_STATUS_ACTIVE,
    SOURCE_STATUS_OUTDATED,
    SOURCE_STATUS_REVIEW_REQUIRED,
    User,
)
from backend.services import clinical_recommendation_engine as engine
from backend.services import data_quality
from backend.services import knowledge_ingestion as ingestion
from backend.services import population_health
from backend.services import source_governance
from backend.services import multilingual_labels
from backend.utils import audit
from backend.utils.authentication import require_admin, require_doctor, require_user
from backend.routes.clinical import authorize_patient_access

router = APIRouter(prefix="/clinical", tags=["Clinical Knowledge (9.0)"])
admin_router = APIRouter(prefix="/admin/clinical-knowledge", tags=["Clinical Knowledge / Admin (9.0)"])


# ----------------------------------------------------------------------
# Request models
# ----------------------------------------------------------------------

class AssessRequest(BaseModel):
    """Assessment input (§30). Symptoms may arrive as raw text (any
    supported language - routed through the existing 5.0 NLP path) or as
    canonical symptom names from a prior /symptoms/analyze call."""

    text: str | None = Field(default=None, max_length=2000)
    language: str = Field(default="en", max_length=10)
    # §33: requested language for localized labels (codes/values/units
    # and source attributions are never translated)
    response_language: str | None = Field(default=None, max_length=10)
    canonical_symptoms: list[str] | None = None
    patient_id: int | None = None  # doctor/admin acting for a patient
    patient_age: int | None = Field(default=None, ge=0, le=120)
    patient_sex: str | None = Field(default=None, max_length=20)
    jurisdiction: str | None = Field(default=None, max_length=20)
    report_id: int | None = None  # authorized report context (§30)


class RecommendationReviewRequest(BaseModel):
    verdict: str = Field(pattern="^(AGREE|DISAGREE|MODIFY|ADD_NOTE)$")
    note: str | None = Field(default=None, max_length=2000)


class DocumentTransitionRequest(BaseModel):
    action: str = Field(pattern="^(advance|approve|activate|reject|retire)$")
    note: str | None = Field(default=None, max_length=2000)


# ----------------------------------------------------------------------
# Serialization helpers
# ----------------------------------------------------------------------

def _disease_brief(row: Disease) -> dict:
    return {
        "id": row.id,
        "canonical_name": row.canonical_name,
        "common_name": row.common_name,
        "icd11_code": row.icd11_code,
        "specialty_code": row.specialty_code,
        "category": row.category,
        "status": row.status,
    }


def _source_brief(row: ClinicalSource | None) -> dict | None:
    if row is None:
        return None
    return {
        "source_key": row.source_key,
        "name": row.name,
        "organization": row.organization,
        "authority_tier": row.authority_tier,
        "source_type": row.source_type,
        "jurisdiction": row.jurisdiction,
        "version": row.version,
        "status": row.status,
        "official_url": row.official_url,
    }


def _load_disease(db: Session, disease_id: int) -> Disease:
    row = db.query(Disease).filter(Disease.id == disease_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Disease not found.")
    return row


def _guideline_dict(row: DiseaseGuideline, source: ClinicalSource | None) -> dict:
    return {
        "id": row.id,
        "title": row.title,
        "version": row.version,
        "jurisdiction": row.jurisdiction,
        "publication_date": row.publication_date.date().isoformat() if row.publication_date else None,
        "summary": row.summary,
        "url": row.url,
        "status": row.status,
        "source": _source_brief(source),
    }


# ----------------------------------------------------------------------
# Disease knowledge API (§29) - all authenticated, read-only
# ----------------------------------------------------------------------

@router.get("/diseases")
def list_diseases(
    specialty: str | None = Query(default=None, max_length=30),
    q: str | None = Query(default=None, max_length=120),
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    query = db.query(Disease).filter(Disease.status == "ACTIVE")
    if specialty:
        query = query.filter(Disease.specialty_code == specialty.upper())
    if q:
        term = q.strip().lower()
        query = query.filter(Disease.canonical_name.ilike(f"%{term}%"))
    rows = query.order_by(Disease.canonical_name.asc()).limit(200).all()
    audit.record_audit(
        db, action=audit.ACTION_DISEASE_RETRIEVED, user=user,
        resource_type="disease_list", metadata={"count": len(rows)},
    )
    return {"diseases": [_disease_brief(row) for row in rows], "count": len(rows)}


@router.get("/diseases/search")
def search_diseases(
    q: str = Query(min_length=1, max_length=120),
    language: str | None = Query(default=None, max_length=10),
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    """Multilingual disease search (§42): canonical names, common names,
    11-language aliases, ICD-11 codes and tolerant misspellings."""
    term = q.strip()
    if not term:
        raise HTTPException(status_code=422, detail="Search term is required.")
    term_l = term.lower()

    rows = db.query(Disease).filter(Disease.status == "ACTIVE").limit(500).all()
    results: list[dict] = []

    def score(row: Disease) -> int:
        # Higher = better. Exact matches outrank partials; fuzzy typo
        # tolerance only kicks in for words of length >= 5.
        s = 0
        names = [row.canonical_name.lower(), (row.common_name or "").lower()]
        if term_l in names:
            return 100
        if any(term_l and term_l in n for n in names if n):
            s = max(s, 70)
        aliases = json.loads(row.aliases_json) if row.aliases_json else {}
        for _lang, alias_list in aliases.items():
            for alias in alias_list:
                a = alias.lower()
                if a == term_l:
                    return 90
                if term_l in a or a in term_l:
                    s = max(s, 60)
        codes = db.query(DiseaseCode).filter(DiseaseCode.disease_id == row.id).all()
        for code_row in codes:
            if code_row.code.lower() == term_l:
                return 95
            if term_l in code_row.code.lower():
                s = max(s, 55)
        if s == 0 and len(term_l) >= 5:
            tokens = set(
                f"{row.canonical_name} {row.common_name or ''}".lower().split()
            )
            for alias_list in (json.loads(row.aliases_json) if row.aliases_json else {}).values():
                for alias in alias_list:
                    tokens.update(alias.lower().split())
            for token in tokens:
                if len(token) >= 5 and _levenshtein(term_l, token) <= 2:
                    s = max(s, 40)
                    break
        return s

    for row in rows:
        s = score(row)
        if s > 0:
            results.append({"score": s, **_disease_brief(row)})
    results.sort(key=lambda item: -item["score"])
    results = results[:25]

    audit.record_audit(
        db, action=audit.ACTION_DISEASE_RETRIEVED, user=user,
        resource_type="disease_search", metadata={"term_length": len(term_l), "count": len(results)},
    )
    return {"query": term, "results": results, "note": "Results are knowledge entries, not diagnoses."}


def _levenshtein(a: str, b: str) -> int:
    if abs(len(a) - len(b)) > 3:
        return 99
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


@router.get("/diseases/{disease_id}")
def disease_detail(
    disease_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    """Full knowledge model for one disease (§28) - every relationship
    keeps its source provenance."""
    row = _load_disease(db, disease_id)
    aliases = json.loads(row.aliases_json) if row.aliases_json else {}
    codes = db.query(DiseaseCode).filter(DiseaseCode.disease_id == row.id).all()
    specialty_links = db.query(DiseaseSpecialtyLink).filter(
        DiseaseSpecialtyLink.disease_id == row.id).all()
    source = db.query(ClinicalSource).filter(ClinicalSource.id == row.source_id).first()
    audit.record_audit(
        db, action=audit.ACTION_DISEASE_RETRIEVED, user=user,
        resource_type="disease", resource_id=row.id,
    )
    return {
        **_disease_brief(row),
        "description": row.description,
        "aliases": aliases,
        "codes": [
            {"code_system": c.code_system, "code": c.code, "display_name": c.display_name,
             "language": c.language}
            for c in codes
        ],
        "specialty_links": [
            {"specialty_code": l.specialty_code, "role": l.role} for l in specialty_links
        ],
        "source": _source_brief(source),
        "note": "This is structured reference knowledge - not a diagnosis and not medical advice.",
    }


@router.get("/diseases/{disease_id}/symptoms")
def disease_symptoms(
    disease_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    _load_disease(db, disease_id)
    sources = {s.id: s for s in db.query(ClinicalSource).all()}
    rows = db.query(DiseaseSymptom).filter(DiseaseSymptom.disease_id == disease_id).all()
    return {
        "disease_id": disease_id,
        "symptoms": [
            {
                "symptom": r.symptom_name,
                "relationship_type": r.relationship_type,
                "evidence_level": r.evidence_level,
                "population_context": r.population_context,
                "notes": r.notes,
                "source": _source_brief(sources.get(r.source_id)),
                "source_version": r.source_version,
            }
            for r in rows
        ],
        "note": "Relationship types keep these POSSIBLE associations - symptom ≠ disease.",
    }


@router.get("/diseases/{disease_id}/risk-factors")
def disease_risk_factors(
    disease_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    _load_disease(db, disease_id)
    sources = {s.id: s for s in db.query(ClinicalSource).all()}
    rows = db.query(DiseaseRiskFactor).filter(DiseaseRiskFactor.disease_id == disease_id).all()
    return {
        "disease_id": disease_id,
        "risk_factors": [
            {
                "factor": r.factor,
                "category": r.category,
                "notes": r.notes,
                "source": _source_brief(sources.get(r.source_id)),
                "source_version": r.source_version,
            }
            for r in rows
        ],
    }


@router.get("/diseases/{disease_id}/findings")
def disease_findings(
    disease_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    _load_disease(db, disease_id)
    sources = {s.id: s for s in db.query(ClinicalSource).all()}
    rows = db.query(DiseaseFinding).filter(DiseaseFinding.disease_id == disease_id).all()
    return {
        "disease_id": disease_id,
        "findings": [
            {
                "finding": r.finding,
                "parameter_code": r.parameter_code,
                "source": _source_brief(sources.get(r.source_id)),
                "source_version": r.source_version,
            }
            for r in rows
        ],
    }


@router.get("/diseases/{disease_id}/tests")
def disease_tests(
    disease_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    _load_disease(db, disease_id)
    sources = {s.id: s for s in db.query(ClinicalSource).all()}
    rows = db.query(DiseaseTest).filter(DiseaseTest.disease_id == disease_id).all()
    return {
        "disease_id": disease_id,
        "tests": [
            {
                "test_name": r.test_name,
                "parameter_code": r.parameter_code,
                "purpose": r.purpose,
                "source": _source_brief(sources.get(r.source_id)),
                "source_version": r.source_version,
            }
            for r in rows
        ],
        "note": "Investigations are discussion material for a professional - never an order.",
    }


@router.get("/diseases/{disease_id}/complications")
def disease_complications(
    disease_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    _load_disease(db, disease_id)
    sources = {s.id: s for s in db.query(ClinicalSource).all()}
    rows = db.query(DiseaseComplication).filter(DiseaseComplication.disease_id == disease_id).all()
    return {
        "disease_id": disease_id,
        "complications": [
            {
                "complication": r.complication,
                "source": _source_brief(sources.get(r.source_id)),
                "source_version": r.source_version,
            }
            for r in rows
        ],
    }


@router.get("/diseases/{disease_id}/red-flags")
def disease_red_flags(
    disease_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    _load_disease(db, disease_id)
    disease = db.query(Disease).filter(Disease.id == disease_id).first()
    sources = {s.id: s for s in db.query(ClinicalSource).all()}
    rows = db.query(ClinicalRedFlag).filter(
        ClinicalRedFlag.active.is_(True),
        (ClinicalRedFlag.condition_context.ilike(f"%{disease.canonical_name.split()[0]}%")),
    ).all()
    return {
        "disease_id": disease_id,
        "red_flags": [
            {
                "condition_context": r.condition_context,
                "symptom": r.symptom,
                "finding": r.finding,
                "severity": r.severity,
                "action": r.action,
                "message": r.message,
                "jurisdiction": r.jurisdiction,
                "source": _source_brief(sources.get(r.source_id)),
                "source_version": r.source_version,
            }
            for r in rows
        ],
        "note": "Red flags describe when professional/urgent care is warranted - never self-treatment.",
    }


@router.get("/diseases/{disease_id}/evidence")
def disease_evidence(
    disease_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    _load_disease(db, disease_id)
    sources = {s.id: s for s in db.query(ClinicalSource).all()}
    evidence = db.query(DiseaseEvidenceLink).filter(
        DiseaseEvidenceLink.disease_id == disease_id).all()
    guidelines = db.query(DiseaseGuideline).filter(
        DiseaseGuideline.disease_id == disease_id).all()
    differentials = db.query(DiseaseDifferential).filter(
        DiseaseDifferential.disease_id == disease_id).all()
    disease_names = {d.id: d.canonical_name for d in db.query(Disease).all()}
    return {
        "disease_id": disease_id,
        "evidence_links": [
            {
                "topic": e.topic,
                "note": e.note,
                "source": _source_brief(sources.get(e.source_id)),
            }
            for e in evidence
        ],
        "guidelines": [_guideline_dict(g, sources.get(g.source_id)) for g in guidelines],
        "differentials": [
            {
                "alternative_disease": disease_names.get(d.alternative_disease_id),
                "supporting_features": d.supporting_features,
                "distinguishing_features": d.distinguishing_features,
                "source": _source_brief(sources.get(d.source_id)),
                "source_version": d.source_version,
            }
            for d in differentials
        ],
        "hierarchy_note": "Tier 1 (WHO/national) outranks Tier 4 (academic-hospital education) material.",
    }


# ----------------------------------------------------------------------
# Personalized recommendation API (§30)
# ----------------------------------------------------------------------

def _run_assessment(db: Session, *, payload: AssessRequest, user: User) -> dict:
    # Canonicalize symptoms: raw text goes through the EXISTING 5.0 NLP
    # path (translation -> extraction) so voice and text behave alike (§32).
    canonical = list(payload.canonical_symptoms or [])
    if payload.text and not canonical:
        from nlp.language_service import canonicalize
        from nlp.symptom_extractor import extract_symptoms

        canonical_result = canonicalize(payload.text, payload.language)
        canonical = extract_symptoms(canonical_result.translated_text)

    # Authorized patient context (§30): patient themselves, assigned
    # doctor, or admin - identical rules to the 8.0 clinical data layer.
    patient_age = payload.patient_age
    patient_sex = payload.patient_sex
    report_context = None
    if payload.patient_id is not None:
        _get_patient_or_404(db, payload.patient_id)
        authorize_patient_access(db, payload.patient_id, user)
        from backend.database.tables import PatientProfile

        patient = db.query(User).filter(User.id == payload.patient_id).first()
        if patient is not None:
            profile = db.query(PatientProfile).filter(
                PatientProfile.user_id == payload.patient_id,
                PatientProfile.deleted_at.is_(None),
            ).first()
            date_of_birth = profile.date_of_birth if profile else None
            if patient_age is None and date_of_birth:
                from datetime import date

                today = date.today()
                patient_age = today.year - date_of_birth.year - (
                    (today.month, today.day) < (date_of_birth.month, date_of_birth.day)
                )
            patient_sex = patient_sex or (
                (profile.sex if profile and profile.sex else None) or patient.gender
            )

    if payload.report_id is not None:
        from backend.database.tables import MedicalReport

        report = db.query(MedicalReport).filter(
            MedicalReport.id == payload.report_id, MedicalReport.deleted_at.is_(None)
        ).first()
        if report is None:
            raise HTTPException(status_code=404, detail="Report not found.")
        authorize_patient_access(db, report.user_id, user)
        report_context = {"report_id": report.id, "report_type": report.report_type}
        audit.record_audit(
            db, action=audit.ACTION_EVIDENCE_USED, user=user,
            resource_type="medical_report", resource_id=report.id,
            metadata={"used_as": "assessment_context"},
        )

    result = engine.assess(
        db,
        canonical_symptoms=canonical,
        patient_age=patient_age,
        patient_sex=patient_sex,
        jurisdiction=payload.jurisdiction,
        authorized_context=report_context,
    )

    # Persist + audit (§15/§37). Failures must never break the response.
    if payload.patient_id is not None:
        audit.record_audit(
            db, action=audit.ACTION_PATIENT_CONTEXT_USED, user=user,
            resource_type="patient_context", resource_id=payload.patient_id,
        )
    audit.record_audit(
        db, action=audit.ACTION_RECOMMENDATION_GENERATED, user=user,
        resource_type="clinical_assessment",
        metadata={"symptom_count": len(canonical), "jurisdiction": result["jurisdiction"],
                  "urgent": result["urgent_warning"]},
    )
    engine.persist_recommendation_set(
        db, result, user_id=payload.patient_id or user.id, session_id=None,
    )
    return result


def _get_patient_or_404(db: Session, patient_id: int) -> User:
    patient = db.query(User).filter(User.id == patient_id).first()
    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found.")
    return patient


@router.post("/recommendations/assess")
def assess_recommendations(
    payload: AssessRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    """Evidence-grounded preliminary assessment (§22/§30).

    Text or canonical symptoms in, structured POSSIBLE considerations out -
    with red-flag evaluation, safe recommendation categories, evidence
    provenance and jurisdiction-aware guidance. Never a diagnosis."""
    if not payload.text and not (payload.canonical_symptoms or []):
        raise HTTPException(status_code=422, detail="Provide 'text' or 'canonical_symptoms'.")
    result = _run_assessment(db, payload=payload, user=user)

    # §33: localized explanation when requested - canonical concepts stay
    # canonical; only framing labels are localized.
    if payload.response_language:
        lang = payload.response_language
        result["localized"] = {
            "language": multilingual_labels.normalize_language(lang),
            "possible_consideration_label":
                multilingual_labels.possible_consideration_label(lang),
            "recommendation_labels": {
                rec["recommendation_type"]:
                    multilingual_labels.recommendation_label(
                        rec["recommendation_type"], lang)
                for rec in result["assessment"]["recommendations"]
            },
            "considerations": [
                multilingual_labels.localize_consideration(c, lang)
                for c in result["assessment"]["possible_considerations"]
            ],
        }
    return result


# ----------------------------------------------------------------------
# Doctor review of generated recommendations (§35)
# ----------------------------------------------------------------------

@router.post("/recommendations/{recommendation_id}/review")
def review_recommendation(
    recommendation_id: int,
    payload: RecommendationReviewRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_doctor),
):
    from backend.database.tables import ClinicalRecommendation

    rec = db.query(ClinicalRecommendation).filter(
        ClinicalRecommendation.id == recommendation_id).first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Recommendation not found.")

    # Doctors review only their own patients' recommendations; admins any.
    if rec.user_id is not None and not user.is_admin:
        authorize_patient_access(db, rec.user_id, user)

    row = RecommendationReview(
        recommendation_id=rec.id,
        doctor_id=user.id,
        patient_id=rec.user_id,
        verdict=payload.verdict,
        note=payload.note,
    )
    db.add(row)
    db.commit()
    audit.record_audit(
        db, action=audit.ACTION_DOCTOR_REVIEWED, user=user,
        resource_type="clinical_recommendation", resource_id=rec.id,
        metadata={"verdict": payload.verdict, "note_present": bool(payload.note)},
    )
    return {
        "review_id": row.id,
        "recommendation_id": rec.id,
        "verdict": row.verdict,
        "note": "Doctor review records oversight - it NEVER triggers automatic model retraining (§36).",
    }


@router.get("/recommendations/{recommendation_id}")
def recommendation_detail(
    recommendation_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    """A recommendation is visible to its patient, an assigned doctor, or
    an admin - the same authorization as the rest of the clinical layer."""
    from backend.database.tables import ClinicalRecommendation, RecommendationEvidence

    rec = db.query(ClinicalRecommendation).filter(
        ClinicalRecommendation.id == recommendation_id).first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Recommendation not found.")
    if rec.user_id is not None:
        authorize_patient_access(db, rec.user_id, user)
    evidence = db.query(RecommendationEvidence).filter(
        RecommendationEvidence.recommendation_id == rec.id).all()
    reviews = db.query(RecommendationReview).filter(
        RecommendationReview.recommendation_id == rec.id).all()
    return {
        "id": rec.id,
        "user_id": rec.user_id,
        "recommendation_type": rec.recommendation_type,
        "title": rec.title,
        "reason": rec.reason,
        "severity": rec.severity,
        "jurisdiction": rec.jurisdiction,
        "confidence": rec.confidence,
        "limitations": rec.limitations,
        "payload_json": rec.payload_json,
        "created_at": rec.created_at.isoformat() if rec.created_at else None,
        "evidence": [
            {
                "evidence_type": e.evidence_type,
                "ref_key": e.ref_key,
                "ref_id": e.ref_id,
                "reason": e.reason,
                "relevance": e.relevance,
            }
            for e in evidence
        ],
        "reviews": [
            {"verdict": r.verdict, "note": r.note,
             "doctor_id": r.doctor_id,
             "created_at": r.created_at.isoformat() if r.created_at else None}
            for r in reviews
        ],
    }


# ----------------------------------------------------------------------
# WHO population statistics (§3/§41)
# ----------------------------------------------------------------------

@router.get("/population-statistics")
def population_statistics(
    indicator: str | None = Query(default=None, max_length=60),
    country: str | None = Query(default=None, max_length=80),
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    data = population_health.list_population_statistics(
        db, indicator_code=indicator, country=country)
    audit.record_audit(
        db, action=audit.ACTION_POPULATION_STATS_VIEWED, user=user,
        resource_type="population_statistics", metadata={"count": len(data["statistics"])},
    )
    return data


@admin_router.post("/who/sync")
def admin_who_sync(
    country: str = Query(default="IND", max_length=80),
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Fetch/refresh WHO GHO indicators into the population-health layer.
    Offline-safe: returns a network_error status, never fabricated data."""
    result = population_health.sync_who_statistics(db, country=country)
    audit.record_audit(
        db, action=audit.ACTION_ADMIN_ACTION, user=admin,
        resource_type="who_sync", metadata=result,
    )
    return result


# ----------------------------------------------------------------------
# Admin clinical-knowledge center (§38/§39)
# ----------------------------------------------------------------------

@admin_router.get("")
def knowledge_center(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """One dashboard: sources, diseases, guidelines, rules, ranges,
    conflicts, pending reviews, outdated sources and knowledge quality."""
    sources = db.query(ClinicalSource).order_by(
        ClinicalSource.authority_tier.asc(), ClinicalSource.name.asc()).all()
    diseases = db.query(Disease).order_by(Disease.canonical_name.asc()).limit(200).all()
    rules = db.query(ClinicalRule).filter(ClinicalRule.status == "ACTIVE").limit(100).all()
    ranges = db.query(ClinicalReferenceRange).limit(100).all()
    conflicts = db.query(GuidelineConflict).filter(GuidelineConflict.active.is_(True)).all()
    pending = ingestion.pending_reviews(db)
    outdated = [s for s in sources if s.status in (SOURCE_STATUS_OUTDATED,
                                                   SOURCE_STATUS_REVIEW_REQUIRED)]
    quality = data_quality.run_data_quality_checks(db)
    return {
        "sources": [
            {
                "id": s.id,
                "source_key": s.source_key,
                "name": s.name,
                "organization": s.organization,
                "country": s.country,
                "source_type": s.source_type,
                "authority_tier": s.authority_tier,
                "specialty": s.specialty,
                "jurisdiction": s.jurisdiction,
                "version": s.version,
                "status": s.status,
                "last_verified": s.last_verified.isoformat() if s.last_verified else None,
                "last_checked": s.last_checked.isoformat() if s.last_checked else None,
                "quality": {
                    "source_quality": s.source_quality,
                    "evidence_completeness": s.evidence_completeness,
                    "freshness": s.freshness,
                    "applicability": s.applicability,
                    "verification_status": s.verification_status,
                },
            }
            for s in sources
        ],
        "diseases": [_disease_brief(d) for d in diseases],
        "clinical_rules": [
            {
                "id": r.id, "specialty_code": r.specialty_code, "rule_code": r.rule_code,
                "version": r.version, "status": r.status,
            }
            for r in rules
        ],
        "reference_ranges": [
            {
                "id": r.id, "parameter_id": r.parameter_id, "population": r.population,
                "age_min": r.age_min, "age_max": r.age_max, "sex": r.sex,
                "unit": r.unit, "low": r.low, "high": r.high,
                "jurisdiction": r.jurisdiction,
                "source_version": r.source_version,
            }
            for r in ranges
        ],
        "conflicts": [
            {
                "id": c.id, "topic": c.topic, "difference": c.difference,
                "jurisdiction": c.jurisdiction, "resolution_status": c.resolution_status,
                "source_a": _source_brief(
                    db.query(ClinicalSource).filter(ClinicalSource.id == c.source_a_id).first()),
                "source_b": _source_brief(
                    db.query(ClinicalSource).filter(ClinicalSource.id == c.source_b_id).first()),
            }
            for c in conflicts
        ],
        "pending_reviews": pending,
        "outdated_sources": [
            {"id": s.id, "name": s.name, "status": s.status, "tier": s.authority_tier}
            for s in outdated
        ],
        "data_quality": quality,
        "note": "Admins approve/retire/version - they never silently edit source documents (§20/§38).",
    }


@admin_router.get("/sources")
def admin_sources(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Source dashboard (§39) grouped by tier with governance state."""
    sources = db.query(ClinicalSource).order_by(
        ClinicalSource.authority_tier.asc(), ClinicalSource.priority.asc()).all()
    grouped: dict[int, list] = {}
    for s in sources:
        grouped.setdefault(s.authority_tier, []).append({
            "source_key": s.source_key,
            "name": s.name,
            "country": s.country,
            "source_type": s.source_type,
            "specialty": s.specialty,
            "version": s.version,
            "status": s.status,
            "last_verified": s.last_verified.isoformat() if s.last_verified else None,
        })
    return {
        "tiers": [
            {"tier": tier, "label": label, "sources": grouped.get(tier, [])}
            for tier, label in (
                (1, "Official / National / International Guidelines"),
                (2, "Specialty Professional Organizations"),
                (3, "Peer-reviewed Evidence"),
                (4, "Academic / Tertiary Medical Centers (education-only)"),
            )
        ],
        "total": len(sources),
    }


@admin_router.post("/sources/{source_id}/verify")
def admin_verify_source(
    source_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Mark a source verified now (recomputes freshness/quality)."""
    source = db.query(ClinicalSource).filter(ClinicalSource.id == source_id).first()
    if source is None:
        raise HTTPException(status_code=404, detail="Source not found.")
    source.last_verified = source.last_checked = datetime.now(timezone.utc)
    source.status = SOURCE_STATUS_ACTIVE
    from backend.services.source_governance import compute_quality_components

    components = compute_quality_components({
        "authority_tier": source.authority_tier,
        "status": source.status,
        "publication_date": source.publication_date,
        "last_verified": source.last_verified,
        "jurisdiction": source.jurisdiction,
        "specialty": source.specialty,
    })
    source.source_quality = components["source_quality"]
    source.evidence_completeness = components["evidence_completeness"]
    source.freshness = components["freshness"]
    source.applicability = components["applicability"]
    source.verification_status = components["verification_status"]
    db.commit()
    audit.record_audit(
        db, action=audit.ACTION_KNOWLEDGE_SOURCE_UPDATED, user=admin,
        resource_type="clinical_source", resource_id=source.id,
        metadata={"action": "verify"},
    )
    return {"status": "ok", "source_key": source.source_key, "quality": components}


@admin_router.post("/documents/{document_id}/transition")
def admin_document_transition(
    document_id: int,
    payload: DocumentTransitionRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Approval-flow transitions (§20): NEW -> QUALITY_CHECK ->
    REVIEW_REQUIRED -> APPROVED -> ACTIVE. approve/activate register a
    SourceVersion so history is never lost (§18)."""
    result = ingestion.transition_document(
        db, document_id, action=payload.action, reviewer_id=admin.id, note=payload.note)
    if result.get("status") == "not_found":
        raise HTTPException(status_code=404, detail="Document not found.")
    if result.get("status") in ("invalid_transition", "unknown_action"):
        raise HTTPException(status_code=409, detail=result)
    audit.record_audit(
        db, action=audit.ACTION_KNOWLEDGE_SOURCE_UPDATED, user=admin,
        resource_type="ingestion_document", resource_id=document_id,
        metadata={"action": payload.action, "new_status": result.get("new_status")},
    )
    return result


@admin_router.get("/hospital-registry")
def admin_hospital_registry(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Leading Medical Center Knowledge Registry (§40) - explicitly
    supplementary, never claimed to be 'all hospitals'."""
    rows = db.query(HospitalKnowledgeEntry).order_by(
        HospitalKnowledgeEntry.institution.asc()).limit(200).all()
    return {
        "label": "Leading Medical Center Knowledge Registry",
        "note": "Hospital material is supplementary education/terminology - "
                "never automatically equivalent to a formal guideline.",
        "entries": [
            {
                "id": r.id,
                "institution": r.institution,
                "specialty": r.specialty,
                "resource_type": r.resource_type,
                "title": r.title,
                "url": r.url,
                "publication_date": r.publication_date.date().isoformat() if r.publication_date else None,
                "license_note": r.license_note,
                "verification_date": r.verification_date.isoformat() if r.verification_date else None,
                "active": r.active,
            }
            for r in rows
        ],
    }


@admin_router.get("/conflicts")
def admin_conflicts(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    rows = db.query(GuidelineConflict).order_by(GuidelineConflict.topic.asc()).all()
    return {
        "conflicts": [
            {
                "id": c.id, "topic": c.topic, "difference": c.difference,
                "jurisdiction": c.jurisdiction, "resolution_status": c.resolution_status,
                "resolution_note": c.resolution_note, "active": c.active,
            }
            for c in rows
        ],
        "note": "Conflicting guidance is displayed, never silently merged (§16).",
    }


@admin_router.get("/quality-audit")
def admin_quality_audit(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """MediMind 9.4: provenance/quality audit of the clinical knowledge base.

    Read-only. Returns counts and the affected rows, never a composite score.
    """
    from backend.services import clinical_knowledge_audit

    report = clinical_knowledge_audit.run(db, admin=admin)
    audit.record_audit(
        db, action=audit.ACTION_ADMIN_ACTION, user=admin,
        resource_type="clinical_knowledge_audit",
        metadata={
            "high": report["high_severity_count"],
            "medium": report["medium_severity_count"],
            "low": report["low_severity_count"],
        },
    )
    return report


@admin_router.post("/maintenance/refresh")
def admin_maintenance_refresh(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Run freshness pass + data-quality knowledge checks (§18/§27)."""
    freshness = source_governance.check_source_freshness(db)
    quality = data_quality.run_data_quality_checks(db)
    audit.record_audit(
        db, action=audit.ACTION_ADMIN_ACTION, user=admin,
        resource_type="knowledge_maintenance",
        metadata={"outdated": freshness.get("outdated", 0)},
    )
    return {"freshness": freshness, "data_quality": quality}
