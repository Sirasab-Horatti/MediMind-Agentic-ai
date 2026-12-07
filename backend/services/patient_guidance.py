"""
MediMind 13.4 - patient-friendly guidance layer.

This module separates two questions that used to be answered together:

    1. May this system name a condition?      -> assessment_gate (unchanged)
    2. What can we usefully tell the patient? -> this module

The gate still decides whether a condition name may be shown. This module
never names a condition on its own. It turns the *same* structured evidence
into a calm, plain-language result with six sections:

    1. Your symptom summary
    2. Preliminary assessment (one of four presentation categories)
    3. What this may mean
    4. What you can do now (general self-care)
    5. When to seek medical attention
    6. Important limitations

Hard rules enforced here:

  * emergency screening wins: urgent guidance is never delayed by questions;
  * a condition name is echoed only when the gate authorized it;
  * "mild / low concern" is used only when the warning-sign screen was
    actually answered AND no warning sign was reported - never because
    nothing was asked;
  * no medicine, dose, duration or prescription is generated;
  * missing information is stated, never assumed;
  * no probability, and no promise that symptoms will settle in a set time.
"""

from __future__ import annotations

import re

from backend.services.followup_engine import normalise_symptoms, symptom_clusters

ENGINE_VERSION = "patient-guidance-13.8"

CATEGORY_MILD = "MILD_LOW_CONCERN"
CATEGORY_MORE_INFORMATION = "MORE_INFORMATION_NEEDED"
CATEGORY_REVIEW = "MEDICAL_REVIEW_RECOMMENDED"
CATEGORY_URGENT = "URGENT_MEDICAL_ATTENTION"

CATEGORY_LABELS = {
    CATEGORY_MILD: "Mild - low concern",
    CATEGORY_MORE_INFORMATION: "More information needed",
    CATEGORY_REVIEW: "Medical review recommended",
    CATEGORY_URGENT: "Urgent medical attention",
}

# Warning-sign screening has THREE distinct states. They must never be
# collapsed into each other:
#   REPORTED     - a warning sign was reported (escalate);
#   DENIED       - the patient explicitly said no to a warning-sign question;
#   NOT_ASSESSED - nothing was asked, or the question was skipped.
WARNING_REPORTED = "REPORTED"
WARNING_DENIED = "DENIED"
WARNING_NOT_ASSESSED = "NOT_ASSESSED"

WARNING_STATE_LABELS = {
    WARNING_REPORTED: "A warning sign was reported.",
    WARNING_DENIED: "You reported that these warning signs were not present.",
    WARNING_NOT_ASSESSED: (
        "You were not asked about, or did not answer, every warning-sign "
        "question, so the absence of warning signs was not confirmed."
    ),
}

# Canonical findings that make up the emergency screen, with the wording used
# when they are shown back to the patient.
EMERGENCY_FINDINGS = {
    "difficulty breathing": "difficulty breathing",
    "shortness of breath": "shortness of breath",
    "chest pain": "chest pain",
    "confusion": "confusion",
    "neck stiffness": "neck stiffness",
    "bleeding": "unusual bleeding",
    "loss of consciousness": "loss of consciousness",
    "seizures": "a seizure",
    "severe headache": "a sudden or severe headache",
    "severe symptoms": "severe or unusual symptoms that you are worried about",
}

WORSENING_FINDINGS = {"worsening symptoms", "worsening"}

# Reported context that changes how early advice should be sought. ``high``
# means the situation warrants professional review even when symptoms look
# mild; the others raise concern when combined with fever or moderate severity.
RISK_TERMS = [
    ("immunosuppress", "a weakened immune system", True),
    ("chemotherapy", "chemotherapy treatment", True),
    ("cancer", "cancer treatment or history", True),
    ("hiv", "HIV", True),
    ("transplant", "an organ transplant", True),
    ("pregnan", "pregnancy", True),
    ("kidney", "kidney disease", False),
    ("liver", "liver disease", False),
    ("diabetes", "diabetes", False),
    ("asthma", "asthma", False),
    ("copd", "COPD", False),
    ("heart", "heart disease", False),
]

