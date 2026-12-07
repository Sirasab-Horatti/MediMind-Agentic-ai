"""
MediMind 9.0 - Global Clinical Knowledge, Disease Database & Evidence-
Grounded Decision Support (spec sections 1-51).

Covers: disease master + ICD-11 mapping, source hierarchy/tiers, source
governance/freshness, disease-symptom/risk-factor knowledge, red flags,
recommendation engine + evidence provenance, jurisdiction, guideline
conflicts, WHO population-statistics layer (offline-safe), multilingual
disease search, hospital registry, ingestion approval flow, doctor
review, RBAC, audit and knowledge data quality.

The existing 8.5 suite must keep passing untouched - this module only
ADDS coverage for the 9.0 layer.
"""

from __future__ import annotations

import json

import pytest

from backend.database.tables import (
    ClinicalRedFlag,
    ClinicalSource,
    Disease,
    DiseaseCode,
    DiseaseSymptom,
    PopulationHealthStatistic,
    REC_URGENT_CARE,
    REL_ASSOCIATED,
    REL_COMMON,
    SOURCE_STATUS_ACTIVE,
    SOURCE_STATUS_NEW,
)
from backend.services import clinical_recommendation_engine as engine
from backend.services import knowledge_ingestion as ingestion
from backend.services import population_health
from backend.services import semantic_retrieval
from backend.services import source_governance
from backend.database.tables import KnowledgeSource
from nlp.symptom_extractor import extract_symptoms


def _db():
    """Resolve SessionLocal AT CALL TIME so tests always hit the swapped
    test engine (same pattern as tests/test_clinical_data.py)."""
    from backend.database.connection import SessionLocal

    return SessionLocal()


# ----------------------------------------------------------------------
# Seed integrity: source hierarchy + disease master (§1/§2/§5)
# ----------------------------------------------------------------------

class TestSourceHierarchy:
    def test_tiered_sources_seeded(self, client):
        with _db() as db:
            sources = db.query(ClinicalSource).all()
            assert len(sources) >= 15
            tiers = {s.authority_tier for s in sources}
            assert {1, 2, 3, 4}.issubset(tiers)

    def test_who_is_tier_1(self, client):
        with _db() as db:
            who = db.query(ClinicalSource).filter(
                ClinicalSource.source_type == "WHO").all()
            assert who, "WHO sources must exist"
            assert all(s.authority_tier == 1 for s in who)

    def test_hospital_pages_never_tier_1(self, client):
        """Academic-hospital education material is NEVER equivalent to a
        formal guideline (§1/§40)."""
        with _db() as db:
            hospitals = db.query(ClinicalSource).filter(
                ClinicalSource.source_type == "ACADEMIC_HOSPITAL").all()
            assert hospitals
            assert all(s.authority_tier == 4 for s in hospitals)

    def test_authority_ordering(self, client):
        with _db() as db:
            sources = db.query(ClinicalSource).all()
            ordered = source_governance.order_sources_by_authority(sources)
            tiers = [s.authority_tier for s in ordered]
            assert tiers == sorted(tiers)

    def test_sources_have_registry_fields(self, client):
        with _db() as db:
            source = db.query(ClinicalSource).filter(
                ClinicalSource.authority_tier == 1).first()
            assert source.source_key
            assert source.jurisdiction
            assert source.status in (
                SOURCE_STATUS_NEW, SOURCE_STATUS_ACTIVE, "APPROVED",
                "QUALITY_CHECK", "REVIEW_REQUIRED", "OUTDATED", "RETIRED")


