# ATENA — Phase A: Problem Definition

## 0. Context and Purpose

ATENA (Cognitive Continuity System) is a personal cognitive system designed to build **permanent continuity** across:

`experience → information → knowledge → context → decision → action → new experience`

Founding hypothesis: the primary constraint on modern productivity is **continuous loss of cognitive continuity**: forgetting why decisions were made, losing context across interruptions, scattering knowledge across tools, repeating past research, missing cross-domain links, deciding with incomplete context, and failing to turn experience into reusable knowledge.

This document consolidates Phase A as a critical modeling exercise prior to choosing frameworks or implementation technologies.

---

## 1. Operational Definition of Cognitive Continuity

### 1.1 Why the Naive Framing Failed
The initial phrasing mixed distinct phenomena: loss of decision rationale, disruption of mental working set, archive fragmentation, retrieval failure, lack of conceptual integration, reasoning quality under uncertainty, and broken experience-to-knowledge consolidation. Treating them as one problem leads to naive "save everything" solutions.

### 1.2 Consolidated Definition
> **Cognitive continuity** is the capacity of the system (person + ATENA) to preserve, across transitions between units of cognitive activity, the **structure of meaning** needed to resume reasoning, decisions, or actions without reconstructing rationale and considered alternatives from scratch, in service of **decision coherence over time**.

* It preserves structure of meaning rather than raw data accumulation.
* Decision coherence over time is the end; continuity is the mechanism.
* Continuity and coherence are distinct: a continuous archive can remain internally contradictory, while a coherent framework can stay useful despite forgotten details.

### 1.3 Measurability and Epistemic Limit
Cognitive continuity is measurable only through behavioral proxies:
* **Re-immersion cost:** time and effort to become productive again after an interruption.
* **Repetition rate:** how often prior research or analysis gets redone from scratch.
* **Rationale decay:** ability to reconstruct why a past decision was taken.
* **Index fragmentation:** duplicate isolated representations of the same concept across tools.

**Epistemic limit:** these metrics observe external behavior and artifacts, never internal mental states.

### 1.4 Theoretical Positioning
* **Extended Mind (Clark & Chalmers):** adopted in moderate **cognitive scaffolding** form (Vygotsky / Wood-Bruner-Ross). The human mind stays the primary locus of agency.
* **Augmenting Human Intellect (Engelbart):** focused on reducing friction when applying existing capability.
* **Distributed Cognition (Hutchins):** informs the relational definition of the fundamental unit (Section 2).

---

## 2. Fundamental Unit: the UCM

A **Minimum Cognitive Unit (UCM)** is a concept or judgment, emerging from experience or reasoning, that establishes at least one relation (even weak or situational) with another element in the system (a goal, decision, or concept).

* Unrelated raw thoughts remain noise outside the system.
* Relevance becomes an entry condition (Principle P7) rather than a post-hoc filter applied after capturing everything.

---

## 3. Unified Memory, Knowledge, and Context

Memory and knowledge occupy **one consolidation spectrum** rather than two separate storage bins:
* Low cumulative reinforcement: rapid decay (behaves as **dynamic halo**).
* Above crystallization threshold: slow decay over months (behaves as **stable core**).

**Context** is the projection of this spectrum at a given moment:
* **Stable core:** high-consolidation, low-volatility space organizing multiple initially independent **clusters** inside one unified space so cross-domain bridges remain possible.
* **Dynamic halo:** variable-consolidation, high-volatility working set activated selectively for the current situation.

---

## 4. Recursive Cognitive Cycle

```text
EXPERIENCE (raw, internal or external)
        ↓
Weakly linked UCM (perception + initial association)
        ↓
Activation of relevant STABLE CORE (constructive recall)
        ↓
DYNAMIC HALO (new input × activated core)
        ↓
EVALUATION (satisficing under bounded rationality)
        ↓
UCM-DECISION (traceable commitment: chosen, basis, rejected)
        ↓
UCM-ACTION (execution or non-action: deliberate | decayed)
        ↓
OUTCOME → new EXPERIENCE (retroactively linked to decision/action)
        ↓
[cumulative reinforcement of involved stable core]
        ↓
(loops back to top with no terminal node)
```

Key design consequences:
* Stable core activates **before** evaluation.
* **UCM-decision** and **UCM-action** remain distinct, linked by conformity or divergence.
* Decisions follow **satisficing** (Simon) rather than guaranteed optimality.
* Non-action is a valid outcome carrying a provenance label: **deliberate** vs **decayed** (pathological drop-off).
* Feedback closes onto new **experience**, preserving historical decisions untouched.

---

## 5. Primitive Causes of Cognitive Friction

The seven initial symptoms reduce to **five cognitive causes + one infrastructural cause**:

1. **Traceability failure** (decision → generating UCMs)
2. **Persistence failure** (dynamic halo lost across interruptions)
3. **Activation failure** (existing UCM not recalled when needed)
4. **Relation failure** (heterogeneous UCMs remain unconnected)
5. **Consolidation failure** (experience fails to crystallize)
6. **Substrate failure** (fragmented silos across tools)

Incomplete information during evaluation is a downstream symptom of causes 1 through 6.

---

## 6. Nine Foundational Principles

Organized into **proactive forces** (P3, P4, P5), **braking forces** (P7, P8, P9), and **structural guarantees** (P1, P2, P6):

| # | Principle | Statement | Origin |
|---|---|---|---|
| **P1** | Decision traceability | Every UCM-decision retains explicit persistent pointers to its generating UCMs | Cause #1 |
| **P2** | Gradual halo persistence | Cost to resume an interrupted cycle scales with elapsed time and prior consolidation | Cause #2 |
| **P3** | Contextual core activation | Relevant UCMs surface proactively when needed, beyond explicit pull search | Cause #4 |
| **P4** | Explicit relation | System encourages qualified links across heterogeneous UCMs | Cause #5 |
| **P5** | Active consolidation | System supports (without forcing) crystallization from low-link experience to stable knowledge | Cause #7 |
| **P6** | Unity of stable core | One multi-cluster core regardless of how many tools feed or query it | Cause #3 |
| **P7** | Relevance as entry condition | Information enters as a UCM only with at least one qualified relation | Section 2 |
| **P8** | Non-substitution | No feature may atrophy independent human capability over time | Section 1.4 |
| **P9** | Declared epistemic limit | System observes and reports only behavioral/relational proxies | Section 1.3 |

---

## 7. Evaluation Criteria

* **Level 1 — Admissibility (non-negotiable):**
  * **C1 (P7):** Rejects solutions introducing isolated UCMs.
  * **C2 (P8):** Turning the feature off must return the user to prior friction without loss of baseline capability.
  * **C3 (P9):** Outputs report observable proxies rather than claiming internal mental states.
* **Level 2 — Effectiveness:** C4 resume cost, C5 spontaneous recall rate, C6 relation density across heterogeneous UCMs, C7 effective consolidation rate, C8 core integrity.
* **Level 3 — Balance (C9):** Effectiveness gains on C4–C8 require an explicit qualitative gate check on C2.
