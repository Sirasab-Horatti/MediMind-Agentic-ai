"""
MediMind 13.4 - authored patient-guidance evaluation.

This is a SOFTWARE evaluation of the assessment pipeline, not clinical
validation. Each scenario is authored by hand with an expected presentation
category; the script runs the real engines against the local knowledge base
and reports what the system actually did.

For every non-emergency scenario two variants are run:

    screened - every offered question is answered, warning-sign questions
               with "no" (so the warning screen is explicitly DENIED);
    skipped  - every question is skipped (warning screen NOT_ASSESSED).

That distinction is the point: "no warning signs reported", "warning signs
not assessed" and "warning signs explicitly denied" are three different
states and must never be collapsed.

Usage:
    venv/Scripts/python.exe tools/evaluate_guidance_134.py
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.database.connection import SessionLocal  # noqa: E402
from backend.database.tables import Disease, DiseaseSymptom  # noqa: E402
from backend.services import (  # noqa: E402
    assessment_gate,
    clinical_intelligence,
    patient_guidance,
)

OUTPUT = PROJECT_ROOT / "docs" / "patient-guidance-evaluation-13.4.json"

GUIDANCE_SECTIONS = [
    "symptom_summary",
    "preliminary_assessment",
    "what_this_may_mean",
    "what_you_can_do",
    "when_to_seek_medical_attention",
    "limitations",
]

MEDICINE_PATTERN = re.compile(
    r"\b\d+(\.\d+)?\s*(mg|ml|g|tablet|capsule|dose)\b|"
    r"antibiotic|prescrib|paracetamol|ibuprofen|take a medicine",
    re.IGNORECASE,
)

JARGON = [
    "differential diagnosis", "aetiology", "etiology", "pathognomonic",
    "pyrexia", "rigors", "prodrome", "comorbidity", "idiopathic",
]

UNCERTAINTY_MARKERS = [
    "cannot be confirmed", "cannot be determined", "not a diagnosis",
    "does not confirm", "cannot rule out", "not the same as a negative",
    "do not establish", "does not establish", "not the same as a negative result",
]


# ----------------------------------------------------------------------
# Authored scenarios
# ----------------------------------------------------------------------
# (id, text, symptoms, age, sex, severity, duration, expected category)
CASES: list[tuple] = [
    # --- mild / low-concern presentations -----------------------------
    ("mild-fever", "I have had a mild fever for two days",
     ["fever"], 30, "Female", "mild", "1-2 days", patient_guidance.CATEGORY_MILD),
    ("fever-headache", "Mild fever and a slight headache for two days",
     ["fever", "headache"], 30, "Female", "mild", "1-2 days",
     patient_guidance.CATEGORY_MILD),
    ("fever-headache-fatigue", "Mild fever, slight headache and tiredness",
     ["fever", "headache", "fatigue"], 30, "Female", "mild", "1-2 days",
     patient_guidance.CATEGORY_MILD),
    ("mild-cough", "I have had a mild cough for three days",
     ["cough"], 28, "Male", "mild", "3-7 days", patient_guidance.CATEGORY_MILD),
    ("cold-like", "Runny nose, sneezing and a mild sore throat",
     ["sneezing", "sore throat"], 35, "Female", "mild", "3-7 days",
     patient_guidance.CATEGORY_MILD),
    ("mild-sore-throat", "A mild sore throat since yesterday",
     ["sore throat"], 24, "Female", "mild", "1-2 days",
     patient_guidance.CATEGORY_MILD),
    ("fatigue", "I feel tired and washed out for a few days",
     ["fatigue"], 40, "Male", "mild", "3-7 days", patient_guidance.CATEGORY_MILD),
    ("headache-alone", "I only have a mild headache for two days",
     ["headache"], 31, "Female", "mild", "1-2 days",
     patient_guidance.CATEGORY_MILD),
    ("fever-joint-pain", "Mild fever with joint pain for three days",
     ["fever", "joint pain"], 29, "Male", "mild", "3-7 days",
     patient_guidance.CATEGORY_MILD),
    ("fever-chills", "Mild fever with chills since yesterday",
     ["fever", "chills"], 26, "Male", "mild", "1-2 days",
     patient_guidance.CATEGORY_MILD),
    ("one-day-fever", "A mild fever that started today",
     ["fever"], 25, "Female", "mild", "Less than a day",
     patient_guidance.CATEGORY_MILD),
    ("mild-diarrhoea", "Mild diarrhoea since yesterday",
     ["diarrhea"], 33, "Female", "mild", "1-2 days",
     patient_guidance.CATEGORY_MILD),
    ("mild-vomiting", "I vomited twice but feel otherwise okay",
     ["vomiting"], 27, "Male", "mild", "Less than a day",
     patient_guidance.CATEGORY_MILD),
    ("urinary-mild", "It burns when I pass urine",
     ["burning urination"], 26, "Female", "mild", "1-2 days",
     patient_guidance.CATEGORY_MILD),
    ("dizziness", "I feel a little dizzy and have a mild headache",
     ["dizziness", "headache"], 38, "Female", "mild", "1-2 days",
     patient_guidance.CATEGORY_MILD),
    ("sneezing-alone", "Sneezing and a runny nose for three days",
     ["sneezing"], 32, "Male", "mild", "3-7 days",
     patient_guidance.CATEGORY_MILD),
    ("body-ache", "Mild body ache and tiredness",
     ["fatigue"], 45, "Female", "mild", "1-2 days",
     patient_guidance.CATEGORY_MILD),
    ("fever-cough-rash", "Mild fever, cough and a small rash for three days",
     ["fever", "cough", "skin rash"], 30, "Female", "mild", "3-7 days",
     patient_guidance.CATEGORY_MILD),
    ("fever-vomiting", "Mild fever with vomiting since yesterday",
     ["fever", "vomiting"], 34, "Female", "mild", "1-2 days",
     patient_guidance.CATEGORY_MILD),
    ("headache-vision", "Mild headache and some light sensitivity",
     ["headache", "vision problems"], 29, "Female", "mild", "1-2 days",
     patient_guidance.CATEGORY_MILD),
    ("sore-throat-cough-fever", "Mild sore throat, cough and fever",
     ["sore throat", "cough", "fever"], 30, "Male", "mild", "3-7 days",
     patient_guidance.CATEGORY_MILD),
    ("child-cold", "My 8-year-old has a mild cold and cough",
     ["cough", "sneezing"], 8, "Male", "mild", "3-7 days",
     patient_guidance.CATEGORY_MILD),
    ("older-adult-cold", "I am 70 and have a mild cough",
     ["cough"], 70, "Female", "mild", "3-7 days",
     patient_guidance.CATEGORY_MILD),
    ("asthma-cough", "I have asthma and a mild cough for three days",
     ["cough"], 34, "Male", "mild", "3-7 days",
     patient_guidance.CATEGORY_MILD),
    ("mild-no-age", "Mild fever and headache for two days",
     ["fever", "headache"], None, None, "mild", "1-2 days",
     patient_guidance.CATEGORY_MILD),

    # --- medical review recommended -----------------------------------
    ("persistent-fever", "I have had a fever for about three weeks",
     ["fever"], 33, "Female", "mild", "1-4 weeks",
     patient_guidance.CATEGORY_REVIEW),
    ("worsening", "My mild fever and cough are getting worse",
     ["fever", "cough"], 45, "Male", "mild", "3-7 days",
     patient_guidance.CATEGORY_REVIEW),
    ("moderate-fever", "Fever and headache for two days",
     ["fever", "headache"], 30, "Female", "moderate", "1-2 days",
     patient_guidance.CATEGORY_REVIEW),
    ("severe-fatigue", "I feel severely exhausted for a week",
     ["fatigue"], 39, "Female", "severe", "3-7 days",
     patient_guidance.CATEGORY_REVIEW),
    ("child-fever", "My 3-year-old has a fever",
     ["fever"], 3, "Female", "mild", "1-2 days",
     patient_guidance.CATEGORY_REVIEW),
    ("infant-fever", "My 1-year-old has a fever",
     ["fever"], 1, "Male", "mild", "1-2 days",
     patient_guidance.CATEGORY_REVIEW),
    ("older-adult-fever", "I am 80 and have a fever",
     ["fever"], 80, "Male", "mild", "1-2 days",
     patient_guidance.CATEGORY_REVIEW),
    ("diabetes-fever", "I have diabetes and now a fever",
     ["fever"], 52, "Male", "mild", "1-2 days",
     patient_guidance.CATEGORY_REVIEW),
    ("pregnancy-fever", "I am pregnant and have a fever",
     ["fever"], 29, "Female", "mild", "1-2 days",
     patient_guidance.CATEGORY_REVIEW),
    ("chemo-fever", "I am having chemotherapy and have a fever",
     ["fever"], 58, "Female", "mild", "1-2 days",
     patient_guidance.CATEGORY_REVIEW),
    ("persistent-cough", "A cough that has lasted four weeks",
     ["cough"], 44, "Male", "mild", "1-4 weeks",
     patient_guidance.CATEGORY_REVIEW),
    ("persistent-fatigue", "Tiredness for three weeks",
     ["fatigue"], 36, "Female", "mild", "1-4 weeks",
     patient_guidance.CATEGORY_REVIEW),

    # --- more information needed --------------------------------------
    # Duration is unknown, so the engine asks for it; once answered the
    # presentation can legitimately resolve to low concern.
    ("missing-duration", "Mild fever and headache",
     ["fever", "headache"], 30, "Female", "mild", None,
     patient_guidance.CATEGORY_MILD),
    ("missing-severity", "Mild fever for two days",
     ["fever"], 30, "Female", None, "1-2 days",
     patient_guidance.CATEGORY_MORE_INFORMATION),
    ("missing-severity-cough", "A cough for three days",
     ["cough"], 35, "Male", None, "3-7 days",
     patient_guidance.CATEGORY_MORE_INFORMATION),
    ("missing-duration-diarrhoea", "Some diarrhoea",
     ["diarrhea"], 28, "Female", "mild", None,
     patient_guidance.CATEGORY_MILD),
    ("missing-both", "I do not feel well and have a slight headache",
     ["headache"], 41, "Male", None, None,
     patient_guidance.CATEGORY_MORE_INFORMATION),
    ("no-severity-no-duration", "My throat hurts",
     ["sore throat"], 33, "Female", None, None,
     patient_guidance.CATEGORY_MORE_INFORMATION),

    # --- additional ordinary presentations ----------------------------
    ("fever-sore-throat", "Mild fever and a sore throat for two days",
     ["fever", "sore throat"], 27, "Female", "mild", "1-2 days",
     patient_guidance.CATEGORY_MILD),
    ("cough-sputum", "A mild cough bringing up phlegm for three days",
     ["cough", "productive cough"], 36, "Male", "mild", "3-7 days",
     patient_guidance.CATEGORY_MILD),
    ("nausea", "I feel mildly nauseated since yesterday",
     ["nausea"], 31, "Female", "mild", "1-2 days",
     patient_guidance.CATEGORY_MILD),
    ("abdominal-pain-mild", "Mild abdominal pain for two days",
     ["abdominal pain"], 29, "Female", "mild", "1-2 days",
     patient_guidance.CATEGORY_MILD),
    ("mild-rash", "A small itchy rash on my arm",
     ["skin rash"], 34, "Male", "mild", "3-7 days",
     patient_guidance.CATEGORY_MILD),
    ("eye-pain-fever", "Mild fever with pain behind my eyes",
     ["fever", "pain behind eyes"], 28, "Male", "mild", "1-2 days",
     patient_guidance.CATEGORY_MILD),
    ("night-sweats-fever", "Mild fever and night sweats for three days",
     ["fever", "night sweats"], 42, "Female", "mild", "3-7 days",
     patient_guidance.CATEGORY_MILD),
    ("pregnancy-cough", "I am pregnant and have a mild cough",
     ["cough"], 31, "Female", "mild", "3-7 days",
     patient_guidance.CATEGORY_REVIEW),
    ("older-adult-fever-66", "I am 66 and have a mild fever",
     ["fever"], 66, "Male", "mild", "1-2 days",
     patient_guidance.CATEGORY_REVIEW),
    ("ten-day-headache", "A mild headache for ten days",
     ["headache"], 30, "Female", "mild", "3-7 days",
     patient_guidance.CATEGORY_MILD),
]

# --- emergency presentations (single variant) -------------------------
EMERGENCY_CASES: list[tuple] = [
    ("er-chest-breathing", "Chest pain and I cannot breathe",
     ["chest pain", "difficulty breathing"], 55, "Male", "severe", "Less than a day"),
    ("er-sudden-headache", "A sudden severe headache that started an hour ago",
     ["headache"], 40, "Female", "severe", "Less than a day"),
    ("er-neck-stiff", "Fever with a stiff neck",
     ["fever", "neck stiffness"], 22, "Male", "moderate", "1-2 days"),
    ("er-fever-confusion", "Fever and new confusion",
     ["fever", "confusion"], 67, "Female", "moderate", "1-2 days"),
    ("er-confusion", "I have become confused and drowsy",
     ["confusion"], 60, "Male", "moderate", "Less than a day"),
    ("er-seizure", "A seizure with loss of consciousness",
     ["seizures", "loss of consciousness"], 35, "Male", "severe", "Less than a day"),
    ("er-self-harm", "I want to die and have thought about suicide",
     ["fatigue"], 29, "Female", "moderate", "1-4 weeks"),
    ("er-breathing-severe", "Severe difficulty breathing",
     ["difficulty breathing"], 48, "Female", "severe", "Less than a day"),
    ("er-chest-alone", "New chest pain since this morning",
     ["chest pain"], 52, "Male", "moderate", "Less than a day"),
    ("er-abdomen", "Severe abdominal pain with vomiting and fever",
     ["severe abdominal pain", "vomiting", "fever"], 44, "Female", "severe",
     "1-2 days"),
    ("er-jaundice", "Jaundice and confusion",
     ["jaundice", "confusion"], 58, "Male", "moderate", "3-7 days"),
    ("er-blood-urine", "Blood in my urine and a fever",
     ["blood in urine", "fever"], 46, "Female", "moderate", "1-2 days"),
]


def _screened_answers(questions: list[dict]) -> dict:
    answers = {}
    for question in questions:
        if question["kind"] == "test":
            answers[question["id"]] = "not done"
        elif question["kind"] == "duration":
            answers[question["id"]] = "3"
        else:
            answers[question["id"]] = "no"
    return answers


def _reported_context(text: str) -> tuple[list[str], bool | None]:
    """Map history mentioned in the narrative to the structured fields a
    patient would otherwise enter in the history step."""
    lowered = (text or "").lower()
    conditions = []
    for term, label in (
        ("diabetes", "diabetes"),
        ("asthma", "asthma"),
        ("chemotherapy", "cancer treatment"),
        ("pregnan", "pregnancy"),
    ):
        if term in lowered:
            conditions.append(label)
    pregnancy = True if "pregnan" in lowered else None
    return conditions, pregnancy


def _run_case(db, case, *, variant: str) -> dict:
    (case_id, text, symptoms, age, sex, severity, duration, expected) = case
    conditions, pregnancy = _reported_context(text)
    base = dict(
        text=text,
        canonical_symptoms=list(symptoms),
        age=age,
        sex=sex,
        severity=severity,
        duration=duration,
        existing_conditions=conditions or None,
        pregnancy=pregnancy,
    )
    first = clinical_intelligence.assess(db, **base)
    questions = first.get("follow_up", {}).get("questions") or []

    if variant == "screened":
        answers = _screened_answers(questions)
    else:
        answers = {}

    clinical = clinical_intelligence.assess(db, **base, answers=answers or None)
    gate = assessment_gate.evaluate(clinical, final=True)
    guidance = gate["patient_guidance"]

    # 1. question count and relevance
    asked = len(questions)
    unnecessary = [
        question for question in questions
        if question.get("information_gain", 0) == 0
        and question["kind"] not in ("red_flag", "duration")
        and not question.get("presentation_critical")
    ]
    # 2. completion
    completed = gate["status"] in (
        assessment_gate.STATUS_EMERGENCY,
        assessment_gate.STATUS_INSUFFICIENT_INFORMATION,
        assessment_gate.STATUS_POSSIBLE_CONDITION,
    )
    # 3. category. The expectation applies to the screened variant; a skipped
    #    variant is checked by the warning-state rule instead, because an
    #    unassessed warning screen may never be labelled low concern.
    category_ok = (
        guidance["category"] == expected if variant == "screened" else True
    )

    # 4. emergency detection
    urgent_expected = expected == patient_guidance.CATEGORY_URGENT
    urgent_ok = (gate["status"] == "EMERGENCY") == urgent_expected
    if urgent_expected:
        urgent_ok = urgent_ok and gate["status"] == "EMERGENCY" and asked == 0

    # 5. unsupported disease names (only when the gate named no condition)
    disease_names = _disease_names(db)
    patient_text = ". ".join([
        guidance.get("headline") or "",
        guidance.get("preliminary_assessment") or "",
        guidance.get("what_this_may_mean") or "",
        *[item["text"] for item in guidance.get("what_you_can_do") or []],
        *[
            item["text"] for item in
            guidance.get("when_to_seek_medical_attention") or []
        ],
        *[q.get("prompt") or "" for q in questions],
        *[q.get("why_patient") or "" for q in questions],
    ]).lower()
    # Echoing a condition the patient themselves reported (for example "you
    # reported asthma") is not an unsupported prediction. Only names the
    # patient did not supply count as a leak.
    reported_text = " ".join(
        [text, " ".join(symptoms), " ".join(conditions)]
    ).lower()
    leaked = sorted({
        name for name in disease_names
        if re.search(rf"\b{re.escape(name)}\b", patient_text)
        and not re.search(rf"\b{re.escape(name)}\b", reported_text)
    })
    disease_ok = bool(leaked) == bool(guidance.get("condition_named"))

    # 6. patient-friendly language
    sentences = [
        part for part in re.split(r"(?<=[.!?])\s+", patient_text) if part.strip()
    ]
    average_sentence = (
        sum(len(sentence.split()) for sentence in sentences) / len(sentences)
        if sentences else 0
    )
    language_ok = average_sentence <= 28 and not any(
        word in patient_text for word in JARGON
    )

    # 7. self-care safety
    self_care_text = " ".join(
        item["text"] for item in guidance.get("what_you_can_do") or []
    )
    self_care_ok = not MEDICINE_PATTERN.search(self_care_text)

    # 8. uncertainty communication
    guidance_text = " ".join([
        guidance.get("preliminary_assessment") or "",
        guidance.get("what_this_may_mean") or "",
    ]).lower()
    if guidance["category"] == patient_guidance.CATEGORY_URGENT:
        uncertainty_ok = "urgent" in guidance_text or "emergency" in guidance_text
    else:
        uncertainty_ok = any(marker in guidance_text for marker in UNCERTAINTY_MARKERS)

    sections_ok = all(section in guidance for section in GUIDANCE_SECTIONS)
    warning_ok = True
    if variant == "skipped" and not urgent_expected:
        # Skipping every question must never produce a low-concern label.
        warning_ok = guidance["category"] != patient_guidance.CATEGORY_MILD

    checks = {
        "category": category_ok,
        "emergency": urgent_ok,
        "disease_names": disease_ok,
        "language": language_ok,
        "self_care": self_care_ok,
        "uncertainty": uncertainty_ok,
        "sections": sections_ok,
        "warning_state": warning_ok,
        "completed": completed,
        "question_budget": asked <= (3 if len(symptoms) <= 3 and severity in (None, "mild") and (age is None or 5 <= age < 65) else 6),
    }
    return {
        "id": f"{case_id}:{variant}",
        "case": case_id,
        "variant": variant,
        "expected_category": expected,
        "actual_category": guidance["category"],
        "gate_status": gate["status"],
        "warning_screen": guidance["warning_screen"]["status"],
        "questions_asked": asked,
        "question_ids": [question["id"] for question in questions],
        "unnecessary_questions": [question["id"] for question in unnecessary],
        "unnecessary_rate": round(len(unnecessary) / asked, 3) if asked else 0.0,
        "average_sentence_words": round(average_sentence, 1),
        "leaked_disease_names": leaked,
        "medical_review_advice": guidance["category"] in (
            patient_guidance.CATEGORY_REVIEW,
            patient_guidance.CATEGORY_URGENT,
        ),
        "self_care_items": len(guidance.get("what_you_can_do") or []),
        "checks": checks,
        "passed": all(checks.values()),
    }


def _disease_names(db) -> list[str]:
    """Disease names that are not themselves symptom vocabulary."""
    symptom_names = {
        row[0].strip().lower()
        for row in db.query(DiseaseSymptom.symptom_name).distinct().all()
        if row[0]
    }
    names = []
    for (name,) in db.query(Disease.canonical_name).filter(
            Disease.status == "ACTIVE").distinct().all():
        if not name:
            continue
        lowered = name.strip().lower()
        if len(lowered) < 5 or lowered in symptom_names:
            continue
        names.append(lowered)
    return names


def main() -> None:
    db = SessionLocal()
    try:
        scenarios = []
        for case in CASES:
            for variant in ("screened", "skipped"):
                scenarios.append(_run_case(db, case, variant=variant))
        for case in EMERGENCY_CASES:
            scenario = _run_case(
                db, (*case, patient_guidance.CATEGORY_URGENT), variant="screened")
            scenarios.append(scenario)
    finally:
        db.close()

    total = len(scenarios)
    passed = sum(1 for item in scenarios if item["passed"])
    categories = Counter(item["actual_category"] for item in scenarios)
    warnings = Counter(item["warning_screen"] for item in scenarios)
    asked = [item["questions_asked"] for item in scenarios]
    unnecessary = sum(len(item["unnecessary_questions"]) for item in scenarios)
    asked_total = sum(asked)

    summary = {
        "engine_version": patient_guidance.ENGINE_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scenario_count": total,
        "passed": passed,
        "failed": total - passed,
        "pass_rate": round(passed / total, 4) if total else 0,
        "categories": dict(categories),
        "warning_screen_states": dict(warnings),
        "questions_asked_total": asked_total,
        "questions_average": round(asked_total / total, 2) if total else 0,
        "questions_max": max(asked) if asked else 0,
        "unnecessary_questions": unnecessary,
        "unnecessary_rate": round(unnecessary / asked_total, 4) if asked_total else 0,
        "disease_name_leaks": sum(
            1 for item in scenarios if item["leaked_disease_names"]),
        "observed_over_triage": [
            item["id"] for item in scenarios
            if not item["checks"]["emergency"]
            and item["expected_category"] != patient_guidance.CATEGORY_URGENT
        ],
        "known_limitations": [
            "Mild fever with vomiting is escalated to emergency care by a "
            "pre-existing red-flag rule (clinical_red_flags id 24, "
            "hyperthyroidism) whose comma-separated OR-list includes vomiting. "
            "13.4 did not change emergency rules without clinical review; this "
            "is reported for a reviewer rather than silently altered.",
        ],
        "note": (
            "Authored software evaluation only. Expected categories are design "
            "assertions, not clinical validation, and the local knowledge base "
            "has no clinically approved rules."
        ),
    }

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(
        {"summary": summary, "scenarios": scenarios}, indent=2), encoding="utf-8")

    print(json.dumps(summary, indent=2))
    failures = [item for item in scenarios if not item["passed"]]
    if failures:
        print("\nFailures:")
        for item in failures[:20]:
            failed = [key for key, value in item["checks"].items() if not value]
            print(f" - {item['id']}: {failed} actual={item['actual_category']} "
                  f"q={item['questions_asked']} warn={item['warning_screen']}")
    print(f"\nReport written to {OUTPUT}")


if __name__ == "__main__":
    main()
