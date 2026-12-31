"""
Note Lifecycle Service for ATENA.
Computes inbound link citations, detects inactivity windows, and applies cognitive
weight decay to unreferenced dormant or archived notes.
"""

from __future__ import annotations

import contextlib
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from atena.adapters.logger import get_logger
from atena.adapters.obsidian_vault_storage import ObsidianVaultStorage
from atena.domain.entities import UCM, NoteLifecycleState
from atena.domain.ports import ClusterIndex, StateManifest, VaultStorage

logger = get_logger(__name__)

EXCLUDED_STEMS: frozenset[str] = frozenset({"000_Hub_Semantico", "Home"})
EXCLUDED_SUBPATHS: frozenset[str] = frozenset({"Knowledge/Categories"})


@dataclass
class LifecycleReport:
    total: int = 0
    active: int = 0
    dormant: int = 0
    archived: int = 0
    updated: int = 0


class NoteLifecycleService:
    """Evaluates graph inbound links and inactivity to update note cognitive weights."""

    def __init__(
        self,
        vault_dir: str | Path,
        cluster_index: ClusterIndex,
        manifest: StateManifest,
        retention_inactivity_days: int = 90,
        weight_decay_factor: float = 0.3,
        vault_storage: VaultStorage | None = None,
    ) -> None:
        self._vault_dir = Path(vault_dir)
        self._cluster_index = cluster_index
        self._manifest = manifest
        self._retention_days = retention_inactivity_days
        self._decay_factor = weight_decay_factor
        self._vault_storage = vault_storage or ObsidianVaultStorage(str(self._vault_dir))

    def analyze_and_update_lifecycle(self) -> LifecycleReport:
        report = LifecycleReport()
        if not self._vault_dir.exists():
            return report

        note_map: dict[str, tuple[Path, Any, str]] = {}
        inbound_links: dict[str, int] = {}

        for p in self._vault_storage.iter_note_paths(exclude_hubs=True, exclude_categories=True):
            try:
                post, text = self._vault_storage.read_post(p)
                note_map[p.stem.lower()] = (p, post, text)

                # Count outbound wikilinks across frontmatter and body as inbound citations on targets
                targets: set[str] = set()
                for field_key in ("related", "projects", "courses", "extends", "contradicts", "implements", "prerequisite", "derived_from", "leads_to"):
                    vals: Any = post.get(field_key) or []
                    if isinstance(vals, str):
                        vals = [vals]
                    for v in vals:
                        clean = str(v).replace("[[", "").replace("]]", "").strip().lower()
                        if clean:
                            targets.add(clean)
                for match in re.findall(r"\[\[(.*?)\]\]", post.content):
                    clean = match.split("|")[0].strip().lower()
                    if clean:
                        targets.add(clean)

                for t in targets:
                    if t != p.stem.lower():
                        inbound_links[t] = inbound_links.get(t, 0) + 1
            except Exception as exc:
                logger.warning("Lifecycle scan skipped '%s': %s", p.name, exc)

        now = datetime.now()
        batch_fn = getattr(self._manifest, "batch", None)
        batch_ctx = batch_fn() if callable(batch_fn) else contextlib.nullcontext()
        with batch_ctx:
            for stem_lower, (path, post, _raw_text) in note_map.items():
                report.total += 1
                ucm_id = post.get("id")
                if not ucm_id:
                    continue

                ts_raw = post.get("timestamp")
                try:
                    last_dt = datetime.fromisoformat(str(ts_raw)) if ts_raw else datetime.fromtimestamp(path.stat().st_mtime)
                except Exception:
                    last_dt = datetime.fromtimestamp(path.stat().st_mtime)

                inactivity_days = max(0, (now - last_dt).days)
                inbound_count = inbound_links.get(stem_lower, 0)

                dummy = UCM(id=str(ucm_id), timestamp=last_dt, origin="vault", content="")
                new_weight, new_state = dummy.compute_weight_and_state(
                    inactivity_days=inactivity_days,
                    inbound_links_count=inbound_count,
                    inactivity_threshold_days=self._retention_days,
                    decay_factor=self._decay_factor,
                )

                if new_state == NoteLifecycleState.ACTIVE:
                    report.active += 1
                elif new_state == NoteLifecycleState.DORMANT:
                    report.dormant += 1
                else:
                    report.archived += 1

                old_weight = float(post.get("cognitive_weight", post.get("peso_cognitivo", 1.0)))
                old_state = str(post.get("lifecycle_state", post.get("stato_vita", NoteLifecycleState.ACTIVE.value)))

                if abs(old_weight - new_weight) > 1e-4 or old_state != new_state.value:
                    post["cognitive_weight"] = new_weight
                    post["lifecycle_state"] = new_state.value

                    tags = list(post.get("tags") or [])
                    if new_state == NoteLifecycleState.ARCHIVED and "archived" not in tags:
                        tags.append("archived")
                    elif new_state == NoteLifecycleState.ACTIVE and "archived" in tags:
                        tags.remove("archived")
                    if tags:
                        post["tags"] = tags

                    updated_text = self._vault_storage.write_post(path, post)

                    new_hash = self._manifest.compute_hash(updated_text)
                    mtime_iso = datetime.fromtimestamp(path.stat().st_mtime).isoformat()
                    self._manifest.save_entry(
                        path.relative_to(self._vault_dir).as_posix(),
                        str(ucm_id),
                        new_hash,
                        mtime_iso,
                        status="indexed",
                    )
                    self._cluster_index.update_metadata(
                        str(ucm_id),
                        {"peso": new_weight, "stato_vita": new_state.value},
                    )
                    report.updated += 1

        return report
