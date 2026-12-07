"""
MediMind 9.1 - independent clinical red-flag detection (Phase 8).

This is a DETERMINISTIC safety layer that runs BEFORE and INDEPENDENTLY of
any ML prediction. It evaluates:

  * curated COMBINATION rules (e.g. chest pain + breathing difficulty)
  * the persisted clinical_red_flags rows (9.0), and
  * explicit crisis language (self-harm) in the raw patient text

Design rules:
  * a single common symptom never triggers an emergency on its own unless
    the cited guidance says the symptom itself is emergent (e.g. loss of
    consciousness);
  * every rule carries the source key that justifies it;
  * output is an escalation action, never a diagnosis or treatment;
  * emergency wording is fixed and tested, and mentions local emergency
    services only as a call-to-action.

Public API:
    evaluate(symptoms, raw_text=None, severity=None) -> list[dict]
    rules_catalogue() -> list[dict]
"""

from __future__ import annotations

import re

from backend.database.tables import JURISDICTION_GLOBAL

EMERGENCY = "EMERGENCY_CARE"
URGENT = "URGENT_REVIEW"
PROMPT = "PROMPT_PROFESSIONAL_REVIEW"

_SAFE_ACTIONS = {EMERGENCY, URGENT, PROMPT}

# Each rule requires ALL groups; a group is satisfied by ANY phrase in it.
# ``severity_required`` restricts the rule to a reported severe degree so a
# common symptom alone never escalates.
RED_FLAG_RULES: list[dict] = [
    {
        "rule_code": "RF.CHEST.BREATHING",
        "condition_context": "Possible acute coronary syndrome",
        "requires": [
            ["chest pain", "chest discomfort", "chest tightness"],
            ["difficulty breathing", "shortness of breath", "rapid breathing"],
        ],
        "severity": "critical",
        "action": EMERGENCY,
        "source_key": "esc_2023_acs",
        "message": (
            "Chest pain or tightness together with breathing difficulty can signal a "
            "heart attack. Seek emergency care immediately - do not wait for the "
            "symptoms to settle (India: call 108 or go to the nearest emergency "
            "department)."
        ),
    },
    {
        "rule_code": "RF.STROKE.FAST",
        "condition_context": "Possible stroke",
        "requires": [
            ["facial drooping", "sudden weakness"],
            ["speech difficulty", "confusion", "vision problems"],
        ],
        "severity": "critical",
        "action": EMERGENCY,
        "source_key": "aha_asa_2019_stroke",
        "message": (
            "Sudden face drooping, one-sided weakness or speech difficulty can signal "
            "a stroke. Every minute matters - seek emergency care immediately "
            "(India: call 108)."
        ),
    },
    {
        "rule_code": "RF.BREATHING.SEVERE",
        "condition_context": "Severe respiratory distress",
        "requires": [["difficulty breathing", "shortness of breath", "rapid breathing"]],
        "severity_required": ["severe", "critical"],
        "severity": "critical",
        "action": EMERGENCY,
        "source_key": "gina_2024_asthma",
        "message": (
            "Severe breathing difficulty - especially if you cannot finish a sentence, "
            "your lips look bluish, or you are struggling at rest - is an emergency. "
            "Seek emergency care immediately."
        ),
    },
    {
        "rule_code": "RF.CONSCIOUSNESS.LOSS",
        "condition_context": "Loss of consciousness",
        "requires": [["loss of consciousness"]],
        "severity": "critical",
        "action": EMERGENCY,
        "source_key": "aha_asa_2019_stroke",
        "message": (
            "Loss of consciousness needs emergency assessment, particularly if it was "
            "sudden, prolonged, or followed by weakness, confusion or injury."
        ),
    },
    {
        "rule_code": "RF.ALLERGY.ANAPHYLAXIS",
        "condition_context": "Possible severe allergic reaction",
        "requires": [
            ["swelling", "swollen eyes", "skin rash", "itching", "redness"],
            ["difficulty breathing", "shortness of breath", "throat swelling",
             "swollen tonsils"],
        ],
        "severity": "critical",
        "action": EMERGENCY,
        "source_key": "mayo_clinic_education",
        "message": (
            "Swelling or a widespread rash together with breathing difficulty can "
            "indicate a severe allergic reaction (anaphylaxis). Use any prescribed "
            "emergency medication and seek emergency care immediately."
        ),
    },
    {
        "rule_code": "RF.HEADACHE.RED_FLAG",
        "condition_context": "Red-flag headache",
        "requires": [
            ["severe headache"],
            ["confusion", "fever", "vision problems", "vomiting", "sudden weakness"],
        ],
        "severity": "critical",
        "action": EMERGENCY,
        "source_key": "ihs_ichd3_migraine",
        "message": (
            "A severe headache with fever, confusion, vomiting or neurological symptoms "
            "needs emergency assessment to exclude serious causes."
        ),
    },
    {
        "rule_code": "RF.MENINGITIS.PATTERN",
        "condition_context": "Possible serious infection",
        "requires": [["fever"], ["severe headache"], ["confusion"]],
        "severity": "critical",
        "action": EMERGENCY,
        "source_key": "who_ncd_fact_sheets",
        "message": (
            "Fever with a severe headache and confusion can indicate a serious "
            "infection. Seek emergency care immediately."
        ),
    },
    {
        "rule_code": "RF.SEIZURE.RECOVERY",
        "condition_context": "Seizure with impaired consciousness",
        "requires": [["seizures"], ["loss of consciousness", "confusion"]],
        "severity": "high",
        "action": URGENT,
        "source_key": "ilae_epilepsy",
        "message": (
            "A seizure with loss of consciousness or ongoing confusion needs urgent "
            "professional assessment. Call emergency services if the seizure lasts "
            "more than five minutes or repeats without recovery."
        ),
    },
    {
        "rule_code": "RF.ABDOMEN.ACUTE",
        "condition_context": "Acute abdominal emergency",
        "requires": [
            ["severe abdominal pain"],
            ["abdominal tenderness", "vomiting", "fever"],
        ],
        "severity": "critical",
        "action": EMERGENCY,
        "source_key": "acg_clinical_guidelines",
        "message": (
            "Sudden severe abdominal pain with tenderness, vomiting or fever can "
            "indicate a surgical emergency. Seek emergency care immediately."
        ),
    },
    {
        "rule_code": "RF.RENAL.OBSTRUCTION",
        "condition_context": "Possible infected obstruction",
        "requires": [["severe flank pain"], ["fever", "vomiting"]],
        "severity": "critical",
        "action": EMERGENCY,
        "source_key": "niddk_kidney_stones",
        "message": (
            "Severe flank pain with fever or vomiting can indicate an infected "
            "obstruction and needs emergency assessment."
        ),
    },
    {
        "rule_code": "RF.HEPATIC.ENCEPHALOPATHY",
        "condition_context": "Possible liver failure",
        "requires": [["jaundice"], ["confusion"]],
        "severity": "critical",
        "action": EMERGENCY,
        "source_key": "who_hepatitis",
        "message": (
            "Jaundice with confusion can indicate liver failure. Seek emergency care "
            "immediately."
        ),
    },
    {
        "rule_code": "RF.HAEMATURIA.PAIN",
        "condition_context": "Urinary tract warning pattern",
        "requires": [["blood in urine"], ["severe flank pain", "fever"]],
        "severity": "high",
        "action": URGENT,
        "source_key": "niddk_kidney_stones",
        "message": (
            "Blood in the urine with severe flank pain or fever needs prompt "
            "professional assessment the same day."
        ),
    },
    {
        "rule_code": "RF.CHEST.PAIN.ALONE",
        "condition_context": "Unexplained chest pain",
        "requires": [["chest pain", "chest discomfort", "chest tightness"]],
        "severity": "high",
        "action": URGENT,
        "source_key": "esc_2023_acs",
        "message": (
            "New or unexplained chest pain needs urgent professional assessment, "
            "even without other symptoms. Call emergency services if it is "
            "crushing, spreading to the arm or jaw, or accompanied by sweating, "
            "nausea or breathlessness."
        ),
    },
    {
        "rule_code": "RF.BREATHING.CRISIS_LANGUAGE",
        "condition_context": "Severe respiratory distress",
        "requires": [],
        "text_keywords": [
            "cannot breathe", "can't breathe", "cant breathe", "gasping",
            "blue lips", "lips are blue", "struggling to breathe",
        ],
        "severity": "critical",
        "action": EMERGENCY,
        "source_key": "gina_2024_asthma",
        "message": (
            "Being unable to breathe, gasping, or blue lips is an emergency. "
            "Seek emergency care immediately (India: call 108)."
        ),
    },
    {
        "rule_code": "RF.CONFUSION.NEW",
        "condition_context": "New confusion",
        "requires": [["confusion", "temporary confusion"]],
        "severity": "high",
        "action": URGENT,
        "source_key": "who_ncd_fact_sheets",
        "message": (
            "New or worsening confusion needs urgent professional assessment, "
            "especially with fever, dehydration or a change in medicines."
        ),
    },
    {
        "rule_code": "RF.DEHYDRATION.SEVERE",
        "condition_context": "Severe dehydration",
        "requires": [["dehydration"]],
        "severity_required": ["severe", "critical"],
        "severity": "critical",
        "action": EMERGENCY,
        "source_key": "nice_cks_common_cold",
        "message": (
            "Severe dehydration - for example not passing urine, marked drowsiness "
            "or dizziness on standing - needs emergency assessment, particularly "
            "in a child, an older adult or someone with fever."
        ),
    },
    {
        "rule_code": "RF.DEHYDRATION.LANGUAGE",
        "condition_context": "Severe dehydration",
        "requires": [],
        "text_keywords": [
            "severe dehydration", "signs of dehydration", "not passing urine",
            "no urine output", "has not passed urine", "sunken eyes",
        ],
        "severity": "critical",
        "action": EMERGENCY,
        "source_key": "nice_cks_common_cold",
        "message": (
            "Signs of severe dehydration need emergency assessment, especially "
            "with fever, vomiting or diarrhoea, in a child, or in an older adult."
        ),
    },
    {
        "rule_code": "RF.HEADACHE.SUDDEN",
        "condition_context": "Sudden severe (thunderclap) headache",
        "requires": [],
        "text_keywords": [
            "sudden severe headache", "sudden headache", "thunderclap",
            "worst headache of my life", "worst headache",
        ],
        "severity": "critical",
        "action": EMERGENCY,
        "source_key": "nhs_headaches",
        "message": (
            "A sudden, extremely severe headache that peaks within seconds to "
            "minutes needs emergency assessment, even if it starts to ease."
        ),
    },
    {
        "rule_code": "RF.FEVER.NECK_STIFF",
        "condition_context": "Possible meningitis",
        "requires": [["fever"]],
        "text_keywords": [
            "stiff neck", "neck stiffness", "neck is stiff", "chin to chest",
            "cannot touch chin to chest", "cannot touch her chin to her chest",
            "cannot touch his chin to his chest",
        ],
        "severity": "critical",
        "action": EMERGENCY,
        "source_key": "who_ncd_fact_sheets",
        "message": (
            "Fever with a stiff neck can indicate a serious infection such as "
            "meningitis. Seek emergency care immediately."
        ),
    },
    {
        "rule_code": "RF.FEVER.CONFUSION",
        "condition_context": "Possible serious infection",
        "requires": [["fever"], ["confusion", "temporary confusion"]],
        "severity": "critical",
        "action": EMERGENCY,
        "source_key": "who_ncd_fact_sheets",
        "message": (
            "Fever with confusion or reduced responsiveness can indicate a serious "
            "infection. Seek emergency care immediately."
        ),
    },
    {
        "rule_code": "RF.SELF_HARM.LANGUAGE",
        "condition_context": "Mental-health crisis",
        "requires": [],
        "text_keywords": [
            "suicide", "suicidal", "kill myself", "end my life", "self harm",
            "self-harm", "hurt myself", "want to die",
        ],
        "severity": "critical",
        "action": EMERGENCY,
        "source_key": "who_mental_health",
        "message": (
            "You mentioned thoughts of self-harm or suicide. This needs immediate "
            "human support - contact your local emergency service or a crisis line "
            "now, and stay with a trusted person. MediMind cannot provide crisis care."
        ),
    },
]


