# ATENA — Phase D: CLI-First Interface and RAG Engine

## 1. Interaction Paradigm: Unified CLI + Agent Skill (`atena-os`)

* **Current architecture:** the legacy web UI (`api.py`, `static/`) has been removed. Daily interaction runs through [`atena_cli.py`](../atena_cli.py), invoked directly by the host AI agent through the `atena-os` skill or from the terminal.
* **Rationale:** removes the maintenance overhead of a continuously running web server (FastAPI, Streamlit/Gradio, external tunnels) and brings vault knowledge directly into the user's active conversation flow.

## 2. Parent-Child Hybrid Retrieval (`atena_cli.py search`) vs RAG Library (`ChatService`)

* **`atena_cli.py search` (daily driver):** combines vector search over H2/H3 child chunks (`ChromaDB`, collection `ucm_chunks`, local `bge-m3` embeddings via Ollama) with pure-Python sparse lexical search (`BM25`), fused via **Reciprocal Rank Fusion (RRF)**. Returns structured JSON containing metadata, full parent section excerpts, and live `freshness_warning` flags. Query planning and final synthesis remain with the host agent.
* **`ChatService` (internal RAG library):** implements the full multi-step pipeline (`Query Planner + HyDE`, hybrid `RRF` retrieval, `LLMRerankerAdapter`, **1-hop GraphRAG** traversal across typed directional edges, and proactive Decision Ledger lookup). Reuses the centralized `evaluate_freshness_warning` rule from `LinterService`.

## 3. Traceability, Provenance, and Freshness

* **Native wikilinks:** responses grounded in ATENA cite source notes with `[[Note Title]]`, preserving the Markdown vault as the single source of truth.
* **Decision Ledger and Action Status:** `atena_cli.py decide` and `atena_cli.py post-mortem` record discrete decisions in `Knowledge/Decisions/` complete with `derived_from` (`--sources`), `projects` (`--project`), `action_status` (`pending`, `executed`, `deliberate-hold`, `decayed`), falsifiable assumptions, and `review_date`.
* **Freshness governance:** `evaluate_freshness_warning` (centralized in `LinterService`) flags overdue or unverified `high`/`medium` volatility notes consistently across the daily `Vault_Health_Report.md`, live `atena_cli.py search`, and `ChatService`.

## 4. Local Stack and Infrastructure

* **Storage and index:** Obsidian Markdown vault + local `ChromaDB` (`ucm_chunks`) + incremental SHA-256 manifest (`data/manifest.json`).
* **Local embeddings:** Ollama running `bge-m3`, started and torn down on demand via `OllamaManager` (Windows Job Object).
* **Optional LLM providers:** swappable adapters (`GeminiLLMAdapter` with exponential backoff or local `OllamaLLMAdapter`) used for tie-breaking and typed edge inference.
* **Automated sync:** `sync_vault.py` scheduled every 30 minutes via Windows Task Scheduler in headless mode (`run_sync_hidden.vbs`).
