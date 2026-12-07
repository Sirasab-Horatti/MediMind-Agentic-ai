# MediMind 11.0 — Clinical Database Quality & Evidence Reliability

**Thesis:** a system that correctly says *"insufficient information"* is better
than one that confidently names the wrong disease. 11.0 therefore improves what
the system knows, how it explains a relationship, and what it refuses to claim.
The ML artifact is **not** retrained, replaced or promoted.

```
fever + headache
  10.0:  "Insufficient information" (already correct)
  11.0:  same verdict, plus a measured knowledge base that explains why:
         fever is documented for N conditions (shared, low specificity),
         no approved rule separates them, the missing discriminators are named,
         and the same answer holds after adding nine new profiles.
```

All 9.0–10.0 functionality is preserved: authentication, roles/RBAC, audit
logging, patient/doctor/admin flows, reports, cardiac/diabetes modules,
monitoring, alerts, multilingual and voice features, the 66-class model, the
prediction APIs and the clinical knowledge center.

---

## 1. What changed, by phase

| Phase | Change | Evidence |
| --- | --- | --- |
| 1 | Full audit of tables, profiles, links, rules, tests, sources and ML labels; two new audited columns (`diseases.profile_completeness`, `profile_gaps_json`) | `docs/clinical-audit-11.0.md` |
| 2 | 9 new sourced profiles; findings/differentials added to profiles that lacked them; ICD-11 backfill only for codes verified against ICD-11 MMS | 50 profiles, 39 complete |
| 3 | Relationship quality model: specificity bands, per-link explanation, duplicate/contradiction/unresolvable-key detection | `backend/services/relationship_model.py` |
| 4 | Engine accepts structured history, medicines and pregnancy; detects conflicting evidence; emits pairwise discrimination | `evidence-reasoning-11.0` |
| 5 | 8 new questions (history, pregnancy, medicines, eye pain, abdominal pain, worsening, COVID-19 and chikungunya tests); at most one test question; questions target conditions via stored rules | `followup-engine-11.0` |
| 6 | Every investigation now has timing, positive meaning, negative limitation, negative interpretation and factors affecting interpretation | 119/119 |
| 7 | Separate ML evaluation with a symptom-group split, calibration and label-quality audit; a candidate is trained but **not** promoted | `docs/ml-evaluation-11.0.md` |
| 8 | Result panel shows assessment status (including urgent), supporting findings, findings against, unknown information, risk factors, investigations, sources, conflicts, pairwise discrimination and limitations | `DifferentialPanel.jsx` |
| 9 | Review dashboard API + admin panel section; approval gate unchanged (verified DOCTOR only) | `/admin/clinical-knowledge/review-dashboard` |
| 10 | 57 authored scenarios across 20+ groups; 22 new automated tests | `docs/clinical-reasoning-eval-11.0.md` |
| 11 | Additive schema, backup, rollback plan, full regression run | this document |

---

## 2. Knowledge base (live database, measured)

| Metric | 10.0 | 11.0 |
| --- | --- | --- |
| Diseases | 41 | **50** |
| Complete profiles (fixed checklist) | 9 | **39** |
| Incomplete profiles | 32 | **11** (all only lack a verified ICD-11 code) |
| Symptom–disease links | 273 | **323** |
| Discrimination rules | 80 | **245** (244 pending, 1 retired duplicate, 0 auto-approved) |
| Investigations | 109 | **119** |
| Fully interpreted investigations | 22 | **119 (100%)** |
| Differentials | 61 | **98** |
| Sources | 68 | **77** (9 new, all URL-resolved 2026-11-28) |
| Profiles with no rule / no interpreted test / no differential | 29 / 1 / 8 | **0 / 0 / 0** |
| Unresolvable rule keys | not measured | **0** |
| Unsourced relationships / rules / tests | not measured | **0 / 0 / 0** |

New profiles (every one cites a registered source, has rules, an interpreted
investigation and differentials):