_NEGATORS = (
    "no ", "not ", "without ", "denies ", "denied ", "deny ", "denial ",
    "never ", "none ", "nil ", "negative for ", "negative history of ",
    "no history of ", "no evidence of ", "absence of ", "absent ",
    "free of ", "ruled out ", "isn't ", "aren't ", "don't ", "doesn't ",
    "didn't ", "can't ", "cannot ", "hasn't ", "haven't ",
)


# Denials that follow the keyword ("neck stiffness denied", "chest pain
# absent"). Bare "not" is excluded so "chest pain not radiating to the arm"
# still counts as reported chest pain.
_NEGATORS_AFTER = (
    "denied", "is denied", "was denied", "absent", "is absent",
    "not present", "negative", "no longer", "resolved", "ruled out",
)


def _keyword_negated(lowered: str, index: int, keyword: str) -> bool:
    before = re.split(
        r"[,.;!?]|\bbut\b|\bhowever\b", lowered[max(0, index - 60):index])[-1]
    if any(negator in before for negator in _NEGATORS):
        return True
    after = re.split(
        r"[,.;!?]|\bbut\b|\bhowever\b",
        lowered[index + len(keyword):index + len(keyword) + 40])[0]
    words = after.strip().split()
    while words and words[0] in ("is", "was", "were", "has", "have", "been",
                                 "currently", "now"):
        words.pop(0)
    return " ".join(words[:3]).startswith(_NEGATORS_AFTER)


