"""Entry point for evaluating note lifecycle, inbound citations, and cognitive decay."""

from __future__ import annotations

from pathlib import Path

from atena.adapters.chroma_cluster_index import ChromaClusterIndex
from atena.adapters.json_state_manifest import JsonStateManifest
from atena.config import load_config
from atena.services.note_lifecycle_service import NoteLifecycleService


def main() -> None:
    config = load_config()
    vault_dir = config["vault_dir"]
    chroma_dir = config["chroma_dir"]
    collection = config.get("chroma_collection", "ucm_chunks")
    manifest_path = str(Path(chroma_dir).parent / "manifest.json")

    manifest = JsonStateManifest(manifest_path)
    cluster_index = ChromaClusterIndex(db_path=chroma_dir, collection_name=collection)

    service = NoteLifecycleService(
        vault_dir=vault_dir,
        cluster_index=cluster_index,
        manifest=manifest,
        retention_inactivity_days=int(config.get("retention_inactivity_days", 90)),
        weight_decay_factor=float(config.get("weight_decay_factor", 0.3)),
    )
    report = service.analyze_and_update_lifecycle()

    print(
        f"Lifecycle audit complete: {report.total} total, {report.active} active, "
        f"{report.dormant} dormant, {report.archived} archived, {report.updated} updated."
    )


if __name__ == "__main__":
    main()
