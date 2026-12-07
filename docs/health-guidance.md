# MediMind 9.2 — Safe Medicine & Healthcare Guidance

An additive layer on the existing MediMind 9.1 assessment. It does **not**
replace the ML prediction, the differential engine, the recommendation
engine or any existing API. Healthcare suggestions are always shown first;
medicine information is limited to five common conditions and appears only
after a doctor/administrator approves an entry.

## Supported conditions

1. Common cold
2. Mild fever *(a symptom requiring cause assessment — not a disease)*
3. Headache
4. Simple sore throat
5. Mild seasonal allergy

Guided by `supported_conditions` + `healthcare_guidance_items`; every advice
item cites a public source.

## Pipeline

```
symptoms -> existing NLP + 9.1 assessment
         -> independent red-flag engine (urgency always wins)
         -> deterministic patient-safety checks
         -> healthcare suggestions (A)
         -> APPROVED medicine information (B), if appropriate
         -> precautions (C) -> consultation guidance (D) -> sources (E)
```

## Safety invariants

* **No LLM generation.** No medicine, dose, advice or safety fact is produced at request time.
* **Five conditions only.** The other 31 curated diseases are not enabled for medicine guidance.
* **Approval gate.** `DRAFT → PENDING_CLINICAL_REVIEW → APPROVED` (or `REJECTED`/`RETIRED`). Only `APPROVED` rows reach patient output.
* **Emergency priority.** Any emergency/urgent red flag sets `WITHHELD_FOR_EMERGENCY`; no medicine info is returned.
* **Missing information is not guessed.** Unknown age/allergies/conditions/medicines/pregnancy/liver/kidney status produces `INSUFFICIENT_INFORMATION` with an explicit list of gaps.
* **Contraindication / interaction checks are deterministic** text matches against explicitly provided information only.
* **Antibiotics and prescription-only medicines** are never suggested (`NOT_SUGGESTED`).
* **No dose or duration is generated.** `dosage_information` is returned only when `dosage_verified`, a dosage source, and a professional approver are all present. Seeded entries contain no dose.
* **Generic names only.** No brand promotion.
* **Audit metadata only** — never symptom text, allergies or current medicines.

## Tables

| Table | Purpose |
| --- | --- |
| `supported_conditions` | The five enabled conditions; optional link to an existing disease record |
| `healthcare_guidance_items` | Sourced non-medicine advice, ordered by category |
| `medicines` | Generic medicine information + approval/dosage provenance |
| `medicine_conditions` | Medicine ↔ supported-condition links |
| `medicine_contraindications` | Structured checks (allergy/condition/pregnancy/breastfeeding/age) |
| `medicine_interactions` | Potential interaction warnings matched against current medicines |
| `medicine_reviews` | Append-only reviewer history (reviewer id, role, statuses, comments, date) |

All tables are new; `Base.metadata.create_all` creates them on startup. No
existing table or column is altered.

## Endpoints

Patient (authenticated):

* `POST /clinical/health-guidance/assess`
* `GET /clinical/health-guidance/conditions`
* `GET /clinical/health-guidance/medicines` (approved only)

Clinical review (doctor or admin):

* `GET /admin/medicines`
* `POST /admin/medicines`
* `PUT /admin/medicines/{id}` (DRAFT/REJECTED only)
* `POST /admin/medicines/{id}/submit-review`
* `POST /admin/medicines/{id}/review` — `APPROVED` / `REJECTED` / `RETIRED`
* `GET /admin/medicines/{id}/history`

## Seeded medicine entries

Both are seeded as `PENDING_CLINICAL_REVIEW` on purpose — seeding never
fabricates a clinician's approval.

| Entry | Generic name | Conditions | Source |
| --- | --- | --- | --- |
| `MED-PARACETAMOL-ORAL` | Paracetamol (acetaminophen) | mild fever, headache, sore throat | NHS paracetamol for adults; NICE BNF |
| `MED-SALINE-NASAL` | Sodium chloride 0.9% nasal drops/spray | common cold, seasonal allergy | NICE CKS common cold |

