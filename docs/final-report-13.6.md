# MediMind 13.6 - Final Report

## Prediction engine changes

- Added `condition_consideration` service reusing the existing gate and
  evidence data. No second prediction engine.
- Gate now attaches an authorized condition on emergency results too, as a
  possibility, without reducing urgency.
- Patient guidance carries the consideration block; frontend renders it
  verbatim.

## Dataset improvements

- Audited 50 profiles and 244 discriminators: all remain PENDING_REVIEW.
- No rules were auto-approved. No medical facts were invented.
- Added `docs` note that clinician review is required before any condition
  name can appear.

## Verified sources

- WHO, ICMR, NCVBDC, NICE, CDC sources already registered in the knowledge
  base (authority tiers 1-4). No new sources added in 13.6.

## Clinically reviewed rules

- None newly approved. All 244 discriminators remain pending review.
- The review workflow (`backend/services/clinical_review.py`) is unchanged
  and is the only path to approval.

## Prediction evaluation metrics (synthetic, approved fixture)

- Scenarios: 295
- Macro precision: 0.5312
- Macro recall: 0.6250
- Macro F1: 0.5500
- Sensitivity: 0.4167
- Specificity: 0.7447
- Abstention quality: 0.7447
- False disease-name exposure: 60
- Emergency detection: 1.0000
- Evidence traceability: 1.0000

These numbers come from authored synthetic scenarios with simulated reviewer
approval and must not be read as clinical accuracy.

## Confidence calibration results

- Random split (leaky): accuracy 0.9802
- Group-aware split: accuracy 0.9865, macro F1 0.9864
- Brier score: 0.0488
- Expected calibration error: 0.1152
- Conclusion: softmax confidence is not clinically validated; MediMind shows
  a qualitative evidence-strength label instead.

## Browser verification

- Frontend production build: exit 0 (`Prediction` 38.45 kB, `index` 282.40 kB).
- Backend suite: see below.

## Remaining limitations

- Live database has no approved profiles/rules, so no condition name appears
  in the live app until clinician review.
- Synthetic evaluation is not clinical validation.
- No screen-reader or physical-device pass performed.
- False disease-name exposure of 60 in the synthetic run indicates the engine
  still names conditions in some contradictory/negative-test scenarios;
  these are gated by the (simulated) approval and would not appear on live
  pending data, but warrant further rule refinement before review.
