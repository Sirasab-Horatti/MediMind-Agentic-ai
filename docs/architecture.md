# MediMind — Architecture

**MediMind: An Agentic AI-Based Intelligent Healthcare Decision Support System**

## 1. High-level flow

```
USER (Patient / Doctor / Admin)
 ↓
REACT FRONTEND (Vite SPA, React Router, Axios, role-based navigation)
 ↓  /api/*  (dev proxy :5173 → :8000)
FASTAPI BACKEND (routes → Pydantic validation → dependencies)
 ↓
AUTHENTICATION / RBAC  (JWT + DB-truthed role checks + ownership guards)
 ↓
AGENT ORCHESTRATION (agents/graph.py)
 ┌────────────────────────────────────────────────┐
 │ 1. Interaction Agent      intent + clarifying  │
 │ 2. Symptom Analysis Agent NLP extraction       │
 │ 3. Preprocessing Agent    validate + build     │
 │                           model input          │
 │ 4. Diagnosis Agent        trained ML model     │
 │ 5. Recommendation Agent   guidance + red flags │
 └────────────────────────────────────────────────┘
 │
 │   MONITORING EVENTS (patient-entered)
 │        ↓
 │   Monitoring Agent (agents/monitoring_agent.py)
 │        ↓ reference rules + patterns (never diagnoses)
 │   ALERT ENGINE (deduplicated alert creation)
 │
 ↓                       ↓
NLP (nlp/)          ML (ml/ — TF-IDF + classifier artifact + explain.py)
 ↓
DATABASE (SQLAlchemy — see docs/database.md)
 ↓
REPORTS (JSON snapshot + reportlab PDF) · ALERTS · ANALYTICS · AUDIT LOG
```

## 2. Backend layering (4.0)

```
backend/
├── main.py             app factory, routers, global error handlers
├── config.py           environment-driven settings (.env)
├── routes/
│   ├── auth.py         register (role-aware) / login / logout / me / bootstrap-admin
│   ├── symptoms.py     NLP analyze + vocabulary
│   ├── prediction.py   full assessment + history (+ explanation)
│   ├── chat.py         rule-based assistant
│   ├── reports.py      list / detail / generate / advanced PDF
│   ├── profile.py      profile + summary
│   ├── admin.py        overview, users, role mgmt, doctors, assignments, audit-logs
│   ├── doctor.py       workspace: overview, patients, chart, notes, review, reports
│   ├── monitoring.py   monitoring records + Monitoring Agent + alert engine + alerts API
│   ├── feedback.py     submit (user) + review (admin)
│   ├── analytics.py    real per-day time series (admin)
│   ├── models.py       model lab catalog + dataset info + version registry
│   └── timeline.py     personal + doctor-scoped health timeline
├── models/             Pydantic schemas
├── database/           engine, session dependency, ORM tables + safe migrations
└── utils/              security (bcrypt/JWT), authentication (RBAC deps), audit
```

## 3. Agent design

Agents communicate exclusively through a shared mutable state object
(`agents/state.py: AssessmentState`). Each agent:

* reads only the fields it owns as inputs,
* writes its results to well-defined state fields,
* records failures into `state.errors` instead of crashing the workflow.

See `docs/agents.md` for the full contract, including the 6th
(**Monitoring**) agent and the alert engine flow.

## 4. NLP pipeline (`nlp/`)

1. **Normalisation** — lowercase, punctuation removal, whitespace collapse.
2. **Vocabulary** — the 192 symptom phrases are derived from the dataset CSV, never hard-coded.
3. **Alias mapping** — colloquial expressions → dataset terms ("stomach hurts" → `stomach pain`).
4. **Phrase matching** — longest-first whole-word/phrase regex matching (multi-word symptoms).
5. **Negation handling** — a negation cue within 3 tokens before a match cancels it (kept as `negated_symptoms`).
6. **Overlap removal** — shorter phrases contained in longer matches are removed.
7. **Metadata extraction** — duration ("for two days") and severity ("mild"/"severe").

