"""
Unit tests for strict directional relation validation in RelationInferenceService.
Ensures unsubstantiated `contradicts` edges lacking an opposing-claim reason are rejected.
"""

from __future__ import annotations

from atena.services.relation_inference_service import validate_edge_decision


def test_contradicts_requires_concrete_reason() -> None:
    assert validate_edge_decision("contradicts", "") == "none"
    assert validate_edge_decision("contradicts", "different tone") == "none"
    assert (
        validate_edge_decision(
            "contradicts",
            "Note A says lower prices win; Note B says premium pricing increases margin.",
        )
        == "contradicts"
    )


def test_other_valid_edges_accepted_without_contradiction_reason() -> None:
    assert validate_edge_decision("extends", "") == "extends"
    assert validate_edge_decision("implements", "") == "implements"
    assert validate_edge_decision("prerequisite", "") == "prerequisite"
    assert validate_edge_decision("EXTENDS", "") == "extends"


def test_unknown_or_none_edge_rejected() -> None:
    assert validate_edge_decision("none", "") == "none"
    assert validate_edge_decision("supports", "some reason text here") == "none"
