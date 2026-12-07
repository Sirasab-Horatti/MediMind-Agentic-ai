"""
MediMind NLP - low-level text processing utilities.

Pure-Python helpers used by the symptom extractor:
  * normalisation (lowercase, punctuation, whitespace)
  * tokenisation
  * negation cue detection
  * duration / severity phrase extraction
"""

from __future__ import annotations

import re

# Words that flip the meaning of a nearby symptom ("no fever", "without cough")
NEGATION_CUES = {
    "no", "not", "without", "denies", "deny", "never",
    "none", "cannot", "don't", "do not", "didn't", "did not",
    "doesn't", "does not", "haven't", "have not", "no longer",
}

# Duration phrases such as "for two days" / "since last week"
DURATION_PATTERN = re.compile(
    r"\b(?:for|since|from|past|last)\s+"
    r"((?:a|an|the|one|two|three|four|five|six|seven|eight|nine|ten|\d+|few|several|couple\s+of)\s+"
    r"(?:minutes?|hours?|days?|weeks?|months?|years?))\b",
    re.IGNORECASE,
)

SEVERITY_KEYWORDS = {
    "mild": ["mild", "slight", "slightly", "a little", "minor"],
    "moderate": ["moderate", "uncomfortable", "bothersome"],
    "severe": ["severe", "extreme", "unbearable", "very bad", "intense",
               "worst", "excruciating", "terrible", "serious"],
}


def normalize(text) -> str:
    """Lowercase, strip punctuation, and collapse whitespace.

    Keeps alphabetic characters and spaces only, which matches the
    vocabulary derived from the dataset (all lower-case phrases).
    """
    if not isinstance(text, str):
        return ""
    text = text.lower()
    # Keep apostrophes so contractions like "don't" survive negation checks
    text = re.sub(r"[^a-z'\s]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def tokenize(text: str) -> list[str]:
    """Split normalised text into word tokens."""
    return normalize(text).split()


def has_negation_before(tokens: list[str], index: int, window: int = 3) -> bool:
    """True if a negation cue appears within `window` tokens before index."""
    start = max(0, index - window)
    return any(token in NEGATION_CUES for token in tokens[start:index])


def extract_duration(text: str) -> str | None:
    """Extract phrases like 'for two days' or 'since last week'."""
    match = DURATION_PATTERN.search(text)
    return match.group(0).strip().lower() if match else None


def extract_severity(text: str) -> str | None:
    """Map descriptive words to mild / moderate / severe."""
    lowered = normalize(text)
    for level in ("severe", "moderate", "mild"):
        for keyword in SEVERITY_KEYWORDS[level]:
            if keyword in lowered:
                return level
    return None
