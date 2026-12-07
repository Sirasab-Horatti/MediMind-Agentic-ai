# MediMind 13.4 — Intelligent Symptom Assessment & Patient-Friendly Guidance

**Release type:** additive clinical-experience release on top of 13.3. No rebuild,
no schema migration, no change to authentication, RBAC, audit logging or the
clinical assessment gate.

---

## What this release changes

### 1. A separate patient-guidance layer

New module: `backend/services/patient_guidance.py`
(`patient-guidance-13.4`).

The assessment gate still answers exactly one question: **may a condition name
be shown?** The new layer answers a different question: **what can we usefully
and safely tell this patient?** It is built from the same structured evidence
and the same gate decision, so it cannot contradict or bypass the gate.

Every completed assessment now carries a `patient_guidance` block with six
sections:

| # | Section | Content |
|---|---------|---------|
| 1 | Your symptom summary | Reported symptoms, duration, severity, age |
| 2 | Preliminary assessment | One of four presentation categories |
| 3 | What this may mean | Plain-language explanation, no probability |
| 4 | What you can do now | General self-care, tailored to symptoms and age |
| 5 | When to seek medical attention | Review prompts plus fixed emergency warning signs |
| 6 | Important limitations | What the guidance cannot do, what was missing |

Presentation categories:

- `MILD_LOW_CONCERN` — mild, no warning signs reported, safe to monitor
- `MORE_INFORMATION_NEEDED` — duration, severity or the warning screen is missing
- `MEDICAL_REVIEW_RECOMMENDED` — moderate/severe symptoms, worsening, prolonged
  symptoms, or reported risk context
- `URGENT_MEDICAL_ATTENTION` — emergency screening fired

A disease name appears in this block only when the gate authorized exactly one
possible condition; `condition_named` is otherwise `false`.

### 2. Three warning-sign states, never collapsed

`patient_guidance.warning_screen()` distinguishes:

- `REPORTED` — a warning sign was reported (escalates);
- `DENIED` — the patient explicitly answered "no" to a warning-sign question;
- `NOT_ASSESSED` — nothing was asked, or the question was skipped.

`MILD_LOW_CONCERN` is only reachable in the `DENIED` state, with a reported
severity and a known duration. A missing answer can never become reassurance.

### 3. Adaptive follow-up questions

`backend/services/followup_engine.py` (`followup-engine-13.4`):

- presentation complexity is classified as `SIMPLE`, `STANDARD` or `COMPLEX`;
- a simple presentation gets **at most three questions and one round**;
  standard four; complex six over two rounds;
- duration is asked only when it is genuinely unknown (labels such as
  `1-2 days` and `Less than a day` are parsed, so it is not asked twice);
- a presentation-critical question keeps a slot: fever trend for febrile
  presentations, headache onset for headache;
- disease-named test questions are no longer asked in the conversation — a
  patient reports tests in the reports/history step instead, where timing and
  conflicts are interpreted;
- every question carries `why_patient`, a disease-free rationale shown to the
  patient (clinician `why` is retained in the payload);
- duplicate findings are collapsed (`fever` + `mild fever` counted once).

### 4. Frontend

- `Prediction.jsx` renders the six-section guidance card first, then the
  gate's own decision as a secondary “How this result was reached” card. The
  ML top class is still never rendered.
- `SymptomChecker.jsx` shows a symptom summary, “Question N of M”, the
  patient-friendly rationale, an explicit **I don't know / Not sure** option,
  and a completion state with **Update my symptoms**.

### 5. Backend integration

`assessment_gate.evaluate()` now returns `patient_guidance` alongside the
existing fields; mid-workflow responses include it in `_flow_block` so the
conversation can summarise without exposing candidates.

When emergency screening closes a session immediately, the gate is re-evaluated
with `final=True` so the stored guidance is marked complete.

---

## Preserved invariants

- Emergency screening runs before any ordinary question and still wins.
- No condition is named without an approved rule, a reported positive test or
  an approved profile pattern; none of those routes changed.
- ML output is not an input to any patient-facing decision.
- Pending/rejected/retired clinical rules still cannot authorize a name.
- No medicine, dose, prescription or recovery-time promise is generated.
- Authentication, RBAC, patient history, reports, cardiac modules, doctor
  review, evidence traceability and audit logging are untouched.
- No database migration was required.

---

## Files

**Added**

- `backend/services/patient_guidance.py`
- `tests/test_patient_guidance_134.py`
- `tools/evaluate_guidance_134.py`
- `docs/patient-guidance-evaluation-13.4.json` (generated)
- `docs/version-13.4.md`, `docs/final-report-13.4.md`,
  `docs/patient-guidance-evaluation-13.4.md`

**Modified**

- `backend/services/followup_engine.py`
- `backend/services/assessment_gate.py`
- `backend/services/assessment_workflow.py`
- `backend/services/evidence_reasoning.py` (duration label parsing)
- `frontend/src/pages/Prediction.jsx`
- `frontend/src/pages/SymptomChecker.jsx`

---

## API impact

Additive only. `GET/POST /assessment/*` responses gain:

- `assessment.patient_guidance` (six sections, category, warning screen,
  completion state);
- `questions[].why_patient` and `questions[].presentation_critical`;
- `follow_up.complexity`, `follow_up.question_limit`, `follow_up.max_rounds`,
  `follow_up.policy`.

No endpoint was removed, renamed or made stricter.

---

## Not done in this release

- No refresh-token mechanism (access-token architecture unchanged from 13.3).
- No change to the curated red-flag rules, including the pre-existing
  fever + vomiting over-triage documented in the evaluation report.
- No clinical validation; the 118-scenario evaluation is a software test.
