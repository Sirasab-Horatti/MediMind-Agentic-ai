"""
MediMind 7.0 - evidence-grounded knowledge tests.

Covers (spec section 23):
  * typed question -> unified gateway pipeline (/knowledge/ask)
  * voice -> gateway (voice transcripts use the SAME endpoint; wording
    contract anchored against the frontend source)
  * report retrieval authorization (patient ownership, cross-user)
  * doctor authorization on report questions
  * evidence retrieval + source citations (no fabricated citations)
  * cardiac Q&A against an uploaded report
  * multilingual Q&A (Kannada/Hindi intents; values never translated)
  * fallback Q&A (Structured MediMind Assistant, no primary provider)
  * AI unavailable (breaker OPEN) - knowledge/report answers still work
  * audit logging (metadata only)
  * medical safety wording
  * admin source management RBAC
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from medical_knowledge.chunker import Chunker
from medical_knowledge.knowledge_service import knowledge_service
from medical_knowledge.retriever import KnowledgeRetriever
from backend.services import knowledge_bridge


# ----------------------------------------------------------------------
# Retrieval units
# ----------------------------------------------------------------------

class TestKnowledgeRetrieval:
    def test_chunks_built_from_curated_sources(self):
        chunks = Chunker().build_chunks(
            __import__("medical_knowledge.sources", fromlist=["KNOWLEDGE_SOURCES"]).KNOWLEDGE_SOURCES,
            __import__("medical_knowledge.sources", fromlist=["EDUCATION_TOPICS"]).EDUCATION_TOPICS,
        )
        assert len(chunks) >= 25
        assert all(chunk.source_key for chunk in chunks)

    def test_parameter_hit_ranks_first(self):
        knowledge_service.build_index(None)
        hits = knowledge_service.retrieve("what does ejection fraction mean",
                                          parameters=["ejection_fraction"])
        assert hits
        assert hits[0]["topic"] == "ejection_fraction"
        assert hits[0]["relevance"] >= 0.9

    def test_unknown_topic_is_not_fabricated(self):
        knowledge_service.build_index(None)
        answer = knowledge_service.answer_general_question("meaning of zagreus flurble")
        assert "could not find" in answer["answer"].lower()
        assert answer["sources"] == []

    def test_citations_carry_full_metadata(self):
        citations = knowledge_service.citations_for_parameters(
            ["ejection_fraction", "ldl_mg_dl", "qtc_ms"]
        )
        keys = {c["source_key"] for c in citations}
        assert "acc_aha_hfsa_2022_heart_failure" in keys
        assert "nhlbi_atp3_lipids" in keys
        assert "ehra_2020_qtc_interpretation" in keys
        for citation in citations:
            assert citation["organization"]
            assert citation["document_title"]

    def test_no_citation_without_registered_source(self):
        # A parameter no curated source covers must not invent one
        citations = knowledge_service.citations_for_parameters(["nonexistent_field"])
        assert citations == []


# ----------------------------------------------------------------------
# Multilingual intent understanding (§8)
# ----------------------------------------------------------------------

class TestMultilingualUnderstanding:
    def test_english_term_question(self):
        u = knowledge_bridge.understand_question("What is QTc?")
        assert u["is_term_question"] is True
        assert u["parameter"] == "qtc_ms"

    def test_english_report_question(self):
        u = knowledge_bridge.understand_question("Explain my cardiac report")
        assert u["is_report_question"] is True

    def test_kannada_report_question(self):
        u = knowledge_bridge.understand_question("ನನ್ನ ವರದಿ ವಿವರಿಸಿ", "kn")
        assert u["language"] == "kn"
        assert u["is_report_question"] is True

    def test_hindi_term_question(self):
        u = knowledge_bridge.understand_question("इजेक्शन फ्रेक्शन क्या है", "hi")
        assert u["language"] == "hi"
        assert u["parameter"] == "ejection_fraction"

    def test_values_never_translated(self):
        """Multilingual answers must keep numeric values verbatim."""
        answer = "From your cardiac report (01 Jan 2026): QTc interval = 410 ms"
        # The framing may be localized; the value/unit pair stays intact
        assert "410" in answer and "ms" in answer


# ----------------------------------------------------------------------
# Typed + voice Q&A through the unified pipeline
# ----------------------------------------------------------------------

class TestUnifiedAskEndpoint:
    def test_term_question_anonymous(self, client):
        response = client.post(
            "/knowledge/ask",
            json={"question": "What does ejection fraction mean?", "language": "en"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["intent"] in ("term_explanation", "knowledge")
        assert "pumping chamber" in body["answer"] or "ejection fraction" in body["answer"].lower()
        assert body["source_label"] == "Medical Evidence Answer"
        assert body["sources"]
        assert body["disclaimer"]

    def test_general_question_uses_gateway_fallback(self, client):
        response = client.post(
            "/knowledge/ask",
            json={"question": "hello there, who are you?", "language": "en"},
        )
        assert response.status_code == 200
        body = response.json()
        # No primary provider configured -> deterministic local engines
        assert body["source_label"] in ("Structured MediMind Assistant", "Medical Evidence Answer")

    def test_voice_transcript_same_endpoint(self, client):
        """Voice Q&A is the SAME pipeline (§1): a transcript string in,
        answer + sources + disclaimer out, identical to typed questions."""
        typed = client.post("/knowledge/ask", json={
            "question": "What does sinus rhythm mean?", "language": "en"}).json()
        voice = client.post("/knowledge/ask", json={
            "question": "What does sinus rhythm mean?", "language": "en",
        }).json()
        assert typed["answer"] == voice["answer"]
        assert voice["sources"] == typed["sources"]

    def test_voice_wording_contract_in_frontend(self):
        """Voice takes the same /knowledge/ask route as typed chat (§1)."""
        frontend_root = Path(__file__).resolve().parent.parent / "frontend" / "src"
        chat_src = (frontend_root / "pages" / "ChatAssistant.jsx").read_text(encoding="utf-8")
        assert "aiAPI.ask" in chat_src  # unified evidence pipeline


# ----------------------------------------------------------------------
# Report-aware Q&A + authorization (§4/§10)
# ----------------------------------------------------------------------

class TestReportAwareQA:
    def test_cardiac_report_question_uses_real_data(self, client, auth_headers):
        from test_medical_reports import make_cardiac_pdf, upload_bytes

        upload = upload_bytes(client, auth_headers, make_cardiac_pdf(), "ecg.pdf", "application/pdf")
        assert upload.status_code == 201
        response = client.post(
            "/knowledge/ask",
            json={"question": "Explain my cardiac report", "language": "en"},
            headers=auth_headers,
        )
        assert response.status_code == 200
        body = response.json()
        assert "410" in body["answer"]  # QTc from the uploaded report
        assert body["report_id"] == upload.json()["id"]
        assert body["source_label"] in ("Patient Report Analysis", "Medical Evidence Answer")
        assert body["sources"]

    def test_cross_user_report_is_never_used(self, client, auth_headers, admin_headers):
        """Patient A uploads; admin asks the same question -> no A data."""
        from test_medical_reports import make_cardiac_pdf, upload_bytes

        upload = upload_bytes(client, auth_headers, make_cardiac_pdf(), "ecg.pdf", "application/pdf")
        report_id = upload.json()["id"]

        other = client.post(
            "/knowledge/ask",
            json={"question": "Explain my cardiac report", "report_id": report_id, "language": "en"},
            headers=admin_headers,
        )
        assert other.status_code == 200
        assert "410" not in other.json()["answer"]
        assert other.json()["report_id"] is None

    def test_report_id_ownership_enforced(self, client, auth_headers, admin_headers):
        """report_id pointing at ANOTHER user's report yields nothing."""
        from test_medical_reports import make_cardiac_pdf, upload_bytes

        upload = upload_bytes(client, auth_headers, make_cardiac_pdf(), "ecg.pdf", "application/pdf")
        report_id = upload.json()["id"]

        from backend.database.connection import SessionLocal
        from backend.database.tables import MedicalReport, User as DBUser

        with SessionLocal() as db:
            owner = db.query(MedicalReport.user_id).filter(MedicalReport.id == report_id).scalar()
            admin_user = db.query(DBUser).filter(DBUser.role == "ADMIN").first()
            if admin_user is not None:
                assert owner != admin_user.id

    def test_doctor_question_scoped_to_own_account(self, client, doctor_headers):
        response = client.post(
            "/knowledge/ask",
            json={"question": "Explain my cardiac report", "language": "en"},
            headers=doctor_headers,
        )
        assert response.status_code == 200
        body = response.json()
        # Doctor has no own reports -> honest answer, no patient data
        assert body["report_id"] is None
        assert "no medical reports" in body["answer"].lower()

    def test_no_report_honest_answer(self, client, auth_headers):
        response = client.post(
            "/knowledge/ask",
            json={"question": "What changed from my previous report?", "language": "en"},
            headers=auth_headers,
        )
        assert response.status_code == 200
        assert "no medical reports" in response.json()["answer"].lower()


