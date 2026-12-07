"""
MediMind Agents - Symptom Analysis Agent.

Wraps the NLP module and enriches raw text with conversational context:
  * runs NLP symptom extraction on the user's message
  * merges symptoms selected in the structured form (no re-parsing)
  * applies simple co-occurrence based suggestions for related symptoms
    (learned from the dataset, not hard-coded)
"""

from __future__ import annotations

from collections import Counter

import pandas as pd

from nlp.symptom_extractor import extract_symptom_details, load_symptom_vocabulary


class SymptomAnalysisAgent:
    """Natural-language understanding stage of the assessment workflow."""

    name = "SymptomAnalysisAgent"

    def __init__(self):
        self._vocabulary = load_symptom_vocabulary()
        self._vocabulary_set = set(self._vocabulary)
        # Symptom co-occurrence counts mined from the dataset itself;
        # used to suggest related symptoms the user may have forgotten.
        self._cooccurrence: dict[str, Counter] = {}
        self._build_cooccurrence()

    def _build_cooccurrence(self) -> None:
        """Count symptom pairs across dataset rows (from the CSV only)."""
        from ml.preprocessing import DATASET_PATH

        df = pd.read_csv(DATASET_PATH, usecols=["symptoms"])
        for row in df["symptoms"].dropna():
            symptoms = {s.strip().lower() for s in str(row).split(",") if s.strip()}
            for symptom in symptoms:
                bucket = self._cooccurrence.setdefault(symptom, Counter())
                bucket.update(symptoms - {symptom})

    def suggest_related(self, symptoms: list[str], top_n: int = 4) -> list[str]:
        """Dataset-derived symptoms that frequently co-occur with the input."""
        counter: Counter = Counter()
        for symptom in symptoms:
            counter.update(self._cooccurrence.get(symptom, {}))
        for symptom in symptoms:
            counter.pop(symptom, None)
        return [s for s, _ in counter.most_common(top_n)]

    def run(self, state) -> object:
        """Extract and structure symptoms from the current state."""
        raw_text = state.user_message or ""

        details = extract_symptom_details(raw_text) if raw_text else {
            "symptoms": [], "negated_symptoms": [], "duration": None, "severity": None,
        }

        state.raw_text = raw_text
        state.extracted_symptoms = list(details["symptoms"])
        state.negated_symptoms = list(details["negated_symptoms"])
        state.duration = details["duration"]
        state.severity = details["severity"]

        # Structured-form selections always win; add them without re-parsing
        for symptom in getattr(state, "selected_symptoms", []) or []:
            if symptom in self._vocabulary_set and symptom not in state.extracted_symptoms:
                state.extracted_symptoms.append(symptom)

        # Track words the user wrote that could not be mapped to the dataset
        if raw_text and not state.extracted_symptoms:
            state.unknown_fragments = [
                token for token in raw_text.split()
                if token.isalpha() and len(token) > 3
            ][:8]

        # If the user mentioned severity in the form, respect it
        form_severity = getattr(state, "selected_severity", None)
        if form_severity and not state.severity:
            state.severity = form_severity

        return state
