"""
MediMind 13.0 - the single patient-facing assessment gate.

Every patient-facing condition name must pass through :func:`evaluate`.
It consumes the structured evidence assessment produced by
``clinical_intelligence.assess`` (which composes the 11.0
``evidence_reasoning`` engine) and decides one of four things:

    EMERGENCY                 - warning signs override the normal workflow
    NEEDS_MORE_INFORMATION    - ordinary follow-up questions can still help
    INSUFFICIENT_INFORMATION  - the assessment is final and cannot name a
                                condition honestly
    POSSIBLE_CONDITION        - an authorization route below is satisfied and
                                exactly one condition may be presented as a
                                possibility

13.0 adds a third, deliberately narrow route to a possible condition. A
positive diagnostic test is no longer mandatory, but nothing unreviewed can
replace it:

  REPORTED_TEST
      A patient-reported positive test (fresh, not contradicted) is direct
      evidence. Still a possibility, never a diagnosis.

  CLINICALLY_APPROVED_RULE
      At least one APPROVED discriminating rule supports a strong/moderate
      fit, with no contradiction and a distinguishable differential.

  REVIEWED_PROFILE_PATTERN
      The condition's clinical profile has been APPROVED by a verified
      reviewer, AND at least two characteristic findings are present, AND at
      least two independent evidence categories agree (symptoms plus risk
      factor / exposure / duration / laboratory or test evidence), AND age
      and duration are known, AND important contradictions are absent, AND
      the differential is distinguishable.

What never authorizes a condition, in any route:

  * the ML model's top class (it is not an input to the decision);
  * a high symptom count, or common/shared symptoms alone;
  * a single risk factor or exposure;
  * a rule that is still PENDING_REVIEW, REJECTED or RETIRED;
  * a stale, unconfirmed, unreadable or contradicted report;
  * a differential the evidence cannot separate.

When the gate does not authorize a condition, no condition name is returned
at all. The result always explains what is known, what is missing and why the
system is or is not confident enough to name a possibility.
"""

from __future__ import annotations

from backend.services import patient_guidance
from backend.services.followup_engine import normalise_symptoms

ENGINE_VERSION = "assessment-gate-13.8"

STATUS_EMERGENCY = "EMERGENCY"
STATUS_NEEDS_MORE_INFORMATION = "NEEDS_MORE_INFORMATION"
STATUS_INSUFFICIENT_INFORMATION = "INSUFFICIENT_INFORMATION"
STATUS_POSSIBLE_CONDITION = "POSSIBLE_CONDITION"

ROUTE_TEST = "REPORTED_TEST"
ROUTE_RULE = "CLINICALLY_APPROVED_RULE"
ROUTE_PROFILE_PATTERN = "REVIEWED_PROFILE_PATTERN"

# Exact patient-facing wording. Kept in one place so the UI, the API and the
# documented evaluation cannot drift apart.
NEEDS_MORE_HEADLINE = "Let's understand your symptoms better"
NEEDS_MORE_MESSAGE = (
    "These symptoms can occur in several different health conditions. We need "
    "some additional information before we can provide a meaningful "
    "assessment."
)
NEEDS_MORE_NEXT_ACTION = (
    "Answer the follow-up questions below, or share a recent medical report "
    "if you have one. You can skip any question you cannot answer."
)

INSUFFICIENT_HEADLINE = "Insufficient Information for a Reliable Assessment"
INSUFFICIENT_MESSAGE = (
    "Based on the information you have provided, MediMind cannot reliably "
    "identify which condition may be responsible for your symptoms. This does "
    "not mean that something serious is present.\n\n"
    "Several health conditions can produce similar symptoms. Additional "
    "clinical evaluation or diagnostic investigations may be required.\n\n"
    "Please consult a qualified healthcare professional for proper assessment."
)
INSUFFICIENT_NEXT_ACTION = (
    "Continue with the assessment questions if any remain, or consult a "
    "qualified healthcare professional. If your symptoms worsen, seek care "
    "promptly."
)

