"""
MediMind NLP - symptom extraction from natural-language input.

Pipeline:
  1. normalise the raw user text (lowercase, punctuation, whitespace)
  2. map colloquial expressions to dataset vocabulary via ALIAS_MAP
  3. match dataset symptom phrases (longest-match, whole-word/phrase)
  4. discard symptoms cancelled by negation ("no fever")
  5. de-duplicate and remove phrases contained in longer matched phrases

The vocabulary is derived from the actual dataset (ml/dataset), never
hard-coded: `load_symptom_vocabulary()` reads the CSV directly.

Public API:
    extract_symptoms(text)              -> list[str]
    extract_symptom_details(text)       -> {"symptoms": [...], "negated": [...], ...}
    load_symptom_vocabulary()           -> list[str]
    run_demo(text)                      -> pretty print (CLI demo)
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import pandas as pd

try:  # allow both package-style and direct-script imports
    from .text_processor import (
        NEGATION_CUES,
        extract_duration,
        extract_severity,
        has_negation_before,
        normalize,
        tokenize,
    )
except ImportError:
    from text_processor import (
        NEGATION_CUES,
        extract_duration,
        extract_severity,
        has_negation_before,
        normalize,
        tokenize,
    )

# ------------------------------------------------------------------
# Dataset access
# ------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent
DATASET_PATH = BASE_DIR / "ml" / "dataset" / "symptoms_disease.csv"

_SYMPTOM_CACHE: list[str] | None = None

# ------------------------------------------------------------------
# Colloquial phrase -> dataset symptom vocabulary mapping
# ------------------------------------------------------------------

ALIAS_MAP: dict[str, str] = {
    "temperature": "fever",
    "high temperature": "fever",
    "raised temperature": "fever",
    "feeling feverish": "fever",
    "feverish": "fever",
    "running nose": "runny nose",
    "runny nose": "runny nose",
    "watery nose": "runny nose",
    "nose is running": "runny nose",
    "blocked nose": "nasal congestion",
    "blocked up nose": "nasal congestion",
    "nose is blocked": "nasal congestion",
    "stuffy nose": "nasal congestion",
    "stuffed nose": "nasal congestion",
    "blocked nose and cough": "nasal congestion",
    "mild cough": "cough",
    "light cough": "cough",
    "body pain": "body ache",
    "body pains": "body ache",
    "aching all over": "body ache",
    "heavy head": "headache",
    "head feels heavy": "headache",
    "pain around forehead": "headache",
    "pain around the forehead": "headache",
    "forehead pain": "headache",
    "pain in forehead": "headache",
    "throat irritation": "sore throat",
    "irritated throat": "sore throat",
    "scratchy throat": "sore throat",
    "painful swallowing": "difficulty swallowing",
    "hurts to swallow": "difficulty swallowing",
    "throwing up": "vomiting",
    "puking": "vomiting",
    "feel like vomiting": "nausea",
    "feel sick": "nausea",
    "nauseous": "nausea",
    "feel nauseous": "nausea",
    "feeling nauseous": "nausea",
    "queasy": "nausea",
    "loose motion": "diarrhea",
    "loose motions": "diarrhea",
    "loose stool": "diarrhea",
    "stomach ache": "stomach pain",
    "stomach hurts": "stomach pain",
    "stomach pain": "stomach pain",
    "head hurts": "headache",
    "head pounding": "severe headache",
    "stomach upset": "stomach pain",
    "tummy pain": "stomach pain",
    "belly pain": "stomach pain",
    "head ache": "headache",
    "head pains": "headache",
    "migraine": "severe headache",
    "body ache": "body ache",
    "body pain": "body ache",
    "body pains": "body ache",
    "muscle pain": "muscle pain",
    "joint pains": "joint pain",
    "knee pain": "joint pain",
    "bone pain": "bone pain",
    "cannot sleep": "difficulty sleeping",
    "can't sleep": "difficulty sleeping",
    "not able to sleep": "difficulty sleeping",
    "trouble sleeping": "difficulty sleeping",
    "trouble falling asleep": "difficulty sleeping",
    "hard to breathe": "shortness of breath",
    "breathless": "shortness of breath",
    "difficulty breathing": "difficulty breathing",
    "short of breath": "shortness of breath",
    "cant breathe": "difficulty breathing",
    "chest discomfort": "chest discomfort",
    "tight chest": "chest tightness",
    "heavy chest": "chest tightness",
    "chest tight": "chest tightness",
    "low energy": "fatigue",
    "tired all the time": "fatigue",
    "tiredness": "fatigue",
    "exhausted": "fatigue",
    "no energy": "fatigue",
    "weakness": "weakness",
    "feeling weak": "weakness",
    "dizzy": "dizziness",
    "light headed": "dizziness",
    "lightheaded": "dizziness",
    "spinning sensation": "spinning sensation",
    "sugar problem": "increased thirst",
    "thirsty all the time": "increased thirst",
    "frequent urination": "frequent urination",
    "urinating often": "frequent urination",
    "peeing a lot": "frequent urination",
    "burning while urinating": "burning urination",
    "burning when i pee": "burning urination",
    "pain while urinating": "painful urination",
    "sight problem": "vision problems",
    "blurred sight": "blurred vision",
    "blurry vision": "blurred vision",
    "double vision": "blurred vision",
    "losing weight": "weight loss",
    "lost weight": "weight loss",
    "gaining weight": "weight gain",
    "skin rash": "skin rash",
    "rashes": "skin rash",
    "itchy rash": "itchy rash",
    "hives": "skin rash",
    "red spots": "red rash",
    "gas problem": "gas",
    "bloated": "bloating",
    "bloating": "bloating",
    "acidity": "heartburn",
    "sour taste": "acid reflux",
    "acid brash": "acid reflux",
    "sorethroat": "sore throat",
    "throat pain": "sore throat",
    "throat hurts": "sore throat",
    "pain in throat": "sore throat",
    "coughing": "cough",
    "dry cough": "dry cough",
    "phlegm": "productive cough",
    "mucus cough": "productive cough",
    "wheezy": "wheezing",
    "wheezing": "wheezing",
    "anxious": "anxiety",
    "panic": "anxiety",
    "worrying too much": "excessive worry",
    "feeling low": "persistent sadness",
    "feeling sad": "persistent sadness",
    "very sad": "persistent sadness",
    "depressed": "depression",
    "sad mood": "persistent sadness",
    "can't concentrate": "difficulty concentrating",
    "cannot concentrate": "difficulty concentrating",
    "difficulty focusing": "difficulty concentrating",
    "memory problems": "memory loss",
    "forgetful": "memory loss",
    "forgetting things": "memory loss",
    "night sweating": "night sweats",
    "sweating at night": "night sweats",
    "cold sweat": "cold sweat",
    "shivering": "chills",
    "rigors": "chills",
    "loss of hunger": "loss of appetite",
    "no appetite": "loss of appetite",
    "not hungry": "loss of appetite",
    "appetite loss": "loss of appetite",
    "yellow eyes": "jaundice",
    "yellow skin": "jaundice",
    "yellowish skin": "jaundice",
    "swelling in legs": "swollen legs",
    "swollen feet": "swollen legs",
    "swollen ankles": "swollen legs",
    "puffy face": "swollen eyes",
    "swollen glands in neck": "tender neck glands",
    "ear ache": "ear pain",
    "earache": "ear pain",
    "ear hurting": "ear pain",
    "throat swelling": "swollen tonsils",
    "big tonsils": "swollen tonsils",
    "red eye": "red eyes",
    "eyes red": "red eyes",
    "itchy eyes": "itchy eyes",
    "watery eyes": "watery eyes",
    "eye itching": "itchy eyes",
    "sneezing a lot": "sneezing",
    "sneeze": "sneezing",
    "heavy periods": "heavy periods",
    "irregular menses": "irregular periods",
    "irregular menstrual": "irregular periods",
    "missed periods": "irregular periods",
    "period pain": "painful periods",
    "painful menses": "painful periods",
    "pelvic pain": "pelvic pain",
    "hair fall": "hair thinning",
    "hair loss": "hair thinning",
    "hair falling": "hair thinning",
    "brittle bones": "bone pain",
    "back pain": "back pain",
    "lower back pain": "lower back pain",
    "waist pain": "lower back pain",
    "neck pain": "facial pain",
    "face pain": "facial pain",
    "jaw pain": "jaw pain",
    "tingling": "burning sensation",
    "numbness": "sudden weakness",
    "slurred speech": "speech difficulty",
    "speech problem": "speech difficulty",
    "cannot speak properly": "speech difficulty",
    "fainting": "loss of consciousness",
    "passed out": "loss of consciousness",
    "blacked out": "loss of consciousness",
    "fits": "seizures",
    "convulsions": "seizures",
    "jerking movements": "muscle jerking",
    "shaking hands": "tremor",
    "hand tremor": "tremor",
    "trembling hands": "tremor",
    "tremor": "tremor",
    "tremors": "tremor",
    "slow movements": "slow movement",
    "slow moving": "slow movement",
    "sadness": "persistent sadness",
    "snoring": "snoring",
    "bad smell urine": "strong urine odor",
    "smelly urine": "strong urine odor",
    "dark coloured urine": "dark urine",
    "dark color urine": "dark urine",
    "blood in pee": "blood in urine",
    "blood in stool": "changes in bowel habits",
    "difficulty swallowing": "difficulty swallowing",
    "hard to swallow": "difficulty swallowing",
    "pain swallowing": "difficulty swallowing",
    "deafness": "hearing difficulty",
    "hard of hearing": "hearing difficulty",
    "hearing problems": "hearing difficulty",
    "ringing in ears": "hearing difficulty",
    "vertigo": "spinning sensation",
    "room spinning": "spinning sensation",
    "bumps on skin": "small bumps",
    "lumps on skin": "small bumps",
    "white patches": "red skin patches",
    "red patches on skin": "red skin patches",
    "dry flaky skin": "scaly skin",
    "flaky skin": "scaly skin",
    "peeling skin": "cracked skin",
    "oily face": "oily skin",
    "pimples on face": "pimples",
    "acne breakout": "pimples",
    "black spots": "blackheads",
    "fear of water": "fear of water",
    "afraid of water": "fear of water",
    "sensitivity to sunlight": "light sensitivity",
    "sensitive to light": "light sensitivity",
    "pain behind the eyes": "pain behind eyes",
    "pain behind my eyes": "pain behind eyes",
    "pain in left arm": "pain in left arm",
    "left arm pain": "pain in left arm",
    "sweating a lot": "sweating",
    "excessive sweating": "sweating",
}

# Escaped, word-bounded patterns for alias lookup (longest first)
_ALIAS_PATTERNS = sorted(
    ((re.escape(alias), target) for alias, target in ALIAS_MAP.items()),
    key=lambda pair: len(pair[0]),
    reverse=True,
)


@lru_cache(maxsize=1)
def load_symptom_vocabulary() -> tuple[str, ...]:
    """Load the unique symptom vocabulary from the dataset CSV (cached)."""
    if not DATASET_PATH.exists():
        raise FileNotFoundError(f"Dataset not found at {DATASET_PATH}")
    df = pd.read_csv(DATASET_PATH, usecols=["symptoms"])
    vocabulary: set[str] = set()
    for value in df["symptoms"].dropna():
        for part in str(value).split(","):
            part = part.strip().lower()
            if part:
                vocabulary.add(part)
    # Longest first so "severe headache" wins over "headache"
    return tuple(sorted(vocabulary, key=len, reverse=True))


def get_alias_map() -> dict[str, str]:
    """Expose the alias mapping (useful for the chat assistant / tests)."""
    return dict(ALIAS_MAP)


def _match_vocabulary(cleaned: str, vocabulary: tuple[str, ...],
                      negated_spans: set[int]) -> tuple[list[str], list[str]]:
    """Match dataset symptom phrases in cleaned text.

    Returns (found, negated) symptom lists. A match is discarded when a
    negation cue ("no", "not", "without", ...) appears within 3 tokens
    before it.
    """
    found: list[str] = []
    negated: list[str] = []
    tokens = tokenize(cleaned)

    for symptom in vocabulary:
        pattern = r"\b" + re.escape(symptom) + r"\b"
        for match in re.finditer(pattern, cleaned):
            token_index = len(cleaned[: match.start()].split())
            if token_index in negated_spans or has_negation_before(tokens, token_index):
                negated.append(symptom)
            else:
                found.append(symptom)
            break  # one hit per symptom is enough
    return found, negated


def _apply_aliases(cleaned: str, negated_spans: set[int]) -> list[str]:
    """Rewrite colloquial phrases into dataset vocabulary."""
    resolved: list[str] = []
    for pattern, target in _ALIAS_PATTERNS:
        regex = r"\b" + pattern + r"\b"
        for match in re.finditer(regex, cleaned):
            token_index = len(cleaned[: match.start()].split())
            if token_index in negated_spans:
                continue
            resolved.append(target)
            break
    return resolved


def _strip_contained(symptoms: list[str]) -> list[str]:
    """Remove symptoms fully contained inside another matched symptom."""
    unique = sorted(set(symptoms), key=len, reverse=True)
    kept: list[str] = []
    for symptom in unique:
        if not any(symptom != other and symptom in other for other in kept):
            kept.append(symptom)
    return kept


def extract_symptom_details(text: str) -> dict:
    """Full structured extraction result (used by the agent workflow)."""
    cleaned = normalize(text)
    tokens = tokenize(cleaned)

    # Pre-compute negated token positions so aliases/matches can respect them
    negated_spans: set[int] = set()
    for index, token in enumerate(tokens):
        start = max(0, index - 3)
        if any(t in NEGATION_CUES for t in tokens[start:index]):
            negated_spans.add(index)

    matched, negated = _match_vocabulary(cleaned, load_symptom_vocabulary(), negated_spans)
    aliased = _apply_aliases(cleaned, negated_spans)

    all_symptoms = matched + [a for a in aliased if a not in matched]
    final = _strip_contained(all_symptoms)

    return {
        "symptoms": final,
        "negated_symptoms": sorted(set(negated)),
        "duration": extract_duration(text),
        "severity": extract_severity(text),
    }


def extract_symptoms(text: str) -> list[str]:
    """Extract dataset-compatible symptom names from natural language."""
    if not text or not isinstance(text, str):
        return []
    return extract_symptom_details(text)["symptoms"]


# ------------------------------------------------------------------
# CLI demo: python nlp/symptom_extractor.py "I have fever and headache"
# ------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        demo_text = " ".join(sys.argv[1:])
    else:
        demo_text = "I have severe headache, fever, weakness and nausea since last two days."

    details = extract_symptom_details(demo_text)
    print("Input:", demo_text)
    print("Symptoms:", details["symptoms"])
    if details["negated_symptoms"]:
        print("Negated (ignored):", details["negated_symptoms"])
    print("Duration:", details["duration"])
    print("Severity:", details["severity"])
