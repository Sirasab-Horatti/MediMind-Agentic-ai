# Patient Guidance Evaluation — MediMind 13.4

**This is a software evaluation, not clinical validation.**
Every scenario is authored for engineering purposes; the expected category is a
design assertion, not a medical judgement. The local knowledge base has no
clinically approved rules, so a disease name is never authorized in this run.

- Harness: `tools/evaluate_guidance_134.py`
- Raw output: `docs/patient-guidance-evaluation-13.4.json`
- Engine: `patient-guidance-13.4` / `followup-engine-13.4`
- Run: 2026-12-05 (local SQLite database, real clinical engines)

---

## Method

Each non-emergency scenario runs twice against the real pipeline
(`clinical_intelligence.assess` → `assessment_gate.evaluate(final=True)`):

| Variant | Answers |
|---------|---------|
| `screened` | Every offered question answered; warning-sign questions answered “no”; tests “not done”; a duration question, if asked, answered “3 days” |
| `skipped` | Every question skipped (nothing is denied) |

Two warning-sign distinctions are therefore exercised directly:
`DENIED` (screened) and `NOT_ASSESSED` (skipped). `REPORTED` is exercised by the
emergency scenarios.

Every scenario is checked for:

1. number of questions asked;
2. unnecessary questions (information gain 0, not a safety/duration/progression
   question);
3. completion (a final gate status was reached);
4. appropriate presentation category;
5. emergency detection (exactly the authored emergency scenarios escalate, with
   zero questions);
6. unsupported disease-name exposure in guidance text and patient-facing
   question text (names the patient did not supply);
7. patient-friendly language (average sentence ≤ 28 words, no listed jargon);
8. self-care safety (no dose, no medicine name, no antibiotic/prescription);
9. correct uncertainty communication;
10. presence of all six guidance sections;
11. skipped answers never producing a low-concern label.

---

## Results

| Metric | Result |
|--------|--------|
| Scenarios | **118** |
| Passed | **116** |
| Failed | **2** |
| Pass rate | **98.31 %** |
| Questions asked (all scenarios) | 306 |
| Average questions per scenario | **2.59** |
| Maximum questions in one scenario | **4** |
| Unnecessary questions | **0** |
| Unnecessary rate | **0.00 %** |
| Unsupported disease-name exposures | **0** |
| Emergency scenarios detected correctly | **12 / 12** |

Category distribution across both variants:

| Category | Count |
|----------|-------|
| `MILD_LOW_CONCERN` | 34 |
| `MORE_INFORMATION_NEEDED` | 42 |
| `MEDICAL_REVIEW_RECOMMENDED` | 28 |
| `URGENT_MEDICAL_ATTENTION` | 14 |

Warning-screen distribution:

| State | Count |
|-------|-------|
| `DENIED` | 52 |
| `NOT_ASSESSED` | 52 |
| `REPORTED` | 14 |

Notable behaviours confirmed by the run:

- A mild fever + headache + tiredness presentation with a known duration,
  mild severity and all warning questions answered “no” completes as
  `MILD_LOW_CONCERN` with self-care, review prompts and limitations.
- The same presentation with every question skipped is never labelled low
  concern; it becomes `MORE_INFORMATION_NEEDED` with the warning screen
  explicitly `NOT_ASSESSED`.
- Moderate severity, worsening symptoms, symptoms longer than two weeks,
  reported pregnancy, immunosuppression, diabetes with fever, and age extremes
  move the result to `MEDICAL_REVIEW_RECOMMENDED`.
- Emergency presentations (chest pain + breathlessness, sudden severe headache,
  fever + stiff neck, fever + confusion, seizure with loss of consciousness,
  self-harm language, severe breathlessness, chest pain alone, severe abdominal
  pain with vomiting, jaundice + confusion, blood in urine + fever) are detected
  and asked **zero** follow-up questions.
- No scenario produced a disease name the patient had not supplied, and no
  self-care item contained a medicine, dose or prescription.

---

## The two failures

Both failures are the same presentation: **mild fever with vomiting**.

```
fever-vomiting:screened  expected MILD_LOW_CONCERN  actual URGENT_MEDICAL_ATTENTION
fever-vomiting:skipped   expected MILD_LOW_CONCERN  actual URGENT_MEDICAL_ATTENTION
```

Cause: a pre-existing clinical red-flag row (`clinical_red_flags` id 24,
“Hyperthyroidism”) matches `symptom = fever` plus a comma-separated finding
list `agitation, confusion, vomiting, or a very fast heartbeat`. The existing
matcher treats one item from that OR-list as sufficient, so fever + vomiting
fires an emergency.

This is over-triage, not a 13.4 regression. It was deliberately **not** changed:
13.4 must not silently rewrite emergency rules without clinical review.
It is reported here for a reviewer to decide whether the rule should require a
more specific finding (for example agitation/confusion or a very fast heartbeat,
rather than vomiting alone).

---

## Limitations of this evaluation

- Authored scenarios are not real patients, and the expected categories are
  design assertions.
- The local knowledge base has no approved rules, so the `POSSIBLE_CONDITION`
  branch of the gate is not exercised here (it is covered by existing backend
  tests).
- Only 12 emergency patterns are represented; the full curated red-flag
  catalogue is larger.
- Metrics such as “unnecessary question” use a deterministic proxy
  (zero information gain and not safety/progression), not clinician review.
- No clinical validation, sensitivity or specificity is claimed.