DISCLAIMER = (
    "MediMind gives general guidance from curated, cited information and what "
    "you reported. It is not a diagnosis, does not replace professional "
    "assessment, and never provides a prescription."
)

# General, non-medication self-care. Every item is linked to a source key that
# exists in the clinical source registry; nothing here recommends a medicine.
SELF_CARE_LIBRARY: dict[str, list[dict]] = {
    "general": [
        {
            "text": "Get enough rest and avoid strenuous activity while you are unwell.",
            "reason": "Rest helps most short-term illnesses.",
            "source_key": "nice_cks_common_cold",
        },
        {
            "text": "Drink fluids regularly so your urine stays pale.",
            "reason": "Fever, coughing and a sore throat increase fluid loss.",
            "source_key": "nhs_fever_adults",
        },
        {
            "text": "Keep a note of your temperature and how your symptoms change.",
            "reason": "A clear record helps you notice improvement or worsening.",
            "source_key": "nhs_fever_adults",
        },
    ],
    "fever": [
        {
            "text": "Check your temperature at a similar time each day and write it down.",
            "reason": "A trend is more useful than a single reading.",
            "source_key": "nhs_fever_adults",
        },
        {
            "text": "Do not overdress or pile on heavy blankets if you feel hot.",
            "reason": "This helps your body lose heat safely.",
            "source_key": "nhs_fever_adults",
        },
    ],
    "respiratory": [
        {
            "text": "Warm drinks and a little rest for your voice can ease a cough or sore throat.",
            "reason": "This is simple comfort care, not a treatment for the cause.",
            "source_key": "nice_cks_common_cold",
        },
        {
            "text": "Avoid smoke and other irritants while your cough settles.",
            "reason": "Smoke irritates the airways and can make a cough worse.",
            "source_key": "nice_cks_chest_infection",
        },
    ],
    "headache": [
        {
            "text": "Rest in a quiet room and keep drinking fluids.",
            "reason": "Tiredness and dehydration commonly worsen a headache.",
            "source_key": "nhs_headaches",
        },
        {
            "text": "Eat regular meals and avoid skipping them.",
            "reason": "Missed meals can trigger or worsen a headache.",
            "source_key": "nhs_headaches",
        },
    ],
    "gastrointestinal": [
        {
            "text": "Take small, frequent sips of fluid; an oral rehydration solution is ideal if you have one.",
            "reason": "Vomiting and diarrhoea lose water and salts.",
            "source_key": "who_diarrhoea_fact",
        },
        {
            "text": "Wash your hands with soap after using the toilet and before preparing food.",
            "reason": "This reduces the spread of stomach infections.",
            "source_key": "who_diarrhoea_fact",
        },
    ],
    "urinary": [
        {
            "text": "Drink fluids regularly and do not delay passing urine.",
            "reason": "This is general comfort care for urinary symptoms.",
            "source_key": "nice_cks_uti",
        },
    ],
}

# Advice about when to seek help. These are general review prompts, not
# disease-specific rules or fixed time promises.
WHEN_TO_SEEK_LIBRARY: dict[str, list[dict]] = {
    "general": [
        {
            "text": "If your symptoms are not improving, or you are worried about them.",
            "source_key": "nice_cks_common_cold",
        },
        {
            "text": "If new symptoms develop, or the ones you have become worse.",
            "source_key": "nice_cks_common_cold",
        },
    ],
    "fever": [
        {
            "text": "If the fever keeps returning, is very high, or does not settle.",
            "source_key": "nhs_fever_adults",
        },
    ],
    "respiratory": [
        {
            "text": "If you become short of breath, cough up blood, or develop chest pain.",
            "source_key": "nice_cks_chest_infection",
        },
    ],
    "headache": [
        {
            "text": "If the headache is sudden and severe, or comes with fever and a stiff neck.",
            "source_key": "nhs_headaches",
        },
    ],
    "gastrointestinal": [
        {
            "text": "If you cannot keep fluids down, see blood in your stools, or pass very little urine.",
            "source_key": "who_diarrhoea_fact",
        },
    ],
    "urinary": [
        {
            "text": "If you develop fever, back pain or vomiting with urinary symptoms.",
            "source_key": "nice_cks_uti",
        },
    ],
}

