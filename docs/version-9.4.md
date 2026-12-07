# MediMind 9.4 — Clinical Reliability & Readiness Audit

9.4 is an **evaluation and safety-hardening release**. It does not rebuild the
application, does not change the ML prediction algorithm, and does not remove
any 9.0–9.3 functionality. Everything below was measured on this repository;
no metric is estimated or copied from a prior version.

Reproduce the evidence:

```bash
venv/Scripts/python.exe ml/prediction_audit.py
venv/Scripts/python.exe ml/red_flag_audit.py
venv/Scripts/python.exe tools/clinical_knowledge_audit_94.py
venv/Scripts/python.exe tools/readiness_check_94.py
venv/Scripts/python.exe -m pytest tests/ -q
```

Reports: `ml/models/prediction_audit_94.json`,
`ml/models/red_flag_audit_94.json`,
`ml/models/clinical_knowledge_audit_94.json`,
`ml/models/readiness_94.json`.

---

## 1. Disease prediction evaluation

### Method

* Dataset after cleaning: **18,674 rows, 66 disease labels**.
* Primary split: **leakage-controlled grouped 60/20/20**
  (train 11,307 / validation 3,884 / test 3,483). Rows sharing the same
  order-independent symptom set stay in one split, so a reordered duplicate
  cannot cross train/test.
* Model selection used **validation macro-F1 only**; the test set was scored
  once. The audited model is a fresh fit of the deployed algorithm family
  (TF-IDF + logistic regression), not the stored artifact — the artifact was
  trained on the old random split and would have seen test rows.
* Reference: the project's original stratified 80/20 split, to quantify how
  much duplicate symptom text inflates scores.

### Test results (held-out, grouped split)

| Metric | Value |
|---|---|
| Accuracy | **0.9770** |
| Precision (macro / weighted) | 0.9795 / 0.9782 |
| Recall (macro / weighted) | 0.9748 / 0.9770 |
| F1 (macro / weighted) | 0.9762 / 0.9768 |
| Top-3 accuracy | **0.9989** |
| Errors on test | 80 of 3,483 (2.30%) |

Selected model: class-balanced logistic regression (validation macro-F1
0.9775 vs 0.9774 baseline — a negligible difference, reported as such).

### Class imbalance and per-disease performance

* Rows per class: min 228, max 324, mean 282.9; max/min ratio **1.42**.
  The dataset is nearly balanced by construction.
* **No disease has F1 below 0.80.** Weakest classes:

| Disease | F1 | Precision | Recall | Support |
|---|---|---|---|---|
| Liver Disease | 0.830 | 0.951 | 0.736 | 53 |
| Chickenpox | 0.868 | 0.958 | 0.793 | 29 |
| Hepatitis | 0.899 | 0.848 | 0.957 | 70 |
| Chronic Kidney Disease | 0.903 | 0.933 | 0.875 | 32 |
| Urinary Infection | 0.905 | 0.826 | 1.000 | 19 |

Most frequent confusions: Liver Disease → Hepatitis (12), Cholera → Food
Poisoning (6), Allergic Rhinitis → Common Cold (5). These are clinically
adjacent labels, so some errors are taxonomy errors rather than dangerous
mistakes.

### Leakage and label overlap

* Exact symptom-text overlap between splits: **0**.
* Same symptom-set overlap between splits: **0**.
* Group integrity: **pass**.
* Near-duplicate label pair identified for review:
  `Urinary Infection` / `Urinary Tract Infection`.

### Optimism from the old random split

The random-split reference scored 0.9802 accuracy / 0.9805 macro-F1, i.e.
**0.32 / 0.43 percentage points higher** than the leakage-controlled test.
That difference is the measured optimism, not a model improvement claim.

**Do not read these numbers as clinical diagnostic accuracy.** The dataset is
synthetic/augmented and clinically separable, with no external validation.

---

## 2. Red-flag evaluation

### Corpus

