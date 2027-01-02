"""Entry point for incremental Vault synchronization and chunked vector indexing."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from atena.adapters.chroma_cluster_index import ChromaClusterIndex
from atena.adapters.json_state_manifest import JsonStateManifest
from atena.adapters.logger import get_logger
from atena.adapters.ollama_embeddings import OllamaEmbeddingProvider
from atena.adapters.ollama_lifecycle import OllamaManager
from atena.config import load_config
from atena.services.linter_service import LinterService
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
        if sys.platform == "win32":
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
                if sys.platform == "win32":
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
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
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


def _prune_old_backups(data_dir: Path, keep: int = 3) -> None:
    """Keep only the most recent backup archives/folders inside data_dir."""
    if not data_dir.exists():
        return
    backups = sorted(
        (
            p
            for p in data_dir.iterdir()
            if (p.suffix == ".zip" and "backup" in p.name.lower())
            or p.name.endswith(".bak")
            or ".bak_" in p.name
            or "_backup_" in p.name
        ),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for old in backups[keep:]:
        try:
            if old.is_dir():
                shutil.rmtree(old)
            else:
                old.unlink()
            logger.info("Garbage collector removed old backup: %s", old.name)
        except OSError as exc:
            logger.warning("Failed to remove old backup %s: %s", old.name, exc)


def _run_daily_health_maintenance(
    vault_dir: str,
    data_dir: Path,
    related_service: RelatedNotesService | None = None,
) -> None:
    """Run LinterService once per day inside sync, auto-healing deterministic issues before saving the report."""
    stamp_path = data_dir / "last_freshness_audit.txt"
    today_iso = date.today().isoformat()
    if stamp_path.exists() and stamp_path.read_text(encoding="utf-8").strip() == today_iso:
        return

    linter = LinterService(vault_dir=vault_dir)
    initial_report = linter.run_audit(min_dangling_citations=3)
    heal_summary = linter.heal(
        report=initial_report,
        related_notes_service=related_service,
        topic_hub_threshold=10,
    )
    if heal_summary.topic_hubs_created or heal_summary.orphans_linked:
        logger.info(
            "Active vault healing applied: %d topic hubs created, %d/%d orphan notes linked.",
            len(heal_summary.topic_hubs_created),
            heal_summary.orphans_linked,
            heal_summary.orphans_attempted,
        )

    final_report = linter.run_audit(min_dangling_citations=3)
    report_path = linter.save_report(final_report)
    stamp_path.write_text(today_iso, encoding="utf-8")

    if final_report.freshness_issues:
        for fi in final_report.freshness_issues:
            logger.warning("Freshness alert [%s] %s: %s", fi.volatility, fi.file_name, fi.issue)
    logger.info(
        "Daily health maintenance saved to %s (%d freshness issues, %d decision issues, %d orphans).",
        report_path,
        len(final_report.freshness_issues),
        len(final_report.decision_issues),
        len(final_report.orphan_notes),
    )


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
        report = None
        try:
            with OllamaManager() as ollama:
                if not ollama.is_ready:
                    logger.warning(
                        "Skipping embedding sync because Ollama is not ready (%s).",
                        ollama.skip_reason,
                    )
                    _run_daily_health_maintenance(vault_dir, data_dir, related_service=None)
                else:
                    logger.info("OllamaManager ready, starting VaultSyncService.")
                    service = VaultSyncService(
                        vault_dir=vault_dir,
                        manifest=manifest,
                        embeddings=embeddings,
                        cluster_index=cluster_index,
                        llm=llm,
                    )
                    report = service.sync_vault()
                    related_service = RelatedNotesService(
                        vault_dir=vault_dir,
                        cluster_index=cluster_index,
                        embeddings=embeddings,
                        manifest=manifest,
                        max_related=int(config.get("max_related", 5)),
                        min_score=float(config.get("min_similarity_score", 0.58)),
                        llm_provider=llm,
                    )
                    if report.body_changed_paths:
                        eligible_paths = [
                            p for p in report.body_changed_paths if "Knowledge/Topics" not in Path(p).as_posix()
                        ]
                        if eligible_paths:
                            rel_counts = related_service.recalculate_for_paths(eligible_paths)
                            logger.info(
                                "Related links refreshed for %d body-changed notes: %d updated, %d skipped, %d errors.",
                                len(eligible_paths),
                                rel_counts["updated"],
                                rel_counts["skipped"],
                                rel_counts["errors"],
                            )
                    _run_daily_health_maintenance(vault_dir, data_dir, related_service=related_service)
        finally:
            _prune_old_backups(data_dir, keep=3)

        if report is not None:
            print(
                f"Sync complete: {report.total_checked} checked, "
                f"{report.unchanged} unchanged, {report.updated} updated, {report.removed} removed."
            )


if __name__ == "__main__":
    main()
