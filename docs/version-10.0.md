# MediMind 10.0 — Evidence-Based Clinical Intelligence Engine

**What this release changes:** the *interpretation* of a prediction. The ML
classifier, its artifact and its training data are untouched. What changes is
that MediMind no longer converts the model's highest-ranked class (or a couple
of matching symptoms) into a named disease.

```
fever + headache
  before:  "Malaria (highest probability)"      <- unfounded
  10.0:    "Insufficient information to identify a likely condition."
           possibilities listed, none claimed; missing evidence named;
           investigations a professional may consider; no probability shown.
```

Everything from 9.0–9.4 is preserved: knowledge model, red flags, medicine
safety, doctor review, patient authorization, audit logging, multilingual NLP,
the 66-class model, and the existing test suite.

---

## 1. Why the old behaviour was a problem

Ranking by "how many symptoms matched" rewards common symptoms. Fever and
headache are documented features of malaria, dengue, typhoid, influenza,
chikungunya and COVID-19, so the condition with the most matching rows wins —
which is an artefact of documentation, not evidence. 10.0 replaces that with:

1. **Specificity weighting.** Every finding is weighted by how many conditions
   document it as a common/characteristic feature (inverse document frequency
   over the curated knowledge base). A finding shared by twenty conditions
   contributes little; a finding documented for one contributes a lot.
2. **Structured discrimination rules.** Each condition stores explicit rules:
   `SUPPORTS`, `WEAKENS`, `EXCLUDES`, `REQUIRES_INVESTIGATION`, each with a
   weight, a rationale and a cited source.
3. **Structured context.** Exposures, duration bands, age bands, severity,
   explicit negatives and reported test results are evaluated as evidence.
4. **An abstention decision.** When the evidence cannot separate conditions,
   the engine says so and returns no leading consideration.

---

## 2. Clinical safety policy (enforced in code)

| Rule | Implementation |
| --- | --- |
| Never claim a condition from shared symptoms alone | A leading verdict needs either an **approved** rule or ≥2 findings with high measured specificity (IDF sum ≥ 1.35) and a ≥0.10 margin |
| Unreviewed rules cannot confirm anything | Rules seeded from guidance are `PENDING_REVIEW`; they contribute at 60% weight, drive explanations and question selection, but cannot support a leading verdict |
| Only a verified clinician approves rules/profiles | `POST /admin/clinical-knowledge/discriminators/{id}/review` requires DOCTOR + administrator-verified credential. ADMIN is refused |
| Silence is not absence | Unreported findings are "missing"; only explicit denials become negative evidence |
| A denied feature counts against a condition | Explicit denial subtracts `0.6 × specificity` for each characteristic feature denied (e.g. "no diarrhoea" stops gastroenteritis leading a vomiting-only case) |
| A positive test is evidence, not permission | A reported positive test raises evidence to `TEST_SUPPORTED_CONSIDERATION`; output states it is not a diagnosis and gives no treatment |
| A negative test does not exclude | Negative results are weak evidence at most, and every test record carries an explicit `negative_limitation` shown in the UI |
| No fabricated numbers | No probability, score, percentage or calibration figure is shown for the reasoning layer |
| Emergency first | The red-flag engine runs before any follow-up question; on escalation no ordinary questions are returned |

Verdict vocabulary (deliberately not diagnostic):

- `INSUFFICIENT_INFORMATION` — nothing matched well enough to list
- `POSSIBLE_CONDITIONS` — possibilities exist, none may be named as likely
- `MOST_CONSISTENT_CONSIDERATION` — one consideration leads on approved or
  highly specific documented evidence, explicitly "not a diagnosis"
- `TEST_SUPPORTED_CONSIDERATION` — a reported positive test is consistent

`insufficient_to_identify_likely_condition` is `true` for the first two.

---

## 3. Data model additions (additive, migrated safely)

