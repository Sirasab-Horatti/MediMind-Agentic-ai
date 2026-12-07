"""
MediMind 7.0 - evidence-grounded medical knowledge (controlled).

This package implements the controlled medical knowledge layer:

    sources.py           - curated knowledge sources + education topics
    chunker.py           - source content -> retrievable chunks
    retriever.py         - KnowledgeRetriever (keyword scoring, semantic-ready)
    knowledge_service.py - MedicalKnowledgeService + EvidenceFormatter

Hard rules:
  * only curated, registered sources may be cited - never random web pages
  * education content is WRITTEN FROM the source documents and stored
    verbatim; it is never generated at answer time
  * every citation carries organization / document / section / version
  * explanations never diagnose and never advise starting/stopping
    medication
"""

from medical_knowledge.knowledge_service import (
    EvidenceFormatter,
    MedicalKnowledgeService,
)
from medical_knowledge.retriever import KnowledgeRetriever

__all__ = [
    "EvidenceFormatter",
    "KnowledgeRetriever",
    "MedicalKnowledgeService",
]
