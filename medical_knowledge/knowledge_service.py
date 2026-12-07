"""
MediMind 7.0 - MedicalKnowledgeService + EvidenceFormatter.

The service owns the controlled knowledge layer:
  * registry: ACTIVE sources only (DB overrides seed metadata)
  * retrieval: transparent keyword scoring (semantic-ready interface)
  * evidence-grounded answers: report value + meaning + evidence +
    what to discuss - each field cited, never generated
  * evidence formatting: "Evidence used" + "Why am I seeing this?"

Hard rules:
  * answers are COMPOSED from registered education content + authorized
    report data. No answer text is invented at request time.
  * no diagnoses, no medication start/stop advice (safety §13)
  * medical values/units/reference ranges are never altered
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from backend.database.tables import KnowledgeSource, MedicalReport
from medical_knowledge.chunker import Chunker
from medical_knowledge.retriever import KnowledgeRetriever, RetrievedChunk

# ----------------------------------------------------------------------
# Education-content service (AUTHORITY for explanation text)
# ----------------------------------------------------------------------


class MedicalKnowledgeService:
    """Controlled knowledge service (7.0)."""

    def __init__(self) -> None:
        self._chunks: list = []
        self._retriever: KnowledgeRetriever | None = None
        self._sources: list[dict] = []
        self._by_key: dict[str, dict] = {}

    # -- registry -----------------------------------------------------

    def seed_registry(self, db: Session) -> int:
        """Upsert the curated sources into knowledge_sources (idempotent)."""
        added = 0
        for source in SOURCES:
            existing = db.query(KnowledgeSource).filter(
                KnowledgeSource.source_key == source["source_key"]
            ).first()
            if existing is not None:
                # The registry never regresses a curator's edits
                continue
            db.add(KnowledgeSource(
                source_key=source["source_key"],
                source_name=source["source_name"],
                organization=source.get("organization", ""),
                title=source["title"],
                version=source.get("version"),
                specialty=source["specialty"],
                url=source.get("url"),
                content=None,
                status=source.get("status", "ACTIVE"),
            ))
            added += 1
        if added:
            db.commit()
        return added

    def build_index(self, db: Session | None = None) -> int:
        """Build the retrieval index from seed sources + ACTIVE registry."""
        sources = [dict(s) for s in SOURCES]
        if db is not None:
            for row in db.query(KnowledgeSource).filter(KnowledgeSource.status == "ACTIVE").all():
                if row.source_key not in {s["source_key"] for s in sources}:
                    sources.append({
                        "source_key": row.source_key,
                        "source_name": row.source_name,
                        "organization": row.organization,
                        "title": row.title,
                        "version": row.version,
                        "specialty": row.specialty,
                        "url": row.url,
                        "status": "ACTIVE",
                        "explanations": ({"content": row.content} if row.content else {}),
                    })
            # Admin-deactivated seed sources drop out of the index
            active_keys = {
                row.source_key
                for row in db.query(KnowledgeSource).filter(KnowledgeSource.status == "ACTIVE").all()
            }
            sources = [s for s in sources if s["source_key"] in active_keys]

        self._sources = sources
        self._by_key = {s["source_key"]: s for s in sources}
        self._chunks = Chunker().build_chunks(sources, TOPICS)
        self._retriever = KnowledgeRetriever(self._chunks)
        return len(self._chunks)

    def ensure_ready(self, db: Session | None = None) -> None:
        if self._retriever is None:
            self.build_index(db)

    # -- lookups -------------------------------------------------------

    def explanation_for(self, parameter: str) -> dict | None:
        """The curated education text for a parameter/topic id, cited."""
        self.ensure_ready()
        source = self._by_key.get(_source_for_parameter(parameter))
        if source is None:
            return None
        text = (source.get("explanations") or {}).get(parameter)
        if not text:
            return None
        return {
            "text": text,
            "source": self.citation_for(source["source_key"]),
        }

    def citations_for_parameters(self, parameters: list[str]) -> list[dict]:
        """One citation per parameter explained by a registered source."""
        self.ensure_ready()
        citations: list[dict] = []
        seen: set[str] = set()
        for parameter in parameters:
            source_key = _source_for_parameter(parameter)
            if source_key and source_key not in seen:
                seen.add(source_key)
                citations.append(self.citation_for(source_key))
        return citations

    def citation_for(self, source_key: str) -> dict:
        source = self._by_key.get(source_key) or {}
        return {
            "source_key": source_key,
            "source_name": source.get("source_name", source_key),
            "organization": source.get("organization", ""),
            "document_title": source.get("title", ""),
            "section": _SECTION_HINTS.get(source_key, source.get("section")),
            "version": source.get("version"),
            "url": source.get("url"),
        }

    def topics(self, specialty: str | None = None) -> list[dict]:
        self.ensure_ready()
        return [t for t in TOPICS if not specialty or t.get("specialty") == specialty]

    def topic_detail(self, topic_id: str) -> dict | None:
        """Full education content for one knowledge-dashboard topic."""
        self.ensure_ready()
        topic = next((t for t in TOPICS if t["topic_id"] == topic_id), None)
        if topic is None:
            return None
        source = self._by_key.get(topic["source_key"])
        explanations: dict[str, str] = {}
        if source:
            for parameter in topic.get("parameters", []):
                text = (source.get("explanations") or {}).get(parameter)
                if text:
                    explanations[parameter] = text
            if topic.get("topic_id") in (source.get("explanations") or {}):
                explanations.setdefault("overview", source["explanations"][topic["topic_id"]])
        else:
            # Admin-added source: registry content is the topic body
            row = None
            for candidate in self._sources:
                if candidate.get("source_key") == topic.get("source_key"):
                    row = candidate
            content = (row or {}).get("explanations", {}).get("content")
            if content:
                explanations["overview"] = content
        return {
            "topic": topic,
            "source": self.citation_for(topic["source_key"]) if source or topic.get("source_key") else None,
            "explanations": explanations,
            "parameters": list(topic.get("parameters", [])),
        }

    def topic_details(self, topic_id: str) -> dict | None:
        return self.topic_detail(topic_id)

    # -- retrieval ------------------------------------------------------

    def retrieve(self, query: str, *, parameters: list[str] | None = None,
                 specialty: str | None = None, top_k: int = 4) -> list[dict]:
        self.ensure_ready()
        hits = self._retriever.retrieve(
            query, parameters=parameters, specialty=specialty, top_k=top_k,
        )
        return [hit.to_dict() for hit in hits]

    def retrieve_chunk(self, query: str, **kwargs) -> dict | None:
        hits = self.retrieve(query, **kwargs)
        return hits[0] if hits else None

    def status(self) -> dict:
        self.ensure_ready()
        by_specialty: dict[str, int] = {}
        for source in self._sources:
            by_specialty[source.get("specialty", "GENERAL")] = (
                by_specialty.get(source.get("specialty", "GENERAL"), 0) + 1
            )
        return {
            "sources": len(self._sources),
            "chunks": len(self._chunks),
            "topics": len(TOPICS),
            "by_specialty": by_specialty,
            "retriever": "keyword-v1 (semantic-ready)",
        }

    # -- evidence-grounded answers ---------------------------------------

    def answer_general_question(self, question: str, *, specialty: str | None = None,
                                language: str = "en") -> dict:
        """Answer a general education question from the curated sources.

        Never patient-specific, never fabricated: the answer text is a
        registered education paragraph plus a safe framing line.
        """
        self.ensure_ready()
        hits = self.retrieve(question, specialty=specialty, top_k=2)
        # Groundedness guard (§3): a single weak lexical signal is NOT
        # enough to present an unrelated topic as an answer. Require a
        # strong or multi-signal match, otherwise answer honestly.
        strong = [
            hit for hit in hits
            if hit["relevance"] >= 0.9 or len(hit.get("matched_on", [])) >= 2
        ]
        if not strong:
            return {
                "intent": "knowledge",
                "answer": (
                    "I could not find this topic in MediMind's curated knowledge "
                    "sources, so I cannot provide a grounded explanation. Try asking "
                    "about a term from your report (for example ejection fraction, QTc, "
                    "LDL, sinus rhythm or blood pressure)."
                ),
                "sources": [],
                "relevance": None,
                "disclaimer": EDUCATION_DISCLAIMER,
                "language": language,
            }

        best = strong[0]
        answer = best["text"]
        related = [h for h in strong[1:] if h["chunk_id"] != best["chunk_id"]]
        if related:
            answer = f"{answer}\n\nRelated: {related[0]['text'][:300]}"
        return {
            "intent": "knowledge",
            "answer": answer,
            "sources": [self.citation_for(hit["source_key"]) for hit in strong],
            "relevance": best["relevance"],
            "disclaimer": EDUCATION_DISCLAIMER,
            "language": language,
        }


EDUCATION_DISCLAIMER = (
    "General medical education from cited sources - not a diagnosis. "
    "Discuss your own results with a qualified healthcare professional."
)

_SECTION_HINTS: dict[str, str] = {
    "aha_acc_2007_ecg_standardization": "ECG intervals and waveform measurement",
    "ehra_2020_qtc_interpretation": "QTc thresholds",
    "acc_aha_hfsa_2022_heart_failure": "Classification of left ventricular ejection fraction",
    "esc_2023_acs_troponin": "High-sensitivity cardiac troponin assays",
    "nhlbi_atp3_lipids": "LDL, total cholesterol, HDL and triglyceride classification",
    "acc_aha_2017_hypertension": "Blood pressure categories",
    "esc_2024_atrial_fibrillation": "Detection and diagnosis",
    "esc_eacts_2021_valve_disease": "Assessment of stenotic and regurgitant lesions",
    "ada_standards_diabetes": "Glucose criteria",
    "aha_2022_ecg_axis": "Mean electrical axis",
}


def _source_for_parameter(parameter: str) -> str | None:
    """Which curated source is the authority for a parameter/topic id."""
    return _PARAMETER_SOURCE.get(parameter)


# Parameter/topic -> authority source (mirrors sources.py registrations)
_PARAMETER_SOURCE: dict[str, str] = {
    "heart_rate": "aha_acc_2007_ecg_standardization",
    "rhythm": "aha_acc_2007_ecg_standardization",
    "pr_interval_ms": "aha_acc_2007_ecg_standardization",
    "qrs_duration_ms": "aha_acc_2007_ecg_standardization",
    "qt_ms": "aha_acc_2007_ecg_standardization",
    "axis": "aha_acc_2007_ecg_standardization",
    "ecg_basics": "aha_acc_2007_ecg_standardization",
    "qtc_ms": "ehra_2020_qtc_interpretation",
    "ejection_fraction": "acc_aha_hfsa_2022_heart_failure",
    "echocardiogram_basics": "acc_aha_hfsa_2022_heart_failure",
    "wall_motion_findings": "acc_aha_hfsa_2022_heart_failure",
    "troponin": "esc_2023_acs_troponin",
    "ldl_mg_dl": "nhlbi_atp3_lipids",
    "hdl_mg_dl": "nhlbi_atp3_lipids",
    "total_cholesterol_mg_dl": "nhlbi_atp3_lipids",
    "triglycerides_mg_dl": "nhlbi_atp3_lipids",
    "lipid_profile": "nhlbi_atp3_lipids",
    "glucose_mg_dl": "ada_standards_diabetes",
    "hba1c": "ada_standards_diabetes",
    "fasting_glucose": "ada_standards_diabetes",
    "random_glucose": "ada_standards_diabetes",
    "post_meal_glucose": "ada_standards_diabetes",
    "insulin": "ada_standards_diabetes",
    "urine_glucose": "ada_standards_diabetes",
    "urine_ketones": "ada_standards_diabetes",
    "blood_glucose_measurements": "ada_standards_diabetes",
    "diabetes_report_terminology": "ada_standards_diabetes",
    "hba1c_topic": "ada_standards_diabetes",
    "lipid_measurements_diabetes": "ada_2023_comorbidities_lipids",
    "systolic_bp": "acc_aha_2017_hypertension",
    "diastolic_bp": "acc_aha_2017_hypertension",
    "blood_pressure": "acc_aha_2017_hypertension",
    "valve_findings": "esc_eacts_2021_valve_disease",
    "atrial_fibrillation": "esc_2024_atrial_fibrillation",
}


class EvidenceFormatter:
    """Formats evidence-grounded answers (spec section 11)."""

    def __init__(self, service: MedicalKnowledgeService) -> None:
        self.service = service

    def evidence_used(self, citations: list[dict]) -> list[dict]:
        """Deduplicated citation list for the EvidenceCard display."""
        seen: set[str] = set()
        result: list[dict] = []
        for citation in citations:
            key = citation.get("source_key") or citation.get("source")
            if key and key in seen:
                continue
            seen.add(key)
            result.append(citation)
        return result

    def why_this_answer(self, *, patient_value_used: bool, sources: list[dict]) -> str:
        if patient_value_used and sources:
            return (
                "This answer combines information from your uploaded report with the "
                "cited medical reference."
            )
        if sources:
            return (
                "This answer comes from the cited medical reference - it does not use "
                "your personal data."
            )
        return (
            "This answer reflects MediMind's conservative rules; no external knowledge "
            "source was needed."
        )

    def format_sources(self, citations: list[dict]) -> list[dict]:
        """Render citations for display (name / org / document / section)."""
        return self.evidence_used(citations)


# ----------------------------------------------------------------------
# Imports of the curated registry (kept at bottom for readability)
# ----------------------------------------------------------------------

from medical_knowledge.sources import EDUCATION_TOPICS as TOPICS  # noqa: E402
from medical_knowledge.sources import KNOWLEDGE_SOURCES as SOURCES  # noqa: E402


# Module-level singleton used by routes
knowledge_service = MedicalKnowledgeService()
