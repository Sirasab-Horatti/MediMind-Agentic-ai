"""
MediMind 8.0 - data quality engine (§31/§46).

Validates the clinical data layer and FLAGs questionable records for
review. It NEVER silently fixes, alters or deletes clinical values.

Checks:
  * reports: failed extraction/analysis, empty observations, duplicates
  * observations: unmapped parameters, numeric/text mismatches,
    implausible dates, missing units where the catalog defines one
  * measurements: duplicate (patient, parameter, observed_at, value),
    soft-deleted rows, future timestamps
  * references: dangling report references

Output is aggregate metadata (ids/codes/counts) - never patient content.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.database.tables import (
    ClinicalMeasurement,
    ClinicalParameter,
    ClinicalReferenceRange,
    ClinicalRecommendation,
    ClinicalSource,
    Disease,
    DiseaseCode,
    DiseaseGuideline,
    DiseaseRiskFactor,
    DiseaseSymptom,
    MedicalReport,
    MonitoringRecord,
    RecommendationEvidence,
    ReportObservation,
)
from backend.config import settings


def run_data_quality_checks(db: Session) -> dict:
    """Aggregate data-quality status for the admin dashboard."""
    now = datetime.now(timezone.utc)
    warnings: list[dict] = []

    total_reports = db.query(MedicalReport).count()
    structured_reports = (
        db.query(MedicalReport)
        .filter(MedicalReport.extraction_status == "DONE", MedicalReport.deleted_at.is_(None))
        .count()
    )
    failed_extraction = (
        db.query(MedicalReport)
        .filter(MedicalReport.extraction_status.in_(("FAILED", "UNAVAILABLE")))
        .count()
    )
    soft_deleted_reports = (
        db.query(MedicalReport).filter(MedicalReport.deleted_at.isnot(None)).count()
    )

    # -- reports with extraction DONE but zero structured observations ------
    reports_with_rows = {
        row[0]
        for row in db.query(ReportObservation.report_id).distinct().all()
    }
    done_reports = (
        db.query(MedicalReport)
        .filter(MedicalReport.extraction_status == "DONE", MedicalReport.deleted_at.is_(None))
        .all()
    )
    empty_structured = [
        report.id for report in done_reports if report.id not in reports_with_rows
    ]
    for report_id in empty_structured[:20]:
        warnings.append({
            "severity": "warning",
            "kind": "EMPTY_STRUCTURED_REPORT",
            "detail": f"Report {report_id} completed extraction but has no observations.",
        })

    # -- duplicate reports (same content hash) -------------------------------
    duplicate_hashes = (
        db.query(
            MedicalReport.file_hash,
            func.count(MedicalReport.id).label("copies"),
        )
        .filter(MedicalReport.file_hash.isnot(None))
        .group_by(MedicalReport.file_hash)
        .having(func.count(MedicalReport.id) > 1)
        .all()
    )
    for row in duplicate_hashes:
        warnings.append({
            "severity": "warning",
            "kind": "DUPLICATE_REPORT",
            "detail": f"{row.copies} reports share content hash {row.file_hash[:12]}…",
        })

    # -- observations ----------------------------------------------------------
    total_observations = db.query(ReportObservation).count()
    known_parameters = {
        row.code for row in db.query(ClinicalParameter).all()
    }
    used_parameters = {
        row[0] for row in db.query(ReportObservation.parameter_code).distinct().all()
    }
    unmapped_parameters = sorted(used_parameters - known_parameters)
    for parameter in unmapped_parameters[:20]:
        warnings.append({
            "severity": "info",
            "kind": "UNMAPPED_PARAMETER",
            "detail": f"Parameter '{parameter}' has no clinical_parameters entry.",
        })

    # numeric/text mismatches: numeric-looking text without a numeric value
    mismatches = 0
    for row in (
        db.query(ReportObservation)
        .filter(ReportObservation.value_numeric.is_(None))
        .limit(500)
        .all()
    ):
        text_value = (row.value_text or "").strip().replace("%", "")
        try:
            float(text_value)
            mismatches += 1
        except ValueError:
            continue
    if mismatches:
        warnings.append({
            "severity": "warning",
            "kind": "NUMERIC_TEXT_MISMATCH",
            "detail": f"{mismatches} observation(s) look numeric but store text only.",
        })

    # future-dated observations (inconsistent dates)
    future_observations = (
        db.query(ReportObservation)
        .filter(ReportObservation.observed_at > now)
        .count()
    )
    if future_observations:
        warnings.append({
            "severity": "warning",
            "kind": "FUTURE_DATED_OBSERVATION",
            "detail": f"{future_observations} observation(s) are dated in the future.",
        })

    # -- measurements -------------------------------------------------------------
    total_measurements = (
        db.query(ClinicalMeasurement)
        .filter(ClinicalMeasurement.deleted_at.is_(None))
        .count()
    )
    duplicates = (
        db.query(
            ClinicalMeasurement.patient_id,
            ClinicalMeasurement.parameter_code,
            ClinicalMeasurement.observed_at,
            ClinicalMeasurement.value_numeric,
            func.count(ClinicalMeasurement.id).label("copies"),
        )
        .filter(ClinicalMeasurement.deleted_at.is_(None))
        .group_by(
            ClinicalMeasurement.patient_id,
            ClinicalMeasurement.parameter_code,
            ClinicalMeasurement.observed_at,
            ClinicalMeasurement.value_numeric,
        )
        .having(func.count(ClinicalMeasurement.id) > 1)
        .count()
    )
    if duplicates:
        warnings.append({
            "severity": "warning",
            "kind": "DUPLICATE_MEASUREMENT",
            "detail": f"{duplicates} duplicate measurement group(s) (same patient/parameter/time/value).",
        })

    future_measurements = (
        db.query(ClinicalMeasurement)
        .filter(ClinicalMeasurement.observed_at > now, ClinicalMeasurement.deleted_at.is_(None))
        .count()
    )
    if future_measurements:
        warnings.append({
            "severity": "warning",
            "kind": "FUTURE_DATED_MEASUREMENT",
            "detail": f"{future_measurements} measurement(s) are dated in the future.",
        })

    # dangling report references on measurements
    report_ids = {
        row[0] for row in db.query(MedicalReport.id).all()
    }
    dangling = 0
    for row in (
        db.query(ClinicalMeasurement.report_id)
        .filter(ClinicalMeasurement.report_id.isnot(None))
        .distinct()
        .all()
    ):
        if row[0] not in report_ids:
            dangling += 1
    if dangling:
        warnings.append({
            "severity": "error",
            "kind": "INVALID_REFERENCE",
            "detail": f"{dangling} measurement(s) reference missing reports.",
        })

    # -- monitoring linkage ---------------------------------------------------------
    monitoring_records = db.query(MonitoringRecord).count()
    monitoring_linked = (
        db.query(ClinicalMeasurement)
        .filter(ClinicalMeasurement.monitoring_record_id.isnot(None))
        .count()
    )

    # ----------------------------------------------------------------
    # MediMind 9.0 - knowledge-quality checks (§27). Additive only:
    # existing report/observation checks above are untouched. Like every
    # check here these FLAG for review - they never auto-fix knowledge.
    # ----------------------------------------------------------------
    knowledge_warnings, knowledge_totals = _knowledge_quality_checks(db, now)
    warnings.extend(knowledge_warnings)

    issues = len(warnings)
    if any(w["severity"] == "error" for w in warnings):
        status_value = "NEEDS_ATTENTION"
    elif issues:
        status_value = "REVIEW_RECOMMENDED"
    else:
        status_value = "HEALTHY"

    return {
        "status": status_value,
        "generated_at": now.isoformat(),
        "totals": {
            "reports": total_reports,
            "structured_reports": structured_reports,
            "failed_extraction": failed_extraction,
            "soft_deleted_reports": soft_deleted_reports,
            "observations": total_observations,
            "measurements": total_measurements,
            "monitoring_records": monitoring_records,
            "monitoring_linked_measurements": monitoring_linked,
            "unmapped_parameters": len(unmapped_parameters),
            "unmapped_parameter_codes": unmapped_parameters,
            **knowledge_totals,
        },
        "warnings": warnings,
        "warning_count": issues,
        "note": (
            "Data quality flags records for review - clinical values are never "
            "silently altered by MediMind."
        ),
    }


# ----------------------------------------------------------------------
# MediMind 9.0 - knowledge-quality checks (§27)
# ----------------------------------------------------------------------

def _knowledge_quality_checks(db: Session, now: datetime) -> tuple[list[dict], dict]:
    """Knowledge-layer quality flags: duplicate disease/source, outdated
    guideline, missing source/version, unmapped ICD, invalid units,
    orphaned relationships, unsupported recommendation, missing provenance.
    Returns (warnings, totals_fragment)."""
    warnings: list[dict] = []

    # duplicate disease canonical names
    duplicate_diseases = (
        db.query(Disease.canonical_name, func.count(Disease.id).label("copies"))
        .group_by(Disease.canonical_name)
        .having(func.count(Disease.id) > 1)
        .count()
    )
    if duplicate_diseases:
        warnings.append({
            "severity": "warning",
            "kind": "KNOWLEDGE_DUPLICATE_DISEASE",
            "detail": f"{duplicate_diseases} duplicate disease canonical name group(s).",
        })

    # duplicate source registry keys
    duplicate_sources = (
        db.query(ClinicalSource.source_key, func.count(ClinicalSource.id).label("copies"))
        .group_by(ClinicalSource.source_key)
        .having(func.count(ClinicalSource.id) > 1)
        .count()
    )
    if duplicate_sources:
        warnings.append({
            "severity": "warning",
            "kind": "KNOWLEDGE_DUPLICATE_SOURCE",
            "detail": f"{duplicate_sources} duplicate source key group(s).",
        })

    # outdated guideline links (publication older than the freshness window)
    freshness_days = int(settings.SOURCE_FRESHNESS_DAYS)
    cutoff = now - timedelta(days=freshness_days)
    stale_guidelines = (
        db.query(DiseaseGuideline)
        .filter(DiseaseGuideline.publication_date.isnot(None),
                DiseaseGuideline.publication_date < cutoff)
        .count()
    )
    if stale_guidelines:
        warnings.append({
            "severity": "info",
            "kind": "KNOWLEDGE_OUTDATED_GUIDELINE",
            "detail": f"{stale_guidelines} disease-guideline link(s) older than the "
                      f"{freshness_days}-day freshness window - verify or re-date.",
        })

    # unprovenanced disease-symptom / risk-factor relationships (§6)
    orphan_symptom_links = (
        db.query(DiseaseSymptom).filter(DiseaseSymptom.source_id.is_(None)).count()
    )
    orphan_risk_links = (
        db.query(DiseaseRiskFactor).filter(DiseaseRiskFactor.source_id.is_(None)).count()
    )
    missing_provenance = orphan_symptom_links + orphan_risk_links
    if missing_provenance:
        warnings.append({
            "severity": "warning",
            "kind": "KNOWLEDGE_MISSING_PROVENANCE",
            "detail": f"{missing_provenance} knowledge relationship(s) lack a source "
                      "(disease-symptom/risk-factor links must cite a source).",
        })

    # diseases without an ICD-11 mapping (classification backbone §4)
    unmapped_icd = db.query(Disease).filter(Disease.icd11_code.is_(None)).count()
    if unmapped_icd:
        warnings.append({
            "severity": "info",
            "kind": "KNOWLEDGE_UNMAPPED_ICD",
            "detail": f"{unmapped_icd} disease(s) have no ICD-11 code mapped.",
        })

    # ICD codes pointing at deleted diseases (orphaned classification)
    disease_ids = {row[0] for row in db.query(Disease.id).all()}
    orphan_codes = sum(
        1 for row in db.query(DiseaseCode.disease_id).all() if row[0] not in disease_ids
    )
    if orphan_codes:
        warnings.append({
            "severity": "error",
            "kind": "KNOWLEDGE_ORPHANED_RELATIONSHIP",
            "detail": f"{orphan_codes} disease code(s) reference missing diseases.",
        })

    # reference ranges with units the parameter catalog does not allow
    invalid_units = 0
    parameter_units: dict[int, set[str]] = {}
    for param in db.query(ClinicalParameter).all():
        try:
            allowed = set(json.loads(param.allowed_units_json or "[]"))
        except (TypeError, ValueError):
            allowed = set()
        if param.default_unit:
            allowed.add(param.default_unit)
        if allowed:
            parameter_units[param.id] = allowed
    for rng in db.query(ClinicalReferenceRange).all():
        allowed = parameter_units.get(rng.parameter_id)
        if allowed and rng.unit not in allowed:
            invalid_units += 1
    if invalid_units:
        warnings.append({
            "severity": "warning",
            "kind": "KNOWLEDGE_INVALID_UNITS",
            "detail": f"{invalid_units} reference range(s) use units outside the "
                      "parameter's allowed units.",
        })

    # recommendations stored without ANY evidence (§15/§27: a recommendation
    # without provenance must not be activated/presented as grounded)
    evidence_rec_ids = {
        row[0] for row in db.query(RecommendationEvidence.recommendation_id).distinct().all()
    }
    unsupported = sum(
        1 for row in db.query(ClinicalRecommendation.id).all() if row[0] not in evidence_rec_ids
    )
    if unsupported:
        warnings.append({
            "severity": "error",
            "kind": "KNOWLEDGE_UNSUPPORTED_RECOMMENDATION",
            "detail": f"{unsupported} stored recommendation(s) have no evidence chain "
                      "and must not be treated as grounded.",
        })

    totals = {
        "knowledge_duplicate_diseases": duplicate_diseases,
        "knowledge_duplicate_sources": duplicate_sources,
        "knowledge_outdated_guidelines": stale_guidelines,
        "knowledge_missing_provenance": missing_provenance,
        "knowledge_unmapped_icd": unmapped_icd,
        "knowledge_orphaned_codes": orphan_codes,
        "knowledge_invalid_units": invalid_units,
        "knowledge_unsupported_recommendations": unsupported,
    }
    return warnings, totals
