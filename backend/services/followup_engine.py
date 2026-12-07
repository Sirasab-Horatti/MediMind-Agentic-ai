"""
MediMind 10.0 - smart follow-up question engine.

The question set is deliberately small. Questions are chosen because they
can change the assessment, not because a checklist says so:

    emergency screening runs FIRST and, when it fires, no ordinary
    follow-up questions are returned at all;

    otherwise each candidate question is scored by how many of the current
    possibilities its answer could move (using the same structured
    discrimination rules as the reasoning engine), and only the highest
    value questions are returned.

Every question carries the guidance source it comes from and states why it
is being asked. Answers are converted into structured findings so the next
assessment uses real evidence rather than free text.
"""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

from backend.database.tables import (
    Disease,
    DiseaseDiscriminator,
    DiseaseSymptom,
    DIRECTION_EXCLUDES,
    DIRECTION_SUPPORTS,
    DIRECTION_WEAKENS,
    REL_COMMON,
    REL_RED_FLAG,
    RULE_REVIEW_REJECTED,
    RULE_REVIEW_RETIRED,
)
from backend.services import red_flag_engine

ENGINE_VERSION = "followup-engine-13.4"

# 13.4 - how much of a conversation a presentation deserves. These are not
# clinical thresholds; they bound how many questions a patient is asked.
COMPLEXITY_LIMITS = {"SIMPLE": 3, "STANDARD": 4, "COMPLEX": 6}
COMPLEXITY_MAX_ROUNDS = {"SIMPLE": 1, "STANDARD": 2, "COMPLEX": 2}
COMPLEXITY_GAIN_THRESHOLD = {"SIMPLE": 0.30, "STANDARD": 0.20, "COMPLEX": 0.15}

# Plain-language rationale shown to the patient. Deliberately free of disease
# names: a patient should not be shown a differential while answering.
PATIENT_WHY_BY_KIND = {
    "duration": (
        "How long your symptoms have lasted helps decide whether routine advice "
        "is enough or whether they should be reviewed sooner."
    ),
    "red_flag": (
        "This checks for a warning sign. If one is present, you should seek "
        "urgent care instead of waiting."
    ),
    "test": (
        "A test result you already have can make the assessment more specific."
    ),
    "exposure": (
        "An exposure you had can be relevant to how your symptoms are assessed."
    ),
    "history": (
        "This can change how urgently your symptoms should be reviewed."
    ),
    "medication": (
        "Some medicines affect how an infection or illness should be assessed."
    ),
    "symptom": (
        "This symptom can usefully narrow down what may be causing your symptoms."
    ),
    "choice": (
        "This detail helps decide how urgent your symptoms are."
    ),
}

PATIENT_WHY_BY_ID = {
    "q_worsening": (
        "Whether your symptoms are improving or getting worse changes the advice."
    ),
    "q_fever_duration": (
        "How long the fever has lasted helps decide whether routine advice is enough."
    ),
    "q_symptom_duration": (
        "How long your symptoms have lasted helps decide how soon they should be reviewed."
    ),
    "q_bleeding": (
        "Unusual bleeding is a warning sign that needs urgent professional assessment."
    ),
    "q_breathing": (
        "Breathing difficulty is a warning sign that needs urgent assessment."
    ),
    "q_chest_pain": (
        "Chest pain is a warning sign that needs urgent assessment."
    ),
    "q_neck_stiffness": (
        "Neck stiffness with fever is a warning sign that needs urgent assessment."
    ),
    "q_confusion": (
        "New confusion or unusual drowsiness is a warning sign that needs urgent assessment."
    ),
    "q_headache_onset": (
        "A headache that starts suddenly is more urgent than one that builds up gradually."
    ),
}

# Retired and rejected rules must not select questions either: a rejected
# relationship is not evidence for anything.
_INACTIVE_RULE_STATES = (RULE_REVIEW_RETIRED, RULE_REVIEW_REJECTED)

