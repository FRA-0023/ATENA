"""
Batch Migration & Normalization Service for ATENA.
Migrates existing Vault notes to the closed facet schema (`domain`, `type`, `source`),
assigns UCM IDs where missing, and indexes Parent-Child chunks into the fresh vector DB.
"""

from __future__ import annotations

import contextlib
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import frontmatter

from atena.adapters.json_state_manifest import JsonStateManifest
from atena.adapters.logger import get_logger
from atena.adapters.obsidian_vault_storage import ObsidianVaultStorage
from atena.domain.ports import ClusterIndex, EmbeddingProvider, VaultStorage
from atena.services.chunking_service import ChunkingService
from atena.services.taxonomy_service import TaxonomyService

logger = get_logger("MigrationService")


@dataclass
class MigrationReport:
    total_found: int = 0
    normalized: int = 0
    indexed: int = 0
    errors: int = 0


class MigrationService:
    """Normalizes vault frontmatter to orthogonal facets and rebuilds the chunked vector index."""

    def __init__(
        self,
        vault_dir: str,
        manifest: JsonStateManifest,
        embeddings: EmbeddingProvider,
        cluster_index: ClusterIndex,
        chunker: ChunkingService | None = None,
        taxonomy: TaxonomyService | None = None,
        vault_storage: VaultStorage | None = None,
    ) -> None:
        self._vault_dir = Path(vault_dir)
        self._manifest = manifest
        self._embeddings = embeddings
        self._cluster_index = cluster_index
        self._chunker = chunker or ChunkingService()
        self._taxonomy = taxonomy or TaxonomyService()
        self._vault_storage = vault_storage or ObsidianVaultStorage(vault_dir)

    def migrate_vault(self) -> MigrationReport:
        report = MigrationReport()
        if not self._vault_dir.exists():
            return report

        batch_fn = getattr(self._manifest, "batch", None)
        batch_ctx = batch_fn() if callable(batch_fn) else contextlib.nullcontext()
        with batch_ctx:
            for file_path in self._vault_storage.iter_note_paths(exclude_hubs=True, exclude_categories=True):
                rel_path = file_path.relative_to(self._vault_dir).as_posix()
                report.total_found += 1
                try:
                    try:
                        post, raw_text = self._vault_storage.read_post(file_path)
                    except Exception:
                        raw_text = ObsidianVaultStorage._read_text_robust(file_path)
                        post = frontmatter.Post(content=raw_text)

                    ucm_id = str(post.get("id") or f"ucm-legacy-{uuid.uuid4().hex[:8]}")
                    raw_cats = post.get("categories") or post.get("category") or post.get("cluster") or []
                    if isinstance(raw_cats, str):
                        raw_cats = [raw_cats]

                    rel_parents = [
                        p.name
                        for p in file_path.parents
                        if p != self._vault_dir and p.name not in ("Knowledge", "Knowledge Base")
                    ]

                    raw_cats_val: Any = raw_cats
                    raw_cats_list: list[str] = [raw_cats_val] if isinstance(raw_cats_val, str) else list(raw_cats_val)
                    facets = self._taxonomy.infer_facets(post.content, raw_cats_list, rel_parents)
                    post["domain"] = facets.domain
                    post["type"] = facets.doc_type
                    post["source"] = facets.source_channel
                    post["categories"] = [f"[[{c}]]" for c in facets.categories]
                    post["id"] = ucm_id
                    if "timestamp" not in post.metadata:
                        post["timestamp"] = datetime.fromtimestamp(file_path.stat().st_mtime).isoformat()
                    if "origin" not in post.metadata:
                        post["origin"] = post.get("provenienza", "obsidian-vault")

                    updated_text = frontmatter.dumps(post, sort_keys=False)
                    if updated_text != raw_text:
                        self._vault_storage.write_post(file_path, post)
                        report.normalized += 1
                        raw_text = updated_text

                    chunks = self._chunker.split_note(
                        ucm_id=ucm_id,
                        title=file_path.stem,
                        markdown_content=post.content,
                        metadata={"domain": facets.domain, "type": facets.doc_type},
                    )
                    if chunks:
                        # Truncate chunk text to 1500 chars (~350 tokens) to guarantee safety under Ollama context limits
                        chunk_texts = [c.content[:1500] for c in chunks]
                        if callable(getattr(type(self._embeddings), "embed_batch", None)):
                            chunk_embeddings = self._embeddings.embed_batch(chunk_texts)  # type: ignore[attr-defined]
                        else:
                            chunk_embeddings = [self._embeddings.embed(t) for t in chunk_texts]
                        if hasattr(self._cluster_index, "remove_by_ucm"):
                            self._cluster_index.remove_by_ucm(ucm_id)
                        if hasattr(self._cluster_index, "register_chunks"):
                            self._cluster_index.register_chunks(chunks, chunk_embeddings)
                        else:
                            self._cluster_index.register(ucm_id, chunk_embeddings[0], facets.categories)
                        report.indexed += 1

                    content_hash = self._manifest.compute_hash(raw_text)
                    mtime = datetime.fromtimestamp(file_path.stat().st_mtime).isoformat()
                    self._manifest.save_entry(rel_path, ucm_id, content_hash, mtime, status="indexed")

                except Exception as exc:
                    logger.error("Migration failed for %s: %s", rel_path, exc)
                    report.errors += 1

        return report
