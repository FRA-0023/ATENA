"""Entry point for batch vault migration to orthogonal facets and chunked ChromaDB."""

from __future__ import annotations

from pathlib import Path

from atena.adapters.chroma_cluster_index import ChromaClusterIndex
from atena.adapters.json_state_manifest import JsonStateManifest
from atena.adapters.ollama_embeddings import OllamaEmbeddingProvider
from atena.adapters.ollama_lifecycle import OllamaManager
from atena.config import load_config
from atena.services.migration_service import MigrationService


def main() -> None:
    config = load_config()
    vault_dir = config["vault_dir"]
    chroma_dir = config["chroma_dir"]
    collection = config.get("chroma_collection", "ucm_chunks")
    manifest_path = str(Path(chroma_dir).parent / "manifest.json")

    manifest = JsonStateManifest(manifest_path)
    embeddings = OllamaEmbeddingProvider(model=config.get("embedding_model", "bge-m3"))
    cluster_index = ChromaClusterIndex(db_path=chroma_dir, collection_name=collection)

    with OllamaManager():
        service = MigrationService(
            vault_dir=vault_dir,
            manifest=manifest,
            embeddings=embeddings,
            cluster_index=cluster_index,
        )
        report = service.migrate_vault()

    print(
        f"Migration complete: {report.total_found} found, "
        f"{report.normalized} normalized, {report.indexed} indexed, {report.errors} errors."
    )


if __name__ == "__main__":
    main()
