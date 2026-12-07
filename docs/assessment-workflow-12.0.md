# MediMind 12.0 — Guided Assessment Workflow

## Why a workflow

A single symptom submission cannot distinguish between conditions that share
common features. Fever and headache are documented features of malaria, dengue,
chikungunya, influenza, typhoid and many other illnesses. Asking one question
and returning the highest-scoring class hides that ambiguity behind a name.

The workflow makes the ambiguity explicit and resolves as much of it as the
patient can help with, before any condition is discussed.

## Stages

```
+-----------+     +-------------+     +---------------------+     +--------+     +-------------+
| 01        | --> | 02          | --> | 03                  | --> | 04     | --> | 05          |
| Symptoms  |     | Questions   |     | Reports & history   |     | Review |     | Assessment  |
+-----------+     +-------------+     +---------------------+     +--------+     +-------------+
```

### 01 — Symptoms

Free text, structured symptom chips, age, sex, duration and severity. The
backend recognises canonical symptoms (multilingual + typos preserved from
5.0), screens for red flags, and computes an initial differential.

**No condition is returned.** The response contains a status, a patient
message, and (if questions exist) a question batch.

### 02 — Follow-up questions

Questions come from the 11.0 `followup_engine`, which scores each candidate
question by how many current possibilities its answer could move. Constraints:

- emergency screening runs first — if it fires, **zero** ordinary questions;
- at most **six** questions per round;
- at most **two** rounds (12 questions total);
- no question is repeated after it is answered or skipped;
- questions about a symptom the patient already reported are not asked;
- pregnancy is only asked when the reported sex and age make it applicable.

Answers become structured findings through `followup_engine.apply_answers`:
symptoms, explicit negatives, exposures, conditions, medications, duration and
test results. A skipped answer is stored in `skipped_json` and **not** sent to
the engine, so it remains unknown rather than becoming an absent finding.

### 03 — Reports and medical history

Two independent, optional inputs.

**Report.** The patient may upload a PDF, PNG, JPEG or text file (existing
6.0 upload pipeline). The workflow then:

1. reads the extracted parameters and structured observations;
2. resolves qualitative test values against documented evidence keys;
3. maps numeric values to parameter codes and checks relevance against the
   current candidate conditions;
4. returns a snapshot of what was found, verbatim, with units and reference
   text preserved;
5. requires the patient to **confirm** the findings before they are used.

Unreadable documents, unrecognised values and irrelevant results are shown with
an explicit note and contribute nothing. No value is invented or inferred.

**History.** Existing conditions, medications, allergies, family history,
pregnancy, travel to a malaria-endemic area, and previously reported test
results. Only fields the patient fills are used. Allergies are recorded and
shown in the review, but are not fed to the differential engine — the engine has
no allergy model, and inventing one would be unsafe.

### 04 — Review

Everything collected is shown: symptoms, context, follow-up answers, skipped
questions, report status, and the information still missing. The patient can go
back and correct answers before generating the assessment.

### 05 — Assessment

`POST /assessment/{id}/finalize` runs the final gate with `final=True`:

- `EMERGENCY` → urgent guidance, no condition;
- `POSSIBLE_CONDITION` → exactly one condition, with reasons, supporting
  findings, contradictions, missing information, investigations, sources and
  limitations;
- otherwise → `INSUFFICIENT_INFORMATION` with symptoms provided, information
  collected, what is missing, next steps and warning signs.

When a possible condition is authorized, one `predictions` row is stored with
that condition (no confidence — the gate result is not a probability) so the
existing history, doctor review and report features keep working. When the gate
abstains, no prediction row is created.

## State machine

```
start ──> QUESTIONS ──(answers)──> QUESTIONS   (round 2, if it can still help)
              │                        │
              │                        └──> REPORTS
              ├──(no questions)──> REPORTS
              └──(emergency)────> ASSESSMENT

REPORTS ──(link)──> REPORTS ──(confirm/skip)──> REVIEW
REPORTS ──(history)──> REVIEW
REVIEW ──(finalize)──> ASSESSMENT
```

`stage` is authoritative and stored server-side, so a refresh resumes exactly
where the patient stopped.

## API

All endpoints require authentication.

