# ATENA — Evolution Backlog: 2026 Benchmark and Consolidated Roadmap

Consolidated roadmap combining the comparative research benchmark from **2026-12-19** across local-first PKM, Markdown graphs, agent memory, and decision intelligence tools with the architectural principles established between August and October 2026.

---

## 1. Comparative Map (GitHub state verified 2026-12-19)

| Project | Category | Architecture / Stack | Distinctive Feature | Status / Adoption | Gap vs ATENA |
|---|---|---|---|---|---|
| **[Basic Memory](https://github.com/basicmachines-co/basic-memory)** | Markdown Graph / MCP | Python, Markdown + SQLite mirror, MCP | Inline grammar (`[category]`, `@effective/@due`, `[[wikilink]]`) and MCP *progressive disclosure* | Active, 5,025 stars, AGPL-3.0 | Native MCP server with progressive disclosure. |
| **[QMD](https://github.com/tobi/qmd)** | Local-First PKM / RAG | TypeScript, SQLite FTS5 + `sqlite-vec` + GGUF | Single-file 100% local hybrid engine (BM25 + vector + GGUF reranker) | Active, 32,143 stars, MIT | Reranking currently relies on Gemini API rather than a local reranker. |
| **[Khoj](https://github.com/khoj-ai/khoj)** | Local-First PKM / RAG | Python, Django, Postgres (`pgvector`), Ollama/API | Scheduled automations and recurring digests | Active, 38,496 stars, AGPL-3.0 | Proactive scheduled digests. |
| **[Reor](https://github.com/reorproject/reor)** | Local-First PKM / RAG | Electron, LanceDB, Ollama | Live sidebar semantic auto-linking | Archived (2026-03-07), 8,521 stars | Negative case: tight coupling of Electron UI and embedded vector DB. |
| **[Smart Connections](https://github.com/brianpetro/obsidian-smart-connections)** | Obsidian Plugin | JavaScript, local client embeddings | Live semantic suggestions inside Obsidian | Active, 5,615 stars, source-available | Runs outside the editor (CLI). |
| **[Graphiti (Zep)](https://github.com/getzep/graphiti)** | Temporal Agent Memory | Python, Neo4j / FalkorDB, MCP ([arXiv:2501.13956](https://arxiv.org/abs/2501.13956)) | **Bi-temporal** edges (`t_valid`, `t_invalid`, `t_created`, `t_expired`) | Active, 33,683 stars, Apache-2.0 | Point-in-time historical graph queries. |
| **[Letta (ex MemGPT)](https://github.com/letta-ai/letta)** | Agent Memory | Python, Postgres/SQLite ([arXiv:2504.13171](https://arxiv.org/abs/2504.13171)) | Editable memory blocks and **Sleep-time Compute** | Active, 25,774 stars, Apache-2.0 | Asynchronous offline consolidation into staging. |
| **[Mem0](https://github.com/mem0ai/mem0)** | Agent Memory | Python, vector store + optional Neo4j | Multi-scope memory (`user`, `session`, `agent`, `app`) | Active, 70,729 stars, Apache-2.0 | Separation between episodic session scratchpad and canonical vault. |
| **[HippoRAG / HippoRAG 2](https://github.com/OSU-NLP-Group/HippoRAG)** | Knowledge Graph RAG | Python, concept+passage graph + PPR | Multi-hop associative retrieval via Personalized PageRank (10x–30x cheaper than iterative LLM loops) | Active, 4,196 stars, MIT | Graph expansion currently limited to 1 hop. |
| **[LightRAG](https://github.com/HKUDS/LightRAG)** | Knowledge Graph RAG | Python, dual-level KG + vector store | Dual retrieval (low-level entities + high-level themes) | Active, 41,234 stars, MIT | Synthetic cross-vault thematic layer. |
| **[Fatebook](https://github.com/Sage-Future/fatebook)** | Decision Intelligence | TypeScript, Next.js, Postgres | Probabilistic forecasts, **Brier score**, calibration curves | Active, 68 stars, MIT | Quantitative calibration in Decision Ledger. |
| **[Tana](https://tana.inc) / [NotebookLM](https://notebooklm.google.com)** | Typed PKM / Grounded RAG | Cloud SaaS | Supertags / inline span-level citations | Active (proprietary) | Exact line-level grounded citations. |

---

## 2. Prioritized Evolution Backlog

### Quick Wins (low effort, high impact)

1. **Optional local reranker with cloud fallback** (`tobi/qmd`): remove Gemini API dependency from retrieval critical path via local `bge-reranker-v2-m3` adapter.
2. **Quantitative calibration (Brier Score) in Decision Ledger** (`Sage-Future/fatebook`): add ex-ante probability `p` in [0,1] and binary outcome `o` in {0,1} to `#decision` notes.
3. **Line-level grounded citations** (`NotebookLM`): store `line_start`/`line_end` in chunk metadata and emit exact `obsidian://open?...` links.
4. **Minor fix in `note_lifecycle_service.py` (Resolved 2026-12-24):** `contradicts` was added to inbound citation fields at line 71, protecting actively contested notes from decay (covered by unit test).

### Architectural Bets (medium-high effort, capability jump)

5. **Multi-hop retrieval via Personalized PageRank (PPR)** (`HippoRAG`): 2–3 hop associative traversal over typed edges in Python (`networkx`/`scipy.sparse`) at zero LLM token cost.
6. **Bi-temporal edges and historical invalidation** (`Graphiti`): distinguish real-world validity (`valid_from`, `valid_until`) from vault ingestion timestamps (`ingested_at`).
7. **Asynchronous offline consolidation (Sleep-time Compute)** (`Letta`): scheduled job proposing missing `contradicts`/`extends` edges into a staging folder without mutating canonical notes.
8. **Optional single-file SQLite projection** (`FTS5` + `sqlite-vec`): replaceable backend behind hexagonal ports for compact local indexing.

### Agent-First Opportunities

9. **Native MCP server (`stdio`) with progressive disclosure** (`Basic Memory`): valuable once 2+ AI clients connect concurrently (`search_compact` → `get_neighbors` → `read_section` → `log_decision_draft`).
10. **Minimal Obsidian thin-client sidebar** (`Smart Connections`): lightweight TypeScript plugin displaying neighbors, contradictions, and linked decisions without embedding DB runtime inside Electron.
11. **Episodic scratchpad (TTL) vs canonical vault** (`Mem0` / `Letta`): isolate transient session notes from durable Markdown knowledge.

---

## 3. Anti-Patterns to Avoid

| Anti-pattern | Observed Evidence | Countermeasure in ATENA |
|---|---|---|
| **Over-graphing & extraction noise** | Automatic zero-shot extraction pipelines report high duplicate/low-value rates on conversational text. | Keep closed 10-domain taxonomy and explicit edges; AI extractions stay in staging. |
| **Indexing/query token cliffs** | Full-corpus hierarchical map-reduce GraphRAG queries can reach ~330,000+ tokens per query. | Use algorithmic PPR (zero LLM tokens) and incremental SHA-256 sync. |
| **Desktop editor + vector DB coupling** | Reor archived (2026-03-07) after LanceDB lockups on Windows/Electron. | Plain Markdown vault on disk, decoupled Python backend. |
| **Heavy external graph DBs for personal scale** | Neo4j deployments suffer OOM/ops overhead at personal vault scale ($10^3$–$10^4$ nodes). | Stay on embedded Python graph structures (`networkx`/SQLite). |
| **Plugin license lock-in** | Smart Connections shifted to source-available licensing in 2026. | Keep vector/lexical indices as fully owned rebuildable projections. |

---

## 4. Recommended Prototyping Order

1. Native `stdio` **MCP server** with progressive disclosure (once 2+ AI clients share the vault).
2. **Personalized PageRank (PPR)** multi-hop traversal over typed edges.
3. **Brier Score + automated pre-mortem** in the Decision Ledger.

---

## 5. Consolidated Architectural Principles (from Oct 2026)

* **From passive archive to Personal Intelligence Layer:** Vault as persistent memory, skills as cognitive capabilities, CLI tools as effectors, driven by low-noise loops (*Silent Context Injection* above strict confidence threshold, *Shadow Compounding* only on high decision density, *Asynchronous Linting* on Decision Ledger deadlines).
* **Hybrid document network:** Markdown nodes + typed wikilinks + `bge-m3` vectors in ChromaDB. Full RDF/Neo4j triple extraction across every note remains excluded due to maintenance noise; formal causal sub-graphs stay scoped to project-decision dependencies.
* **Raw sources vs distilled syntheses:** keep long raw transcripts (`WebClips`) distinct from distilled notes to prevent vector dilution, using `da-confermare` as optional staging whenever explicit review is needed before promoting drafts into the core.
