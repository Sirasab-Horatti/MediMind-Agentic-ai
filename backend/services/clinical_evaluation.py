"""
MediMind 9.0 - evaluation framework (§25/§26/§44).

  * Versioned CURATED evaluation cases (§26) - production patient data is
    never used as test data without governance.
  * Per-capability evaluation runs (§25): metrics are stored SEPARATELY
    per capability - never combined into one meaningless "AI accuracy".
  * Red-flag detection and recommendation-retrieval are measured on the
    live engine; retrieval quality compares keyword vs hybrid modes.

Nothing here changes production behaviour - evaluation is read-only over
the knowledge base and writes only EvaluationRun /
ClinicalEvaluationCase rows.
"""

from __future__ import annotations

import json

from sqlalchemy.orm import Session

from backend.database.tables import (
    ClinicalEvaluationCase,
    EvaluationRun,
    SOURCE_STATUS_ACTIVE,
)
from backend.services import clinical_recommendation_engine as engine
from backend.services import semantic_retrieval

# Curated cases (§26). Symptoms are canonical NLP-vocabulary terms; the
# expectations come from the PROVENANCED seed knowledge, not invented.
CASES: list[dict] = [
    {
        "case_id": "case-emergency-chest-pain",
        "split": "TEST",
        "symptoms": ["chest pain", "cold sweat"],
        "expected_red_flags": ["EMERGENCY_CARE"],
        "expected_recommendation_type": "URGENT_CARE",
        "expected_entities": ["Ischaemic heart disease"],
    },
    {
        "case_id": "case-tb-haemoptysis",
        "split": "TEST",
        "symptoms": ["cough", "blood in cough"],
        "expected_red_flags": ["URGENT_REVIEW"],
        "expected_recommendation_type": "URGENT_CARE",
        "expected_entities": ["Pulmonary tuberculosis"],
    },
    {
        "case_id": "case-diabetes-triad",
        "split": "TEST",
        "symptoms": ["increased thirst", "frequent urination", "weight loss"],
        "expected_red_flags": [],
        "expected_recommendation_type": "PROFESSIONAL_REVIEW",
        "expected_entities": ["Type 2 diabetes mellitus"],
    },
    {
        "case_id": "case-fever-cough-sob",
        "split": "TEST",
        "symptoms": ["fever", "cough", "shortness of breath"],
        "expected_red_flags": [],
        "expected_recommendation_type": "PROFESSIONAL_REVIEW",
        "expected_entities": ["Pneumonia", "Pulmonary tuberculosis"],
    },
]


# ----------------------------------------------------------------------
# Case management (§26)
# ----------------------------------------------------------------------

def seed_evaluation_cases(db: Session) -> dict:
    """Idempotently register the curated cases (TRAIN/VALIDATION/TEST)."""
    created = updated = 0
    for case in CASES:
        row = db.query(ClinicalEvaluationCase).filter(
            ClinicalEvaluationCase.case_id == case["case_id"]).first()
        values = dict(
            split=case["split"],
            symptoms_json=json.dumps(case.get("symptoms", [])),
            history_json=json.dumps(case.get("history", {})),
            report_values_json=json.dumps(case.get("report_values", {})),
            expected_entities_json=json.dumps(case.get("expected_entities", [])),
            expected_red_flags_json=json.dumps(case.get("expected_red_flags", [])),
            expected_recommendation_type=case.get("expected_recommendation_type"),
            expected_evidence_json=json.dumps(case.get("expected_evidence", [])),
        )
        if row is None:
            db.add(ClinicalEvaluationCase(case_id=case["case_id"], **values))
            created += 1
        else:
            for key, value in values.items():
                setattr(row, key, value)
            updated += 1
    db.commit()
    return {"created": created, "updated": updated, "total": len(CASES)}