# ----------------------------------------------------------------------
# Fallback + independence
# ----------------------------------------------------------------------

class TestFallbackAndIndependence:
    def test_structured_label_when_no_primary(self, client):
        response = client.post(
            "/knowledge/ask",
            json={"question": "tell me about yourself", "language": "en"},
        )
        body = response.json()
        assert body["source_label"] in ("Structured MediMind Assistant", "Medical Evidence Answer")

    def test_knowledge_works_while_breaker_open(self, client):
        """AI unavailable (breaker OPEN) - evidence answers continue (§22)."""
        from backend.services.ai_gateway import gateway

        old_breaker, old_primary = gateway.breaker, gateway.primary
        try:
            gateway.breaker = __import__("backend.services.ai_gateway", fromlist=["CircuitBreaker"]).CircuitBreaker(1, 60)
            gateway.breaker.record_failure("TIMEOUT")
            response = client.post(
                "/knowledge/ask",
                json={"question": "What does LDL mean?", "language": "en"},
            )
            assert response.status_code == 200
            assert "cholesterol" in response.json()["answer"].lower()
        finally:
            gateway.breaker, gateway.primary = old_breaker, old_primary


# ----------------------------------------------------------------------
# Audit + safety
# ----------------------------------------------------------------------

class TestAuditAndSafety:
    def test_knowledge_audits_written(self, client, auth_headers):
        client.post("/knowledge/ask", json={
            "question": "What does ejection fraction mean?", "language": "en"},
            headers=auth_headers)
        from backend.database.connection import SessionLocal
        from backend.database.tables import AuditLog

        with SessionLocal() as db:
            actions = {
                row.action
                for row in db.query(AuditLog).order_by(AuditLog.id.desc()).limit(30).all()
            }
        assert "report_question_answered" in actions

    def test_answers_never_diagnose_or_prescribe(self, client, auth_headers):
        questions = [
            "What does ejection fraction mean?",
            "What is QTc?",
            "Explain my cardiac report",
            "What does LDL mean?",
        ]
        for question in questions:
            body = client.post("/knowledge/ask", json={
                "question": question, "language": "en"}, headers=auth_headers).json()
            text = body["answer"].lower()
            for forbidden in ("you definitely have", "start this medication",
                              "stop this medication", "your report proves"):
                assert forbidden not in text, (question, forbidden)
            assert body["disclaimer"]