def _keyword_present(lowered: str, keyword: str) -> bool:
    """True when the keyword occurs in a clause that does not negate it.

    "No neck stiffness", "denies chest pain" and "neck stiffness denied" must
    not fire an emergency, while "no vomiting but chest pain" still must.
    Negation is judged inside the keyword's own clause, not across a comma
    or "but".
    """
    start = 0
    while True:
        index = lowered.find(keyword, start)
        if index == -1:
            return False
        if not _keyword_negated(lowered, index, keyword):
            return True
        start = index + 1


def _phrase_present(report: set[str], phrase: str) -> bool:
    norm = (phrase or "").strip().lower()
    if not norm:
        return False
    if norm in report:
        return True
    tokens = set(norm.split())
    return any(tokens <= set(item.split()) for item in report)


def _match_rule(rule: dict, report: set[str], raw_text: str, severity: str | None) -> dict | None:
    required_severity = rule.get("severity_required")
    if required_severity and (severity or "").lower() not in required_severity:
        return None

    keyword_hit = None
    keywords = rule.get("text_keywords")
    if keywords:
        lowered = (raw_text or "").lower()
        keyword_hit = next(
            (k for k in keywords if _keyword_present(lowered, k)), None)
        if keyword_hit is None:
            return None
        # A keyword-only rule fires on language alone. A rule may also require
        # canonical symptoms (for example fever + "stiff neck").
        if not rule.get("requires"):
            return {
                "rule_code": rule["rule_code"],
                "condition_context": rule["condition_context"],
                "symptom": None,
                "finding": "crisis language detected",
                "matched_symptoms": [],
                "severity": rule["severity"],
                "action": rule["action"],
                "message": rule["message"],
                "source_key": rule["source_key"],
                "jurisdiction": JURISDICTION_GLOBAL,
                "independent_of_model": True,
                "matched_terms": [keyword_hit],
            }

    matched: list[str] = []
    for group in rule.get("requires", []):
        hit = next((p for p in group if _phrase_present(report, p)), None)
        if hit is None:
            return None
        matched.append(hit)

    return {
        "rule_code": rule["rule_code"],
        "condition_context": rule["condition_context"],
        "symptom": matched[0] if matched else None,
        "finding": " + ".join(matched),
        "matched_symptoms": matched,
        "severity": rule["severity"],
        "action": rule["action"],
        "message": rule["message"],
        "source_key": rule["source_key"],
        "jurisdiction": JURISDICTION_GLOBAL,
        "independent_of_model": True,
        **({"matched_terms": [keyword_hit]} if keyword_hit else {}),
    }