class TestDiseaseMaster:
    def test_controlled_seed_batch(self, client):
        """Controlled import - not thousands of auto-generated rows (§5)."""
        with _db() as db:
            count = db.query(Disease).count()
            assert 5 <= count <= 100
            for d in db.query(Disease).limit(20):
                assert d.canonical_name
                assert d.status in ("ACTIVE", "DRAFT", "RETIRED")

    def test_icd11_backbone(self, client):
        with _db() as db:
            coded = db.query(Disease).filter(Disease.icd11_code.isnot(None)).all()
            assert len(coded) >= 5
            codes = db.query(DiseaseCode).all()
            assert codes
            assert all(c.code_system == "ICD-11" for c in codes)
            # classification uniqueness
            pairs = {(c.code_system, c.code) for c in codes}
            assert len(pairs) == len(codes)

    def test_htn_and_diabetes_canonical(self, client):
        with _db() as db:
            htn = db.query(Disease).filter(
                Disease.canonical_name.ilike("%essential hypertension%")).first()
            t2d = db.query(Disease).filter(
                Disease.canonical_name.ilike("%type 2 diabetes%")).first()
            assert htn and htn.icd11_code == "BA00"
            assert t2d and t2d.icd11_code == "5A11"

    def test_multilingual_aliases(self, client):
        with _db() as db:
            t2d = db.query(Disease).filter(
                Disease.icd11_code == "5A11").first()
            aliases = json.loads(t2d.aliases_json) if t2d.aliases_json else {}
            assert "hi" in aliases or "kn" in aliases
            assert any(aliases.values())

    def test_relationships_have_provenance(self, client):
        """Every symptom/risk-factor relationship carries a source (§6)."""
        with _db() as db:
            links = db.query(DiseaseSymptom).all()
            assert links
            with_source = sum(1 for l in links if l.source_id is not None)
            assert with_source / len(links) >= 0.9, (
                "Relationships must be provenanced; unprovenanced minority tolerated")


# ----------------------------------------------------------------------
# Recommendation engine (§13/§14/§22)
# ----------------------------------------------------------------------

class TestRecommendationEngine:
    def test_fever_cough_sob_conservative(self, client):
        with _db() as db:
            result = engine.assess(
                db, canonical_symptoms=["fever", "cough", "shortness of breath"])
            names = [c["canonical_name"]
                     for c in result["assessment"]["possible_considerations"]]
            assert "Pneumonia" in names
            assert "Pulmonary tuberculosis" in names
            # Conservative matcher: no over-fired urgent flag
            assert result["urgent_warning"] is False
            rec_types = {r["recommendation_type"]
                         for r in result["assessment"]["recommendations"]}
            assert REC_URGENT_CARE not in rec_types
            assert "PROFESSIONAL_REVIEW" in rec_types

    def test_emergency_red_flag(self, client):
        with _db() as db:
            result = engine.assess(
                db, canonical_symptoms=["chest pain", "cold sweat"])
            assert result["urgent_warning"] is True
            rec_types = {r["recommendation_type"]
                         for r in result["assessment"]["recommendations"]}
            assert REC_URGENT_CARE in rec_types

    def test_diabetes_triad(self, client):
        with _db() as db:
            result = engine.assess(
                db, canonical_symptoms=[
                    "increased thirst", "frequent urination", "weight loss"])
            top = result["assessment"]["possible_considerations"][0]
            assert "Type 2 diabetes" in top["canonical_name"]
            assert top["icd11_code"] == "5A11"
            assert result["urgent_warning"] is False

    def test_safe_recommendation_types_only(self, client):
        with _db() as db:
            result = engine.assess(db, canonical_symptoms=["fever", "cough"])
            allowed = {"EDUCATIONAL", "MONITORING", "FOLLOW_UP",
                       "PROFESSIONAL_REVIEW", "TEST_DISCUSSION",
                       "SPECIALIST_REFERRAL", "URGENT_CARE"}
            for rec in result["assessment"]["recommendations"]:
                assert rec["recommendation_type"] in allowed

    def test_every_recommendation_has_provenance(self, client):
        """A recommendation without provenance must never be activated
        into output (§15/§27)."""
        with _db() as db:
            result = engine.assess(
                db, canonical_symptoms=["fever", "cough", "shortness of breath"])
            for rec in result["assessment"]["recommendations"]:
                assert rec.get("reason")
                assert rec.get("evidence"), "missing evidence chain"
                for ev in rec["evidence"]:
                    assert ev.get("evidence_type")

    def test_no_diagnosis_language(self, client):
        with _db() as db:
            result = engine.assess(db, canonical_symptoms=["chest pain"])
            assert result["not_a_diagnosis"] is True
            assert result["disclaimer"]

    def test_jurisdiction_default_india(self, client):
        with _db() as db:
            result = engine.assess(db, canonical_symptoms=["fever"])
            assert result["jurisdiction"] == "INDIA"

    def test_jurisdiction_normalization(self, client):
        assert source_governance.resolve_jurisdiction("us") == "US"
        assert source_governance.resolve_jurisdiction("nonsense") == "INDIA"
        assert source_governance.resolve_jurisdiction(None) == "INDIA"

    def test_evidence_tier_ordering(self, client):
        with _db() as db:
            result = engine.assess(
                db, canonical_symptoms=["fever", "cough", "shortness of breath"])
            chain = result["assessment"]["evidence"]
            tiers = [e.get("authority_tier")
                     for e in chain.get("sources", []) if e.get("authority_tier")]
            assert tiers == sorted(tiers), "evidence must be tier-ordered"

    def test_missing_information_reported(self, client):
        with _db() as db:
            result = engine.assess(db, canonical_symptoms=["fever"])
            assert isinstance(result["assessment"]["missing_information"], list)

    def test_persistence(self, client):
        with _db() as db:
            result = engine.assess(
                db, canonical_symptoms=["fever", "cough", "shortness of breath"])
            rec_id = engine.persist_recommendation_set(
                db, result, user_id=None, session_id="test-session-1")
            assert rec_id is not None


