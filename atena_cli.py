"""
ATENA Unified CLI / Agent Adapter.
Deterministic command-line interface for AI agents, MCP tools, and terminal workflows:
- Two-stage Parent-Child Hybrid Search (ChromaDB Chunks + BM25 + RRF + LLM Reranker)
- Compounding query synthesis persistence
- Zero-friction Decision Ledger recording and post-mortem logging
- Structural & semantic Vault health linting
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from atena.adapters.bm25_index import BM25Index, reciprocal_rank_fusion
from atena.adapters.chroma_cluster_index import ChromaClusterIndex
from atena.adapters.json_state_manifest import JsonStateManifest
from atena.adapters.obsidian_vault_storage import ObsidianVaultStorage
from atena.adapters.ollama_embeddings import OllamaEmbeddingProvider
from atena.adapters.ollama_lifecycle import OllamaManager
from atena.config import load_config
from atena.domain.entities import UCM, ConsolidationState, ProposalState
from atena.services.chunking_service import ChunkingService
from atena.services.decision_service import DecisionService
from atena.services.linter_service import LinterService, evaluate_freshness_warning
from atena.services.related_notes_service import RelatedNotesService


def get_components():
    config = load_config()
    vault_dir = config["vault_dir"]
    chroma_dir = config["chroma_dir"]
    chroma_collection = config.get("chroma_collection", "ucm_chunks")
    emb_model = config.get("embedding_model", "bge-m3")

    embeddings = OllamaEmbeddingProvider(model=emb_model)
    cluster_index = ChromaClusterIndex(db_path=chroma_dir, collection_name=chroma_collection)
    vault_storage = ObsidianVaultStorage(vault_dir=vault_dir)
    return config, vault_dir, embeddings, cluster_index, vault_storage


def cmd_search(query: str, top_k: int = 5, as_json: bool = False, hybrid: bool = True) -> None:
    config, _vault_dir, embeddings, cluster_index, vault_storage = get_components()
    chunker = ChunkingService(
        max_words=int(config.get("chunk_max_words", 350)),
        overlap_words=int(config.get("chunk_overlap_words", 50)),
    )

    chunk_pool: dict[str, dict] = {}
    vector_results: list[tuple[str, float]] = []

    with OllamaManager():
        emb = embeddings.embed(query)
        chunk_hits = cluster_index.find_similar_chunks(emb, top_k=top_k * 4)
        for h in chunk_hits:
            cid = h["chunk_id"]
            chunk_pool[cid] = h
            vector_results.append((cid, float(h["score"])))

    if hybrid:
        all_ucms = vault_storage.list_all_ucm()
        bm25_docs: dict[str, str] = {}
        for ucm in all_ucms:
            title = ucm.suggest_filename()
            for c in chunker.split_note(ucm.id, title, ucm.content):
                bm25_docs[c.chunk_id] = f"{title} {c.parent_heading} {c.content}"
                if c.chunk_id not in chunk_pool:
                    chunk_pool[c.chunk_id] = {
                        "chunk_id": c.chunk_id,
                        "ucm_id": c.ucm_id,
                        "score": 0.0,
                        "parent_heading": c.parent_heading,
                        "content": c.content,
                        "parent_content": c.parent_content,
                    }
        bm25 = BM25Index()
        bm25.index_documents(bm25_docs)
        bm25_results = bm25.get_scores(query)[: top_k * 4]
        ranked_chunks = reciprocal_rank_fusion(vector_results, bm25_results, top_k=top_k * 3)
    else:
        ranked_chunks = vector_results[: top_k * 2]

    # Deduplicate by parent UCM while preserving top-scoring chunk match
    output = []
    seen_ucms: set[str] = set()
    for cid, score in ranked_chunks:
        info = chunk_pool.get(cid, {})
        ucm_id = info.get("ucm_id", cid)
        if ucm_id in seen_ucms:
            continue
        seen_ucms.add(ucm_id)
        try:
            ucm = vault_storage.load_ucm(ucm_id)
            title = ucm.suggest_filename()
            fresh_warn = None
            if ucm.raw_post is not None:
                fw = evaluate_freshness_warning(ucm.raw_post)
                if fw is not None:
                    fresh_warn = f"[{fw[0]}] {fw[1]}"
            item: dict[str, Any] = {
                "ucm_id": ucm_id,
                "note_title": title,
                "matched_section": info.get("parent_heading", title),
                "score": round(score, 4),
                "domain": ucm.domain,
                "categories": ucm.cluster,
                "preview": info.get("parent_content", ucm.content)[:300].strip().replace("\n", " ") + "...",
            }
            if fresh_warn:
                item["freshness_warning"] = fresh_warn
            output.append(item)
        except Exception:
            continue
        if len(output) >= top_k:
            break

    if as_json:
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        print(f"=== ATENA Hybrid Search Results for '{query}' ===")
        for res in output:
            print(f"- [[{res['note_title']}]] > {res['matched_section']} (Score: {res['score']})")
            if res.get("freshness_warning"):
                print(f"  [FRESHNESS WARNING] {res['freshness_warning']}")
            print(f"  Domain: {res['domain']} | Categories: {res['categories']}")
            print(f"  Excerpt: {res['preview']}\n")


def _run_post_save_hooks(
    ucm_id: str | None,
    config: dict[str, Any],
    vault_dir: str,
    embeddings: OllamaEmbeddingProvider,
    cluster_index: ChromaClusterIndex,
    vault_storage: ObsidianVaultStorage,
) -> dict[str, Any]:
    """
    Automatic post-save pipeline for newly created notes:
    1. Incremental vault sync (SHA-256 skip on unchanged notes) to index the new chunks.
    2. Single-note typed relation inference (`infer_for_ucm`), skipping full-vault scans.
    3. Structural & semantic lint audit (read-only summary).
    Intentionally excludes `recalculate_related.py` because `save` computes related links inline.
    """
    hooks: dict[str, Any] = {
        "sync_updated": 0,
        "relations_added": 0,
        "lint_dangling": 0,
        "lint_orphans": 0,
        "warnings": [],
    }
    manifest_path = str(Path(config["chroma_dir"]).parent / "manifest.json")

    with OllamaManager():
        try:
            from atena.services.sync_service import VaultSyncService

            sync_svc = VaultSyncService(
                vault_dir=vault_dir,
                manifest=JsonStateManifest(manifest_path),
                embeddings=embeddings,
                cluster_index=cluster_index,
                vault_storage=vault_storage,
            )
            sync_report = sync_svc.sync_vault()
            hooks["sync_updated"] = sync_report.updated
        except Exception as exc:
            hooks["warnings"].append(f"sync_skipped: {exc}")

        if ucm_id:
            try:
                from atena.adapters.gemini_llm import GeminiLLMAdapter
                from atena.adapters.ollama_llm import OllamaLLMAdapter
                from atena.services.relation_inference_service import RelationInferenceService

                llm_provider: Any = None
                if os.getenv("GEMINI_API_KEY"):
                    gemini = GeminiLLMAdapter(model_name="gemini-2.5-flash-lite", min_interval_seconds=1.5)
                    if gemini.client is not None:
                        llm_provider = gemini
                if llm_provider is None:
                    llm_provider = OllamaLLMAdapter(
                        model_name="qwen3:8b",
                        timeout=60.0,
                        format_json=True,
                        think=False,
                        options={"num_ctx": 2048, "num_predict": 120},
                    )
                rel_svc = RelationInferenceService(
                    vault_storage=vault_storage,
                    cluster_index=cluster_index,
                    embedding_provider=embeddings,
                    llm_provider=llm_provider,
                )
                hooks["relations_added"] = rel_svc.infer_for_ucm(str(ucm_id))
            except Exception as exc:
                hooks["warnings"].append(f"infer_relations_skipped: {exc}")

    try:
        linter = LinterService(vault_dir=vault_dir)
        report = linter.run_audit(min_dangling_citations=3)
        hooks["lint_dangling"] = len(report.dangling_links)
        hooks["lint_orphans"] = len(report.orphan_notes)
    except Exception as exc:
        hooks["warnings"].append(f"lint_skipped: {exc}")

    return hooks


def cmd_save(
    title: str,
    content: str,
    categories: list[str] | None = None,
    related: list[str] | None = None,
    run_post_hooks: bool = True,
    as_json: bool = False,
) -> None:
    _config, _vault_dir, _emb, _idx, vault_storage = get_components()
    ucm_id = f"ucm-cli-{uuid.uuid4().hex[:8]}"
    cats = categories if categories else ["General Knowledge"]
    rels = list(related) if related else []

    full_text = content.strip()
    if not full_text.startswith("#"):
        full_text = f"# {title}\n\n{full_text}"

    if not rels:
        try:
            manifest_path = str(Path(_config["chroma_dir"]).parent / "manifest.json")
            with OllamaManager():
                rel_service = RelatedNotesService(
                    vault_dir=_vault_dir,
                    cluster_index=_idx,
                    embeddings=_emb,
                    manifest=JsonStateManifest(manifest_path),
                    vault_storage=vault_storage,
                )
                rels = rel_service.suggest_related_for_text(
                    text=full_text,
                    domain=cats[0],
                    categories=cats,
                    exclude_ucm_id=ucm_id,
                )
        except Exception:
            rels = []

    ucm = UCM(
        id=ucm_id,
        timestamp=datetime.now(),
        origin="atena-agent-cli",
        content=full_text,
        consolidation_state=ConsolidationState.CORE if rels else ConsolidationState.ALONE,
        proposal_state=ProposalState.CONFIRMED,
        domain=cats[0],
        doc_type="concept",
        source_channel="manual",
        cluster=cats,
        related=rels,
        topics=["agent-synthesis"],
    )

    vault_storage.save_ucm(ucm)
    filename = ucm.suggest_filename()
    res: dict[str, Any] = {
        "success": True,
        "filename": filename,
        "ucm_id": ucm_id,
        "path": f"Knowledge/{cats[0]}/{filename}.md",
    }
    if run_post_hooks:
        res["post_hooks"] = _run_post_save_hooks(
            ucm_id=ucm_id,
            config=_config,
            vault_dir=_vault_dir,
            embeddings=_emb,
            cluster_index=_idx,
            vault_storage=vault_storage,
        )

    if as_json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"Note saved in Obsidian as: [[{filename}]]")
        if "post_hooks" in res:
            ph = res["post_hooks"]
            print(
                f"Post-hooks: sync_updated={ph['sync_updated']}, "
                f"relations_added={ph['relations_added']}, "
                f"lint_dangling={ph['lint_dangling']}, lint_orphans={ph['lint_orphans']}"
            )


def cmd_decide(
    title: str,
    content: str | None = None,
    context: str | None = None,
    choice: str | None = None,
    alternatives: str | None = None,
    assumptions: str | None = None,
    kill_switch: str | None = None,
    review_date: str | None = None,
    review_days: int = 90,
    action_status: str = "pending",
    derived_from: list[str] | None = None,
    projects: list[str] | None = None,
    run_post_hooks: bool = True,
    as_json: bool = False,
) -> None:
    _config, vault_dir, _emb, _idx, storage = get_components()
    svc = DecisionService(storage or ObsidianVaultStorage(str(vault_dir)))
    res = svc.create_decision(
        title=title,
        content=content,
        context=context,
        choice=choice,
        alternatives=alternatives,
        assumptions=assumptions,
        kill_switch=kill_switch,
        review_date=review_date,
        review_days=review_days,
        action_status=action_status,
        derived_from=derived_from,
        projects=projects,
    )
    if run_post_hooks and res.get("success"):
        ucm_id = res.get("ucm_id")
        if not ucm_id and res.get("path"):
            try:
                post, _ = storage.read_post(Path(vault_dir) / res["path"])
                ucm_id = post.get("id")
            except Exception:
                ucm_id = None
        res["post_hooks"] = _run_post_save_hooks(
            ucm_id=str(ucm_id) if ucm_id else None,
            config=_config,
            vault_dir=vault_dir,
            embeddings=_emb,
            cluster_index=_idx,
            vault_storage=storage,
        )
    if as_json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"Decision recorded in Decision Ledger: [[{res['filename']}]] (Review: {res['review_date']})")
        if "post_hooks" in res:
            ph = res["post_hooks"]
            print(
                f"Post-hooks: sync_updated={ph['sync_updated']}, "
                f"relations_added={ph['relations_added']}, "
                f"lint_dangling={ph['lint_dangling']}, lint_orphans={ph['lint_orphans']}"
            )


def cmd_post_mortem(
    title_or_id: str,
    outcome: str,
    learning: str,
    new_state: str = "validated",
    action_status: str | None = None,
    as_json: bool = False,
) -> None:
    _config, vault_dir, _emb, _idx, storage = get_components()
    svc = DecisionService(storage or ObsidianVaultStorage(str(vault_dir)))
    res = svc.record_post_mortem(
        title_or_id=title_or_id,
        outcome=outcome,
        learning=learning,
        new_state=new_state,
        action_status=action_status,
    )
    if not res.get("success"):
        print(json.dumps(res, ensure_ascii=False, indent=2) if as_json else f"Error: {res['error']}")
        return
    print(json.dumps(res, ensure_ascii=False, indent=2) if as_json else f"Post-mortem recorded on [[{res['filename']}]].")


def cmd_lint(
    as_json: bool = False,
    fix: bool = False,
    min_citations: int = 3,
    hub_threshold: int = 10,
) -> None:
    config, vault_dir, embeddings, cluster_index, _storage = get_components()
    linter = LinterService(vault_dir=vault_dir)
    heal_dict: dict[str, Any] | None = None

    if fix:
        initial_report = linter.run_audit(min_dangling_citations=min_citations)
        related_service = None
        if initial_report.orphan_note_paths:
            from atena.adapters.json_state_manifest import JsonStateManifest
            from atena.services.related_notes_service import RelatedNotesService

            chroma_dir = config["chroma_dir"]
            manifest = JsonStateManifest(str(Path(chroma_dir).parent / "manifest.json"))
            with OllamaManager() as ollama:
                if ollama.is_ready:
                    related_service = RelatedNotesService(
                        vault_dir=vault_dir,
                        cluster_index=cluster_index,
                        embeddings=embeddings,
                        manifest=manifest,
                        max_related=int(config.get("max_related", 5)),
                        min_score=float(config.get("min_similarity_score", 0.58)),
                    )
                heal_summary = linter.heal(
                    report=initial_report,
                    related_notes_service=related_service,
                    topic_hub_threshold=hub_threshold,
                )
                ollama_skip = ollama.skip_reason
        else:
            heal_summary = linter.heal(
                report=initial_report,
                related_notes_service=None,
                topic_hub_threshold=hub_threshold,
            )
            ollama_skip = None
        heal_dict = {
            "topic_hubs_created": heal_summary.topic_hubs_created,
            "orphans_attempted": heal_summary.orphans_attempted,
            "orphans_linked": heal_summary.orphans_linked,
            "orphans_skipped": heal_summary.orphans_skipped,
            "errors": heal_summary.errors,
        }
        if ollama_skip:
            heal_dict["ollama_skipped_reason"] = ollama_skip

    report = linter.run_audit(min_dangling_citations=min_citations)
    report_path = linter.save_report(report)

    res: dict[str, Any] = {
        "total_notes": report.total_notes_scanned,
        "dangling_links_count": len(report.dangling_links),
        "top_dangling": [{"target": d.target, "count": d.count} for d in report.dangling_links[:5]],
        "decision_issues_count": len(report.decision_issues),
        "freshness_issues_count": len(report.freshness_issues),
        "orphan_notes_count": len(report.orphan_notes),
        "report_file": str(report_path.relative_to(Path(vault_dir))),
    }
    if heal_dict is not None:
        res["healed"] = heal_dict
    print(json.dumps(res, ensure_ascii=False, indent=2) if as_json else report.format_markdown())


def cmd_reflect(friction: str, save: bool = False, title: str | None = None, as_json: bool = False) -> None:
    _config, vault_dir, embeddings, cluster_index, vault_storage = get_components()

    llm = None
    if os.getenv("GEMINI_API_KEY"):
        try:
            from atena.adapters.gemini_llm import GeminiLLMAdapter

            llm = GeminiLLMAdapter(model_name=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"))
        except Exception:
            llm = None

    from atena.services.journal_service import JournalService

    with OllamaManager():
        journal_svc = JournalService(
            vault_storage=vault_storage,
            cluster_index=cluster_index,
            embedding_provider=embeddings,
            llm=llm,
            vault_dir=vault_dir,
        )
        result = journal_svc.analyze_friction(
            friction_text=friction,
            save_to_vault=save,
            title=title,
        )

    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("=== ATENA Reflexive Diagnosis & Falsification Radar ===\n")
        print(result["dialectical_synthesis"])
        if result.get("saved_file"):
            print(f"\nJournal entry saved to: [[{result['saved_file']}]]")


def main() -> None:
    if sys.stdout.encoding != "utf-8":
        with contextlib.suppress(Exception):
            sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

    parser = argparse.ArgumentParser(description="ATENA Unified CLI")
    subparsers = parser.add_subparsers(dest="command", help="Command to execute")

    p_search = subparsers.add_parser("search", help="Run two-stage hybrid search over the Vault")
    p_search.add_argument("query", type=str, help="Question or search keywords")
    p_search.add_argument("--top-k", type=int, default=5, help="Number of results")
    p_search.add_argument("--no-hybrid", action="store_true", help="Disable BM25 and use vector search only")
    p_search.add_argument("--json", action="store_true", help="JSON output")

    p_save = subparsers.add_parser("save", help="Save a synthesis note as a UCM")
    p_save.add_argument("title", type=str, help="Note title")
    p_save.add_argument("content", type=str, help="Markdown body")
    p_save.add_argument("--cat", type=str, nargs="+", default=["General Knowledge"], help="Domain/categories")
    p_save.add_argument("--related", type=str, nargs="+", default=[], help="Related note titles or IDs")
    p_save.add_argument("--no-post-hooks", action="store_true", help="Skip automatic sync, relation inference, and lint audit")
    p_save.add_argument("--json", action="store_true", help="JSON output")

    p_decide = subparsers.add_parser("decide", help="Record a decision in the Decision Ledger")
    p_decide.add_argument("title", type=str, help="Decision title")
    p_decide.add_argument("--content", type=str, default=None, help="Raw markdown body")
    p_decide.add_argument("--context", type=str, default=None, help="Context and critical variable")
    p_decide.add_argument("--choice", type=str, default=None, help="Selected course of action")
    p_decide.add_argument("--alternatives", type=str, default=None, help="Rejected alternatives")
    p_decide.add_argument("--assumptions", type=str, default=None, help="Falsifiable assumptions")
    p_decide.add_argument("--kill-switch", type=str, default=None, help="Review trigger or kill-switch")
    p_decide.add_argument("--review-days", type=int, default=90, help="Days until review (default: 90)")
    p_decide.add_argument("--review", type=str, default=None, help="Explicit review date (YYYY-MM-DD)")
    p_decide.add_argument(
        "--action-status",
        type=str,
        default="pending",
        choices=["pending", "executed", "deliberate-hold", "decayed"],
        help="Execution state of the action linked to this decision",
    )
    p_decide.add_argument("--sources", type=str, nargs="+", default=None, help="Source note titles consulted (derived_from)")
    p_decide.add_argument("--project", type=str, nargs="+", default=None, help="Associated project note titles")
    p_decide.add_argument("--no-post-hooks", action="store_true", help="Skip automatic sync, relation inference, and lint audit")
    p_decide.add_argument("--json", action="store_true", help="JSON output")

    p_pm = subparsers.add_parser("post-mortem", help="Record an empirical post-mortem for a decision")
    p_pm.add_argument("title", type=str, help="Decision title or filename")
    p_pm.add_argument("--outcome", type=str, required=True, help="Observed actual outcome")
    p_pm.add_argument("--learning", type=str, required=True, help="Permanent learning takeaway")
    p_pm.add_argument("--state", type=str, default="validated", choices=["validated", "falsified", "abandoned"])
    p_pm.add_argument(
        "--action-status",
        type=str,
        default=None,
        choices=["pending", "executed", "deliberate-hold", "decayed"],
        help="Final execution status (executed, deliberate-hold, decayed, or pending)",
    )
    p_pm.add_argument("--json", action="store_true", help="JSON output")

    p_lint = subparsers.add_parser("lint", help="Run structural and semantic Vault health audit")
    p_lint.add_argument("--fix", action="store_true", help="Auto-heal frequent topic hubs and orphan notes")
    p_lint.add_argument("--min-citations", type=int, default=3, help="Minimum citations to report dangling links")
    p_lint.add_argument("--hub-threshold", type=int, default=10, help="Minimum citations to auto-create a Topic Hub")
    p_lint.add_argument("--json", action="store_true", help="JSON output")

    p_reflect = subparsers.add_parser("reflect", help="Analyze operational friction against Decision Ledger and Vault")
    p_reflect.add_argument("friction", type=str, help="Description of friction or dilemma")
    p_reflect.add_argument("--save", action="store_true", help="Save entry to Vault")
    p_reflect.add_argument("--title", type=str, default=None, help="Optional entry title")
    p_reflect.add_argument("--json", action="store_true", help="JSON output")

    p_infer = subparsers.add_parser("infer-relations", help="Infer typed directional edges across notes")
    p_infer.add_argument("--dir", type=str, default="", help="Optional subfolder filter")
    p_infer.add_argument(
        "--provider",
        choices=["auto", "gemini", "ollama"],
        default="auto",
        help="LLM backend for classification (auto prefers Gemini when GEMINI_API_KEY is set).",
    )
    p_infer.add_argument(
        "--gemini-model",
        type=str,
        default="gemini-3.5-flash-lite",
        help="Gemini model name when using GeminiLLMAdapter.",
    )
    p_infer.add_argument(
        "--start-index",
        type=int,
        default=1,
        help="1-based note index to resume from.",
    )

    args = parser.parse_args()

    if args.command == "search":
        cmd_search(args.query, top_k=args.top_k, as_json=args.json, hybrid=not args.no_hybrid)
    elif args.command == "save":
        cmd_save(
            args.title,
            args.content,
            categories=args.cat,
            related=args.related,
            run_post_hooks=not args.no_post_hooks,
            as_json=args.json,
        )
    elif args.command == "decide":
        cmd_decide(
            title=args.title,
            content=args.content,
            context=args.context,
            choice=args.choice,
            alternatives=args.alternatives,
            assumptions=args.assumptions,
            kill_switch=args.kill_switch,
            review_date=args.review,
            review_days=args.review_days,
            action_status=args.action_status,
            derived_from=args.sources,
            projects=args.project,
            run_post_hooks=not args.no_post_hooks,
            as_json=args.json,
        )
    elif args.command == "post-mortem":
        cmd_post_mortem(
            title_or_id=args.title,
            outcome=args.outcome,
            learning=args.learning,
            new_state=args.state,
            action_status=args.action_status,
            as_json=args.json,
        )
    elif args.command == "lint":
        cmd_lint(
            as_json=args.json,
            fix=args.fix,
            min_citations=args.min_citations,
            hub_threshold=args.hub_threshold,
        )
    elif args.command == "reflect":
        cmd_reflect(friction=args.friction, save=args.save, title=args.title, as_json=args.json)
    elif args.command == "infer-relations":
        _cfg, _vd, emb_provider, cluster_index, storage = get_components()
        from atena.adapters.gemini_llm import GeminiLLMAdapter
        from atena.adapters.ollama_llm import OllamaLLMAdapter
        from atena.services.relation_inference_service import RelationInferenceService

        llm_provider: Any = None
        if args.provider in ("auto", "gemini"):
            gemini = GeminiLLMAdapter(model_name=args.gemini_model, min_interval_seconds=4.2)
            if gemini.client is not None:
                llm_provider = gemini
            elif args.provider == "gemini":
                raise RuntimeError("GEMINI_API_KEY missing in .env for --provider gemini.")

        if llm_provider is None:
            llm_provider = OllamaLLMAdapter(
                model_name="qwen3:8b",
                timeout=90.0,
                format_json=True,
                think=False,
                options={"num_ctx": 2048, "num_predict": 120},
            )

        svc = RelationInferenceService(
            vault_storage=storage,
            cluster_index=cluster_index,
            embedding_provider=emb_provider,
            llm_provider=llm_provider,
        )
        print(
            f"Running typed edge inference (filter: '{args.dir}', start: {args.start_index}, provider: '{type(llm_provider).__name__}')..."
        )
        # Always wrap infer_vault_relations in OllamaManager because uncached
        # note embeddings rely on Ollama even when Gemini classifies edges.
        with OllamaManager():
            results = svc.infer_vault_relations(directory_filter=args.dir, start_index=args.start_index)
        print(json.dumps(results, indent=2, ensure_ascii=False))
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
