"""
MediMind 9.0 - semantic hybrid retrieval (sections 43/44).

Adds a LOCAL, lightweight semantic layer on top of the existing keyword
retriever (which stays in place and remains the default fallback):

  * embedding: deterministic hashed bag-of-features vectors (numpy only,
    no external model download, offline-friendly). Features are word
    3-grams + character 4-grams of the canonical clinical text, so
    medical terms (hba1c, qtc, ldl) tokenize robustly.
  * storage: knowledge_chunks.embedding / embedding_model /
    embedding_version columns (already present since 8.0) are filled.
  * retrieval: hybrid = normalized keyword score + cosine similarity,
    combined with a small alpha; the keyword path remains fully usable
    when SEMANTIC_RETRIEVAL=off.

Evaluation honesty (section 44): hybrid retrieval is only claimed better
when the evaluation harness measures it - results are stored per run and
never invented.
"""

from __future__ import annotations

import json
import math
import re

import numpy as np

EMBEDDING_MODEL = "hashed-trigram-v1"
EMBEDDING_VERSION = "9.0.0"
EMBEDDING_DIM = 512

_WORD_RE = re.compile(r"[a-z0-9]{2,}")


def _features(text: str) -> list[str]:
    lowered = (text or "").lower()
    words = _WORD_RE.findall(lowered)
    features: list[str] = []
    # word unigrams + bigrams
    features.extend(words)
    features.extend(f"{a}_{b}" for a, b in zip(words, words[1:]))
    # character 4-grams of the joined stream (robust to misspellings)
    joined = "".join(words)
    features.extend(f"c:{joined[i:i+4]}" for i in range(max(0, len(joined) - 3)))
    return features


def _bucket(feature: str) -> int:
    return int.from_bytes(feature.encode("utf-8"), "big") % EMBEDDING_DIM


def embed_text(text: str) -> list[float]:
    """Deterministic hashed embedding; L2-normalized sparse->dense vector."""
    vector = np.zeros(EMBEDDING_DIM, dtype=np.float32)
    for feature in _features(text):
        vector[_bucket(feature)] += 1.0
    norm = float(np.linalg.norm(vector))
    if norm > 0:
        vector /= norm
    return [round(float(x), 5) for x in vector]


def cosine(a: list[float] | None, b: list[float] | None) -> float:
    if not a or not b:
        return 0.0
    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    if denom <= 0:
        return 0.0
    return float(np.dot(va, vb) / denom)


# ----------------------------------------------------------------------
# Chunk embedding maintenance
# ----------------------------------------------------------------------

def embed_all_chunks(db) -> dict:
    """Fill embeddings for knowledge chunks missing them (idempotent).

    Only touches the 7.0 knowledge_chunks table; never modifies chunk
    text or source provenance. Returns counters."""
    from backend.database.tables import KnowledgeChunk

    updated = skipped = 0
    rows = db.query(KnowledgeChunk).all()
    for chunk in rows:
        if chunk.embedding:
            skipped += 1
            continue
        chunk.embedding = json.dumps(embed_text(chunk.text or ""))
        chunk.embedding_model = EMBEDDING_MODEL
        chunk.embedding_version = EMBEDDING_VERSION
        updated += 1
    db.commit()
    return {"embedded": updated, "already_present": skipped}


# ----------------------------------------------------------------------
# Hybrid retrieval
# ----------------------------------------------------------------------

def _keyword_scores(query: str, chunks: list[dict]) -> dict[int, float]:
    """Simple term-overlap score per chunk (the classic keyword path)."""
    query_tokens = set(_WORD_RE.findall((query or "").lower()))
    if not query_tokens:
        return {}
    scores: dict[int, float] = {}
    for chunk in chunks:
        tokens = set(_WORD_RE.findall((chunk.get("text") or "").lower()))
        if not tokens:
            continue
        overlap = len(query_tokens & tokens)
        if overlap:
            scores[chunk["index"]] = overlap / math.sqrt(len(tokens))
    return scores


