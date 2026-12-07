"""
MediMind 9.0 - Clinical Recommendation Engine (sections 13/14/15/22/45/46).

The evidence-grounded decision-support pipeline:

    Patient data (symptoms + authorized context)
      -> NLP canonical symptoms (existing 5.0 vocabulary - unchanged)
      -> patient context (age/sex when provided)
      -> disease knowledge retrieval (provenanced disease_symptoms links)
      -> differential conditions (section 10)
      -> red-flag evaluation (section 9)
      -> evidence retrieval (tiered sources, jurisdiction-aware)
      -> structured preliminary assessment

Output is a set of POSSIBLE considerations - never a diagnosis:

  * "possible considerations associated with the available information"
  * supporting information, missing information, limitations
  * urgent warning when a red flag matches (EMERGENCY_CARE / URGENT_REVIEW)
  * suggested professional follow-up
  * full evidence provenance chain (section 15) so every recommendation
    answers "Why did MediMind recommend this?"

Safety (section 46): the engine NEVER says "you definitely have X" and
NEVER produces medication/prescription output. Categories are limited to
the seven safe types in tables.SUPPORTED_RECOMMENDATION_TYPES.

The LLM is never the source of truth (section 23): this engine is fully
deterministic, database-driven and runs with or without any AI provider.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.database.tables import (
    ClinicalRedFlag,
    ClinicalReferenceRange,
    ClinicalSource,
    Disease,
    DiseaseCode,
    DiseaseComplication,
    DiseaseDifferential,
    DiseaseGuideline,
    DiseaseSymptom,
    DiseaseTest,
    REL_ASSOCIATED,
    REL_COMMON,
    REL_POSSIBLE,
    REL_RED_FLAG,
    REC_EDUCATIONAL,
    REC_FOLLOW_UP,
    REC_MONITORING,
    REC_PROFESSIONAL_REVIEW,
    REC_SPECIALIST_REFERRAL,
    REC_TEST_DISCUSSION,
    REC_URGENT_CARE,
    SUPPORTED_RECOMMENDATION_TYPES,
)
from backend.services import source_governance
from backend.services.source_governance import resolve_jurisdiction

# Relation weight for ranking considerations (relation vocabulary, section 7)
_RELATION_WEIGHT = {
    REL_RED_FLAG: 1.0,
    REL_COMMON: 0.9,
    REL_ASSOCIATED: 0.6,
    REL_POSSIBLE: 0.35,
}

# Severity used per recommendation type (conservative ordering)
_TYPE_SEVERITY = {
    REC_URGENT_CARE: "critical",
    REC_PROFESSIONAL_REVIEW: "high",
    REC_FOLLOW_UP: "medium",
    REC_TEST_DISCUSSION: "medium",
    REC_MONITORING: "low",
    REC_SPECIALIST_REFERRAL: "medium",
    REC_EDUCATIONAL: "low",
}

DISCLAIMER_RECOMMENDATION = (
    "These are possible considerations based on the information provided - not a "
    "medical diagnosis. Please discuss them with a qualified healthcare professional."
)

URGENT_DISCLAIMER = (
    "This preliminary check suggests a possibly urgent situation. Do not wait - "
    "seek urgent or emergency professional care now (India: emergency 108)."
)

# Reference-range honesty fallback (section 12)
CONTEXT_RANGE_FALLBACK = "Context-specific reference information may apply."


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------

def _normalize_symptom(name: str) -> str:
    return (name or "").strip().lower()


def _disease_brief(disease: Disease) -> dict:
    return {
        "id": disease.id,
        "canonical_name": disease.canonical_name,
        "common_name": disease.common_name,
        "icd11_code": disease.icd11_code,
        "specialty_code": disease.specialty_code,
        "category": disease.category,
        "description": disease.description,
    }


def _source_dict(source: ClinicalSource | None) -> dict | None:
    if source is None:
        return None
    return {
        "source_key": source.source_key,
        "name": source.name,
        "organization": source.organization,
        "authority_tier": source.authority_tier,
        "source_type": source.source_type,
        "jurisdiction": source.jurisdiction,
        "version": source.version,
        "official_url": source.official_url,
        "publication_date": (
            source.publication_date.date().isoformat()
            if source.publication_date else None
        ),
    }


# ----------------------------------------------------------------------
# Knowledge retrieval
# ----------------------------------------------------------------------

def _match_disease_knowledge(db: Session, canonical_symptoms: list[str]) -> list[dict]:
    """Retrieve candidate diseases from provenanced symptom links.

    Only ACTIVE diseases with at least one matched canonical symptom are
    returned. Frequency is NEVER sufficient on its own - every match
    comes from a curated DiseaseSymptom row (section 6).
    """
    wanted = {_normalize_symptom(s) for s in canonical_symptoms if s}
    if not wanted:
        return []
    rows = (
        db.query(DiseaseSymptom, Disease, ClinicalSource)
        .join(Disease, DiseaseSymptom.disease_id == Disease.id)
        .outerjoin(ClinicalSource, DiseaseSymptom.source_id == ClinicalSource.id)
        .filter(Disease.status == "ACTIVE",
                DiseaseSymptom.symptom_name.in_(wanted))
        .all()
    )
    candidates: dict[int, dict] = {}
    for link, disease, source in rows:
        entry = candidates.setdefault(disease.id, {
            "disease": disease,
            "matched_symptoms": [],
            "relations": [],
            "sources": {},
            "best_weight": 0.0,
        })
        if link.symptom_name not in entry["matched_symptoms"]:
            entry["matched_symptoms"].append(link.symptom_name)
        entry["relations"].append(link.relationship_type)
        weight = _RELATION_WEIGHT.get(link.relationship_type, 0.25)
        entry["best_weight"] = max(entry["best_weight"], weight)
        if source is not None and source.source_key not in entry["sources"]:
            entry["sources"][source.source_key] = _source_dict(source)
    # How much of each condition's documented picture is present. Two matches
    # out of six documented features are more informative than two out of
    # twelve, and a condition that documents many features but matches only a
    # few must not outrank a closer fit.
    totals = dict(
        db.query(DiseaseSymptom.disease_id, func.count(DiseaseSymptom.id))
        .filter(DiseaseSymptom.disease_id.in_(list(candidates)))
        .group_by(DiseaseSymptom.disease_id)
        .all()
    ) if candidates else {}

    results = []
    for entry in candidates.values():
        # Relevance: matched common-weight + coverage shaping, capped < 1
        n = len(entry["matched_symptoms"])
        total = totals.get(entry["disease"].id) or n
        coverage = n / total if total else 1.0
        relevance = min(0.95, entry["best_weight"] * (1.0 + 0.15 * (n - 1))
                       * (0.6 + 0.4 * coverage))
        results.append({
            "disease": entry["disease"],
            "matched_symptoms": sorted(entry["matched_symptoms"]),
            "relevance": round(relevance, 2),
            "sources": list(entry["sources"].values()),
        })
    results.sort(key=lambda item: (-item["relevance"],
                                   item["disease"].canonical_name))
    return results


def _phrase_matches(report: set[str], phrase: str | None) -> bool:
    """Conservative match: the flag phrase must be fully contained within
    one reported phrase (whole tokens). 'cough' must NOT match 'blood in
    cough' in reverse, and a single reported word never satisfies a
    multi-word fragment."""
    if not phrase:
        return False
    norm = _normalize_symptom(phrase)
    if norm in report:
        return True
    tokens = set(norm.replace("(", " ").replace(")", " ").split())
    if not tokens:
        return False
    for w in report:
        if tokens <= set(w.split()):
            return True
    return False


# A documented red-flag finding such as "widespread redness with fever, pain,
# or skin peeling" qualifies the symptom. A single generic word from the
# qualifier list must not be satisfied by a longer, unrelated concept:
# "joint pain" is not the skin pain the rule is about. Anything more specific
# keeps the existing phrase matching.
_GENERIC_FINDING_QUALIFIERS = {"pain", "discomfort", "swelling", "redness"}


def _finding_fragments(finding: str) -> list[str]:
    text = (finding or "").strip().lower()
    if " with " in text:
        text = text.split(" with ", 1)[1]
    parts = re.split(r",|\bor\b|\band\b", text)
    return [part.strip(" .") for part in parts if part.strip(" .")]


def _fragment_matches(report: set[str], fragment: str) -> bool:
    if fragment in _GENERIC_FINDING_QUALIFIERS:
        return fragment in report
    return _phrase_matches(report, fragment)


def _red_flag_evaluation(db: Session, canonical_symptoms: list[str]) -> list[dict]:
    """Evaluate active red flags against reported symptoms (section 9).

    A flag fires only when its SYMPTOM phrase matches a reported symptom
    AND - when the flag documents findings - at least one FINDING fragment
    is also present in the report. This keeps plain common symptoms (e.g.
    an ordinary cough) from triggering urgent warnings on their own.
    """
    report = {_normalize_symptom(s) for s in canonical_symptoms if s}
    fired: list[dict] = []
    rows = (
        db.query(ClinicalRedFlag)
        .filter(ClinicalRedFlag.active.is_(True))
        .all()
    )
    severity_rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    for flag in rows:
        if not _phrase_matches(report, flag.symptom):
            continue
        if flag.finding:
            fragments = _finding_fragments(flag.finding)
            if not any(_fragment_matches(report, frag) for frag in fragments):
                continue
        fired.append({
            "id": flag.id,
            "condition_context": flag.condition_context,
            "symptom": flag.symptom,
            "finding": flag.finding,
            "severity": flag.severity,
            "action": flag.action,
            "message": flag.message,
            "jurisdiction": flag.jurisdiction,
            "source_version": flag.source_version,
        })
    fired.sort(key=lambda f: severity_rank.get(f["severity"], 9))
    return fired


def _missing_information(canonical_symptoms: list[str], matched: list[dict]) -> list[str]:
    """Honest statement of what the engine did NOT receive (section 22)."""
    missing: list[str] = []
    if not canonical_symptoms:
        missing.append("No recognizable symptoms were provided.")
    if len(canonical_symptoms) < 3:
        missing.append(
            "More detail (duration, severity and additional symptoms) improves "
            "the usefulness of this preliminary check.")
    top = matched[0]["relevance"] if matched else 0.0
    if top < 0.6:
        missing.append(
            "The reported information only weakly matches documented conditions; "
            "professional assessment is the reliable route.")
    return missing


# ----------------------------------------------------------------------
# Recommendation assembly (sections 13/14/15)
# ----------------------------------------------------------------------

def _make_recommendation(rec_type: str, title: str, reason: str, *,
                         evidence: list[dict] | None = None,
                         jurisdiction: str = "INDIA",
                         limitations: str | None = None,
                         relevance: float | None = None) -> dict:
    rec_type = rec_type if rec_type in SUPPORTED_RECOMMENDATION_TYPES else REC_EDUCATIONAL
    return {
        "recommendation_type": rec_type,
        "title": title,
        "reason": reason,
        "evidence": evidence or [],
        "severity": _TYPE_SEVERITY.get(rec_type, "medium"),
        "jurisdiction": jurisdiction,
        "relevance": relevance,
        "limitations": limitations,
    }


def _recommendations_for_considerations(
    db: Session,
    matched: list[dict],
    red_flags: list[dict],
    jurisdiction: str,
    symptoms_reported: bool,
) -> list[dict]:
    """Build the safe-category recommendation list (section 14)."""
    recs: list[dict] = []

    if red_flags:
        worst = red_flags[0]
        recs.append(_make_recommendation(
            REC_URGENT_CARE,
            "Seek urgent medical attention for the reported warning signs",
            worst.get("message") or
            "A reported symptom is on the urgent-review list for the associated condition.",
            evidence=[{
                "evidence_type": "EVIDENCE_SOURCE",
                "reason": "Red-flag definition from the cited source",
            }],
            jurisdiction=jurisdiction,
            limitations="Automated screening only; emergency professionals make the final call.",
        ))

    if matched:
        top = matched[0]
        recs.append(_make_recommendation(
            REC_PROFESSIONAL_REVIEW,
            "Discuss the reported symptoms with a qualified healthcare professional",
            (
                "The reported information matches documented features of "
                f"{top['disease'].common_name or top['disease'].canonical_name} "
                "among other possibilities. A professional can evaluate these "
                "considerations properly."
            ),
            evidence=[{
                "evidence_type": "DISEASE_KNOWLEDGE",
                "ref_key": top["disease"].canonical_name,
                "reason": "Provenanced symptom-disease links matched the reported symptoms",
            }],
            jurisdiction=jurisdiction,
            relevance=top["relevance"],
            limitations="Possible considerations only - not a diagnosis.",
        ))

        # TEST_DISCUSSION: tests documented for the top consideration
        tests = (
            db.query(DiseaseTest)
            .filter(DiseaseTest.disease_id == top["disease"].id)
            .limit(3)
            .all()
        )
        for test in tests:
            recs.append(_make_recommendation(
                REC_TEST_DISCUSSION,
                f"You may wish to discuss: {test.test_name}",
                test.purpose or "Documented as a common investigation for this condition.",
                evidence=[{
                    "evidence_type": "EVIDENCE_SOURCE",
                    "reason": "Investigation documented by the cited guideline",
                }],
                jurisdiction=jurisdiction,
                relevance=top["relevance"],
                limitations="Discussed for a professional visit - MediMind does not order tests.",
            ))

        # MONITORING (educational; provenance = the matched disease knowledge
        # that prompted the tracking suggestion - §15: every recommendation
        # is traceable to at least one grounded item)
        recs.append(_make_recommendation(
            REC_MONITORING,
            "Keep track of your symptoms and measurements",
            "Recording symptom changes and any home readings gives your doctor "
            "better information at the next review.",
            evidence=[{
                "evidence_type": "DISEASE_KNOWLEDGE",
                "ref_key": top["disease"].canonical_name,
                "reason": "Tracking suggested because matched knowledge documented "
                          "these symptom patterns for this condition",
            }],
            jurisdiction=jurisdiction,
            limitations="General self-tracking guidance, not a treatment plan.",
        ))
    elif symptoms_reported:
        recs.append(_make_recommendation(
            REC_FOLLOW_UP,
            "Describe your symptoms to a professional if they persist or worsen",
            "The reported symptoms did not clearly match the documented knowledge, "
            "which does not mean they are unimportant - a professional can assess them.",
            evidence=[{
                "evidence_type": "CLINICAL_RULE",
                "ref_key": "knowledge-coverage-rule",
                "reason": "No documented symptom match in the provenanced knowledge "
                          "base; professional follow-up advised regardless",
            }],
            jurisdiction=jurisdiction,
            limitations="Knowledge-base coverage is limited; absence of a match is not reassurance.",
        ))
    else:
        recs.append(_make_recommendation(
            REC_EDUCATIONAL,
            "Report how you have been feeling",
            "Add your symptoms in the Symptom Checker to receive an evidence-grounded "
            "preliminary overview.",
            evidence=[{
                "evidence_type": "CLINICAL_RULE",
                "ref_key": "assessment-intake-rule",
                "reason": "Intake rule: assessment requires reported symptoms before "
                          "any knowledge retrieval runs",
            }],
            jurisdiction=jurisdiction,
            limitations=None,
        ))

    return recs


def _differential_considerations(db: Session, matched: list[dict]) -> list[dict]:
    """Differential knowledge (section 10) - wording stays 'possible'."""
    out: list[dict] = []
    seen_pairs = set()
    for item in matched[:3]:
        disease = item["disease"]
        rows = (
            db.query(DiseaseDifferential, Disease, ClinicalSource)
            .join(Disease, DiseaseDifferential.alternative_disease_id == Disease.id)
            .outerjoin(ClinicalSource, DiseaseDifferential.source_id == ClinicalSource.id)
            .filter(DiseaseDifferential.disease_id == disease.id)
            .all()
        )
        for diff, alt, source in rows:
            pair = (disease.id, alt.id)
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            out.append({
                "related_to": disease.canonical_name,
                "alternative_disease": _disease_brief(alt),
                "supporting_features": diff.supporting_features,
                "distinguishing_features": diff.distinguishing_features,
                "source": _source_dict(source),
                "note": (
                    "These are possible conditions associated with the available "
                    "information - distinguishing between them is a professional task."
                ),
            })
    return out


def _evidence_chain(db: Session, matched: list[dict], red_flags: list[dict],
                    jurisdiction: str) -> dict:
    """Assemble the evidence block (sections 15/34): tiered, deduplicated,
    jurisdiction-appropriate first, with any disclosed guideline conflict."""
    sources: dict[str, dict] = {}
    for item in matched:
        for src in item.get("sources", []):
            sources.setdefault(src["source_key"], src)
    guidelines = (
        db.query(DiseaseGuideline, ClinicalSource)
        .outerjoin(ClinicalSource, DiseaseGuideline.source_id == ClinicalSource.id)
        .filter(DiseaseGuideline.disease_id.in_([item["disease"].id for item in matched[:3]]))
        .all() if matched else []
    )
    for guideline, source in guidelines:
        entry = _source_dict(source) or {
            "source_key": None,
            "name": guideline.title,
            "organization": None,
            "authority_tier": None,
            "source_type": "GUIDELINE",
            "jurisdiction": guideline.jurisdiction,
            "version": guideline.version,
            "official_url": guideline.url,
            "publication_date": (
                guideline.publication_date.date().isoformat()
                if guideline.publication_date else None
            ),
        }
        if entry.get("source_key"):
            sources.setdefault(entry["source_key"], entry)

    ordered = source_governance.order_sources_by_authority(list(sources.values()))
    conflict = None
    if matched:
        conflict = source_governance.resolve_guideline_preference(
            db, matched[0]["disease"].canonical_name, jurisdiction)
    return {
        "sources": ordered,
        "conflict_disclosure": conflict,
        "hierarchy_note": (
            "Sources are ordered by authority tier: Tier 1 (WHO/national guidelines), "
            "Tier 2 (specialty societies), Tier 3 (peer-reviewed), Tier 4 (academic "
            "center education - supplementary only)."
        ),
    }


def _context_reference_note(db: Session, parameter_codes: list[str],
                            age: int | None, sex: str | None) -> list[dict]:
    """Reference-range honesty (section 12): for each parameter say which
    context-specific range rows exist, or fall back to the honest line."""
    notes: list[dict] = []
    for code in parameter_codes[:8]:
        rows = (
            db.query(ClinicalReferenceRange)
            .filter(ClinicalReferenceRange.parameter_id == _param_id(db, code))
            .all()
        )
        if not rows:
            notes.append({
                "parameter_code": code,
                "range_available": False,
                "note": CONTEXT_RANGE_FALLBACK,
            })
            continue
        applicable = []
        for row in rows:
            if age is not None:
                if row.age_min is not None and age < row.age_min:
                    continue
                if row.age_max is not None and age > row.age_max:
                    continue
            if sex and row.sex not in ("ANY", str(sex).upper()):
                continue
            applicable.append({
                "population": row.population,
                "sex": row.sex,
                "age_min": row.age_min,
                "age_max": row.age_max,
                "unit": row.unit,
                "low": row.low,
                "high": row.high,
                "source_version": row.source_version,
                "jurisdiction": row.jurisdiction,
            })
        notes.append({
            "parameter_code": code,
            "range_available": bool(applicable),
            "applicable": applicable,
            "note": (
                "Reference bands are context-specific (population, age, sex); they are "
                "general information, not personal interpretation."
            ) if applicable else CONTEXT_RANGE_FALLBACK,
        })
    return notes


def _param_id(db: Session, code: str) -> int | None:
    from backend.database.tables import ClinicalParameter

    row = db.query(ClinicalParameter).filter(
        ClinicalParameter.code == code).first()
    return row.id if row is not None else None


# ----------------------------------------------------------------------
# Public entry point (sections 13/22/30)
# ----------------------------------------------------------------------

def assess(db: Session, *, canonical_symptoms: list[str],
           patient_age: int | None = None, patient_sex: str | None = None,
           jurisdiction: str | None = None,
           authorized_context: dict | None = None) -> dict:
    """Produce the structured preliminary assessment.

    ``canonical_symptoms`` MUST already be normalized through the 5.0 NLP
    vocabulary (the caller routes text or voice through the same path).
    ``authorized_context`` may carry report/monitoring context only when
    the caller has verified authorization (section 30).
    """
    jurisdiction = resolve_jurisdiction(jurisdiction)
    symptoms = [_normalize_symptom(s) for s in (canonical_symptoms or []) if _normalize_symptom(s)]

    matched = _match_disease_knowledge(db, symptoms)
    red_flags = _red_flag_evaluation(db, symptoms)
    differentials = _differential_considerations(db, matched)
    recs = _recommendations_for_considerations(
        db, matched, red_flags, jurisdiction, bool(symptoms))
    evidence = _evidence_chain(db, matched, red_flags, jurisdiction)
    missing = _missing_information(symptoms, matched)

    # Authorized report context (section 30) - flagged clearly.
    report_context = None
    if authorized_context:
        report_context = {
            "used": True,
            "note": (
                "Authorized document/monitoring context was included as supporting "
                "information; values are never altered and AI output never replaces "
                "specialty analysis."
            ),
            **{k: authorized_context[k] for k in authorized_context
               if k in ("report_id", "report_type", "latest_values")},
        }

    urgent = any(f["action"] in ("EMERGENCY_CARE", "URGENT_REVIEW") for f in red_flags)

    return {
        "assessment": {
            "possible_considerations": [
                {
                    **_disease_brief(item["disease"]),
                    "matched_symptoms": item["matched_symptoms"],
                    "relevance": item["relevance"],
                    "sources": item["sources"],
                }
                for item in matched
            ],
            "supporting_information": {
                "reported_symptoms": symptoms,
                "patient_context": {
                    "age_provided": patient_age is not None,
                    "sex_provided": bool(patient_sex),
                    "note": "Demographics only shape reference context - they never diagnose.",
                },
                "report_context": report_context,
            },
            "missing_information": missing,
            "red_flags": red_flags,
            "differential_considerations": differentials,
            "recommendations": recs,
            "evidence": evidence,
            "reference_context_notes": _context_reference_note(
                db,
                [f["parameter_code"] for f in
                 (authorized_context or {}).get("latest_values", [])]
                if authorized_context else [],
                patient_age, patient_sex),
        },
        "urgent_warning": urgent,
        "disclaimer": URGENT_DISCLAIMER if urgent else DISCLAIMER_RECOMMENDATION,
        "jurisdiction": jurisdiction,
        "not_a_diagnosis": True,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "engine_version": "clinical-recommendation-engine-9.0",
    }


def disease_knowledge_link(db: Session, *, predicted_condition: str | None,
                           confidence: float | None = None) -> dict | None:
    """Section 24: connect a completed ML prediction to the provenanced
    disease knowledge WITHOUT letting knowledge (or any AI) override the
    model's own output. Read-only, informational, never re-scores the
    prediction and never claims training accuracy equals clinical accuracy."""
    name = (predicted_condition or "").strip().lower()
    if not name:
        return None
    row = None
    for disease in db.query(Disease).filter(Disease.status == "ACTIVE").all():
        candidates = {
            (disease.canonical_name or "").lower(),
            (disease.common_name or "").lower(),
        }
        if name in candidates:
            row = disease
            break
    if row is None:
        for disease in db.query(Disease).filter(Disease.status == "ACTIVE").all():
            if name and name in (disease.canonical_name or "").lower():
                row = disease
                break
    if row is None:
        return None

    tests = (
        db.query(DiseaseTest)
        .filter(DiseaseTest.disease_id == row.id)
        .limit(4)
        .all()
    )
    guidelines = (
        db.query(DiseaseGuideline)
        .filter(DiseaseGuideline.disease_id == row.id)
        .limit(3)
        .all()
    )
    codes = db.query(DiseaseCode).filter(DiseaseCode.disease_id == row.id).all()
    return {
        "prediction_source": "ML_MODEL",
        "note": (
            "The ML prediction is shown unchanged; this adds provenanced "
            "disease knowledge as context only - knowledge never re-scores "
            "or overrides the model result."
        ),
        "disease": {
            "id": row.id,
            "canonical_name": row.canonical_name,
            "common_name": row.common_name,
            "icd11_code": row.icd11_code,
            "specialty_code": row.specialty_code,
            "description": row.description,
        },
        "codes": [
            {"code_system": c.code_system, "code": c.code, "display_name": c.display_name}
            for c in codes
        ],
        "tests_commonly_discussed": [
            {"test_name": t.test_name, "purpose": t.purpose} for t in tests
        ],
        "guidelines": [
            {"title": g.title, "version": g.version, "jurisdiction": g.jurisdiction,
             "source_version": g.version}
            for g in guidelines
        ],
        "limitations": (
            "Prediction confidence comes from the model's own validation - "
            "training accuracy alone never implies clinical accuracy. "
            "Knowledge linkage is educational and never a diagnosis."
        ),
    }


def persist_recommendation_set(db: Session, result: dict, *, user_id: int | None,
                               prediction_id: int | None = None,
                               session_id: str | None = None) -> int | None:
    """Store the assessment + evidence provenance (sections 15/37).

    Called by the routes AFTER the response is composed; a failure here
    never breaks the user's assessment. Returns the recommendation-set id.
    """
    try:
        from backend.database.tables import (
            ClinicalRecommendation,
            RecommendationEvidence,
        )

        payload = json.dumps({
            "assessment": result["assessment"],
            "urgent_warning": result["urgent_warning"],
            "disclaimer": result["disclaimer"],
        }, ensure_ascii=False, default=str)

        primary = None
        for rec in result["assessment"]["recommendations"]:
            row = ClinicalRecommendation(
                user_id=user_id,
                prediction_id=prediction_id,
                session_id=session_id,
                recommendation_type=rec["recommendation_type"],
                title=rec["title"][:200],
                reason=rec["reason"],
                severity=rec.get("severity"),
                jurisdiction=rec.get("jurisdiction", "INDIA"),
                confidence=rec.get("relevance"),
                limitations=rec.get("limitations"),
                specialty=None,
                payload_json=payload,
            )
            db.add(row)
            db.flush()
            if primary is None:
                primary = row.id
            for ev in rec.get("evidence", []) or []:
                db.add(RecommendationEvidence(
                    recommendation_id=row.id,
                    evidence_type=ev.get("evidence_type", "EVIDENCE_SOURCE"),
                    ref_key=ev.get("ref_key"),
                    ref_id=ev.get("ref_id"),
                    reason=ev.get("reason"),
                    relevance=rec.get("relevance"),
                ))
        db.commit()
        return primary
    except Exception:
        db.rollback()
        return None
