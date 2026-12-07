"""
MediMind 9.1 - medical report -> disease knowledge bridge (Phase 9).

Connects the EXISTING report intelligence layer to the disease knowledge
base without interpreting values on its own authority:

  * only values that actually exist in the report are used, verbatim
  * parameters map to curated disease findings (parameter_code)
  * a comparator is shown ONLY when a cited, context-matching reference
    band exists AND the units match exactly (no implicit conversion)
  * unknown parameters are reported as unmapped - never guessed

Report types with implemented analyzers today are CARDIAC and DIABETES
(6.0/8.5). This bridge additionally exposes structured grouping for RENAL,
LIVER, CBC and THYROID parameters so those reports can be linked to
provenanced knowledge; it does NOT claim a specialty analyzer for them.

Public API:
    analyze(db, report=None, observations=None, age=None, sex=None,
            report_type=None) -> dict
    supported_report_types() -> dict
"""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

from backend.database.tables import (
    ClinicalParameter,
    ClinicalReferenceRange,
    ClinicalSource,
    Disease,
    DiseaseFinding,
)

SUPPORTED_REPORT_TYPES: dict[str, dict] = {
    "CARDIAC": {
        "analyzer": "implemented (cardiac analyzer)",
        "knowledge_groups": ["cardiac labs", "ECG", "echocardiogram"],
    },
    "DIABETES": {
        "analyzer": "implemented (diabetes analyzer)",
        "knowledge_groups": ["HbA1c", "glucose", "urine findings"],
    },
    "RENAL": {
        "analyzer": "not implemented - structured knowledge linking only",
        "knowledge_groups": ["creatinine", "eGFR", "urine albumin"],
    },
    "LIVER": {
        "analyzer": "not implemented - structured knowledge linking only",
        "knowledge_groups": ["ALT", "AST", "bilirubin", "albumin"],
    },
    "CBC": {
        "analyzer": "not implemented - structured knowledge linking only",
        "knowledge_groups": ["haemoglobin", "white cells", "platelets"],
    },
    "THYROID": {
        "analyzer": "not implemented - structured knowledge linking only",
        "knowledge_groups": ["TSH", "free T4"],
    },
    "GENERAL_LAB": {
        "analyzer": "not implemented - structured knowledge linking only",
        "knowledge_groups": ["vitamins", "general chemistry"],
    },
}


def supported_report_types() -> dict:
    return {
        "report_types": SUPPORTED_REPORT_TYPES,
        "note": (
            "Only CARDIAC and DIABETES have full specialty analyzers. Other "
            "types are linked to provenanced knowledge without claiming an "
            "analyzer that does not exist."
        ),
    }


def _observation_rows(db: Session, report) -> list[dict]:
    """Read stored observations for a report as plain dicts."""
    from backend.database.tables import ReportObservation

    rows = db.query(ReportObservation).filter(
        ReportObservation.report_id == report.id).all()
    return [
        {
            "parameter_code": row.parameter_code,
            "parameter_name": row.parameter_name,
            "value": row.value_numeric,
            "value_text": row.value_text,
            "unit": row.unit,
            "reference_text": row.reference_text,
            "source_text": row.source_text,
        }
        for row in rows
    ]


def _normalize_observations(observations) -> list[dict]:
    normalized: list[dict] = []
    for item in observations or []:
        if not isinstance(item, dict):
            continue
        code = item.get("parameter_code") or item.get("code")
        if not code:
            continue
        if "value" in item:
            value = item.get("value")
        else:
            value = item.get("value_numeric")
        normalized.append({
            "parameter_code": str(code),
            "parameter_name": item.get("parameter_name") or item.get("name"),
            "value": value,
            "value_text": item.get("value_text"),
            "unit": item.get("unit"),
            "reference_text": item.get("reference_text"),
        })
    return normalized


def _reference_comparison(db: Session, parameter_code: str, value,
                          unit: str | None, age: int | None,
                          sex: str | None) -> dict:
    """Compare only when a cited, context-matching band and unit exist."""
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return {"status": "no_numeric_value",
                "note": "No numeric value was supplied; nothing was compared."}

    param = db.query(ClinicalParameter).filter(
        ClinicalParameter.code == parameter_code).first()
    if param is None:
        return {"status": "unmapped_parameter",
                "note": "Parameter has no catalog definition."}
    rows = db.query(ClinicalReferenceRange).filter(
        ClinicalReferenceRange.parameter_id == param.id).all()
    if not rows:
        return {
            "status": "no_stored_range",
            "note": "No cited reference band is stored; use the report's own range.",
        }

    applicable = []
    for row in rows:
        if age is not None:
            if row.age_min is not None and age < row.age_min:
                continue
            if row.age_max is not None and age > row.age_max:
                continue
        if sex and row.sex not in ("ANY", str(sex).upper()):
            continue
        if unit and row.unit and str(unit).strip().lower() != row.unit.strip().lower():
            continue
        applicable.append(row)
    if not applicable:
        return {
            "status": "context_specific",
            "note": "Stored bands did not match this age/sex/unit context; nothing was compared.",
        }

    row = applicable[0]
    status = "within_stored_band"
    if row.low is not None and numeric < row.low:
        status = "below_stored_band"
    if row.high is not None and numeric > row.high:
        status = "above_stored_band"
    return {
        "status": status,
        "unit": row.unit,
        "low": row.low,
        "high": row.high,
        "population": row.population,
        "sex": row.sex,
        "source_version": row.source_version,
        "note": (
            "Comparison uses a cited, context-specific band. It is not a "
            "diagnosis and does not replace the report's own reference range."
        ),
    }