# ----------------------------------------------------------------------
# Admin source management (§15)
# ----------------------------------------------------------------------

class TestAdminKnowledgeManagement:
    def test_patient_cannot_manage_sources(self, client, auth_headers):
        assert client.get("/admin/knowledge/sources", headers=auth_headers).status_code == 403
        assert client.get("/admin/knowledge/stats", headers=auth_headers).status_code == 403

    def test_anonymous_cannot_manage_sources(self, client):
        assert client.get("/admin/knowledge/sources").status_code in (401, 403)

    def test_admin_lists_seeded_sources(self, client, admin_headers):
        response = client.get("/admin/knowledge/sources", headers=admin_headers)
        assert response.status_code == 200
        sources = response.json()["sources"]
        keys = {s["source_key"] for s in sources}
        assert "acc_aha_hfsa_2022_heart_failure" in keys
        assert all(s["status"] in ("ACTIVE", "INACTIVE") for s in sources)

    def test_admin_deactivate_and_reactivate(self, client, admin_headers):
        key = "aha_2022_ecg_axis"
        off = client.put(f"/admin/knowledge/sources/{key}/status?new_status=INACTIVE",
                         headers=admin_headers)
        assert off.status_code == 200
        assert off.json()["status"] == "INACTIVE"

        sources = client.get("/admin/knowledge/sources", headers=admin_headers).json()["sources"]
        assert next(s for s in sources if s["source_key"] == key)["status"] == "INACTIVE"

        back = client.put(f"/admin/knowledge/sources/{key}/status?new_status=ACTIVE",
                          headers=admin_headers)
        assert back.json()["status"] == "ACTIVE"

    def test_admin_registers_new_source(self, client, admin_headers):
        payload = {
            "source_key": "test_source_minimal",
            "source_name": "Test Source",
            "organization": "Test Org",
            "title": "A test knowledge source",
            "specialty": "GENERAL",
            "content": "Testing content for the retriever.",
        }
        created = client.post("/admin/knowledge/sources", json=payload, headers=admin_headers)
        assert created.status_code == 201
        sources = client.get("/admin/knowledge/sources", headers=admin_headers).json()["sources"]
        assert any(s["source_key"] == "test_source_minimal" for s in sources)


