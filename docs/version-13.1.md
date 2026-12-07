# MediMind 13.1 - Clinical dataset strengthening and patient-friendly assessment

13.1 continues the 12.0/13.0 implementation. It does not rebuild the
application and does not introduce an ML diagnosis path. The central
assessment gate remains the only route to a patient-facing condition name.

## What changed in 13.1

### Assessment safety

1. **A single approved rule can no longer authorize a condition.** The
   clinically approved rule route now requires at least two approved rules
   covering at least two independent evidence categories. Pending rules and
   raw symptom matches cannot corroborate an approved rule.
2. **A reported negative test now contradicts a condition it was supporting.**
   A negative result for a test whose positive result supports the condition
   is recorded as a conflict and removes test support, even when the positive
   rule did not match.
3. **A qualifier can no longer be invented by fuzzy symptom matching.** A
   multi-word fuzzy correction must match the first word closely, so
   "fever, headache" no longer becomes "severe headache" (which could trigger
   an emergency red flag).
4. **Rejecting, retiring or returning a rule for revision downgrades an
   approved condition profile** to `NEEDS_REVISION`. Approval must be
   re-confirmed when its evidence changes.
5. **The insufficient-information message explicitly says it does not mean
   something serious is present**, while keeping the recommendation for
   professional assessment.
6. **Curated symptom variants can no longer be double-matched by fuzzy
   correction.** A browser review found that "tiredness" mapped to fatigue
   and was also fuzzy-matched to "redness", adding an unreported symptom to
   the patient result. Text already matched by an exact concept or curated
   variant is now excluded from fuzzy matching. A regression test covers it.

All 13.0 guardrails remain: no ML confidence in the gate, no unreviewed rule
evidence, no positive-test requirement in every situation, no numerical
probability shown to patients, and no disease list during the question stage.

### Clinical review workflow

- Added the `NEEDS_REVISION` review state to the database vocabulary, API,
  filters, queue counts and reviewer UI.
- Rejection, retirement and needs-revision require a written note and are
  audited with reviewer identity, role and credential-verification status.
- Rule detail now includes supporting condition-level evidence, risk factors,
  priority band, missing information, contradictory findings, affected
  conditions, differentials and full history.
- Rule lists are ordered by condition review priority (documentation
  statistic), pending first.
- New reviewer workspace `/doctor/clinical-review` for doctors and
  administrators. Approval is disabled unless the account is a verified
  doctor; rejection/retirement remain available as safety actions.
- New `GET /admin/clinical-knowledge/dataset-audit` endpoint.

No rule was automatically approved. At the end of this work, **0 rules and
0 profiles are approved**.

### Dataset audit and profile metadata

New `backend/services/dataset_audit.py` measures each of the fifteen required
profile elements and reports:

- missing elements per condition and across the dataset;
- review priority per condition;
- source problems (invalid/missing URL, undated, stale, unverified, unlinked);
- incomplete investigation interpretations;
- duplicate/colliding names;
- contradictory rules;
- prioritized pending rules.

The previous stored completeness values were all `1.0`, which was not
measured and was not credible. They are now measured: average completeness is
80%, and no profile is complete under the 15-element definition. The audit
marks ICD-11 codes as **recorded but not independently verified**, because no
verification record exists.

Generated report: `docs/clinical-dataset-audit-13.1.md` (and `.json`).

#### What was not added

No new disease profile, symptom relationship, risk factor, source, statistic,
ICD-11 code or clinical recommendation was invented to raise completeness.
The audit identifies the gaps; filling them requires authoritative sources and
qualified review. This is a deliberate limitation, not an omission.

### Patient-facing presentation

The 13.0 result hierarchy is preserved: status, plain explanation, supporting
information, missing information, next action, emergency guidance. The
possible-condition panel is a single condition framed as a consideration, not
a diagnosis, with no probability and no list of serious alternatives. The
doctor-facing detail remains available in the reviewer workspace and existing
clinical views.

### Evaluation

`ml/assessment_evaluation_131.py` runs **118 authored scenarios** and measures
ten areas, now including patient-facing language. It writes
`docs/assessment-evaluation-13.1.md` and `.json`.

These are hand-authored software tests. They are not clinical validation and
do not measure diagnostic accuracy.

## Preserved behaviour

- Central assessment gate and its three authorization routes.
- Five-stage assessment workflow, sessions, corrections and finalization.
- Report confirmation, identity matching, staleness, units and conflicts.
- Patient privacy, RBAC, reviewer qualification gate and audit logging.
- Existing ML model, used only for internal context.
- Clinical knowledge database and all pending rules.
- Existing patient and doctor pages (one new reviewer page added).

## Verification

- Database backup: `medimind_backup_131_20261130_191809.db` (created before
  13.1 database work).
- Backend tests: full suite passed (see `docs/final-report-13.1.md` for the
  exact count and any limitations).
- Frontend production build: passed (`vite build`, exit 0) with one
  pre-existing duplicate-key warning in `MedicalReports.jsx`.
- Evaluation: 118/118 scenarios passed; 0 candidate leaks; 111/112
  appropriate abstention; 6/6 named-condition traceability; 12/12 report
  extraction; 10/10 emergency; 8/8 review scenarios; 118/118 patient-language
  guard; 72/74 follow-up relevance.
- Browser workflow and screenshots: seven screens captured in
  `docs/screenshots/` (symptom entry, adaptive questions, report
  confirmation, insufficient information, supported possible condition,
  emergency, reviewer dashboard).

See `docs/final-report-13.1.md` for the full account and
`docs/clinical-dataset-audit-13.1.md` for the measured dataset audit.

## Known limitations and incomplete work

- **No clinically approved rules or profiles.** There is no genuine qualified
  reviewer attached to this work, so nothing was approved. The system
  therefore abstains for every symptom-only presentation.
- **No ICD-11 codes independently verified.** 39 codes are recorded; none were
  re-verified in 13.1.
- **No source was certified as supporting a rule.** 68 of 77 sources have an
  unconfirmed verification status; 32 have no publication date; 18 are older
  than five years; 21 are unlinked to knowledge records.
- **Typical duration/progression is not stored.** 46 profiles lack it; the
  audit reports this instead of inventing values.
- **No new disease profiles were added.** The priority list identifies where
  source-backed profiles are needed, but adding them responsibly requires
  verified sources and review.
- **Report OCR/PDF support is the 13.0 implementation.** It was exercised by
  the evaluation; it was not materially extended in 13.1.
- **Mobile layout was not visually inspected** in this pass; the review page
  uses existing responsive layout classes but this was not screenshot-tested.
- MediMind remains a preliminary assessment aid, not a diagnostic device, and
  this work is not clinical validation.
