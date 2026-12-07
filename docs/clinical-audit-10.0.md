# MediMind 10.0 — clinical database audit

Read-only counts from the live database. No value is estimated.

## Coverage

| Metric | Count |
| --- | --- |
| diseases | 41 |
| complete profiles | 9 |
| incomplete profiles | 32 |
| missing source reference | 0 |
| missing diagnostic evidence | 29 |
| missing differential information | 8 |
| missing icd11 | 9 |

Checklist: description, icd11_code, source, symptom_links, risk_factors, investigations, differentials.

### Diseases requiring additional evidence

| Disease | Missing |
| --- | --- |
| Acne vulgaris | investigations |
| Allergic rhinitis | investigations |
| Asthma | investigations, differentials |
| Chronic kidney disease | investigations, differentials |
| Chronic obstructive pulmonary disease | investigations |
| Cirrhosis | icd11_code, investigations |
| Depressive disorder | investigations |
| Epilepsy | investigations |
| Essential hypertension | investigations |
| Gastritis | investigations |
| Gastro-oesophageal reflux disease | investigations |
| Generalised anxiety disorder | icd11_code, investigations |
| Heart failure | investigations, differentials |
| Hyperthyroidism | investigations |
| Hypothyroidism | investigations |
| Iron deficiency anaemia | investigations, differentials |
| Irritable bowel syndrome | icd11_code, investigations |
| Ischaemic heart disease | investigations, differentials |
| Kidney stones | icd11_code, investigations |
| Migraine | investigations, differentials |
| Osteoarthritis | icd11_code, investigations |
| Osteoporosis | investigations |
| Parkinson's disease | investigations |
| Peptic ulcer disease | icd11_code, investigations |
| Pneumonia | differentials |
| Psoriasis | investigations |
| Pulmonary tuberculosis | differentials |
| Stroke | investigations |
| Type 2 diabetes mellitus | investigations |
| Urinary tract infection | icd11_code |
| Viral hepatitis | icd11_code, investigations |
| Vitamin B12 deficiency anaemia | icd11_code, investigations |

## Evidence quality

| Metric | Count |
| --- | --- |
| sources | 68 |
| outdated sources | 18 |
| sources without url | 0 |
| invalid urls | 0 |
| rules | 80 |
| rules pending review | 80 |
| rules approved | 0 |
| rules without source | 0 |
| contradictory rules | 0 |
| tests | 109 |
| tests missing interpretation | 87 |
| duplicate symptom relationships | 0 |
| duplicate differential pairs | 0 |
| diseases without rules | 29 |
| open guideline conflicts | 0 |

### Findings

- **MEDIUM · outdated_source** — A source was published more than 5 years ago and needs re-verification. (18)
- **MEDIUM · test_detail** — An investigation lacks timing, positive interpretation or negative limitation. (87)
- **LOW · rule_review** — Evidence rules are awaiting local clinical review and cannot support a leading consideration. (50)
- **LOW · no_rules** — A disease profile has no discrimination rules, so it can only be matched by symptom overlap. (29)

## ML label coverage

- ML classes: **66**
- Labels resolving to a clinical profile: **37**
- Labels without a profile: **29**

| ML label without a clinical profile |
| --- |
| Alzheimer's Disease |
| Appendicitis |
| Bronchitis |
| Cataract |
| Chickenpox |
| Cholera |
| Conjunctivitis |
| Crohn's Disease |
| Dermatitis |
| Eczema |
| Endometriosis |
| Fungal Infection |
| Gallstones |
| Glaucoma |
| Insomnia |
| Liver Disease |
| Measles |
| Mumps |
| Obesity |
| Otitis Media |
| Ovarian Cyst |
| PCOS |
| Pancreatitis |
| Rabies |
| Scabies |
| Sinusitis |
| Tonsillitis |
| Vertigo |
| Whooping Cough |

> Profiles are only as complete as their cited sources allow. Gaps are reported and never filled with generated content.