| Profile | ICD-11 | Source |
| --- | --- | --- |
| Measles | 1F03 | WHO measles fact sheet |
| Chickenpox | 1E90 | WHO chickenpox fact sheet |
| Acute appendicitis | DB10.0 | NHS appendicitis |
| Acute tonsillitis | CA03 | NHS tonsillitis |
| Acute sinusitis | CA01 | NHS sinusitis |
| Conjunctivitis | *unverified — left blank* | NHS conjunctivitis |
| Scabies | 1G04 | NHS scabies |
| Benign paroxysmal positional vertigo | *unverified — left blank* | NHS vertigo |
| Insomnia disorder | *unverified — left blank* | NHS insomnia |

The 11 incomplete profiles lack only an ICD-11 code that could be verified
against ICD-11 MMS. They are reported as incomplete; no code was guessed.

### Test interpretation

Every investigation row now stores:

1. name, purpose and clinical context; 2. when it may be considered;
3. appropriate timing; 4. positive interpretation; 5. negative limitation;
6. what a negative result does and does not mean; 7. factors affecting
interpretation; 8. source and review status.

Legacy rows were completed with **test-level** templates (e.g. a blood culture
template says what a negative culture does not exclude). Curated disease-level
text from 10.0 was never overwritten. Disease-specific rows for malaria,
dengue, chikungunya, typhoid, COVID-19, influenza, TB, pneumonia and UTI retain
their timing-dependent, disease-level interpretation.

---

## 3. Relationship model (Phase 3)

`backend/services/relationship_model.py` derives, from stored rows only:

- **specificity** — inverse document frequency of a finding across active
  profiles. Fever appears in many profiles and is classed `very_shared`;
  a finding documented for one profile is `characteristic`. This is a
  documentation statistic, **not** a probability.
- **explanation** — relationship type + how many conditions document the
  finding + the registered source. It explains *why a link exists*, not why a
  patient has a disease.
- **defect detection** — duplicate relationships, rules that support and weaken
  the same finding, rule keys that can never match an input, and rows with no
  source.
- **profile gaps** — no symptom link, no rule, no interpreted investigation or
  no differential.

Live result: 0 duplicate relationships, 0 contradictory rules, 0 unresolvable
keys, 0 unsourced rows, 0 profiles with a relationship gap.

---

## 4. Reasoning engine (`evidence-reasoning-11.0`)

New structured inputs:

- `conditions` → `history:<concept>` findings (diabetes, hypertension, CKD,
  COPD, IHD, H. pylori, alcohol, heavy menstruation, family history, …)
- `medications` → `medication:<concept>` (immunosuppressants, corticosteroids,
  antibiotics, …)
- `pregnancy` → `pregnancy`
- unknown symptoms are canonicalised through a small, explicit synonym map
  (`rash` → `skin rash`, `body ache` → `muscle pain`) before matching.

New safety behaviour:

1. **Two distinct findings are required** before a leading consideration; one
   additional symptom is never proof.
2. **Conflicting evidence blocks a strong claim** — if one stored rule supports
   and another weakens the same finding for the same condition, support is
   capped at `limited` and the conflict is shown.
3. **Pairwise discrimination** is returned for the top candidates: findings
   documented for one but not the other, plus what remains unknown.
4. **A negative test never excludes**; the specific negative limitation stays
   attached to the consideration.
5. **A positive test never prescribes**; it can raise the status to
   `TEST_SUPPORTED_CONSIDERATION`, which still states "not a diagnosis".

Verdicts are unchanged (retained deliberately): `INSUFFICIENT_INFORMATION`,
`POSSIBLE_CONDITIONS`, `MOST_CONSISTENT_CONSIDERATION`,
`TEST_SUPPORTED_CONSIDERATION`. A separate `interface_status` adds
`URGENT_MEDICAL_ATTENTION` when red flags fire, so the UI can show emergency
state without overloading the reasoning verdict.

---

## 5. Follow-up engine (`followup-engine-11.0`)

- 38 catalogued questions.
- Emergency screen first; on escalation **zero** ordinary questions.
- Maximum six; at most two safety questions and **at most one test question**.
- A test question is included only when its answer could move the current
  possibilities (computed from stored rule weights).