To activate an entry, sign in as a doctor/admin and approve it through
`POST /admin/medicines/{id}/review`, or use the review queue on the existing
`/admin/clinical-knowledge` page.

## Sources used

NICE CKS (common cold, paracetamol), NHS (common cold, sore throat,
headaches, hay fever, fever in adults, paracetamol for adults/children),
NICE BNF (paracetamol), WHO Model List of Essential Medicines 2023.

## 9.3 additions

**Symptom variants.** `nlp/symptom_normalizer.py` (and the legacy
`ALIAS_MAP`) now map lay phrases onto existing concepts: blocked/stuffy nose →
`nasal congestion`; watery nose → `runny nose`; mild/light cough → `cough`;
high temperature / feeling feverish → `fever`; body pain → `body ache`; heavy
head / pain around the forehead → `headache`; throat pain or irritation →
`sore throat`; painful swallowing → `difficulty swallowing`. No new symptom
concepts are created, and negation is still respected.

**Personalization.** The assess response now carries:

```json
"personalization": {
  "personalized": true,
  "limited": false,
  "information_used": ["age", "duration", "severity", "allergies"],
  "missing_information": [{"field": "weight", "label": "Body weight"}],
  "summary": "...",
  "advice": [{"text": "...", "reason": "duration"}],
  "duration_days": 12
}
```

Only supplied values are used. Duration escalations: cold ≥10 days, fever ≥3
days, sore throat ≥7 days, seasonal allergy ≥14 days. Age-specific notes cover
infants, under-16s, older adults and weights under 50 kg; pregnancy,
breastfeeding, liver and kidney answers add their own notes. When details are
missing, `limited` is true and the response states that personalization is
limited rather than guessing. The patient panel passes the assessment duration
through and renders this block under section A.

**Medicine validation.** `validate_medicine_entry()` performs a deterministic
completeness check (registered source, official URL, evidence date, allergy
warnings, contraindications, interactions, pregnancy/breastfeeding, liver,
kidney, age, dosage gate, reviewer provenance). It is exposed as
`clinical_validation` in `GET /admin/medicines` and in the review UI. It is not
an approval: both seeded entries remain `PENDING_CLINICAL_REVIEW`, contain no
dose, and require a doctor or administrator decision.

**Emergency additions.** New independent rules: unexplained chest pain (urgent),
new confusion (urgent), severe dehydration (emergency), sudden/thunderclap
headache (emergency), fever with confusion (emergency), fever with a stiff neck
(emergency) and crisis breathing language such as “cannot breathe” or blue lips
(emergency). All of them suppress medicine output.

## Tests

`tests/test_health_guidance.py` — 77 tests. The original 25 cover
suggestions-first ordering, fever-as-symptom, approval gating,
allergy/contraindication/interaction detection, missing information, paediatric
and pregnancy handling, emergency suppression, antibiotic exclusion, audit
logging and dosage-withholding. The 9.3 tests add every symptom variant,
personalization (complete, limited, duration, age, pregnancy, liver/kidney),
medicine evidence completeness and the seed's no-auto-approval rule, eight
emergency scenarios, and the admin review workflow (RBAC, history append-only,
reject/retire comments, audit metadata).

Full suite: **522 passed** (470 before 9.3).

## Screenshots

Patient results page — healthcare advice first:

![Healthcare guidance section A](screenshots/health-guidance-panel.png)

Medicine section while entries await clinical review:

![Medicine review gate](screenshots/health-guidance-medicine-gate.png)

9.3 — personalized advice from the supplied duration, with missing details
reported rather than assumed:

![Personalized guidance](screenshots/health-guidance-personalized-93-final.png)

9.3 — admin review queue with evidence completeness, contraindications,
interactions and review history:

![Medicine review queue](screenshots/medicine-review-93.png)
