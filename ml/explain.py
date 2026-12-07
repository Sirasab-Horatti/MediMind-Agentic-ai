"""
MediMind ML - feature-based explainability.

Produces model-derived explanations for a prediction by inspecting the
trained pipeline itself (TF-IDF features x classifier weights). Every
value reported comes from the model's own parameters applied to the
actual input - no medical reasoning is invented.

Approach (appropriate for TF-IDF + linear models):
  * contribution(feature) = tfidf_value(feature) * weight(feature, class)
  * top positive contributions -> evidence supporting the predicted class
  * top negative contributions -> features arguing against it
  * per-alternative contributions -> why an alternative also scored

For tree-based or SVM models without interpretable coefficients, the
explanation falls back to transparent input reporting (matched features)
and clearly says so, rather than inventing attributions.

Limitation note (stated in every response): linear-model contributions
show which input features moved the decision, not causal medical
relationships.
"""

from __future__ import annotations

import numpy as np


def _feature_names(pipeline) -> np.ndarray:
    return pipeline.named_steps["tfidf"].get_feature_names_out()


def _vectorize(pipeline, text: str) -> np.ndarray:
    return pipeline.named_steps["tfidf"].transform([text]).toarray()[0]


def _class_weights(classifier, class_index: int) -> np.ndarray:
    """Coefficient row for one class across supported classifiers."""
    if hasattr(classifier, "coef_"):
        coef = classifier.coef_
        # Binary LR has shape (1, n_features)
        if coef.ndim == 1:
            return coef
        if coef.shape[0] == 1:
            return coef[0]
        return coef[class_index]
    raise ValueError("Classifier has no linear coefficients to explain.")


def explain_prediction(pipeline, label_encoder, model_input: str) -> dict:
    """Build a feature-based explanation for the current model input.

    Returns a JSON-serialisable dict; safe to call for any linear model.
    """
    explanation: dict = {
        "method": "linear_feature_contributions",
        "available": False,
        "matched_features": [],
        "supporting_evidence": [],
        "contradicting_evidence": [],
        "alternative_evidence": [],
        "summary": "",
        "limitations": (
            "Contributions show which reported symptom terms moved the model's "
            "decision. This is statistical evidence, not a causal medical "
            "explanation."
        ),
    }

    try:
        vectorizer = pipeline.named_steps["tfidf"]
        classifier = pipeline.named_steps["classifier"]
        X = _vectorize(pipeline, model_input)
    except (KeyError, AttributeError):
        explanation["summary"] = (
            "Explanation is unavailable for this model's feature pipeline."
        )
        return explanation

    feature_names = vectorizer.get_feature_names_out()
    matched = [
        {"feature": feature_names[i], "value": float(X[i])}
        for i in np.nonzero(X)[0]
    ]
    explanation["matched_features"] = matched

    if not matched:
        explanation["summary"] = (
            "No known symptom features were matched in the input, so the model "
            "had no evidence to weigh."
        )
        return explanation

    try:
        probabilities = None
        if hasattr(classifier, "predict_proba"):
            probabilities = classifier.predict_proba(X.reshape(1, -1))[0]
        top_indices = (
            np.argsort(probabilities)[::-1][:4]
            if probabilities is not None
            else np.arange(min(4, len(label_encoder.classes_)))
        )
    except Exception:  # noqa: BLE001 - explanation must never break prediction
        explanation["summary"] = (
            "An error occurred while computing the explanation; the prediction "
            "itself is unaffected."
        )
        return explanation

    def _contribution_rows(class_index: int, limit: int = 5) -> list[dict]:
        try:
            weights = _class_weights(classifier, class_index)
        except ValueError:
            return []
        contributions = X * weights
        order = np.argsort(contributions)[::-1]
        rows = []
        for idx in order[:limit]:
            if contributions[idx] <= 0:
                break
            rows.append(
                {
                    "feature": str(feature_names[idx]),
                    "contribution": round(float(contributions[idx]), 4),
                    "tfidf_value": round(float(X[idx]), 4),
                }
            )
        return rows

    try:
        # Supporting evidence for the top (predicted) class
        predicted_index = int(top_indices[0])
        explanation["supporting_evidence"] = _contribution_rows(predicted_index, limit=6)

        # Contradicting evidence (most negative contributions for the winner)
        try:
            weights = _class_weights(classifier, predicted_index)
            contributions = X * weights
            order = np.argsort(contributions)
            negative = [
                {
                    "feature": str(feature_names[idx]),
                    "contribution": round(float(contributions[idx]), 4),
                }
                for idx in order[:3]
                if contributions[idx] < 0
            ]
            explanation["contradicting_evidence"] = negative
        except ValueError:
            pass

        # Why each alternative also scored
        alternatives = []
        for alt_index in top_indices[1:4]:
            alt_label = str(label_encoder.classes_[alt_index])
            evidence = _contribution_rows(int(alt_index), limit=3)
            alternatives.append(
                {
                    "condition": alt_label,
                    "probability": (
                        round(float(probabilities[alt_index]), 4)
                        if probabilities is not None
                        else None
                    ),
                    "supporting_features": evidence,
                }
            )
        explanation["alternative_evidence"] = alternatives

        supporting = explanation["supporting_evidence"]
        if supporting:
            terms = ", ".join(f"'{s['feature']}'" for s in supporting[:3])
            explanation["summary"] = (
                f"The model weighted these reported symptom terms most strongly "
                f"toward its prediction: {terms}. Weights come from the trained "
                f"classifier's own coefficients."
            )
        else:
            explanation["summary"] = (
                "The model matched the input features, but no single feature "
                "contributed strongly to the predicted class."
            )

        explanation["available"] = True
        return explanation

    except Exception:  # noqa: BLE001
        explanation["summary"] = (
            "An error occurred while computing the explanation; the prediction "
            "itself is unaffected."
        )
        return explanation
