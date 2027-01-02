"""
Incremental Vault Synchronization Service (Phase 3).
Tracks SHA-256 content hashes to skip unchanged files, updates Parent-Child
chunk embeddings in ChromaDB, normalizes facet metadata, and regenerates Obsidian Hubs.
"""

from __future__ import annotations

import contextlib
import json
import re
import uuid
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import frontmatter

from atena.adapters.json_state_manifest import JsonStateManifest
from atena.adapters.logger import get_logger
from atena.adapters.obsidian_vault_storage import ObsidianVaultStorage
from atena.domain.ports import ClusterIndex, EmbeddingProvider, LLMProvider, VaultStorage
from atena.services.chunking_service import ChunkingService
from atena.services.taxonomy_service import TaxonomyService

logger = get_logger("VaultSyncService")

EXCLUDED_FRONTMATTER_KEYS: frozenset[str] = frozenset(
    {
        "domain", "type", "source",
        "categories", "category", "cluster", "projects", "courses", "related",
        "extends", "contradicts", "implements", "prerequisite",
        "derived_from", "leads_to",
        "tags", "id", "timestamp", "provenienza", "origin",
        "stato_consolidamento", "stato_proposta", "relazioni", "cluster_proposti",
        "consolidation_state", "proposal_state", "relations", "proposed_clusters",
        "fingerprint", "cssclasses", "Exam", "exam", "materials", "Materials",
        "cssclass", "aliases", "banner",
    }
)


@dataclass
class SyncReport:
    total_checked: int = 0
    unchanged: int = 0
    updated: int = 0
    removed: int = 0
    updated_paths: list[str] = field(default_factory=list)
    body_changed_paths: list[str] = field(default_factory=list)


