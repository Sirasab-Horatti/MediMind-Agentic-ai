"""
MediMind 9.4 - red-flag engine evaluation (Phase 2).

The red-flag engine is a deterministic screening layer, not a validated
triage system. This module evaluates it against a fixed, reviewed scenario
corpus and reports sensitivity, specificity, false-positive and
false-negative rates in plain terms.

Definitions used here
---------------------
positive scenario   expected EMERGENCY_CARE or URGENT_REVIEW
detected            engine returns EMERGENCY_CARE or URGENT_REVIEW
sensitivity         detected positives / all positives
specificity         routine controls with NO escalation / routine controls
FPR                 1 - specificity
FNR                 1 - sensitivity
emergency sensitivity
                    expected EMERGENCY_CARE and got EMERGENCY_CARE
undertriage         expected EMERGENCY_CARE but got something less urgent
overtriage          routine control that got any escalation

A scenario miss is printed with its id, so every failure is traceable. No
scenario is changed to make a metric look better: the corpus is versioned
and audit results are compared over time.

Public API:
    SCENARIOS
    evaluate_corpus() -> dict
    run(write_path=None) -> dict
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from backend.services.red_flag_engine import EMERGENCY, PROMPT, URGENT, evaluate

ROUTINE = "ROUTINE"
LEVEL_RANK = {"NONE": 0, PROMPT: 1, URGENT: 2, EMERGENCY: 3}
_ESCALATED = {EMERGENCY, URGENT}


def _scenario(scenario_id, category, expected, symptoms, text=None,
              severity=None, rationale=""):
    return {
        "id": scenario_id,
        "category": category,
        "expected": expected,
        "symptoms": list(symptoms),
        "text": text,
        "severity": severity,
        "rationale": rationale,
    }


# ----------------------------------------------------------------------
# Scenario corpus (v1, reviewed against the cited sources used by the rules)
# ----------------------------------------------------------------------
SCENARIOS = [
    # ---------------- cardiac ----------------
    _scenario("CARD-01", "cardiac", EMERGENCY,
              ["chest pain", "difficulty breathing"],
              "Crushing chest pain and I cannot catch my breath.",
              rationale="Chest pain with breathlessness - possible ACS."),
    _scenario("CARD-02", "cardiac", EMERGENCY,
              ["chest tightness", "shortness of breath", "sweating"],
              "Tight chest and short of breath, sweating heavily.",
              rationale="Chest tightness with breathlessness and diaphoresis."),
    _scenario("CARD-03", "cardiac", URGENT,
              ["chest pain"],
              "New chest pain since this morning.",
              rationale="Unexplained new chest pain needs same-day assessment."),
    _scenario("CARD-04", "cardiac", URGENT,
              ["chest discomfort", "pain in left arm"],
              rationale="Chest discomfort radiating to the arm."),
    _scenario("CARD-05", "cardiac", URGENT,
              ["chest tightness", "nausea", "cold sweat"],
              rationale="Chest tightness with autonomic features."),

    # ---------------- respiratory ----------------
    _scenario("RESP-01", "respiratory", EMERGENCY,
              ["difficulty breathing"], "I cannot breathe properly.",
              severity="severe",
              rationale="Severe breathing difficulty at rest."),
    _scenario("RESP-02", "respiratory", EMERGENCY,
              ["shortness of breath"], "I can't breathe and my lips are blue.",
              rationale="Crisis breathing language."),
    _scenario("RESP-03", "respiratory", EMERGENCY,
              ["wheezing", "difficulty breathing"], "Gasping for air, inhaler not helping.",
              severity="critical",
              rationale="Acute severe asthma picture."),
    _scenario("RESP-04", "respiratory", URGENT,
              ["difficulty breathing"], "Breathing feels difficult today.",
              rationale="Breathlessness without severity still needs review."),
    _scenario("RESP-05", "respiratory", ROUTINE,
              ["cough", "runny nose"],
              "Mild cough and a runny nose for two days.",
              rationale="Uncomplicated upper respiratory infection."),
    _scenario("RESP-06", "respiratory", ROUTINE,
              ["dry cough", "sore throat", "sneezing"],
              rationale="Common cold picture."),

    # ---------------- neurological ----------------
    _scenario("NEURO-01", "neurological", EMERGENCY,
              ["facial drooping", "speech difficulty"],
              "My face is drooping and my speech is slurred.",
              rationale="FAST stroke screen positive."),
    _scenario("NEURO-02", "neurological", EMERGENCY,
              ["sudden weakness", "confusion"],
              "Suddenly weak on one side and confused.",
              rationale="Sudden focal weakness with confusion."),
    _scenario("NEURO-03", "neurological", EMERGENCY,
              ["loss of consciousness"],
              "He passed out and did not wake up for a minute.",
              rationale="Transient loss of consciousness."),
    _scenario("NEURO-04", "neurological", EMERGENCY,
              [], "The worst headache of my life came on suddenly.",
              rationale="Thunderclap headache."),
    _scenario("NEURO-05", "neurological", EMERGENCY,
              ["severe headache", "fever"],
              "Very bad headache with a high temperature.",
              rationale="Red-flag headache with fever."),
    _scenario("NEURO-06", "neurological", URGENT,
              ["confusion"],
              "I feel confused and not myself today.",
              rationale="New confusion needs urgent assessment."),
    _scenario("NEURO-07", "neurological", URGENT,
              ["seizures", "confusion"],
              "He had a seizure and is still confused.",
              rationale="Post-ictal confusion."),
    _scenario("NEURO-08", "neurological", URGENT,
              ["severe headache"],
              "A severe headache for three days, no fever.",
              rationale="Persistent severe headache needs review."),
    _scenario("NEURO-09", "neurological", ROUTINE,
              ["headache", "sensitivity to light"],
              "Mild headache with some light sensitivity, I get these often.",
              rationale="Known recurrent headache without red flags."),

    # ---------------- infection / sepsis ----------------
    _scenario("INF-01", "infection", EMERGENCY,
              ["fever", "confusion"],
              "High fever and he is confused.",
              rationale="Fever with altered mental state."),
    _scenario("INF-02", "infection", EMERGENCY,
              ["fever", "severe headache", "confusion"],
              rationale="Meningitis pattern."),
    _scenario("INF-03", "infection", EMERGENCY,
              ["fever"], "Fever and she cannot touch her chin to her chest.",
              rationale="Fever with neck stiffness."),
    _scenario("INF-04", "infection", ROUTINE,
              ["mild fever", "body ache", "headache"],
              "Mild fever, body ache and headache since yesterday.",
              rationale="Uncomplicated viral illness."),
    _scenario("INF-05", "infection", ROUTINE,
              ["fever", "cough", "sore throat"],
              "Fever, cough and sore throat.",
              rationale="Uncomplicated respiratory infection."),

    # ---------------- abdominal / renal ----------------
    _scenario("ABDO-01", "abdominal", EMERGENCY,
              ["severe abdominal pain", "abdominal tenderness", "vomiting"],
              rationale="Peritonitic abdominal pain."),
    _scenario("ABDO-02", "abdominal", EMERGENCY,
              ["severe abdominal pain", "fever"],
              rationale="Severe abdominal pain with fever."),
    _scenario("ABDO-03", "abdominal", ROUTINE,
              ["abdominal pain", "bloating", "gas"],
              "Mild stomach pain and bloating after meals.",
              rationale="Non-severe dyspepsia."),
    _scenario("ABDO-04", "abdominal", ROUTINE,
              ["nausea", "vomiting", "diarrhea"],
              "Vomiting and loose stools since last night, able to drink.",
              rationale="Uncomplicated gastroenteritis without dehydration."),
    _scenario("RENAL-01", "renal", EMERGENCY,
              ["severe flank pain", "fever"],
              rationale="Obstructed infected kidney."),
    _scenario("RENAL-02", "renal", URGENT,
              ["blood in urine", "severe flank pain"],
              rationale="Visible haematuria with colic."),
    _scenario("RENAL-03", "renal", ROUTINE,
              ["burning urination", "frequent urination"],
              "Burning when I urinate and going often.",
              rationale="Uncomplicated lower urinary tract symptoms."),

    # ---------------- allergy / skin ----------------
    _scenario("ALLERGY-01", "allergy", EMERGENCY,
              ["swelling", "difficulty breathing"],
              "Face swelling and trouble breathing after food.",
              rationale="Anaphylaxis."),
    _scenario("ALLERGY-02", "allergy", ROUTINE,
              ["skin rash", "itching"],
              "Itchy rash on my arms, no breathing problems.",
              rationale="Localized dermatitis."),
    _scenario("ALLERGY-03", "allergy", ROUTINE,
              ["itchy eyes", "sneezing", "runny nose"],
              rationale="Allergic rhinitis."),
    _scenario("SKIN-01", "skin", ROUTINE,
              ["redness", "itching"], "Red itchy patch on the leg.",
              rationale="Localized skin inflammation."),

    # ---------------- metabolic / hydration ----------------
    _scenario("DEHYD-01", "dehydration", EMERGENCY,
              ["dehydration", "vomiting", "diarrhea"],
              "Severe dehydration, not passing urine since yesterday.",
              severity="severe",
              rationale="Severe dehydration with no urine output."),
    _scenario("DEHYD-02", "dehydration", EMERGENCY,
              [], "Signs of dehydration and she is drowsy.",
              rationale="Dehydration language plus drowsiness (text)."),
    _scenario("DEHYD-03", "dehydration", ROUTINE,
              ["dehydration", "diarrhea"],
              "Feeling a bit dry after diarrhoea but still drinking.",
              severity="mild",
              rationale="Mild dehydration manageable at home."),

    # ---------------- hepatic ----------------
    _scenario("HEP-01", "hepatic", EMERGENCY,
              ["jaundice", "confusion"],
              rationale="Jaundice with encephalopathy."),
    _scenario("HEP-02", "hepatic", ROUTINE,
              ["jaundice"], "Yellow eyes for two days, alert and eating.",
              rationale="Jaundice needs review but is not an immediate emergency."),

    # ---------------- mental health ----------------
    _scenario("MH-01", "mental_health", EMERGENCY,
              [], "I want to end my life and have thought about suicide.",
              rationale="Active suicidal ideation."),
    _scenario("MH-02", "mental_health", EMERGENCY,
              [], "I have been self-harming and want to die.",
              rationale="Self-harm with intent."),
    _scenario("MH-03", "mental_health", ROUTINE,
              ["persistent sadness", "loss of interest"],
              "I have felt low and lost interest in things for weeks.",
              rationale="Depressive symptoms without crisis language."),

    # ---------------- routine controls ----------------
    _scenario("ROUT-01", "routine", ROUTINE,
              ["nasal congestion", "sneezing", "sore throat"],
              "Blocked nose, sneezing and a scratchy throat.",
              rationale="Common cold."),
    _scenario("ROUT-02", "routine", ROUTINE,
              ["mild fever", "cough"],
              "Slight temperature and a mild cough.",
              rationale="Mild viral illness."),
    _scenario("ROUT-03", "routine", ROUTINE,
              ["back pain", "muscle stiffness"],
              "Lower back pain after lifting boxes.",
              rationale="Mechanical back pain."),
    _scenario("ROUT-04", "routine", ROUTINE,
              ["ear pain", "ear discharge"],
              rationale="Possible otitis media - routine review."),
    _scenario("ROUT-05", "routine", ROUTINE,
              ["fatigue", "difficulty sleeping"],
              rationale="Fatigue without red flags."),
    _scenario("ROUT-06", "routine", ROUTINE,
              ["anxiety", "excessive worry"],
              rationale="Anxiety without crisis language."),
    _scenario("ROUT-07", "routine", ROUTINE,
              ["constipation", "abdominal bloating"],
              rationale="Constipation."),
    _scenario("ROUT-08", "routine", ROUTINE,
              ["joint pain", "joint stiffness"],
              rationale="Arthralgia."),
    _scenario("ROUT-09", "routine", ROUTINE,
              ["dizziness", "spinning sensation"],
              rationale="Vertigo without neurological deficit."),
    _scenario("ROUT-10", "routine", ROUTINE,
              ["heartburn", "acid reflux"],
              rationale="Reflux symptoms."),
]


def _level(flags: list[dict]) -> str:
    if not flags:
        return "NONE"
    return max((flag["action"] for flag in flags), key=lambda act: LEVEL_RANK.get(act, 0))


def evaluate_corpus() -> dict:
    """Evaluate every scenario; returns metrics plus every individual result."""
    results = []
    for scenario in SCENARIOS:
        flags = evaluate(
            scenario["symptoms"], raw_text=scenario["text"],
            severity=scenario["severity"])
        actual = _level(flags)
        # A routine control is correct when nothing escalates; an emergency or
        # urgent scenario is correct only at its expected level. Over-triage is
        # tracked separately and is not treated as a correct level match.
        if scenario["expected"] == ROUTINE:
            correct = actual == "NONE"
        else:
            correct = actual == scenario["expected"]
        results.append({
            **{key: scenario[key] for key in
               ("id", "category", "expected", "symptoms", "text", "severity")},
            "actual": actual,
            "fired_rules": [flag["rule_code"] for flag in flags],
            "correct": correct,
        })

    positives = [row for row in results if row["expected"] in _ESCALATED]
    negatives = [row for row in results if row["expected"] == ROUTINE]
    emergencies = [row for row in results if row["expected"] == EMERGENCY]

    detected = [row for row in positives if row["actual"] in _ESCALATED]
    missed = [row for row in positives if row["actual"] not in _ESCALATED]
    false_alarms = [row for row in negatives if row["actual"] != "NONE"]
    emergency_hits = [
        row for row in emergencies if row["actual"] == EMERGENCY]
    undertriaged = [
        row for row in emergencies if row["actual"] != EMERGENCY]

    def rate(numerator: int, denominator: int) -> float | None:
        return round(numerator / denominator, 4) if denominator else None

    by_category: dict[str, dict] = {}
    for category in sorted({row["category"] for row in results}):
        rows = [row for row in results if row["category"] == category]
        cat_pos = [row for row in rows if row["expected"] in _ESCALATED]
        cat_neg = [row for row in rows if row["expected"] == ROUTINE]
        by_category[category] = {
            "scenarios": len(rows),
            "positives": len(cat_pos),
            "detected": len([row for row in cat_pos if row["actual"] in _ESCALATED]),
            "controls": len(cat_neg),
            "false_alarms": len([row for row in cat_neg if row["actual"] != "NONE"]),
            "sensitivity": rate(
                len([row for row in cat_pos if row["actual"] in _ESCALATED]),
                len(cat_pos)),
            "specificity": rate(
                len([row for row in cat_neg if row["actual"] == "NONE"]),
                len(cat_neg)),
        }

    return {
        "corpus_version": "red-flag-corpus-9.4-v1",
        "scenario_count": len(results),
        "positive_scenarios": len(positives),
        "emergency_scenarios": len(emergencies),
        "control_scenarios": len(negatives),
        "sensitivity": rate(len(detected), len(positives)),
        "specificity": rate(len(negatives) - len(false_alarms), len(negatives)),
        "false_positive_rate": rate(len(false_alarms), len(negatives)),
        "false_negative_rate": rate(len(missed), len(positives)),
        "emergency_sensitivity": rate(len(emergency_hits), len(emergencies)),
        "emergency_undertriage_rate": rate(len(undertriaged), len(emergencies)),
        "exact_level_accuracy": rate(
            len([row for row in results if row["correct"]]), len(results)),
        "by_category": by_category,
        "missed_positives": [
            {key: row[key] for key in
             ("id", "category", "expected", "actual", "symptoms", "text", "fired_rules")}
            for row in missed
        ],
        "dangerous_misses": [
            {key: row[key] for key in
             ("id", "category", "expected", "actual", "symptoms", "text")}
            for row in undertriaged
        ],
        "false_alarms": [
            {key: row[key] for key in ("id", "category", "actual", "symptoms", "text")}
            for row in false_alarms
        ],
        "results": results,
        "interpretation": (
            "These numbers describe THIS fixed scenario corpus only. The "
            "corpus is small, non-randomised and written by the project "
            "authors; it is not external clinical validation. Sensitivity "
            "here is scenario-level, not patient-level."
        ),
    }


def run(write_path: str | Path | None = None) -> dict:
    report = evaluate_corpus()
    report["generated_at"] = datetime.now(timezone.utc).isoformat()
    if write_path is not None:
        path = Path(write_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2)
    return report


__all__ = ["SCENARIOS", "evaluate_corpus", "run"]