# kind:
#   symptom  -> answer yes adds ``key``, answer no adds ``absent:key``
#   exposure -> answer yes adds ``exposure:key``
#   duration -> answer (number of days) becomes duration_days
#   test     -> answer is a result for test ``key``
#   red_flag -> answer yes escalates immediately (no diagnosis is produced)
QUESTIONS: list[dict] = [
    # ---------------- fever ----------------
    {
        "id": "q_fever_duration",
        "prompt": "How many days have you had the fever?",
        "kind": "duration",
        "key": None,
        "clusters": ["fever"],
        "options": [],
        "why": "Duration separates acute from prolonged febrile illness and changes which conditions are plausible.",
        "source_key": "who_malaria_guidelines",
        "priority": 1,
    },
    {
        "id": "q_chills",
        "prompt": "Have you had shaking chills or rigors?",
        "kind": "symptom",
        "key": "chills",
        "clusters": ["fever"],
        "options": [],
        "why": "Chills are characteristic of malaria but also occur in other febrile illnesses.",
        "source_key": "who_malaria_guidelines",
        "priority": 2,
    },
    {
        "id": "q_rash",
        "prompt": "Have you noticed a rash?",
        "kind": "symptom",
        "key": "skin rash",
        "clusters": ["fever"],
        "options": [],
        "why": "A rash helps separate dengue from malaria and typhoid.",
        "source_key": "ncvbdc_dengue_2023",
        "priority": 2,
    },
    {
        "id": "q_joint_pain",
        "prompt": "Do you have joint pain?",
        "kind": "symptom",
        "key": "joint pain",
        "clusters": ["fever"],
        "options": [],
        "why": "Prominent joint pain favours chikungunya and dengue over malaria.",
        "source_key": "ncvbdc_chikungunya_2023",
        "priority": 2,
    },
    {
        "id": "q_travel",
        "prompt": (
            "Have you travelled to, or do you live in, a region where "
            "mosquito-borne infections are common?"
        ),
        "kind": "exposure",
        "key": "malaria_endemic_travel",
        "clusters": ["fever"],
        "options": [],
        "why": "Malaria risk depends on exposure in an endemic area; without it the probability is much lower.",
        "source_key": "who_malaria_guidelines",
        "priority": 1,
    },
    {
        "id": "q_mosquito",
        "prompt": "Have you had mosquito bites or slept without a net in the last few weeks?",
        "kind": "exposure",
        "key": "mosquito_bite",
        "clusters": ["fever"],
        "options": [],
        "why": "Mosquito exposure is required for malaria, dengue and chikungunya.",
        "source_key": "who_malaria_guidelines",
        "priority": 2,
    },
    {
        "id": "q_vomiting",
        "prompt": "Have you been vomiting?",
        "kind": "symptom",
        "key": "vomiting",
        "clusters": ["fever", "gastrointestinal"],
        "options": [],
        "why": "Vomiting occurs in dengue, gastroenteritis and many other illnesses, and matters for hydration.",
        "source_key": "who_diarrhoea_fact",
        "priority": 3,
    },
    {
        "id": "q_bleeding",
        "prompt": "Have you had unusual bleeding, such as from the gums, nose or in the urine?",
        "kind": "red_flag",
        "key": "bleeding",
        "clusters": ["fever"],
        "options": [],
        "why": "Bleeding is a dengue warning sign and needs urgent professional assessment.",
        "source_key": "ncvbdc_dengue_2023",
        "priority": 1,
    },
    {
        "id": "q_breathing",
        "prompt": "Are you having difficulty breathing or shortness of breath?",
        "kind": "red_flag",
        "key": "difficulty breathing",
        "clusters": ["fever", "respiratory"],
        "options": [],
        "why": "Breathlessness is an emergency warning sign in respiratory and febrile illness.",
        "source_key": "who_covid_clinical",
        "priority": 1,
    },
    {
        "id": "q_test_malaria",
        "prompt": "Have you had a malaria test (rapid test or blood smear)?",
        "kind": "test",
        "key": "malaria_rdt",
        "clusters": ["fever"],
        "options": ["positive", "negative", "not done"],
        "why": "A reported parasitological result is direct evidence and must be interpreted with its timing.",
        "source_key": "who_malaria_guidelines",
        "priority": 2,
    },
    {
        "id": "q_test_dengue",
        "prompt": "Have you had a dengue test (NS1 or IgM)?",
        "kind": "test",
        "key": "dengue_ns1",
        "clusters": ["fever"],
        "options": ["positive", "negative", "not done"],
        "why": "Dengue testing separates dengue from other febrile illnesses, but timing affects the result.",
        "source_key": "ncvbdc_dengue_2023",
        "priority": 3,
    },
    # ---------------- headache ----------------
    {
        "id": "q_headache_onset",
        "prompt": "Did the headache start suddenly or gradually?",
        "kind": "choice",
        "key": "severe headache",
        "clusters": ["headache"],
        "options": ["sudden", "gradual"],
        "why": "A sudden severe headache needs urgent professional assessment.",
        "patient_why": (
            "A headache that starts suddenly is more urgent than one that builds "
            "up gradually."
        ),
        "source_key": "ihs_ichd3_migraine",
        "priority": 2,
        "escalate_option": "sudden",
        # Onset is safety-relevant for a headache even when no stored rule
        # gives it measurable information gain, so it always gets a slot.
        "presentation_critical": True,
    },
    {
        "id": "q_neck_stiffness",
        "prompt": "Do you have neck stiffness or difficulty touching your chin to your chest?",
        "kind": "red_flag",
        "key": "neck stiffness",
        "clusters": ["headache", "fever"],
        "options": [],
        "why": "Neck stiffness with fever is a warning sign requiring emergency assessment.",
        "source_key": "nice_ng143_fever",
        "priority": 1,
    },
    {
        "id": "q_vision",
        "prompt": "Any new vision problems or sensitivity to light?",
        "kind": "symptom",
        "key": "vision problems",
        "clusters": ["headache"],
        "options": [],
        "why": "Visual symptoms change the urgency and the conditions to consider.",
        "source_key": "ihs_ichd3_migraine",
        "priority": 3,
    },
    {
        "id": "q_confusion",
        "prompt": "Has anyone noticed you confused or unusually drowsy?",
        "kind": "red_flag",
        "key": "confusion",
        "clusters": ["headache", "fever"],
        "options": [],
        "why": "Confusion is an emergency warning sign.",
        "source_key": "nice_ng143_fever",
        "priority": 1,
    },
    # ---------------- respiratory ----------------
    {
        "id": "q_cough",
        "prompt": "Do you have a cough?",
        "kind": "symptom",
        "key": "cough",
        "clusters": ["respiratory"],
        "options": [],
        "why": "Cough is the central feature that separates respiratory from other febrile illness.",
        "source_key": "nice_cks_chest_infection",
        "priority": 2,
    },
    {
        "id": "q_sputum",
        "prompt": "Is the cough bringing up phlegm?",
        "kind": "symptom",
        "key": "productive cough",
        "clusters": ["respiratory"],
        "options": [],
        "why": "A productive cough points toward bronchitis or pneumonia rather than an upper airway illness.",
        "source_key": "nice_cks_chest_infection",
        "priority": 3,
    },
    {
        "id": "q_smell_taste",
        "prompt": "Have you lost your sense of smell or taste?",
        "kind": "choice",
        "key": "loss of smell",
        "clusters": ["respiratory", "fever"],
        "options": ["yes", "no"],
        "why": "Loss of smell or taste is characteristic of COVID-19.",
        "source_key": "who_covid_clinical",
        "priority": 2,
    },
    {
        "id": "q_sore_throat",
        "prompt": "Do you have a sore throat?",
        "kind": "symptom",
        "key": "sore throat",
        "clusters": ["respiratory", "fever"],
        "options": [],
        "why": "A sore throat points toward an upper respiratory illness rather than malaria.",
        "source_key": "nice_cks_common_cold",
        "priority": 3,
    },
    {
        "id": "q_sneezing",
        "prompt": "Are you sneezing or having a runny nose?",
        "kind": "symptom",
        "key": "sneezing",
        "clusters": ["respiratory"],
        "options": [],
        "why": "Prominent sneezing favours a common cold over influenza or COVID-19.",
        "source_key": "nice_cks_common_cold",
        "priority": 4,
    },
    {
        "id": "q_contact",
        "prompt": "Have you been in close contact with someone who is unwell with a similar illness?",
        "kind": "exposure",
        "key": "sick_contact",
        "clusters": ["respiratory", "fever"],
        "options": [],
        "why": "Recent close contact raises the probability of a transmissible respiratory infection.",
        "source_key": "who_influenza_fact",
        "priority": 3,
    },
    {
        "id": "q_chest_pain",
        "prompt": "Do you have chest pain?",
        "kind": "red_flag",
        "key": "chest pain",
        "clusters": ["respiratory"],
        "options": [],
        "why": "Chest pain with breathlessness needs urgent professional assessment.",
        "source_key": "who_pneumonia_fact",
        "priority": 1,
    },
    {
        "id": "q_symptom_duration",
        "prompt": "How long have these symptoms lasted (in days)?",
        "kind": "duration",
        "key": None,
        "clusters": ["general", "respiratory", "headache", "gastrointestinal"],
        "options": [],
        "why": "A prolonged course points to different conditions than an acute one.",
        "source_key": "who_tb_guidelines",
        "priority": 2,
    },
    {
        "id": "q_night_sweats",
        "prompt": "Have you had night sweats?",
        "kind": "symptom",
        "key": "night sweats",
        "clusters": ["fever", "respiratory"],
        "options": [],
        "why": "Night sweats with a prolonged cough raise the possibility of tuberculosis.",
        "source_key": "who_tb_guidelines",
        "priority": 3,
    },
    {
        "id": "q_weight_loss",
        "prompt": "Have you lost weight without trying?",
        "kind": "symptom",
        "key": "weight loss",
        "clusters": ["fever", "respiratory"],
        "options": [],
        "why": "Unintended weight loss with prolonged symptoms suggests a chronic infection.",
        "source_key": "who_tb_guidelines",
        "priority": 4,
    },
    # ---------------- urinary ----------------
    {
        "id": "q_burning_urine",
        "prompt": "Does it burn or hurt when you pass urine?",
        "kind": "symptom",
        "key": "burning urination",
        "clusters": ["urinary"],
        "options": [],
        "why": "Pain on urination is a core feature of urinary infection.",
        "source_key": "nice_cks_uti",
        "priority": 2,
    },
    {
        "id": "q_frequency",
        "prompt": "Are you passing urine more often than usual?",
        "kind": "symptom",
        "key": "frequent urination",
        "clusters": ["urinary"],
        "options": [],
        "why": "Urinary frequency supports a urinary cause and helps separate it from other febrile illness.",
        "source_key": "nice_cks_uti",
        "priority": 3,
    },
    # ---------------- gastrointestinal ----------------
    {
        "id": "q_diarrhea",
        "prompt": "Do you have diarrhoea?",
        "kind": "symptom",
        "key": "diarrhea",
        "clusters": ["gastrointestinal", "fever"],
        "options": [],
        "why": "Diarrhoea is the defining feature of gastroenteritis and also occurs in some febrile illnesses.",
        "source_key": "who_diarrhoea_fact",
        "priority": 2,
    },
    # ---------------- history / risk context ----------------
    {
        "id": "q_long_term_condition",
        "prompt": "Do you have a long-term condition such as diabetes, kidney disease or a weakened immune system?",
        "kind": "history",
        "key": "diabetes",
        "clusters": ["general", "fever", "respiratory", "urinary"],
        "options": ["yes", "no"],
        "why": "Long-term conditions change which infections and complications are more likely.",
        "source_key": "mohfw_india_npccds",
        "priority": 3,
    },
    {
        "id": "q_pregnancy",
        "prompt": "Is there any chance you could be pregnant?",
        "kind": "history",
        "key": "pregnancy",
        "clusters": ["general", "fever"],
        "options": ["yes", "no"],
        "why": "Pregnancy changes the urgency and the conditions a professional will consider.",
        "source_key": "who_malaria_guidelines",
        "priority": 2,
    },
    {
        "id": "q_medication",
        "prompt": "Are you taking medicines that suppress the immune system, such as steroids or chemotherapy?",
        "kind": "medication",
        "key": "immunosuppressants",
        "clusters": ["general", "fever", "respiratory"],
        "options": ["yes", "no"],
        "why": "Immunosuppressive treatment raises the risk of severe infection.",
        "source_key": "who_covid_clinical",
        "priority": 4,
    },
    # ---------------- additional discriminating questions ----------------
    {
        "id": "q_eye_pain",
        "prompt": "Do you have pain behind your eyes?",
        "kind": "symptom",
        "key": "pain behind eyes",
        "clusters": ["fever", "headache"],
        "options": [],
        "why": "Retro-orbital pain is described in dengue and helps separate it from other febrile illnesses.",
        "source_key": "ncvbdc_dengue_2023",
        "priority": 2,
    },
    {
        "id": "q_abdominal_pain",
        "prompt": "Do you have abdominal pain?",
        "kind": "symptom",
        "key": "abdominal pain",
        "clusters": ["fever", "gastrointestinal"],
        "options": [],
        "why": "Abdominal pain changes the gastrointestinal and surgical possibilities to consider.",
        "source_key": "nhs_appendicitis",
        "priority": 2,
    },
    {
        "id": "q_worsening",
        "prompt": "Are the symptoms getting worse rather than better?",
        "kind": "symptom",
        "key": "worsening symptoms",
        "clusters": ["general", "fever", "respiratory", "headache"],
        "options": [],
        "why": "A worsening course changes urgency and which conditions are plausible.",
        "patient_why": (
            "Whether your symptoms are improving or getting worse changes the advice."
        ),
        "source_key": "nice_ng143_fever",
        "priority": 2,
        # Progression changes the next-step recommendation even when no
        # disease rule uses it, so it is always considered for these clusters.
        "presentation_critical": True,
    },
    {
        "id": "q_severe_unusual",
        "prompt": "Are you experiencing any severe or unusual symptoms that worry you?",
        "kind": "red_flag",
        "key": "severe symptoms",
        "clusters": ["general"],
        "options": [],
        "why": (
            "A patient-reported severe or unusual symptom is a safety signal that "
            "warrants professional assessment regardless of the pattern."
        ),
        "patient_why": (
            "If something feels severe or unusual, that alone is a reason to seek advice."
        ),
        "source_key": "nice_ng143_fever",
        "priority": 1,
    },
    {
        "id": "q_test_covid",
        "prompt": "Have you had a COVID-19 test?",
        "kind": "test",
        "key": "covid_rat",
        "clusters": ["fever", "respiratory"],
        "options": ["positive", "negative", "not done"],
        "why": "A reported COVID-19 result is direct evidence but its timing changes what it means.",
        "source_key": "who_covid_clinical",
        "priority": 4,
    },
    {
        "id": "q_test_chikungunya",
        "prompt": "Have you had a chikungunya test?",
        "kind": "test",
        "key": "chikungunya_pcr",
        "clusters": ["fever"],
        "options": ["positive", "negative", "not done"],
        "why": "Chikungunya testing separates it from dengue and other febrile illnesses.",
        "source_key": "ncvbdc_chikungunya_2023",
        "priority": 4,
    },
    {
        "id": "q_test_typhoid",
        "prompt": "Have you had a blood culture or typhoid test?",
        "kind": "test",
        "key": "blood_culture",
        "clusters": ["fever", "gastrointestinal"],
        "options": ["positive", "negative", "not done"],
        "why": "Blood culture is the more reliable typhoid test; Widal has important limitations.",
        "source_key": "who_typhoid_fact",
        "priority": 4,
    },
    {
        "id": "q_food_water",
        "prompt": "Have you had unsafe or possibly contaminated food or water recently?",
        "kind": "exposure",
        "key": "contaminated_food_water",
        "clusters": ["gastrointestinal", "fever"],
        "options": [],
        "why": "A relevant food or water exposure raises the probability of infectious gastroenteritis or typhoid.",
        "source_key": "who_diarrhoea_fact",
        "priority": 3,
    },
]