Voice input (Web Speech API) converts speech → text **into the same
editable textarea**, so it flows through this identical pipeline.

**5.0 multilingual bridge (`nlp/language_service.py`):** non-English input
(voice or typed) is first *canonicalized* — per-language offline dictionaries
rewrite native symptom phrases, negation, duration and severity into the exact
English shapes above ("ನನಗೆ ಎರಡು ದಿನಗಳಿಂದ ಜ್ವರ ಇದೆ" → "for 2 days fever"), so
the SAME extractor, agents and ML model serve all 11 supported languages.
See `docs/voice.md`.

MediMind 6.0 adds a specialized **document** pipeline beside them: uploaded
medical reports are extracted (pypdf/text; no OCR in this release),
classified, and passed through an extensible `SpecialtyReportAnalyzer`
registry (`specialty_analyzers/`) into a configurable, source-attributed
rules engine (`medical_rules/`). CARDIAC and DIABETES (8.5) are fully
implemented; findings feed
the timeline, monitoring, alerts and a controlled report-Q&A flow. See
`docs/medical-reports.md`.

## 5. ML pipeline (`ml/`)

* `preprocessing.py` — dataset cleaning, stratified 80/20 split, shared TF-IDF builder.
* `train.py` — trains Decision Tree, Random Forest, Linear SVM, Naive Bayes and
  Logistic Regression on identical splits; selects best by macro-F1; persists the artifact.
* `evaluate.py` — metrics + confusion matrix + per-class report → `evaluation.json`.
* `explain.py` — feature-based contributions (`tfidf × coef`) for the predicted
  class and alternatives; surfaced in the API, results UI and reports.

See `docs/ml.md` for the real measured metrics and versioning policy.

## 5b. AI gateway (6.5)

Assistant features (chat, report Q&A, summary, explanation) are routed through
a single gateway instead of calling providers directly:

```
Chat · Report Q&A · Voice Q&A · Summary · Explanation
                ↓
        AI GATEWAY (backend/services/ai_gateway.py)
   optional Primary provider (env-configured, OpenAI-compatible)
   → bounded retries + backoff → timeout → circuit breaker
                ↓ (always available)
   Deterministic fallback (backend/services/local_assistant.py
   + controlled report_qa + evidence library — same engines as
   the existing /chat/message and prediction pipelines)
```

* No external AI provider is required: the default (`AI_PROVIDER=none`) runs
  the deterministic local engines and everything works.
* Patient-specific report questions always stay on the controlled, authorized
  report-QA path — never sent to an external provider.
* Health: `GET /api/ai/health` (truthful, key-free); admin aggregates:
  `GET /api/admin/ai/health`. Telemetry table: `ai_operation_logs`
  (metadata only — no content).
* Frontend: `AIStatusContext` + `AIStatusBadge` / `AIUnavailableBanner` /
  `AIRetryButton` / `FallbackNotice`; the sidebar shows honest AI status and
  every response is source-labelled. See **docs/ai-reliability.md**.

## 5c. Evidence-grounded knowledge (7.0)

Patient questions (typed or voice) are answered through one controlled
pipeline that keeps data layers strictly separated:

```
Question (typed / voice transcript, 11 languages)
        ↓
POST /api/knowledge/ask   (unified; same path for text and voice)
        ↓
multilingual intent understanding (conservative; English always active)
        ↓
┌──────────────────┼───────────────────────┐
↓                  ↓                       ↓
report question   term/education        general question
(AUTHORIZED       question              (AI Gateway: primary →
own report +      (curated knowledge     local fallback 6.5)
evidence)         sources only)
└──────────────────┼───────────────────────┘
        ↓
answer + provenance label + Evidence used + why + disclaimer
```

* `medical_knowledge/` — curated sources (education text stored verbatim),
  chunker, keyword retriever (semantic-ready), MedicalKnowledgeService.
* Registry table `knowledge_sources` (admin-managed, audited; only ACTIVE
  sources are citable).
* Authorization: report answers load only the caller's own reports;
  doctor access to patient reports stays on the assignment-scoped routes.
