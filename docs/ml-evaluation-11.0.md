# MediMind 11.0 — separate ML evaluation

The production artifact is unchanged. Nothing in this report is a
clinical accuracy claim: the dataset is synthetic and contains repeated
symptom templates.

## Dataset audit

| Metric | Value |
| --- | --- |
| raw records | 20000 |
| records after exact dedupe | 18674 |
| disease classes | 66 |
| unique symptom strings | 18603 |
| duplicate symptom strings | 71 |
| symptom strings with multiple labels | 69 |
| missing values | 0 |
| min class samples | 228 |
| max class samples | 324 |
| mean class samples | 282.94 |
| imbalance ratio | 1.421 |
| patient id present | True |
| unique patient ids | 20000 |
| patients with multiple rows | 0 |

> patient_id is unique per row, so no patient-level train/test leakage is possible in this file. Duplicate symptom strings and symptom strings carrying more than one label remain the dominant source of optimistic metrics.

## Splits

- Group-held-out train/test: **14938 / 3736** rows; shared symptom strings: **0**.
- The official random split permits rows with the same symptom string in train and test; Rows whose symptom string also appears in the training partition: 25. Random row splitting permits this.

## Active artifact vs candidate (same group-held-out test set)

| Metric | Active artifact | Candidate |
| --- | --- | --- |
| accuracy | 0.9869 | 0.9826 |
| precision_macro | 0.9878 | 0.9841 |
| recall_macro | 0.9870 | 0.9827 |
| f1_macro | 0.9868 | 0.9826 |
| f1_weighted | 0.9868 | 0.9825 |

- Macro-F1 delta (candidate − active): **-0.0042**
- Promoted: **False**
- Decision: Candidate NOT promoted. The active artifact is unchanged and remains available for rollback by definition. A synthetic dataset with repeated symptom templates cannot establish real-world superiority, and the baseline's group-split score is optimistic because the active model was trained on all rows. Promotion would require de-identified clinical data with a patient-level split and prospective validation.

## Calibration (top-1 confidence)

- Active artifact: Brier **0.0379**, ECE **0.1151**
- Candidate: Brier **0.0410**, ECE **0.1123**

## Most frequent confusions (active artifact)

| True | Predicted | Count |
| --- | --- | --- |
| Urinary Tract Infection | Urinary Infection | 16 |
| Liver Disease | Hepatitis | 6 |
| Peptic Ulcer | Gastritis | 3 |
| Allergic Rhinitis | Common Cold | 2 |
| Gastritis | Peptic Ulcer | 2 |
| Hepatitis | Appendicitis | 2 |
| Liver Disease | Chronic Kidney Disease | 2 |
| Anemia | Hypertension | 1 |
| Appendicitis | Malaria | 1 |
| Chickenpox | Crohn's Disease | 1 |
| Chronic Kidney Disease | Liver Disease | 1 |
| Crohn's Disease | Chickenpox | 1 |
| Eczema | Dermatitis | 1 |
| Hepatitis | Liver Disease | 1 |
| Hypertension | Irritable Bowel Syndrome | 1 |

## Overlapping-disease behaviour (active artifact)

| Pair | Rows | A→B | B→A | Combined accuracy |
| --- | --- | --- | --- | --- |
| Malaria / Dengue | 135 | 0 | 0 | 0.9852 |
| Malaria / Typhoid | 126 | 0 | 0 | 0.9762 |
| Dengue / Typhoid | 127 | 0 | 0 | 0.9921 |
| Common Cold / COVID-19 | 120 | 0 | 0 | 1.0000 |
| Common Cold / Influenza | 115 | 0 | 1 | 0.9826 |
| Bronchitis / Pneumonia | 113 | 0 | 0 | 0.9912 |
| Asthma / Bronchitis | 114 | 0 | 0 | 1.0000 |
| Anxiety Disorder / Depression | 116 | 0 | 0 | 1.0000 |

## Limitations

- Synthetic dataset; no real patient records.
- Repeated symptom templates and 69 symptom strings carrying more than one label remain in the data.
- No prospective or retrospective clinical validation.
- No patient-level identifiers that would allow a patient-level split; the split here is by symptom pattern instead.
- Metrics describe behaviour on this dataset, not clinical accuracy, sensitivity or specificity.

## Reproduction

```bash
venv/Scripts/python.exe ml/evaluate_110.py
```