def hybrid_search(query: str, *, top_k: int = 5, alpha: float = 0.45) -> list[dict]:
    """Keyword + semantic hybrid over stored chunks.

    alpha = weight of the semantic component (0 -> pure keyword).
    Returns chunk dicts with a ``score`` and ``component`` breakdown.
    Requires the application SessionLocal - used by routes/services only.
    """
    from backend.database.tables import KnowledgeChunk, KnowledgeDocument

    rows = (
        db_all_chunks(KnowledgeChunk, KnowledgeDocument)
    )
    chunks = [
        {
            "index": i,
            "id": row.id,
            "text": row.text,
            "source_id": row.source_id,
            "section": row.section,
            "embedding": json.loads(row.embedding) if row.embedding else None,
        }
        for i, row in enumerate(rows)
    ]
    if not chunks:
        return []

    query_vector = embed_text(query)
    kw = _keyword_scores(query, chunks)
    kw_max = max(kw.values()) if kw else 0.0

    results: list[dict] = []
    for chunk in chunks:
        kw_score = (kw.get(chunk["index"], 0.0) / kw_max) if kw_max else 0.0
        sem_score = cosine(query_vector, chunk["embedding"])
        combined = (1 - alpha) * kw_score + alpha * sem_score
        if combined <= 0:
            continue
        results.append({
            "id": chunk["id"],
            "text": chunk["text"],
            "source_id": chunk["source_id"],
            "section": chunk["section"],
            "score": round(combined, 4),
            "keyword_score": round(kw_score, 4),
            "semantic_score": round(sem_score, 4),
        })
    results.sort(key=lambda r: -r["score"])
    return results[:top_k]


def db_all_chunks(KnowledgeChunk, KnowledgeDocument):
    """Load all active chunks (document-joined for active filtering)."""
    from backend.database.connection import SessionLocal

    with SessionLocal() as db:
        rows = (
            db.query(KnowledgeChunk)
            .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id,
                  isouter=True)
            .filter((KnowledgeDocument.active.is_(True)) | (KnowledgeChunk.document_id.is_(None)))
            .all()
        )
        rows = list(rows)
    return rows


# ----------------------------------------------------------------------
# Evaluation harness (section 44) - measured results only
# ----------------------------------------------------------------------

def evaluate_retrieval(db, cases: list[dict], *, top_k: int = 5) -> dict:
    """Compare keyword vs hybrid retrieval on curated cases.

    Each case: {"query": str, "relevant_source_ids": [int, ...]}
    Metrics per mode: precision@k, recall@k, MRR - stored verbatim per
    mode; no combined "accuracy" is produced (section 25).
    """
    from backend.database.tables import KnowledgeChunk, KnowledgeDocument

    rows = db_all_chunks(KnowledgeChunk, KnowledgeDocument)
    chunks = [
        {
            "index": i,
            "source_id": row.source_id,
            "text": row.text,
            "embedding": json.loads(row.embedding) if row.embedding else None,
        }
        for i, row in enumerate(rows)
    ]

    def _run(mode: str) -> dict:
        precisions, recalls, ranks = [], [], []
        for case in cases:
            query = case["query"]
            relevant = set(case["relevant_source_ids"])
            if mode == "hybrid":
                hits = hybrid_search(query, top_k=top_k)
                ranked = [(h["source_id"], h["score"]) for h in hits]
            else:
                kw = _keyword_scores(query, chunks)
                kw_max = max(kw.values()) if kw else 0.0
                ranked_raw = sorted(
                    ((chunks[c]["source_id"], s / kw_max) for c, s in kw.items()),
                    key=lambda x: -x[1])[:top_k]
                ranked = ranked_raw
            got = [sid for sid, _ in ranked if sid in relevant]
            precisions.append(len(got) / top_k if top_k else 0.0)
            recalls.append(len(got) / len(relevant) if relevant else 0.0)
            rr = 0.0
            for rank, (sid, _) in enumerate(ranked, start=1):
                if sid in relevant:
                    rr = 1.0 / rank
                    break
            ranks.append(rr)
        n = max(len(cases), 1)
        return {
            "precision_at_k": round(sum(precisions) / n, 4),
            "recall_at_k": round(sum(recalls) / n, 4),
            "mrr": round(sum(ranks) / n, 4),
            "k": top_k,
            "cases": len(cases),
        }

    return {"keyword": _run("keyword"), "hybrid": _run("hybrid")}