_BY_ID = {question["id"]: question for question in QUESTIONS}


def symptom_clusters(symptoms: list[str]) -> set[str]:
    """Public, deterministic symptom-cluster map (no ML, no guessing)."""
    return _clusters_for(symptoms)


def normalise_symptoms(symptoms: list[str]) -> list[str]:
    """Collapse duplicates such as "fever" and "mild fever".

    A longer phrase that merely contains a shorter reported finding is
    dropped, so the same symptom is not counted twice or asked about again.
    """
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in symptoms or []:
        text = str(item).strip()
        key = text.lower()
        if not text or key in seen:
            continue
        seen.add(key)
        cleaned.append(text)

    result: list[str] = []
    for item in sorted(cleaned, key=lambda s: (len(s.split()), len(s))):
        tokens = set(item.lower().split())
        if any(set(existing.lower().split()) <= tokens for existing in result):
            continue
        result.append(item)
    return result


def _clusters_for(symptoms: list[str]) -> set[str]:
    """Small deterministic symptom -> cluster map (no ML, no guessing)."""
    text = " ".join(symptoms or [])
    clusters: set[str] = {"general"}
    if any(word in text for word in ("fever", "chills", "sweating")):
        clusters.add("fever")
    if any(word in text for word in ("headache", "vision", "dizziness")):
        clusters.add("headache")
    if any(word in text for word in ("cough", "breath", "throat", "nose", "wheez", "sputum")):
        clusters.add("respiratory")
    if any(word in text for word in ("urination", "urine", "urinary")):
        clusters.add("urinary")
    if any(word in text for word in ("diarr", "vomit", "abdominal", "stomach", "nausea")):
        clusters.add("gastrointestinal")
    return clusters