_URGENT_SIGNS = [
    "Difficulty breathing, or severe shortness of breath",
    "Chest pain or pressure, or fainting",
    "Confusion, a seizure, or unusual drowsiness",
    "A sudden, severe headache, or a headache with neck stiffness",
    "A fever with a rash that does not fade when pressed",
    "Unable to keep fluids down, or signs of dehydration",
    "Symptoms that are rapidly getting worse",
]


def _text(value) -> str:
    return str(value).strip() if value is not None else ""


def _norm(value) -> str:
    return re.sub(r"\s+", " ", _text(value).lower())


def _dedupe(values) -> list[str]:
    seen: set[str] = set()
    output: list[str] = []
    for value in values or []:
        text = _text(value)
        key = text.lower()
        if not text or key in seen:
            continue
        seen.add(key)
        output.append(text)
    return output


def _as_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return [str(item) for item in value if _text(item)]
    return [str(value)] if _text(value) else []


def _symptom_phrase(symptoms: list[str]) -> str:
    cleaned = [item.replace("_", " ").lower() for item in symptoms if _text(item)]
    cleaned = _dedupe(cleaned)[:5]
    if not cleaned:
        return ""
    if len(cleaned) == 1:
        return cleaned[0]
    return ", ".join(cleaned[:-1]) + " and " + cleaned[-1]


def _days_phrase(days) -> str:
    return f"{int(days)} day" if int(days) == 1 else f"{int(days)} days"


def parse_duration_days(duration) -> int | None:
    """Read a duration label or phrase; returns None when it is unclear.

    Only an explicit number plus day/week/month is converted. Nothing is
    estimated from vague wording, so the guidance can say it is unknown.
    """
    if duration is None or duration == "":
        return None
    if isinstance(duration, (int, float)):
        return max(0, int(duration))
    text = _norm(duration)
    if not text:
        return None
    if text in ("less than a day", "under a day", "today"):
        return 1
    match = re.search(r"(\d+)\s*(day|days)", text)
    if match:
        return int(match.group(1))
    match = re.search(r"(\d+)\s*(week|weeks)", text)
    if match:
        return int(match.group(1)) * 7
    match = re.search(r"(\d+)\s*(month|months)", text)
    if match:
        return int(match.group(1)) * 30
    return None


def warning_screen(clinical: dict, symptoms: list[str]) -> dict:
    """Classify the emergency screen as REPORTED / DENIED / NOT_ASSESSED."""
    evidence = clinical.get("evidence_assessment") or {}
    context = evidence.get("context_used") or clinical.get("context_used") or {}
    negatives = {_norm(item) for item in context.get("explicit_negative_findings") or []}
    present = {_norm(item) for item in symptoms or []}

    reported: list[str] = []
    for flag in clinical.get("red_flags") or []:
        if flag.get("action") not in ("EMERGENCY_CARE", "URGENT_REVIEW"):
            continue
        label = flag.get("symptom") or flag.get("finding") or flag.get("rule_code")
        if _text(label):
            reported.append(_text(label))

    for finding, label in EMERGENCY_FINDINGS.items():
        if finding in present:
            reported.append(label)

    denied = [
        label for finding, label in EMERGENCY_FINDINGS.items()
        if finding in negatives
    ]
    reported = _dedupe(reported)

    if reported:
        status = WARNING_REPORTED
    elif denied:
        status = WARNING_DENIED
    else:
        status = WARNING_NOT_ASSESSED

    not_assessed = [
        label for finding, label in EMERGENCY_FINDINGS.items()
        if finding not in present and finding not in negatives
    ]
    return {
        "status": status,
        "label": WARNING_STATE_LABELS[status],
        "reported": reported,
        "denied": _dedupe(denied),
        "not_assessed": not_assessed,
        "explanation": (
            "Reported: " + ", ".join(reported) + "."
            if reported else
            "You answered no to: " + ", ".join(denied) + "."
            if denied else
            "Warning signs were not assessed: a skipped or unasked question "
            "stays unknown and is never treated as a negative finding."
        ),
    }