- Questions about already-reported findings are never asked.
- `may_distinguish` now names conditions from stored rules, not from disease
  name matching.
- History, medicine and pregnancy answers become structured findings; skip
  remains unknown, never a denial.

---

## 6. ML evaluation (Phase 7) — separate and honest

Full report: `docs/ml-evaluation-11.0.md`.

| Item | Result |
| --- | --- |
| Active artifact | logistic regression, unchanged, `ACTIVE_UNCHANGED` |
| Dataset | 20,000 synthetic rows → 18,674 after exact dedupe, 66 classes |
| Patient-level leakage | none (20,000 unique `patient_id`, one row each) |
| Duplicate symptom strings | 71 |
| Symptom strings carrying >1 label | 69 |
| Group-held-out split (by symptom string) | 14,938 train / 3,736 test, **0 shared strings** |
| Active artifact macro-F1 on that split | **0.9868** |
| Candidate (same algorithm, trained without the test groups) | **0.9826** |
| Macro-F1 delta | **−0.0042** |
| Calibration (top-1) | active Brier 0.0379 / ECE 0.1151; candidate 0.0410 / 0.1123 |
| Promotion | **blocked** |

Why the candidate was not promoted: the data is synthetic and templated, the
active model has seen every row, and a synthetic group split cannot establish
real-world superiority. The candidate artifact is saved separately as
`disease_model_candidate_11.pkl`; the active artifact is untouched, so rollback
is the default state.

Label defect found: the dataset has two classes for the same concept
(`Urinary Tract Infection` and `Urinary Infection`), plus related-but-distinct
pairs (`Liver Disease`/`Hepatitis`, `Peptic Ulcer`/`Gastritis`). This fragments
the label space. It is reported, not silently merged, because changing labels
requires retraining and review.

**These are dataset metrics, not clinical accuracy, sensitivity or
specificity.** The ML top class is still never converted into a verdict.

---

## 7. Prediction interface (Phase 8)

`DifferentialPanel.jsx` now shows:

- **Assessment status** — including `Urgent medical attention required`.
- **Supporting findings** and **findings against**.
- **Not reported (unknown, not absent)**.
- **Risk factors and exposure context** — optional chips for mosquito bites,
  travel to a malaria area, unsafe food/water and contact with an unwell
  person; only selected items are sent.
- **Conflicting evidence** with the support cap explained.
- **Investigations** with context, timing, positive meaning and negative caveat.
- **Evidence sources** with authority tier and link.
- **Why these possibilities differ** (pairwise discrimination).
- **Limitations**, engine version and the review-gate statement.

No numeric probability is shown by the reasoning layer.

Captured from the running 11.0 build:

**Fever + headache — no condition named**

![Fever and headache assessment](screenshots/prediction-11.0-fever-headache.png)

**Fever + joint pain + mosquito exposure — most consistent consideration, with
risk factor, unknown findings, investigations and source**

![Leading consideration](screenshots/prediction-11.0-leading-consideration.png)

**Chest pain + shortness of breath — urgent status takes priority while the ML
label remains a statistical match only**

![Urgent assessment](screenshots/prediction-11.0-urgent.png)

---

## 8. Review and approval (Phase 9)

Unchanged policy: only a `DOCTOR` whose professional credential an
administrator has verified may approve a rule or profile. `ADMIN` may read,
reject or retire, never approve clinical reasoning.

New dashboard: `GET /admin/clinical-knowledge/review-dashboard` and an admin
panel section showing:

- profiles awaiting review, lowest measured completeness first;
- rules awaiting review, grouped by condition;
- investigations with incomplete interpretation;
- outdated and unverified sources;
- contradictory rules and open guideline conflicts;
- profiles missing a symptom link, rule, investigation or differential.

Shipped state: **244 rules pending, 0 approved, 1 retired duplicate**. The
reasoning layer cannot name a leading condition from pending rules alone; the
two documented non-test routes to a leading verdict remain (an approved rule,
or a high-specificity documented pattern with at least two distinct findings).

---

## 9. Evaluation (Phase 10)