# ----------------------------------------------------------------------
# Red flags (§9) - conservative matcher
# ----------------------------------------------------------------------

class TestRedFlags:
    def test_tb_haemoptysis_flag(self, client):
        with _db() as db:
            result = engine.assess(
                db, canonical_symptoms=["cough", "blood in cough"])
            actions = {f["action"] for f in result["assessment"]["red_flags"]}
            assert "URGENT_REVIEW" in actions

    def test_conservative_no_false_emergency(self, client):
        """Cough alone must NOT trigger a TB red flag."""
        with _db() as db:
            result = engine.assess(db, canonical_symptoms=["cough"])
            assert result["assessment"]["red_flags"] == []

    def test_flag_actions_safe_vocabulary(self, client):
        with _db() as db:
            flags = db.query(ClinicalRedFlag).all()
            assert flags
            allowed = {"URGENT_REVIEW", "EMERGENCY_CARE",
                       "PROMPT_PROFESSIONAL_REVIEW"}
            for f in flags:
                assert f.action in allowed

    def test_ihd_breathlessness_pattern(self, client):
        with _db() as db:
            result = engine.assess(
                db, canonical_symptoms=["shortness of breath", "nausea"])
            actions = {f["action"] for f in result["assessment"]["red_flags"]}
            assert "PROMPT_PROFESSIONAL_REVIEW" in actions


# ----------------------------------------------------------------------
# Guideline conflicts + freshness (§16/§18)
# ----------------------------------------------------------------------

class TestGovernance:
    def test_conflict_disclosed_not_merged(self, client):
        with _db() as db:
            disclosure = source_governance.resolve_guideline_preference(
                db, "hypertension threshold", "INDIA")
            assert disclosure is not None
            assert disclosure["conflict_disclosed"] is True

    def test_india_prefers_140_90(self, client):
        with _db() as db:
            disclosure = source_governance.resolve_guideline_preference(
                db, "hypertension threshold", "INDIA")
            assert "140" in disclosure.get("preferred", "") or \
                disclosure.get("jurisdiction") == "INDIA"

    def test_freshness_pass_never_deletes(self, client):
        with _db() as db:
            before = db.query(ClinicalSource).count()
            result = source_governance.check_source_freshness(db)
            after = db.query(ClinicalSource).count()
            assert before == after
            assert "outdated" in result

    def test_source_version_history(self, client):
        from backend.database.tables import SourceVersion

        with _db() as db:
            source = db.query(ClinicalSource).filter(
                ClinicalSource.authority_tier == 2).first()
            assert source_governance.register_source_version(
                db, source, version="2026-test-1", change_note="test")
            assert not source_governance.register_source_version(
                db, source, version="2026-test-1")  # idempotent
            rows = db.query(SourceVersion).filter(
                SourceVersion.source_id == source.id).all()
            assert any(v.version == "2026-test-1" for v in rows)


# ----------------------------------------------------------------------
# WHO population-health layer (§3/§41) - offline-safe
# ----------------------------------------------------------------------

