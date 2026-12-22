"""
Domain service for semantic `related` link calculation with cross-domain diversification.
Balances local cluster cohesion with interdisciplinary bridge discovery so the Obsidian
graph avoids echo-chamber clustering.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import frontmatter

from atena.adapters.logger import get_logger
from atena.adapters.obsidian_vault_storage import ObsidianVaultStorage
from atena.domain.ports import ClusterIndex, EmbeddingProvider, LLMProvider, StateManifest, VaultStorage

logger = get_logger(__name__)

DEFAULT_MAX_RELATED: int = 3
DEFAULT_MIN_SCORE: float = 0.58
DEFAULT_MIN_BRIDGE_SCORE: float = 0.70
DEFAULT_MIN_FALLBACK_SCORE: float = 0.48
DEFAULT_MAX_PER_SERIES: int = 2
DEFAULT_RELATIVE_GAP: float = 0.12

EXCLUDED_STEMS: frozenset[str] = frozenset({"000_Hub_Semantico", "Home"})
EXCLUDED_SUBPATHS: frozenset[str] = frozenset({"Knowledge/Categories"})


def _series_key(stem: str) -> str:
    """Group numbered multi-part series (e.g. 'Series Name - 01 ...') under one cap key."""
    parts = [p.strip() for p in stem.split(" - ") if p.strip()]
    if len(parts) >= 3:
        return " - ".join(parts[:2]).lower()
    if len(parts) == 2 and any(ch.isdigit() for ch in parts[1][:4]):
        return parts[0].lower()
    return stem.lower()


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
        llm_provider: LLMProvider | None = None,
        max_per_series: int | None = None,
        relative_gap: float = DEFAULT_RELATIVE_GAP,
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
        self._llm_provider = llm_provider
        # Soft series cap applies only in vector-only mode; LLM verification decides semantic validity directly.
        self._max_per_series = max_per_series
        self._relative_gap = relative_gap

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
                if post.get("related_locked"):
                    counts["skipped"] += 1
                    continue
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

        # Reserve up to 30% of slots (at least 1 when max_related >= 3) for cross-domain bridges.
        series_counts: dict[str, int] = {}
        active_cap = self._max_per_series

        def _take_candidates(candidates: list[str], limit: int, already: list[str]) -> list[str]:
            picked: list[str] = []
            for title in candidates:
                if len(picked) >= limit:
                    break
                if title in already or title in picked:
                    continue
                if active_cap is not None:
                    key = _series_key(title)
                    if series_counts.get(key, 0) >= active_cap:
                        continue
                    series_counts[key] = series_counts.get(key, 0) + 1
                picked.append(title)
            return picked

        # Adaptive gap filter drops weak trailing matches relative to the note's strongest neighbor.
        # Exclude self-match (score 1.0) so floor is anchored to real candidate neighbors.
        score_map: dict[str, float] = {}
        for cand_id, score in raw_candidates:
            if cand_id != current_ucm_id and cand_id in id_to_note:
                score_map[id_to_note[cand_id][0].stem] = score * id_to_note[cand_id][2]
        if score_map:
            best_score = max(score_map.values())
            floor = best_score - self._relative_gap
            intra_titles = [t for t in intra_titles if score_map.get(t, 0.0) >= floor]
            cross_titles = [t for t in cross_titles if score_map.get(t, 0.0) >= floor]

        if self._llm_provider is not None and (intra_titles or cross_titles):
            pool = list(dict.fromkeys(intra_titles + cross_titles))[: max(self._max_related * 2, 6)]
            verified = self._verify_candidates_with_llm(current_ucm_id, pool, id_to_note)
            if verified is not None:
                intra_titles = [t for t in intra_titles if t in verified]
                cross_titles = [t for t in cross_titles if t in verified]

        bridge_quota = max(1, self._max_related // 3) if self._max_related >= 3 else 0
        selected_cross = _take_candidates(cross_titles, bridge_quota, [])
        intra_quota = self._max_related - len(selected_cross)
        selected_intra = _take_candidates(intra_titles, intra_quota, selected_cross)

        combined = selected_intra + selected_cross
        if len(combined) < self._max_related:
            remaining = self._max_related - len(combined)
            combined.extend(_take_candidates(intra_titles + cross_titles, remaining, combined))

        if not combined and self._llm_provider is None:
            if fallback_intra:
                return [fallback_intra[0]]
            if fallback_shared_cat:
                return [fallback_shared_cat[0]]
            if fallback_any:
                return [fallback_any[0]]

        return combined[: self._max_related]

    def _verify_candidates_with_llm(
        self,
        current_ucm_id: str,
        candidate_stems: list[str],
        id_to_note: dict[str, tuple[Path, list[str], float]],
    ) -> set[str] | None:
        """Ask the LLM which candidate pairs share a real conceptual or methodological link."""
        src_entry = id_to_note.get(current_ucm_id)
        if not src_entry or self._llm_provider is None or not candidate_stems:
            return None
        stem_to_path = {path.stem: path for path, _cats, _w in id_to_note.values()}
        try:
            src_body = src_entry[0].read_text(encoding="utf-8", errors="ignore")[:900]
        except OSError:
            return None

        blocks: list[str] = []
        valid_indices: dict[str, str] = {}
        for idx, stem in enumerate(candidate_stems, start=1):
            c_path = stem_to_path.get(stem)
            snippet = ""
            if c_path is not None:
                try:
                    snippet = c_path.read_text(encoding="utf-8", errors="ignore")[:350]
                except OSError:
                    snippet = ""
            valid_indices[str(idx)] = stem
            blocks.append(f"[{idx}] {stem}: {snippet}")

        prompt = (
            f"Note A ({src_entry[0].stem}):\n{src_body}\n\n"
            "Select ONLY the numbered candidates that share a substantive methodological, "
            "algorithmic, or conceptual connection with Note A (exclude tangential keyword overlap).\n"
            'Return ONLY JSON: {"keep": [1, 3]}\n\n'
            "Candidates:\n" + "\n\n".join(blocks)
        )
        try:
            raw = self._llm_provider.generate(prompt=prompt)
            if "{" not in raw or "}" not in raw:
                return None
            data = json.loads(raw[raw.find("{") : raw.rfind("}") + 1])
            keep_ids = data.get("keep")
            if not isinstance(keep_ids, list):
                return None
            return {valid_indices[str(i)] for i in keep_ids if str(i) in valid_indices}
        except Exception as exc:
            logger.warning("LLM related-pair verification skipped for '%s': %s", current_ucm_id, exc)
            return None