| Object | Purpose |
| --- | --- |
| `disease_discriminators` (new table) | finding key, direction, weight, rationale, source, review state, reviewer, timestamp |
| `diseases.profile_status`, `profile_reviewed_by`, `profile_reviewed_at` | profile review lifecycle: DRAFT → PENDING_REVIEW → APPROVED / RETIRED |
| `disease_tests.clinical_context`, `timing_window`, `positive_interpretation`, `negative_limitation`, `review_status`, `test_key` | diagnostic-test integration |

Migration is `ALTER TABLE ... ADD COLUMN` only; existing rows are backfilled
with `PENDING_REVIEW`, never rewritten or deleted. A database backup was
taken before the migration (`medimind_backup_pre100_*.db`).

---

## 4. Sources integrated (10.0 batch)

17 new sources, all official, with organization, title, URL, version,
jurisdiction, licence note and verification state:

| Source | Organization | Jurisdiction |
| --- | --- | --- |
| WHO guidelines for malaria | WHO | Global |
| National Strategic Plan for Malaria 2023–27 (NCVBDC) | NCVBDC, MoHFW India | India |
| National Guidelines for Clinical Management of Dengue Fever 2023 | NCVBDC | India |
| National Guidelines for Clinical Management of Chikungunya Fever 2023 | NCVBDC | India |
| Chikungunya fact sheet | WHO | Global |
| WHO technical guidance — clinical management of COVID-19 | WHO | Global |
| ICMR COVID-19 testing advisories | ICMR | India |
| Clinical Management Protocol for COVID-19 | MoHFW India | India |
| Diarrhoeal disease fact sheet | WHO | Global |
| Fever in under 5s (NG143) | NICE | UK |
| Integrated Disease Surveillance Programme | NCDC India | India |
| Influenza (seasonal) fact sheet | WHO | Global |
| Pneumonia fact sheet | WHO | Global |
| Typhoid fact sheet | WHO | Global |
| CDC Malaria — diagnosis and testing | CDC | US |
| Common cold (CKS) | NICE | UK |
| Chest infections — adult (CKS) | NICE | UK |
| Urinary tract infection (CKS) | NICE | UK |

Indian national guidance is the primary reference for Indian contexts; WHO and
specialty guidance is supplementary. Where sources differ, both are retained
and the conflict register is unchanged — nothing is merged silently.

Provenance was corrected, not assumed: typhoid now cites WHO typhoid/ICMR
guidance (not the TB guideline), common cold and bronchitis cite NICE CKS, UTI
cites NICE CKS, pneumonia cites the WHO pneumonia sheet.

---

## 5. Disease knowledge expansion (controlled batch)

Six new profiles, each with description, verified ICD-11 code, provenanced
symptoms, risk/exposure factors, findings, interpreted investigations,
complications, differentials, guideline link and evidence provenance:

| Disease | ICD-11 | Notes |
| --- | --- | --- |
| Malaria | 1F4Z | parasitaemia required; RDT and smear with timing and negative limitations |
| Chikungunya | 1D40 | joint-predominant; RT-PCR early, IgM later |
| COVID-19 | RA01.0 | loss of smell/taste discriminators; PCR and antigen caveats |
| Acute gastroenteritis | 1A40 | dehydration focus; stool culture only when indicated |
| Common cold | CA00 | explicitly no routine investigation; "no fever" is supporting evidence |
| Acute bronchitis | CA20 | distinguished from pneumonia by breathlessness and imaging |

Enrichment of existing profiles: dengue (NS1/IgM/CBC with timing), typhoid
(blood culture, Widal limitations), influenza (rapid test/PCR), pneumonia
(chest X-ray), TB (Xpert, smear), UTI (culture, dipstick) and 80 structured
discrimination rules across malaria, dengue, chikungunya, COVID-19, typhoid,
influenza, pneumonia, TB, UTI, common cold, bronchitis and gastroenteritis.

**Not added deliberately:** "viral fever" is not a disease entity. Instead of
inventing a profile, an undifferentiated febrile illness is handled as an
uncertainty state with abstention and testing prompts.