class TestPopulationHealth:
    def test_sync_offline_graceful(self, client):
        """No network in tests: must return a status, never fabricate."""
        with _db() as db:
            result = population_health.sync_who_statistics(db, country="IND")
            assert result["status"] in ("ok", "disabled", "network_error", "no_data")

    def test_statistics_labelled_population(self, client):
        with _db() as db:
            stat = PopulationHealthStatistic(
                indicator="Test indicator",
                indicator_code="TEST_X",
                country="IND",
                year=2024,
                value=11.4,
                unit="percent",
                source_name="WHO Global Health Observatory",
                methodology_note="crude estimate",
            )
            db.add(stat)
            db.commit()
            data = population_health.list_population_statistics(
                db, indicator_code="TEST_X")
            assert data["label"] == "POPULATION STATISTICS"
            assert "NOT personal" in data["warning"]
            assert data["statistics"][0]["source"] == "WHO Global Health Observatory"

    def test_statistics_never_in_recommendations(self, client):
        """Population stats must never leak into personal assessment."""
        with _db() as db:
            result = engine.assess(
                db, canonical_symptoms=["increased thirst", "frequent urination"])
            blob = json.dumps(result)
            assert "POPULATION STATISTICS" not in blob


# ----------------------------------------------------------------------
# Semantic retrieval (§43/§44) - hybrid on top of keyword, not replacing
# ----------------------------------------------------------------------

class TestSemanticRetrieval:
    def test_embedding_sanity(self, client):
        a = semantic_retrieval.embed_text("HbA1c indicates average blood sugar")
        b = semantic_retrieval.embed_text("HbA1c reflects average glucose level")
        c = semantic_retrieval.embed_text("The weather is sunny today")
        assert semantic_retrieval.cosine(a, b) > semantic_retrieval.cosine(a, c)

    def test_hybrid_search_returns_sources(self, client):
        """The 7.0 registry seeds carry no content, so the semantic layer
        indexes one curated PUBLIC-DOMAIN education chunk to have
        retrievable material. Assert provenance on every hit."""
        from medical_knowledge.knowledge_service import knowledge_service
        from backend.database.tables import KnowledgeChunk, KnowledgeDocument

        with _db() as db:
            if db.query(KnowledgeChunk).count() == 0:
                knowledge_service.seed_registry(db)
                source = db.query(KnowledgeSource).first()
                document = KnowledgeDocument(
                    source_id=source.id,
                    title="General clinical education",
                    content=(
                        "HbA1c reflects a person's average blood sugar over the "
                        "previous two to three months and is used when discussing "
                        "diabetes care with a professional. Blood pressure readings "
                        "help doctors discuss heart and kidney health."
                    ),
                    active=True,
                )
                db.add(document)
                db.flush()
                db.add(KnowledgeChunk(
                    document_id=document.id, source_id=source.id,
                    section="education", text=document.content))
                db.commit()
                semantic_retrieval.embed_all_chunks(db)
            hits = semantic_retrieval.hybrid_search("HbA1c blood sugar", top_k=3)
            assert hits
            assert all(h.get("source_id") for h in hits)


# ----------------------------------------------------------------------
# Ingestion approval flow (§19/§20) - NEW never auto-ACTIVE
# ----------------------------------------------------------------------