def _risk_factors(context: dict) -> list[dict]:
    """Risk context the patient actually reported. Nothing is inferred."""
    factors: list[dict] = []
    age = context.get("age")
    if isinstance(age, (int, float)):
        if age < 1:
            factors.append({"key": "infant", "label": "a baby under 1 year", "high": True})
        elif age < 5:
            factors.append({"key": "young_child", "label": "a child under 5 years", "high": False})
        elif age >= 65:
            factors.append({"key": "older_adult", "label": "age 65 or older", "high": False})

    combined = " ".join(
        _as_list(context.get("conditions")) + _as_list(context.get("medications"))
    ).lower()
    for term, label, high in RISK_TERMS:
        if term in combined:
            factors.append({"key": term, "label": label, "high": high})

    if context.get("pregnancy") is True:
        factors.append({"key": "pregnancy_reported", "label": "pregnancy", "high": True})

    seen: set[str] = set()
    unique = []
    for factor in factors:
        if factor["key"] in seen:
            continue
        seen.add(factor["key"])
        unique.append(factor)
    return unique


def _category(*, gate_status: str, warning: dict, severity: str,
              duration_days, clusters: set[str], risk: list[dict],
              worsening: bool) -> str:
    if gate_status == "EMERGENCY" or warning["status"] == WARNING_REPORTED:
        return CATEGORY_URGENT
    if gate_status == "POSSIBLE_CONDITION":
        return CATEGORY_REVIEW
    if gate_status == "NEEDS_MORE_INFORMATION":
        return CATEGORY_MORE_INFORMATION

    # Final assessment, no condition authorized: decide the presentation
    # category independently of disease identification.
    if severity == "severe":
        return CATEGORY_REVIEW
    if severity == "moderate":
        return CATEGORY_REVIEW
    if worsening:
        return CATEGORY_REVIEW
    if any(factor["high"] for factor in risk):
        return CATEGORY_REVIEW
    if risk and ("fever" in clusters):
        return CATEGORY_REVIEW
    if duration_days is not None and duration_days > 14:
        return CATEGORY_REVIEW

    # A low-concern label needs a completed safety screen, a known duration
    # and a reported severity. Anything less is honest uncertainty.
    if warning["status"] != WARNING_DENIED:
        return CATEGORY_MORE_INFORMATION
    if duration_days is None or not severity:
        return CATEGORY_MORE_INFORMATION
    return CATEGORY_MILD


def _headline(category: str, condition_name: str | None) -> str:
    if category == CATEGORY_URGENT:
        return "Seek urgent medical care now"
    if category == CATEGORY_REVIEW:
        return (
            f"{condition_name} is one possibility worth professional assessment"
            if condition_name else
            "A healthcare professional should assess your symptoms"
        )
    if category == CATEGORY_MORE_INFORMATION:
        return "A little more information would help"
    return "Your symptoms appear mild - no warning signs identified"


