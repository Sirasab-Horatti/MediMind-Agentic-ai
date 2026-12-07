"""
MediMind Agents - Diagnosis Agent.

Invokes the trained ML model (loaded from the persisted artifact) and
formats its real output for the workflow:

  * builds the model-compatible input from the Preprocessing Agent
  * calls model.predict / model.predict_proba (only if supported)
  * returns the predicted condition plus probability-ranked alternatives
  * never alters or embellishes the model's output
"""

from __future__ import annotations

import joblib

from ml.preprocessing import MODEL_PATH


class DiagnosisAgent:
    """Runs the persisted ML model to produce a preliminary prediction."""

    name = "DiagnosisAgent"

    def __init__(self, model_path=MODEL_PATH):
        if not model_path.exists():
            raise FileNotFoundError(
                f"Trained model not found at {model_path}. "
                "Run `python ml/train.py` first."
            )
        artifact = joblib.load(model_path)
        self.model = artifact["model"]
        self.label_encoder = artifact["label_encoder"]
        self.model_name = artifact.get("model_name", "unknown")
        self.metrics = artifact.get("metrics", {})

    def run(self, state) -> object:
        if not state.model_input:
            # No usable symptoms - leave prediction empty; downstream agents
            # and the API layer handle this gracefully.
            return state

        raw_input = [state.model_input]

        predicted_encoded = int(self.model.predict(raw_input)[0])
        predicted_condition = self.label_encoder.inverse_transform([predicted_encoded])[0]

        confidence = None
        alternatives: list[dict] = []

        if hasattr(self.model, "predict_proba"):
            probabilities = self.model.predict_proba(raw_input)[0]
            order = probabilities.argsort()[::-1]

            confidence = float(probabilities[order[0]])
            # Top alternatives (excluding the winner) as probability-ranked list
            for idx in order[1:4]:
                alternatives.append({
                    "condition": self.label_encoder.inverse_transform([int(idx)])[0],
                    "probability": round(float(probabilities[idx]), 4),
                })

        state.predicted_condition = predicted_condition
        state.confidence = round(confidence, 4) if confidence is not None else None
        state.alternative_conditions = alternatives
        state.model_name = self.model_name
        state.completed = True
        return state