class VaultSyncService:
    """Keeps Obsidian Markdown files, manifest hashes, and chunked vector indices synchronized."""

    def __init__(
        self,
        vault_dir: str,
        manifest: JsonStateManifest,
        embeddings: EmbeddingProvider,
        cluster_index: ClusterIndex,
        chunker: ChunkingService | None = None,
        taxonomy: TaxonomyService | None = None,
        vault_storage: VaultStorage | None = None,
        llm: LLMProvider | None = None,
    ) -> None:
        self._vault_dir = Path(vault_dir)
        self._manifest = manifest
        self._embeddings = embeddings
        self._cluster_index = cluster_index
        self._chunker = chunker or ChunkingService()
        self._taxonomy = taxonomy or TaxonomyService()
        self._vault_storage = vault_storage or ObsidianVaultStorage(vault_dir)
        self._llm = llm

    def sync_vault(self) -> SyncReport:
        report = SyncReport()
        files_on_disk: set[str] = set()
        category_map: dict[str, set[str]] = {}
        log_entries: list[str] = []

        if not self._vault_dir.exists():
            logger.warning("Vault directory does not exist: %s", self._vault_dir)
            return report

        logger.info("Starting vault sync in %s", self._vault_dir)

        for file_path in self._vault_storage.iter_note_paths(exclude_hubs=True, exclude_categories=False):
            rel_path = file_path.relative_to(self._vault_dir).as_posix()
            if "Knowledge/Topics" in rel_path:
                continue
            files_on_disk.add(rel_path)
            report.total_checked += 1

            try:
                stat = file_path.stat()
            except OSError as exc:
                logger.warning("Skipping inaccessible file %s: %s", rel_path, exc)
                files_on_disk.discard(rel_path)
                continue
            entry = self._manifest.get_entry(rel_path)
            if (
                entry
                and entry.get("mtime_ns") == stat.st_mtime_ns
                and entry.get("file_size") == stat.st_size
                and "categories" in entry
            ):
                if "Knowledge/Categories" not in rel_path:
                    for cat in entry["categories"]:
                        if cat and cat not in ("Categories", "Knowledge"):
                            category_map.setdefault(cat, set()).add(file_path.stem)
                report.unchanged += 1
                continue

            try:
                post, raw_text = self._vault_storage.read_post(file_path)
            except Exception as exc:
                logger.error("Failed reading/parsing YAML in %s: %s", rel_path, exc)
                continue

            raw_cats_val: Any = post.get("categories") or post.get("category") or post.get("cluster") or []
            raw_cats: list[str] = [raw_cats_val] if isinstance(raw_cats_val, str) else list(raw_cats_val)

            rel_parents = [
                p.name
                for p in file_path.parents
                if p != self._vault_dir and p.name not in ("Knowledge", "Knowledge Base")
            ]

            explicit_domain = str(post.get("domain") or "").strip() or None
            domain_locked = bool(
                post.get("domain_locked") or str(post.get("proposal_state") or "").strip().lower() == "confermata"
            )
            facets = self._taxonomy.infer_facets(
                post.content,
                raw_cats,
                rel_parents,
                llm=self._llm,
                explicit_domain=explicit_domain,
                embedding_provider=self._embeddings,
                cluster_index=self._cluster_index,
                domain_locked=domain_locked,
            )
            if "Knowledge/Categories" in rel_path:
                hub_domain = self._taxonomy.normalize_categories([file_path.stem], [])[0]
                facets = replace(facets, domain=hub_domain, doc_type="hub", categories=["Categories"])
            cat_pure = facets.categories
            if "Knowledge/Categories" not in rel_path:
                for cat in cat_pure:
                    if cat and cat not in ("Categories", "Knowledge"):
                        category_map.setdefault(cat, set()).add(file_path.stem)

            cleaned_body_preview = self._strip_inline_hashtags(post.content, rel_path)
            body_hash = self._manifest.compute_hash(cleaned_body_preview.strip())
            content_hash = self._manifest.compute_hash(raw_text)
            if entry and entry.get("content_hash") == content_hash:
                mtime = datetime.fromtimestamp(stat.st_mtime).isoformat()
                self._manifest.save_entry(
                    rel_path,
                    str(entry.get("ucm_id") or post.get("id") or ""),
                    content_hash,
                    mtime,
                    status="indexed",
                    file_size=stat.st_size,
                    mtime_ns=stat.st_mtime_ns,
                    categories=cat_pure,
                    body_hash=body_hash,
                )
                report.unchanged += 1
                continue

            body_unchanged = bool(entry and entry.get("body_hash") == body_hash)

            ucm_id = str(post.get("id") or f"ucm-vault-{uuid.uuid4().hex[:8]}")

            projects_pure, courses_pure = self._taxonomy.extract_projects_and_courses(
                rel_parents,
                list(post.metadata.get("projects") or []),  # type: ignore[arg-type]
                list(post.metadata.get("courses") or []),  # type: ignore[arg-type]
            )

            related_raw: Any = post.metadata.get("related") or []
            if isinstance(related_raw, str):
                related_raw = [related_raw]
            related_pure = [
                str(r).replace("[[", "").replace("]]", "").strip()
                for r in related_raw
                if str(r).strip()
            ]

            inline_structural = self._extract_inline_structural_tags(post.content)
            raw_existing_tags: Any = post.metadata.get("tags")
            system_tags = self._build_system_tags(
                rel_path=rel_path,
                rel_parents=rel_parents,
                courses=courses_pure,
                projects=projects_pure,
                doc_type=facets.doc_type,
                existing_tags=raw_existing_tags,
                extra_tags=inline_structural,
            )

            timestamp_val = (
                post.get("timestamp")
                or datetime.fromtimestamp(file_path.stat().st_mtime).isoformat()
            )
            origin_val = post.get("origin") or post.get("provenienza") or "obsidian-vault"

            new_metadata: dict = {
                "domain": facets.domain,
                "type": facets.doc_type,
                "source": facets.source_channel,
                "categories": [f"[[{c}]]" for c in cat_pure],
            }
            if projects_pure:
                new_metadata["projects"] = [f"[[{p}]]" for p in projects_pure]
            if courses_pure:
                new_metadata["courses"] = [f"[[{c}]]" for c in courses_pure]
            if related_pure:
                new_metadata["related"] = [f"[[{r}]]" for r in related_pure]

            for edge_key in ("extends", "contradicts", "implements", "prerequisite", "derived_from", "leads_to"):
                if edge_key in post.metadata and post.metadata[edge_key]:
                    new_metadata[edge_key] = post.metadata[edge_key]

            if system_tags:
                new_metadata["tags"] = system_tags

            for state_key in (
                "consolidation_state", "proposal_state", "relations", "proposed_clusters",
                "stato_consolidamento", "stato_proposta", "relazioni", "cluster_proposti",
            ):
                if state_key in post.metadata:
                    new_metadata[state_key] = post.metadata[state_key]

            for k, v in post.metadata.items():
                if k not in EXCLUDED_FRONTMATTER_KEYS:
                    new_metadata[k] = v

            if (
                rel_path.startswith("Knowledge/")
                and "Knowledge/Categories" not in rel_path
                and not new_metadata.get("volatility")
            ):
                vol_fields = self._classify_volatility(
                    title=file_path.stem,
                    rel_path=rel_path,
                    domain=facets.domain,
                    body=cleaned_body_preview,
                )
                new_metadata.update(vol_fields)

            new_metadata["origin"] = origin_val
            new_metadata["id"] = ucm_id
            new_metadata["timestamp"] = timestamp_val

            post.metadata = new_metadata
            post.content = cleaned_body_preview
            updated_text = frontmatter.dumps(post, sort_keys=False)
            if updated_text != raw_text:
                try:
                    file_path.write_text(updated_text, encoding="utf-8")
                except Exception as exc:
                    logger.error("Cannot write %s: %s", rel_path, exc)
                    continue
                raw_text = updated_text
                content_hash = self._manifest.compute_hash(raw_text)

            # Skip ChromaDB re-embedding when only YAML frontmatter changed.
            if body_unchanged:
                final_stat = file_path.stat()
                mtime = datetime.fromtimestamp(final_stat.st_mtime).isoformat()
                self._manifest.save_entry(
                    rel_path,
                    ucm_id,
                    content_hash,
                    mtime,
                    status="indexed",
                    file_size=final_stat.st_size,
                    mtime_ns=final_stat.st_mtime_ns,
                    categories=cat_pure,
                    body_hash=body_hash,
                )
                report.unchanged += 1
                continue

            # Index Parent-Child chunks in ChromaDB so retrieval matches localized sections
            clean_body = self._sanitize_for_embedding(post.content, file_path.stem, post.metadata)
            chunks = self._chunker.split_note(
                ucm_id=ucm_id,
                title=file_path.stem,
                markdown_content=clean_body,
                metadata={"domain": facets.domain, "type": facets.doc_type},
            )

            logger.info("Indexing note (%d updated): %s (%d chunks)", report.updated + 1, rel_path, len(chunks))
            try:
                # Truncate chunk text to 1500 chars (~350 tokens) to guarantee safety under Ollama context limits
                chunk_texts = [c.content[:1500] for c in chunks]
                if chunk_texts and callable(getattr(type(self._embeddings), "embed_batch", None)):
                    chunk_embeddings = self._embeddings.embed_batch(chunk_texts)  # type: ignore[attr-defined]
                else:
                    chunk_embeddings = [self._embeddings.embed(t) for t in chunk_texts]
                if hasattr(self._cluster_index, "remove_by_ucm"):
                    self._cluster_index.remove_by_ucm(ucm_id)
                if chunks and hasattr(self._cluster_index, "register_chunks"):
                    self._cluster_index.register_chunks(chunks, chunk_embeddings)
                elif chunk_embeddings:
                    weight_val = float(str(post.get("cognitive_weight", post.get("peso_cognitivo", 1.0))))
                    state_val = str(post.get("lifecycle_state", post.get("stato_vita", "attiva")))
                    self._cluster_index.update(
                        ucm_id,
                        chunk_embeddings[0],
                        cat_pure,
                        cognitive_weight=weight_val,
                        lifecycle_state=state_val,
                    )
            except Exception as exc:
                logger.error("Embedding error for %s: %s", file_path.stem, exc)
                continue

            final_stat = file_path.stat()
            mtime = datetime.fromtimestamp(final_stat.st_mtime).isoformat()
            self._manifest.save_entry(
                rel_path,
                ucm_id,
                content_hash,
                mtime,
                status="indexed",
                file_size=final_stat.st_size,
                mtime_ns=final_stat.st_mtime_ns,
                categories=cat_pure,
                body_hash=body_hash,
            )
            report.updated += 1
            report.updated_paths.append(rel_path)
            report.body_changed_paths.append(rel_path)
            cats_md = ", ".join(f"`{c}`" for c in cat_pure)
            log_entries.append(f"- Processed `{file_path.stem}` -> Domain: `{facets.domain}`, Categories: {cats_md}")

        # Prune deleted files from vector index and manifest
        all_manifest = self._manifest.list_all()
        for rel_path, info in list(all_manifest.items()):
            if rel_path not in files_on_disk:
                ucm_id_val = str(info.get("ucm_id") or "")
                if ucm_id_val:
                    if hasattr(self._cluster_index, "remove_by_ucm"):
                        self._cluster_index.remove_by_ucm(ucm_id_val)
                    else:
                        self._cluster_index.remove(ucm_id_val)
                self._manifest.remove_entry(rel_path)
                report.removed += 1
                logger.info("Removed deleted note from index: %s", rel_path)

        hubs_missing = not (self._vault_dir / "Home.md").exists() or not (self._vault_dir / "000_Hub_Semantico.md").exists()
        if report.updated > 0 or report.removed > 0 or hubs_missing:
            self._update_category_hubs(category_map)

        if log_entries or report.removed > 0:
            timestamp_str = datetime.now().strftime("%Y-%m-%d %H:%M")
            log_text = f"## [{timestamp_str}] Sync & Ingest\n"
            if log_entries:
                log_text += "\n".join(log_entries) + "\n"
            if report.removed > 0:
                log_text += f"- Removed {report.removed} deleted notes from vector index.\n"
            log_text += f"- Summary: {report.total_checked} checked, {report.unchanged} unchanged.\n\n"
            self._append_vault_log(log_text)

        logger.info(
            "Sync completed across %d notes: %d unchanged, %d updated, %d removed.",
            report.total_checked,
            report.unchanged,
            report.updated,
            report.removed,
        )
        return report

    def _append_vault_log(self, content: str, max_lines: int = 1000) -> None:
        log_file = self._vault_dir / "Knowledge" / "log.md"
        log_file.parent.mkdir(parents=True, exist_ok=True)
        try:
            existing = log_file.read_text(encoding="utf-8", errors="ignore") if log_file.exists() else ""
            combined = existing + content
            lines = combined.splitlines(keepends=True)
            if len(lines) > max_lines:
                fm_end = 0
                if lines and lines[0].strip() == "---":
                    for i in range(1, min(len(lines), 60)):
                        if lines[i].strip() == "---":
                            fm_end = i + 1
                            break
                header = lines[:fm_end]
                keep_body = max(100, max_lines - len(header))
                lines = header + lines[-keep_body:]
            log_file.write_text("".join(lines), encoding="utf-8")
        except Exception as exc:
            logger.error("Failed writing Knowledge/log.md: %s", exc)

    def _update_category_hubs(self, category_map: dict[str, set[str]]) -> None:
        categories_dir = self._vault_dir / "Knowledge" / "Categories"
        categories_dir.mkdir(parents=True, exist_ok=True)

        valid_cats = {c for c in category_map if c and c not in ("Categories", "Knowledge")}
        for existing_file in categories_dir.glob("*.md"):
            if existing_file.stem not in valid_cats:
                logger.info("Removing obsolete category hub: %s", existing_file.name)
                with contextlib.suppress(Exception):
                    existing_file.unlink()

        for cat_name, note_set in category_map.items():
            if not cat_name or cat_name in ("Categories", "Knowledge"):
                continue

            hub_file = categories_dir / f"{cat_name}.md"
            sorted_notes = sorted(note_set)
            links_md = "\n".join(f"- [[{title}]]" for title in sorted_notes if title != cat_name)
            hub_tag = re.sub(r"[^\w-]", "", cat_name.lower().replace(" ", "-")).strip("-")

            hub_content = (
                f"---\n"
                f"domain: {cat_name}\n"
                f"type: hub\n"
                f"categories:\n"
                f"- '[[Categories]]'\n"
                f"tags:\n"
                f"- hub\n"
                f"origin: obsidian-vault\n"
                f"id: ucm-hub-{hub_tag}\n"
                f"timestamp: '{datetime.now().isoformat()}'\n"
                f"---\n\n"
                f"# {cat_name}\n\n"
                f"> Controlled domain hub for **{cat_name}**.\n\n"
                f"---\n\n"
                f"## Linked Notes ({len(sorted_notes)})\n\n"
                f"{links_md}\n"
            )
            try:
                hub_file.write_text(hub_content, encoding="utf-8")
            except Exception as exc:
                logger.error("Failed generating hub for %s: %s", cat_name, exc)

        from atena.services.master_hub_service import MasterHubService

        master_hub = MasterHubService(self._vault_dir)
        master_hub.regenerate_semantic_hub(category_map)
        master_hub.regenerate_home(category_map)

    def _read_text_from_storage(self, file_path: Path) -> tuple[frontmatter.Post, str]:
        return self._vault_storage.read_post(file_path)

    FUNCTIONAL_TAGS: frozenset[str] = frozenset(
        {
            "decision",
            "journal",
            "reflection",
            "ai-synthesis",
            "compounding-query",
            "agent-synthesis",
            "archived",
        }
    )

    STRUCTURAL_INLINE_TAGS: frozenset[str] = frozenset(
        {"project", "course", "webclip", "decision", "journal", "reflection", "ai-synthesis"}
    )

    _VOLATILE_URL_RE = re.compile(
        r"https?://(?:www\.)?(?:vercel|stripe|openai|anthropic|ai\.google\.dev|deepseek|"
        r"cloudflare|oracle|supabase|neon|sentry|posthog|agenziaentrate|inps|eur-lex|"
        r"github\.com/features/copilot|cursor\.com/pricing|mistral\.ai)",
        re.IGNORECASE,
    )
    _HIGH_SIGNAL_RE = re.compile(
        r"(?:\b(?:pricing|prezzi|tariffe|canone|abbonamento|quota|tier|token|benchmark|changelog|release notes)\b"
        r"|(?:€|\$|USD|EUR)\s*\d+(?:[.,]\d+)?)",
        re.IGNORECASE,
    )
    _MEDIUM_SIGNAL_RE = re.compile(
        r"\b(?:api|sdk|llm|agent|mcp|docker|kubernetes|fastapi|pydantic|polars|react|nextjs|"
        r"normativa|legge|decreto|regolamento|gdpr|ai\s+act|csrd|forfettario|inps|fiscale|"
        r"algoritmo\s+linkedin|substack|seo|ads|etf|btc|crypto|tassi|fed|bce|202[5-9]|v\d+\.\d+)\b",
        re.IGNORECASE,
    )
    _HIGH_DECAY_FOLDERS = (
        "Knowledge/Agents/",
        "Knowledge/Career/",
        "Knowledge/Personal Branding/",
        "Knowledge/Crypto/",
    )

    def _classify_volatility(
        self,
        title: str,
        rel_path: str,
        domain: str,
        body: str,
        today: date | None = None,
    ) -> dict[str, str]:
        """Classify volatility (low/medium/high) for newly ingested Knowledge notes via LLM with multi-signal fallback."""
        ref_day = today or date.today()
        level: str | None = None

        if self._llm is not None:
            prompt = (
                "Classify the temporal volatility of this knowledge note as exactly one of: low, medium, high.\n"
                "- high: live pricing, SaaS tiers/quotas, fast-moving AI model releases/benchmarks, "
                "market/crypto news, or active personal career/branding context.\n"
                "- medium: evolving software tools/APIs/frameworks, platform algorithms, regulations/tax rules, "
                "industry strategies, or applied courses tied to current tooling.\n"
                "- low: timeless math/statistics/economics theory, classic books, or evergreen mental models.\n"
                'Respond ONLY with valid JSON: {"volatility": "low"|"medium"|"high"}.\n\n'
                f"Title: {title}\nPath: {rel_path}\nDomain: {domain}\nExcerpt:\n{body[:1200]}"
            )
            try:
                raw = self._llm.generate(prompt)
                m = re.search(r"\{.*?\}", raw, flags=re.DOTALL)
                if m:
                    parsed = json.loads(m.group(0))
                    cand = str(parsed.get("volatility") or "").strip().lower()
                    if cand in ("low", "medium", "high"):
                        level = cand
            except Exception as exc:
                logger.debug("LLM volatility classification failed for %s (%s); using heuristic fallback.", rel_path, exc)

        if level is None:
            text = f"{title}\n{body[:3000]}"
            has_url = bool(self._VOLATILE_URL_RE.search(text))
            high_hits = {m.group(0).lower() for m in self._HIGH_SIGNAL_RE.finditer(text)}
            med_hits = {m.group(0).lower() for m in self._MEDIUM_SIGNAL_RE.finditer(text)}
            in_high_decay_folder = any(rel_path.startswith(prefix) for prefix in self._HIGH_DECAY_FOLDERS)

            if (has_url and high_hits) or (len(high_hits) >= 2 and len(med_hits) >= 2):
                level = "high"
            elif has_url or len(high_hits) >= 1 or len(med_hits) >= 2 or (in_high_decay_folder and len(med_hits) >= 1):
                level = "medium"
            else:
                level = "low"

        if level == "high":
            return {
                "volatility": "high",
                "verification_status": "unverified",
                "data_review": (ref_day + timedelta(days=30)).isoformat(),
            }
        if level == "medium":
            return {
                "volatility": "medium",
                "verification_status": "unverified",
                "data_review": (ref_day + timedelta(days=180)).isoformat(),
            }
        return {"volatility": "low"}

    @classmethod
    def _extract_inline_structural_tags(cls, content: str) -> list[str]:
        """Promote useful inline structural #tags (e.g. #project) to frontmatter before body stripping."""
        found = re.findall(r"(?:^|[ \t])#([a-zA-Z][a-zA-Z0-9_\-]*)\b", content, flags=re.MULTILINE)
        return sorted({t.lower() for t in found if t.lower() in cls.STRUCTURAL_INLINE_TAGS})

    @classmethod
    def _build_system_tags(
        cls,
        rel_path: str,
        rel_parents: list[str],
        courses: list[str],
        projects: list[str],
        doc_type: str = "",
        existing_tags: list[str] | str | None = None,
        extra_tags: list[str] | None = None,
    ) -> list[str]:
        tags: set[str] = set()
        if "Knowledge/Categories" in rel_path:
            tags.add("hub")
        elif Path(rel_path).name == "Home.md":
            tags.update({"home", "dashboard"})
        elif Path(rel_path).name == "000_Hub_Semantico.md":
            tags.add("hub-master")
        if any(p.lower() == "webclips" for p in rel_parents):
            tags.add("webclip")
        if courses:
            tags.add("course")
        if projects:
            tags.add("project")
        if doc_type in ("decision", "journal"):
            tags.add(doc_type)

        if existing_tags:
            raw_list = [existing_tags] if isinstance(existing_tags, str) else list(existing_tags)
            for t in raw_list:
                clean = str(t).strip().lstrip("#").lower()
                if clean in cls.FUNCTIONAL_TAGS:
                    tags.add(clean)
        if extra_tags:
            tags.update(extra_tags)
        return sorted(tags)

    @staticmethod
    def _strip_inline_hashtags(content: str, rel_path: str = "") -> str:
        """
        Remove inline #hashtags from knowledge note bodies (e.g. from WebClipper) while
        preserving Markdown headings, code blocks, inline code, URLs, and social post drafts.
        """
        if "personal branding/posts" in rel_path.lower():
            return content

        preserved: list[str] = []

        def _stash(match: re.Match) -> str:
            preserved.append(match.group(0))
            return f"\x00CODE{len(preserved) - 1}\x00"

        masked = re.sub(r"```[\s\S]*?```|`[^`\n]+`", _stash, content)

        def _remove_tag(match: re.Match) -> str:
            return "\n" if match.group(1) == "\n" else ""

        cleaned = re.sub(r"(^|[ \t])#[a-zA-Z][a-zA-Z0-9_\-]*\b", _remove_tag, masked, flags=re.MULTILINE)
        cleaned = re.sub(r"[ \t]+\n", "\n", cleaned)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
        if content.endswith("\n") and cleaned:
            cleaned += "\n"

        for idx, block in enumerate(preserved):
            cleaned = cleaned.replace(f"\x00CODE{idx}\x00", block)
        return cleaned

    @staticmethod
    def _sanitize_for_embedding(content: str, title: str, metadata: dict | None = None) -> str:
        """Strip timestamps, URLs, and media links to maximize semantic density before chunking."""
        description = ""
        if metadata and isinstance(metadata, dict):
            desc = metadata.get("description") or metadata.get("summary") or ""
            if isinstance(desc, str) and desc.strip():
                description = desc.strip()

        text = re.sub(r"\b\d{1,2}:\d{2}(?::\d{2})?\b", " ", content)
        text = re.sub(r"https?://\S+", " ", text)
        text = re.sub(r"!\[.*?\]\(.*?\)", " ", text)
        text = re.sub(r"\[([^\]]+)\]\(.*?\)", r"\1", text)
        text = re.sub(r"^\s*[-*]\s*$", "", text, flags=re.MULTILINE).strip()

        parts = [f"# {title}"]
        if description:
            parts.append(description)
        if text:
            parts.append(text)
        return "\n\n".join(parts)
