# MediMind — Agent Architecture

The agentic workflow is the heart of MediMind. Agents are small, focused
workers that pass a single shared state object through a fixed pipeline —
a LangGraph-style design implemented in pure Python (no heavyweight
dependency), orchestrated by `agents/graph.py`.

## 1. Assessment pipeline

```
USER INPUT (text / structured form / voice transcript / chat)
        ↓
┌──────────────────────────────────────────────┐
│ 1. Interaction Agent       intent + quality  │
│ 2. Symptom Analysis Agent  NLP extraction    │
│ 3. Preprocessing Agent     validate + encode │
│ 4. Diagnosis Agent         trained ML model  │
│ 5. Recommendation Agent    guidance + flags  │
└──────────────────────────────────────────────┘
        ↓
Assessment result (+ feature-based explanation)
```

| Agent | File | Responsibility (read → write) |
|---|---|---|
| Interaction | `agents/interaction_agent.py` | Classifies intent (assess/chat/greet/help), checks message quality, requests clarification → `intent`, `clarifications` |
| Symptom Analysis | `agents/symptom_agent.py` | NLP over the description: vocabulary matching incl. aliases, negation detection, duration + severity extraction, related-symptom suggestions → `extracted_symptoms`, `negated_symptoms`, `duration`, `severity` |
| Preprocessing | `agents/preprocessing_agent.py` | Keeps only dataset-known symptoms, collects unknown fragments, builds the model input string in training format → `model_input` |
| Diagnosis | `agents/diagnosis_agent.py` | Loads the persisted artifact (`ml/models/disease_model.pkl`), runs predict / predict_proba, never alters output → `predicted_condition`, `confidence`, `alternative_conditions`, `model_name` |
| Recommendation | `agents/recommendation_agent.py` | Dataset-derived precautions, severity-scaled guidance, emergency red-flag warning → `recommendations`, `precautions`, `emergency_warning` |

Each agent is independently testable. The graph records `executed_agents`,
and an agent failure is captured into `state.errors` without breaking the
workflow where safe.

## 2. Monitoring Agent (6th agent)

```
PATIENT-ENTERED OBSERVATION  (monitoring_records)
        ↓
Monitoring Agent  (agents/monitoring_agent.py)
  • reference-range checks (temperature, HR, BP, glucose)
  • repeat-pattern detection vs previous readings
  • red-flag phrase detection in symptom notes
        ↓
ALERT SPECS (not diagnoses)
        ↓
Alert Engine (backend/routes/monitoring.py)
  • persistence with 6-hour deduplication
  • severity: critical | high | medium | low
        ↓
alerts table → patient Alerts page, doctor alert view, admin stats
```

Key properties:

* **Rule-based, not diagnostic.** Conservative adult reference ranges flag
  values for professional review; messages say "consider contacting a
  healthcare professional", never "you have X".
* **Patient-entered awareness.** Every message labels the value
  "patient-entered"; there is no device/IoT integration.
* **Separation of concerns.** The agent produces alert *specifications*; the
  alert engine owns persistence and deduplication.

## 3. Shared state

`AssessmentState` (`agents/state.py`) is a typed dataclass with fields grouped
by producing agent, helper accessors (`has_symptoms`, `is_emergency`), a
`summary()` snapshot for JSON responses, and an `add_error()` channel.
Agents never manipulate raw dicts blindly.

## 4. Explainability hook

`ml/explain.py` computes feature-based contributions
(`tfidf_value × class_weight`) from the deployed linear model for the
predicted class and the top alternatives, plus contradicting evidence and a
limitations note. It is exposed in the prediction response (`explanation`),
on the results page, and inside advanced reports. It describes statistical
contributions — never causal medical reasoning.