* Frontend: EvidenceCard / SourceBadge / ProvenanceBadge,
  `/cardiac/knowledge`, `/diabetes/knowledge` (8.5),
  `/admin/medical-knowledge`.

## 5d. Global clinical knowledge & evidence-grounded decision support (9.0)

A structured knowledge layer sits BESIDE the 7.0 pipeline (the LLM is
never the source of truth; the database is):

```
symptoms (text / voice) + authorized patient/report context
        ↓
POST /clinical/recommendations/assess
        ↓
5.0 NLP canonicalization → disease knowledge retrieval (provenanced)
        ↓
red-flag evaluation (conservative) → differentials → missing info
        ↓
safe recommendations (7 categories, no medication output)
        ↓
evidence chain (tier-ordered sources + conflict disclosure)
        ↓
persisted ClinicalRecommendation + RecommendationEvidence
        ↓
text UI (ProvenanceCards) + voice why-intents (same stored rows)
```

* `backend/database/clinical_seed.py` — 21 tiered sources, 10 diseases
  with ICD-11, provenanced relationships, red flags, context reference
  ranges, one jurisdiction-resolved guideline conflict (idempotent).
* `backend/services/`: `clinical_recommendation_engine` (assess/persist),
  `source_governance` (tiers, freshness, versions, conflicts),
  `population_health` (WHO GHO, offline-safe), `knowledge_ingestion`
  (approval chain NEW→…→ACTIVE), `semantic_retrieval` (hybrid),
  `clinical_evaluation` (per-capability metrics), `multilingual_labels`
  (§33: localized labels, untranslated codes/units).
* `backend/routes/clinical_knowledge.py` — disease/search/assess/review
  APIs + `/admin/clinical-knowledge` center.
* Prediction integration (§24): `/prediction/predict` attaches a read-only
  `disease_knowledge_link` — the ML result is never overridden.
* Frontend: `/admin/clinical-knowledge`, DiseaseKnowledgeCard on the
  prediction results page.

## 6. RBAC enforcement points

```
HTTP request
  → bearer token → get_current_user (DB user; 401 if invalid)
  → require_role / require_admin / require_doctor   (DB-truthed role; 403)
  → get_owned_patient / explicit ownership filters  (403/404 on mismatch)
  → route logic  +  audit.record_audit(...)
```

Frontend route guards (`ProtectedRoute allow=[...]`, role-based `NAV_ITEMS`)
shape the experience only — **the backend is the security boundary**.

## 7. Frontend structure

* `services/api.js` — single Axios instance; JWT injection; error extraction; one API object per domain (auth, symptom, prediction, chat, report, profile, admin, doctor, feedback, analytics, model, timeline, monitoring, alerts).
* `context/AuthContext.jsx` — session state + role helpers (`isAdmin`, `isDoctor`, `isPatient`); refreshes `/auth/me` on mount so role changes propagate.
* `components/AppLayout.jsx` — role-based sidebar (`PATIENT_NAV` / `DOCTOR_NAV` / `ADMIN_NAV`), live AI status, footer, mobile drawer + bottom nav.
* `pages/` — patient: Dashboard, SymptomChecker (+voice/search), Prediction (+explainability +feedback), ChatAssistant, HealthTimeline, Monitoring, Alerts, HealthSummary, Reports, Profile; doctor: DoctorDashboard (list + chart); admin: AdminDashboard, AdminUsers, AdminDoctors, AuditLogs, AdminFeedback, AdminAnalytics, ModelLab; shared: Transparency.

## 8. Safety architecture

* Red-flag symptoms trigger an emergency banner independent of the ML output.
* Every assessment response embeds the disclaimer; the UI repeats it.
* Monitoring values are labelled patient-entered everywhere (no IoT data exists).
* The Monitoring Agent and alert messages direct to professional care and never diagnose.
* Doctor review is stored and displayed separately from AI output; the ML
  prediction is immutable to everyone, including doctors.
* Audit logs capture security-relevant actions without ever storing secrets.