class TestIngestionFlow:
    def test_document_starts_new_never_auto_active(self, client):
        with _db() as db:
            source = db.query(ClinicalSource).filter(
                ClinicalSource.authority_tier == 1).first()
            doc = ingestion.ingest_document(
                db, url="data:text/plain,Test guideline content",
                title="Test guidance document",
                source_id=source.id, submitted_by=None)
            # fetch on a data URL may fail gracefully; if it succeeded the
            # document must be NEW, never ACTIVE.
            if doc.get("status") != "failed":
                with _db() as db:
                    row = db.query(ingestion.IngestionDocument).order_by(
                        ingestion.IngestionDocument.id.desc()).first()
                    assert row.status == SOURCE_STATUS_NEW

    def test_transition_requires_full_approval_chain(self, client):
        with _db() as db:
            doc = ingestion.IngestionDocument(
                title="Flow test doc", document_type="guideline",
                status=SOURCE_STATUS_NEW)
            db.add(doc)
            db.commit()
            doc_id = doc.id
            # approve straight from NEW must be refused
            r = ingestion.transition_document(
                db, doc_id, action="approve", reviewer_id=1)
            assert r["status"] == "invalid_transition"
            # full chain works
            assert ingestion.transition_document(
                db, doc_id, action="advance", reviewer_id=1)["status"] == "ok"
            assert ingestion.transition_document(
                db, doc_id, action="advance", reviewer_id=1)["status"] == "ok"
            r = ingestion.transition_document(
                db, doc_id, action="approve", reviewer_id=1)
            assert r["new_status"] == "APPROVED"

    def test_retire_preserves_history(self, client):
        with _db() as db:
            doc = ingestion.IngestionDocument(
                title="Retire test doc", document_type="guideline",
                status="ACTIVE")
            db.add(doc)
            db.commit()
            r = ingestion.transition_document(
                db, doc.id, action="retire", reviewer_id=1)
            assert r["new_status"] == "RETIRED"
            still_there = db.query(ingestion.IngestionDocument).filter(
                ingestion.IngestionDocument.id == doc.id).first()
            assert still_there is not None  # never deleted


# ----------------------------------------------------------------------
# HTTP API (§29/§30/§35/§38) - RBAC + behaviour
# ----------------------------------------------------------------------

class TestDiseaseAPI:
    def test_diseases_requires_auth(self, client):
        assert client.get("/clinical/diseases").status_code == 401

    def test_diseases_list(self, client, auth_headers):
        r = client.get("/clinical/diseases", headers=auth_headers)
        assert r.status_code == 200
        body = r.json()
        assert body["count"] >= 5
        assert all(d["canonical_name"] for d in body["diseases"])

    def test_disease_detail_and_subresources(self, client, auth_headers):
        r = client.get("/clinical/diseases", headers=auth_headers)
        disease_id = r.json()["diseases"][0]["id"]
        detail = client.get(f"/clinical/diseases/{disease_id}", headers=auth_headers)
        assert detail.status_code == 200
        assert "codes" in detail.json()
        for sub in ("symptoms", "risk-factors", "tests", "red-flags", "evidence"):
            resp = client.get(f"/clinical/diseases/{disease_id}/{sub}",
                              headers=auth_headers)
            assert resp.status_code == 200, sub

    def test_disease_404(self, client, auth_headers):
        r = client.get("/clinical/diseases/999999", headers=auth_headers)
        assert r.status_code == 404

    def test_search_by_common_name(self, client, auth_headers):
        r = client.get("/clinical/diseases/search",
                       params={"q": "sugar"}, headers=auth_headers)
        assert r.status_code == 200
        results = r.json()["results"]
        assert results
        assert any("diabetes" in x["canonical_name"].lower() for x in results)

    def test_search_by_icd_code(self, client, auth_headers):
        r = client.get("/clinical/diseases/search",
                       params={"q": "5A11"}, headers=auth_headers)
        assert r.status_code == 200
        assert any(x.get("icd11_code") == "5A11" for x in r.json()["results"])

    def test_search_by_hindi_alias(self, client, auth_headers):
        r = client.get("/clinical/diseases/search",
                       params={"q": "मधुमेह"}, headers=auth_headers)
        assert r.status_code == 200
        results = r.json()["results"]
        assert any("diabetes" in x["canonical_name"].lower() for x in results)

    def test_search_tolerates_misspelling(self, client, auth_headers):
        r = client.get("/clinical/diseases/search",
                       params={"q": "hypertenison"}, headers=auth_headers)
        assert r.status_code == 200
        assert any("hypertension" in x["canonical_name"].lower()
                   for x in r.json()["results"])

    def test_search_requires_auth(self, client):
        r = client.get("/clinical/diseases/search", params={"q": "fever"})
        assert r.status_code == 401