def _preliminary(category: str, *, summary_phrase: str, severity: str,
                 warning: dict, risk: list[dict], condition_name: str | None,
                 duration_days, worsening: bool) -> str:
    if category == CATEGORY_URGENT:
        return (
            "Some of the information you provided describes warning signs that "
            "need urgent professional assessment. Do not wait for the rest of "
            "the assessment - seek urgent or emergency medical care now "
            "(India: 108 or the nearest emergency department)."
        )
    if category == CATEGORY_REVIEW:
        reason = (
            "you described the symptoms as more than mild"
            if severity in ("moderate", "severe") else
            "your symptoms are getting worse"
            if worsening
            else "your age, health history or pregnancy status needs earlier review"
            if risk else
            "the information you provided needs a professional opinion"
        )
        base = (
            "Some of the information you provided suggests that a healthcare "
            "professional should assess your symptoms. This does not confirm a "
            "particular disease. A professional assessment can help determine "
            "the cause and whether any investigations are needed."
        )
        if condition_name:
            base = (
                f"Based on the information provided, {condition_name} is one "
                "condition that may be worth discussing with a healthcare "
                "professional. This is a possibility, not a diagnosis, and it "
                "cannot be confirmed from symptoms alone."
            )
        return f"{base} The main reason for this advice is that {reason}."
    if category == CATEGORY_MORE_INFORMATION:
        return (
            "We need a little more information to understand your symptoms "
            "properly. Your current answers do not establish a specific cause. "
            "This does not automatically mean that something serious is present."
        )
    return (
        f"Based on the symptoms you reported ({summary_phrase}), your current "
        "symptoms appear relatively mild, and no warning signs were identified "
        "from the information provided. These symptoms can occur with common "
        "short-term illnesses. The exact cause cannot be determined from these "
        "symptoms alone."
    )


def _what_it_means(category: str, *, clusters: set[str], condition_name: str | None,
                   risk: list[dict]) -> str:
    if category == CATEGORY_URGENT:
        return (
            "Warning signs take priority over identifying a cause. A professional "
            "needs to assess you now; the cause can be established during that "
            "assessment. Do not wait to finish this questionnaire."
        )
    if category == CATEGORY_REVIEW:
        if condition_name:
            return (
                "This is one possibility the available evidence supports, and it "
                "is worth discussing. It is not a diagnosis and there is no "
                "probability attached to it. Other conditions can produce the "
                "same symptoms."
            )
        return (
            "Professional review is suggested because of the pattern, severity "
            "or context you reported - not because a serious cause has been "
            "identified. A clinician can examine you and decide whether any "
            "tests are needed."
        )
    if category == CATEGORY_MORE_INFORMATION:
        return (
            "Your answers do not yet establish a specific cause. This is not the "
            "same as a negative result: it means the information needed to give "
            "more specific advice is still missing."
        )
    base = (
        "These symptoms commonly occur with short-term illnesses, but their "
        "exact cause cannot be confirmed from the information provided. There "
        "is no need to assume that you have a serious condition based on these "
        "symptoms alone. Equally, this guidance cannot rule out a condition "
        "that needs treatment."
    )
    if risk:
        labels = ", ".join(factor["label"] for factor in risk[:2])
        base += (
            f" Because you reported {labels}, seek advice earlier than you "
            "otherwise would."
        )
    return base


def _self_care(category: str, clusters: set[str], context: dict) -> list[dict]:
    if category == CATEGORY_URGENT:
        return []
    items: list[dict] = []
    items.extend(SELF_CARE_LIBRARY["general"])
    for cluster in ("fever", "respiratory", "headache", "gastrointestinal", "urinary"):
        if cluster in clusters:
            items.extend(SELF_CARE_LIBRARY[cluster])

    age = context.get("age")
    if isinstance(age, (int, float)):
        if age < 1:
            items.append({
                "text": (
                    "For a baby under 1 year, seek advice early and do not give "
                    "any medicine without a doctor's or pharmacist's advice."
                ),
                "reason": "Babies can become unwell quickly and need weight-based advice.",
                "source_key": "nice_ng143_fever",
            })
        elif age < 16:
            items.append({
                "text": (
                    "For a child or young person, adult medicine advice does not "
                    "apply; ask a doctor or pharmacist."
                ),
                "reason": "Children need weight-based advice from a professional.",
                "source_key": "nhs_paracetamol_children",
            })
        elif age >= 65:
            items.append({
                "text": (
                    "Older adults can become dehydrated more quickly; seek advice "
                    "early if symptoms are not settling."
                ),
                "reason": "Age changes how quickly dehydration and infection can progress.",
                "source_key": "nhs_fever_adults",
            })
    if context.get("pregnancy") is True:
        items.append({
            "text": (
                "Tell any doctor or pharmacist that you are pregnant before "
                "taking any medicine, including one bought without a prescription."
            ),
            "reason": "Pregnancy changes which medicines are suitable.",
            "source_key": "who_malaria_guidelines",
        })

    # Dedupe by text, then keep the list short enough to read.
    seen: set[str] = set()
    output = []
    for item in items:
        key = item["text"].lower()
        if key in seen:
            continue
        seen.add(key)
        output.append(item)
    return output[:6]