POSSIBLE_HEADLINE = "Clinical Assessment - Possible Condition"
POSSIBLE_NEXT_ACTION = (
    "Discuss this possibility with a qualified healthcare professional. They "
    "can examine you, arrange any appropriate investigations and confirm or "
    "exclude it. This is not a diagnosis."
)

EMERGENCY_HEADLINE = "Urgent medical attention may be needed"
EMERGENCY_MESSAGE = (
    "Some of the information you provided describes warning signs that need "
    "prompt professional assessment. Do not wait for the rest of the "
    "assessment - seek urgent or emergency medical care now (India: 108)."
)

# General safety net shown with an abstention. These are widely taught
# emergency warning signs, not condition-specific claims.
WARNING_SIGNS = [
    "Difficulty breathing, or severe shortness of breath",
    "Chest pain or pressure, or fainting",
    "Confusion, a seizure, or unusual drowsiness",
    "A sudden, severe headache, or a headache with neck stiffness",
    "A fever with a rash that does not fade when pressed",
    "Unable to keep fluids down, or signs of dehydration",
    "Symptoms that are rapidly getting worse",
]

DISCLAIMER = (
    "MediMind provides decision support from curated, cited knowledge and the "
    "information you supplied. It is not a medical diagnosis, does not replace "
    "professional assessment, and never generates a treatment plan."
)

_STRONG_FIT = ("strong", "moderate")
_EVIDENCE_STATUSES = (
    "MOST_CONSISTENT_CONSIDERATION", "TEST_SUPPORTED_CONSIDERATION",
)
_REPORTABLE_PROFILE = "APPROVED"


def _text(value) -> str:
    return (value or "").strip()


def _check(check_id: str, label: str, passed: bool, detail: str,
           required: bool = True) -> dict:
    return {
        "id": check_id,
        "label": label,
        "passed": bool(passed),
        "required": bool(required),
        "detail": detail,
    }


def _profile_sections(clinical: dict, disease_id) -> dict:
    """Curated early/advanced/duration/age/exposure context for the lead.

    Read from the already-computed candidate list; nothing is inferred here.
    """
    for row in clinical.get("possible_conditions") or []:
        if row.get("disease_id") == disease_id:
            return dict(row.get("profile_sections") or {})
    return {}


def _leading_row(evidence: dict) -> dict | None:
    """Resolve the leading candidate row (with its review provenance)."""
    leading = evidence.get("leading_consideration")
    if not leading:
        return None
    candidates = evidence.get("possible_conditions") or []
    for row in candidates:
        if row.get("disease_id") == leading.get("disease_id"):
            return row
    name = _text(leading.get("canonical_name")).lower()
    for row in candidates:
        if _text(row.get("canonical_name")).lower() == name:
            return row
    return None


def _symptom_phrase(symptoms: list[str]) -> str:
    """Readable list of the reported symptoms for the opening message.

    Uses the same de-duplication as the question engine, so "fever" and
    "mild fever" are shown once rather than twice.
    """
    cleaned = [
        _text(item).capitalize()
        for item in normalise_symptoms(list(symptoms or [])) if _text(item)
    ]
    cleaned = list(dict.fromkeys(cleaned))[:4]
    if not cleaned:
        return ""
    if len(cleaned) == 1:
        return cleaned[0]
    return ", ".join(cleaned[:-1]) + " and " + cleaned[-1]


def _dedupe(items) -> list[str]:
    seen: set[str] = set()
    output: list[str] = []
    for item in items or []:
        text = _text(item)
        key = text.lower()
        if not text or key in seen:
            continue
        seen.add(key)
        output.append(text)
    return output