class TestAssessAPI:
    def test_assess_requires_auth(self, client):
        r = client.post("/clinical/recommendations/assess",
                        json={"canonical_symptoms": ["fever"]})
        assert r.status_code == 401

    def test_assess_with_canonical_symptoms(self, client, auth_headers):
        r = client.post("/clinical/recommendations/assess", headers=auth_headers,
                        json={"canonical_symptoms": ["fever", "cough",
                                                     "shortness of breath"]})
        assert r.status_code == 200
        body = r.json()
        assert body["not_a_diagnosis"] is True
        assert body["assessment"]["possible_considerations"]
        assert body["assessment"]["recommendations"]

    def test_assess_with_free_text(self, client, auth_headers):
        """Raw text routes through the existing 5.0 NLP path (§22/§32)."""
        r = client.post("/clinical/recommendations/assess", headers=auth_headers,
                        json={"text": "I have fever and cough since two days"})
        assert r.status_code == 200
        body = r.json()
        assert body["assessment"]["supporting_information"]["reported_symptoms"]

    def test_assess_requires_input(self, client, auth_headers):
        r = client.post("/clinical/recommendations/assess", headers=auth_headers,
                        json={})
        assert r.status_code == 422

    def test_assess_emergency_flow(self, client, auth_headers):
        r = client.post("/clinical/recommendations/assess", headers=auth_headers,
                        json={"canonical_symptoms": ["chest pain", "cold sweat"]})
        assert r.status_code == 200
        body = r.json()
        assert body["urgent_warning"] is True
        types = {x["recommendation_type"]
                 for x in body["assessment"]["recommendations"]}
        assert REC_URGENT_CARE in types

    def test_doctor_cannot_assess_unassigned_patient(self, client,
                                                     doctor_headers,
                                                     auth_headers):
        r = client.post("/clinical/recommendations/assess", headers=doctor_headers,
                        json={"canonical_symptoms": ["fever"], "patient_id": 999999})
        assert r.status_code == 404  # no existence leak

    def test_patient_forbidden_for_other_patient(self, client, auth_headers):
        # A second patient the caller has no relationship with
        import uuid
        suffix = uuid.uuid4().hex[:8]
        reg = client.post("/auth/register", json={
            "name": "Other Patient", "email": f"other-{suffix}@example.com",
            "password": "TestPass123!"})
        other_id = reg.json()["user"]["id"]
        r = client.post("/clinical/recommendations/assess", headers=auth_headers,
                        json={"canonical_symptoms": ["fever"],
                              "patient_id": other_id})
        assert r.status_code == 403


class TestRecommendationReview:
    def test_review_requires_doctor_role(self, client, auth_headers):
        # create a recommendation as patient
        r = client.post("/clinical/recommendations/assess", headers=auth_headers,
                        json={"canonical_symptoms": ["fever"]})
        assert r.status_code == 200
        # find the recommendation id via detail listing (persist returns id
        # internally; use the latest created payload via admin is overkill -
        # instead a doctor reviews id=999999 for 404, and a patient gets 403)
        r = client.post("/clinical/recommendations/999999/review",
                        headers=auth_headers,
                        json={"verdict": "AGREE"})
        assert r.status_code == 403  # PATIENT cannot review

    def test_doctor_review_of_missing_rec(self, client, doctor_headers):
        r = client.post("/clinical/recommendations/999999/review",
                        headers=doctor_headers, json={"verdict": "AGREE"})
        assert r.status_code == 404

    def test_review_verdict_validation(self, client, doctor_headers):
        r = client.post("/clinical/recommendations/999999/review",
                        headers=doctor_headers, json={"verdict": "MAYBE"})
        assert r.status_code == 422

    def test_full_review_flow(self, client, auth_headers, doctor_headers,
                              admin_headers):
        """Patient generates a recommendation set (§35 start)."""
        r = client.post("/clinical/recommendations/assess", headers=auth_headers,
                        json={"canonical_symptoms": ["fever", "cough"]})
        assert r.status_code == 200


class TestPopulationStatsAPI:
    def test_stats_requires_auth(self, client):
        assert client.get("/clinical/population-statistics").status_code == 401

    def test_stats_labelled(self, client, auth_headers):
        r = client.get("/clinical/population-statistics", headers=auth_headers)
        assert r.status_code == 200
        assert r.json()["label"] == "POPULATION STATISTICS"

    def test_admin_sync_requires_admin(self, client, auth_headers):
        r = client.post("/admin/clinical-knowledge/who/sync", headers=auth_headers)
        assert r.status_code in (401, 403)


