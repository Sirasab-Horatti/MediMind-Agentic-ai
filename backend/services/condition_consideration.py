"""MediMind 13.6 - patient-facing condition consideration block.

This module turns the *already authorized* gate result into a compact,
plain-language block that the result circle and the "why" section render
verbatim. It never names a condition the gate did not authorize, never
produces a probability, and never shows the ML model's output.

Evidence strength is qualitative only:
    STRONG   - confirmed positive test or approved rule with independent corroboration
    LIMITED  - reviewed profile pattern or approved rule without full corroboration
    INSUFFICIENT - no authorization (abstention)
"""

from __future__ import annotations

from backend.services import assessment_gate

ENGINE_VERSION = "condition-consideration-13.8"

STRENGTH_STRONG = "strong"
STRENGTH_MODERATE = "moderate"
STRENGTH_LIMITED = "limited"
STRENGTH_INSUFFICIENT = "insufficient"

STRENGTH_LABELS = {
    STRENGTH_STRONG: "Strong supporting evidence",
    STRENGTH_MODERATE: "Moderate supporting evidence",
    STRENGTH_LIMITED: "Limited supporting evidence",
    STRENGTH_INSUFFICIENT: "Insufficient evidence",
}

STRENGTH_MEANING = {
    STRENGTH_STRONG: (
        "A reported positive test or two or more clinically approved rules "
        "covering independent findings point towards this condition. It is "
        "still a possibility, not a diagnosis."
    ),
    STRENGTH_MODERATE: (
        "A clinically approved rule or a reviewed profile pattern matches "
        "several characteristic findings, but the evidence is not fully "
        "corroborated. Further assessment is needed."
    ),
    STRENGTH_LIMITED: (
        "Some reviewed evidence is consistent with this condition, but too "
        "few independent findings are present to rely on it. Further "
        "assessment is needed."
    ),
    STRENGTH_INSUFFICIENT: (
        "The available information is not sufficient to name a condition "
        "honestly, so none is shown."
    ),
}


def _text(value) -> str:
    return (value or "").strip() if not isinstance(value, str) else value.strip()


def _dedupe(items) -> list[str]:
    seen = set()
    output = []
    for item in items or []:
        text = _text(item)
        key = text.lower()
        if not text or key in seen:
            continue
        seen.add(key)
        output.append(text)
    return output


def evidence_strength_for(gate: dict | None, condition: dict | None,
                          clinical: dict | None = None) -> dict:
    """Derive a qualitative evidence-strength label from the gate result only."""
    gate = gate or {}
    condition = condition or {}
    routes = (gate.get("authorization") or {}).get("routes") or []
    routes = routes or (condition.get("authorization_routes") or [])
    review = condition.get("review") or {}

    approved = int(review.get("approved_rules") or 0)
    characteristic = len(condition.get("supporting_findings") or [])

    if not condition or not routes:
        level = STRENGTH_INSUFFICIENT
    elif assessment_gate.ROUTE_TEST in routes:
        level = STRENGTH_STRONG
    elif assessment_gate.ROUTE_RULE in routes:
        level = STRENGTH_STRONG if approved >= 2 else STRENGTH_MODERATE
    elif assessment_gate.ROUTE_PROFILE_PATTERN in routes:
        level = STRENGTH_MODERATE if characteristic >= 3 else STRENGTH_LIMITED
    else:
        level = STRENGTH_INSUFFICIENT

    # Drivers - plain-language reasons, only from reviewed evidence.
    drivers = []
    if assessment_gate.ROUTE_TEST in routes:
        drivers.append(
            "A reported positive test result or abnormal matching laboratory "
            "value supports this consideration.")
    if review.get("approved_rules", 0) > 0:
        drivers.append(
            f"{review['approved_rules']} clinically approved discriminating "
            "rule(s) support it."
        )
    if condition.get("supporting_findings"):
        drivers.append(
            "Supporting findings: " + ", ".join(condition["supporting_findings"][:6]) + "."
        )
    if condition.get("authorization_route") == assessment_gate.ROUTE_PROFILE_PATTERN:
        drivers.append(
            "A clinically reviewed condition profile matches several characteristic findings."
        )
    if not drivers:
        drivers.append("No reviewed evidence authorizes a condition name.")

    return {
        "level": level,
        "label": STRENGTH_LABELS[level],
        "meaning": STRENGTH_MEANING[level],
        "drivers": drivers,
        "numeric_probability": None,
        "calibrated_probability_shown": False,
        "not_a_probability": True,
        "not_a_diagnosis": True,
        "confidence_note": (
            "No percentage is shown. The statistical model's confidence is not "
            "clinically calibrated, so MediMind reports qualitative evidence "
            "strength instead."
        ),
    }


