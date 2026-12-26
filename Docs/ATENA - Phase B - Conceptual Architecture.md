# ATENA — Phase B: Conceptual Architecture

## 0. Methodological Premise

Every reference to "a UCM in the system" refers to its **representative trace** (note, annotation, tracked action) rather than the internal mental state itself, honoring the epistemic limit **P9**.

---

## 1. Minimum Formalization of a UCM

Five conditions turn a raw thought into a system-tractable object:
1. **Discrete boundary:** recognizable start and end decided at capture time.
2. **Trace rather than state:** external proxy treated as incomplete by definition.
3. **Timestamp and mutable state:** automatic timestamp and evolving consolidation state while preserving identity.
4. **Automatic provenance:** minimal origin metadata captured automatically and validated when the UCM informs a decision.
5. **At least one qualified relation:** explicit meaningful link rather than mere temporal co-occurrence.

---

## 2. Bootstrap Problem and Cluster Model

To allow a genuinely new topic without prior notes, the minimum relation required by P7 may target a **cluster** rather than another UCM.

* A cluster exists only when backed by at least one UCM.
* Inactive (dormant) clusters remain preserved and retrievable over time (P2).
* **Linking to existing clusters** vs **creating new clusters:**
  * *Conceptual design:* existing cluster links proposed and confirmed; new clusters initiated explicitly by the user (P8).
  * *Operational alignment (Dec 2026):* `TaxonomyService` currently enforces a **closed 10-domain taxonomy** while keeping `projects` and `courses` dynamic. Extending top-level thematic domains (e.g., Health, Geography) stays an explicit human decision once substantial new themes emerge.

---

## 3. Conceptual Entities

* **UCM:** discrete trace, timestamp, automatic provenance, mutable consolidation state, at least one relation.
* **Cluster:** grouping of related UCMs inside the unified stable core, never permanently deleted.
* **Dynamic halo:** temporary working set activated for the current situation.
* **Decision (`UCM-Decision`):** commitment carrying explicit pointers (`derived_from`) to the UCMs actually consulted at decision time.
* **Action (`UCM-Action`):** execution state linked to the decision, distinguishing **executed**, **deliberate-hold**, and **decayed** non-action.

---

## 4. Conceptual Transition Mechanisms

* **Core activation:** new input matches relevant clusters and pulls only pertinent UCMs into the working set (constructive recall).
* **Consolidation:** repeated reuse strengthens a UCM toward crystallization, slowing decay.
* **Local update:** adding or modifying a UCM updates only its local cluster neighborhood, avoiding global graph reorganization.

---

## 5. Knowledge Representation Model

Knowledge is modeled as a **graph of nodes connected by typed directional relations** rather than a flat list or strict tree. This enables multi-cluster membership, unexpected cross-domain bridges, and local updates.

---

## 6. Two Unresolved Tensions: Operational Translation

### 6.1 P5 vs P8 (Consolidation vs Human Agency)
* *Conceptual formulation:* **propose/confirm** workflow.
* *Operational alignment (Dec 2026):* with capture workflows already read in full and manually validated upstream (direct notes, Obsidian Connector, newsletter reader, validated AI pipelines), a redundant per-file `pending-confirmation` queue during background sync is unnecessary. Explicit human confirmation stays focused on the **Decision Ledger** (write confirmation and post-mortems).

### 6.2 Measurability of P8 (Cognitive Atrophy Risk)
* Remains theoretically open (C2/C9 have weak direct measurability).
* A rough alarm signal (accepting every suggestion without correction) was noted in principle. Per-note confirmation telemetry is absent in code; critical review occurs upstream during full reading and at Decision Ledger post-mortem reviews.

---

## 7. System Boundaries

* **Inside ATENA:** UCMs, clusters, stable core, dynamic halo, decisions, actions, linking, activation, consolidation.
* **Outside ATENA:** raw experience channels (emails, meetings, articles) and external execution channels.

---

## 8. Operational Summary

| Element | Current Design Decision |
|---|---|
| UCM boundary | Decided by the user at capture time |
| UCM provenance | Automatic and minimal, validated when informing decisions |
| Link to existing cluster | Automatic for notes validated upstream (`TaxonomyService`, 10 closed domains) |
| New thematic cluster creation | Explicit human initiative (deferred until themes grow beyond the 10 domains; `projects`/`courses` remain dynamic) |
| Dormant cluster | Preserved permanently, retrievable at higher cost |
| Decision references | Explicit `derived_from` wikilinks to consulted notes |
| Non-action | Tracked via `action_status` (`pending`, `executed`, `deliberate-hold`, `decayed`) |
| Consolidation | Automatic for upstream-validated notes; explicit human review on Decision Ledger |
| Network update | Local to affected neighborhood |
| Knowledge model | Graph with typed directional edges (`extends`, `implements`, `prerequisite`, `contradicts`, `related`) |
| Atrophy risk (P8) | Mitigated upstream via full reading and post-mortems; per-note telemetry absent |
