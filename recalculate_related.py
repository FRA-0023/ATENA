"""Entry point for recalculating diversified semantic `related` links across the Vault."""

from __future__ import annotations

import argparse
from pathlib import Path

from atena.adapters.chroma_cluster_index import ChromaClusterIndex
from atena.adapters.json_state_manifest import JsonStateManifest
from atena.adapters.obsidian_vault_storage import ObsidianVaultStorage
from atena.adapters.ollama_embeddings import OllamaEmbeddingProvider
from atena.adapters.ollama_lifecycle import OllamaManager
from atena.config import load_config
from atena.services.related_notes_service import RelatedNotesService


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Recalculate diversified semantic related links.")
    parser.add_argument("--max-related", type=int, default=None, help="Override max_related from config/.env.")
    parser.add_argument("--min-score", type=float, default=None, help="Override min_similarity_score from config/.env.")
    parser.add_argument(
        "--min-bridge-score",
        type=float,
        default=None,
        help="Override minimum similarity score required for cross-domain bridges.",
    )
    parser.add_argument(
        "--min-fallback-score",
        type=float,
        default=None,
        help="Override minimum similarity score for the 1-slot intra-domain anchor fallback.",
    )
    parser.add_argument(
        "--only-changed",
        action="store_true",
        help="Recalculate only notes whose content hash differs from manifest or that lack related links.",
    )
    parser.add_argument(
        "--paths",
        nargs="+",
        default=None,
        help="Recalculate only the specified vault-relative or absolute note paths.",
    )
    return parser.parse_args(argv)


def _find_changed_note_paths(vault_dir: Path, manifest: JsonStateManifest) -> list[str]:
    changed: list[str] = []
    storage = ObsidianVaultStorage(str(vault_dir))
    for path in storage.iter_note_paths(exclude_hubs=True, exclude_categories=True):
        rel_path = path.relative_to(vault_dir).as_posix()
        entry = manifest.get_entry(rel_path)
        if not entry:
            changed.append(rel_path)
            continue
        try:
            stat = path.stat()
            if entry.get("mtime_ns") != stat.st_mtime_ns or entry.get("file_size") != stat.st_size:
                changed.append(rel_path)
        except OSError:
            continue
    return changed


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    config = load_config()
    vault_dir = config["vault_dir"]
    chroma_dir = config["chroma_dir"]
    collection = config.get("chroma_collection", "ucm_chunks")
    manifest_path = str(Path(chroma_dir).parent / "manifest.json")

    max_related = args.max_related if args.max_related is not None else int(config.get("max_related", 5))
    min_score = args.min_score if args.min_score is not None else float(config.get("min_similarity_score", 0.58))

    manifest = JsonStateManifest(manifest_path)
    embeddings = OllamaEmbeddingProvider(model=config.get("embedding_model", "bge-m3"))
    cluster_index = ChromaClusterIndex(db_path=chroma_dir, collection_name=collection)

    with OllamaManager():
        service = RelatedNotesService(
            vault_dir=vault_dir,
            cluster_index=cluster_index,
            embeddings=embeddings,
            manifest=manifest,
            max_related=max_related,
            min_score=min_score,
            min_bridge_score=args.min_bridge_score,
            min_fallback_score=args.min_fallback_score,
        )
        if args.paths:
            counts = service.recalculate_for_paths(args.paths)
        elif args.only_changed:
            changed_paths = _find_changed_note_paths(Path(vault_dir), manifest)
            counts = service.recalculate_for_paths(changed_paths)
        else:
            counts = service.recalculate_all()

    print(
        f"Related links updated: {counts['updated']} updated, "
        f"{counts['skipped']} skipped, {counts['errors']} errors."
    )


if __name__ == "__main__":
    main()