def _keys_for(question: dict) -> list[str]:
    keys = []
    if question.get("key"):
        keys.append(question["key"])
        keys.append(f"absent:{question['key']}")
    if question["kind"] == "test" and question.get("key"):
        keys.append(f"test:{question['key']}:positive")
        keys.append(f"test:{question['key']}:negative")
    if question["kind"] == "exposure" and question.get("key"):
        keys.append(f"exposure:{question['key']}")
    if question["kind"] == "history" and question.get("key"):
        keys.append(f"history:{question['key']}")
    if question["kind"] == "medication" and question.get("key"):
        keys.append(f"medication:{question['key']}")
    return keys


def _question_value(db: Session, question: dict, candidates: list[dict]) -> dict:
    """Measure what this answer could actually change.

    Four independent components, all from stored knowledge:

      * rule impact  - the curated weight of rules this answer would move;
      * separation   - how many current candidates it would push apart
                       (a rule exists for some but not all of them);
      * characteristic - the finding is documented as common/red-flag for a
                       candidate, so its presence or absence is informative;
      * diagnostic   - a test with a stored interpretation rule.

    A question with no component is not asked: it cannot change the
    assessment, so asking it only lengthens the conversation.
    """
    value = {
        "gain": 0.0,
        "impact": 0.0,
        "separation": 0,
        "characteristic": 0,
        "categories": [],
        "separates": [],
        "documented_for": [],
    }
    if not candidates:
        return value

    disease_ids = [c["disease_id"] for c in candidates[:6] if c.get("disease_id")]
    if not disease_ids:
        return value
    names = {c["disease_id"]: c.get("canonical_name", "") for c in candidates}
    keys = _keys_for(question)

    rows = (
        db.query(DiseaseDiscriminator)
        .filter(DiseaseDiscriminator.disease_id.in_(disease_ids),
                DiseaseDiscriminator.finding_key.in_(keys),
                DiseaseDiscriminator.review_status.notin_(_INACTIVE_RULE_STATES))
        .all()
    )
    impact = 0.0
    supports: set[int] = set()
    for rule in rows:
        if rule.direction in (DIRECTION_SUPPORTS, DIRECTION_WEAKENS, DIRECTION_EXCLUDES):
            impact += rule.weight
            if rule.direction == DIRECTION_SUPPORTS:
                supports.add(rule.disease_id)

    separation = 0
    for index, left in enumerate(disease_ids):
        for right in disease_ids[index + 1:]:
            if (left in supports) != (right in supports):
                separation += 1

    characteristic = 0
    documented_for: list[str] = []
    if question.get("key") and question["kind"] != "test":
        characteristic_rows = (
            db.query(DiseaseSymptom.disease_id)
            .filter(DiseaseSymptom.disease_id.in_(disease_ids),
                    DiseaseSymptom.symptom_name == question["key"],
                    DiseaseSymptom.relationship_type.in_([REL_COMMON, REL_RED_FLAG]))
            .distinct()
            .all()
        )
        characteristic = len(characteristic_rows)
        documented_for = [names[row[0]] for row in characteristic_rows
                          if row[0] in names]
        if not characteristic:
            # The finding is not documented for a current candidate, but may
            # still be a characteristic feature of a condition the knowledge
            # base knows. That makes the question presentation-relevant even
            # though it cannot separate today's candidates.
            known = (
                db.query(DiseaseSymptom.id)
                .join(Disease, DiseaseSymptom.disease_id == Disease.id)
                .filter(Disease.status == "ACTIVE",
                        DiseaseSymptom.symptom_name == question["key"],
                        DiseaseSymptom.relationship_type.in_(
                            [REL_COMMON, REL_RED_FLAG]))
                .first()
            )
            if known is not None:
                documented_for = ["documented clinical feature"]

    categories = []
    if question["kind"] == "red_flag":
        categories.append("emergency_symptom")
    if question["kind"] == "duration":
        categories.append("duration_and_progression")
    if question["kind"] in ("history", "medication"):
        categories.append("risk_factor")
    if question["kind"] == "exposure":
        categories.append("exposure")
    if characteristic:
        categories.append("characteristic_finding")
    elif documented_for:
        categories.append("documented_finding")
    if supports or any(rule.direction in (DIRECTION_WEAKENS, DIRECTION_EXCLUDES)
                       for rule in rows):
        categories.append("discriminating")
    if question["kind"] == "test" and rows:
        categories.append("diagnostic_test")

    documented_bonus = 0.16 if documented_for and not characteristic else 0.0
    gain = min(1.0, round(
        0.18 * impact
        + 0.10 * separation
        + 0.12 * min(characteristic, 2)
        + documented_bonus
        + (0.15 if question["kind"] == "test" and rows else 0.0),
        4))

    value.update({
        "gain": gain,
        "impact": round(impact, 3),
        "separation": separation,
        "characteristic": characteristic,
        "categories": list(dict.fromkeys(categories)),
        "separates": [names[item] for item in sorted(supports) if item in names],
        "documented_for": documented_for,
    })
    return value