def list_cases(db: Session, split: str | None = None) -> list[dict]:
    query = db.query(ClinicalEvaluationCase)
    if split:
        query = query.filter(ClinicalEvaluationCase.split == split.upper())
    return [
        {
            "case_id": row.case_id,
            "split": row.split,
            "symptoms": json.loads(row.symptoms_json or "[]"),
            "expected_recommendation_type": row.expected_recommendation_type,
            "expected_red_flags": json.loads(row.expected_red_flags_json or "[]"),
        }
        for row in query.order_by(ClinicalEvaluationCase.case_id).all()
    ]


# ----------------------------------------------------------------------
# Capability evaluations (§25) - separate metrics, never merged
# ----------------------------------------------------------------------

def _store_run(db: Session, capability: str, metrics: dict,
               dataset_ref: str | None, notes: str | None = None) -> int:
    row = EvaluationRun(
        capability=capability,
        dataset_ref=dataset_ref,
        metrics_json=json.dumps(metrics, ensure_ascii=False),
        notes=notes,
    )
    db.add(row)
    db.commit()
    return row.id


def evaluate_red_flag_detection(db: Session, *, jurisdiction: str = "INDIA") -> dict:
    """RED_FLAG_DETECTION capability: sensitivity/specificity style counts
    on curated cases (flag expected vs produced, conservative matching)."""
    seed_evaluation_cases(db)
    tp = fp = tn = fn = 0
    per_case: list[dict] = []
    for case in CASES:
        result = engine.assess(db, canonical_symptoms=case["symptoms"],
                               jurisdiction=jurisdiction)
        produced = {f["action"] for f in result["assessment"]["red_flags"]}
        expected = set(case["expected_red_flags"])
        expected_urgent = bool(expected)
        produced_urgent = bool(produced)
        if expected_urgent and produced_urgent:
            outcome = "TP"
            tp += 1
        elif not expected_urgent and produced_urgent:
            outcome = "FP"
            fp += 1
        elif not expected_urgent and not produced_urgent:
            outcome = "TN"
            tn += 1
        else:
            outcome = "FN"
            fn += 1
        per_case.append({"case_id": case["case_id"], "outcome": outcome,
                         "expected": sorted(expected), "produced": sorted(produced)})
    total = max(tp + fp + tn + fn, 1)
    sensitivity = tp / (tp + fn) if (tp + fn) else None
    specificity = tn / (tn + fp) if (tn + fp) else None
    precision = tp / (tp + fp) if (tp + fp) else None
    metrics = {
        "cases": total,
        "true_positive": tp, "false_positive": fp,
        "true_negative": tn, "false_negative": fn,
        "sensitivity": round(sensitivity, 4) if sensitivity is not None else None,
        "specificity": round(specificity, 4) if specificity is not None else None,
        "precision": round(precision, 4) if precision is not None else None,
        "per_case": per_case,
        "note": "Curated-case metrics for the red-flag matcher only - not a "
                "claim about overall medical accuracy.",
    }
    run_id = _store_run(db, "RED_FLAG_DETECTION", metrics, "clinical_evaluation.CASES")
    return {"run_id": run_id, "capability": "RED_FLAG_DETECTION", "metrics": metrics}


