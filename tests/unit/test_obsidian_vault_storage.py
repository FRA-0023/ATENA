"""Unit tests for ObsidianVaultStorage read/write and typed edges."""

from datetime import datetime
from pathlib import Path

from atena.adapters.obsidian_vault_storage import ObsidianVaultStorage
from atena.domain.entities import UCM, ConsolidationState, ProposalState


def test_save_and_reload_ucm_with_facets_and_typed_edges(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    storage = ObsidianVaultStorage(str(vault))

    ucm = UCM(
        id="ucm-test-1",
        timestamp=datetime(2026, 9, 1, 10, 0),
        origin="unit-test",
        content="# Causal Inference\n\nBody text.",
        consolidation_state=ConsolidationState.ALONE,
        proposal_state=ProposalState.CONFIRMED,
        domain="Data Science & Analytics",
        doc_type="concept",
        source_channel="manual",
        cluster=["Data Science & Analytics"],
        extends=["Econometrics_Notes"],
        prerequisite=["Probability_Basics"],
    )
    storage.save_ucm(ucm)

    loaded = storage.load_ucm("ucm-test-1")
    assert loaded.domain == "Data Science & Analytics"
    assert loaded.doc_type == "concept"
    assert loaded.extends == ["Econometrics_Notes"]
    assert loaded.prerequisite == ["Probability_Basics"]
    assert storage.load_by_title("Causal_Inference") is not None


def test_storage_caches_ucms_and_tag_index(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    storage = ObsidianVaultStorage(str(vault))

    ucm = UCM(
        id="ucm-dec-1",
        timestamp=datetime(2026, 9, 1, 10, 0),
        origin="unit-test",
        content="# Kill Switch\n\nDecision body.",
        domain="Software & Agents",
        cluster=["Software & Agents"],
        topics=["decision"],
    )
    storage.save_ucm(ucm)

    all_notes = storage.list_all_ucm()
    assert len(all_notes) == 1
    assert len(storage.search_notes_by_tag("decision")) == 1

    # Second call serves from memory cache without re-reading disk
    for md_file in vault.rglob("*.md"):
        md_file.unlink()
    assert len(storage.list_all_ucm()) == 1
    assert len(storage.search_notes_by_tag("DECISION")) == 1


def test_storage_blocks_path_traversal_and_handles_invalid_enums(tmp_path: Path) -> None:
    import pytest

    vault = tmp_path / "vault"
    vault.mkdir()
    outside = tmp_path / "outside.md"
    outside.write_text("secret", encoding="utf-8")

    storage = ObsidianVaultStorage(str(vault))

    with pytest.raises(ValueError):
        storage.remove_raw(str(outside))
    assert outside.exists()

    ucm = UCM(
        id="ucm-sec-1",
        timestamp=datetime(2026, 9, 1, 10, 0),
        origin="unit-test",
        content="# Traversal Test\n\nBody.",
        cluster=["../../outside_dir"],
    )
    storage.save_ucm(ucm)
    saved_files = list(vault.rglob("Traversal_Test.md"))
    assert len(saved_files) == 1
    assert saved_files[0].resolve().is_relative_to(vault.resolve())

    bad_note = vault / "Bad_Enum.md"
    bad_note.write_text(
        "---\nid: ucm-bad-1\nconsolidation_state: unknown\nproposal_state: invalid\nproposed_clusters:\n- {bad: 1}\n---\n\n# Bad Enum\nBody.\n",
        encoding="utf-8",
    )
    storage.invalidate_cache()
    loaded = storage.load_ucm("ucm-bad-1")
    assert loaded.consolidation_state == ConsolidationState.ALONE
    assert loaded.proposal_state == ProposalState.CONFIRMED


def test_storage_restores_lifecycle_fields_and_syncs_raw_post(tmp_path: Path) -> None:
    from atena.domain.entities import NoteLifecycleState

    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "Dormant.md").write_text(
        "---\nid: ucm-dormant\ncognitive_weight: 0.3\nlifecycle_state: dormiente\n---\n\n# Dormant\nBody.\n",
        encoding="utf-8",
    )
    storage = ObsidianVaultStorage(str(vault))
    loaded = storage.load_ucm("ucm-dormant")
    assert loaded.cognitive_weight == 0.3
    assert loaded.lifecycle_state == NoteLifecycleState.DORMANT

    fresh = UCM(
        id="ucm-fresh",
        timestamp=datetime(2026, 9, 1, 10, 0),
        origin="unit-test",
        content="# Fresh\nBody.",
        cluster=["Software & Agents"],
    )
    storage.save_ucm(fresh)
    assert fresh.raw_post is not None
    fresh.content = "# Fresh\nUpdated body."
    storage.update_ucm(fresh)
    assert fresh.raw_post.content == "# Fresh\nUpdated body."