def presentation_complexity(
    *,
    symptoms: list[str] | None = None,
    severity: str | None = None,
    age: int | None = None,
) -> str:
    """How much questioning a presentation deserves.

    SIMPLE   - a short, apparently ordinary presentation: at most three
               questions, one round.
    STANDARD - a little more going on: at most four questions.
    COMPLEX  - multiple body systems, a non-mild severity, or an age extreme:
               up to six questions over two rounds.
    """
    normalised = normalise_symptoms([str(item) for item in symptoms or []])
    clusters = _clusters_for(normalised)
    meaningful = clusters - {"general"}
    severity_norm = (severity or "").strip().lower()
    if severity_norm == "severe" or len(meaningful) >= 3:
        return "COMPLEX"
    if age is not None and age < 1:
        return "COMPLEX"
    if severity_norm == "moderate":
        return "STANDARD"
    if age is not None and (age < 5 or age >= 65):
        return "STANDARD"
    if meaningful and len(normalised) <= 3:
        return "SIMPLE"
    return "STANDARD"


def _patient_why(question: dict) -> str:
    return (
        question.get("patient_why")
        or PATIENT_WHY_BY_ID.get(question["id"])
        or PATIENT_WHY_BY_KIND.get(question["kind"])
        or "This answer can change the guidance you receive."
    )


