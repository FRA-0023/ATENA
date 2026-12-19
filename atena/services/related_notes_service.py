"""
Domain service for semantic `related` link calculation with cross-domain diversification.
Balances local cluster cohesion with interdisciplinary bridge discovery so the Obsidian
graph avoids echo-chamber clustering.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import frontmatter

from atena.adapters.logger import get_logger
from atena.adapters.obsidian_vault_storage import ObsidianVaultStorage
from atena.domain.ports import ClusterIndex, EmbeddingProvider, StateManifest, VaultStorage

logger = get_logger(__name__)

DEFAULT_MAX_RELATED: int = 3
DEFAULT_MIN_SCORE: float = 0.58
DEFAULT_MIN_BRIDGE_SCORE: float = 0.70
DEFAULT_MIN_FALLBACK_SCORE: float = 0.48

EXCLUDED_STEMS: frozenset[str] = frozenset({"000_Hub_Semantico", "Home"})
EXCLUDED_SUBPATHS: frozenset[str] = frozenset({"Knowledge/Categories"})


class RelatedNotesService:
    """Recomputes `related` links across the vault using diversified vector similarity."""

    def __init__(
        self,
        vault_dir: str | Path,
        cluster_index: ClusterIndex,
        embeddings: EmbeddingProvider,
        manifest: StateManifest,
        max_related: int = DEFAULT_MAX_RELATED,
        min_score: float = DEFAULT_MIN_SCORE,
        min_bridge_score: float | None = None,
        min_fallback_score: float | None = None,
        vault_storage: VaultStorage | None = None,
    ) -> None:
        self._vault_dir = Path(vault_dir)
        self._cluster_index = cluster_index
        self._embeddings = embeddings
        self._manifest = manifest
        self._max_related = max_related
        self._min_score = min_score
        self._min_bridge_score = (
            min_bridge_score if min_bridge_score is not None else max(min_score + 0.12, DEFAULT_MIN_BRIDGE_SCORE)
        )
        self._min_fallback_score = (
            DEFAULT_MIN_FALLBACK_SCORE if min_fallback_score is None else min_fallback_score
        )
        self._vault_storage = vault_storage or ObsidianVaultStorage(str(self._vault_dir))

    def _build_note_maps(
        self,
    ) -> tuple[dict[str, tuple[Path, list[str], float]], dict[str, set[str]]]:
        """Index vault notes into lookup maps for intra/cross-domain similarity scoring."""
        id_to_note: dict[str, tuple[Path, list[str], float]] = {}
        id_to_all_cats: dict[str, set[str]] = {}
        for p in self._vault_storage.iter_note_paths(exclude_hubs=True, exclude_categories=True):
            try:
                post, _ = self._vault_storage.read_post(p)
                ucm_id = post.get("id")
                if not ucm_id:
                    continue
                primary_domain = str(post.get("domain") or "").strip()
                raw_cats_field: Any = post.get("categories") or []
                raw_all_cats = [raw_cats_field] if isinstance(raw_cats_field, str) else list(raw_cats_field)
                if primary_domain:
                    cats = [primary_domain]
                    raw_all_cats.append(primary_domain)
                else:
                    cats = [str(c).replace("[[", "").replace("]]", "").strip() for c in raw_all_cats[:1]]
                weight = float(str(post.get("cognitive_weight", post.get("peso_cognitivo", 1.0))))
                if str(ucm_id) in id_to_note:
                    logger.warning("Duplicate id '%s' on '%s'; keeping earlier note.", ucm_id, p.name)
                    continue
                id_to_note[str(ucm_id)] = (p, cats, weight)
                id_to_all_cats[str(ucm_id)] = {
                    str(c).replace("[[", "").replace("]]", "").strip() for c in raw_all_cats if str(c).strip()
                }
            except Exception as err:
                logger.warning("Skipping '%s': %s", p.name, err)
        return id_to_note, id_to_all_cats

    def suggest_related_for_text(
        self,
        text: str,
        domain: str,
        categories: list[str] | None = None,
        exclude_ucm_id: str = "",
    ) -> list[str]:
        """Infer diversified `related` note stems for newly ingested content."""
        id_to_note, id_to_all_cats = self._build_note_maps()
        if not id_to_note:
            return []
        embedding = self._embeddings.embed(text[:3500])
        if not embedding:
            return []
        primary = [domain.strip()] if domain.strip() else []
        if exclude_ucm_id:
            all_cats = {str(c).replace("[[", "").replace("]]", "").strip() for c in (categories or []) if str(c).strip()}
            if domain.strip():
                all_cats.add(domain.strip())
            id_to_all_cats[exclude_ucm_id] = all_cats
        return self._find_diversified_related(
            current_ucm_id=exclude_ucm_id,
            embedding=embedding,
            current_categories=primary,
            id_to_note=id_to_note,
            all_categories_map=id_to_all_cats,
        )

    def recalculate_all(self) -> dict[str, int]:
        """Recompute `related` wikilinks for all indexed vault notes."""
        id_to_note, id_to_all_cats = self._build_note_maps()

        counts = {"updated": 0, "skipped": 0, "errors": 0}
        total_notes = len(id_to_note)

        for idx, (ucm_id, (path, categories, _weight)) in enumerate(id_to_note.items(), start=1):
            try:
                embedding = self._cluster_index.get_embedding(ucm_id)
                if not embedding:
                    text = path.read_text(encoding="utf-8", errors="ignore")
                    embedding = self._embeddings.embed(text[:3500])

                final_related = self._find_diversified_related(
                    current_ucm_id=ucm_id,
                    embedding=embedding,
                    current_categories=categories,
                    id_to_note=id_to_note,
                    all_categories_map=id_to_all_cats,
                )

                file_text = path.read_text(encoding="utf-8", errors="ignore")
                post = frontmatter.loads(file_text)
                old_links = post.get("related") or []
                new_links = [f"[[{r}]]" for r in final_related]

                state_changed = False
                if new_links:
                    if post.get("stato_consolidamento") == "alone":
                        post["stato_consolidamento"] = "nucleo"
                        state_changed = True
                    if post.get("consolidation_state") == "alone":
                        post["consolidation_state"] = "nucleo"
                        state_changed = True

                if new_links != old_links or state_changed:
                    if new_links:
                        post["related"] = new_links
                    else:
                        post.metadata.pop("related", None)
                    new_text = frontmatter.dumps(post, sort_keys=False)
                    path.write_text(new_text, encoding="utf-8")

                    # Sync manifest hash immediately so the next incremental sync skips this file
                    new_hash = self._manifest.compute_hash(new_text)
                    mtime_iso = datetime.fromtimestamp(path.stat().st_mtime).isoformat()
                    self._manifest.save_entry(
                        path.relative_to(self._vault_dir).as_posix(),
                        ucm_id,
                        new_hash,
                        mtime_iso,
                        status="indexed",
                    )
                    counts["updated"] += 1
                else:
                    counts["skipped"] += 1

            except Exception as err:
                logger.warning("Error processing '%s': %s", path.name, err)
                counts["errors"] += 1

            if idx % 10 == 0 or idx == total_notes:
                logger.info(
                    "RelatedLinks progress: %d/%d notes (%d updated, %d skipped, %d errors)",
                    idx,
                    total_notes,
                    counts["updated"],
                    counts["skipped"],
                    counts["errors"],
                )

        return counts

    def _find_diversified_related(
        self,
        current_ucm_id: str,
        embedding: list[float],
        current_categories: list[str],
        id_to_note: dict[str, tuple[Path, list[str], float]],
        all_categories_map: dict[str, set[str]] | None = None,
    ) -> list[str]:
        """
        Blend intra-domain neighbors with cross-domain bridge notes.
        Reserving bridge slots counteracts echo-chamber clustering and surfaces structural analogies.
        """
        top_k_requested = max(20, self._max_related * 3)
        raw_candidates = self._cluster_index.find_similar_notes(embedding, top_k=top_k_requested)

        intra_titles: list[str] = []
        cross_titles: list[str] = []
        fallback_intra: list[str] = []
        fallback_shared_cat: list[str] = []
        fallback_any: list[str] = []
        current_set = set(current_categories)
        cur_all_cats = (all_categories_map or {}).get(current_ucm_id, current_set)

        for cand_id, score in raw_candidates:
            if cand_id == current_ucm_id or cand_id not in id_to_note:
                continue

            cand_path, cand_cats, weight = id_to_note[cand_id]
            if cand_path.stem in EXCLUDED_STEMS:
                continue

            effective_score = score * weight
            same_domain = bool(current_set & set(cand_cats))
            cand_all_cats = (all_categories_map or {}).get(cand_id, set(cand_cats))
            if same_domain and effective_score >= self._min_fallback_score:
                fallback_intra.append(cand_path.stem)
            elif bool(cur_all_cats & cand_all_cats) and effective_score >= max(self._min_fallback_score, 0.52):
                fallback_shared_cat.append(cand_path.stem)
            elif effective_score >= max(self._min_fallback_score, 0.55):
                fallback_any.append(cand_path.stem)

            if effective_score < self._min_score:
                continue

            if same_domain:
                intra_titles.append(cand_path.stem)
            elif effective_score >= self._min_bridge_score:
                cross_titles.append(cand_path.stem)

        # Reserve up to 30% of slots (at least 1 when max_related >= 3) for cross-domain bridges
        bridge_quota = max(1, self._max_related // 3) if self._max_related >= 3 else 0
        selected_cross = cross_titles[:bridge_quota]
        intra_quota = self._max_related - len(selected_cross)
        selected_intra = intra_titles[:intra_quota]

        combined = selected_intra + selected_cross
        if len(combined) < self._max_related:
            remaining = self._max_related - len(combined)
            extra = [t for t in intra_titles[intra_quota:] + cross_titles[bridge_quota:] if t not in combined]
            combined.extend(extra[:remaining])

        if not combined:
            if fallback_intra:
                return [fallback_intra[0]]
            if fallback_shared_cat:
                return [fallback_shared_cat[0]]
            if fallback_any:
                return [fallback_any[0]]

        return combined[: self._max_related]