def _missing_information(clinical: dict, evidence: dict) -> list[str]:
    """Merge the engine's gaps with the gate's own, without duplicates."""
    missing = [str(item) for item in clinical.get("missing_information") or []
               if _text(item)]
    context = evidence.get("context_used") or clinical.get("context_used") or {}

    def covered(*keywords: str) -> bool:
        return any(all(key in item.lower() for key in keywords) for item in missing)

    if not context.get("age_provided") and not covered("age"):
        missing.insert(0, "Age was not provided.")
    if not context.get("duration_provided") and not covered("duration"):
        missing.append("How long the symptoms have lasted was not provided.")
    if not context.get("severity") and not covered("severity"):
        missing.append("Symptom severity was not provided.")
    if context.get("sex_provided") is False and not covered("sex"):
        missing.append("Sex was not provided (some risk factors are sex-specific).")
    if context.get("medical_history_provided") is False and not covered("history"):
        missing.append("Medical and family history were not provided.")
    return _dedupe(missing)


def _collected(clinical: dict, evidence: dict) -> dict:
    context = evidence.get("context_used") or clinical.get("context_used") or {}
    return {
        "age": context.get("age") if "age" in context else context.get("age_provided"),
        "age_provided": bool(context.get("age_provided")),
        "sex_provided": bool(context.get("sex_provided")),
        "severity": context.get("severity"),
        "duration_provided": bool(context.get("duration_provided")),
        "exposures_reported": list(context.get("exposures") or []),
        "explicit_negative_findings": list(
            context.get("explicit_negative_findings") or []),
        "test_results_reported": list(context.get("test_results_reported") or []),
        "conditions_reported": list(context.get("conditions") or []),
        "medications_reported": list(context.get("medications") or []),
        "allergies_reported": list(context.get("allergies") or []),
        "previous_diagnoses_reported": list(
            context.get("previous_diagnoses") or []),
        "prior_reports_used": int(context.get("prior_reports_used") or 0),
        "pregnancy_provided": bool(context.get("pregnancy_provided")),
        "medical_history_provided": bool(context.get("medical_history_provided")),
        "laboratory_values_reported": list(
            (clinical.get("context_used") or {}).get("lab_values_provided") or []),
        "note": (
            "Only information you explicitly provided is used. A question you "
            "skipped stays unknown and is never treated as an absent symptom."
        ),
    }


