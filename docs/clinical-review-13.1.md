# MediMind 13.1 - Clinical review workflow

MediMind does not diagnose. Its knowledge base contains relationships between
findings and conditions, and every one of them must be reviewed by a qualified
clinician before it can support a patient-facing consideration.

This document describes the review workflow as it exists in 13.1. It does not
claim that any rule has been clinically approved. At the time of writing,
**0 rules and 0 profiles are approved**; 244 rules remain in `PENDING_REVIEW`
and one is `RETIRED`.

## States

| State | Meaning | Counts as evidence? |
| --- | --- | --- |
| `PENDING_REVIEW` | Imported or proposed; not reviewed | No |
| `APPROVED` | Reviewed and approved by a verified clinical reviewer | Yes |
| `NEEDS_REVISION` | Reviewer accepts the topic may matter but the rule as written must be corrected | No |
| `REJECTED` | Reviewer decided the relationship is not supported | No |
| `RETIRED` | Withdrawn from use; kept for history | No |

Rejected, retired and needs-revision rules remain in the database with their
audit history. Nothing is deleted.

## Who can approve

Approval requires **both**:

1. `DOCTOR` role; and
2. an administrator-verified professional credential
   (`clinical_reviewer_verified`).

Administrators can read the workspace and can reject, retire or send a rule
back for revision as a safety action. An administrator can never approve a
rule or a profile. The API enforces this independently of the interface.

## What a reviewer sees

`GET /admin/clinical-knowledge/rules/{id}` returns:

- the condition, its category and ICD-11 code as recorded;
- the finding key and label;
- the direction (`SUPPORTS`, `WEAKENS`, `EXCLUDES`,
  `REQUIRES_INVESTIGATION`), its meaning, weight and rationale;
- the registered source, URL, publication date and URL-validity result;
- supporting condition-level evidence notes and guidelines;
- supporting symptoms, characteristic findings and risk factors;
- stored contradictory findings for the same condition;
- differential considerations with supporting and distinguishing features;
- other conditions affected by the same finding;
- missing information identified by the stored checklist;
- the complete audit history (reviewer, timestamp, previous/new state, note);
- a review priority band and score.

Priority is a documentation statistic used to order the queue. It combines
category, commonly encountered or safety-critical conditions, emergency
warning signs, rule coverage and incompleteness. It is not a clinical
judgement and must not be read as one.

## Decisions

`POST /admin/clinical-knowledge/rules/{id}/review` accepts:

```json
{"decision": "APPROVE | REJECT | RETIRE | NEEDS_REVISION | PENDING_REVIEW",
 "note": "at least 10 characters for any decision that changes state"}
```

Every decision writes an audit entry containing the reviewer, role, credential
verification status, previous and new state, and the note. The note is
required for approval, rejection, retirement and needs-revision.

Approval additionally requires a registered source and a recorded rationale.
A profile cannot be approved unless at least one sourced rule for that
condition is already approved.

### Rejecting a rule that supported an approved profile

If a rule is rejected, retired or sent back for revision while its condition
profile is approved, the profile is automatically moved to
`NEEDS_REVISION`. The profile approval was granted on the basis of that
evidence; it must be re-confirmed when the evidence changes. The response
records `profile_downgraded_to`, and the audit entry records the change.

## Filters and priority

`GET /admin/clinical-knowledge/rules` accepts:

- `status=pending | approved | rejected | retired | needs_revision | all`;
- `q` (condition, finding label, finding key or rationale);
- `disease_id`, `limit`, `offset`.

The list is ordered by pending first, then review priority, then condition.
The reviewer workspace at `/doctor/clinical-review` exposes the same filters
and the full detail view for doctors and administrators.

## Dataset audit

`GET /admin/clinical-knowledge/dataset-audit` and
`venv/Scripts/python.exe tools/clinical_dataset_audit_131.py` produce:

- measured completeness across the fifteen required profile elements;
- missing-element frequency and per-condition gaps;
- review priority for each condition;
- source problems (missing/invalid URL, undated, stale, unverified, unlinked);
- incomplete investigation interpretations;
- duplicate or colliding condition names;
- contradictory rules;
- the prioritized pending-rule queue.

The generated report is `docs/clinical-dataset-audit-13.1.md`. Completeness is
measured, not asserted: in 13.1 the previously stored `1.0` completeness
values were replaced with measured values (average 80%). ICD-11 codes are
reported as recorded but **not independently verified**, because no
verification record exists.

## What this workflow does not do

- It does not automatically approve imported rules.
- It does not treat pending rules as evidence.
- It does not verify that a cited source supports a relationship; that is the
  reviewer's task.
- It does not verify ICD-11 codes.
- It does not constitute clinical validation of MediMind.