def _source_brief(source: ClinicalSource | None) -> dict | None:
    if source is None:
        return None
    return {
        "source_key": source.source_key,
        "name": source.name,
        "organization": source.organization,
        "authority_tier": source.authority_tier,
        "version": source.version,
    }


def analyze(
    db: Session,
    *,
    report=None,
    observations=None,
    age: int | None = None,
    sex: str | None = None,
    report_type: str | None = None,
) -> dict:
    """Link report values to provenanced disease knowledge.

    ``report`` is an authorized MedicalReport ORM row (ownership checked by
    the caller). Alternatively pass already-extracted ``observations``.
    """
    report_type = (report_type or getattr(report, "report_type", None) or "OTHER").upper()
    obs = _observation_rows(db, report) if report is not None else []
    if observations:
        obs = obs + _normalize_observations(observations)

    # De-duplicate by parameter code, preserving the first verbatim value.
    values: dict[str, dict] = {}
    for row in obs:
        code = row.get("parameter_code")
        if code and code not in values:
            values[code] = row

    supported = report_type in SUPPORTED_REPORT_TYPES
    if not supported:
        return {
            "report_id": getattr(report, "id", None),
            "report_type": report_type,
            "supported": False,
            "values_used": [],
            "candidates": [],
            "unmapped_parameters": sorted(values.keys()),
            "note": (
                "This report type is not part of the structured report-knowledge "
                "bridge. No value was interpreted and no condition was inferred."
            ),
            "limitations": ["No analysis was performed for this report type."],
        }

    if not values:
        return {
            "report_id": getattr(report, "id", None),
            "report_type": report_type,
            "supported": True,
            "values_used": [],
            "candidates": [],
            "unmapped_parameters": [],
            "note": (
                "No structured values are available for this report. Nothing was "
                "invented or estimated."
            ),
            "limitations": ["Only values actually extracted from the report are used."],
        }

    codes = sorted(values.keys())
    rows = (
        db.query(DiseaseFinding, Disease)
        .join(Disease, DiseaseFinding.disease_id == Disease.id)
        .filter(Disease.status == "ACTIVE",
                DiseaseFinding.parameter_code.in_(codes))
        .all()
    )

    candidates: dict[int, dict] = {}
    mapped_codes: set[str] = set()
    for finding, disease in rows:
        code = finding.parameter_code
        if code not in values:
            continue
        mapped_codes.add(code)
        entry = candidates.setdefault(disease.id, {
            "disease": disease,
            "findings": [],
        })
        value_row = values[code]
        entry["findings"].append({
            "finding": finding.finding,
            "parameter_code": code,
            "reported_value": value_row.get("value"),
            "reported_text": value_row.get("value_text"),
            "reported_unit": value_row.get("unit"),
            "reference_comparison": _reference_comparison(
                db, code, value_row.get("value"), value_row.get("unit"),
                age, sex),
            "source": _source_brief(
                db.query(ClinicalSource).filter(
                    ClinicalSource.id == finding.source_id).first()),
        })

    candidate_list = []
    for entry in candidates.values():
        disease = entry["disease"]
        candidate_list.append({
            "disease_id": disease.id,
            "canonical_name": disease.canonical_name,
            "common_name": disease.common_name,
            "icd11_code": disease.icd11_code,
            "category": disease.category,
            "matched_findings": entry["findings"],
            "why_it_appeared": (
                "The report contains a parameter that matches a documented "
                "clinical finding for this condition. This is a knowledge link, "
                "not a diagnosis."
            ),
        })
    candidate_list.sort(key=lambda item: -len(item["matched_findings"]))

    unmapped = [code for code in codes if code not in mapped_codes]
    return {
        "report_id": getattr(report, "id", None),
        "report_type": report_type,
        "supported": True,
        "values_used": [
            {
                "parameter_code": code,
                "parameter_name": values[code].get("parameter_name"),
                "value": values[code].get("value"),
                "value_text": values[code].get("value_text"),
                "unit": values[code].get("unit"),
                "reference_text": values[code].get("reference_text"),
            }
            for code in codes
        ],
        "candidates": candidate_list,
        "unmapped_parameters": unmapped,
        "note": (
            "Only values present in the report were used. Parameters without a "
            "provenanced disease link are listed as unmapped rather than guessed."
        ),
        "limitations": [
            "A parameter/finding link is not a diagnosis; professional review is required.",
            "Reference comparison is skipped when the chart's context or units do not match.",
            "Values are never converted implicitly between units.",
            "Absent values are never estimated or invented.",
        ],
    }


__all__ = ["analyze", "supported_report_types", "SUPPORTED_REPORT_TYPES"]