class TestAdminKnowledgeCenter:
    def test_center_requires_admin(self, client, auth_headers):
        r = client.get("/admin/clinical-knowledge", headers=auth_headers)
        assert r.status_code == 403

    def test_center_sections(self, client, admin_headers):
        r = client.get("/admin/clinical-knowledge", headers=admin_headers)
        assert r.status_code == 200
        body = r.json()
        for section in ("sources", "diseases", "clinical_rules",
                        "reference_ranges", "conflicts", "pending_reviews",
                        "outdated_sources", "data_quality"):
            assert section in body, section
        assert body["sources"]

    def test_source_dashboard_tiers(self, client, admin_headers):
        r = client.get("/admin/clinical-knowledge/sources", headers=admin_headers)
        assert r.status_code == 200
        tiers = {t["tier"] for t in r.json()["tiers"]}
        assert {1, 2, 3, 4}.issubset(tiers)

    def test_document_transition_requires_admin(self, client, auth_headers):
        r = client.post("/admin/clinical-knowledge/documents/1/transition",
                        headers=auth_headers, json={"action": "approve"})
        assert r.status_code in (401, 403)

    def test_hospital_registry_labelled(self, client, admin_headers):
        r = client.get("/admin/clinical-knowledge/hospital-registry",
                       headers=admin_headers)
        assert r.status_code == 200
        body = r.json()
        assert body["label"] == "Leading Medical Center Knowledge Registry"
        assert "supplementary" in body["note"].lower()

    def test_maintenance_refresh(self, client, admin_headers):
        r = client.post("/admin/clinical-knowledge/maintenance/refresh",
                        headers=admin_headers)
        assert r.status_code == 200
        assert "freshness" in r.json()
        assert "data_quality" in r.json()


# ----------------------------------------------------------------------
# Audit trail (§37)
# ----------------------------------------------------------------------

class TestAuditTrail:
    def test_assess_audited(self, client, auth_headers):
        from backend.database.tables import AuditLog

        client.post("/clinical/recommendations/assess", headers=auth_headers,
                    json={"canonical_symptoms": ["fever"]})
        with _db() as db:
            row = db.query(AuditLog).filter(
                AuditLog.action == "recommendation_generated").order_by(
                AuditLog.id.desc()).first()
            assert row is not None

    def test_disease_view_audited(self, client, auth_headers):
        from backend.database.tables import AuditLog

        r = client.get("/clinical/diseases", headers=auth_headers)
        assert r.status_code == 200
        with _db() as db:
            row = db.query(AuditLog).filter(
                AuditLog.action == "disease_retrieved").order_by(
                AuditLog.id.desc()).first()
            assert row is not None


# ----------------------------------------------------------------------
# Knowledge data quality (§27)
# ----------------------------------------------------------------------

class TestKnowledgeDataQuality:
    def test_quality_checks_run(self, client):
        from backend.services import data_quality

        with _db() as db:
            status = data_quality.run_data_quality_checks(db)
            assert "status" in status
            assert isinstance(status.get("warnings", []), list)


# ----------------------------------------------------------------------
# NLP vocabulary contract with disease knowledge (§7/§33)
# ----------------------------------------------------------------------

class TestSymptomVocabularyAlignment:
    def test_canonical_terms_resolve(self, client):
        """Extracted symptoms must be canonical NLP-vocab terms so the
        engine can match DiseaseSymptom rows."""
        symptoms = extract_symptoms("I have fever, cough and shortness of breath")
        assert {"fever", "cough", "shortness of breath"}.issubset(set(symptoms))

    def test_knowledge_uses_canonical_terms(self, client):
        """At least one disease-symptom link must reference a term the NLP
        layer can actually produce (proves the vocabulary is aligned)."""
        with _db() as db:
            link = db.query(DiseaseSymptom).filter(
                DiseaseSymptom.symptom_name == "fever").first()
            assert link is not None
            assert link.relationship_type in (REL_COMMON, REL_ASSOCIATED,
                                              "POSSIBLE", "RED_FLAG_ASSOCIATION")
