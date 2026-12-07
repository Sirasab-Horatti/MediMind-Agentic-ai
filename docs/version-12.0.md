# MediMind 12.0 — Guided Assessment and the Strict Prediction Gate

MediMind 11.0 made the *reasoning layer* abstain on non-specific symptoms. The
patient-facing pipeline still had a gap: `/prediction/predict` returned the ML
model's top class as `predicted_condition`, and the results page rendered that
value in a large hero card. Entering "fever and headache" could therefore still
read as "Malaria".

12.0 closes that gap. It does not add knowledge and it does not retrain or
replace the model. It adds one thing the system was missing: **a single
decision point between the engines and the patient**, plus a guided workflow
that collects enough information before that decision is made.

> A system that says "the information is not sufficient" is more useful than
> one that confidently guesses.

## What changed

| Area | 11.0 | 12.0 |
| --- | --- | --- |
| Prediction entry point | One-shot form → immediate result | Five-stage guided assessment |
| Follow-up questions | Optional panel on the result page | Required stage selected by the evidence engine |
| Medical report | Optional context for a prediction | Optional evidence, extracted and **patient-confirmed** before use |
| Patient-facing condition | The model's top class | Only the central gate's `POSSIBLE_CONDITION` |
| ML output | Shown as "top statistical match" | Internal only; explicitly marked not patient-facing |
| Insufficient evidence | Abstention text on the result page | A first-class result with next steps and warning signs |
| Unreviewed rules | Could authorize a leading consideration via a high-specificity pattern | Cannot authorize a patient-facing condition |
| Assessment state | Not persisted as a workflow | Resumable, owner-only session |

## The single gate

`backend/services/assessment_gate.py` is the only code allowed to return a
condition name to a patient. It evaluates ten documented checks:

| Check | Purpose | Required |
| --- | --- | --- |
| A `specificity` | Findings must be specific, not shared common symptoms | Yes |
| B `differential_breadth` | How many conditions share the presentation, and whether they can be separated | No |
| C `supporting_findings` | Documented findings that support the candidate | Yes |
| D `missing_information` | Age and duration known (waived only for a reported positive test) | Yes* |
| E `contradictions` | No conflicting documented evidence | Yes |
| F `risk_factors` | Reported risk factors (never sufficient alone) | No |
| G `exposure` | Exposure history recorded (never sufficient alone) | No |
| H `diagnostic_evidence` | Whether a test result was supplied | No |
| I `source_quality` | The candidate's relationships are cited | Yes |
| J `reviewed_evidence` | An **approved** rule, or a reported positive test | Yes |

The gate additionally requires the reasoning engine's verdict to be
`MOST_CONSISTENT_CONSIDERATION` or `TEST_SUPPORTED_CONSIDERATION`.

Explicitly rejected as sufficient on their own:

- the ML model's highest-scoring class (it is not even an input to the decision);
- a high symptom count;
- a single risk factor or exposure;
- a discriminating rule that is still `PENDING_REVIEW`.

Because every seeded rule is still `PENDING_REVIEW` (0 approved, 244 pending),
the practical effect in this build is that **symptom patterns alone cannot name
a condition**. A reported positive test result can, and is presented as a
possibility, never a diagnosis. This is intentional: the gate cannot be more
permissive than clinical review allows.

## Four patient-facing states

| Status | Meaning | Contains a condition? |
| --- | --- | --- |
| `EMERGENCY` | A warning pattern was detected | No |
| `NEEDS_MORE_INFORMATION` | Questions can still change the assessment | No |
| `INSUFFICIENT_INFORMATION` | The assessment is final and cannot name a condition honestly | No |
| `POSSIBLE_CONDITION` | The strict gate is satisfied | Yes, exactly one, framed as a possibility |

## Guided workflow

```
01 Symptoms  ->  02 Questions  ->  03 Reports & history  ->  04 Review  ->  05 Assessment
```

- Emergency screening runs **before** any ordinary question.
- At most **six** ordinary questions per round, at most **two** rounds.
- Skipped answers stay `UNKNOWN`; they are never converted into negatives.
- A report must be **confirmed by the patient** before it contributes evidence.
- The session is persisted server-side and resumable after a refresh.
- Mid-flow API responses contain **no candidate list and no condition name**.

Details: [assessment-workflow-12.0.md](assessment-workflow-12.0.md).
Measured results: [prediction-gate-evaluation-12.0.md](prediction-gate-evaluation-12.0.md).

## Legacy routes

The gate is applied to every patient-facing prediction surface:

