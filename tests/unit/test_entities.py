"""Unit tests for domain entities and UCM invariants."""

from datetime import datetime

import pytest

from atena.domain.entities import ClusterProposal, ProposalState, UCM


def test_ucm_cannot_confirm_without_clusters() -> None:
    ucm = UCM(id="ucm-1", timestamp=datetime.now(), origin="test", content="Some note")
    with pytest.raises(ValueError):
        ucm.confirm_clusters([])


def test_ucm_confirm_clusters_updates_state() -> None:
    ucm = UCM(id="ucm-2", timestamp=datetime.now(), origin="test", content="Some note")
    ucm.confirm_clusters(["Artificial Intelligence & ML"])
    assert ucm.proposal_state == ProposalState.CONFIRMED
    assert ucm.satisfies_connectivity_invariant() is True
    assert ucm.proposed_clusters == []


def test_cluster_proposal_is_immutable() -> None:
    prop = ClusterProposal(cluster="Software & Agents", score=0.92)
    assert prop.cluster == "Software & Agents"
    assert prop.score == 0.92
