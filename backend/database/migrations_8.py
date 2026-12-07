"""
MediMind 8.0 - data backfill (§44): derive structured rows from the JSON
that 6.0/7.0 stored inside medical_reports and symptoms.

Rules:
  * IDEMPOTENT - re-running never duplicates (unique constraints + checks)
  * NEVER destructive - the original JSON stays untouched on the report
  * values are copied VERBATIM (§9/§18): observation rows keep the source
    value/unit/reference text; interpretation stays in analysis_json
  * multi-step backfills run inside transactions; a failure rolls back the
    affected report, never half-creates clinical records (§36)
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from backend.database.tables import (
    ClinicalMeasurement,
    ClinicalParameter,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeSource,
    MedicalReport,
    ReportObservation,
    ReportSection,
    SymptomOccurrence,
    SymptomRecord,
)

# Source sections -> section codes for the queryable report structure (§8)
_SECTION_MAP = {
    "ECG": "ECG",
    "ECHO": "ECHOCARDIOGRAM",
    "LABS": "LABS",
    "GLYCEMIC": "GLYCEMIC",
    "URINE": "URINALYSIS",
    "OTHER": "OTHER",
}


def backfill_clinical_data(db: Session) -> dict:
    """Backfill all structured clinical rows. Returns counters."""
    counts = {
        "file_hashes": 0,
        "reports_processed": 0,
        "observations": 0,
        "sections": 0,
        "measurements": 0,
        "occurrences": 0,
        "chunks": 0,
    }

    reports = db.query(MedicalReport).filter(MedicalReport.deleted_at.is_(None)).all()
    for report in reports:
        try:
            changed = _backfill_report(db, report, counts)
            if changed:
                db.commit()
        except Exception:
            # §36: never half-create clinical records for a report
            db.rollback()

    counts["occurrences"] += _backfill_symptom_occurrences(db)
    counts["chunks"] += _backfill_knowledge_chunks(db)
    db.commit()
    return counts


def backfill_report_structures(db: Session, report: MedicalReport) -> dict:
    """Persist the structured layer for one report at upload time (8.0).
    Called inside the upload pipeline; idempotent per report."""
    counts = {"observations": 0, "measurements": 0, "sections": 0,
              "file_hashes": 0, "reports_processed": 0}
    if not report.file_hash and report.stored_name:
        from backend.services import report_storage
        from backend.database.catalogs import content_hash

        try:
            data = report_storage.read_report_file(report.user_id, report.stored_name)
            report.file_hash = content_hash(data)
            counts["file_hashes"] += 1
        except Exception:
            pass
    _backfill_report(db, report, counts)
    return counts


def _backfill_report(db: Session, report: MedicalReport, counts: dict) -> bool:
    changed = False

    # 1. File hash for duplicate detection (§32)
    if not report.file_hash and report.stored_name:
        from backend.services import report_storage
        from backend.database.catalogs import content_hash

        try:
            data = report_storage.read_report_file(report.user_id, report.stored_name)
            report.file_hash = content_hash(data)
            changed = True
            counts["file_hashes"] += 1
        except Exception:
            report.file_hash = None  # honest: no hash when file is gone

    # 2. Structured observations + sections + measurements (§8/§9/§15)
    if report.extracted_data and report.extraction_status == "DONE":
        extracted = _loads(report.extracted_data)
        rows = extracted.get("parameters") or []
        # 8.5: observations are tagged with their real specialty; only
        # GENERAL_LAB-classified documents fall back to the generic tag.
        specialty = report.report_type if report.report_type in ("CARDIAC", "DIABETES") else "GENERAL_LAB"

        parameter_ids = {
            p.code: p.id
            for p in db.query(ClinicalParameter).filter(
                ClinicalParameter.code.in_([r.get("parameter") for r in rows if r.get("parameter")])
            ).all()
        }

        existing_observations = {
            o.parameter_code for o in db.query(ReportObservation).filter(
                ReportObservation.report_id == report.id
            ).all()
        }

        sections_seen: dict[str, dict] = {}
        observed_at = report.report_date or report.uploaded_at

        for row in rows:
            parameter = row.get("parameter")
            if not parameter or parameter in existing_observations:
                continue

            status_value = _status_from_analysis(report, parameter)
            observation = ReportObservation(
                report_id=report.id,
                patient_id=report.user_id,
                specialty_code=specialty,
                parameter_id=parameter_ids.get(parameter),
                parameter_code=parameter,
                parameter_name=row.get("label") or parameter,
                value_numeric=row.get("value") if isinstance(row.get("value"), (int, float)) else None,
                value_text=str(row.get("display_value") or "") or None,
                unit=row.get("unit"),
                reference_text=row.get("reference_range"),
                source_text=(report.extracted_text or "")[:2000] or None,
                extraction_confidence=row.get("confidence"),
                observed_at=observed_at,
                status=status_value,
            )
            db.add(observation)
            existing_observations.add(parameter)
            counts["observations"] += 1

            # Longitudinal measurement (§15) - numeric values only
            if isinstance(row.get("value"), (int, float)):
                db.add(ClinicalMeasurement(
                    patient_id=report.user_id,
                    parameter_id=parameter_ids.get(parameter),
                    parameter_code=parameter,
                    value_numeric=row["value"],
                    unit=row.get("unit"),
                    original_value=str(row.get("display_value") or row.get("value") or ""),
                    original_unit=row.get("unit"),
                    observed_at=observed_at or datetime.now(timezone.utc),
                    source="REPORT_EXTRACTED",
                    source_id=report.id,
                    report_id=report.id,
                    source_timestamp=observed_at,
                ))
                counts["measurements"] += 1

            section_code = _SECTION_MAP.get((row.get("source_section") or "OTHER").upper(), "OTHER")
            sections_seen.setdefault(section_code, {"title": section_code.replace("_", " ").title()})

        # Section rows (§8)
        existing_sections = {
            s.section_code for s in db.query(ReportSection).filter(
                ReportSection.report_id == report.id
            ).all()
        }
        order = 0
        for section_code, meta in sections_seen.items():
            if section_code in existing_sections:
                continue
            db.add(ReportSection(
                report_id=report.id,
                section_code=section_code,
                title=meta["title"],
                content=None,
                section_order=order,
            ))
            existing_sections.add(section_code)
            order += 1
            counts["sections"] += 1

        if extracted.get("impression"):
            if "IMPRESSION" not in existing_sections:
                db.add(ReportSection(
                    report_id=report.id,
                    section_code="IMPRESSION",
                    title="Physician Impression",
                    content=extracted["impression"],
                    section_order=order,
                ))
                counts["sections"] += 1

    if changed or counts["observations"] or counts["measurements"] or counts["sections"]:
        counts["reports_processed"] += 1
        return changed
    return changed


def _status_from_analysis(report: MedicalReport, parameter: str) -> str | None:
    """Derive observation status from the rules analysis (interpretation
    copied onto the observation as a LABEL - the value itself is verbatim)."""
    try:
        analysis = json.loads(report.analysis_json or "{}")
    except (TypeError, ValueError):
        return None
    for finding in analysis.get("findings", []):
        if finding.get("parameter") == parameter:
            severity = finding.get("severity")
            return {
                "normal": "NORMAL",
                "information": "INFORMATION",
                "review": "REVIEW",
                "important_review": "REVIEW",
                "urgent": "URGENT",
            }.get(severity, "REVIEW" if severity else None)
    return None


def _backfill_symptom_occurrences(db: Session) -> int:
    """Symptom occurrences (§6) from stored symptom records."""
    created = 0
    records = db.query(SymptomRecord).all()
    for record in records:
        try:
            extracted = json.loads(record.extracted_symptoms or "[]")
        except (TypeError, ValueError):
            extracted = []
        existing = {
            (o.symptom_record_id, o.canonical_symptom)
            for o in db.query(SymptomOccurrence).filter(
                SymptomOccurrence.symptom_record_id == record.id
            ).all()
        }
        for canonical in extracted:
            key = (record.id, str(canonical))
            if key in existing:
                continue
            db.add(SymptomOccurrence(
                patient_id=record.user_id,
                canonical_symptom=str(canonical)[:120],
                original_text=(record.symptom_text or "")[:500],
                language="en",
                duration=record.duration,
                severity=record.severity,
                negated=False,
                source="PATIENT_ENTERED",
                symptom_record_id=record.id,
                created_at=record.created_at,
            ))
            existing.add(key)
            created += 1
    db.commit()
    return created


def _backfill_knowledge_chunks(db: Session) -> int:
    """Persist knowledge chunks (§22) with source provenance."""
    created = 0
    sources = db.query(KnowledgeSource).filter(KnowledgeSource.status == "ACTIVE").all()
    for source in sources:
        if not source.content:
            continue
        existing = db.query(KnowledgeChunk).filter(
            KnowledgeChunk.source_id == source.id, KnowledgeChunk.section == "content"
        ).first()
        if existing is not None:
            continue
        document = db.query(KnowledgeDocument).filter(
            KnowledgeDocument.source_id == source.id
        ).first()
        if document is None:
            document = KnowledgeDocument(
                source_id=source.id,
                title=source.title,
                version=source.version,
                url=source.url,
                content=source.content,
                active=True,
            )
            db.add(document)
            db.flush()
        db.add(KnowledgeChunk(
            document_id=document.id,
            source_id=source.id,
            section="content",
            text=source.content,
            metadata_json=json.dumps({"specialty": source.specialty}),
        ))
        created += 1
    return created


def _loads(raw: str | None) -> dict:
    try:
        return json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
