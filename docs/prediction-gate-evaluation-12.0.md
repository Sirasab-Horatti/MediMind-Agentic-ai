# MediMind 12.0 — Prediction Gate Evaluation

This evaluation checks the **behaviour of the patient-facing gate**, not
diagnostic accuracy. Every scenario runs against a freshly seeded,
isolated SQLite database through the real FastAPI application.

## Summary

- Scenarios: **8**
- Passed: **8** · Failed: **0**
- Abstention on non-specific inputs: **4/4**
- Conditions named: **1** (only where the gate authorized one)
- Candidate leaks into mid-flow payloads: **0**
- Maximum questions asked in one round: **6** (cap 6)
- Emergency guidance immediate (zero questions): **True**

## Results

| Scenario | Expected | Status | Questions | Condition named | Leak | Pass |
| --- | --- | --- | ---: | :---: | :---: | :---: |
| 1. Fever + headache | questions, no condition | NEEDS_MORE_INFORMATION | 6 | no | no | PASS |
| 6. Headache alone | headache questions, no condition | NEEDS_MORE_INFORMATION | 6 | no | no | PASS |
| 2/3. Fever + headache + joint pain + mosquito + travel, no reports | honest insufficient information (no approved rule) | INSUFFICIENT_INFORMATION | 0 | no | no | PASS |
| 5. Chest pain + severe breathing difficulty | immediate emergency, zero questions | EMERGENCY | 0 | no | no | PASS |
| 4a. Fever + headache + unreadable report | report contributes nothing; insufficient information | INSUFFICIENT_INFORMATION | 0 | no | no | PASS |
| 4b. Fever + headache + confirmed positive malaria test | possible condition only after confirmation | POSSIBLE_CONDITION | 0 | yes | no | PASS |
| Skipped answer stays unknown | skipped recorded, no condition | NEEDS_MORE_INFORMATION | 5 | no | no | PASS |
| Legacy /prediction/predict | no patient-facing condition | INSUFFICIENT_INFORMATION | 0 | no | no | PASS |

## How to interpret this

- **No approved clinical rule exists in this build** (0 approved, 244 pending).
  The gate therefore refuses every symptom-only pattern, including the
  joint-pain + mosquito-exposure + travel scenario, and says so honestly.
- The single named condition comes from a **patient-confirmed positive test**.
  It is presented as a possibility with reasons, contradictions, missing
  information, investigations, sources and limitations — never as a diagnosis.
- The unconfirmed-report row shows the safeguard working: the same document
  cannot influence the result until the patient confirms it.
- The legacy `/prediction/predict` row confirms the ML output is marked
  `model_output_is_patient_facing: false` and is not surfaced as a condition.

## Reproduction

```bash
venv/Scripts/python.exe ml/assessment_gate_evaluation_120.py
```

The script writes this file and the matching JSON next to it.