def _when_to_seek(category: str, clusters: set[str], warning: dict,
                  risk: list[dict]) -> list[dict]:
    items: list[dict] = []
    if category == CATEGORY_URGENT:
        items.append({
            "text": "Now. Do not wait for an appointment or for other symptoms to appear.",
            "source_key": "who_ncd_fact_sheets",
        })
    items.extend(WHEN_TO_SEEK_LIBRARY["general"])
    for cluster in ("fever", "respiratory", "headache", "gastrointestinal", "urinary"):
        if cluster in clusters:
            items.extend(WHEN_TO_SEEK_LIBRARY[cluster])
    if risk:
        items.append({
            "text": (
                "Earlier than usual, because of the age, health history or "
                "pregnancy information you reported."
            ),
            "source_key": "who_ncd_fact_sheets",
        })
    if warning["status"] == WARNING_NOT_ASSESSED:
        items.append({
            "text": (
                "If you develop any of the warning signs listed here, seek "
                "urgent care even though they were not assessed."
            ),
            "source_key": "who_ncd_fact_sheets",
        })

    seen: set[str] = set()
    output = []
    for item in items:
        key = item["text"].lower()
        if key in seen:
            continue
        seen.add(key)
        output.append(item)
    return output[:6]


def _limitations(category: str, *, context: dict, warning: dict,
                 missing: list[str]) -> list[str]:
    items = [
        "This is general guidance, not a diagnosis or a treatment plan.",
        "The exact cause of symptoms like these cannot be confirmed from symptoms alone.",
        "The curated knowledge base covers a limited set of conditions; a missing match is not reassurance.",
    ]
    if context.get("age") is None:
        items.append("Age was not provided, so the guidance is general rather than age-specific.")
    if not _text(context.get("severity")):
        items.append("Symptom severity was not reported, so severity-based advice could not be applied.")
    if context.get("duration_days") is None and not _text(context.get("duration")):
        items.append("How long the symptoms have lasted was not reported.")
    if warning["status"] == WARNING_DENIED:
        items.append(
            "You reported no warning signs. That lowers, but does not exclude, "
            "the chance of a serious cause."
        )
    elif warning["status"] == WARNING_NOT_ASSESSED:
        items.append(
            "Warning signs were not fully assessed. Not having reported them is "
            "not proof that none are present."
        )
    if category == CATEGORY_MILD:
        items.append(
            "This guidance applies only to the information you provided; if your "
            "symptoms change, the advice may change."
        )
    if missing:
        items.extend(missing[:3])
    return _dedupe(items)


def _questions_to_answer(clinical: dict) -> list[str]:
    follow = clinical.get("follow_up") or {}
    prompts = [
        _text(question.get("prompt"))
        for question in follow.get("questions") or []
        if _text(question.get("prompt"))
    ]
    return _dedupe(prompts)[:3]