54 fixed scenarios: **22 emergency, 8 urgent, 24 routine controls**, covering
cardiac, respiratory, neurological, infection, abdominal/renal, allergy/skin,
dehydration, hepatic and mental-health presentations, including combinations.
The corpus is small and author-written; it is not external clinical validation.

### Results

| Metric | Value | Meaning |
|---|---|---|
| Sensitivity (any escalation) | **0.9333** (28/30) | positives that reached urgent or emergency |
| Emergency sensitivity | **1.0000** (22/22) | emergencies escalated to emergency care |
| Emergency undertriage | **0.0000** | emergencies downgraded or missed |
| Specificity | **1.0000** (24/24) | routine controls not escalated |
| False-positive rate | **0.0000** | — |
| False-negative rate | **0.0667** | 2 of 30 positives |
| Exact level match | 0.9630 | correct urgency level |

### Missed cases (reported, not hidden)

1. `RESP-04` — isolated “difficulty breathing today” with no severity:
   returns no escalation. Clinically this needs at least same-day review; the
   engine only escalates breathlessness when severity is marked severe.
2. `NEURO-08` — severe headache for three days without fever or neurological
   signs: returns no escalation.

A third dangerous gap found by the first audit run was **fixed**: fever plus
“cannot touch her/his chin to chest” did not match the stiff-neck rule because
only one phrasing was listed. The rule now recognises the common variants;
emergency sensitivity moved from 0.9545 to 1.0. This is a phrasing coverage
fix to an existing sourced rule, not a new clinical claim.

These results describe this corpus only. MediMind is **not** a validated
medical triage system.

---

## 3. Patient profile integration

* New `GET /profile/health-context` returns the stored context with
  **per-field provenance**: `patient_profile`, `medical_history`,
  `account_profile` or `not_provided`.
* New `PUT /profile/health-context` lets the patient review and update
  allergies, existing conditions and current medicines. It only touches the
  caller's own record; there is no patient id in the path.
* Active `MedicalHistory` rows (allergy / condition / medication) are used as a
  fallback when the profile snapshot is empty — the row's own source is kept.
* Patients' own stored context is now reused **automatically** by
  `POST /clinical/health-guidance/assess`; they are not asked to retype it.
  Explicit request values still win.
* Missing fields remain missing: the response lists them under
  `context_sources.missing` and in `personalization.patient_context`, and says
  guidance is limited. No default is invented.
* Previous assessments are shown for continuity (`count`, last prediction,
  review status) but are never used to guess a missing allergy or condition.
* Access still goes through the existing 8.0 guard: patient self, assigned
  doctor, or admin. An unassigned doctor receives 403.
* The Profile page now includes an editable health-context card, and the
  guidance panel shows which fields were reused or are missing.

---

## 4. Clinical knowledge quality

Report: `ml/models/clinical_knowledge_audit_94.json`, also available to admins
at `GET /admin/clinical-knowledge/quality-audit`.

### Auditor scope

Sources (URL validity, publication date, staleness >5 years, verification
history), disease–symptom mappings (missing mappings, unknown canonical
symptom names, guideline/evidence links), medicines (source, approval
provenance, contraindications, interactions, dosage, evidence age), guideline
conflicts, and reviewer qualification.

### Current findings

| Area | Result |
|---|---|
| Clinical sources | 51 total, 49 active |
| Stale publication (>5 years) | 17 |
| Missing publication date | 15 |
| Never recorded as verified | 43 |
| Diseases / symptom mappings | 35 / 223 |
| Diseases without symptoms / guideline / evidence | 0 / 0 / 0 |
| Symptom names outside canonical vocabulary | 0 |
| Medicine entries | 2, both `PENDING_CLINICAL_REVIEW` |
| Approved without source / unverified dosage | 0 / 0 |
| Missing interaction rules | 1 (`MED-SALINE-NASAL`) |
| Open guideline conflicts | 0 |

Severity summary: **0 HIGH, 2 MEDIUM, 3 LOW**. The audit deliberately reports
counts and affected rows instead of a composite score.

### Clinical reviewer gate

* New qualification fields on `User`: `clinical_credential`,
  `clinical_reviewer_verified`, `..._verified_at`, `..._verified_by`
  (additive safe migration).
