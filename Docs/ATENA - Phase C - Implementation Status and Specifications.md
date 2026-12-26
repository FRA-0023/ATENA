# ATENA — Phase C: Implementation Status and Technical Specifications

## 0. Methodological Premise

Phase C translates the conceptual architecture from Phase B into a working Python system (Python 3.11+, Ollama, ChromaDB, Obsidian) designed for simplicity, familiarity, and maintainability around three operational constraints:
1. **Decision traceability (P1)**
2. **Qualified relationships as a connectivity invariant (P7)**
3. **Upstream human validation** (notes from direct reading, Obsidian Connector, or AI reader pipelines enter the vault only after full reading and manual review by the user, removing redundant per-file `pending-confirmation` queues during background sync)

---

## 1. Operational Translation of Conceptual Entities

### 1.1 UCM (Minimum Cognitive Unit) as a Markdown File
* Each UCM is a plain-text `.md` file in the Obsidian vault with metadata and relationships stored in YAML frontmatter.
* Human-facing fields (`domain`, `type`, `source`, `categories`, `projects`, `related`) sit at the top; technical metadata (`origin`, `id`, `timestamp`) sit at the bottom to reduce reading friction while keeping long-term portability.

### 1.2 Clusters as Controlled Domain Hubs
* Each canonical domain maps to a physical Hub note in `Knowledge/Categories/`.
* `TaxonomyService` enforces three orthogonal axes (`domain`, `type`, `source`) across a closed 10-domain vocabulary. Classification runs in order: locked metadata preservation (`domain_locked`), Level 1 vector kNN via embeddings + `ClusterIndex`, Level 2 structured LLM tie-breaker, and keyword matching strictly as a last-resort fallback.

### 1.3 Static Navigation Hubs (`Home.md` and `000_Hub_Semantico.md`)
* `MasterHubService` regenerates `Home.md` and `000_Hub_Semantico.md` as static navigation indexes only when notes are added, modified, or removed during `sync_vault.py` (or when either file is missing).
* Daily operation runs through `atena_cli.py`, project `CONTEXT.md` files, and `Knowledge/Decisions/` rather than the dashboard.

---

## 2. Semantic Graph Network (P4 and P7)

### 2.1 Diversified Vector Neighbors (`RelatedNotesService`)
* Queries local ChromaDB (`ucm_chunks`, Parent-Child chunks embedded with `bge-m3` via Ollama) using calibrated defaults: `max_related = 5`, `min_score = 0.58`, `min_bridge_score = 0.70`, and `max_per_series = 2` in vector-only mode so numbered multi-part series avoid saturating all slots with near-duplicate notes.
* Reserves at least one slot for a cross-domain bridge when it clears `min_bridge_score`, keeping roughly 98% of content notes connected (22 real content orphans out of 1,128 checked) while avoiding single-domain echo chambers.
* Directional typed edges (`extends`, `implements`, `prerequisite`, `contradicts`) are inferred separately by `RelationInferenceService`.

### 2.2 Structural and Functional Tags
* Promotes useful inline structural hashtags to frontmatter and strips noisy inline hashtags from note bodies (preserving code blocks, URLs, and social post drafts in `Personal Branding/posts/`).
* Restricts `tags` to structural labels (`hub`, `hub-master`, `webclip`, `course`, `project`, `home`, `dashboard`) and functional labels (`decision`, `journal`, `reflection`, `ai-synthesis`, `compounding-query`, `agent-synthesis`, `archived`).

---

## 3. Incremental Sync and Lifecycle (`JsonStateManifest`)

* Tracks SHA-256 `content_hash`, `body_hash`, and `(mtime_ns, file_size)` in `data/manifest.json`.
* Unchanged files skip immediately without starting Ollama.
* Frontmatter-only edits (matching `body_hash`) skip ChromaDB re-embedding and update only the manifest entry.
* Modified note bodies re-index Parent-Child chunks in ChromaDB; deleted files are pruned from ChromaDB and the manifest.
* `VaultSyncService` appends concise sync summaries to `Knowledge/log.md` (truncated to keep recent history readable in Obsidian).

---

## 4. Software Components

