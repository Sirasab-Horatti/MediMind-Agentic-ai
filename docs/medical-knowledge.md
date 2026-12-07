# MediMind 7.0 — Evidence-Grounded Medical Knowledge

> Status: **implemented and tested** — 262/262 tests pass (229 prior + 33 new),
> frontend build green, live-verified in the browser.

## 1. What 7.0 adds

MediMind answers healthcare questions from **five strictly separated layers**:

| Layer | Source | Example |
|---|---|---|
| Patient data | the caller's OWN uploaded reports | "your QTc is 410 ms" |
| AI interpretation | agent/NLP/ML pipelines + cardiac analyzer | "the report documents LVH" |
| Medical evidence | curated guideline sources (`medical_knowledge/`) | "what EF means (AHA/ACC/HFSA)" |
| Doctor review | clinician-authored review notes | review status + notes |
| Conversational AI | AI Gateway (6.5) | general chat |

These are **never mixed silently**: every answer carries a provenance label,
an "Evidence used" block and a "Why am I seeing this?" explanation.

## 2. Controlled knowledge layer (`medical_knowledge/`)

```
sources.py            curated sources + patient-education texts
                      (written FROM the cited documents, stored verbatim)
chunker.py            source content -> retrievable chunks
retriever.py          KnowledgeRetriever: transparent keyword scoring,
                      semantic-ready interface (no heavy infra, §14)
knowledge_service.py  MedicalKnowledgeService + EvidenceFormatter
```

Rules:
* only **registered** sources may be cited — never random web pages;
* education text is served **verbatim** — never generated at answer time;
* a **groundedness guard** refuses to present a topic as an answer when the
  retrieval signal is weak ("I could not find this topic…" instead);
* no diagnoses, no medication start/stop advice (§13, test-enforced).

Seeded sources (10): AHA/ACC/HRS ECG standardization, EHRA QTc, AHA/ACC/HFSA
heart failure, ESC ACS troponin, NHLBI ATP III lipids, ACC/AHA hypertension,
ESC atrial fibrillation, ESC/EACTS valve disease, ADA glucose, AHA axis.

## 3. The unified ask pipeline (typed AND voice, §1/§9)

```
Question (typed text or voice transcript)
  → POST /api/knowledge/ask            (one endpoint for both)
  → multilingual intent understanding  (11 languages, conservative)
  → routing:
      A. report question   → authorized report + evidence combined
      B. term question     → curated evidence (+ own value if owned)
      C. general question  → AI Gateway (primary or local fallback)
  → answer + provenance + sources + relevance + why + disclaimer
  → TTS reads the same text (frontend)
```

Voice questions now receive **identical** gateway/fallback/provenance
behavior to typed questions — the frontend routes both through
`aiAPI.ask` (`/knowledge/ask`).

### Answer contract (every branch)

```json
{
  "intent": "term_explanation | report_question | knowledge | general_chat",
  "answer": "...",
  "report_id": 12,
  "source_label": "Patient Report Analysis",
  "sources": [{"source_key", "source_name", "organization",
               "document_title", "section", "version", "url"}],
  "relevance": 0.95,
  "why": "This answer combines information from your uploaded report with the cited medical reference.",
  "disclaimer": "...",
  "language": "en"
}
```

## 4. Authorization (§10)

* report answers load ONLY from `MedicalReport.user_id == caller.id`;
* a `report_id` belonging to another user is silently ignored (no data);
* doctors asking "my report" get their own account scope — patient reports
  are accessed only through the existing assignment-scoped doctor routes;
* anonymous callers get education answers only (no patient context exists);
* multilingual keyword matching never widens authorization.

## 5. Multilingual answers (§8)

* question intents are detected per language (report words, question words,
  and the 7 most-asked cardiac terms in Kannada/Hindi/Telugu/Tamil/Malayalam
  scripts), with English always active for bilingual users;
* evidence text is English (source language); **values, units and reference
  ranges are inserted verbatim and never translated** (test-enforced);
* the answer is read aloud by the existing 5.0 TTS in the selected locale.

## 6. Frontend components (§11/§12/§20)

* `EvidenceCard` — "Evidence used" + SourceBadges + relevance +
  "Why am I seeing this?" (§11);
* `SourceBadge` — organization + document citation chip;
* `ProvenanceBadge` — AI Assistant / Structured MediMind Assistant /
  Medical Evidence Answer / Cardiac Report Analyzer / Patient Report
  Analysis / ML Assessment / Doctor Review (§12);
* `MedicalKnowledgeCard` — education answer wrapper;
* `/cardiac/knowledge` and `/diabetes/knowledge` (8.5) — education topics
  (§17), fully separated from patient-specific interpretation;
* `/admin/medical-knowledge` — source registry with activate/deactivate
  (§15), admin-only, audited;
* Health Summary (§19) — "Recent Medical Reports" + "Doctor Reviews"
  sections rendered only when real data exists (never fabricated).

## 7. Compare + summary enrichment (§18/§19)

* `GET /medical-reports/{id}/compare` now returns `evidence_links` mapping
  each compared parameter to its authority source — changes are still never
  labeled "improved"/"worsened" on their own;
* `GET /profile/summary/sections` returns recent reports, assessments,
  monitoring, alerts and doctor reviews **from stored rows only**; empty
  sections stay empty.

## 8. Audits (§16)

`knowledge_source_accessed`, `medical_evidence_used`,
`report_question_answered`, `knowledge_source_updated` — metadata only
(counts, parameters, source keys), never question content or report text.

## 9. Fallback behavior (§21/§22)

Report and evidence questions are **deterministic local services** — they
work with the AI breaker OPEN and with no primary provider configured.
General conversation flows through the 6.5 AI Gateway (primary → local
fallback). The provenance label always tells the user which path answered.

## 10. Extensibility (§25)

New specialties activate by adding: a `SpecialtyReportAnalyzer`, threshold
rules with `source_key` attributions, and knowledge-source registrations.
The registry, retriever, provenance system and dashboard are
specialty-agnostic; nothing is faked until a real analyzer exists (Renal,
Liver, CBC, Thyroid, General lab). Diabetes activated in 8.5 with ADA-cited
topics (HbA1c, glucose, urine findings, insulin) and alphanumeric-token
retrieval (`hba1c`); its education lives at `/diabetes/knowledge`.

## 11. Tests (§23)

`tests/test_medical_knowledge.py` (33): retrieval ranking, unknown-topic
honesty, citation metadata, multilingual intents (Kannada/Hindi), unified
endpoint for typed+voice, cross-user report isolation, report_id ownership,
doctor self-scope, no-report honesty, breaker-OPEN evidence answers, audit
actions, forbidden-phrase safety, admin RBAC (patient 403 / anonymous 401 /
admin 200), deactivate→reactivate, source registration, topic catalog,
summary-section real-data contract, compare evidence links.
