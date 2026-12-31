"""
Agentic RAG Orchestrator (Layer 3) for ATENA.
Implements a two-stage retrieval pipeline:
1. Query Planning + optional HyDE (Hypothetical Document Embeddings)
2. Stage 1 Broad Retrieval: Parent-Child Dense Chunks + Sparse BM25 fused via RRF
3. Stage 2 Precision Reranking via RerankerProvider
4. Query-Dependent GraphRAG traversal across typed directional edges
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from atena.adapters.bm25_index import (
    BM25Index,
    compute_corpus_fingerprint,
    reciprocal_rank_fusion,
    tokenize,
)
from atena.adapters.logger import get_logger
from atena.domain.entities import UCM, ConsolidationState, ProposalState
from atena.domain.ports import (
    ClusterIndex,
    EmbeddingProvider,
    LLMProvider,
    RerankerProvider,
    VaultStorage,
)
from atena.services.chunking_service import ChunkingService
from atena.services.linter_service import evaluate_freshness_warning

logger = get_logger(__name__)

# Higher causal edge weights ensure structural dependencies rank above generic `related` links
EDGE_PRIORITY: dict[str, int] = {
    "contradicts": 5,
    "prerequisite": 4,
    "extends": 4,
    "implements": 4,
    "derived_from": 3,
    "leads_to": 3,
    "project": 2,
    "related": 1,
}

# Bilingual cues detecting operational status queries where live `type: project` cards should outrank older logs
_PROJECT_STATUS_PATTERN = re.compile(
    r"\b("
    r"a che punto|stato(?: attuale| del progetto| di)?|blocc(?:hi|o)|"
    r"prossim[oa] (?:passo|azione|step)|milestone|avanzamento|aggiornament[oi]|"
    r"status|current state|next step|blockers?|progress"
    r")\b",
    re.IGNORECASE,
)

PROJECT_BOOST_FACTOR = 1.35


class ChatService:
    """Orchestrates multi-stage hybrid retrieval, graph traversal, and strategic synthesis."""

    def __init__(
        self,
        llm: LLMProvider,
        embedding_provider: EmbeddingProvider,
        cluster_index: ClusterIndex,
        vault_storage: VaultStorage,
        reranker: RerankerProvider | None = None,
        chunker: ChunkingService | None = None,
        enable_hyde: bool = True,
        enable_rerank: bool = True,
        bm25_cache_path: str | Path | None = None,
    ) -> None:
        self.llm = llm
        self.embedding_provider = embedding_provider
        self.cluster_index = cluster_index
        self.vault_storage = vault_storage
        self.reranker = reranker
        self.chunker = chunker or ChunkingService()
        self.enable_hyde = enable_hyde
        self.enable_rerank = enable_rerank
        self._bm25_cache_path = Path(bm25_cache_path) if bm25_cache_path else None
        self._bm25_index: BM25Index | None = None
        self._bm25_chunk_pool: dict[str, dict[str, Any]] = {}
        self._bm25_fingerprint: str = ""

    def chat(self, user_query: str) -> str:
        """Execute full Agentic RAG pipeline and append verified source wikilinks."""
        logger.info("Agentic RAG started for query: %s", user_query)

        sub_queries, hyde_passage = self._plan_and_hyde(user_query)

        retrieved_context, source_files = self._retrieve_context(
            user_query=user_query,
            sub_queries=sub_queries,
            hyde_passage=hyde_passage,
        )

        if not retrieved_context:
            logger.warning("No relevant context found in Vault.")
            return "No relevant notes were found in the Vault to answer this query."

        final_answer = self._synthesize(user_query, retrieved_context)

        if source_files:
            sources_md = "\n\n---\n**Sources Consulted:**\n" + "\n".join(
                f"- [[{f}]]" for f in source_files
            )
            final_answer += sources_md

        logger.info("Agentic RAG completed.")
        return final_answer

    def _plan_and_hyde(self, user_query: str) -> tuple[list[str], str]:
        """
        Combine query decomposition and HyDE generation into a single LLM round-trip
        so pre-retrieval latency stays bounded to one network call.
        """
        if self.enable_hyde:
            system_prompt = (
                "You are the Query Planner for ATENA, a personal AI Operating System. "
                "Return ONLY a JSON object with two keys: "
                "\"sub_queries\" (array of at most 3 focused search queries covering distinct aspects) "
                "and \"hyde_passage\" (a concise factual 3-sentence declarative excerpt answering the question). "
                "Output raw JSON only, with no markdown formatting."
            )
        else:
            system_prompt = (
                "You are the Query Planner for ATENA, a personal AI Operating System. "
                "Decompose the user's question into at most 3 focused search queries or key phrases. "
                "Return ONLY a JSON object {\"sub_queries\": [...]} with no markdown formatting."
            )

        try:
            response_text = self.llm.generate(prompt=user_query, system_instruction=system_prompt)
            cleaned = response_text.replace("```json", "").replace("```", "").strip()
            parsed = json.loads(cleaned)

            if isinstance(parsed, dict):
                raw_queries = parsed.get("sub_queries") or []
                sub_queries = [str(q).strip() for q in raw_queries if str(q).strip()][:3]
                if not sub_queries:
                    sub_queries = [user_query]
                hyde_passage = (
                    str(parsed.get("hyde_passage") or "").strip()[:1000] if self.enable_hyde else ""
                )
                return sub_queries, hyde_passage

            if isinstance(parsed, list) and parsed:
                sub_queries = [str(q).strip() for q in parsed if str(q).strip()][:3]
                return sub_queries or [user_query], ""

            return [user_query], ""
        except Exception as exc:
            logger.warning("Query planning + HyDE fallback to raw query (%s).", exc)
            return [user_query], ""

    def _get_or_build_bm25(
        self, all_ucms: list[UCM]
    ) -> tuple[BM25Index | None, dict[str, dict[str, Any]]]:
        """Reuse in-memory or persisted BM25 index when the vault content fingerprint is unchanged."""
        if not all_ucms:
            return None, {}

        # Content hash prevents serving stale BM25 stats after equal-length note edits.
        fingerprint = compute_corpus_fingerprint(
            (u.id, u.suggest_filename(), u.content) for u in all_ucms
        )
        if self._bm25_index is not None and self._bm25_fingerprint == fingerprint:
            return self._bm25_index, self._bm25_chunk_pool

        bm25_docs: dict[str, str] = {}
        local_pool: dict[str, dict[str, Any]] = {}
        for ucm in all_ucms:
            title = ucm.suggest_filename()
            chunks = self.chunker.split_note(ucm.id, title, ucm.content)
            for c in chunks:
                bm25_docs[c.chunk_id] = f"{title} {c.parent_heading} {c.content}"
                local_pool[c.chunk_id] = {
                    "chunk_id": c.chunk_id,
                    "ucm_id": c.ucm_id,
                    "score": 0.0,
                    "parent_heading": c.parent_heading,
                    "content": c.content,
                    "parent_content": c.parent_content,
                }

        if not bm25_docs:
            return None, local_pool

        bm25: BM25Index | None = None
        if self._bm25_cache_path is not None:
            bm25 = BM25Index.load(self._bm25_cache_path, expected_fingerprint=fingerprint)

        if bm25 is None:
            bm25 = BM25Index()
            bm25.index_documents(bm25_docs)
            if self._bm25_cache_path is not None:
                try:
                    bm25.save(self._bm25_cache_path, fingerprint=fingerprint)
                except Exception as exc:
                    logger.warning("Failed persisting BM25 cache: %s", exc)

        self._bm25_index = bm25
        self._bm25_chunk_pool = local_pool
        self._bm25_fingerprint = fingerprint
        return bm25, local_pool

    def _retrieve_context(
        self,
        user_query: str,
        sub_queries: list[str],
        hyde_passage: str = "",
    ) -> tuple[str, list[str]]:
        """
        Two-stage Parent-Child Hybrid Retrieval + Query-Dependent GraphRAG.
        """
        dense_queries = list(sub_queries)
        if hyde_passage:
            dense_queries.append(hyde_passage)

        # Stage 1A: Batch Dense Chunk Retrieval
        chunk_pool: dict[str, dict[str, Any]] = {}
        dense_ranking: list[tuple[str, float]] = []
        seen_dense: set[str] = set()

        try:
            # Check class-level attribute so MagicMock test doubles fall back cleanly to single embed()
            if callable(getattr(type(self.embedding_provider), "embed_batch", None)):
                embeddings = self.embedding_provider.embed_batch(dense_queries)  # type: ignore[attr-defined]
            else:
                embeddings = [self.embedding_provider.embed(q) for q in dense_queries]

            if callable(getattr(type(self.cluster_index), "find_similar_chunks_batch", None)):
                batch_hits = self.cluster_index.find_similar_chunks_batch(embeddings, top_k=12)  # type: ignore[attr-defined]
                for hits in batch_hits:
                    for h in hits:
                        cid = h["chunk_id"]
                        chunk_pool[cid] = h
                        if cid not in seen_dense:
                            seen_dense.add(cid)
                            dense_ranking.append((cid, float(h["score"])))
            elif hasattr(self.cluster_index, "find_similar_chunks"):
                for emb in embeddings:
                    hits = self.cluster_index.find_similar_chunks(emb, top_k=12)
                    for h in hits:
                        cid = h["chunk_id"]
                        chunk_pool[cid] = h
                        if cid not in seen_dense:
                            seen_dense.add(cid)
                            dense_ranking.append((cid, float(h["score"])))
            else:
                for emb in embeddings:
                    hits = self.cluster_index.find_similar_notes(emb, top_k=5)
                    for uid, score in hits:
                        if uid not in seen_dense:
                            seen_dense.add(uid)
                            dense_ranking.append((uid, float(score)))
        except Exception as exc:
            logger.error("Dense retrieval failed: %s", exc)

        # Stage 1B: Cached Sparse BM25 Retrieval across vault chunks
        bm25_ranking: list[tuple[str, float]] = []
        ucm_by_id: dict[str, UCM] = {}
        ucm_by_title: dict[str, UCM] = {}
        try:
            all_ucms = self.vault_storage.list_all_ucm()
            ucm_by_id = {u.id: u for u in all_ucms}
            ucm_by_title = {u.suggest_filename().lower(): u for u in all_ucms}

            bm25, bm25_pool = self._get_or_build_bm25(all_ucms)
            for cid, entry in bm25_pool.items():
                if cid not in chunk_pool:
                    chunk_pool[cid] = entry
            if bm25 is not None:
                bm25_ranking = bm25.get_scores(" ".join(sub_queries))[:20]
        except Exception as exc:
            logger.warning("BM25 sparse retrieval skipped (%s).", exc)

        # Stage 1 Fusion via Reciprocal Rank Fusion
        fused_candidates = reciprocal_rank_fusion(
            dense_ranking,
            bm25_ranking,
            top_k=20,
        )

        if not fused_candidates:
            return "", []

        if self._is_project_status_query(user_query):
            fused_candidates = self._boost_project_candidates(
                fused_candidates, chunk_pool, ucm_by_id
            )

        # Stage 2: Precision Reranking on top-20 fused candidates with per-note diversity cap
        candidate_ids: list[str]
        rerank_inputs = (
            [
                (cid, chunk_pool[cid]["content"])
                for cid, _ in fused_candidates
                if cid in chunk_pool
            ]
            if self.enable_rerank and self.reranker is not None and chunk_pool
            else []
        )
        if rerank_inputs and self.reranker is not None:
            reranked = self.reranker.rerank(user_query, rerank_inputs, top_k=12)
            candidate_ids = [cid for cid, _ in reranked]
        else:
            candidate_ids = [cid for cid, _ in fused_candidates[:12]]

        selected_ids = self._select_diverse_chunks(
            candidate_ids, chunk_pool, max_chunks=8, max_per_note=2
        )

        # Parent-Child Expansion: assemble full parent section context per matched chunk
        context_parts: list[str] = []
        source_files: list[str] = []
        seen_parent_keys: set[tuple[str, str]] = set()
        adjacent_links: list[tuple[str, str]] = []

        for cid in selected_ids:
            info = chunk_pool.get(cid)
            ucm_id = info["ucm_id"] if info else cid
            try:
                ucm = ucm_by_id.get(ucm_id) or self.vault_storage.load_ucm(ucm_id)
                filename = ucm.suggest_filename()
                if filename not in source_files:
                    source_files.append(filename)

                parent_heading = info.get("parent_heading", filename) if info else filename
                parent_body = info.get("parent_content", ucm.content) if info else ucm.content

                parent_key = (ucm_id, parent_heading)
                if parent_key not in seen_parent_keys:
                    seen_parent_keys.add(parent_key)
                    freshness_line = ""
                    if ucm.raw_post is not None:
                        fw = evaluate_freshness_warning(ucm.raw_post)
                        if fw is not None:
                            freshness_line = f"[FRESHNESS WARNING: {fw[0]}] {fw[1]}\n"
                    context_parts.append(
                        f"--- NOTE: {filename} | SECTION: {parent_heading} ---\n"
                        f"{freshness_line}{parent_body}\n"
                        f"--- END SECTION ---"
                    )

                self._collect_typed_edges(ucm, source_files, adjacent_links)
            except Exception as exc:
                logger.warning("Unable to load parent UCM %s: %s", ucm_id, exc)

        # Query-Dependent GraphRAG: score adjacent nodes by query overlap + edge priority
        if adjacent_links:
            query_tokens = set(tokenize(" ".join([user_query] + sub_queries)))
            scored_adjs: dict[str, tuple[float, str, UCM]] = {}

            for rel_type, adj_title in adjacent_links:
                if adj_title in source_files:
                    continue
                try:
                    adj_ucm = ucm_by_title.get(adj_title.lower()) or self.vault_storage.load_by_title(
                        adj_title
                    )
                    if not adj_ucm:
                        continue
                    adj_tokens = set(tokenize(f"{adj_title} {adj_ucm.content[:1200]}"))
                    lexical_overlap = len(query_tokens & adj_tokens)
                    priority_bonus = EDGE_PRIORITY.get(rel_type, 1) * 0.5
                    relevance = lexical_overlap + priority_bonus

                    if adj_title not in scored_adjs or relevance > scored_adjs[adj_title][0]:
                        scored_adjs[adj_title] = (relevance, rel_type, adj_ucm)
                except Exception:
                    continue

            top_adjs = sorted(scored_adjs.items(), key=lambda x: x[1][0], reverse=True)[:3]
            if top_adjs:
                adj_lines = []
                for adj_title, (_score, rel_type, adj_ucm) in top_adjs:
                    preview = adj_ucm.content[:300].strip().replace("\n", " ")
                    adj_lines.append(f"- [{rel_type}: [[{adj_title}]]]: {preview}...")
                context_parts.append(
                    "--- QUERY-DEPENDENT GRAPH NEIGHBORS (1-Hop Typed Edges) ---\n"
                    + "\n".join(adj_lines)
                )

        # Proactive Decision Ledger Check
        try:
            decisions = self.vault_storage.search_notes_by_tag("decision")
            query_tokens = set(tokenize(" ".join([user_query] + sub_queries)))
            min_overlap = 1 if len(query_tokens) <= 1 else 2
            scored_decisions: list[tuple[int, str]] = []
            for dec in decisions:
                dec_name = dec.suggest_filename()
                dec_tokens = set(tokenize(f"{dec_name} {dec.content[:1500]}"))
                overlap = len(query_tokens & dec_tokens)
                if overlap >= min_overlap:
                    scored_decisions.append(
                        (overlap, f"--- PRIOR STRATEGIC DECISION: {dec_name} ---\n{dec.content[:600]}...\n---")
                    )
            scored_decisions.sort(key=lambda item: item[0], reverse=True)
            if scored_decisions:
                context_parts.append(
                    "--- PRIOR DECISIONS IN LEDGER ---\n" + "\n".join(text for _, text in scored_decisions[:2])
                )
        except Exception as exc:
            logger.warning("Proactive decision check skipped: %s", exc)

        return "\n\n".join(context_parts), source_files

    @staticmethod
    def _is_project_status_query(query: str) -> bool:
        """Detect queries asking for current state, blockers, or next actions."""
        return bool(_PROJECT_STATUS_PATTERN.search(query))

    @staticmethod
    def _boost_project_candidates(
        candidates: list[tuple[str, float]],
        chunk_pool: dict[str, dict[str, Any]],
        ucm_by_id: dict[str, UCM],
        boost_factor: float = PROJECT_BOOST_FACTOR,
    ) -> list[tuple[str, float]]:
        """
        Soft-boost `type: project` candidates in RRF ranking so live state cards surface first
        while preserving older logs and decisions as fallback context when no project card exists.
        """
        boosted: list[tuple[str, float]] = []
        for cid, score in candidates:
            info = chunk_pool.get(cid, {})
            ucm_id = info.get("ucm_id", cid)
            ucm = ucm_by_id.get(ucm_id)
            doc_type = ucm.doc_type if ucm else info.get("metadata", {}).get("type", "")
            adjusted = score * boost_factor if doc_type == "project" else score
            boosted.append((cid, adjusted))
        boosted.sort(key=lambda item: item[1], reverse=True)
        return boosted

    @staticmethod
    def _select_diverse_chunks(
        candidate_ids: list[str],
        chunk_pool: dict[str, dict[str, Any]],
        max_chunks: int = 8,
        max_per_note: int = 2,
    ) -> list[str]:
        """Limit chunks per note to prevent microclustering on a single long document."""
        selected: list[str] = []
        overflow: list[str] = []
        per_note_counts: dict[str, int] = {}

        for cid in candidate_ids:
            info = chunk_pool.get(cid)
            ucm_id = info["ucm_id"] if info else cid
            count = per_note_counts.get(ucm_id, 0)
            if count < max_per_note:
                selected.append(cid)
                per_note_counts[ucm_id] = count + 1
                if len(selected) >= max_chunks:
                    return selected
            else:
                overflow.append(cid)

        for cid in overflow:
            if len(selected) >= max_chunks:
                break
            selected.append(cid)
        return selected

    @staticmethod
    def _collect_typed_edges(
        ucm: UCM,
        source_files: list[str],
        adjacent_links: list[tuple[str, str]],
    ) -> None:
        edge_groups = [
            ("contradicts", ucm.contradicts),
            ("prerequisite", ucm.prerequisite),
            ("extends", ucm.extends),
            ("implements", ucm.implements),
            ("derived_from", ucm.derived_from),
            ("leads_to", ucm.leads_to),
            ("project", ucm.projects),
            ("related", ucm.related),
        ]
        for rel_type, targets in edge_groups:
            for target in targets:
                clean = target.replace("[[", "").replace("]]", "").strip()
                if clean and clean not in source_files:
                    adjacent_links.append((rel_type, clean))

    def _synthesize(self, user_query: str, context: str) -> str:
        """Synthesize a high-density strategic answer grounded in retrieved sections and graph edges."""
        system_prompt = (
            "You are ATENA, a strategic sparring partner and personal AI Operating System. "
            "Apply Systems Thinking to synthesize the retrieved vault sections, typed graph edges, and prior decisions. "
            "Separate documented facts from analytical second-order inferences. "
            "Flag any conflicts or alignments with prior decisions and kill-switches. "
            "Cite notes using native Obsidian wikilinks ([[Note Title]])."
        )
        full_prompt = f"OBSIDIAN VAULT CONTEXT:\n{context}\n\nUSER QUERY:\n{user_query}"
        try:
            return self.llm.generate(prompt=full_prompt, system_instruction=system_prompt)
        except Exception as exc:
            logger.error("Synthesis error: %s", exc)
            return "An error occurred while generating the response."

    def save_synthesis(self, title: str, content: str, categories: list[str] | None = None) -> str:
        """Persist an agent synthesis back into Obsidian as a new UCM (Compounding Query)."""
        ucm_id = f"ucm-synth-{uuid.uuid4().hex[:8]}"
        cats = categories if categories else ["General Knowledge"]

        full_text = content.strip()
        if not full_text.startswith("#"):
            full_text = f"# {title}\n\n{full_text}"

        ucm = UCM(
            id=ucm_id,
            timestamp=datetime.now(),
            origin="atena-chat",
            content=full_text,
            consolidation_state=ConsolidationState.ALONE,
            proposal_state=ProposalState.CONFIRMED,
            domain=cats[0],
            doc_type="concept",
            source_channel="conversation",
            cluster=cats,
            topics=["ai-synthesis", "compounding-query"],
        )

        self.vault_storage.save_ucm(ucm)
        self._bm25_index = None
        filename = ucm.suggest_filename()
        logger.info("Synthesis saved to Vault as '%s.md'", filename)
        return filename
