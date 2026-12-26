"""Unit tests for NoteLifecycleService and cognitive decay invariants."""

from datetime import datetime, timedelta
from pathlib import Path

from atena.adapters.json_state_manifest import JsonStateManifest
from atena.domain.entities import UCM, NoteLifecycleState
from atena.services.note_lifecycle_service import NoteLifecycleService


class MockClusterIndex:
    def __init__(self) -> None:
        self.updated_meta: dict[str, dict] = {}

    def update_metadata(self, ucm_id: str, metadatas: dict) -> None:
        self.updated_meta[ucm_id] = metadatas


def test_inbound_link_protects_old_note_from_decay() -> None:
    ucm = UCM(id="ucm-1", timestamp=datetime.now() - timedelta(days=200), origin="test", content="Core concept")
    weight, state = ucm.compute_weight_and_state(
        inactivity_days=200,
        inbound_links_count=1,
        inactivity_threshold_days=90,
        decay_factor=0.3,
    )
    assert weight == 1.0
    assert state == NoteLifecycleState.ACTIVE


def test_unreferenced_old_note_decays_to_archived(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()
    old_ts = (datetime.now() - timedelta(days=250)).isoformat()
    note = vault_dir / "Stale_Note.md"
    note.write_text(
        f"---\nid: ucm-stale\ntimestamp: '{old_ts}'\n---\n\n# Stale Note\nUnused content.\n",
        encoding="utf-8",
    )

    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    idx = MockClusterIndex()
    svc = NoteLifecycleService(vault_dir=vault_dir, cluster_index=idx, manifest=manifest)
    report = svc.analyze_and_update_lifecycle()

    assert report.archived == 1
    assert report.updated == 1
    assert idx.updated_meta["ucm-stale"]["stato_vita"] == NoteLifecycleState.ARCHIVED.value


def test_contradicts_edge_protects_target_from_decay(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()
    old_ts = (datetime.now() - timedelta(days=250)).isoformat()
    target = vault_dir / "Old_Claim.md"
    target.write_text(
        f"---\nid: ucm-old\ntimestamp: '{old_ts}'\n---\n\n# Old Claim\nOriginal hypothesis.\n",
        encoding="utf-8",
    )
    challenger = vault_dir / "New_Claim.md"
    challenger.write_text(
        f"---\nid: ucm-new\ntimestamp: '{datetime.now().isoformat()}'\ncontradicts:\n- '[[Old_Claim]]'\n---\n\n# New Claim\nRefutes old claim.\n",
        encoding="utf-8",
    )

    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    idx = MockClusterIndex()
    svc = NoteLifecycleService(vault_dir=vault_dir, cluster_index=idx, manifest=manifest)
    report = svc.analyze_and_update_lifecycle()

    assert report.active == 2
    assert report.archived == 0
    assert report.updated == 0