def _explanation(*, status: str, clinical: dict, evidence: dict, collected: dict,
                 supporting: list[str], conflicts: list[str], missing: list[str],
                 routes: list[str], blocked: list[str], condition) -> dict:
    """Plain-language account of the decision. Never a probability."""
    context = evidence.get("context_used") or clinical.get("context_used") or {}
    provided = []
    symptoms = list(
        (clinical.get("recognized_symptoms") or {}).get("canonical") or [])
    if symptoms:
        provided.append("Symptoms: " + ", ".join(symptoms[:8]) + ".")
    if collected.get("age_provided") and context.get("age") is not None:
        provided.append(f"Age: {context.get('age')}.")
    if collected.get("duration_provided"):
        days = context.get("duration_days")
        provided.append(
            f"Symptom duration: {days} day(s)." if days is not None
            else "Symptom duration was reported in general terms.")
    if collected.get("severity"):
        provided.append(f"Reported severity: {collected.get('severity')}.")
    if collected.get("conditions_reported"):
        provided.append("Existing conditions: "
                        + ", ".join(collected["conditions_reported"]) + ".")
    if collected.get("medications_reported"):
        provided.append("Medications: "
                        + ", ".join(collected["medications_reported"]) + ".")
    if collected.get("allergies_reported"):
        provided.append("Allergies: "
                        + ", ".join(collected["allergies_reported"]) + ".")
    if collected.get("exposures_reported"):
        provided.append("Exposures: "
                        + ", ".join(collected["exposures_reported"]) + ".")
    if collected.get("test_results_reported"):
        provided.append("Test results: "
                        + ", ".join(collected["test_results_reported"]) + ".")
    if collected.get("laboratory_values_reported"):
        provided.append(
            "Laboratory values supplied: "
            + ", ".join(collected["laboratory_values_reported"]) + ".")

    corroboration = []
    if supporting:
        corroboration.append(
            "Findings consistent with the leading consideration: "
            + ", ".join(supporting[:6]) + ".")
    if routes:
        labels = {
            ROUTE_TEST: (
                "a reported positive test result or an abnormal laboratory "
                "value matching this condition's documented finding"
            ),
            ROUTE_RULE: "at least one clinically approved discriminating rule",
            ROUTE_PROFILE_PATTERN: (
                "a clinically reviewed condition profile with several "
                "characteristic findings and independent corroborating evidence"
            ),
        }
        corroboration.append(
            "This assessment is supported by "
            + " and ".join(labels[route] for route in routes) + ".")

    if status == STATUS_POSSIBLE_CONDITION and condition:
        statement = (
            f"There is enough reviewed, internally consistent evidence to "
            f"describing {condition['name']} as one possibility worth "
            "professional assessment. The evidence does not establish a "
            "diagnosis and cannot assign a probability."
        )
    elif status == STATUS_EMERGENCY:
        statement = (
            "Warning signs were reported, so the assessment prioritises urgent "
            "care over identifying a condition."
        )
    elif status == STATUS_NEEDS_MORE_INFORMATION:
        statement = (
            "The available evidence is not yet sufficient to name a condition "
            "honestly. Answering the remaining questions could change that."
        )
    else:
        statement = (
            "The available evidence is not sufficient to name a condition "
            "honestly, so none is shown. That is a deliberate abstention, not "
            "a negative result."
        )
        if blocked:
            statement += " " + " ".join(blocked[:3])

    return {
        "information_provided": provided,
        "information_collected": [
            item for item in (
                "Emergency screening was completed.",
                "Follow-up answers were applied to the evidence." if context.get(
                    "answered_questions") else None,
                "A report was used only after your confirmation." if context.get(
                    "report_used") else None,
            ) if item
        ],
        "supporting_evidence": corroboration,
        "conflicting_evidence": conflicts,
        "unknown_information": missing,
        "confidence_statement": statement,
        "authorization_routes": routes,
        "no_numeric_probability": True,
        "not_a_diagnosis": True,
    }