* **Only a DOCTOR with an administrator-verified credential may APPROVE
  medicine content.** An ADMIN account is rejected with 403 even though it can
  manage the platform; administrator permissions are operational, not clinical.
* Admins can still REJECT and RETIRE unsafe content — safety withdrawal stays
  an administrative action.
* `GET /admin/clinical-reviewers` lists the roster and the policy;
  `POST /admin/clinical-reviewers/{id}/verify` records a credential check;
  `POST .../revoke` withdraws authority. Both are audited.
* Unreviewed medicines remain hidden from patients (`PENDING_CLINICAL_REVIEW`
  entries never appear in the patient directory or guidance options).

Two live doctor accounts are currently unverified, so they cannot approve
clinical content until an administrator verifies their credentials. This is
reported as a LOW finding, not treated as a defect to bypass.

---

## 5. End-to-end workflow

`POST /prediction/predict` (normal cold path) followed through symptoms →
normalization → prediction → differential → red flags → guidance → medicine
gate → doctor review → audit history passed in the test suite, plus:

* **Emergency**: chest pain + difficulty breathing sets `emergency.required`
  and returns `WITHHELD_FOR_EMERGENCY`; no medicine options.
* **Incomplete**: unsupported symptoms return no matched condition,
  `NO_SUPPORTED_CONDITION`, and `personalization.limited = true`.
* **Unusual / negation**: “fever and cough but no sore throat” does not extract
  the negated symptom.
* A patient cannot read the admin audit log (403).

---

## 6. Readiness

`tools/readiness_check_94.py` checks the live DB backup/restore path, migration
idempotency, model latency and operational documents. Measured on this
machine:

| Check | Result |
|---|---|
| Online DB backup → temp file | 1.58 MB, 62 tables, 0.044 s |
| Restored backup integrity | `ok` |
| Rows readable from restore | 8 users, 2 medicines |
| Safe migrations on second run | none applied (idempotent) |
| Model load | 0.59 s |
| Single-row prediction latency | median 5.61 ms, p95 18.53 ms (40 samples) |
| Required documents | all present |
| Required endpoints registered | all present |

The latency figure is local model inference, not an end-to-end HTTP
benchmark. The full test suite, RBAC checks and frontend build are the other
readiness gates.

### Responsive layout re-check

The Profile page (new health-context card) and the Prediction page were
measured in the running frontend at four widths. Document width never
exceeded the viewport and no input/button was clipped:

| Viewport | Profile document / client | Prediction document / client |
|---|---|---|
| 1440 px | 1431 / 1431 | 1440 / 1440 |
| 1024 px | 1015 / 1015 | — |
| 768 px | 759 / 759 | — |
| 390 px | 382 / 382 | 390 / 390 |

The guidance result panel itself (rendered only after an assessment) was not
visually exercised in the browser during this pass; its new provenance text is
covered by API assertions.

Limitations that remain include: no external clinical validation, no
multi-centre data, no real triage validation, synthetic training data, and the
two documented red-flag gaps above.

---

## 7. Test and build results

| Gate | Result |
|---|---|
| Full backend suite | **566 passed, 0 failed**, exit 0 (~6.5 min) |
| Focused guidance suite | 81 passed (77 existing + 4 prediction-audit) |
| Frontend build | `vite build` succeeded |
| Existing 522 tests | all preserved; one 9.3 admin-approval test was strengthened to the new policy, none removed or weakened |

## 8. Next recommended phase (9.5)

1. Close the two documented red-flag gaps with sourced rules and regression
   scenarios (isolated breathlessness; persistent severe headache).
2. Add age-aware red flags (infant/older-adult fever and dehydration), which
   currently cannot fire because the engine has no age input.
3. Build a proper clinical-review operations process: credential verification,
   reviewer rosters per specialty, and periodic re-review of approved entries.
4. Refresh or retire the 17 stale sources and record verification dates.
5. Add prospective, de-identified evaluation with clinician adjudication before
   any claim of clinical performance.