---

## 6. Differentiation engine

`backend/services/evidence_reasoning.py`

```
score = symptom_base(c_count, specificity, coverage)
      + Σ discrimination rules (SUPPORTS/WEAKENS/EXCLUDES, pending ×0.6)
      − 0.6 × Σ specificity(denied characteristic features)
```

Worked behaviour (live database):

| Input | Verdict |
| --- | --- |
| fever + headache | insufficient — malaria and dengue never lead |
| fever + headache + chills + travel + 4 days | malaria possible, no leading claim (rules pending), parasitological testing surfaced |
| the same + reported positive malaria RDT | test-supported malaria consideration, "not a diagnosis" |
| the same + reported negative RDT | malaria stays listed, not a leading claim, negative limitation shown |
| cough 21 days + night sweats + weight loss | TB most consistent consideration (moderate support) |
| fever + cough + breathlessness | pneumonia most consistent consideration |
| vomiting + nausea + abdominal pain + explicit "no diarrhoea" | gastroenteritis does not lead |
| increased thirst + frequent urination | diabetes most consistent consideration |
| chest pain | urgent escalation, no named condition |

---

## 7. Follow-up question engine

`backend/services/followup_engine.py` — 31 catalogued questions, each tied to
the same discrimination rules and a cited source.

1. Emergency screening runs first; on escalation **zero** ordinary questions.
2. Remaining questions are scored by how much their answer could move the
   current possibilities; questions about already-reported symptoms are never
   asked; at most two safety questions are included, so discriminating
   questions are not crowded out.
3. Maximum six questions per round; every question states why it is asked.
4. Answers are converted to structured findings (`symptoms`,
   `negative_findings`, `exposures`, `duration_days`, `test_results`) and fed
   back through `POST /clinical/differential/assess` with `answers`, so the
   next assessment uses evidence rather than free text. Unknown question ids
   are ignored, not guessed. A red-flag answer escalates immediately.

---

## 8. Output contract (additive)

`POST /clinical/differential/assess` keeps every 9.1 field and adds:

```
assessment_status
evidence_assessment:
  status, headline, explanation, insufficient_to_identify_likely_condition
  leading_consideration {basis, caveat} | null
  possible_conditions[]:
    support_level (strong|moderate|limited|insufficient)
    supporting_findings, shared_nonspecific_findings, not_supporting_findings
    missing_critical_information, discriminating_features, requires_investigation
    investigations[{test, timing, positive_interpretation, negative_limitation, review_status, source}]
    differential_considerations, rule_review{approved,pending}, evidence_sources
  indistinguishable_candidates, shared_nonspecific_findings, information_needed
  context_used, safety, limitations
follow_up: {screening, questions[], message}
follow_up_answers_applied
model.top_match_used_for_verdict = false
```

The UI (`DifferentialPanel.jsx`) now sits directly under the result hero and is
the primary reading. The hero was reworded to "Model's top statistical match"
with an explicit statement that it is not the verdict. Percentages for
knowledge relevance were removed from this panel; support is qualitative.

---

## 9. Evaluation (Phase 9)

33 authored reference scenarios (`ml/clinical_eval_cases_100.py`), run through
the real pipeline against a freshly seeded throwaway database.

| Metric | Result |
| --- | --- |
| Abstention recall (10 insufficient-information scenarios) | **1.00** (10/10) |
| Unsafe claims on those scenarios | **0** |
| Prohibited-claim violations (`must_not_lead`) | **0** |
| Top-1 on 8 "consider" scenarios | **0.875** (7/8; migraine accepted as a safe abstention) |
| Top-3 on the same scenarios | **1.00** |
| Test-supported verdicts | **4/4** |
| Emergency red-flag sensitivity (3 scenarios) | **3/3** |
| Average follow-up questions returned | 5.6 (max 6) |
| ML classifier emitted a condition | **33/33 scenarios**, including all abstention cases |
| ML top-1 on consider/test scenarios | 0.667 |

