"""Entry point for incremental Vault synchronization and chunked vector indexing."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from atena.adapters.chroma_cluster_index import ChromaClusterIndex
from atena.adapters.json_state_manifest import JsonStateManifest
from atena.adapters.logger import get_logger
from atena.adapters.ollama_embeddings import OllamaEmbeddingProvider
from atena.adapters.ollama_lifecycle import OllamaManager
from atena.config import load_config
from atena.services.related_notes_service import RelatedNotesService
from atena.services.sync_service import VaultSyncService

logger = get_logger("sync_vault")


@contextmanager
def _single_instance_lock(lock_path: Path) -> Iterator[bool]:
    """Acquire a non-blocking OS file lock so overlapping scheduler runs exit cleanly."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("a+b")
    locked = False
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        locked = True
    except OSError:
        handle.close()
        yield False
        return

    try:
        yield True
    finally:
        if locked:
            try:
                if os.name == "nt":
                    import msvcrt

                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        handle.close()


def _sync_notion_sources(vault_dir: str) -> None:
    """Pull updated Notion pages before vault indexing when an external connector is configured."""
    raw_connector_dir = os.getenv("OBSIDIAN_CONNECTOR_DIR", "").strip()
    if not raw_connector_dir:
        return
    connector_dir = Path(raw_connector_dir)
    notion_script = connector_dir / "notion_sync.py"
    env_file = connector_dir / ".env"
    if not notion_script.exists() or not env_file.exists():
        return

    python_bin = shutil.which("python") or sys.executable
    target_override = os.getenv("NOTION_SYNC_TARGET_DIR", "").strip()
    target_dir = Path(target_override) if target_override else Path(vault_dir) / "Knowledge" / "Inbox"
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        res = subprocess.run(
            [
                python_bin,
                str(notion_script),
                "--env-file",
                str(env_file),
                "--target-dir",
                str(target_dir),
                "--update-content",
            ],
            cwd=str(connector_dir),
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
            creationflags=creationflags,
        )
        if res.returncode == 0:
            logger.info("Notion pre-sync completed successfully.")
        else:
            logger.warning("Notion pre-sync exited with code %s: %s", res.returncode, res.stderr.strip()[:300])
    except Exception as exc:
        logger.warning("Notion pre-sync skipped (%s).", exc)


def main() -> None:
    config = load_config()
    vault_dir = config["vault_dir"]
    chroma_dir = config["chroma_dir"]
    collection = config.get("chroma_collection", "ucm_chunks")
    data_dir = Path(chroma_dir).parent
    manifest_path = str(data_dir / "manifest.json")
    lock_path = data_dir / "sync_vault.lock"

    with _single_instance_lock(lock_path) as acquired:
        if not acquired:
            logger.info("Another sync_vault instance is already running; skipping this run.")
            return

        _sync_notion_sources(vault_dir)

        manifest = JsonStateManifest(manifest_path)
        embeddings = OllamaEmbeddingProvider(model=config.get("embedding_model", "bge-m3"))
        cluster_index = ChromaClusterIndex(db_path=chroma_dir, collection_name=collection)

        llm = None
        if os.getenv("GEMINI_API_KEY"):
            try:
                from atena.adapters.gemini_llm import GeminiLLMAdapter

                llm = GeminiLLMAdapter(
                    model_name=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
                    min_interval_seconds=4.2,
                )
            except Exception as exc:
                logger.warning("Gemini tie-breaker disabled for sync_vault (%s).", exc)

        logger.info("Initializing sync_vault (loading Ollama and ChromaDB)...")
        with OllamaManager():
            logger.info("OllamaManager ready, starting VaultSyncService.")
            service = VaultSyncService(
                vault_dir=vault_dir,
                manifest=manifest,
                embeddings=embeddings,
                cluster_index=cluster_index,
                llm=llm,
            )
            report = service.sync_vault()
            if report.updated > 0 or report.removed > 0:
                related_service = RelatedNotesService(
                    vault_dir=vault_dir,
                    cluster_index=cluster_index,
                    embeddings=embeddings,
                    manifest=manifest,
                    max_related=int(config.get("max_related", 3)),
                    min_score=float(config.get("min_similarity_score", 0.58)),
                    llm_provider=llm,
                )
                rel_counts = related_service.recalculate_all()
                logger.info(
                    "Related links refreshed: %d updated, %d skipped, %d errors.",
                    rel_counts["updated"],
                    rel_counts["skipped"],
                    rel_counts["errors"],
                )

        print(
            f"Sync complete: {report.total_checked} checked, "
            f"{report.unchanged} unchanged, {report.updated} updated, {report.removed} removed."
        )


if __name__ == "__main__":
    main()
