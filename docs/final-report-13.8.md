# MediMind 13.8 — completion report

## 1. Disease knowledge

| Measure | Before | After |
| --- | --- | --- |
| Profiles | 50 | **76** (+26) |
| Symptom relationships | 323 | **521** (+198) |
| Discrimination rules | 245 | **390** (389 pending, 1 retired) |
| Sources | 77 | **104** (+27) |
| Profile sections | 0 | **204** |
| ICD-11 coded profiles | 39 | **52** |

26 new profiles were added across endocrinology, cardiology, respiratory,
infectious disease, gastroenterology, neurology, dermatology, nephrology,
musculoskeletal and general medicine. 24 profiles still have no verified
ICD-11 code; they record that gap instead of guessing. 13 codes were verified
against the WHO ICD-11 MMS/Reference Guide for this release.

Relationship metadata is complete: significance, direction, stage, evidence
quality, review status and a source on every row.

## 2. Approval state (live database)

| Item | Approved | Pending |
| --- | --- | --- |
| Disease profiles | **0** | **76** |
| Discrimination rules | **0** | **389** |

**This is why symptom-only input still does not show a disease name in the live
app.** The gate's reviewed-profile route requires an APPROVED profile and at
least one approved, sourced discriminating rule. The test route can still
authorize a condition from a confirmed report or an abnormal laboratory value.
No profile or rule was auto-approved.

## 3. Patient result page

The main result card now shows:

- `PREDICTED DISEASE` and the condition name,
- `Confidence level` (strong / moderate / limited) with an explicit statement
  that no percentage is shown,
- `Other possible diseases`,
- a short explanation of which findings supported it,
- “What remains uncertain” (missing information, contradictions, alternatives).

Emergency warnings remain a separate alert block. When the gate does not
authorize a name, the card reads “No disease named” and explains why.

## 4. Prediction evaluation

320 synthetic authored scenarios (55 conditions plus the A–F regression cases,
four demographic/duration variants each), run against a throwaway database copy
where a simulated reviewer approved all profiles, relationships and rules. This
is the upper bound of the engine with reviewed knowledge. **It is not clinical
validation.**

| Metric | Result |
| --- | --- |
| Top-1 accuracy | 0.8202 |
| Top-3 candidate recall | 1.0000 |
| Macro precision | 0.7839 |
| Macro recall | 0.8136 |
| Sensitivity | 0.8202 |
| Specificity | 0.6739 |
| Abstention accuracy | 0.6739 |
| False-positive named conditions | 30 |
| False-negative expected conditions | 41 |
| Emergency detection | 0.7778 |
| Evidence traceability | 1.0000 |
| Conditions named | 186 / 320 |

Calibration is reported as ordinal-label reliability only: accuracy when named
was 1.00 for “strong”, 0.94 for “moderate” and 0.33 for “limited”. No numeric
probability is emitted because the model is not calibrated.

### Regression cases

- **A. Fever + headache:** 12/12 abstained; malaria, dengue and chikungunya were
  not named.
- **B. Thirst + urination + HbA1c 8.2 + fasting glucose 168:** Type 2 diabetes
  named, strong evidence, alternatives shown.
- **C. Chest pain + troponin + ECG context:** urgent cardiac assessment with
  ischaemic heart disease named in the engine evaluation; the live browser run
  without troponin showed the emergency warning and no unsupported name.
- **D. Fever + joint pain + mosquito exposure:** all 10 named chikungunya as a
  *possible condition* with exposure support, explicitly not a diagnosis. This
  is counted as a false positive by the strict metric because the tag expected
  no name.
- **E. Fatigue alone:** 12/12 abstained.
- **F. Overlapping chest/breathing/fever:** 10/10 named a supported thoracic
  possibility (pneumothorax) or abstained under the stricter route; counted as
  false positives by the strict metric.

### False positives (30)

- 10 × pneumothorax for chest pain + breathlessness + fever (case F),
- 10 × chikungunya for fever + joint pain + mosquito exposure (case D),
- 10 × acute appendicitis for abdominal pain + nausea in the simulated
  all-approved database.

The appendicitis group is a genuine over-call when every symptom rule is
approved: two approved symptom findings can currently satisfy the rule route.
In the live database the same input abstains because no rule is approved. This
is a review-priority target, not a change to the gate.

### False negatives (41)

Most are symptom-only presentations that the gate correctly refuses to name
without a second evidence category or an approved rule: ischaemic heart disease
and heart failure without troponin/ECG, DVT versus cellulitis on leg redness,
COPD/bronchitis, vitamin D deficiency, scrub typhus, tension-type headache, AKI,
and stroke (transient ischaemic attack was named instead). Two emergency
scenarios (appendicitis, kidney stones) were not flagged by the red-flag rules,
which is why emergency detection is 0.778, not 1.0.

## 5. Real-browser verification

Run against the actual app (`127.0.0.1:5173` with the live backend):

1. **Fever + headache + cough**, age 30, 3–7 days → result card:
   `PREDICTED DISEASE — No disease named`, with the reason. No disease was
   invented.
2. **Increased thirst + frequent urination + fatigue**, age 52, HbA1c 8.2 %,
   fasting glucose 168 mg/dL entered in the history step → result card:
   `PREDICTED DISEASE — Type 2 diabetes mellitus`, `Confidence level: Strong
   supporting evidence`, alternatives (Type 1 diabetes, DKA), a why list and
   “What remains uncertain” all rendered.
3. **Chest pain + shortness of breath**, age 61 → emergency alert shown
   separately (`Urgent medical attention`, call 108) with
   `PREDICTED DISEASE — No disease named`.

The third run shows the honest limitation: without a report or approved
knowledge, an emergency is prioritised over naming a cause.

## 6. Checks

- Backend: `pytest tests -q` → **694 passed** (333.65 s).
- Frontend: `npm run build` → exit 0.
- Evaluation: `python ml/disease_prediction_eval_138.py` → exit 0, JSON at
  `ml/models/disease_prediction_eval_138.json`.

## 7. Remaining limitations

- **Symptom-only prediction is still gated in the live database** by 76 pending
  profiles and 389 pending rules. A clinician must approve them (or at least a
  prioritised subset) before names appear for symptom-only input.
- No clinical validation. The evaluation is synthetic and uses simulated
  approvals.
- 24 profiles lack a verified ICD-11 code.
- Vocabulary gaps: no concepts for neck stiffness, palpitations, positional
  chest pain, or skin warmth, so some classic discriminators cannot be matched
  exactly.
- The model still emits no probability; confidence is qualitative only.
- Emergency detection misses appendicitis and kidney stones because no red-flag
  rule covers them.