```mermaid
graph TD
    Ingest[Obsidian Connector / Validated Notes] -->|sync_vault.py| SHA256{stat / SHA-256 / body_hash}
    SHA256 -->|Body changed| Chroma[Parent-Child Index ucm_chunks]
    SHA256 -->|Frontmatter only| Manifest[Update manifest.json]
    SHA256 -->|Unchanged| Skip[Skip file]
    Chroma -->|recalculate_related.py| Embeddings[Diversified related links via Ollama]
    Embeddings -->|MasterHubService| Hubs[Regenerate Hubs & Home.md]
    CLI[atena_cli.py] --> Core[BM25 + ChromaDB + DecisionService + LinterService + JournalService + RelationInferenceService]
    ChatLib[ChatService - internal RAG library] --> Core
```

### 4.1 Unified CLI (`atena_cli.py`)
* Runs directly against `ChromaClusterIndex`, `BM25Index`, `DecisionService`, `LinterService`, `JournalService`, `RelatedNotesService`, and `RelationInferenceService` (it skips invoking `ChatService` so the host AI agent handles query planning and synthesis without redundant LLM round-trips).
* Subcommands: `search`, `save`, `decide`, `post-mortem`, `lint`, `reflect`, and `infer-relations`.

### 4.2 Internal RAG Library (`ChatService`)
* Preserves the standalone multi-step RAG pipeline (`Query Plan + HyDE`, dense+BM25 `RRF`, `LLMRerankerAdapter`, 1-hop typed GraphRAG, proactive Decision Ledger check) and shares `evaluate_freshness_warning` from `LinterService`. The legacy web UI (`api.py`, `static/`) has been removed.

### 4.3 Background Sync (`sync_vault.py`)
* Runs silently every 30 minutes via Windows Task Scheduler (`crea_task_schedulato.ps1` + `run_sync_hidden.vbs`), runs optional external connector pre-sync, refreshes `related` links for body-changed notes, prunes old backups, and executes the daily freshness audit (`LinterService` -> `Vault_Health_Report.md`).

### 4.4 Batch Maintenance Scripts
* `migrate_vault.py`: batch facet normalization and fresh chunked index build.
* `recalculate_related.py`: full or targeted recomputation of diversified `related` links.
* `manage_lifecycle.py`: cognitive weight and inactivity decay audit.
* `lint_vault.py`: dangling wikilinks, real orphan notes (excluding category hubs and `log.md`), decision deadlines, and freshness audit.

---

## 5. Status of Principles and Open Points

### 5.1 Resolved and Consolidated
* **Technology stack:** `bge-m3` via Ollama, ChromaDB (`ucm_chunks`), pure-Python BM25 + RRF, Obsidian Markdown vault.
* **Typed relationships (P4):** diversified `related` links plus directional edges (`extends`, `implements`, `prerequisite`, `contradicts`). `NoteLifecycleService` counts every typed edge, including `contradicts`, as an inbound citation protecting targets from decay.
* **Cluster bootstrap (P6):** closed 10-domain facet taxonomy (`domain`, `type`, `source`) in `TaxonomyService`; dynamic `projects` and `courses` remain open.
* **Freshness over silent decay (P2):** `volatility` (`high`, `medium`, `low`) tracks factual freshness and `data_review` schedules via `evaluate_freshness_warning` (daily report, `atena_cli.py search`, and `ChatService`). Outdated notes remain fully retrievable with explicit `[FRESHNESS WARNING]` flags rather than being silently down-ranked.
* **Decision Ledger, action status, and post-mortems (P1):** implemented via `DecisionService`, `atena_cli.py decide/post-mortem`, `action_status` (`pending`, `executed`, `deliberate-hold`, `decayed`), `derived_from` (`--sources`), and `projects` (`--project`). Full reasoning stays in `Knowledge/Decisions/` (including non-project decisions), while project `CONTEXT.md` files link back via wikilinks.
* **Cognitive atrophy guardrail (P8):** managed upstream through full manual reading and validation before vault ingestion, plus human review on Decision Ledger post-mortems. Per-note confirmation telemetry is absent in code.

### 5.2 Remaining Evolutives
* **Dynamic thematic clusters:** adding new top-level domains (e.g., Health, Geography) explicitly when substantial note clusters emerge.
* **Optional `atena_cli.py ask` command:** expose `ChatService` from CLI if standalone terminal synthesis (without an external host agent) becomes useful.