def evaluate(clinical: dict | None, *, final: bool = False) -> dict:
    """Decide whether a patient-facing condition may be named.

    ``final`` distinguishes the mid-workflow state (where questions can still
    help) from the closing assessment (where the answer must be honest about
    insufficient information).
    """
    clinical = clinical or {}
    evidence = clinical.get("evidence_assessment") or {}
    possible = evidence.get("possible_conditions") or []
    leading = evidence.get("leading_consideration")
    lead_row = _leading_row(evidence)
    evidence_status = evidence.get("status")
    test_supported = evidence_status == "TEST_SUPPORTED_CONSIDERATION"
    context = evidence.get("context_used") or clinical.get("context_used") or {}

    review = (lead_row or {}).get("rule_review") or {}
    approved = int(review.get("approved") or 0)
    pending = int(review.get("pending") or 0)
    support_level = _text((lead_row or {}).get("support_level"))
    supporting = _dedupe((lead_row or {}).get("supporting_findings") or [])
    conflicts = list((lead_row or {}).get("evidence_conflicts") or [])
    sources = list((lead_row or {}).get("evidence_sources") or [])
    profile_status = _text((lead_row or {}).get("profile_status"))
    characteristic_count = int(
        (lead_row or {}).get("characteristic_findings_count") or 0)
    categories = set((lead_row or {}).get("evidence_categories") or [])
    approved_categories = set(
        (lead_row or {}).get("approved_categories") or [])
    indistinguishable = evidence.get("indistinguishable_candidates") or []
    report_conflicts = list(clinical.get("report_conflicts") or [])
    test_conflicts = list(clinical.get("test_conflicts") or [])
    all_conflicts = _dedupe(conflicts + [
        str(item.get("note") or item) for item in report_conflicts + test_conflicts])

    urgent = bool(clinical.get("urgent_warning"))
    red_flags = clinical.get("red_flags") or []
    age_provided = bool(context.get("age_provided"))
    duration_provided = bool(context.get("duration_provided"))
    core_context = age_provided and duration_provided

    # ---- authorization routes ------------------------------------------
    routes: list[str] = []
    blocked: list[str] = []
    if test_supported and not all_conflicts:
        routes.append(ROUTE_TEST)
    elif test_supported and all_conflicts:
        blocked.append(
            "The reported test result conflicts with other information, so it "
            "cannot authorize a condition on its own.")

    if (approved >= 1 and support_level in _STRONG_FIT
            and evidence_status == "MOST_CONSISTENT_CONSIDERATION"
            and not all_conflicts):
        # One approved rule alone is not enough. The approved rules themselves
        # must cover two independent evidence categories (for example a symptom
        # plus an exposure). Unreviewed symptom matches cannot corroborate an
        # approved rule, and a single risk factor, symptom or laboratory value
        # can never authorize a leading consideration.
        if approved < 2 or len(approved_categories) < 2:
            blocked.append(
                "An approved rule matched, but the clinically reviewed evidence "
                "covers too few independent findings or categories to name a "
                "condition. Pending rules and raw symptom matches cannot "
                "corroborate it.")
        elif indistinguishable:
            blocked.append(
                "The evidence does not separate the leading condition from "
                "another plausible one.")
        elif not core_context:
            blocked.append(
                "Age and symptom duration are needed before a condition can be "
                "named.")
        else:
            routes.append(ROUTE_RULE)
    elif approved >= 1 and not test_supported:
        if support_level not in _STRONG_FIT:
            blocked.append(
                "The approved rule support for the leading condition is not "
                "strong enough to name it.")
        if evidence_status != "MOST_CONSISTENT_CONSIDERATION":
            blocked.append(
                "The overall evidence status is not a most-consistent "
                "consideration.")
        if all_conflicts:
            blocked.append(
                "Conflicting evidence was found for the leading condition.")

    # Duration and severity describe the episode; they are not independent
    # clinical corroboration. Two symptoms plus a duration must not be enough
    # to name a condition through the reviewed-profile route.
    corroborating_categories = categories - {"duration", "severity"}
    pattern_ok = (
        profile_status == _REPORTABLE_PROFILE
        and support_level in _STRONG_FIT
        and characteristic_count >= 2
        and "symptoms" in categories
        and len(corroborating_categories) >= 2
        and evidence_status == "MOST_CONSISTENT_CONSIDERATION"
        and not all_conflicts
        and not indistinguishable
        and core_context
        and bool(sources)
    )
    if pattern_ok:
        routes.append(ROUTE_PROFILE_PATTERN)
    elif profile_status != _REPORTABLE_PROFILE and approved < 1 and not test_supported:
        if profile_status:
            blocked.append(
                "The condition profile has not been approved by a verified "
                "clinical reviewer, so the documented pattern cannot authorize "
                "a condition.")
        else:
            blocked.append(
                "No clinically reviewed profile or approved rule supports the "
                "leading condition.")

    # ---- A. symptom specificity -------------------------------------
    specificity_ok = bool(
        lead_row and (support_level in _STRONG_FIT or test_supported)
    )
    shared = evidence.get("shared_nonspecific_findings") or []
    specificity_detail = (
        "A reported positive test result provides condition-specific evidence."
        if test_supported else
        (f"Leading candidate support level: {support_level or 'none'}."
         if lead_row else "No candidate reached a reportable support level.")
    )
    if shared and not test_supported:
        specificity_detail += (
            " Shared, non-specific findings: " + ", ".join(shared[:4]) + "."
        )

    # ---- B. breadth of plausible differentials -----------------------
    breadth = _check(
        "differential_breadth",
        "How many conditions share these symptoms",
        bool(lead_row) and not indistinguishable,
        (f"{len(possible)} condition(s) were compared. "
         + (f"{len(indistinguishable)} could not be separated with the current "
            "information." if indistinguishable else
            "The current evidence separates the leading consideration from the others.")),
        required=bool(routes) and ROUTE_TEST not in routes,
    )

    # ---- C. supporting findings --------------------------------------
    supporting_ok = len(supporting) >= 2 or test_supported
    c = _check(
        "supporting_findings",
        "Supporting clinical findings",
        supporting_ok,
        (f"{len(supporting)} documented finding(s) support the leading "
         "candidate." if supporting else "No documented finding supports it."),
    )

    # ---- D. missing patient information ------------------------------
    core_missing = [item for item in _missing_information(clinical, evidence)
                    if item.startswith(("Age", "How long"))]
    d = _check(
        "missing_information",
        "Important patient information",
        not core_missing,
        ("Age and symptom duration are both known." if not core_missing
         else " ".join(core_missing)),
        required=bool(routes) and ROUTE_TEST not in routes,
    )

    # ---- E. contradicting findings -----------------------------------
    e = _check(
        "contradictions",
        "Findings against the leading candidate",
        not all_conflicts,
        ("No documented contradiction was found." if not all_conflicts
         else "Conflicting evidence: " + ", ".join(all_conflicts[:4]) + "."),
    )

    # ---- F. history and risk factors ---------------------------------
    risk = (lead_row or {}).get("matched_risk_factors") or []
    f = _check(
        "risk_factors",
        "Reported history and risk factors",
        bool(risk),
        (f"{len(risk)} documented risk factor(s) match what you reported."
         if risk else "No documented risk factor was matched (this is not negative evidence)."),
        required=False,
    )

    # ---- G. exposure information -------------------------------------
    exposures = list(context.get("exposures") or [])
    g = _check(
        "exposure",
        "Exposure information",
        bool(exposures),
        ("Exposures reported: " + ", ".join(exposures) + "." if exposures
         else "No exposure information was reported."),
        required=False,
    )

    # ---- H. diagnostic evidence --------------------------------------
    tests = list(context.get("test_results_reported") or [])
    h = _check(
        "diagnostic_evidence",
        "Diagnostic evidence",
        bool(tests),
        ("Test results supplied: " + ", ".join(tests) + "." if tests
         else "No diagnostic test result was supplied."),
        required=False,
    )

    # ---- I. source quality -------------------------------------------
    i = _check(
        "source_quality",
        "Evidence source quality",
        bool(sources),
        (f"{len(sources)} cited source(s) support the documented relationships."
         if sources else "No cited source backs the leading candidate."),
    )

    # ---- J. reviewed evidence ----------------------------------------
    reviewed_ok = bool(routes)
    if ROUTE_TEST in routes:
        reviewed_detail = "A reported positive test result supports this consideration."
    elif ROUTE_RULE in routes:
        reviewed_detail = f"{approved} clinically approved discriminating rule(s) support it."
    elif ROUTE_PROFILE_PATTERN in routes:
        reviewed_detail = (
            "The condition profile is clinically approved, and the pattern is "
            f"supported by {characteristic_count} characteristic finding(s) "
            "plus independent corroborating evidence."
        )
    else:
        reviewed_detail = (
            f"{pending} rule(s) are documented but still await local clinical "
            "review, and the condition profile is not approved, so they cannot "
            "authorize a named condition."
        )
    j = _check(
        "reviewed_evidence",
        "Clinically reviewed evidence",
        reviewed_ok,
        reviewed_detail,
    )

    # ---- K. independent corroboration --------------------------------
    k = _check(
        "independent_evidence",
        "Independent pieces of supporting evidence",
        len(corroborating_categories) >= 2,
        ("Evidence categories: " + ", ".join(sorted(corroborating_categories)) + "."
         if corroborating_categories else "No independent evidence category was identified."),
        required=ROUTE_PROFILE_PATTERN in routes and ROUTE_RULE not in routes
        and ROUTE_TEST not in routes,
    )

    # ---- L. patient context ------------------------------------------
    l = _check(
        "patient_context",
        "Patient context for this consideration",
        core_context,
        ("Age and symptom duration are known." if core_context
         else "Age and symptom duration are required for this route."),
        required=ROUTE_PROFILE_PATTERN in routes and ROUTE_TEST not in routes,
    )

    checks = [
        _check("specificity", "Symptom specificity", specificity_ok,
               specificity_detail),
        breadth, c, d, e, f, g, h, i, j, k, l,
    ]
    required_ok = all(item["passed"] for item in checks if item["required"])
    status_ok = evidence_status in _EVIDENCE_STATUSES
    authorized = bool(
        routes and required_ok and status_ok and leading and lead_row)

    missing = _missing_information(clinical, evidence)
    collected = _collected(clinical, evidence)

    # ---- status ------------------------------------------------------
    if urgent:
        status = STATUS_EMERGENCY
    elif authorized:
        status = STATUS_POSSIBLE_CONDITION
    elif not final:
        status = STATUS_NEEDS_MORE_INFORMATION
    else:
        status = STATUS_INSUFFICIENT_INFORMATION

    symptoms = list(
        (clinical.get("recognized_symptoms") or {}).get("canonical") or []
    )

    condition = None
    if authorized:
        condition = {
            "name": lead_row.get("canonical_name"),
            "common_name": lead_row.get("common_name"),
            "icd11_code": lead_row.get("icd11_code"),
            "support_level": support_level,
            "why_considered": (
                _text(leading.get("basis"))
                if test_supported or not _text(evidence.get("explanation"))
                else (_text(leading.get("basis")) + " "
                      + _text(evidence.get("explanation"))).strip()
            ),
            "supporting_findings": supporting,
            "not_supporting_findings": _dedupe(
                lead_row.get("not_supporting_findings") or []),
            "missing_information": _dedupe(
                lead_row.get("missing_critical_information") or []),
            "investigations": list(lead_row.get("investigations") or []),
            "sources": sources,
            "authorization_route": routes[0] if routes else None,
            "authorization_routes": routes,
            "review": {
                "approved_rules": approved,
                "pending_rules": pending,
                "profile_status": profile_status or None,
                "reviewed": bool(
                    ROUTE_RULE in routes or ROUTE_PROFILE_PATTERN in routes),
            },
            "caveat": _text(leading.get("caveat")),
            "evidence_strength": None,
            # 13.8 - what the curated profile says about presentation stage,
            # and which documented features are most discriminating. Both are
            # read from stored rows; neither is generated here.
            "characteristic_findings_detail": list(
                lead_row.get("characteristic_findings_detail") or []),
            "highly_discriminating_findings": list(
                lead_row.get("highly_discriminating_findings") or []),
            "documented_stages": list(lead_row.get("documented_stages") or []),
            "contradicting_findings": list(
                lead_row.get("contradicting_findings") or []),
            "profile_sections": _profile_sections(
                clinical, lead_row.get("disease_id")),
        }

    if status == STATUS_EMERGENCY:
        headline = EMERGENCY_HEADLINE
        message = EMERGENCY_MESSAGE
        next_action = (
            "Seek urgent or emergency care now. Do not wait to finish the "
            "assessment or upload a report."
        )
    elif status == STATUS_POSSIBLE_CONDITION:
        headline = POSSIBLE_HEADLINE
        message = (
            f"Based on the information provided, {condition['name']} is one "
            "condition that may be worth discussing with a healthcare "
            "professional."
        )
        next_action = POSSIBLE_NEXT_ACTION
    elif status == STATUS_NEEDS_MORE_INFORMATION:
        headline = NEEDS_MORE_HEADLINE
        listed = _symptom_phrase(symptoms)
        message = (
            f"{listed} can occur in several different health conditions. We "
            "need some additional information before we can provide a "
            "meaningful assessment."
        ) if listed else NEEDS_MORE_MESSAGE
        next_action = NEEDS_MORE_NEXT_ACTION
    else:
        headline = INSUFFICIENT_HEADLINE
        message = INSUFFICIENT_MESSAGE
        next_action = INSUFFICIENT_NEXT_ACTION

    if condition is not None:
        from backend.services import condition_consideration
        condition["evidence_strength"] = (
            condition_consideration.evidence_strength_for(
                {"status": status,
                 "authorization": {"routes": routes}},
                condition, clinical))

    explanation = _explanation(
        status=status, clinical=clinical, evidence=evidence, collected=collected,
        supporting=supporting, conflicts=all_conflicts, missing=missing,
        routes=routes, blocked=blocked, condition=condition,
    )

    # 13.4 - patient-friendly guidance is built from the same evidence and the
    # final gate decision. It never names a condition the gate did not
    # authorize, and it never replaces or relaxes the gate.
    guidance = patient_guidance.build(
        clinical,
        gate={
            "status": status,
            "condition": condition,
            "missing_information": missing,
        },
        final=final,
    )

    return {
        "engine_version": ENGINE_VERSION,
        "status": status,
        "headline": headline,
        "patient_message": message,
        "next_action": next_action,
        "urgent": urgent,
        "red_flag_messages": [
            _text(flag.get("message")) for flag in red_flags
            if _text(flag.get("message"))
        ][:4],
        # The key is absent unless the gate authorized exactly one condition.
        **({"condition": condition} if condition is not None else {}),
        "symptoms_provided": symptoms,
        "information_collected": collected,
        "missing_information": missing,
        "checks": checks,
        "required_checks_passed": required_ok,
        "authorization": {
            "authorized": authorized,
            "routes": routes,
            "primary_route": routes[0] if routes else None,
            "blocked_by": _dedupe(blocked),
            "policy": (
                "A condition is named only through a reported positive test "
                "or abnormal matching laboratory value, an approved "
                "discriminating rule, or a clinically approved profile "
                "pattern with independent corroboration. Only "
                "characteristic-level documented relationships can form the "
                "pattern (shared or associated symptoms are weighed as weak "
                "evidence), a curated contradiction blocks the pattern, and "
                "duration or severity alone is never independent "
                "corroboration. Unreviewed rules, generic symptoms and model "
                "confidence never authorize a condition."
            ),
        },
        "explanation": explanation,
        "condition_consideration": (
            None if condition is None else __import__(
                "backend.services.condition_consideration", fromlist=["build"]).build(
                clinical, {"status": status, "condition": condition,
                           "missing_information": missing, "authorization": {"routes": routes}})
        ),
        "patient_guidance": guidance,
        "warning_signs": list(WARNING_SIGNS),
        "next_steps": (
            [next_action]
            if status != STATUS_INSUFFICIENT_INFORMATION else [
                "Contact a qualified healthcare professional for an examination.",
                "Ask which investigations, if any, are appropriate for your symptoms.",
                "Keep a note of new or worsening symptoms to share with them.",
            ]
        ),
        "model_transparency": {
            "top_match_withheld": True,
            "available": bool((clinical.get("model") or {}).get("available")),
            "note": (
                "The ML model's highest-scoring class is kept for internal "
                "evaluation only. It is not an input to this decision and is "
                "never shown as a patient-facing condition."
            ),
        },
        "limitations": [
            "This is decision support, not a diagnosis or a treatment plan.",
            "Evidence rules and symptom relationships still awaiting local "
            "clinical review can inform questions and ranking but cannot "
            "authorize a named condition.",
            "The curated knowledge base covers a limited set of conditions; a "
            "missing match is not reassurance.",
            "Missing information is never imputed or treated as an absent finding.",
            "No numerical probability is produced or shown.",
        ],
        "disclaimer": DISCLAIMER,
    }


__all__ = [
    "evaluate",
    "ENGINE_VERSION",
    "STATUS_EMERGENCY",
    "STATUS_NEEDS_MORE_INFORMATION",
    "STATUS_INSUFFICIENT_INFORMATION",
    "STATUS_POSSIBLE_CONDITION",
    "ROUTE_TEST",
    "ROUTE_RULE",
    "ROUTE_PROFILE_PATTERN",
    "WARNING_SIGNS",
]
