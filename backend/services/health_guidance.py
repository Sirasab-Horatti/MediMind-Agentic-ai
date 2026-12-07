"""
MediMind 9.2 - Safe medicine & healthcare guidance service.

This is an ADDITIVE layer. It reuses, without changing:

    existing 5.0 NLP  ->  9.1 differential assessment (recognized symptoms)
      -> independent red-flag engine (urgency always wins)
      -> curated, sourced healthcare advice for FIVE common conditions
      -> deterministic patient-safety checks
      -> APPROVED generic medicine information only
      -> doctor/pharmacist consultation guidance

Hard safety rules enforced here:

  * healthcare suggestions are assembled BEFORE (and returned before) any
    medicine information;
  * medicine output is limited to explicitly approved entries linked to a
    supported condition - never the whole disease database;
  * a red flag suppresses medicine suggestions entirely;
  * missing patient information is reported as a gap - never guessed;
  * an allergy / contraindication / interaction match removes the medicine
    from the options list;
  * antibiotics and prescription-only medicines are never suggested;
  * no dose is ever generated: dosage is returned only when it was verified
    against a source AND approved by an authorised professional.

Nothing in this module calls an LLM, and no clinical fact is generated at
request time.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from backend.database.tables import (
    GUIDANCE_MONITORING,
    GUIDANCE_SELF_CARE,
    GUIDANCE_WHEN_TO_SEEK,
    MEDICINE_CHECK_ALLERGY,
    MEDICINE_CHECK_CONDITION,
    MEDICINE_CHECK_PREGNANCY,
    MEDICINE_CHECK_BREASTFEEDING,
    MEDICINE_STATUS_APPROVED,
    ClinicalSource,
    HealthcareGuidanceItem,
    MedicineConditionLink,
    MedicineContraindication,
    MedicineEntry,
    MedicineInteraction,
    SupportedCondition,
)
from backend.services import clinical_intelligence

ENGINE_VERSION = "health-guidance-9.3"

CATEGORY_LABELS = {
    GUIDANCE_SELF_CARE: "General self-care",
    GUIDANCE_MONITORING: "Monitoring",
    GUIDANCE_WHEN_TO_SEEK: "When to seek medical advice",
}

DOSAGE_POLICY = (
    "MediMind does not provide a dose or duration here. A 'low dose' is not "
    "automatically safe: dose depends on age, body weight, other medicines, "
    "liver and kidney function, and the product. Ask a doctor or pharmacist."
)

CONTEXT_FIELD_LABELS = {
    "age": "Age",
    "weight": "Body weight",
    "allergies": "Known allergies",
    "existing_conditions": "Existing medical conditions",
    "current_medications": "Current medicines",
    "pregnancy_status": "Pregnancy status",
    "liver_status": "Liver problems",
    "kidney_status": "Kidney problems",
}

CONTEXT_QUESTIONS = {
    "age": "How old is the person?",
    "weight": "What is the person's body weight?",
    "allergies": "Do you have any known allergies? (Enter 'none known' if none.)",
    "existing_conditions": "Do you have any existing medical conditions? (Enter 'none' if none.)",
    "current_medications": "What medicines do you currently take? (Enter 'none' if none.)",
    "pregnancy_status": "Are you pregnant or breastfeeding?",
    "liver_status": "Do you have any liver problems?",
    "kidney_status": "Do you have any kidney problems?",
}


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------

def _json_list(value) -> list:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value if str(item).strip()]
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except (TypeError, ValueError):
            return [value] if value.strip() else []
        if isinstance(parsed, list):
            return [str(item) for item in parsed if str(item).strip()]
        return [str(parsed)]
    return [str(value)]


def _as_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple, set)):
        return " ; ".join(str(item) for item in value if str(item).strip())
    if isinstance(value, dict):
        return " ; ".join(f"{k} {v}" for k, v in value.items())
    return str(value).strip()


def _norm(value) -> str:
    return re.sub(r"\s+", " ", (value or "").strip().lower())


def _term_present(haystack: str, term: str) -> bool:
    """Conservative literal containment on normalized text."""
    needle = _norm(term)
    if len(needle) < 3:
        return False
    return needle in _norm(haystack)


def _source_brief(source: ClinicalSource | None) -> dict | None:
    if source is None:
        return None
    return {
        "source_key": source.source_key,
        "name": source.name,
        "organization": source.organization,
        "authority_tier": source.authority_tier,
        "version": source.version,
        "publication_date": (
            source.publication_date.date().isoformat()
            if source.publication_date else None
        ),
        "url": source.official_url,
    }


def _severity_is_severe(severity: str | None) -> bool:
    value = _norm(severity)
    return any(word in value for word in ("severe", "very bad", "extreme"))


def _is_male(sex: str | None) -> bool:
    return _norm(sex) in ("male", "m", "man", "cis male")


# ----------------------------------------------------------------------
# Personalization (9.3) - only supplied details are used; nothing is assumed
# ----------------------------------------------------------------------

_DURATION_NUMBER_WORDS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4,
    "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "couple": 2, "few": 3,
}


def parse_duration_days(duration: str | None) -> int | None:
    """Best-effort reading of a duration phrase; returns None when unclear.

    This is deliberately simple: it only converts a number plus a day/week/
    month unit. Anything else is treated as unknown rather than estimated.
    """
    text = _norm(duration)
    if not text:
        return None
    words = "|".join(_DURATION_NUMBER_WORDS)
    match = re.search(
        rf"(\d+(?:\.\d+)?|{words})\s*(day|days|week|weeks|month|months)", text)
    if match is None:
        return None
    raw_number, unit = match.group(1), match.group(2)
    try:
        number = float(raw_number) if raw_number[0].isdigit() \
            else float(_DURATION_NUMBER_WORDS[raw_number])
    except (KeyError, ValueError):
        return None
    multiplier = 7 if unit.startswith("week") else 30 if unit.startswith("month") else 1
    return max(1, int(round(number * multiplier)))


def build_personalization(conditions: list[dict], *, age=None, sex=None,
                          duration=None, severity=None, weight_kg=None,
                          ctx: dict | None = None) -> dict:
    """Tailor the advice to supplied details and state the gaps plainly."""
    ctx = ctx or {}
    keys = {condition["condition_key"] for condition in conditions}
    notes: list[dict] = []
    used: list[str] = []
    missing: list[dict] = []

    def note(text: str, reason: str) -> None:
        notes.append({"text": text, "reason": reason})

    def gap(field: str) -> None:
        missing.append({
            "field": field,
            "label": CONTEXT_FIELD_LABELS.get(field, field.replace("_", " ").title()),
            "question": CONTEXT_QUESTIONS.get(field),
        })

    # --- what is known ---------------------------------------------------
    days = parse_duration_days(duration)
    if age is not None:
        used.append("age")
    else:
        gap("age")
    if days is not None:
        used.append("duration")
    else:
        gap("duration")
    if severity:
        used.append("severity")
    else:
        gap("severity")
    if ctx.get("allergies_text"):
        used.append("allergies")
    else:
        gap("allergies")
    if ctx.get("conditions_text"):
        used.append("existing_conditions")
    else:
        gap("existing_conditions")
    if ctx.get("medications_text"):
        used.append("current_medications")
    else:
        gap("current_medications")
    if weight_kg is not None:
        used.append("weight")

    # Pregnancy is only relevant where it can apply; never assume sex or status.
    pregnancy_relevant = not _is_male(sex) and (
        age is None or 12 <= age <= 55 or sex is None
    )
    if pregnancy_relevant:
        if ctx.get("pregnant") is not None or ctx.get("breastfeeding") is not None:
            used.append("pregnancy_status")
        else:
            gap("pregnancy_status")

    # --- situation-specific advice --------------------------------------
    if days is not None:
        if "common_cold" in keys and days >= 10:
            note(
                f"Cold symptoms for about {days} days have not settled. "
                "NICE advises seeking medical advice when symptoms have not "
                "improved after 10 days.",
                "duration",
            )
        if "mild_fever" in keys and days >= 3:
            note(
                f"Fever lasting about {days} days should be reviewed by a "
                "doctor, especially if it keeps returning.",
                "duration",
            )
        if "simple_sore_throat" in keys and days >= 7:
            note(
                f"A sore throat lasting about {days} days should be reviewed "
                "if it is not improving.",
                "duration",
            )
        if "mild_seasonal_allergy" in keys and days >= 14:
            note(
                "Allergy symptoms lasting more than two weeks may need a "
                "clinician's assessment of the trigger and treatment.",
                "duration",
            )

    if age is not None:
        if age < 1:
            note(
                "For an infant under 1 year, do not use honey and do not give "
                "any medicine without a doctor's or pharmacist's advice.",
                "age",
            )
        if age < 16:
            note(
                "This assessment is for a person under 16. Adult medicine "
                "entries do not apply; children need weight-based advice from "
                "a doctor or pharmacist.",
                "age",
            )
        if age >= 65:
            note(
                "For an older adult, review medicines earlier and ask a "
                "pharmacist before adding anything new.",
                "age",
            )

    if weight_kg is not None and weight_kg < 50 and age is not None and age >= 16:
        note(
            "A body weight under 50 kg can change an adult dose; ask a doctor "
            "or pharmacist rather than using a standard adult amount.",
            "weight",
        )
    if ctx.get("pregnant") is True:
        note(
            "Tell any doctor or pharmacist that you are pregnant before taking "
            "a medicine, including one bought without a prescription.",
            "pregnancy",
        )
    if ctx.get("breastfeeding") is True:
        note(
            "Tell any doctor or pharmacist that you are breastfeeding before "
            "taking a medicine.",
            "breastfeeding",
        )
    if ctx.get("liver_problems") is True:
        note(
            "Because you reported liver problems, medicine suitability needs a "
            "professional assessment; paracetamol in particular can be unsafe.",
            "liver",
        )
    if ctx.get("kidney_problems") is True:
        note(
            "Because you reported kidney problems, a reduced dose or a "
            "different medicine may be needed; ask a professional.",
            "kidney",
        )
    if _norm(severity) in ("moderate", "severe", "very bad", "extreme"):
        note(
            "You described the symptoms as more than mild. If they are "
            "worsening, or you are unsure, seek professional advice rather "
            "than relying on self-care.",
            "severity",
        )
    if ctx.get("conditions_text") or ctx.get("medications_text"):
        note(
            "Bring your current medicine list (including anything bought "
            "without a prescription) to any consultation so interactions can "
            "be checked.",
            "medicines",
        )

    limited = bool(missing)
    labels = ", ".join(item["label"].lower() for item in missing)
    if limited:
        summary = (
            "Personalized guidance is limited because the following was not "
            f"provided: {labels}. Only the details you entered were used; "
            "nothing was assumed or estimated."
        )
    else:
        summary = (
            "Personalized using the age, symptom duration, severity, allergies, "
            "conditions, current medicines and pregnancy status you provided."
        )

    return {
        "personalized": bool(used),
        "limited": limited,
        "information_used": used,
        "missing_information": missing,
        "summary": summary,
        "advice": notes,
        "duration_days": days,
        "note": (
            "Personalization never fills gaps: a missing answer is reported "
            "rather than guessed."
        ),
    }


def validate_medicine_entry(db: Session, entry: MedicineEntry) -> dict:
    """Deterministic completeness check for an entry's clinical provenance.

    This does not approve anything. It reports whether the entry has the
    fields and citations a reviewer needs before a decision.
    """
    checks: list[dict] = []

    def add(key: str, label: str, passed: bool, detail: str = "") -> None:
        checks.append({
            "key": key, "label": label, "passed": bool(passed),
            "detail": detail,
        })

    source = (db.query(ClinicalSource)
              .filter(ClinicalSource.id == entry.source_id).first()
              if entry.source_id else None)
    add("registered_source", "A registered clinical source is linked",
        source is not None, source.name if source else "No linked source")
    url = entry.official_source_url or ""
    add("official_source_url", "An official source URL is recorded",
        url.startswith("http"), url or "No URL")
    add("evidence_date", "An evidence publication/review date is recorded",
        entry.evidence_publication_date is not None)
    add("allergy_warnings", "Allergy warnings are documented",
        bool(_json_list(entry.allergy_warnings_json)))
    add("contraindications", "Contraindications are documented",
        bool(_json_list(entry.contraindications_json)))
    add("interactions", "Interaction information is documented",
        bool(_json_list(entry.interaction_warnings_json)))
    add("pregnancy", "A pregnancy precaution is documented",
        bool(entry.pregnancy_precaution))
    add("breastfeeding", "A breastfeeding precaution is documented",
        bool(entry.breastfeeding_precaution))
    add("liver", "A liver precaution is documented", bool(entry.liver_precaution))
    add("kidney", "A kidney precaution is documented", bool(entry.kidney_precaution))
    add("age", "An age restriction or age guidance is documented",
        bool(entry.age_restriction))
    dosage_ok = (not entry.dosage_information) or bool(
        entry.dosage_verified and entry.dosage_source_id and entry.dosage_approved_by)
    add("dosage_gate", "No unverified dose is present", dosage_ok,
        "No dose recorded" if not entry.dosage_information else "Dose is gated")
    review_ok = entry.approval_status != MEDICINE_STATUS_APPROVED or bool(
        entry.reviewed_by and entry.reviewed_at)
    add("review_provenance", "An approved entry records its reviewer", review_ok)

    passed = all(check["passed"] for check in checks)
    return {
        "status": "PASS" if passed else "ATTENTION_REQUIRED",
        "checks_passed": sum(1 for check in checks if check["passed"]),
        "checks_total": len(checks),
        "checks": checks,
        "note": (
            "Completeness check only - it is not a clinical approval. A doctor "
            "or administrator must still review the cited evidence."
        ),
    }


# ----------------------------------------------------------------------
# Condition matching
# ----------------------------------------------------------------------

def match_conditions(db: Session, canonical_symptoms: list[str],
                     severity: str | None = None) -> list[dict]:
    """Match ONLY the explicitly enabled conditions (never all diseases)."""
    reported = {_norm(symptom) for symptom in canonical_symptoms if symptom}
    rows = db.query(SupportedCondition).filter(
        SupportedCondition.active.is_(True)).all()
    matched: list[dict] = []
    for row in rows:
        triggers = {_norm(item) for item in _json_list(row.trigger_symptoms_json)}
        hits = sorted(triggers & reported)
        if len(hits) < max(1, row.min_match_count or 1):
            continue
        if row.condition_key == "mild_fever" and _severity_is_severe(severity):
            # A severe fever is not "mild" - professional assessment first.
            continue
        matched.append({
            "condition_id": row.id,
            "condition_key": row.condition_key,
            "label": row.label,
            "description": row.description,
            "disease_id": row.disease_id,
            "is_symptom_not_disease": bool(row.is_symptom_not_disease),
            "notes": row.notes,
            "matched_symptoms": hits,
        })
    matched.sort(key=lambda item: (-len(item["matched_symptoms"]),
                                   item["condition_key"]))
    return matched


def _condition_ids(db: Session, condition_keys: list[str]) -> dict[str, int]:
    if not condition_keys:
        return {}
    rows = db.query(SupportedCondition).filter(
        SupportedCondition.condition_key.in_(condition_keys),
        SupportedCondition.active.is_(True),
    ).all()
    return {row.condition_key: row.id for row in rows}


# ----------------------------------------------------------------------
# Healthcare suggestions (assembled FIRST, never medicine-dependent)
# ----------------------------------------------------------------------

def healthcare_suggestions(db: Session, conditions: list[dict]) -> list[dict]:
    if not conditions:
        return []
    ids = _condition_ids(db, [c["condition_key"] for c in conditions])
    rows = db.query(HealthcareGuidanceItem, ClinicalSource).outerjoin(
        ClinicalSource, HealthcareGuidanceItem.source_id == ClinicalSource.id
    ).filter(
        HealthcareGuidanceItem.condition_id.in_(list(ids.values())),
        HealthcareGuidanceItem.active.is_(True),
    ).order_by(HealthcareGuidanceItem.sort_order).all()

    grouped: dict[int, dict] = {}
    for item, source in rows:
        group = grouped.setdefault(item.condition_id, {
            "categories": {},
            "sources": {},
        })
        group["categories"].setdefault(item.category, []).append({
            "text": item.advice_text,
            "category": item.category,
            "source": _source_brief(source),
        })
        if source is not None:
            group["sources"][source.source_key] = _source_brief(source)

    results = []
    for condition in conditions:
        condition_id = ids.get(condition["condition_key"])
        group = grouped.get(condition_id, {"categories": {}, "sources": {}})
        results.append({
            **condition,
            "categories": [
                {
                    "category": category,
                    "label": CATEGORY_LABELS.get(category, category.replace("_", " ").title()),
                    "items": group["categories"][category],
                }
                for category in (GUIDANCE_SELF_CARE, GUIDANCE_MONITORING,
                                 GUIDANCE_WHEN_TO_SEEK)
                if group["categories"].get(category)
            ],
            "sources": list(group["sources"].values()),
        })
    return results


# ----------------------------------------------------------------------
# Patient safety context
# ----------------------------------------------------------------------

def build_safety_context(*, age=None, sex=None, weight_kg=None, allergies=None,
                         existing_conditions=None, current_medications=None,
                         pregnant=None, breastfeeding=None, liver_problems=None,
                         kidney_problems=None) -> dict:
    """Only explicitly supplied information is used - nothing is inferred."""
    return {
        "age": age,
        "sex": sex,
        "weight_kg": weight_kg,
        "allergies_text": _as_text(allergies),
        "conditions_text": _as_text(existing_conditions),
        "medications_text": _as_text(current_medications),
        "pregnant": pregnant,
        "breastfeeding": breastfeeding,
        "liver_problems": liver_problems,
        "kidney_problems": kidney_problems,
    }


def _missing_context(entry: MedicineEntry, ctx: dict) -> list[dict]:
    required = [str(field) for field in _json_list(entry.required_context_json)]
    missing: list[dict] = []
    for field in required:
        present = True
        if field == "age":
            present = ctx["age"] is not None
        elif field == "weight":
            present = ctx["weight_kg"] is not None
        elif field == "allergies":
            present = bool(ctx["allergies_text"])
        elif field == "existing_conditions":
            present = bool(ctx["conditions_text"])
        elif field == "current_medications":
            present = bool(ctx["medications_text"])
        elif field == "pregnancy_status":
            # Pregnancy/breastfeeding status is not applicable to a male patient.
            present = _is_male(ctx["sex"]) or (
                ctx["pregnant"] is not None or ctx["breastfeeding"] is not None
            )
        elif field == "liver_status":
            present = ctx["liver_problems"] is not None
        elif field == "kidney_status":
            present = ctx["kidney_problems"] is not None
        if not present:
            missing.append({
                "field": field,
                "label": CONTEXT_FIELD_LABELS.get(field, field.replace("_", " ").title()),
                "question": CONTEXT_QUESTIONS.get(field),
            })
    # Paediatric weight is clinically relevant whenever the person is a child.
    if (ctx["age"] is not None and ctx["age"] < 18
            and ctx["weight_kg"] is None
            and not any(item["field"] == "weight" for item in missing)):
        missing.append({
            "field": "weight",
            "label": CONTEXT_FIELD_LABELS["weight"],
            "question": CONTEXT_QUESTIONS["weight"],
        })
    return missing


def _allergy_terms(entry: MedicineEntry,
                   contraindications: list[MedicineContraindication]) -> list[str]:
    terms = [entry.generic_name or "", entry.active_ingredient or ""]
    terms += [
        row.term for row in contraindications
        if row.kind == MEDICINE_CHECK_ALLERGY
    ]
    return [term for term in dict.fromkeys(terms) if term and len(term) >= 3]


def _entries_for_conditions(db: Session, condition_ids: list[int],
                            approved_only: bool = True) -> list[MedicineEntry]:
    query = (
        db.query(MedicineEntry)
        .join(MedicineConditionLink,
              MedicineConditionLink.medicine_id == MedicineEntry.id)
        .filter(
            MedicineEntry.active.is_(True),
            MedicineConditionLink.condition_id.in_(condition_ids),
        )
    )
    if approved_only:
        query = query.filter(MedicineEntry.approval_status == MEDICINE_STATUS_APPROVED)
    return query.distinct().all()


def _verified_dosage(db: Session, entry: MedicineEntry) -> dict | None:
    """Dosage is returned ONLY with verification + source + professional approval."""
    if not entry.dosage_information:
        return None
    if not entry.dosage_verified or not entry.dosage_source_id:
        return None
    if not entry.dosage_approved_by:
        return None
    source = db.query(ClinicalSource).filter(
        ClinicalSource.id == entry.dosage_source_id).first()
    return {
        "information": entry.dosage_information,
        "verified": True,
        "source": _source_brief(source),
        "approved_by_user_id": entry.dosage_approved_by,
    }


def _entry_sources(db: Session, entry: MedicineEntry) -> list[dict]:
    keys: dict[str, dict] = {}
    source = (db.query(ClinicalSource)
              .filter(ClinicalSource.id == entry.source_id).first()
              if entry.source_id else None)
    brief = _source_brief(source)
    if brief:
        keys[brief["source_key"]] = brief
    if entry.dosage_source_id:
        dose_source = db.query(ClinicalSource).filter(
            ClinicalSource.id == entry.dosage_source_id).first()
        dose_brief = _source_brief(dose_source)
        if dose_brief:
            keys[dose_brief["source_key"]] = dose_brief
    return list(keys.values())


def _base_medicine_payload(db: Session, entry: MedicineEntry,
                           conditions: list[dict], ctx: dict) -> dict:
    dosage = _verified_dosage(db, entry)
    return {
        "medicine_id": entry.medicine_id,
        "generic_name": entry.generic_name,
        "active_ingredient": entry.active_ingredient,
        "related_conditions": [c["label"] for c in conditions],
        "may_relieve": _json_list(entry.symptoms_relieved_json),
        "intended_population": entry.intended_population,
        "approved_usage": entry.approved_usage,
        "contraindications": _json_list(entry.contraindications_json),
        "side_effects": _json_list(entry.side_effects_json),
        "allergy_warnings": _json_list(entry.allergy_warnings_json),
        "interaction_warnings": _json_list(entry.interaction_warnings_json),
        "pregnancy_precaution": entry.pregnancy_precaution,
        "breastfeeding_precaution": entry.breastfeeding_precaution,
        "liver_precaution": entry.liver_precaution,
        "kidney_precaution": entry.kidney_precaution,
        "age_restriction": entry.age_restriction,
        "prescription_required": bool(entry.prescription_required),
        "is_antibiotic": bool(entry.is_antibiotic),
        "dosage": dosage,
        "dosage_note": (
            "No dose is provided. Ask a doctor or pharmacist for a dose "
            "appropriate for this person."
        ) if dosage is None else (
            "Dose text is shown only because it was verified against a cited "
            "source and approved by an authorised professional."
        ),
        "dosage_policy": DOSAGE_POLICY,
        "approval": {
            "status": entry.approval_status,
            "reviewed_by_user_id": entry.reviewed_by,
            "reviewed_at": entry.reviewed_at.isoformat() if entry.reviewed_at else None,
            "last_reviewed_date": (
                entry.last_reviewed_date.isoformat()
                if entry.last_reviewed_date else None
            ),
        },
        "sources": _entry_sources(db, entry),
        "not_a_prescription": True,
    }


def evaluate_medicine(db: Session, entry: MedicineEntry, conditions: list[dict],
                      ctx: dict) -> dict:
    """Deterministic safety evaluation for one APPROVED medicine entry.

    Returns status SUITABILITY_ASSESSED / INSUFFICIENT_INFORMATION /
    CONTRAINDICATED / INTERACTION_RISK / NOT_SUGGESTED.
    """
    linked_ids = {
        row.condition_id for row in db.query(MedicineConditionLink).filter(
            MedicineConditionLink.medicine_id == entry.id).all()
    }
    conditions = [
        condition for condition in conditions
        if condition.get("condition_id") in linked_ids
    ]
    payload = _base_medicine_payload(db, entry, conditions, ctx)
    missing = _missing_context(entry, ctx)
    contraindications = db.query(MedicineContraindication).filter(
        MedicineContraindication.medicine_id == entry.id).all()
    interactions = db.query(MedicineInteraction).filter(
        MedicineInteraction.medicine_id == entry.id).all()

    checks: list[dict] = []

    # 1. Prescription-only / antibiotic: never an automatic suggestion.
    if entry.is_antibiotic:
        checks.append({
            "kind": "POLICY",
            "severity": "high",
            "message": (
                "This is an antibiotic. MediMind never suggests antibiotics; "
                "antibiotics do not treat viral colds and need a clinician's assessment."
            ),
        })
    elif entry.prescription_required:
        checks.append({
            "kind": "POLICY",
            "severity": "high",
            "message": (
                "This is a prescription-only medicine. MediMind does not suggest "
                "prescription medicines; discuss it with a doctor."
            ),
        })

    # 2. Allergy detection (explicitly provided allergies only).
    allergy_text = ctx["allergies_text"]
    if allergy_text:
        for term in _allergy_terms(entry, contraindications):
            if _term_present(allergy_text, term):
                checks.append({
                    "kind": "ALLERGY",
                    "severity": "high",
                    "message": (
                        f"Provided allergy information mentions '{term}', which "
                        "matches this medicine. Do not use it without professional advice."
                    ),
                })

    # 3. Condition contraindications (free text + explicit organ flags).
    conditions_text = ctx["conditions_text"]
    if conditions_text:
        for row in contraindications:
            if row.kind != MEDICINE_CHECK_CONDITION:
                continue
            if _term_present(conditions_text, row.term):
                checks.append({
                    "kind": "CONTRAINDICATION",
                    "severity": row.severity or "high",
                    "message": row.description or (
                        f"Provided condition information mentions '{row.term}'."
                    ),
                })
    if ctx["liver_problems"] is True and entry.liver_precaution:
        checks.append({
            "kind": "CONTRAINDICATION",
            "severity": "high",
            "message": entry.liver_precaution,
        })
    if ctx["kidney_problems"] is True and entry.kidney_precaution:
        checks.append({
            "kind": "CONTRAINDICATION",
            "severity": "high",
            "message": entry.kidney_precaution,
        })
    if (ctx["weight_kg"] is not None and ctx["weight_kg"] < 50
            and "paracetamol" in _norm(entry.active_ingredient)):
        checks.append({
            "kind": "CAUTION",
            "severity": "moderate",
            "message": (
                "Body weight under 50 kg: a lower dose may be needed. "
                "Ask a doctor or pharmacist."
            ),
        })

    # 4. Pregnancy / breastfeeding contraindications (only if explicitly known).
    if ctx["pregnant"] is True:
        for row in contraindications:
            if row.kind == MEDICINE_CHECK_PREGNANCY:
                checks.append({
                    "kind": "PREGNANCY",
                    "severity": row.severity or "high",
                    "message": row.description or "Not suitable during pregnancy.",
                })
    if ctx["breastfeeding"] is True:
        for row in contraindications:
            if row.kind == MEDICINE_CHECK_BREASTFEEDING:
                checks.append({
                    "kind": "BREASTFEEDING",
                    "severity": row.severity or "high",
                    "message": row.description or "Not suitable while breastfeeding.",
                })

    # 5. Age restrictions (explicit age only).
    if ctx["age"] is not None:
        age = ctx["age"]
        if entry.min_age_years is not None and age < entry.min_age_years:
            checks.append({
                "kind": "AGE",
                "severity": "high",
                "message": (
                    f"{entry.generic_name} is restricted to ages "
                    f"{entry.min_age_years}+ in this entry. For a younger person, "
                    "weight-based advice from a doctor or pharmacist is required."
                ),
            })
        if entry.max_age_years is not None and age > entry.max_age_years:
            checks.append({
                "kind": "AGE",
                "severity": "high",
                "message": (
                    f"This entry applies up to age {entry.max_age_years}; "
                    "professional advice is required."
                ),
            })

    # 6. Drug interactions against explicitly listed current medicines.
    medication_text = ctx["medications_text"]
    if medication_text:
        for row in interactions:
            if _term_present(medication_text, row.interacting_substance):
                checks.append({
                    "kind": "INTERACTION",
                    "severity": row.severity or "high",
                    "message": row.warning,
                    "interacting_substance": row.interacting_substance,
                })

    payload["safety_checks"] = checks
    payload["missing_information"] = missing

    if any(check["kind"] == "POLICY" for check in checks):
        payload["status"] = "NOT_SUGGESTED"
        payload["status_label"] = "Not suggested by MediMind"
    elif any(check["kind"] in ("ALLERGY", "CONTRAINDICATION", "PREGNANCY",
                               "BREASTFEEDING", "AGE") for check in checks):
        payload["status"] = "CONTRAINDICATED"
        payload["status_label"] = "Not suitable on the information provided"
    elif any(check["kind"] == "INTERACTION" for check in checks):
        payload["status"] = "INTERACTION_RISK"
        payload["status_label"] = "Potential interaction - professional advice required"
    elif missing:
        payload["status"] = "INSUFFICIENT_INFORMATION"
        payload["status_label"] = "Suitability cannot be assessed"
    else:
        payload["status"] = "SUITABILITY_ASSESSED"
        payload["status_label"] = "Suitability assessed on the information provided"

    payload["safe_to_display_as_option"] = payload["status"] == "SUITABILITY_ASSESSED"
    return payload


def _general_precautions(conditions: list[dict]) -> list[dict]:
    keys = {c["condition_key"] for c in conditions}
    items: list[dict] = []
    if "common_cold" in keys:
        items.append({
            "text": "Antibiotics do not treat the common cold and may cause side effects.",
            "source_key": "nice_cks_common_cold",
        })
    if keys & {"mild_fever", "headache", "simple_sore_throat", "common_cold"}:
        items.append({
            "text": (
                "Many cold and flu products already contain paracetamol. Check "
                "labels so you do not take two products with the same ingredient."
            ),
            "source_key": "nhs_paracetamol_adults",
        })
    items.append({
        "text": (
            "Ask a pharmacist or doctor before using any medicine if you are "
            "pregnant, breastfeeding, giving it to a child, or have a long-term "
            "condition."
        ),
        "source_key": "nhs_paracetamol_adults",
    })
    return items


# ----------------------------------------------------------------------
# Public assessment
# ----------------------------------------------------------------------

def assess(db: Session, *, text: str | None = None, language: str = "en",
           canonical_symptoms: list[str] | None = None, age: int | None = None,
           sex: str | None = None, weight_kg: float | None = None,
           duration: str | None = None, severity: str | None = None,
           allergies=None, existing_conditions=None, current_medications=None,
           pregnant: bool | None = None, breastfeeding: bool | None = None,
           liver_problems: bool | None = None,
           kidney_problems: bool | None = None) -> dict:
    """Assemble healthcare guidance first, then gated medicine information."""
    assessment = clinical_intelligence.assess(
        db,
        text=text,
        language=language,
        canonical_symptoms=canonical_symptoms,
        age=age,
        sex=sex,
        duration=duration,
        severity=severity,
        existing_conditions=existing_conditions,
    )
    symptoms = assessment["recognized_symptoms"]["canonical"]
    matched = match_conditions(db, symptoms, severity)
    suggestions = healthcare_suggestions(db, matched)

    red_flags = assessment.get("red_flags") or []
    urgent = bool(assessment.get("urgent_warning"))
    high_priority_flags = [
        flag for flag in red_flags
        if flag.get("action") in ("EMERGENCY_CARE", "URGENT_REVIEW")
    ]
    severe_reported = _severity_is_severe(severity)

    emergency = {
        "required": urgent or bool(high_priority_flags),
        "urgent_warning": urgent,
        "messages": [],
        "red_flags": red_flags,
        "instructions": (
            "Do not wait for medicine information. Seek urgent or emergency "
            "professional care now (India: call 108)."
            if (urgent or high_priority_flags) else None
        ),
    }
    for flag in red_flags:
        emergency["messages"].append(
            flag.get("message") or flag.get("action") or "Warning indicator"
        )

    ctx = build_safety_context(
        age=age, sex=sex, weight_kg=weight_kg, allergies=allergies,
        existing_conditions=existing_conditions,
        current_medications=current_medications, pregnant=pregnant,
        breastfeeding=breastfeeding, liver_problems=liver_problems,
        kidney_problems=kidney_problems,
    )
    personalization = build_personalization(
        matched, age=age, sex=sex, duration=duration, severity=severity,
        weight_kg=weight_kg, ctx=ctx,
    )

    condition_ids = list(_condition_ids(db, [c["condition_key"] for c in matched]).values())
    approved_entries = _entries_for_conditions(db, condition_ids) if condition_ids else []
    pending_count = 0
    if condition_ids:
        pending_count = max(
            0,
            len(_entries_for_conditions(db, condition_ids, approved_only=False))
            - len(approved_entries),
        )

    # -------- medicine gate (always AFTER the suggestions above) ---------
    medicine_block: dict = {
        "allowed": False,
        "status": "AVAILABLE",
        "status_label": "Medicine information - professional advice recommended",
        "blocked_reason": None,
        "options": [],
        "not_assessed": [],
        "not_suggested": [],
        "precautions": [],
        "general_precautions": _general_precautions(matched),
        "pending_review_count": pending_count,
        "consult_pharmacist": True,
        "dosage_policy": DOSAGE_POLICY,
    }

    if emergency["required"]:
        medicine_block.update({
            "allowed": False,
            "status": "WITHHELD_FOR_EMERGENCY",
            "blocked_reason": (
                "Warning indicators were detected. Medicine information is "
                "withheld because emergency assessment takes priority."
            ),
        })
    elif severe_reported:
        medicine_block.update({
            "allowed": False,
            "status": "WITHHELD_FOR_SEVERITY",
            "blocked_reason": (
                "Severe symptoms were reported. Medicine suitability needs a "
                "professional assessment first."
            ),
        })
    elif red_flags:
        medicine_block.update({
            "allowed": False,
            "status": "WITHHELD_FOR_WARNING_SIGNS",
            "blocked_reason": (
                "Warning indicators were detected, so medicine information is "
                "withheld pending professional review."
            ),
        })
    elif not matched:
        medicine_block.update({
            "allowed": False,
            "status": "NO_SUPPORTED_CONDITION",
            "blocked_reason": (
                "Medicine information is only available for the five supported "
                "common conditions, and none matched these symptoms."
            ),
        })
    elif not approved_entries:
        medicine_block.update({
            "allowed": False,
            "status": "UNDER_CLINICAL_REVIEW",
            "blocked_reason": (
                "Medicine entries for this condition exist but are awaiting "
                "clinical review. No medicine information is shown until an "
                "authorised professional approves it."
            ),
        })
    else:
        medicine_block["allowed"] = True
        for entry in approved_entries:
            evaluated = evaluate_medicine(db, entry, matched, ctx)
            if evaluated["status"] == "SUITABILITY_ASSESSED":
                medicine_block["options"].append(evaluated)
            elif evaluated["status"] == "INSUFFICIENT_INFORMATION":
                medicine_block["not_assessed"].append(evaluated)
            else:
                medicine_block["not_suggested"].append(evaluated)
        if not medicine_block["options"]:
            medicine_block["status"] = "INSUFFICIENT_INFORMATION"
            medicine_block["blocked_reason"] = (
                "Medicine entries exist, but suitability cannot be assessed from "
                "the available information. Nothing is being recommended."
            )
        medicine_block["precautions"] = [
            {
                "medicine_id": item["medicine_id"],
                "generic_name": item["generic_name"],
                "contraindications": item["contraindications"],
                "allergy_warnings": item["allergy_warnings"],
                "interaction_warnings": item["interaction_warnings"],
                "side_effects": item["side_effects"],
                "pregnancy_precaution": item["pregnancy_precaution"],
                "breastfeeding_precaution": item["breastfeeding_precaution"],
                "liver_precaution": item["liver_precaution"],
                "kidney_precaution": item["kidney_precaution"],
                "age_restriction": item["age_restriction"],
                "sources": item["sources"],
            }
            for item in (medicine_block["options"]
                         + medicine_block["not_assessed"]
                         + medicine_block["not_suggested"])
        ]

    # -------- consultation guidance --------------------------------------
    when_to_consult: list[dict] = []
    for group in suggestions:
        for category in group["categories"]:
            if category["category"] != GUIDANCE_WHEN_TO_SEEK:
                continue
            for item in category["items"]:
                when_to_consult.append({
                    "text": item["text"],
                    "condition": group["label"],
                    "source": item["source"],
                })
    when_to_consult.append({
        "text": (
            "Speak to a doctor or pharmacist before taking a medicine if you "
            "are pregnant, breastfeeding, giving it to a child, or have kidney, "
            "liver or other long-term conditions."
        ),
        "condition": "Medicine safety",
        "source": None,
    })
    if not matched:
        when_to_consult.append({
            "text": (
                "Discuss persistent or unexplained symptoms with a healthcare "
                "professional. No supported common condition matched this entry."
            ),
            "condition": "General",
            "source": None,
        })

    # -------- sources -----------------------------------------------------
    sources: dict[str, dict] = {}
    for group in suggestions:
        for source in group.get("sources") or []:
            sources.setdefault(source["source_key"], source)
    for entry in approved_entries:
        for source in _entry_sources(db, entry):
            sources.setdefault(source["source_key"], source)

    patient_safety = {
        "information_used": {
            "age": age,
            "sex": sex,
            "weight_kg": weight_kg,
            "allergies_provided": bool(ctx["allergies_text"]),
            "existing_conditions_provided": bool(ctx["conditions_text"]),
            "current_medications_provided": bool(ctx["medications_text"]),
            "pregnancy_status_provided": ctx["pregnant"] is not None,
            "breastfeeding_status_provided": ctx["breastfeeding"] is not None,
            "liver_status_provided": ctx["liver_problems"] is not None,
            "kidney_status_provided": ctx["kidney_problems"] is not None,
        },
        "missing_information": [],
        "note": (
            "Only the information you provided was used. Missing information "
            "was not estimated, and no medicine is recommended when suitability "
            "cannot be assessed."
        ),
    }
    seen_missing: set[str] = set()
    for item in (medicine_block["options"] + medicine_block["not_assessed"]
                 + medicine_block["not_suggested"]):
        for gap in item.get("missing_information") or []:
            if gap["field"] in seen_missing:
                continue
            seen_missing.add(gap["field"])
            patient_safety["missing_information"].append(gap)

    if emergency["required"]:
        disclaimer = (
            "This check suggests a possibly urgent situation. Do not wait - "
            "seek urgent or emergency professional care now (India: 108). "
            "MediMind does not provide prescriptions."
        )
    else:
        disclaimer = (
            "These are general healthcare suggestions and limited medicine "
            "information - not a diagnosis and not a prescription. Medicine "
            "entries appear only after clinical review. Always confirm "
            "suitability, dose and duration with a doctor or pharmacist."
        )

    limitations = [
        "Only five common conditions are supported; other conditions are not covered.",
        "Healthcare suggestions are personalized only from the details you supply; missing details are reported, not assumed.",
        "Medicine information is limited to approved generic entries and is not a prescription.",
        "No dose or duration is generated; dosing always requires professional advice.",
        "Allergy, contraindication and interaction checks use only the information provided.",
        "Red-flag rules are screening aids and do not replace professional triage.",
    ]

    return {
        # A. healthcare suggestions FIRST (dict order is preserved in JSON)
        "emergency_first": True,
        "emergency": emergency,
        "recognized_symptoms": symptoms,
        "matched_conditions": matched,
        "healthcare_suggestions": suggestions,
        "personalized_advice": personalization["advice"],
        "personalization": personalization,
        "medicine_guidance": medicine_block,
        "when_to_consult_doctor": when_to_consult,
        "sources": list(sources.values()),
        "patient_safety": patient_safety,
        "dosage_policy": DOSAGE_POLICY,
        "not_a_prescription": True,
        "disclaimer": disclaimer,
        "limitations": limitations,
        "engine_version": ENGINE_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


__all__ = [
    "assess",
    "match_conditions",
    "healthcare_suggestions",
    "evaluate_medicine",
    "build_safety_context",
    "build_personalization",
    "parse_duration_days",
    "validate_medicine_entry",
    "ENGINE_VERSION",
    "DOSAGE_POLICY",
]
