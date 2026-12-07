"""
MediMind 7.0 - knowledge chunker.

Turns registered source content into small retrievable chunks. The
default chunker is deliberately simple and dependency-free: it splits a
source's education content into a lead chunk (metadata + summary) and
per-paragraph chunks. Semantic/embedding chunkers can be added later
behind the same interface (spec section 14 - keyword first, semantic
optional later).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class KnowledgeChunk:
    """One retrievable unit of curated knowledge."""

    chunk_id: str
    source_key: str
    topic: str
    text: str
    specialty: str
    organization: str = ""
    document_title: str = ""
    version: str | None = None
    url: str | None = None
    parameters: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "chunk_id": self.chunk_id,
            "source_key": self.source_key,
            "topic": self.topic,
            "text": self.text,
            "specialty": self.specialty,
            "parameters": self.parameters,
        }


def _split_paragraphs(text: str) -> list[str]:
    """Split on blank lines / sentence runs into retrievable paragraphs."""
    parts = [p.strip() for p in re.split(r"\n\s*\n|(?<=\.)\s{2,}", text or "") if p.strip()]
    if parts:
        return parts
    # Fall back to sentence groups of ~2 for single-block content
    sentences = re.split(r"(?<=[.!?])\s+", text or "")
    grouped = [". ".join(sentences[i:i + 2]).strip() for i in range(0, len(sentences), 2)]
    return [g for g in grouped if g]


class Chunker:
    """Deterministic keyword-era chunker (no embeddings required)."""

    def __init__(self, *, max_chars: int = 900) -> None:
        self.max_chars = max_chars

    def build_chunks(self, sources: list[dict], topics: list[dict]) -> list[KnowledgeChunk]:
        chunks: list[KnowledgeChunk] = []
        for source in sources:
            meta = {
                "organization": source.get("organization", ""),
                "document_title": source.get("title", ""),
                "version": source.get("version"),
                "url": source.get("url"),
            }

            # One chunk per explanation paragraph, tagged with its parameter
            for parameter, text in (source.get("explanations") or {}).items():
                paragraphs = _split_paragraphs(text)
                for index, paragraph in enumerate(paragraphs):
                    chunk_id = f"{source['source_key']}::{parameter}::{index}"
                    chunks.append(KnowledgeChunk(
                        chunk_id=chunk_id,
                        source_key=source["source_key"],
                        topic=parameter,
                        text=paragraph[: self.max_chars],
                        specialty=source.get("specialty", "GENERAL"),
                        parameters=[parameter] if parameter in _KNOWN_PARAMETER_STYLE else [],
                        keywords=_keywords_for(parameter, paragraph),
                        **meta,
                    ))

            # Topic lead chunks (used by the knowledge dashboard)
            for topic in topics:
                if topic.get("source_key") != source["source_key"]:
                    continue
                chunks.append(KnowledgeChunk(
                    chunk_id=f"{source['source_key']}::topic::{topic['topic_id']}",
                    source_key=source["source_key"],
                    topic=topic["topic_id"],
                    text=f"{topic['title']}: {topic['summary']}",
                    specialty=source.get("specialty", "GENERAL"),
                    parameters=list(topic.get("parameters", [])),
                    keywords=_keywords_for(topic["topic_id"], f"{topic['title']} {topic['summary']}"),
                    **meta,
                ))
        return chunks


# Parameter-style ids get parameter tags; topic-style ids do not
_KNOWN_PARAMETER_STYLE = {
    "heart_rate", "rhythm", "pr_interval_ms", "qrs_duration_ms", "qt_ms", "qtc_ms",
    "axis", "ejection_fraction", "troponin", "total_cholesterol_mg_dl", "ldl_mg_dl",
    "hdl_mg_dl", "triglycerides_mg_dl", "glucose_mg_dl", "systolic_bp", "diastolic_bp",
    "ecg_basics", "echocardiogram_basics", "wall_motion_findings", "valve_findings",
    "atrial_fibrillation", "lipid_profile", "blood_pressure",
    # 8.5 diabetes parameters
    "hba1c", "fasting_glucose", "random_glucose", "post_meal_glucose",
    "insulin", "urine_glucose", "urine_ketones",
}


def _keywords_for(topic: str, text: str) -> list[str]:
    """Very small deterministic keyword set (parameter + salient words)."""
    words = re.findall(r"[a-z]{4,}", (text or "").lower())
    stop = {
        "this", "that", "with", "your", "from", "have", "when", "which", "their",
        "there", "been", "also", "such", "into", "than", "them", "they", "some",
        "very", "more", "most", "what", "does", "blood", "heart", "common", "commonly",
        "doctors", "doctor", "report", "reports", "value", "values", "describes",
    }
    salient: list[str] = []
    for word in words:
        if word in stop or word in salient:
            continue
        salient.append(word)
        if len(salient) >= 8:
            break
    return sorted(set([topic] + salient[:6]))
