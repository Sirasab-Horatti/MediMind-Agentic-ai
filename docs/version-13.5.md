# MediMind 13.5 — Visual Assessment Result

**Status:** implemented, tested, uncommitted.
**Base:** 13.4 patient guidance and the assessment gate (unchanged).

## Goal

Replace the text-heavy results page with a patient-friendly, visual dashboard that
still says exactly what the clinical pipeline authorised — no more, no less.

Nothing in the assessment pipeline, the clinical gate, the emergency screening, the
doctor-review flow, the audit trail or the medicine-approval rules was rebuilt or
relaxed. 13.5 is a presentation layer plus a small, additive guidance contract.

## What changed

### Backend

| File | Change |
| --- | --- |
| `backend/services/patient_guidance.py` | Adds a structured `findings` block and a one-line `next_step_short` to the existing guidance contract. Engine version `patient-guidance-13.5`. |
| `backend/services/assessment_workflow.py` | Attaches a compact `medicine_guidance` block derived from the existing 9.2 safety engine. Emergency results get a `WITHHELD_FOR_EMERGENCY` block without touching the database. |
| `tests/test_visual_assessment_135.py` | New tests for the visual contract, the medicine gate and all four categories. |
| `tests/test_health_guidance.py` | One test now removes the temporary APPROVED medicine it creates, so later assessments are not contaminated by leaked test data. |

`findings` shape:

```json
{
  "reported_symptoms": ["fatigue", "headache", "mild fever"],
  "explicitly_denied": ["difficulty breathing", "worsening symptoms"],
  "not_assessed_warning_signs": ["chest pain", "confusion"],
  "warning_state": "REPORTED | DENIED | NOT_ASSESSED",
  "unknown": ["The exact cause of these symptoms has not been established."],
  "duration_days": 2,
  "severity": "mild",
  "age": 30
}
```

`medicine_guidance` shape (additive to `gate["patient_guidance"]`):

```json
{
  "status": "NO_SUPPORTED_CONDITION | UNDER_CLINICAL_REVIEW | INSUFFICIENT_INFORMATION | WITHHELD_FOR_* | UNAVAILABLE",
  "status_label": "Awaiting clinical review",
  "allowed": false,
  "options": [],
  "general_precautions": ["..."],
  "missing_information": [{"field": "liver_status", "label": "...", "question": "..."}],
  "message": "...",
  "policy_note": "This is medicine information, not a prescription...",
  "not_a_prescription": true
}
```

Rules enforced in the workflow:

* `options` are only ever entries the 9.2 engine returned after approval, contraindication,
  allergy, interaction and age checks. Pending entries are never listed.
* `allowed` is true only when at least one option survived those checks.
* No dose is ever generated; only a verified `dosage` stored on the entry can be shown.
* An emergency assessment gets `WITHHELD_FOR_EMERGENCY` and performs no medicine lookup.
* Any failure in the medicine lookup degrades to `UNAVAILABLE`; it never breaks the result.

### Frontend

| File | Change |
| --- | --- |
| `frontend/src/components/AssessmentResult.jsx` | New dashboard component. |
| `frontend/src/pages/Prediction.jsx` | Renders the dashboard when `gate.patient_guidance` is present; legacy blocks stay for stored 13.4 results. |
| `frontend/src/index.css` | `mm-*` styles: hero, ring, cards, chips, sections, medicine block, details, responsive breakpoints. |

Layout, in order:

1. Status hero: circular ring, icon and a short headline. No number, no percentage.
2. Six summary cards: assessment status, reported symptoms, duration, warning-sign
   screening, important finding, recommended next step.
3. **What we found**: reported chips, "reported as not present" chips, "not assessed
   (treated as unknown)" chips, and the condition card — or "cause not established".
4. **What this means**: 2–4 sentences from the backend.
5. **What you should do now**: numbered actions with a reason for each. Emergency
   results show emergency actions instead of a self-care list.
6. **When to seek medical help**: escalation advice plus the urgent-sign list, in a
   red panel when reported/urgent and a muted panel otherwise.
7. **Medicine & care guidance**: options, missing information, general precautions,
   policy note — or the reason nothing is shown.
8. **View detailed assessment** (`<details>`): reasoning, evidence, limitations.

## Category colours

| Category | Meaning | Accent |
| --- | --- | --- |
| Mild — low concern | symptoms appear mild, warning signs denied | green `#12b76a` |
| More information needed | assessment incomplete (e.g. warning screen not assessed) | blue `#2f74e5` |
| Medical review recommended | a professional should review | amber `#f79009` |
| Urgent medical attention | emergency screening triggered | red `#f04438` |

Colour communicates the **status of the assessment**, never the probability of a
disease. A result is never green when the warning screen was not adequately assessed:
the backend downgrades it to *More information needed*.

## Compatibility

* Results stored before 13.5 have no `patient_guidance.findings`; `Prediction.jsx`
  keeps the previous blocks for those.
* The gate version (`assessment-gate-13.4`), RBAC, audit events, emergency screening,
  follow-up engine, knowledge database and doctor-review restrictions are untouched.

## Verification

See `docs/final-report-13.5.md` for measured results and limitations, and
`docs/visual-assessment-evaluation-13.5.md` for the design evaluation.
