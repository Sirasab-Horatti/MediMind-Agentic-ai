# MediMind — Machine Learning Documentation

## 1. Task

Text classification: map a patient's extracted symptom text to one of 66
disease classes. This is a **preliminary decision-support** model, not a
diagnostic device.

## 2. Dataset

`ml/dataset/symptoms_disease.csv` — symptom lists per disease record.

| Property | Value (from stored inspection) |
|---|---|
| Records | 18,674 after cleaning (deduplication + drop of non-predictive columns) |
| Disease classes | 66 |
| Unique symptoms | 192 |
| Class balance | 228 – 324 samples per class |

## 3. Feature representation

`TfidfVectorizer` (lowercased, word 1–2 grams) built **inside** each model
pipeline, so it is fitted only on training data — no leakage. The exact
string the model scores is the Preprocessing Agent's output:
`"fever, headache"` (comma-joined dataset vocabulary terms).

## 4. Candidate models

All share the TF-IDF scheme (`ml/train.py`):

| Model | Accuracy | Precision | Recall | F1 | Status |
|---|---|---|---|---|---|
| Logistic Regression | 0.9802 | 0.9814 | 0.9808 | 0.9805 | **ACTIVE (deployed)** |
| SVM (linear) | 0.9802 | 0.9809 | 0.9807 | 0.9804 | CANDIDATE |
| Random Forest | 0.9767 | 0.9775 | 0.9768 | 0.9769 | CANDIDATE |
| Naive Bayes | 0.9751 | 0.9773 | 0.9743 | 0.9738 | CANDIDATE |
| Decision Tree | 0.9095 | 0.9125 | 0.9093 | 0.9098 | CANDIDATE |

Metrics are macro-averaged on a stratified held-out test split. Logistic
Regression is deployed because it won on F1 **and** exposes
`predict_proba`, enabling confidence and ranked alternatives.

> These numbers are read at runtime from `ml/models/model_comparison.json`
> and `evaluation.json` — the UI never hardcodes them.

## 5. Artifact

`ml/models/disease_model.pkl` (joblib) contains the fitted pipeline, label
encoder, model name, metrics, full comparison, trained-at timestamp,
dataset stats, and scikit-learn version. `GET /model/info` and the Model
Lab (`/model-lab`) read from this artifact and the JSON files.

Retrain from the project root:

```bash
venv/Scripts/python ml/train.py      # trains all five, persists the best
venv/Scripts/python ml/evaluate.py   # writes evaluation.json
```

## 6. Explainability

`ml/explain.py` implements linear feature attribution:

```
contribution(feature, class) = tfidf_value(feature) × coef(feature, class)
```

Reported per prediction:

* matched features (what the model actually saw)
* supporting evidence (top positive contributions for the predicted class)
* contradicting evidence (most negative contributions)
* per-alternative contributions (why runners-up also scored)

Limitations are stated in the UI and reports: contributions show which
input terms moved a statistical decision — **not** causal medical
relationships. Tree models without linear coefficients fall back to
transparent input reporting rather than invented attributions.

## 7. Model versioning policy

* The deployed model is replaced only by an explicit retrain + deployment
  decision; there is **no auto-switching**.
* `model_versions` (Model Lab) is a metadata registry — registering a
  version marks it `CANDIDATE`; deployment is a separate, audited act.
* Feedback from users is review data only: it is **never** used to
  automatically retrain the production model.

## 8. Known limitations

* Symptom-list input means unreported (or undetected) symptoms cannot
  influence the result.
* The 66-class space bounds what the system can predict; out-of-dataset
  conditions are unreachable by design.
* Class probabilities are model confidences, not clinical likelihoods.
* Performance is measured on a random held-out split of one dataset; no
  external prospective validation has been performed.