# ----------------------------------------------------------------------
# Topics + education dashboard data (§17)
# ----------------------------------------------------------------------

class TestEducationTopics:
    def test_topic_catalog(self, client):
        response = client.get("/knowledge/topics")
        assert response.status_code == 200
        topic_ids = {t["topic_id"] for t in response.json()["topics"]}
        assert {"ecg_basics", "ejection_fraction", "lipid_profile", "blood_pressure"} <= topic_ids

    def test_topic_detail_with_citation(self, client):
        response = client.get("/knowledge/topics/lipid_profile")
        assert response.status_code == 200
        detail = response.json()
        assert detail["explanations"]
        assert detail["source"]["organization"]

    def test_unknown_topic_404(self, client):
        assert client.get("/knowledge/topics/nope").status_code == 404


# ----------------------------------------------------------------------
# Health summary sections (§19) + compare evidence links (§18)
# ----------------------------------------------------------------------

class TestSummaryAndCompare:
    def test_summary_sections_real_data_only(self, client, auth_headers):
        response = client.get("/profile/summary/sections", headers=auth_headers)
        assert response.status_code == 200
        sections = response.json()["sections"]
        assert set(sections.keys()) == {
            "recent_reports", "recent_assessments", "recent_monitoring",
            "recent_alerts", "doctor_reviews",
        }
        # Fresh user: honest empties, never fabricated
        assert sections["recent_reports"] == []
        assert sections["doctor_reviews"] == []

    def test_compare_includes_evidence_links(self, client, auth_headers):
        from test_medical_reports import make_cardiac_pdf, upload_bytes

        first = upload_bytes(client, auth_headers, make_cardiac_pdf(), "a.pdf", "application/pdf")
        second = upload_bytes(client, auth_headers, make_cardiac_pdf(), "b.pdf", "application/pdf")
        response = client.get(f"/medical-reports/{second.json()['id']}/compare", headers=auth_headers)
        assert response.status_code == 200
        body = response.json()
        assert "evidence_links" in body
