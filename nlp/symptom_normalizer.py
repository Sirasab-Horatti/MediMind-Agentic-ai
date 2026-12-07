"""
MediMind 9.1 - symptom concept normalization (Phase 3/4).

The 5.0 extractor maps colloquial phrases to the dataset vocabulary, but a
patient may describe the same concept in many ways ("pain in the chest",
"tightness in chest", "chest discomfort") or misspell it. This module adds
a conservative normalization layer that:

  * keeps the ORIGINAL patient text verbatim (nothing is discarded)
  * canonicalizes supported non-English input first (5.0 language service)
  * maps curated variants and misspellings to canonical concepts
  * accepts optional aliases from the symptom_dictionary (DB-backed)
  * respects negation ("no chest pain" is not a reported symptom)
  * reports which method matched, so recognition stays explainable

It never invents a symptom that is not in the canonical vocabulary and it
is deliberately conservative: fuzzy matching requires a close string match
on a same-length phrase and is skipped for short words.

Public API:
    normalize_symptoms(text, language="auto", extra_aliases=None) -> dict
    canonical_symptoms(text, language="auto") -> list[str]
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from nlp.symptom_extractor import load_symptom_vocabulary
from nlp.text_processor import NEGATION_CUES, normalize, tokenize

# Curated variants: phrase -> canonical symptom concept. These are common
# lay descriptions of the SAME concept, not new clinical entities.
VARIANT_MAP: dict[str, str] = {
    # upper respiratory / common cold (9.3 lay descriptions)
    "blocked nose": "nasal congestion",
    "blocked up nose": "nasal congestion",
    "nose is blocked": "nasal congestion",
    "stuffy nose": "nasal congestion",
    "stuffed nose": "nasal congestion",
    "nose congestion": "nasal congestion",
    "watery nose": "runny nose",
    "nose is running": "runny nose",
    "mild cough": "cough",
    "light cough": "cough",
    "coughing a lot": "cough",
    # fever / systemic (9.3)
    "feeling feverish": "fever",
    "feverish": "fever",
    "high temperature": "fever",
    "raised temperature": "fever",
    "body pain": "body ache",
    "body pains": "body ache",
    "aching all over": "body ache",
    "feeling weak": "weakness",
    "feeling very weak": "weakness",
    # headache (9.3)
    "heavy head": "headache",
    "head feels heavy": "headache",
    "pain around forehead": "headache",
    "pain around the forehead": "headache",
    "forehead pain": "headache",
    "pain in forehead": "headache",
    # sore throat (9.3)
    "throat pain": "sore throat",
    "throat hurts": "sore throat",
    "pain in throat": "sore throat",
    "throat irritation": "sore throat",
    "irritated throat": "sore throat",
    "scratchy throat": "sore throat",
    "painful swallowing": "difficulty swallowing",
    "hurts to swallow": "difficulty swallowing",
    # chest
    "pain in the chest": "chest pain",
    "pain in chest": "chest pain",
    "pain in my chest": "chest pain",
    "chest ache": "chest pain",
    "chest pains": "chest pain",
    "pressure in chest": "chest discomfort",
    "discomfort in the chest": "chest discomfort",
    "discomfort in chest": "chest discomfort",
    "chest heaviness": "chest discomfort",
    "heavy chest": "chest tightness",
    "tightness in chest": "chest tightness",
    "tightness in the chest": "chest tightness",
    "tight chest": "chest tightness",
    "chest pressure": "chest tightness",
    # breathing
    "trouble breathing": "difficulty breathing",
    "hard to breathe": "difficulty breathing",
    "breathing difficulty": "difficulty breathing",
    "cannot breathe": "difficulty breathing",
    "can't breathe": "difficulty breathing",
    "short of breath": "shortness of breath",
    "breathless": "shortness of breath",
    "breathlessness": "shortness of breath",
    # head / neuro
    "head ache": "headache",
    "head pain": "headache",
    "worst headache of my life": "severe headache",
    "thunderclap headache": "severe headache",
    "giddiness": "dizziness",
    "light headed": "dizziness",
    "lightheaded": "dizziness",
    "passed out": "loss of consciousness",
    "blacked out": "loss of consciousness",
    "fainting": "loss of consciousness",
    "slurred speech": "speech difficulty",
    "cannot speak clearly": "speech difficulty",
    "face drooping": "facial drooping",
    "facial drop": "facial drooping",
    "weakness on one side": "sudden weakness",
    "one sided weakness": "sudden weakness",
    "fits": "seizures",
    "convulsions": "seizures",
    "shaking hands": "tremor",
    "trembling": "tremor",
    # gastrointestinal
    "tummy pain": "abdominal pain",
    "belly pain": "abdominal pain",
    "stomach ache": "stomach pain",
    "stomach hurts": "stomach pain",
    "pain in upper stomach": "upper abdominal pain",
    "epigastric pain": "upper abdominal pain",
    "burning pain in upper abdomen": "upper abdominal pain",
    "burning in upper abdomen": "upper abdominal pain",
    "upper abdominal burning": "upper abdominal pain",
    "burning pain in the stomach": "upper abdominal pain",
    "pain in upper abdomen": "upper abdominal pain",
    "acidity": "heartburn",
    "acid brash": "acid reflux",
    "loose motions": "diarrhea",
    "loose stool": "diarrhea",
    "watery stool": "diarrhea",
    "throwing up": "vomiting",
    "puking": "vomiting",
    "being sick": "vomiting",
    "feel sick": "nausea",
    "nauseous": "nausea",
    "queasy": "nausea",
    "cannot pass stool": "constipation",
    "hard stools": "constipation",
    "yellow eyes": "jaundice",
    "yellow skin": "jaundice",
    "yellowish skin": "jaundice",
    # urinary
    "burning when i pee": "burning urination",
    "stinging urination": "burning urination",
    "pain while urinating": "painful urination",
    "peeing a lot": "frequent urination",
    "urinating often": "frequent urination",
    "blood in pee": "blood in urine",
    "pink urine": "blood in urine",
    "smelly urine": "strong urine odor",
    # general / metabolic
    "tiredness": "fatigue",
    "tired all the time": "fatigue",
    "low energy": "fatigue",
    "exhausted": "fatigue",
    "feeling weak": "weakness",
    "very thirsty": "increased thirst",
    "thirsty all the time": "increased thirst",
    "losing weight": "weight loss",
    "unintended weight loss": "weight loss",
    "gaining weight": "weight gain",
    "cannot sleep": "difficulty sleeping",
    "can't sleep": "difficulty sleeping",
    "trouble sleeping": "difficulty sleeping",
    "insomnia": "difficulty sleeping",
    # skin
    "skin eruption": "skin rash",
    "rash": "skin rash",
    "red patches": "red skin patches",
    "red plaques": "red skin patches",
    "silvery scale": "silvery scales",
    # mental health
    "feeling low": "persistent sadness",
    "low mood": "persistent sadness",
    "constant sadness": "persistent sadness",
    "no interest": "loss of interest",
    "nothing feels enjoyable": "loss of interest",
    "cannot stop worrying": "excessive worry",
    "constant worrying": "excessive worry",
    # musculoskeletal
    "painful joints": "joint pain",
    "aching joints": "joint pain",
    "backache": "back pain",
    "pain in the back": "back pain",
}

# Curated misspellings (kept explicit rather than relying only on fuzzy
# matching, so a known typo always resolves the same way).
MISSPELLINGS: dict[str, str] = {
    "fevr": "fever",
    "feaver": "fever",
    "headach": "headache",
    "headake": "headache",
    "chest pane": "chest pain",
    "cheast pane": "chest pain",
    "cheast pain": "chest pain",
    "chestpain": "chest pain",
    "cought": "cough",
    "coughting": "cough",
    "coughng": "cough",
    "diahrea": "diarrhea",
    "diarhea": "diarrhea",
    "vomitng": "vomiting",
    "vommiting": "vomiting",
    "vomitting": "vomiting",
    "nausia": "nausea",
    "dizines": "dizziness",
    "dizzines": "dizziness",
    "shortnes of breath": "shortness of breath",
    "fatige": "fatigue",
    "weaknes": "weakness",
    "wieght loss": "weight loss",
    "joint pane": "joint pain",
    "back pane": "back pain",
    "abdomnal pain": "abdominal pain",
    "constpation": "constipation",
    "seizurs": "seizures",
    "speach difficulty": "speech difficulty",
    "facial droping": "facial drooping",
    "palor": "pale skin",
    "jaundise": "jaundice",
    "jandice": "jaundice",
    "insomia": "difficulty sleeping",
    "skin rashh": "skin rash",
    "persistant sadness": "persistent sadness",
}

# Only phrases of these lengths participate in fuzzy matching. Short words
# produce too many false positives to be safe in a clinical context.
_FUZZY_MIN_CHARS = 6
_FUZZY_RATIO = 0.87
# Multi-word fuzzy correction must also match on the first word, so a qualifier
# cannot be introduced or swapped ("fever headache" -> "severe headache").
_FUZZY_FIRST_WORD_RATIO = 0.8


def _alias_index(extra_aliases: dict[str, str] | None) -> dict[str, str]:
    index = dict(VARIANT_MAP)
    index.update(MISSPELLINGS)
    if extra_aliases:
        index.update({str(k).lower(): v for k, v in extra_aliases.items() if k and v})
    return index


def _negated_positions(tokens: list[str]) -> set[int]:
    negated: set[int] = set()
    for index, _token in enumerate(tokens):
        start = max(0, index - 3)
        if any(t in NEGATION_CUES for t in tokens[start:index]):
            negated.add(index)
    return negated


def _word_index(text: str, char_index: int) -> int:
    return len(text[:char_index].split())


def _dedupe_keep_longest(matches: list[dict]) -> list[dict]:
    """Remove a match fully contained in a longer match of the same kind."""
    kept: list[dict] = []
    for item in sorted(matches, key=lambda m: len(m["matched_text"]), reverse=True):
        if any(
            item["matched_text"] != other["matched_text"]
            and item["matched_text"] in other["matched_text"]
            for other in kept
        ):
            continue
        kept.append(item)
    return kept


def _fuzzy_matches(text: str, vocabulary: list[str]) -> list[dict]:
    """Conservative typo matching against same-length canonical phrases."""
    found: list[dict] = []
    words = text.split()
    vocab_by_size: dict[int, list[str]] = {}
    for symptom in vocabulary:
        vocab_by_size.setdefault(len(symptom.split()), []).append(symptom)

    for size in (1, 2, 3):
        candidates = vocab_by_size.get(size, [])
        if not candidates:
            continue
        for start in range(0, len(words) - size + 1):
            phrase = " ".join(words[start:start + size])
            if len(phrase) < _FUZZY_MIN_CHARS:
                continue
            for candidate in candidates:
                # Multi-word fuzzy repairs must not silently change a clinical
                # qualifier. "fever headache" is 90% similar to "severe
                # headache", but correcting it to "severe headache" would
                # invent a severity the patient never reported (and can then
                # trigger an emergency rule). Require the first word to match
                # closely for multi-word concepts.
                if size > 1:
                    first_ratio = SequenceMatcher(
                        None, words[start], candidate.split()[0]).ratio()
                    if first_ratio < _FUZZY_FIRST_WORD_RATIO:
                        continue
                if len(candidate) < _FUZZY_MIN_CHARS:
                    continue
                ratio = SequenceMatcher(None, phrase, candidate).ratio()
                if ratio >= _FUZZY_RATIO and phrase != candidate:
                    found.append({
                        "canonical": candidate,
                        "matched_text": phrase,
                        "method": "fuzzy_correction",
                        "confidence": round(ratio, 3),
                        "negated": False,
                    })
    return found


def normalize_symptoms(
    text: str,
    language: str = "auto",
    extra_aliases: dict[str, str] | None = None,
) -> dict:
    """Normalize patient text to canonical symptom concepts.

    Returns a dict with the original text preserved, the canonicalized
    English text used for matching, recognized symptoms, negated mentions,
    variant mentions and the matching method for each recognition.
    """
    raw = (text or "").strip()
    if not raw:
        return {
            "raw_text": "",
            "source_language": language if language != "auto" else "en",
            "canonicalized_text": "",
            "normalized_text": "",
            "recognized": [],
            "variants_found": [],
            "negated": [],
            "unmatched_notes": ["No text was provided."],
        }

    # 1. Multilingual bridge (existing 5.0 dictionaries, no paid APIs).
    from nlp.language_service import canonicalize

    canonical_result = canonicalize(raw, language)
    working = normalize(canonical_result.translated_text)
    tokens = tokenize(working)
    negated_positions = _negated_positions(tokens)

    vocabulary = list(load_symptom_vocabulary())
    canonical_set = set(vocabulary)

    # 2. Exact canonical phrase matches.
    matches: list[dict] = []
    for symptom in vocabulary:
        for occurrence in re.finditer(r"\b" + re.escape(symptom) + r"\b", working):
            word_index = _word_index(working, occurrence.start())
            matches.append({
                "canonical": symptom,
                "matched_text": symptom,
                "method": "canonical_exact",
                "confidence": 1.0,
                "negated": word_index in negated_positions,
            })
            break

    # 3. Curated variants / misspellings (longest phrase first).
    index = _alias_index(extra_aliases)
    for phrase in sorted(index, key=len, reverse=True):
        target = index[phrase]
        if target not in canonical_set:
            continue
        for occurrence in re.finditer(r"\b" + re.escape(phrase) + r"\b", working):
            word_index = _word_index(working, occurrence.start())
            matches.append({
                "canonical": target,
                "matched_text": phrase,
                "method": "variant_map"
                if phrase in VARIANT_MAP else "misspelling_correction",
                "confidence": 1.0,
                "negated": word_index in negated_positions,
            })
            break

    # 4. Conservative fuzzy correction for remaining typos only. A phrase that
    # already matched an exact concept or a curated variant is never re-read as
    # a different concept: "tiredness" maps to fatigue and must not also become
    # "redness" just because the two words are 87.5% similar.
    existing_positions = {(m["canonical"], m["matched_text"]) for m in matches}
    already_matched_text = {m["matched_text"] for m in matches}
    for item in _fuzzy_matches(working, vocabulary):
        if (item["canonical"], item["matched_text"]) in existing_positions:
            continue
        if item["matched_text"] in already_matched_text:
            continue
        matches.append(item)

    matches = _dedupe_keep_longest(matches)

    recognized: list[str] = []
    variants_found: list[dict] = []
    negated: list[str] = []
    for item in matches:
        if item["negated"]:
            if item["canonical"] not in negated:
                negated.append(item["canonical"])
            continue
        if item["method"] != "canonical_exact":
            variants_found.append({
                "canonical": item["canonical"],
                "matched_text": item["matched_text"],
                "method": item["method"],
                "confidence": item["confidence"],
            })
        if item["canonical"] not in recognized:
            recognized.append(item["canonical"])

    # 5. Rewrite known variants into canonical concepts (ordering by
    # longest phrase first so a shorter alias never corrupts a longer one).
    normalized_text = working
    for phrase in sorted(index, key=len, reverse=True):
        normalized_text = re.sub(
            r"\b" + re.escape(phrase) + r"\b", index[phrase], normalized_text
        )

    notes = list(canonical_result.notes)
    if negated:
        notes.append("Negated mentions were excluded: " + ", ".join(sorted(negated)))
    if not recognized:
        notes.append("No canonical symptom concept was recognized in the text.")

    return {
        "raw_text": raw,
        "source_language": canonical_result.source_language,
        "was_translated": canonical_result.was_translated,
        "canonicalized_text": canonical_result.translated_text,
        "normalized_text": normalized_text,
        "recognized": recognized,
        "variants_found": variants_found,
        "negated": sorted(negated),
        "unmatched_notes": notes,
    }


def canonical_symptoms(text: str, language: str = "auto") -> list[str]:
    """Convenience wrapper returning only the recognized canonical names."""
    return normalize_symptoms(text, language)["recognized"]
