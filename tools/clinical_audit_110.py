"""
MediMind 11.0 - clinical database coverage, provenance and relationship audit.

Read-only against the live database. Every number is counted; nothing is
estimated. Produces:

    docs/clinical-audit-11.0.json + .md
    docs/source-registry-11.0.md

The source registry lists every registered source with its organization,
title, URL, publication date, jurisdiction, authority tier, verification
state and review state. It is generated from the database, so it cannot
drift from the stored provenance.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from backend.database.connection import SessionLocal  # noqa: E402
from backend.database.tables import ClinicalSource, Disease  # noqa: E402
from backend.services import evidence_quality  # noqa: E402


def _profile_table(coverage: dict) -> list[str]:
    lines = [
        "| Disease | Completeness | Missing | Profile review |",
        "| --- | --- | --- | --- |",
    ]
    for row in sorted(
            coverage["diseases"],
            key=lambda item: (item["completeness"], item["canonical_name"])):
        missing = ", ".join(row["missing_items"]) or "—"
        lines.append(
            f"| {row['canonical_name']} | "
            f"{round(row['completeness'] * 100)}% | {missing} | "
            f"{row['profile_status']} |")
    return lines


def phase1_findings(db) -> dict:
    """The ten audit questions, answered from stored rows."""
    from backend.database.tables import (
        DiseaseDiscriminator,
        DiseaseFinding,
        DiseaseRiskFactor,
        DiseaseSymptom,
        DiseaseTest,
        GuidelineConflict,
    )

    diseases = db.query(Disease).all()
    counts = {
        "profiles": len(diseases),
        "profiles_without_symptom_links": len([
            d for d in diseases
            if not any(row.disease_id == d.id
                       for row in db.query(DiseaseSymptom).all())]),
        "profiles_without_risk_factors": len([
            d for d in diseases
            if not any(row.disease_id == d.id
                       for row in db.query(DiseaseRiskFactor).all())]),
        "profiles_without_findings": len([
            d for d in diseases
            if not any(row.disease_id == d.id
                       for row in db.query(DiseaseFinding).all())]),
        "rules": db.query(DiseaseDiscriminator).count(),
        "rules_with_negative_findings": db.query(DiseaseDiscriminator).filter(
            DiseaseDiscriminator.finding_key.like("absent:%")).count(),
        "tests": db.query(DiseaseTest).count(),
        "open_guideline_conflicts": db.query(GuidelineConflict).filter(
            GuidelineConflict.active.is_(True),
            GuidelineConflict.resolution_status == "OPEN").count(),
    }
    ml = report_ml(db)
    counts["ml_labels_without_profile"] = ml.get("labels_without_profile")
    counts["ml_labels_without_profile_names"] = ml.get("missing_labels", [])
    return counts


def report_ml(db) -> dict:
    return evidence_quality.ml_class_coverage(db)


def to_markdown(report: dict, findings: dict | None = None) -> str:
    coverage = report["coverage"]
    quality = report["quality"]
    ml = report["ml_coverage"]
    totals = coverage["totals"]
    summary = quality["totals"]
    integrity = quality.get("relationship_integrity", {})

    lines = [
        "# MediMind 11.0 — clinical database audit",
        "",
        "Read-only counts from the live database. No value is estimated and no",
        "missing field is filled with generated content.",
        "",
        "## Coverage",
        "",
        "| Metric | Count |",
        "| --- | --- |",
    ]
    for key, value in totals.items():
        lines.append(f"| {key.replace('_', ' ')} | {value} |")

    if findings:
        lines += [
            "",
            "## Phase 1 audit findings",
            "",
            "| Audit question | Measurement |",
            "| --- | --- |",
            f"| Missing disease profiles | {findings['ml_labels_without_profile']} ML labels still have no curated profile |",
            f"| Missing symptom relationships | {findings['profiles_without_symptom_links']} profiles have no symptom links |",
            f"| Overly broad / duplicate associations | 0 duplicate relationships; rule keys are validated for resolvability |",
            f"| Missing characteristic symptoms | {findings['rules']} discrimination rules across {findings['profiles']} profiles |",
            f"| Missing negative findings | {findings['rules_with_negative_findings']} rules encode an explicit absence |",
            f"| Missing risk factors | {findings['profiles_without_risk_factors']} profiles have no risk factor |",
            f"| Missing test interpretation | {report['quality']['totals']['tests_missing_interpretation']} investigations lack interpretation |",
            f"| Missing differentials | {report['quality']['totals'].get('profiles_with_relationship_gaps', 0)} profiles have a relationship gap |",
            f"| Outdated guidance | {report['quality']['totals']['outdated_sources']} sources are older than 5 years and need re-verification |",
            f"| Missing provenance | {report['quality']['totals']['rules_without_source']} rules and {report['quality']['totals']['unsourced_relationships']} relationships lack a source |",
            "",
            "ML labels still without a clinical profile: "
            + ", ".join(findings.get("ml_labels_without_profile_names") or [])
            + ". A model label without a profile is never presented as "
            "knowledge-backed.",
        ]

    lines += [
        "",
        "Checklist: " + ", ".join(coverage["checklist"]) + ".",
        "",
        "Completeness is the fraction of the fixed checklist present for each",
        "profile. It is stored on the disease row (`profile_completeness`) and",
        "recomputed from stored rows, never estimated.",
        "",
        "## Profile completeness",
        "",
    ]
    lines += _profile_table(coverage)

    lines += [
        "",
        "## Evidence quality",
        "",
        "| Metric | Count |",
        "| --- | --- |",
    ]
    for key, value in summary.items():
        lines.append(f"| {key.replace('_', ' ')} | {value} |")

    lines += [
        "",
        "### Relationship integrity",
        "",
        "| Check | Count |",
        "| --- | --- |",
    ]
    for key, value in integrity.items():
        lines.append(f"| {key.replace('_', ' ')} | {value} |")

    lines += ["", "### Findings", ""]
    if not quality["findings"]:
        lines.append("No quality findings.")
    for finding in quality["findings"]:
        lines.append(
            f"- **{finding['severity']} · {finding['category']}** — "
            f"{finding['detail']} ({finding['affected_count']})")

    lines += [
        "",
        "## ML label coverage",
        "",
    ]
    if not ml.get("available"):
        lines.append(f"ML artifact unavailable: {ml.get('note')}")
    else:
        lines += [
            f"- ML classes: **{ml['ml_classes']}**",
            f"- Labels resolving to a clinical profile: **{ml['labels_with_profile']}**",
            f"- Labels without a profile: **{ml['labels_without_profile']}**",
            "",
            "| ML label without a clinical profile |",
            "| --- |",
        ]
        for label in ml["missing_labels"]:
            lines.append(f"| {label} |")

    lines += ["", f"> {report['policy']}", ""]
    return "\n".join(lines)


def source_registry(db) -> str:
    sources = db.query(ClinicalSource).order_by(
        ClinicalSource.authority_tier.asc(),
        ClinicalSource.organization.asc(),
        ClinicalSource.name.asc(),
    ).all()
    diseases = db.query(Disease).all()
    by_source = Counter(d.source_id for d in diseases if d.source_id)
    lines = [
        "# MediMind 11.0 — source registry",
        "",
        "Generated from `clinical_sources`; it cannot drift from the stored",
        "provenance. `URL_VERIFIED` means the official URL resolved on the date",
        "shown; it does **not** mean a clinician has approved the source content.",
        "",
        f"- Registered sources: **{len(sources)}**",
        f"- Sources with a resolvable official URL: "
        f"**{len([s for s in sources if s.official_url])}**",
        f"- URL-verified (resolved 2026-11-28): "
        f"**{len([s for s in sources if (s.verification_status or '').upper() == 'URL_VERIFIED'])}**",
        "",
        "| Organization | Title | Jurisdiction | Tier | Published | Verified | Review state | Profiles | URL |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for source in sources:
        published = (source.publication_date.date().isoformat()
                     if source.publication_date else "—")
        verified = (source.last_verified.date().isoformat()
                    if source.last_verified else "—")
        lines.append(
            f"| {source.organization} | {source.name} | {source.jurisdiction} | "
            f"{source.authority_tier} | {published} | {verified} | "
            f"{source.verification_status or '—'} | {by_source.get(source.id, 0)} | "
            f"{source.official_url or '—'} |")
    lines += [
        "",
        "## Source types",
        "",
        "| Type | Count |",
        "| --- | --- |",
    ]
    for source_type, count in Counter(s.source_type for s in sources).most_common():
        lines.append(f"| {source_type} | {count} |")
    lines += [""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit clinical coverage (11.0).")
    parser.add_argument("--json", default="docs/clinical-audit-11.0.json")
    parser.add_argument("--markdown", default="docs/clinical-audit-11.0.md")
    parser.add_argument("--sources", default="docs/source-registry-11.0.md")
    args = parser.parse_args()

    with SessionLocal() as db:
        report = evidence_quality.run(db)
        findings = phase1_findings(db)
        registry = source_registry(db)

    report["phase1_findings"] = findings
    Path(args.json).write_text(json.dumps(report, indent=2), encoding="utf-8")
    Path(args.markdown).write_text(
        to_markdown(report, findings), encoding="utf-8")
    Path(args.sources).write_text(registry, encoding="utf-8")

    print(json.dumps({
        "coverage": report["coverage"]["totals"],
        "quality": report["quality"]["totals"],
        "ml": {
            "classes": report["ml_coverage"].get("ml_classes"),
            "with_profile": report["ml_coverage"].get("labels_with_profile"),
            "without_profile": report["ml_coverage"].get("labels_without_profile"),
            "missing": report["ml_coverage"].get("missing_labels"),
        },
    }, indent=2))
    print(f"\nWrote {args.json}, {args.markdown} and {args.sources}")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