def build(clinical: dict | None, *, gate: dict | None = None,
          final: bool = False) -> dict:
    """Build the patient-facing guidance block for any gate result.

    ``clinical`` is the structured assessment from clinical_intelligence;
    ``gate`` is the already-decided gate result (status and, only when
    authorized, the single possible condition).
    """
    clinical = clinical or {}
    gate = gate or {}
    gate_status = _text(gate.get("status")) or _text(clinical.get("interface_status"))
    condition = gate.get("condition") or None
    condition_name = _text((condition or {}).get("name")) or None

    consideration = None
    if condition:
        from backend.services import condition_consideration
        consideration = condition_consideration.build(clinical, gate)

    evidence = clinical.get("evidence_assessment") or {}
    # The reasoning engine reports *flags* (age_provided, duration_provided);
    # the clinical context block keeps the actual values. Merge both so
    # guidance can use "age: 30" without ever inventing a missing value.
    context = {
        **(clinical.get("context_used") or {}),
        **(evidence.get("context_used") or {}),
    }
    recognized = clinical.get("recognized_symptoms") or {}
    symptoms = normalise_symptoms([
        _text(item) for item in recognized.get("canonical") or [] if _text(item)
    ])
    text = _text(context.get("text")) or _text(recognized.get("raw_text_preserved"))

    clusters = symptom_clusters(symptoms + ([text] if text else []))
    severity = _norm(context.get("severity"))
    duration_days = context.get("duration_days")
    if duration_days is None:
        duration_days = parse_duration_days(context.get("duration"))
    warning = warning_screen(clinical, symptoms)
    risk = _risk_factors(context)
    present = {_norm(item) for item in symptoms}
    worsening = bool(present & WORSENING_FINDINGS) or bool(
        re.search(r"\b(getting worse|worse|worsening)\b", text)
    )

    category = _category(
        gate_status=gate_status, warning=warning, severity=severity,
        duration_days=duration_days, clusters=clusters, risk=risk,
        worsening=worsening,
    )

    summary_phrase = _symptom_phrase(symptoms)
    summary_lines: list[str] = []
    if summary_phrase:
        summary_lines.append(f"You reported {summary_phrase}.")
    else:
        summary_lines.append("You did not list specific symptoms.")
    if duration_days is not None:
        summary_lines.append(
            f"You reported that they have lasted about {_days_phrase(duration_days)}."
        )
    elif _text(context.get("duration")):
        summary_lines.append(f"You reported the duration as: {_text(context.get('duration'))}.")
    if severity:
        summary_lines.append(f"You described them as {severity}.")
    if isinstance(context.get("age"), (int, float)):
        summary_lines.append(f"Age: {int(context['age'])}.")

    missing = [
        _text(item) for item in gate.get("missing_information") or []
    ]
    missing = _dedupe([item for item in missing if item])[:4]
    questions = _questions_to_answer(clinical) if category == CATEGORY_MORE_INFORMATION else []

    # 13.5 - structured findings for the visual result. These are the exact
    # items the patient supplied (reported, explicitly denied, or never
    # assessed); the UI renders them as chips and never adds a symptom of its
    # own. ``unknown`` states what is genuinely not established.
    explicit_negatives = _dedupe([
        _text(item).replace("_", " ")
        for item in context.get("explicit_negative_findings") or []
    ])
    unknown: list[str] = [
        "The exact cause of these symptoms has not been established."
    ]
    if duration_days is None and not _text(context.get("duration")):
        unknown.append("How long the symptoms have lasted was not reported.")
    if not severity:
        unknown.append("Symptom severity was not reported.")
    if warning["status"] == WARNING_NOT_ASSESSED:
        unknown.append("Warning signs were not fully assessed.")
    findings = {
        "reported_symptoms": symptoms,
        "explicitly_denied": explicit_negatives[:10],
        "not_assessed_warning_signs": warning["not_assessed"][:5],
        "warning_state": warning["status"],
        "unknown": _dedupe(unknown)[:5],
        "duration_days": duration_days,
        "severity": severity or None,
        "age": context.get("age"),
    }

    next_step_short = {
        CATEGORY_URGENT: "Seek urgent medical care now",
        CATEGORY_REVIEW: "Arrange a professional assessment",
        CATEGORY_MORE_INFORMATION: "Add the missing information",
        CATEGORY_MILD: "Monitor your symptoms at home",
    }[category]

    if category == CATEGORY_URGENT:
        self_care_note = (
            "Self-care is not appropriate until a professional has assessed you."
        )
        next_step = (
            "Seek urgent or emergency care now. Do not wait to finish this "
            "assessment or to upload a report."
        )
    elif category == CATEGORY_REVIEW:
        self_care_note = (
            "These measures can help you feel more comfortable, but they do not "
            "replace the professional assessment recommended above."
        )
        next_step = (
            "Arrange a professional assessment. If you become more unwell or "
            "develop any warning sign, seek urgent care instead."
        )
    elif category == CATEGORY_MORE_INFORMATION:
        self_care_note = (
            "The general measures below are safe for most people, but they are "
            "not a substitute for the missing information."
        )
        next_step = (
            "Add the missing information if you can - especially warning signs, "
            "duration and severity - so the advice can be more specific."
        )
    else:
        self_care_note = (
            "These measures are general comfort care. They do not treat a "
            "specific cause and they do not replace medical advice."
        )
        next_step = (
            "Monitor your symptoms. If they worsen, persist or new warning signs "
            "appear, seek medical advice."
        )

    return {
        "engine_version": ENGINE_VERSION,
        "category": category,
        "category_label": CATEGORY_LABELS[category],
        "headline": _headline(category, condition_name),
        "final": bool(final),
        "provisional": not final,
        # 1. Your symptom summary
        "symptom_summary": {
            "symptoms": symptoms,
            "text": " ".join(summary_lines),
            "duration_days": duration_days,
            "severity": severity or None,
            "age": context.get("age"),
            "risk_factors": [factor["label"] for factor in risk],
        },
        # 2. Preliminary assessment
        "preliminary_assessment": _preliminary(
            category, summary_phrase=summary_phrase, severity=severity,
            warning=warning, risk=risk, condition_name=condition_name,
            duration_days=duration_days, worsening=worsening,
        ),
        # 3. What this may mean
        "what_this_may_mean": _what_it_means(
            category, clusters=clusters, condition_name=condition_name, risk=risk,
        ),
        # 4. What you can do now
        "what_you_can_do": _self_care(category, clusters, context),
        "self_care_note": self_care_note,
        # 5. When to seek medical attention
        "when_to_seek_medical_attention": _when_to_seek(
            category, clusters, warning, risk,
        ),
        "urgent_warning_signs": list(_URGENT_SIGNS),
        # 6. Important limitations
        "limitations": _limitations(
            category, context=context, warning=warning, missing=missing,
        ),
        "warning_screen": warning,
        "missing_information": missing,
        "questions_to_answer": questions,
        "next_step": next_step,
        "next_step_short": next_step_short,
        "findings": findings,
        "no_probability": True,
        "not_a_diagnosis": True,
        "condition_named": bool(condition_name),
        "condition_name": condition_name,
        "condition_consideration": consideration,
        "completion": {
            "complete": bool(final),
            "label": "Assessment complete" if final else "Assessment in progress",
            "message": (
                "This preliminary assessment is complete. You can update your "
                "symptoms at any time and run a new assessment."
                if final else
                "A few more answers would make this assessment more specific."
            ),
            "can_update_symptoms": True,
            "update_label": "Update my symptoms",
        },
        "disclaimer": DISCLAIMER,
    }


__all__ = [
    "build",
    "warning_screen",
    "parse_duration_days",
    "ENGINE_VERSION",
    "CATEGORY_MILD",
    "CATEGORY_MORE_INFORMATION",
    "CATEGORY_REVIEW",
    "CATEGORY_URGENT",
    "CATEGORY_LABELS",
    "WARNING_REPORTED",
    "WARNING_DENIED",
    "WARNING_NOT_ASSESSED",
]