def evaluate_recommendation_retrieval(db: Session, *, jurisdiction: str = "INDIA") -> dict:
    """RECOMMENDATION_RETRIEVAL capability: does the engine produce the
    expected safe recommendation category and disease consideration?"""
    seed_evaluation_cases(db)
    type_hits = entity_hits = 0
    per_case: list[dict] = []
    for case in CASES:
        result = engine.assess(db, canonical_symptoms=case["symptoms"],
                               jurisdiction=jurisdiction)
        rec_types = {r["recommendation_type"]
                     for r in result["assessment"]["recommendations"]}
        expected_type = case["expected_recommendation_type"]
        # URGENT_CARE covers PROFESSIONAL_REVIEW expectations conservatively:
        # a case expected to prompt review passes if ANY safe action rec exists
        type_ok = expected_type in rec_types or (
            expected_type == "PROFESSIONAL_REVIEW" and "URGENT_CARE" in rec_types
        )
        names = [c["canonical_name"]
                 for c in result["assessment"]["possible_considerations"]]
        expected_entities = set(case.get("expected_entities", []))
        entity_ok = bool(expected_entities) and any(
            any(exp.lower() in name.lower() for name in names)
            for exp in expected_entities
        )
        type_hits += int(type_ok)
        entity_hits += int(entity_ok)
        per_case.append({
            "case_id": case["case_id"],
            "recommendation_type_hit": type_ok,
            "entity_hit": entity_ok,
            "produced_types": sorted(rec_types),
            "top_considerations": names[:3],
        })
    n = max(len(CASES), 1)
    metrics = {
        "cases": n,
        "recommendation_type_accuracy": round(type_hits / n, 4),
        "consideration_coverage": round(entity_hits / n, 4),
        "per_case": per_case,
        "note": "Curated-case retrieval metrics - capability-specific and "
                "never merged into a single accuracy number.",
    }
    run_id = _store_run(db, "RECOMMENDATION_RETRIEVAL", metrics,
                        "clinical_evaluation.CASES")
    return {"run_id": run_id, "capability": "RECOMMENDATION_RETRIEVAL",
            "metrics": metrics}


RETRIEVAL_EVAL_CASES: list[dict] = [
    {
        "query": "HbA1c average blood sugar",
        "relevant_source_ids": None,  # resolved against stored chunks at run time
    },
]


def evaluate_retrieval_quality(db: Session, *, top_k: int = 3) -> dict:
    """EVIDENCE_RETRIEVAL / keyword-vs-hybrid comparison (§44).

    Relevance is defined by term overlap with the curated chunk content in
    the database (the same contract the semantic test uses), so the run is
    reproducible without external networks. If no chunked content exists,
    the run records 'no_cases' instead of inventing numbers.
    """
    from backend.database.tables import KnowledgeChunk

    chunk_count = db.query(KnowledgeChunk).count()
    if chunk_count == 0:
        result = {
            "status": "no_cases",
            "note": "No indexed chunk content available; no invented metrics.",
        }
        run_id = _store_run(db, "RETRIEVAL_KEYWORD", result, None,
                            notes="skipped: no chunk content")
        _store_run(db, "RETRIEVAL_HYBRID", result, None,
                   notes="skipped: no chunk content")
        return {"run_id": run_id, "result": result}

    cases: list[dict] = []
    for chunk in db.query(KnowledgeChunk).limit(50).all():
        # each chunk defines its own relevance: the term itself
        key_terms = [t for t in chunk.text.lower().split() if len(t) >= 5][:3]
        for term in key_terms[:1]:
            cases.append({"query": term, "relevant_source_ids": [chunk.source_id]})
    if not cases:
        cases = [{"query": "blood sugar", "relevant_source_ids": [
            row[0] for row in db.query(KnowledgeChunk.source_id).limit(1).all()]}]

    comparison = semantic_retrieval.evaluate_retrieval(db, cases, top_k=top_k)
    run_ids = {}
    for mode in ("keyword", "hybrid"):
        metrics = comparison.get(mode, {})
        run_ids[mode] = _store_run(
            db,
            "RETRIEVAL_KEYWORD" if mode == "keyword" else "RETRIEVAL_HYBRID",
            metrics, f"knowledge_chunks ({chunk_count})",
            notes="keyword vs hybrid comparison, per-mode metrics kept separate (§44)")
    return {"run_ids": run_ids, "comparison": comparison,
            "note": "Do not claim improvement without measured per-mode results."}


def run_full_evaluation(db: Session) -> dict:
    """Convenience entry point for the admin center: runs every capability
    and returns the stored run references (§25)."""
    return {
        "red_flag_detection": evaluate_red_flag_detection(db),
        "recommendation_retrieval": evaluate_recommendation_retrieval(db),
        "retrieval_quality": evaluate_retrieval_quality(db),
        "note": "Metrics are stored per capability - MediMind never reports "
                "one combined 'AI accuracy' number (§25).",
    }