| Method | Path | Body |
| --- | --- | --- |
| `POST` | `/assessment/start` | `text`, `symptoms[]`, `age`, `gender`/`sex`, `severity`, `duration`, `language` |
| `GET` | `/assessment/{session_id}` | — |
| `POST` | `/assessment/{session_id}/answers` | `answers` (`{id: value}` or `[{question_id, answer}]`), `skipped[]` |
| `POST` | `/assessment/{session_id}/history` | `conditions`, `medications`, `allergies`, `family_history`, `pregnancy`, `travel_endemic`, `previous_tests` |
| `POST` | `/assessment/{session_id}/report` | `report_id` |
| `POST` | `/assessment/{session_id}/report/confirm` | `confirmed` |
| `POST` | `/assessment/{session_id}/report/skip` | — |
| `POST` | `/assessment/{session_id}/finalize` | — |

### Response shape

```json
{
  "session_id": "…",
  "stage": "QUESTIONS",
  "step": 2,
  "steps": [{"step": 1, "label": "Symptoms"}, "…"],
  "symptoms": ["fever", "headache"],
  "questions": [
    {
      "id": "q_neck_stiffness",
      "prompt": "Do you have neck stiffness …?",
      "kind": "red_flag",
      "options": ["yes", "no"],
      "why": "Neck stiffness with fever is a warning sign …",
      "may_distinguish": ["…"]
    }
  ],
  "assessment_status": "NEEDS_MORE_INFORMATION",
  "assessment": {
    "status": "NEEDS_MORE_INFORMATION",
    "headline": "Let's understand your symptoms better",
    "patient_message": "Fever and headache can occur in several different health conditions. …",
    "next_action": "…",
    "missing_information": ["…"],
    "checks": [{"id": "specificity", "passed": false, "detail": "…"}],
    "warning_signs": ["…"]
  },
  "report": null,
  "prediction_id": null,
  "completed": false
}
```

Mid-flow `assessment` is produced by `_flow_block`, which deliberately omits
`condition`, the candidate list and the model's top predictions. On the final
stage the full gate block is returned; `condition` exists only when the gate
authorized one.

## Report confirmation

```
POST /assessment/{id}/report             -> snapshot, confirmed: false
POST /assessment/{id}/report/confirm     -> {confirmed: true}  -> used as evidence
                                          {confirmed: false} -> kept, not used
POST /assessment/{id}/report/skip        -> no report, continue
```

The extracted rows are returned for display with `name`, `value`, `unit`,
`reference_range` and `status`. `mapped_tests` lists only unambiguous
qualitative results (for example `malaria_rdt = positive`). Everything else is
shown verbatim and unused.

## Frontend

`frontend/src/pages/SymptomChecker.jsx` implements the five steps with the
existing design system:

- `stage-track` progress indicator (done / active);
- conversational question cards with Yes / No / Skip and a reason for each;
- report upload with a confirmation table;
- history form with explicit "Not specified" defaults;
- review screen with every collected value and the missing-information list;
- "Previous" navigation on steps 2–4.

`frontend/src/pages/Prediction.jsx` renders only the gate block. It no longer
imports `ConfidenceDonut` or `DifferentialPanel`, shows no alternative model
predictions, and includes a transparency card explaining that the model's top
match was withheld.

The session id is kept in `sessionStorage`; on mount the page calls
`GET /assessment/{id}` and resumes at `step`.

## Failure behaviour

| Situation | Behaviour |
| --- | --- |
| Gate cannot run (exception) | No patient-facing assessment is produced; the UI shows insufficient information, never a condition |
| Report upload fails | Error shown; the patient can continue without it |
| Report unreadable | `readable: false`, nothing used |
| Report values unrecognised | Shown verbatim, nothing used |
| Session not found / not owner | `404` |
| Answers submitted after completion | `409` |
| No symptoms submitted | `422` |
| Refresh mid-flow | Session restored from the server at the stored stage |

## Testing

`tests/test_assessment_120.py` covers all six required scenarios plus:

- skipped answers remaining unknown;
- report confirmation gating (unconfirmed → no evidence);
- unreadable reports contributing nothing;
- foreign report ids rejected;
- owner-only sessions (doctor and admin both `404`);
- resume after refresh;
- unauthenticated access rejected;
- legacy `/prediction/predict` and `/chat/message` not naming a condition.