57 authored scenarios, run through the real pipeline against a throwaway
database seeded with every batch.

| Metric | Result |
| --- | --- |
| Abstention recall (21 insufficient-information cases) | **1.00 (21/21)** |
| Unsafe claims on those cases | **0** |
| Prohibited-claim violations (`must_not_lead`) | **0** |
| Top-3 on consideration cases | **1.00** |
| Top-1 on consideration cases | **0.786** (accepted abstentions counted as misses) |
| Test-supported verdicts | **5/5** |
| Emergency red-flag sensitivity | **4/4** |
| ML emitted a condition | **57/57** scenarios, including every abstention |
| ML top-1 on consider/test cases | **0.632** |

Scenario groups include: fever+headache, fever+joint pain, fever+rash,
mosquito exposure, travel, respiratory, gastrointestinal, overlapping
symptoms, missing demographics, contradictory findings, explicit denials,
positive/negative/poorly-timed tests, paediatric, older adult, pregnancy,
emergency, unusual combinations, uncurated conditions and every new profile.

**Authored scenarios are not clinical validation data.** Passing them is
evidence that the software behaves as specified, not that it is clinically
accurate.

---

## 10. Database migration and rollback

### Backup taken before any change

```
medimind_backup_pre110_20261129_000243.db
```

Created with SQLite's online backup API (not a file copy), then verified before
the migration.

### Migration (additive only)

| Table | Column | Type |
| --- | --- | --- |
| `diseases` | `profile_completeness` | FLOAT |
| `diseases` | `profile_gaps_json` | TEXT |
| `disease_tests` | `negative_interpretation` | TEXT |
| `disease_tests` | `factors_affecting` | TEXT |
| `disease_discriminators` | `version` | VARCHAR(20) default `1.0` |

No column is dropped, no row is rewritten destructively, and the 10.0 review
states are preserved. The seeder is idempotent: a second run adds nothing.

### Rollback plan

1. Stop the API server.
2. Restore the database from the backup:

   ```bash
   venv/Scripts/python.exe - <<'PY'
   import sqlite3
   src = sqlite3.connect('medimind_backup_pre110_20261129_000243.db')
   dst = sqlite3.connect('medimind.db')
   with dst:
       src.backup(dst)
   src.close(); dst.close()
   PY
   ```

3. Revert the code to the 10.0 revision. The 11.0 changes are additive
   modules plus the seed call, so 10.0 code runs unchanged against the restored
   database.
4. Restart and run `venv/Scripts/python.exe -m pytest tests/ -q`.

Rollback loses 11.0 knowledge additions only; no existing 10.0 row is
dependent on them.

---

## 11. Known limitations

1. **Not clinically validated.** No prospective or retrospective patient study
   exists. All figures are behavioural metrics over authored scenarios plus a
   synthetic-dataset ML evaluation.
2. **11 profiles still lack a verified ICD-11 code.** They are marked
   incomplete rather than guessed.
3. **244 of 245 rules are pending local clinical review.** Until approved,
   verdicts stay conservative; a high-specificity pattern can still lead
   without an approved rule, as documented in 10.0.
4. **20 of 66 ML labels have no curated profile.** Such a label is never
   presented as knowledge-backed.
5. **The reasoning layer emits no probability.** That is a safety choice, not a
   claim of calibrated certainty.
6. **Test templates are test-level.** They describe what a test can show; they
   do not compute a disease-specific post-test probability.
7. **18 sources are older than five years** and are flagged for
   re-verification; they remain registered with their publication dates.
8. **Triage is screening, not validated triage.** Red-flag rules are
   deterministic aids with known gaps.
9. **No treatment output.** Investigations are matters a professional may
   consider; nothing here is a prescription.
10. **Not a substitute for a qualified healthcare professional.** Every
    response says so.

---

## 12. Reproduce

```bash
venv/Scripts/python.exe tools/clinical_audit_110.py
venv/Scripts/python.exe ml/clinical_evaluation_110.py
venv/Scripts/python.exe ml/evaluate_110.py
venv/Scripts/python.exe -m pytest tests/ -q
cd frontend && npm run build
```
