"""MediMind 9.4 - red-flag evaluation tests (Phase 2).

These tests pin the safety-critical properties of the scenario corpus:
every emergency scenario must escalate, routine controls must not, and the
reported metrics must be arithmetically consistent. They also guard the
neck-stiffness phrasing fix found by the first audit run.
"""

from __future__ import annotations

from backend.services.red_flag_engine import EMERGENCY, URGENT, evaluate
from backend.services.red_flag_evaluation import SCENARIOS, evaluate_corpus


def test_corpus_has_positives_emergencies_and_controls():
    assert len(SCENARIOS) >= 50
    report = evaluate_corpus()
    assert report["positive_scenarios"] >= 25
    assert report["emergency_scenarios"] >= 20
    assert report["control_scenarios"] >= 15


def test_emergency_sensitivity_is_complete_on_the_corpus():
    report = evaluate_corpus()
    assert report["emergency_sensitivity"] == 1.0
    assert report["dangerous_misses"] == []


def test_no_false_alarms_on_routine_controls():
    report = evaluate_corpus()
    assert report["specificity"] == 1.0
    assert report["false_positive_rate"] == 0.0
    assert report["false_alarms"] == []


def test_known_urgent_gaps_are_reported_not_hidden():
    """The two remaining misses are documented limitations."""
    report = evaluate_corpus()
    assert report["sensitivity"] >= 0.9
    missed_ids = {row["id"] for row in report["missed_positives"]}
    assert missed_ids == {"RESP-04", "NEURO-08"}
    assert report["false_negative_rate"] == round(
        len(missed_ids) / report["positive_scenarios"], 4)


def test_metrics_are_arithmetically_consistent():
    report = evaluate_corpus()
    results = report["results"]
    positives = [row for row in results if row["expected"] in (EMERGENCY, URGENT)]
    controls = [row for row in results if row["expected"] == "ROUTINE"]
    detected = [row for row in positives if row["actual"] in (EMERGENCY, URGENT)]
    assert report["sensitivity"] == round(len(detected) / len(positives), 4)
    assert report["specificity"] == round(
        len([row for row in controls if row["actual"] == "NONE"]) / len(controls), 4)
    assert report["exact_level_accuracy"] == round(
        len([row for row in results if row["correct"]]) / len(results), 4)


def test_neck_stiffness_phrasing_variants_are_emergent():
    for text in (
        "Fever and a stiff neck.",
        "High fever, neck is stiff.",
        "She cannot touch her chin to her chest.",
        "He cannot touch his chin to his chest.",
    ):
        fired = evaluate(["fever"], raw_text=text)
        assert fired, text
        assert any(flag["action"] == EMERGENCY for flag in fired), text


def test_negated_emergency_text_does_not_fire():
    flags = evaluate([], raw_text="No chest pain and no difficulty breathing.")
    assert flags == []


def test_report_notes_it_is_not_external_validation():
    report = evaluate_corpus()
    assert "not external clinical validation" in report["interpretation"]
