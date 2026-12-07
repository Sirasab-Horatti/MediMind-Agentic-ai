# MediMind 11.0 — clinical database audit

Read-only counts from the live database. No value is estimated and no
missing field is filled with generated content.

## Coverage

| Metric | Count |
| --- | --- |
| diseases | 50 |
| complete profiles | 39 |
| incomplete profiles | 11 |
| missing source reference | 0 |
| missing diagnostic evidence | 0 |
| missing differential information | 0 |
| missing icd11 | 11 |

## Phase 1 audit findings

| Audit question | Measurement |
| --- | --- |
| Missing disease profiles | 20 ML labels still have no curated profile |
| Missing symptom relationships | 0 profiles have no symptom links |
| Overly broad / duplicate associations | 0 duplicate relationships; rule keys are validated for resolvability |
| Missing characteristic symptoms | 245 discrimination rules across 50 profiles |
| Missing negative findings | 27 rules encode an explicit absence |
| Missing risk factors | 0 profiles have no risk factor |
| Missing test interpretation | 0 investigations lack interpretation |
| Missing differentials | 0 profiles have a relationship gap |
| Outdated guidance | 18 sources are older than 5 years and need re-verification |
| Missing provenance | 0 rules and 0 relationships lack a source |

ML labels still without a clinical profile: Alzheimer's Disease, Bronchitis, Cataract, Cholera, Crohn's Disease, Dermatitis, Eczema, Endometriosis, Fungal Infection, Gallstones, Glaucoma, Liver Disease, Mumps, Obesity, Otitis Media, Ovarian Cyst, PCOS, Pancreatitis, Rabies, Whooping Cough. A model label without a profile is never presented as knowledge-backed.

Checklist: description, icd11_code, source, symptom_links, risk_factors, investigations, differentials.

Completeness is the fraction of the fixed checklist present for each
profile. It is stored on the disease row (`profile_completeness`) and
recomputed from stored rows, never estimated.

## Profile completeness

| Disease | Completeness | Missing | Profile review |
| --- | --- | --- | --- |
| Benign paroxysmal positional vertigo | 86% | icd11_code | PENDING_REVIEW |
| Cirrhosis | 86% | icd11_code | PENDING_REVIEW |
| Conjunctivitis | 86% | icd11_code | PENDING_REVIEW |
| Generalised anxiety disorder | 86% | icd11_code | PENDING_REVIEW |
| Insomnia disorder | 86% | icd11_code | PENDING_REVIEW |
| Irritable bowel syndrome | 86% | icd11_code | PENDING_REVIEW |
| Kidney stones | 86% | icd11_code | PENDING_REVIEW |
| Osteoarthritis | 86% | icd11_code | PENDING_REVIEW |
| Peptic ulcer disease | 86% | icd11_code | PENDING_REVIEW |
| Urinary tract infection | 86% | icd11_code | PENDING_REVIEW |
| Vitamin B12 deficiency anaemia | 86% | icd11_code | PENDING_REVIEW |
| Acne vulgaris | 100% | — | PENDING_REVIEW |
| Acute appendicitis | 100% | — | PENDING_REVIEW |
| Acute bronchitis | 100% | — | PENDING_REVIEW |
| Acute gastroenteritis | 100% | — | PENDING_REVIEW |
| Acute sinusitis | 100% | — | PENDING_REVIEW |
| Acute tonsillitis | 100% | — | PENDING_REVIEW |
| Allergic rhinitis | 100% | — | PENDING_REVIEW |
| Asthma | 100% | — | PENDING_REVIEW |
| COVID-19 | 100% | — | PENDING_REVIEW |
| Chickenpox | 100% | — | PENDING_REVIEW |
| Chikungunya | 100% | — | PENDING_REVIEW |
| Chronic kidney disease | 100% | — | PENDING_REVIEW |
| Chronic obstructive pulmonary disease | 100% | — | PENDING_REVIEW |
| Common cold | 100% | — | PENDING_REVIEW |
| Dengue | 100% | — | PENDING_REVIEW |
| Depressive disorder | 100% | — | PENDING_REVIEW |
| Epilepsy | 100% | — | PENDING_REVIEW |
| Essential hypertension | 100% | — | PENDING_REVIEW |
| Gastritis | 100% | — | PENDING_REVIEW |
| Gastro-oesophageal reflux disease | 100% | — | PENDING_REVIEW |
| Heart failure | 100% | — | PENDING_REVIEW |
| Hyperthyroidism | 100% | — | PENDING_REVIEW |
| Hypothyroidism | 100% | — | PENDING_REVIEW |
| Influenza | 100% | — | PENDING_REVIEW |
| Iron deficiency anaemia | 100% | — | PENDING_REVIEW |
| Ischaemic heart disease | 100% | — | PENDING_REVIEW |
| Malaria | 100% | — | PENDING_REVIEW |
| Measles | 100% | — | PENDING_REVIEW |
| Migraine | 100% | — | PENDING_REVIEW |
| Osteoporosis | 100% | — | PENDING_REVIEW |
| Parkinson's disease | 100% | — | PENDING_REVIEW |
| Pneumonia | 100% | — | PENDING_REVIEW |
| Psoriasis | 100% | — | PENDING_REVIEW |
| Pulmonary tuberculosis | 100% | — | PENDING_REVIEW |
| Scabies | 100% | — | PENDING_REVIEW |
| Stroke | 100% | — | PENDING_REVIEW |
| Type 2 diabetes mellitus | 100% | — | PENDING_REVIEW |
| Typhoid fever | 100% | — | PENDING_REVIEW |
| Viral hepatitis | 100% | — | PENDING_REVIEW |

## Evidence quality

| Metric | Count |
| --- | --- |
| sources | 77 |
| outdated sources | 18 |
| sources without url | 0 |
| invalid urls | 0 |
| rules | 245 |
| rules pending review | 244 |
| rules approved | 0 |
| rules without source | 0 |
| contradictory rules | 0 |
| tests | 119 |
| tests missing interpretation | 0 |
| duplicate symptom relationships | 0 |
| duplicate differential pairs | 0 |
| diseases without rules | 0 |
| open guideline conflicts | 0 |
| unresolvable rule keys | 0 |
| unsourced relationships | 0 |
| unsourced tests | 0 |
| profiles with relationship gaps | 0 |
| duplicate relationships v11 | 0 |

### Relationship integrity

| Check | Count |
| --- | --- |
| duplicate relationships | 0 |
| contradictory rules | 0 |
| unresolvable rule keys | 0 |
| unsourced relationships | 0 |
| unsourced rules | 0 |
| unsourced tests | 0 |

### Findings

- **MEDIUM · outdated_source** — A source was published more than 5 years ago and needs re-verification. (18)
- **LOW · rule_review** — Evidence rules are awaiting local clinical review and cannot support a leading consideration. (50)

## ML label coverage

- ML classes: **66**
- Labels resolving to a clinical profile: **46**
- Labels without a profile: **20**

| ML label without a clinical profile |
| --- |
| Alzheimer's Disease |
| Bronchitis |
| Cataract |
| Cholera |
| Crohn's Disease |
| Dermatitis |
| Eczema |
| Endometriosis |
| Fungal Infection |
| Gallstones |
| Glaucoma |
| Liver Disease |
| Mumps |
| Obesity |
| Otitis Media |
| Ovarian Cyst |
| PCOS |
| Pancreatitis |
| Rabies |
| Whooping Cough |

> Profiles are only as complete as their cited sources allow. Gaps are reported and never filled with generated content.