def select_questions(
    db: Session,
    *,
    symptoms: list[str] | None = None,
    text: str | None = None,
    severity: str | None = None,
    candidates: list[dict] | None = None,
    answered=None,
    age: int | None = None,
    sex: str | None = None,
    duration_known: bool = True,
    limit: int | None = None,
) -> dict:
    """Return the few questions worth asking next, or an escalation instead."""
    from backend.services.evidence_reasoning import canonical_symptom

    symptom_list = normalise_symptoms([
        canonical_symptom(s) for s in (symptoms or []) if s and s.strip()
    ])
    answered_ids = set(answered or [])
    candidates = candidates or []
    complexity = presentation_complexity(
        symptoms=symptom_list, severity=severity, age=age)
    limit = int(limit or COMPLEXITY_LIMITS[complexity])
    gain_threshold = COMPLEXITY_GAIN_THRESHOLD[complexity]

    # 1. Emergency screening ALWAYS runs first.
    flags = red_flag_engine.evaluate(symptom_list, text, severity)
    urgent = [flag for flag in flags
              if flag.get("action") in ("EMERGENCY_CARE", "URGENT_REVIEW")]
    if urgent:
        return {
            "engine_version": ENGINE_VERSION,
            "screening": "EMERGENCY",
            "questions": [],
            "complexity": complexity,
            "question_limit": 0,
            "max_rounds": 0,
            "message": (
                "A warning pattern was detected, so no ordinary follow-up questions "
                "are asked. Seek urgent or emergency professional care now "
                "(India: 108)."
            ),
            "red_flags": urgent,
        }

    clusters = _clusters_for(symptom_list)
    present = set(symptom_list)
    scored: list[tuple[float, int, dict, dict]] = []

    for question in QUESTIONS:
        if question["id"] in answered_ids:
            continue
        key = question.get("key")
        # Never ask about a symptom the assessment already has.
        if question["kind"] == "symptom" and key in present:
            continue
        if question["kind"] == "red_flag" and key in present:
            continue
        if question["kind"] == "history" and key == "pregnancy":
            # Only ask when the reported sex makes the question applicable.
            if sex and str(sex).strip().lower() not in ("female", "f", "woman"):
                continue
            if age is not None and not (12 <= age <= 55):
                continue
        # Duration is asked only when it is genuinely unknown, but it is
        # relevant for every presentation: it changes whether routine advice
        # is enough. The old fever/respiratory-only guard silently skipped it
        # for gastrointestinal and urinary symptoms.
        if not (set(question["clusters"]) & clusters):
            continue

        value = _question_value(db, question, candidates)
        # With candidates, the measured information gain decides the order; a
        # tiny priority term only breaks ties. Without candidates (no linked
        # knowledge) the cluster/priority fallback applies, because no
        # discrimination can be measured yet.
        if candidates:
            base = 0.0
        else:
            base = 0.30 if question["priority"] <= 2 else 0.18
        scored.append((round(value["gain"] + base, 4),
                       question["priority"], question, value))

    scored.sort(key=lambda item: (-item[0], item[1], item[2]["id"]))

    # Safety first, but at most two, so the list still discriminates. A
    # duration question is included early when duration is genuinely unknown,
    # then at most one test question, then the best discriminating questions.
    # Questions that measure zero information gain are dropped entirely.
    safety = [item for item in scored if item[2]["kind"] == "red_flag"][:2]
    durations = [item for item in scored if item[2]["kind"] == "duration"]
    # 13.4 - disease-named test questions are no longer asked in the
    # conversation. The patient can report a test in the reports/history step,
    # where it is interpreted with its timing and conflicts; asking "have you
    # had a <disease> test?" for undifferentiated symptoms would name an
    # unsupported condition before any evidence exists.
    tests: list = []
    if candidates:
        others = [item for item in scored
                  if item[2]["kind"] not in ("red_flag", "test", "duration")
                  and item[0] >= gain_threshold]
    else:
        others = [item for item in scored
                  if item[2]["kind"] not in ("red_flag", "test", "duration")
                  and item[0] >= gain_threshold]
    # Duration comes first only when it is genuinely unknown: a duration the
    # patient already provided is never asked again. A simple presentation
    # gets one safety question and no test questions; a complex one keeps two
    # safety questions and may include one test.
    duration_question = durations[0] if (not duration_known and durations) else None
    # A presentation-critical question ("is the fever getting worse?", "did
    # the headache start suddenly?") changes the next-step advice even when
    # no stored rule gives it measurable gain, so it keeps one slot. Its
    # cluster filter above already limits it to relevant presentations.
    progression_items = [
        item for item in scored if item[2].get("presentation_critical")
    ]
    if "fever" in clusters:
        # In a febrile presentation the trend question is the one that changes
        # "monitor at home" into "seek advice sooner".
        progression_items.sort(
            key=lambda item: 0 if item[2]["id"] == "q_worsening" else 1)
    progression = progression_items[:1]
    if complexity == "SIMPLE":
        ordered = ([duration_question] if duration_question else [])
        ordered += safety[:1] + progression + others
    else:
        ordered = ([duration_question] if duration_question else [])
        ordered += safety[:2] + progression + tests + others

    selected: list[dict] = []
    seen: set[str] = set()
    for item in ordered:
        question = item[2]
        if question["id"] in seen:
            continue
        seen.add(question["id"])
        selected.append(question)
        if len(selected) >= limit:
            break

    by_id = {item[2]["id"]: item[3] for item in scored}
    questions = []
    for question in selected:
        target = _target_conditions(db, question, candidates)
        value = by_id.get(question["id"], {})
        questions.append({
            "id": question["id"],
            "prompt": question["prompt"],
            "kind": question["kind"],
            "key": question.get("key"),
            "options": question.get("options") or ["yes", "no"],
            "why": question["why"],
            "why_patient": _patient_why(question),
            "source_key": question["source_key"],
            "may_distinguish": target,
            "separates": value.get("separates") or [],
            "documented_for": value.get("documented_for") or [],
            "category": (value.get("categories") or ["presentation_relevance"])[0],
            "categories": value.get("categories") or ["presentation_relevance"],
            "information_gain": value.get("gain", 0.0),
            "presentation_critical": bool(question.get("presentation_critical")),
            "escalate_option": question.get("escalate_option"),
        })

    return {
        "engine_version": ENGINE_VERSION,
        "screening": "ROUTINE",
        "complexity": complexity,
        "question_limit": limit,
        "max_rounds": COMPLEXITY_MAX_ROUNDS[complexity],
        "questions": questions,
        "message": (
            "Answering these can change the assessment. Skip any question you "
            "cannot answer - an unanswered question is treated as unknown, not as "
            "a negative finding."
        ),
        "policy": (
            "Only questions whose answers can change the assessment or the next "
            "step are asked. A simple presentation gets at most three questions; "
            "more are added only when safety or a meaningful assessment needs them."
        ),
    }