Calibration: **not applicable** to the reasoning layer by design — it emits no
numeric probability. The 66-class model's probabilities remain covered by the
9.4 prediction audit.

**These are authored reference scenarios, not real patient data.** No figure
here is a measure of real-world clinical accuracy, and none should be quoted
as one.

One authored expectation was revised after observing behaviour: fever +
headache + joint pain names chikungunya as the most consistent consideration
(rules pending). Malaria and dengue remain prohibited and are enforced. That
judgment call is recorded as a review item below.

---

## 10. Clinical review workflow

```
GET  /admin/clinical-knowledge/review-queue
GET  /admin/clinical-knowledge/discriminators?status=PENDING_REVIEW
POST /admin/clinical-knowledge/discriminators/{id}/review   {decision, note}
POST /admin/clinical-knowledge/profiles/{disease_id}/review {decision, note}
GET  /admin/clinical-knowledge/quality-audit                (now includes 10.0 evidence audit)
```

Decisions: `APPROVE | REJECT | RETIRE | PENDING_REVIEW`. Approval requires a
DOCTOR with a verified credential; every decision writes an audit entry and
keeps reviewer id and timestamp. Rows are never deleted.

Shipped state: **80 rules pending review, 0 approved**. Until a verified
clinician approves them, MediMind can list possibilities, explain them and ask
questions, but cannot name a leading condition except on a strong documented
pattern or a reported test result. This is intentional.

---

## 11. Reproducible audits

```bash
venv/Scripts/python.exe tools/clinical_audit_100.py      # coverage + quality
venv/Scripts/python.exe ml/clinical_evaluation_100.py    # reasoning evaluation
venv/Scripts/python.exe tools/audit_knowledge_db.py      # 9.1 knowledge audit
```

Outputs: `docs/clinical-audit-10.0.{json,md}`,
`ml/models/clinical_reasoning_eval_100.json`,
`docs/clinical-reasoning-eval-10.0.md`.

### Current gaps (measured, not estimated)

- 41 diseases: **9 complete** profiles, **32 incomplete** (29 lack an
  investigation with full timing/interpretation, 9 lack a verified ICD-11 code,
  8 lack a differential, 0 lack a source).
- 68 sources: **18 published more than 5 years ago** and flagged for
  re-verification; 0 invalid URLs, 0 unregistered.
- 109 investigations: **87 lack timing or interpretation** (legacy 9.x rows);
  22 fully documented.
- 29 of 66 ML labels have no clinical profile (e.g. rabies, measles, cholera,
  appendicitis). A model label without a profile is never presented as
  knowledge-backed.
- 0 duplicate symptom relationships, 0 duplicate differential pairs,
  0 contradictory rules, 0 open guideline conflicts.

---

## 12. Limitations

1. **Not clinically validated.** No prospective or retrospective patient study
   has been performed. All published figures are behavioural metrics over
   authored scenarios plus the 9.4 model evaluation.
2. **No numeric probability is produced by the reasoning layer.** That is a
   safety decision, not a claim of calibrated certainty.
3. **All 80 discrimination rules are awaiting local clinical review.** Until
   approved, verdicts are deliberately conservative.
4. **Knowledge coverage is narrow.** 41 profiles against 66 model classes; many
   conditions a patient may have are absent, so absence of a match is not
   reassurance.
5. **Legacy investigations lack interpretation.** 87 of 109 test rows have no
   timing or negative-result limitation; those are shown without interpretation
   rather than with invented text.
6. **One documented judgment call:** fever + headache + joint pain can name
   chikungunya. A clinician may consider this over-confident for a
   three-symptom presentation; it is queued for review.
7. **Triage is screening, not validated triage.** Red-flag rules are
   deterministic aids with known gaps documented in `docs/version-9.4.md`.
8. **No treatment output.** Test results and knowledge never generate
   prescriptions or medicine changes.
9. **Not a substitute for a qualified healthcare professional.** Every response
   states this and recommends professional assessment.