def evaluate(
    symptoms: list[str] | None,
    raw_text: str | None = None,
    severity: str | None = None,
) -> list[dict]:
    """Evaluate curated red-flag combinations against the reported symptoms.

    This function has no database or model dependency, so it can run even
    when prediction or storage is unavailable.
    """
    report = {(s or "").strip().lower() for s in (symptoms or []) if (s or "").strip()}
    fired: list[dict] = []
    seen: set[str] = set()

    for rule in RED_FLAG_RULES:
        if rule["action"] not in _SAFE_ACTIONS:  # defensive: never emit anything else
            continue
        result = _match_rule(rule, report, raw_text or "", severity)
        if result is not None and result["rule_code"] not in seen:
            seen.add(result["rule_code"])
            fired.append(result)

    rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    fired.sort(key=lambda item: (rank.get(item["severity"], 9), item["rule_code"]))
    return fired


def rules_catalogue() -> list[dict]:
    """Read-only catalogue for admin/clinical transparency screens."""
    return [
        {
            "rule_code": rule["rule_code"],
            "condition_context": rule["condition_context"],
            "requires": rule.get("requires", []),
            "severity": rule["severity"],
            "action": rule["action"],
            "source_key": rule["source_key"],
        }
        for rule in RED_FLAG_RULES
    ]


__all__ = [
    "EMERGENCY",
    "URGENT",
    "PROMPT",
    "RED_FLAG_RULES",
    "evaluate",
    "rules_catalogue",
]