def _target_conditions(db: Session, question: dict, candidates: list[dict]) -> list[str]:
    """Name the conditions this answer could actually distinguish.

    Uses the stored discrimination rules instead of guessing from disease
    names. A question with no stored rule for any current candidate returns
    an empty list rather than a misleading one.
    """
    key = question.get("key") or ""
    if not key or not candidates:
        return []
    keys = [key, f"absent:{key}", f"exposure:{key}", f"test:{key}:positive",
            f"test:{key}:negative", f"history:{key}", f"medication:{key}"]
    disease_ids = [c["disease_id"] for c in candidates[:6]]
    rows = (
        db.query(DiseaseDiscriminator.disease_id, Disease.canonical_name)
        .join(Disease, DiseaseDiscriminator.disease_id == Disease.id)
        .filter(DiseaseDiscriminator.disease_id.in_(disease_ids),
                DiseaseDiscriminator.finding_key.in_(keys),
                DiseaseDiscriminator.review_status != "RETIRED")
        .distinct()
        .all()
    )
    names = [name for _, name in rows]
    return list(dict.fromkeys(names))


def describe_question(question_id: str) -> dict | None:
    """Prompt/why text for a stored answer (used by the review screen).

    Returns None for an id the engine does not know, so a stored answer can
    never be presented with invented wording.
    """
    question = _BY_ID.get(question_id)
    if question is None:
        return None
    return {
        "id": question["id"],
        "prompt": question["prompt"],
        "kind": question["kind"],
        "why": question["why"],
    }


