"""
MediMind Agents - Preprocessing Agent.

Bridges the NLP output and the ML model:
  * selects the final symptom set (explicit form selection beats parsing)
  * validates symptoms against the dataset vocabulary
  * builds the model-compatible input string ("symptom a, symptom b")
"""

from __future__ import annotations

from nlp.symptom_extractor import load_symptom_vocabulary


class PreprocessingAgent:
    """Prepares a clean, model-ready symptom representation."""

    name = "PreprocessingAgent"

    def __init__(self):
        self._vocabulary = set(load_symptom_vocabulary())

    def run(self, state) -> object:
        symptoms = list(state.extracted_symptoms or [])

        # Keep only symptoms the model was trained on
        known = [s for s in symptoms if s in self._vocabulary]
        dropped = [s for s in symptoms if s not in self._vocabulary]
        if dropped:
            state.unknown_fragments = sorted(
                set(state.unknown_fragments or []) | set(dropped)
            )

        state.extracted_symptoms = known

        if not known:
            state.model_input = ""
            state.add_error(
                "None of the described symptoms could be matched to the "
                "MediMind knowledge base. Try describing symptoms with "
                "common medical terms (e.g. fever, headache, nausea)."
            )
            return state

        # Model input format matches training format: "fever, severe headache"
        state.model_input = ", ".join(known)
        return state
