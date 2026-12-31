"""
Obsidian VaultStorage implementation: reads and writes UCM Markdown files
with YAML frontmatter, preserving Obsidian Graph View wikilink formatting.
"""

from __future__ import annotations

import contextlib
import logging
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

import frontmatter

from atena.domain.entities import (
    UCM,
    ClusterProposal,
    ConsolidationState,
    NoteLifecycleState,
    ProposalState,
    Relation,
    RelationType,
)


class ObsidianVaultStorage:
    EXCLUDED_DIRS: frozenset[str] = frozenset({".obsidian", ".git", ".venv"})
    EXCLUDED_HUB_STEMS: frozenset[str] = frozenset(
        {"Home", "000_Hub_Semantico", "Vault_Health_Report"}
    )

    def __init__(self, vault_dir: str) -> None:
        self._vault_dir = Path(vault_dir)
        self._id_map: dict[str, Path] = {}
        self._stem_map: dict[str, Path] = {}
        self._stem_to_id: dict[str, str] = {}
        self._ucm_cache: dict[str, UCM] = {}
        self._tag_index: dict[str, set[str]] = {}
        self._indexed: bool = False
        self._all_ucm_cached: bool = False

    def invalidate_cache(self) -> None:
        """Clear in-memory UCM and tag caches so the next read rescans disk."""
        self._ucm_cache.clear()
        self._tag_index.clear()
        self._stem_to_id.clear()
        self._all_ucm_cached = False
        self._indexed = False

    def _index_ucm_in_memory(self, ucm: UCM, file: Path) -> None:
        """Keep in-memory lookup maps and tag index synchronized without re-walking disk."""
        self._id_map[ucm.id] = file
        stem_key = file.stem.lower()
        self._stem_map[stem_key] = file
        self._stem_to_id[stem_key] = ucm.id
        self._ucm_cache[ucm.id] = ucm

        for uids in self._tag_index.values():
            uids.discard(ucm.id)
        all_tags = set(ucm.topics) | set(ucm.generate_obsidian_tags())
        for tag in all_tags:
            clean_tag = str(tag).strip().lower()
            if clean_tag:
                self._tag_index.setdefault(clean_tag, set()).add(ucm.id)

    def _ensure_index(self, force_rescan: bool = False) -> None:
        if self._indexed and not force_rescan:
            return
        if not self._vault_dir.exists():
            self._indexed = True
            return

        for file in self.iter_note_paths(exclude_hubs=False, exclude_categories=False):
            stem = file.stem.lower()
            self._stem_map[stem] = file
            try:
                text = self._read_text_robust(file)
                post = frontmatter.loads(text)
                ucm_id = post.get("id")
                if ucm_id:
                    self._id_map[str(ucm_id)] = file
            except Exception:
                continue
        self._indexed = True

    @staticmethod
    def _read_text_robust(file: Path) -> str:
        """
        Try multiple UTF encodings because Windows tools (e.g. PowerShell redirection)
        occasionally emit UTF-16 with BOM instead of UTF-8.
        """
        raw = file.read_bytes()
        for encoding in ("utf-8-sig", "utf-16", "utf-8"):
            try:
                return raw.decode(encoding)
            except UnicodeDecodeError:
                continue
        raise ValueError(
            f"Unrecognized encoding for '{file}' (tried utf-8-sig, utf-16, utf-8)."
        )

    def _write_text_atomic(self, destination: Path, content: str) -> None:
        """Write via temp file + os.replace to prevent partial writes under OneDrive sync."""
        destination.parent.mkdir(parents=True, exist_ok=True)
        temp_file = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=str(destination.parent),
                delete=False,
                suffix=".tmp",
            ) as tf:
                temp_file = Path(tf.name)
                tf.write(content)
                tf.flush()
                os.fsync(tf.fileno())
            os.replace(temp_file, destination)
        except Exception as exc:
            logging.getLogger("ATENA.obsidian_vault_storage").warning(
                "Atomic replace failed for '%s' (%s); falling back to direct write.", destination, exc
            )
            destination.write_text(content, encoding="utf-8")
        finally:
            if temp_file and temp_file.exists():
                with contextlib.suppress(Exception):
                    temp_file.unlink()

    def read_raw_notes(self) -> list[tuple[str, str]]:
        return []

    def remove_raw(self, file_path: str) -> None:
        p = Path(file_path).resolve()
        vault_root = self._vault_dir.resolve()
        if not p.is_relative_to(vault_root):
            raise ValueError(f"Refusing to delete path outside vault directory: {file_path}")
        if p.exists():
            p.unlink()

    def save_ucm(self, ucm: UCM) -> None:
        """Persist a brand-new UCM using a human-readable filename inside its target folder."""
        post = self._to_post(ucm)
        target_dir = self._resolve_target_folder(ucm.cluster or ([ucm.domain] if ucm.domain else []))
        filename = self._unique_filename(target_dir, ucm.suggest_filename())
        destination = target_dir / f"{filename}.md"
        self._write_text_atomic(destination, frontmatter.dumps(post, sort_keys=False))
        ucm.raw_post = post
        self._index_ucm_in_memory(ucm, destination)

    def _resolve_target_folder(self, clusters: list[str]) -> Path:
        if not clusters:
            dest = self._vault_dir / "Knowledge" / "Appunti Random"
            dest.mkdir(parents=True, exist_ok=True)
            return dest

        primary = str(clusters[0]).replace("[[", "").replace("]]", "").strip()
        primary = re.sub(r'[\\/*?:"<>|]', "", primary).replace("..", "").strip()
        if not primary:
            dest = self._vault_dir / "Knowledge" / "Appunti Random"
            dest.mkdir(parents=True, exist_ok=True)
            return dest
        special_folders = {
            "Agents": self._vault_dir / "Knowledge" / "Agents",
            "Software & Agents": self._vault_dir / "Knowledge" / "Agents",
            "Marketing": self._vault_dir / "Knowledge" / "MARKETERS",
            "Marketing & Sales": self._vault_dir / "Knowledge" / "MARKETERS",
            "UNIMIB": self._vault_dir / "Knowledge" / "UNIMIB",
            "UNIBS": self._vault_dir / "Knowledge" / "UNIBS",
            "WebClips": self._vault_dir / "Knowledge" / "WebClips",
            "Mozi Advices": self._vault_dir / "Knowledge" / "Mozi Advices",
            "Reading List": self._vault_dir / "Knowledge" / "Reading List",
        }
        if primary in special_folders:
            dest = special_folders[primary]
            dest.mkdir(parents=True, exist_ok=True)
            return dest

        knowledge_dir = self._vault_dir / "Knowledge"
        if knowledge_dir.exists():
            for root, dirs, _ in os.walk(knowledge_dir, followlinks=False):
                dirs[:] = [d for d in dirs if not d.startswith(".")]
                for d in dirs:
                    if d.lower() == primary.lower():
                        return Path(root) / d

        dest = self._vault_dir / "Knowledge" / primary
        if not dest.resolve().is_relative_to(self._vault_dir.resolve()):
            dest = self._vault_dir / "Knowledge" / "Appunti Random"
        dest.mkdir(parents=True, exist_ok=True)
        return dest

    def _unique_filename(self, folder: Path, base_name: str) -> str:
        candidate = base_name
        counter = 2
        while (folder / f"{candidate}.md").exists() or (self._vault_dir / f"{candidate}.md").exists():
            candidate = f"{base_name}_{counter}"
            counter += 1
        return candidate

    @staticmethod
    def _to_wikilinks(items: list[str]) -> list[str]:
        return [
            f"[[{str(x).replace('[[', '').replace(']]', '').strip()}]]"
            for x in items
            if str(x).strip()
        ]

    @classmethod
    def _to_post(cls, ucm: UCM) -> frontmatter.Post:
        post = frontmatter.Post(content=ucm.content)
        # Human-facing ontology and graph fields at the top for Obsidian UX
        if ucm.domain:
            post["domain"] = ucm.domain
        if ucm.doc_type:
            post["type"] = ucm.doc_type
        if ucm.source_channel:
            post["source"] = ucm.source_channel

        post["categories"] = cls._to_wikilinks(ucm.cluster)
        if ucm.projects:
            post["projects"] = cls._to_wikilinks(ucm.projects)
        if ucm.courses:
            post["courses"] = cls._to_wikilinks(ucm.courses)
        if ucm.related:
            post["related"] = cls._to_wikilinks(ucm.related)
        if ucm.extends:
            post["extends"] = cls._to_wikilinks(ucm.extends)
        if ucm.contradicts:
            post["contradicts"] = cls._to_wikilinks(ucm.contradicts)
        if ucm.implements:
            post["implements"] = cls._to_wikilinks(ucm.implements)
        if ucm.prerequisite:
            post["prerequisite"] = cls._to_wikilinks(ucm.prerequisite)
        if ucm.derived_from:
            post["derived_from"] = cls._to_wikilinks(ucm.derived_from)
        if ucm.leads_to:
            post["leads_to"] = cls._to_wikilinks(ucm.leads_to)

        clean_topics = sorted(
            {
                re.sub(r"[^\w-]", "", str(t).strip().lstrip("#").lower().replace(" ", "-")).strip("-")
                for t in ucm.topics
                if str(t).strip()
            }
        )
        post["tags"] = [t for t in clean_topics if t]
        post["consolidation_state"] = ucm.consolidation_state.value
        post["proposal_state"] = ucm.proposal_state.value
        if ucm.relations:
            post["relations"] = [
                {"type": r.relation_type.value, "target": r.target_id} for r in ucm.relations
            ]
        else:
            post.metadata.pop("relations", None)
        if ucm.proposed_clusters:
            post["proposed_clusters"] = [
                {"cluster": p.cluster, "score": p.score} for p in ucm.proposed_clusters
            ]
        else:
            post.metadata.pop("proposed_clusters", None)
        # Keep infrastructure keys at the bottom of frontmatter
        post["origin"] = ucm.origin
        post["id"] = ucm.id
        post["timestamp"] = ucm.timestamp.isoformat()
        return post

    def _find_path_by_id(self, ucm_id: str) -> Path:
        if ucm_id in self._id_map and self._id_map[ucm_id].exists():
            return self._id_map[ucm_id]

        self._ensure_index(force_rescan=True)
        if ucm_id in self._id_map and self._id_map[ucm_id].exists():
            return self._id_map[ucm_id]

        raise FileNotFoundError(f"No UCM found in vault with id '{ucm_id}'.")

    def _parse_ucm_from_file(self, file: Path, post: frontmatter.Post | None = None) -> UCM:
        """Parse a Markdown note supporting both legacy Italian keys and new facet/typed-edge keys."""
        if post is None:
            post = frontmatter.loads(self._read_text_robust(file))

        ts = post.get("timestamp")
        if isinstance(ts, str):
            try:
                timestamp = datetime.fromisoformat(ts)
            except Exception:
                timestamp = datetime.fromtimestamp(file.stat().st_mtime)
        elif isinstance(ts, datetime):
            timestamp = ts
        else:
            timestamp = datetime.fromtimestamp(file.stat().st_mtime)

        def _parse_list(field_name: str) -> list[str]:
            val: Any = post.get(field_name) or []
            if isinstance(val, str):
                val = [val]
            return [str(v).replace("[[", "").replace("]]", "").strip() for v in val if str(v).strip()]

        categories_val = _parse_list("categories") or _parse_list("category") or _parse_list("cluster")

        cons_raw = str(
            post.get("consolidation_state") or post.get("stato_consolidamento") or ConsolidationState.ALONE.value
        )
        prop_raw = str(
            post.get("proposal_state") or post.get("stato_proposta") or ProposalState.CONFIRMED.value
        )
        origin_val = str(post.get("origin") or post.get("provenienza") or "obsidian-vault")

        relations_list: list[Relation] = []
        raw_rels: Any = post.get("relations") or post.get("relazioni") or []
        for r in raw_rels:
            if not isinstance(r, dict):
                continue
            r_type = r.get("type") or r.get("tipo")
            r_target = r.get("target")
            if r_type and r_target:
                try:
                    relations_list.append(Relation(relation_type=RelationType(r_type), target_id=str(r_target)))
                except ValueError:
                    continue

        raw_proposals: Any = post.get("proposed_clusters") or post.get("cluster_proposti") or []
        proposals: list[ClusterProposal] = []
        for p in raw_proposals:
            if isinstance(p, dict) and "cluster" in p and "score" in p:
                try:
                    proposals.append(ClusterProposal(cluster=str(p["cluster"]), score=float(p["score"])))
                except (TypeError, ValueError):
                    continue

        try:
            cons_state = ConsolidationState(cons_raw)
        except ValueError:
            cons_state = ConsolidationState.ALONE
        try:
            prop_state = ProposalState(prop_raw)
        except ValueError:
            prop_state = ProposalState.CONFIRMED

        raw_weight = post.get("cognitive_weight", post.get("peso_cognitivo", 1.0))
        try:
            cognitive_weight = float(str(raw_weight))
        except (TypeError, ValueError):
            cognitive_weight = 1.0

        life_raw = str(
            post.get("lifecycle_state") or post.get("stato_vita") or NoteLifecycleState.ACTIVE.value
        )
        try:
            lifecycle_state = NoteLifecycleState(life_raw)
        except ValueError:
            lifecycle_state = NoteLifecycleState.ACTIVE

        ucm_id = str(post.get("id") or file.stem)
        ucm = UCM(
            id=ucm_id,
            timestamp=timestamp,
            origin=origin_val,
            content=post.content,
            consolidation_state=cons_state,
            proposal_state=prop_state,
            domain=str(post.get("domain", "")),
            doc_type=str(post.get("type", "concept")),
            source_channel=str(post.get("source", "manual")),
            cluster=categories_val,
            projects=_parse_list("projects"),
            courses=_parse_list("courses"),
            related=_parse_list("related"),
            derived_from=_parse_list("derived_from"),
            leads_to=_parse_list("leads_to"),
            extends=_parse_list("extends"),
            contradicts=_parse_list("contradicts"),
            implements=_parse_list("implements"),
            prerequisite=_parse_list("prerequisite"),
            topics=_parse_list("tags"),
            proposed_clusters=proposals,
            relations=relations_list,
            cognitive_weight=cognitive_weight,
            lifecycle_state=lifecycle_state,
        )
        ucm.raw_post = post
        return ucm

    def load_ucm(self, ucm_id: str) -> UCM:
        if ucm_id in self._ucm_cache:
            return self._ucm_cache[ucm_id]
        path = self._find_path_by_id(ucm_id)
        ucm = self._parse_ucm_from_file(path)
        self._index_ucm_in_memory(ucm, path)
        return ucm

    def load_by_title(self, title_or_stem: str) -> UCM | None:
        self._ensure_index()
        clean = title_or_stem.replace("[[", "").replace("]]", "").strip()
        if clean.endswith(".md"):
            clean = clean[:-3]

        stem_key = clean.lower()
        cached_id = self._stem_to_id.get(stem_key)
        if cached_id and cached_id in self._ucm_cache:
            return self._ucm_cache[cached_id]

        file = self._stem_map.get(stem_key)
        if not file or not file.exists():
            self._ensure_index(force_rescan=True)
            file = self._stem_map.get(stem_key)

        if file and file.exists():
            try:
                ucm = self._parse_ucm_from_file(file)
                self._index_ucm_in_memory(ucm, file)
                return ucm
            except Exception:
                return None
        return None

    def update_ucm(self, ucm: UCM) -> None:
        path = self._find_path_by_id(ucm.id)
        post = self._to_post(ucm)
        if ucm.raw_post and isinstance(ucm.raw_post.metadata, dict):
            # Preserve custom tracking fields (notion_id, author, created, cognitive_weight)
            structured = dict(post.metadata)
            merged = dict(ucm.raw_post.metadata)
            merged.update(structured)
            post.metadata = merged
        self._write_text_atomic(path, frontmatter.dumps(post, sort_keys=False))
        ucm.raw_post = post
        self._index_ucm_in_memory(ucm, path)

    def search_notes_by_tag(self, tag: str) -> list[UCM]:
        if not self._all_ucm_cached:
            self.list_all_ucm()
        matching_ids = self._tag_index.get(tag.strip().lower(), set())
        return [self._ucm_cache[uid] for uid in matching_ids if uid in self._ucm_cache]

    def list_all_ucm(self, force_rescan: bool = False) -> list[UCM]:
        if self._all_ucm_cached and not force_rescan:
            return list(self._ucm_cache.values())

        if force_rescan:
            self.invalidate_cache()

        results: list[UCM] = []
        if not self._vault_dir.exists():
            self._indexed = True
            self._all_ucm_cached = True
            return results

        for file in self.iter_note_paths(exclude_hubs=False, exclude_categories=False):
            try:
                ucm = self._parse_ucm_from_file(file)
                self._index_ucm_in_memory(ucm, file)
                results.append(ucm)
            except Exception:
                continue
        self._indexed = True
        self._all_ucm_cached = True
        return results

    @property
    def vault_dir(self) -> Path:
        return self._vault_dir

    def iter_note_paths(
        self,
        exclude_hubs: bool = True,
        exclude_categories: bool = True,
    ) -> list[Path]:
        """Walk the vault directory with consistent hidden-dir, hub, and category exclusions."""
        if not self._vault_dir.exists():
            return []

        paths: list[Path] = []
        for root, dirs, files in os.walk(self._vault_dir, followlinks=False):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in self.EXCLUDED_DIRS]
            for f in files:
                if not f.endswith(".md"):
                    continue
                file_path = Path(root) / f
                rel_path = file_path.relative_to(self._vault_dir).as_posix()
                if exclude_hubs and (
                    file_path.stem in self.EXCLUDED_HUB_STEMS or rel_path == "Knowledge/log.md"
                ):
                    continue
                if exclude_categories and "Knowledge/Categories" in rel_path:
                    continue
                paths.append(file_path)
        return paths

    def read_post(self, file_path: Path) -> tuple[frontmatter.Post, str]:
        """Read a Markdown note with encoding fallback and parse its YAML frontmatter."""
        raw_text = self._read_text_robust(file_path)
        post = frontmatter.loads(raw_text)
        return post, raw_text

    def write_post(self, file_path: Path, post: frontmatter.Post) -> str:
        """Serialize frontmatter and write atomically inside the vault directory."""
        resolved = file_path.resolve()
        if not resolved.is_relative_to(self._vault_dir.resolve()):
            raise ValueError(f"Refusing to write path outside vault directory: {file_path}")
        rendered = frontmatter.dumps(post, sort_keys=False)
        self._write_text_atomic(file_path, rendered)
        return rendered
