# ATENA

**Local-first Knowledge Graph, Two-Stage Hybrid RAG, and Decision Ledger for Obsidian Markdown Vaults.**

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=flat&logo=python&logoColor=white)](https://www.python.org/)
[![Architecture](https://img.shields.io/badge/Architecture-Hexagonal%20(Ports%20%26%20Adapters)-1f6feb)](#architecture)
[![Vector Store](https://img.shields.io/badge/Vector%20Store-ChromaDB%20%7C%20bge--m3-d97706)](#retrieval-pipeline)
[![Tests](https://img.shields.io/badge/Tests-65%20Passing-2ea043)](#testing)
[![License](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)

---

## Overview

Large Markdown vaults tend to fail in two predictable ways: taxonomy drift turns frontmatter into an unfilterable soup of near-duplicate tags, and whole-file embeddings dilute localized concepts inside long notes.

ATENA solves both problems on top of plain Markdown files without locking knowledge into a proprietary database. The Markdown vault remains the single source of truth; vector indices, lexical indices, and state manifests are deterministic projections derived from it.

### Core Design Choices

* **Controlled Facet Taxonomy:** Separates `domain` (10 closed classes), `type`, and `source` onto orthogonal YAML axes, eliminating tag sprawl.
* **Parent-Child Retrieval:** Indexes localized H2/H3 chunks (`ucm_chunks`) for vector precision while returning full parent sections to the synthesis context.
* **Two-Stage Hybrid Search:** Fuses dense embeddings (`bge-m3` via Ollama) and sparse Okapi BM25 via Reciprocal Rank Fusion (RRF), optionally expanded with HyDE, then reranks top candidates with `LLMRerankerAdapter`.
* **Typed & Diversified Graph:** Blends intra-domain neighbors with cross-domain bridge links and infers directional semantic edges (`extends`, `contradicts`, `implements`, `prerequisite`).
* **Falsifiable Decision Ledger:** Tracks decisions alongside explicit assumptions, rejected alternatives, review deadlines, and empirical post-mortems.

---

## Architecture

ATENA follows **Hexagonal Architecture (Ports & Adapters)**. Domain entities and service workflows depend exclusively on abstract port interfaces (`atena/domain/ports.py`), keeping storage, embedding models, vector indices, and LLM providers swappable.

```
                     Obsidian Vault (.md) / CLI (atena_cli.py)
                                       │
                                       ▼
┌────────────────────────────────────────────────────────────────────────────┐
│                           APPLICATION SERVICES                             │
│  ChatService · ChunkingService · TaxonomyService · DecisionService         │
│  RelatedNotesService · RelationInferenceService · SyncService · Linter     │
└──────────────────────────────────────┬─────────────────────────────────────┘
                                       │ Domain Ports (atena/domain/ports.py)
        ┌──────────────────────────────┼──────────────────────────────┐
        ▼                              ▼                              ▼
┌───────────────┐              ┌───────────────┐              ┌───────────────┐
│  Persistence  │              │   Retrieval   │              │  Inference    │
│  ObsidianFS   │              │  ChromaDB     │              │  Ollama bge   │
│  JSONManifest │              │  Okapi BM25   │              │  Gemini LLM   │
└───────────────┘              └───────────────┘              └───────────────┘
```

### Repository Layout

| Path | Responsibility |
| :--- | :--- |
| `atena/domain/` | Core entities (`entities.py`) and abstract port contracts (`ports.py`). |
| `atena/services/` | Use-case orchestration: RAG chat, chunking, taxonomy, graph linking, decision ledger, lifecycle, linting, and sync. |
| `atena/adapters/` | Concrete implementations for Obsidian filesystem, ChromaDB (`ucm_chunks`), BM25, Ollama embeddings & lifecycle, Gemini LLM, reranker, and SHA-256 manifest. |
| `atena_cli.py` | Unified JSON/CLI interface for agents and terminal workflows. |
| `sync_vault.py`, `migrate_vault.py` | Incremental SHA-256 indexing and full vault migration pipelines. |
| `recalculate_related.py`, `manage_lifecycle.py`, `lint_vault.py` | Graph link recomputation, cognitive decay auditing, and structural vault health checks. |
| `tests/unit/` | Deterministic unit test suite with zero network dependencies. |

---

## Subsystems

### 1. Controlled Facet Taxonomy

[`TaxonomyService`](atena/services/taxonomy_service.py) enforces three orthogonal metadata fields in YAML frontmatter:

* **`domain`** (10 closed domains): `Artificial Intelligence & ML`, `Data Science & Analytics`, `Economics & Finance`, `Business & Strategy`, `Marketing & Sales`, `Decision Theory & Systems`, `Software & Agents`, `Cognitive Sciences & Growth`, `Law & Society`, and `General Knowledge` (controlled residual class for cross-cutting or humanistic notes).
* **`type`**: `concept`, `decision`, `project`, `source-summary`, `journal`, `hub`.
* **`source`**: `webclip`, `university`, `book`, `conversation`, `manual`.

Legacy synonyms and formatting variants are deterministically normalized onto the closed vocabulary.

### 2. Retrieval Pipeline

1. **Chunking ([`ChunkingService`](atena/services/chunking_service.py)):** Notes are split along H2/H3 boundaries (respecting `chunk_max_words` and `chunk_overlap_words` in `config.yaml`) and indexed into ChromaDB (`ucm_chunks`) using local `bge-m3` embeddings.
2. **Stage 1 (Broad Retrieval):** Combines batched dense chunk similarity (`embed_batch` + `find_similar_chunks_batch`) with cached/persisted Okapi BM25 ([`bm25_index.py`](atena/adapters/bm25_index.py)) via Reciprocal Rank Fusion, driven by a unified single-call query planner + HyDE (`_plan_and_hyde`).
3. **Stage 2 (Precision Reranking & Graph Expansion):** `LLMRerankerAdapter` scores top-20 fused candidates, assembles their full parent sections, and performs query-dependent 1-hop expansion along `related` and typed graph edges in [`ChatService`](atena/services/chat_service.py).

### 3. Knowledge Graph & Lifecycle Governance

* **Diversified `related` Links ([`RelatedNotesService`](atena/services/related_notes_service.py)):** Combines intra-domain neighbors (`min_similarity_score` `0.58` default) with selective cross-domain bridges (`>= 0.70` default, up to `max_related` `5`, with `max_per_series=2` anti-noise cap in vector-only mode).
* **Directional Typed Edges ([`RelationInferenceService`](atena/services/relation_inference_service.py)):** Infers `extends`, `contradicts`, `implements`, and `prerequisite` relationships. All typed edges, including `contradicts`, count as inbound citations protecting target notes from decay.
* **Decision Ledger & Action Status ([`DecisionService`](atena/services/decision_service.py)):** Records discrete decisions in `Knowledge/Decisions/` with full reasoning, `derived_from` source wikilinks, optional `projects` links, falsifiable review deadlines, `action_status` (`pending`, `executed`, `deliberate-hold`, `decayed`), and empirical post-mortems.
* **Cognitive Decay, Freshness & Linting ([`NoteLifecycleService`](atena/services/note_lifecycle_service.py), [`LinterService`](atena/services/linter_service.py)):** Tracks inbound citation weight, flags dormant notes past `retention_inactivity_days`, detects dangling wikilinks and orphan notes, audits time-sensitive note freshness (`volatility`, `verification_status`, `verified_on`, `data_review`, `primary_sources`) with `OVERDUE`/`DUE TODAY`/`DUE SOON` alerts and passive candidates (daily inside `sync_vault.py` and live in `atena_cli.py search`), and rebuilds master hubs ([`MasterHubService`](atena/services/master_hub_service.py)).
  * **Volatility Policy (`Frequency × Impact`):** `high` (prices, quotas, taxes, legal deadlines: 1–3 month review), `medium` (evolving tools or framework EU laws: 6–12 month review), `low` (evergreen theory, math, mental models, and immutable `WebClips`, whose evolving topics are maintained in synthesis notes rather than rewriting source clips).

---

## Setup & Configuration

### Installation (Clean Machine)

Linux / macOS:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.template .env
ollama pull bge-m3
```

Windows (PowerShell):
```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
Copy-Item .env.template .env
ollama pull bge-m3
```

### Configuration

Runtime defaults live in [`config.yaml`](config.yaml) and are overridden by environment variables in `.env`:

```env
VAULT_DIR=./vault
CHROMA_DIR=./data/chroma_v2
CHROMA_COLLECTION=ucm_chunks
GEMINI_API_KEY=your_api_key
```

Optional external Notion pre-sync can be enabled by setting `OBSIDIAN_CONNECTOR_DIR` (and optionally `NOTION_SYNC_TARGET_DIR`) in `.env`; when unset, `sync_vault.py` runs purely against the local Markdown vault.

Local embeddings require [Ollama](https://ollama.com/) with `bge-m3` pulled (`ollama pull bge-m3`). [`OllamaLifecycle`](atena/adapters/ollama_lifecycle.py) manages on-demand startup and teardown automatically during batch operations, and skips startup when free RAM falls below `ollama_min_free_ram_gb` (default 2.5 GB) so embedding steps never hang on retries.

---

## Usage

### Unified Agent & Terminal CLI

```powershell
# Two-stage hybrid search with JSON output
python atena_cli.py search "antifragility and asymmetry" --top-k 5 --json

# Save a new structured concept note
python atena_cli.py save "Note Title" "Markdown body" --cat "Software & Agents"

# Record a decision with source provenance, project link, action status, and review deadline
python atena_cli.py decide "Vector Collection Schema" --sources "Benchmark_RAG" --project "ATENA" --action-status pending --review-days 90 --json

# Log an empirical post-mortem and close action status
python atena_cli.py post-mortem "Vector Collection Schema" --outcome "..." --learning "..." --state validated --action-status executed

# Audit vault structural health
python atena_cli.py lint --json

# Audit and auto-heal: create Topic Hubs for frequent dangling wikilinks and link orphan notes
python atena_cli.py lint --fix [--min-citations 3 --hub-threshold 10]

# Analyze operational friction against Decision Ledger and Vault
python atena_cli.py reflect "Slow retrieval on long university notes"

# Infer typed directional edges across notes
python atena_cli.py infer-relations
```

### Vault Pipelines

```powershell
# Full vault migration and fresh chunked index build
python migrate_vault.py

# Incremental SHA-256 sync (skips unchanged files in < 1s)
python sync_vault.py

# Recompute diversified graph links and lifecycle audit
python recalculate_related.py [--max-related 5 --min-score 0.58 --min-bridge-score 0.70]
python manage_lifecycle.py
python lint_vault.py
```

### Silent Background Sync (Windows)

[`run_sync_hidden.vbs`](run_sync_hidden.vbs) resolves paths relative to its own directory and executes `sync_vault.py` headlessly via `pythonw.exe`. SHA-256 fingerprints are compared against [`json_state_manifest.py`](atena/adapters/json_state_manifest.py) so unchanged vaults exit immediately without starting Ollama. Task Scheduler setup is provided in [`crea_task_schedulato.ps1`](crea_task_schedulato.ps1) using `$PSScriptRoot`.

---

## Testing

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

All 65 unit tests run offline using deterministic mocks and in-memory adapters.

---

## Release Scope & Disclaimer

ATENA is published as a personal engineering project and architectural reference released **"as-is"** under the terms of [AGPL-3.0](LICENSE).

* Personal notes, private Obsidian vaults, local databases, and environment credentials are strictly excluded from this repository.
* No warranty, support SLA, or commitment to active maintenance for third-party deployments is provided.

## License

Licensed under [AGPL-3.0](LICENSE).  
Author: **Francesco Colombini** ([GitHub](https://github.com/FRA-0023) · [LinkedIn](https://www.linkedin.com/in/francescocolombini/))
