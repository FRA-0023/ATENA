# ATENA — Architecture, Components, and System Dynamics

> Technical reference describing ATENA's hexagonal architecture, component responsibilities, and feedback loops.

---

## 1. System Architecture: Minimal Hexagonal (Ports & Adapters)

ATENA uses **Ports & Adapters** with structural minimalism: abstractions exist strictly where they deliver testability and I/O decoupling.

```text
         [ CLI: atena_cli.py ]       [ Scheduler: sync_vault.py ]
                   \                           /
                    v                         v
    +-----------------------------------------------------------------+
    |                      APPLICATION SERVICES                       |
    |  SyncService | RelatedNotesService | NoteLifecycleService       |
    |  ChatService | DecisionService | LinterService | TaxonomyService|
    |  MasterHubService | RelationInferenceService | ChunkingService  |
    +-----------------------------------------------------------------+
                         |                      |
                         v                      v
             +-----------------------+ +------------------+
             | DOMAIN PORTS          | | DOMAIN ENTITIES  |
             | VaultStorage          | | UCM              |
             | ClusterIndex          | | ChunkRecord      |
             | StateManifest         | | Relation         |
             | EmbeddingProvider     | | ClusterProposal  |
             | LLMProvider           | | LifecycleState   |
             | RerankerProvider      | +------------------+
             +-----------------------+
                         |
      +------------------+------------------+------------------+
      |                  |                  |                  |
      v                  v                  v                  v
[ Obsidian FS ]   [ ChromaDB Index ]  [ JSON Manifest ]  [ Ollama / Gemini ]
(Markdown Files)  (ucm_chunks)        (SHA-256 + Lock)   (Local / Cloud LLM)
```

* **Domain Core (`atena/domain/`):** pure entities and abstract ports with zero external I/O dependencies.
* **Application Services (`atena/services/`):** orchestrate sync, chunking, taxonomy, graph linking, lifecycle auditing, RAG retrieval, decision tracking, and linting.
* **Adapters (`atena/adapters/`):** implement persistence and inference over Obsidian Markdown, ChromaDB (`ucm_chunks`), Okapi BM25, JSON manifest, Ollama (`bge-m3`), and Gemini LLM.

---

## 2. Core Stocks and Flows

1. **Vault Stock (`S_vault`):** plain Markdown notes on disk (single source of truth). Inflow from direct writing, upstream-validated connectors, and CLI `save`. Outflow via manual archiving.
2. **Vector Stock (`S_chroma`):** Parent-Child H2/H3 child chunks (`ucm_chunks`) indexed via `bge-m3`. Reconciled incrementally by SHA-256 hash; deleted files are pruned automatically.
3. **Graph Stock (`S_graph`):** diversified `related` edges (`RelatedNotesService`) and directional typed edges (`extends`, `implements`, `prerequisite`, `contradicts`).
4. **Decision Ledger Stock (`S_decisions`):** discrete decisions in `Knowledge/Decisions/` with `derived_from`, `projects`, `action_status`, falsifiable assumptions, `review_date`, and post-mortems.

---

## 3. Component Summary

* **`ObsidianVaultStorage`:** bidirectional Markdown ↔ `UCM` translation with in-memory ID/stem lookup maps and atomic writes (`tempfile` + `os.replace`).
* **`ChromaClusterIndex`:** persists H2/H3 chunk embeddings and supports batch dense retrieval and max-pool note similarity.
* **`JsonStateManifest`:** atomic SHA-256 + `(mtime_ns, file_size)` manifest with non-blocking OS file locking (`msvcrt` on Windows, `fcntl` on POSIX).
* **`OllamaEmbeddingProvider` & `OllamaManager`:** local `bge-m3` embeddings with on-demand startup/teardown managed via Windows Job Object.
* **`GeminiLLMAdapter` & `OllamaLLMAdapter`:** swappable LLM adapters with rate pacing and exponential backoff.
* **`VaultSyncService`:** incremental SHA-256 reconciliation, facet normalization via `TaxonomyService`, inline hashtag cleanup, chunk re-indexing, and hub regeneration.
* **`RelatedNotesService`:** blends intra-domain similarity (`min_score = 0.58`) with cross-domain bridges (`min_bridge_score = 0.70`), default `max_related = 5` and anti-noise cap `max_per_series = 2` in vector-only mode.
* **`NoteLifecycleService`:** computes inbound citations (including `contradicts`) and inactivity days (`retention_inactivity_days = 90`).
* **`LinterService`:** scans dangling wikilinks, real orphan notes (excluding category hubs and `log.md`), Decision Ledger deadlines, and `volatility`/`data_review` freshness via centralized `evaluate_freshness_warning`.
* **`DecisionService`:** manages creation and post-mortem logging in `Knowledge/Decisions/` including `action_status`, `derived_from`, and `projects`.
* **`ChatService`:** internal multi-step RAG library (`Query Plan + HyDE`, dense+BM25 `RRF`, `LLMRerankerAdapter`, 1-hop GraphRAG, Decision Ledger check, and centralized `evaluate_freshness_warning`).

---

## 4. Feedback Loops and System Dynamics

* **Reinforcing Loop R1 (Cognitive Compounding):** more notes → richer graph links → stronger retrieval context → better syntheses and decisions → higher-value notes.
* **Balancing Loop B1 (Entropy Control):** rapid note growth → dangling links / orphans → `LinterService` report → targeted cleanup and hub maintenance.
* **Balancing Loop B2 (Freshness Governance):** time-sensitive notes (`high`/`medium` volatility) → `data_review` reached → `evaluate_freshness_warning` alerts in report, CLI search, and `ChatService` → verification against primary sources.
* **Balancing Loop B3 (Double-Loop Learning):** discrete decision recorded with assumptions & `action_status` → `review_date` reached → empirical post-mortem → updated mental models.

---

## 5. Leverage Points (Donella Meadows)

| Leverage Level | Intervention Point | Technical Implementation |
|---|---|---|
| **Parameters** | Similarity & retention thresholds | `min_similarity_score = 0.58`, `min_bridge_score = 0.70`, `max_related = 5`, `max_per_series = 2`, `retention_inactivity_days = 90`. |
| **Delays** | Re-indexing speed | Instant SHA-256 + `stat()` skip avoids unnecessary Ollama invocations. |
| **Gain of R1** | 1-hop typed GraphRAG | Traverses causal edges (`contradicts`, `extends`, `implements`, `prerequisite`) without external graph DBs. |
| **Rules** | Frontmatter integrity | Preserves locked fields, typed edges, and provenance metadata across automated syncs. |
| **Information Flows** | Visibility of health & freshness | Daily `Vault_Health_Report.md` and live `freshness_warning` flags on retrieval. |
| **Paradigm** | Adaptive cognitive network | Markdown vault structured for traceable decisions and empirical review rather than passive file archiving. |