def apply_answers(answers) -> dict:
    """Convert question answers into structured assessment inputs.

    Unknown question ids are ignored rather than guessed. A red-flag answer
    sets ``escalate`` so the caller can raise the urgent warning.
    """
    if isinstance(answers, dict):
        pairs = list(answers.items())
    else:
        pairs = []
        for item in answers or []:
            if isinstance(item, dict) and item.get("question_id"):
                pairs.append((item["question_id"], item.get("answer")))

    result: dict = {
        "symptoms": [],
        "negative_findings": [],
        "exposures": [],
        "conditions": [],
        "medications": [],
        "duration_days": None,
        "test_results": {},
        "escalate": False,
        "escalation_reason": None,
        "applied": [],
        "ignored": [],
    }

    for question_id, raw_answer in pairs:
        question = _BY_ID.get(question_id)
        if question is None:
            result["ignored"].append(question_id)
            continue
        answer = _normalize_answer(raw_answer)
        if answer is None:
            result["ignored"].append(question_id)
            continue

        if question["kind"] == "duration":
            days = _as_days(raw_answer)
            if days is not None:
                result["duration_days"] = days
                result["applied"].append(question_id)
            else:
                result["ignored"].append(question_id)
            continue

        if question["kind"] == "test":
            if answer in ("positive", "negative"):
                result["test_results"][question["key"]] = answer
                result["applied"].append(question_id)
            else:
                # "not done" is a real answer but adds no test evidence.
                result["applied"].append(question_id)
            continue

        if question["kind"] == "red_flag":
            if answer == "yes":
                result["symptoms"].append(question["key"])
                result["escalate"] = True
                result["escalation_reason"] = question["why"]
            else:
                result["negative_findings"].append(question["key"])
            result["applied"].append(question_id)
            continue

        if question.get("escalate_option") and answer == question["escalate_option"]:
            result["symptoms"].append(question["key"])
            result["escalate"] = True
            result["escalation_reason"] = question["why"]
            result["applied"].append(question_id)
            continue

        if question["kind"] == "exposure":
            if answer == "yes":
                result["exposures"].append(question["key"])
            else:
                result["negative_findings"].append(question["key"])
            result["applied"].append(question_id)
            continue

        if question["kind"] == "history":
            if answer == "yes":
                result["conditions"].append(question["key"])
            else:
                result["negative_findings"].append(question["key"])
            result["applied"].append(question_id)
            continue

        if question["kind"] == "medication":
            if answer == "yes":
                result["medications"].append(question["key"])
            else:
                result["negative_findings"].append(question["key"])
            result["applied"].append(question_id)
            continue

        # symptom / choice
        if answer == "yes":
            result["symptoms"].append(question["key"])
        elif answer == "no":
            result["negative_findings"].append(question["key"])
        else:
            result["ignored"].append(question_id)
            continue
        result["applied"].append(question_id)

    return result


def _normalize_answer(value) -> str | None:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in ("", "skip", "unknown", "not sure", "maybe", "not_done", "not done"):
        return "not_done" if "done" in text else None
    if text in ("yes", "y", "true", "1"):
        return "yes"
    if text in ("no", "n", "false", "0"):
        return "no"
    if text in ("positive", "negative", "sudden", "gradual"):
        return text
    return text


def _as_days(value) -> int | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return max(0, int(value))
    match = re.search(r"\d+", str(value))
    if match:
        return int(match.group(0))
    return None


__all__ = [
    "QUESTIONS",
    "select_questions",
    "apply_answers",
    "presentation_complexity",
    "symptom_clusters",
    "normalise_symptoms",
    "ENGINE_VERSION",
]
