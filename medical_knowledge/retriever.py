"""
MediMind 7.0 - knowledge retriever.

Keyword-scored retrieval over the curated chunk index, with a stable
interface ready for a future semantic/embedding retriever (the service
selects the implementation; nothing else changes).

Scoring is transparent and deterministic: parameter-tag matches and
keyword overlaps, normalized to a 0-1 relevance. No network calls, no
external dependencies - compatible with the existing FastAPI app
(spec section 14).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from medical_knowledge.chunker import KnowledgeChunk


@dataclass
class RetrievedChunk:
    """One retrieval hit with transparent relevance."""

    chunk: KnowledgeChunk
    relevance: float          # 0..1, transparent scoring
    matched_on: list[str]     # which signals matched (for provenance)

    def to_dict(self) -> dict:
        return {
            "chunk_id": self.chunk.chunk_id,
            "source_key": self.chunk.source_key,
            "topic": self.chunk.topic,
            "text": self.chunk.text,
            "relevance": round(self.relevance, 3),
            "matched_on": self.matched_on,
        }


class KnowledgeRetriever:
    """Keyword retriever over curated chunks (semantic-ready interface)."""

    def __init__(self, chunks: list[KnowledgeChunk]) -> None:
        self._chunks = chunks
        self._by_parameter: dict[str, list[KnowledgeChunk]] = {}
        self._by_topic: dict[str, list[KnowledgeChunk]] = {}
        for chunk in chunks:
            for parameter in chunk.parameters:
                self._by_parameter.setdefault(parameter, []).append(chunk)
            self._by_topic.setdefault(chunk.topic, []).append(chunk)

    # -- public API ------------------------------------------------------

    def retrieve(self, query: str, *, parameters: list[str] | None = None,
                 specialty: str | None = None, top_k: int = 4,
                 min_relevance: float = 0.15) -> list[RetrievedChunk]:
        """Rank chunks for a query. Exact parameter hits always win."""
        hits: list[RetrievedChunk] = []
        query_lower = (query or "").lower()

        # 1. Direct parameter-tag hits (strongest signal)
        for parameter in parameters or []:
            for chunk in self._by_parameter.get(parameter, []):
                hits.append(RetrievedChunk(
                    chunk=chunk, relevance=0.95,
                    matched_on=[f"parameter:{parameter}"],
                ))

        # 2. Keyword overlap scoring for anything else
        if query_lower:
            # Alphanumeric tokens: medical terms contain digits (hba1c, a1c,
            # qtc) - a letters-only pattern would truncate them (8.5 fix).
            tokens = re.findall(r"[a-z0-9]{3,}", query_lower)
            stems = {_stem(token) for token in tokens}
            for chunk in self._chunks:
                if specialty and chunk.specialty != specialty:
                    continue
                overlap = [
                    keyword for keyword in chunk.keywords
                    if _stem(keyword) in stems
                    and keyword not in (parameters or [])
                ]
                if not overlap:
                    continue
                relevance = min(0.9, 0.25 + 0.15 * len(overlap))
                matched = [f"keyword:{keyword}" for keyword in overlap[:3]]
                # 8.5: an exact match on the chunk's own topic term (e.g.
                # the query contains "hba1c" and the chunk is the HbA1c
                # explanation) is a strong, distinctive signal - promote it
                # so the groundedness guard serves it. Weak word overlaps
                # still score low and stay refused.
                if chunk.topic in overlap:
                    relevance = 0.9
                    matched.insert(0, f"topic:{chunk.topic}")
                hits.append(RetrievedChunk(
                    chunk=chunk, relevance=relevance,
                    matched_on=matched,
                ))

        # De-duplicate by chunk (keep the best hit) and rank
        best: dict[str, RetrievedChunk] = {}
        for hit in hits:
            existing = best.get(hit.chunk.chunk_id)
            if existing is None or hit.relevance > existing.relevance:
                best[hit.chunk.chunk_id] = hit
        ranked = sorted(best.values(), key=lambda h: h.relevance, reverse=True)

        if min_relevance is not None:
            ranked = [h for h in ranked if h.relevance >= min_relevance]
        return ranked[:top_k]

    def by_topic(self, topic_id: str) -> list[KnowledgeChunk]:
        """All chunks for a knowledge-dashboard topic."""
        return list(self._by_topic.get(topic_id, []))


def _stem(word: str) -> str:
    """Tiny deterministic stemmer (suffix strip) - no external deps."""
    word = word.lower().strip()
    for suffix in ("ation", "ing", "ion", "ies", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: len(word) - len(suffix)]
    return word