| Route | Change |
| --- | --- |
| `POST /prediction/predict` | Adds `patient_assessment`; `predicted_condition` is retained for the clinical record but marked `model_output_is_patient_facing: false` and is no longer rendered |
| `POST /chat/message` | Reply no longer names the model class; adds the gated block |
| `POST /clinical/differential/assess` | Already gated by the 11.0 reasoning layer; unchanged contract |
| `POST /assessment/*` | New; the guided flow, gated end-to-end |
| `VoiceAssessment` | Speaks and displays only the gated result |
| `ChatAssistant` | Shows status and a condition only when the gate named one |
| `Dashboard` | Labels the stored value "Possible condition", not "prediction" |

`predicted_condition` remains in the `/prediction/predict` response because
doctor review, reports and analytics use the stored row. Existing tests that
assert its presence therefore still pass, and no test was weakened. The value is
never presented as the patient's assessment.

## Data model

One new table, created by `create_all` (no column rewrites, nothing dropped):

`assessment_sessions`

| Column | Purpose |
| --- | --- |
| `session_id` | Opaque UUID used by the client to resume |
| `user_id` | Owner (owner-only access) |
| `stage` | `QUESTIONS` / `REPORTS` / `REVIEW` / `ASSESSMENT` |
| `question_round` | Completed ordinary question rounds (max 2) |
| `symptoms_json` | Symptoms the patient entered |
| `context_json` | Age, sex, duration, severity, history, exposures, reported tests |
| `answers_json` | Structured follow-up answers |
| `skipped_json` | Explicitly skipped question ids (unknown, never negative) |
| `report_json` | Extracted report snapshot + confirmation flag |
| `assessment_json` | The final gate block shown to the patient |
| `engine_version` | `assessment-workflow-12.0` |
| `prediction_id` | Set only when the gate authorized a possible condition |
| `created_at` / `updated_at` / `completed_at` | Lifecycle |

Raw documents are **not** duplicated: the session references an existing
`medical_reports` row, which keeps its own access rules and audit trail.

## Privacy and permissions

- Assessment sessions are owner-only. A doctor or admin receives `404`, the
  same answer as a missing session, so the id cannot be used to probe.
- Linking a report requires the report to belong to the requesting account; a
  foreign or non-existent report returns the same `404`.
- Audit entries record metadata only (stage, counts, status, report id/type) —
  never symptom text, answers or values.
- A skipped question is stored as skipped, not as a negative finding.

## Verification

- `tests/test_assessment_120.py` — 13 scenario tests covering the six required
  scenarios, permissions, resumability, report confirmation, unreadable
  reports, and both legacy entry points.
- Full backend suite: **622 passed, 0 failed** (`pytest120_final.log`).
- Gate scenario evaluation: **8/8 scenarios, 0 candidate leaks**
  ([prediction-gate-evaluation-12.0.md](prediction-gate-evaluation-12.0.md)).
- Frontend: `npm run build` succeeds.

## Screenshots

Captured from the running application (backend `127.0.0.1:8000`, frontend
`127.0.0.1:5173`) as the demo patient account:

| Step | File |
| --- | --- |
| 1. Initial symptom entry | `docs/screenshots/assessment-12.0-01-symptoms.png` |
| 2. Follow-up questions | `docs/screenshots/assessment-12.0-02-questions.png` |
| 3. Medical report / history | `docs/screenshots/assessment-12.0-03-report.png` |
| 4. Insufficient-information assessment | `docs/screenshots/assessment-12.0-04-insufficient.png` |
| 5. Evidence-supported possible condition | `docs/screenshots/assessment-12.0-05-possible-condition.png` |
| 6. Emergency warning | `docs/screenshots/assessment-12.0-06-emergency.png` |

The possible-condition screenshot is the patient-confirmed positive malaria
RDT scenario; the emergency screenshot is chest pain with severe breathing
difficulty.

## Known limitations

- No rule is clinically approved yet, so symptom-only patterns cannot reach
  `POSSIBLE_CONDITION`. That is the gate working as designed, not a bug.
- The report pipeline can only resolve test results whose qualitative value
  maps to a documented evidence key. Unrecognised values are shown verbatim and
  not used; they are never guessed.
- Images are stored but not OCR-extracted by the current upload pipeline, so an
  image-only report contributes no evidence.
- No external prospective validation of the gate has been performed.
- Legacy historical predictions created before 12.0 keep their stored value and
  are labelled as possibilities in the UI.

## Rollback

- Application: redeploy the previous build. No existing table or column was
  altered, so the old code continues to work against the same database.
- Schema: `assessment_sessions` can be dropped safely; nothing else references
  it. `DROP TABLE assessment_sessions;` is sufficient for a full rollback.
- Data: the change is additive, so no pre-12.0 data can be lost. A consistent
  post-verification backup of the live database was taken with SQLite's backup
  API (`medimind_backup_120_20261129_111628.db`); the earlier pre-11.0 backup
  remains available. Restoring either removes new sessions and any gated
  prediction rows created by 12.0.