def why_considered(clinical: dict | None, gate: dict | None,
                   condition: dict | None) -> dict:
    """Build the patient-facing 'why this condition was considered' block."""
    clinical = clinical or {}
    gate = gate or {}
    condition = condition or {}
    evidence = clinical.get("evidence_assessment") or {}
    context = evidence.get("context_used") or clinical.get("context_used") or {}
    collected = gate.get("information_collected") or {}

    supporting_symptoms = _dedupe(condition.get("supporting_findings") or [])
    characteristic = _dedupe(condition.get("supporting_findings") or [])
    risk_factors = []
    for item in collected.get("conditions_reported") or []:
        risk_factors.append(f"Reported condition: {item}")
    for item in (context.get("medications") or []):
        risk_factors.append(f"Medication: {item}")
    # Risk factors from the gate's collected block are strings already.
    risk_reported = collected.get("conditions_reported") or []
    risk_factors = _dedupe(risk_reported + (context.get("conditions") or []))

    exposures = _dedupe(collected.get("exposures_reported") or context.get("exposures") or [])
    tests = _dedupe(collected.get("test_results_reported") or context.get("test_results_reported") or [])
    contradictory = _dedupe(condition.get("not_supporting_findings") or [])
    missing = _dedupe(condition.get("missing_information") or [] + (gate.get("missing_information") or []))

    # Plain-language summary of the reasoning.
    parts = []
    if supporting_symptoms:
        parts.append(
            "Supporting symptoms you reported: " + ", ".join(supporting_symptoms[:6]) + "."
        )
    if risk_factors:
        parts.append("Relevant history you reported: " + ", ".join(risk_factors[:4]) + ".")
    if exposures:
        parts.append("Relevant exposure information: " + ", ".join(exposures[:4]) + ".")
    if tests:
        parts.append("Confirmed or reported test results: " + ", ".join(tests[:4]) + ".")
    if contradictory:
        parts.append("Findings that do not fit: " + ", ".join(contradictory[:4]) + ".")
    if missing:
        parts.append("Information still missing: " + ", ".join(missing[:4]) + ".")
    if not parts:
        parts.append("No additional supporting detail was available.")

    return {
        "supporting_symptoms": supporting_symptoms,
        "characteristic_findings": characteristic,
        "risk_factors": risk_factors,
        "exposures": exposures,
        "confirmed_tests": tests,
        "contradictory_findings": contradictory,
        "missing_information": missing,
        "plain_language": " ".join(parts),
    }


def alternatives(clinical: dict | None, condition: dict | None) -> list[dict]:
    """Other conditions considered, without authorizing them for display."""
    clinical = clinical or {}
    evidence = clinical.get("evidence_assessment") or {}
    candidates = evidence.get("possible_conditions") or []
    lead_id = (condition or {}).get("icd11_code")
    lead_name = (condition or {}).get("name")
    out = []
    for row in candidates:
        name = row.get("canonical_name")
        if not name or name == lead_name:
            continue
        # Only surface a short, non-frightening note; names are shown as
        # "also considered" but are clearly not authorized diagnoses.
        diff = ""
        discs = row.get("differential_considerations") or []
        if discs:
            diff = discs[0].get("distinguishing_features") or ""
        out.append({
            "name": name,
            "authorized_for_display": False,
            "note": (
                "Another condition was considered. It is not authorized as a "
                "patient-facing diagnosis."
            ),
            "distinguishing_note": diff,
        })
        if len(out) >= 2:
            break
    return out


def uncertainty(clinical: dict | None, gate: dict | None,
                condition: dict | None) -> dict:
    """What is still unknown, contradictory or alternative - explicitly."""
    clinical = clinical or {}
    gate = gate or {}
    condition = condition or {}
    evidence = clinical.get("evidence_assessment") or {}
    missing = _dedupe(
        list(condition.get("missing_information") or [])
        + list(gate.get("missing_information") or []))
    contradictory = _dedupe(
        list(condition.get("not_supporting_findings") or [])
        + list(condition.get("contradicting_findings") or []))
    sections = condition.get("profile_sections") or {}
    contradiction_section = (
        (sections.get("CONTRADICTORY_FINDINGS") or {}).get("items") or [])
    other = [
        row.get("canonical_name")
        for row in evidence.get("possible_conditions") or []
        if row.get("canonical_name") and row.get("canonical_name") != condition.get("name")
    ][:3]
    stages = list(condition.get("documented_stages") or [])
    stage_note = None
    if stages:
        stage_note = (
            "The documented features for this condition span the following "
            "stages: " + ", ".join(stage.lower() for stage in stages) + ". "
            "The stage of your illness has not been confirmed."
        )
    return {
        "missing_information": missing[:6],
        "contradictory_findings": contradictory[:5],
        "documented_contradictions": list(contradiction_section)[:5],
        "other_possibilities": other,
        "stage_note": stage_note,
        "note": (
            "Missing information is not treated as an absent symptom. A "
            "contradiction is why this remains a possibility rather than a "
            "conclusion."
        ),
    }


def build(clinical: dict | None, gate: dict | None) -> dict | None:
    gate = gate or {}
    condition = gate.get("condition")
    if not condition:
        return None
    strength = evidence_strength_for(gate, condition, clinical)
    detail = list(condition.get("characteristic_findings_detail") or [])
    return {
        "engine_version": ENGINE_VERSION,
        "condition_name": condition.get("name"),
        "common_name": condition.get("common_name"),
        "icd11_code": condition.get("icd11_code"),
        "assessment_status": gate.get("status") or "POSSIBLE_CONDITION",
        "evidence_strength": strength,
        "why": why_considered(clinical, gate, condition),
        "uncertainty": uncertainty(clinical, gate, condition),
        "characteristic_findings": detail[:8],
        "highly_discriminating_findings": list(
            condition.get("highly_discriminating_findings") or []),
        "alternatives": alternatives(clinical, condition),
        "caveat": condition.get("caveat") or (
            "This condition is one possible explanation for the symptoms you "
            "reported. It is not a confirmed diagnosis."
        ),
        "not_a_diagnosis": True,
        "no_probability": True,
    }
