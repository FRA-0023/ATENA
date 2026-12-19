"""
Domain entities for ATENA.

Zero external dependencies (no Ollama, ChromaDB, or filesystem I/O):
this module encodes pure business invariants in isolation from adapters.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any


class ConsolidationState(StrEnum):
    ALONE = "alone"
    CORE = "nucleo"


class ProposalState(StrEnum):
    PENDING = "da-confermare"
    CONFIRMED = "confermata"


class RelationType(StrEnum):
    EXTENDS = "extends"
    CONTRADICTS = "contradicts"
    IMPLEMENTS = "implements"
    PREREQUISITE = "prerequisite"
    SUPPORTS = "supporta"
    GENERATES = "genera"
    DECIDES_ON = "decide-su"
    RELATED = "related"


class NoteLifecycleState(StrEnum):
    ACTIVE = "attiva"
    DORMANT = "dormiente"
    ARCHIVED = "archiviata"


class EpistemicType(StrEnum):
    FACT = "fatto"
    ESTIMATE = "stima"
    HYPOTHESIS = "ipotesi"


@dataclass(frozen=True)
class Relation:
    """Directional typed edge between two UCM nodes."""

    relation_type: RelationType
    target_id: str


@dataclass(frozen=True)
class ClusterProposal:
    """Candidate cluster assignment awaiting user or automated confirmation."""

    cluster: str
    score: float


@dataclass(frozen=True)
class ChunkRecord:
    """
    Child chunk linked to its parent section/document.
    Decouples the retrieval unit (fine-grained child) from the LLM synthesis unit (parent context).
    """

    chunk_id: str
    ucm_id: str
    parent_heading: str
    content: str
    parent_content: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class UCM:
    """
    Minimum Cognitive Unit (Unità Cognitiva Minima).

    Domain invariants:
    - id, timestamp, and origin remain immutable after creation so provenance stays auditable.
    - A confirmed UCM requires at least one domain/cluster or typed relation to prevent orphan nodes.
    """

    id: str
    timestamp: datetime
    origin: str
    content: str
    consolidation_state: ConsolidationState = ConsolidationState.ALONE
    proposal_state: ProposalState = ProposalState.PENDING
    domain: str = ""
    doc_type: str = "concept"
    source_channel: str = "manual"
    cluster: list[str] = field(default_factory=list)
    projects: list[str] = field(default_factory=list)
    courses: list[str] = field(default_factory=list)
    related: list[str] = field(default_factory=list)
    derived_from: list[str] = field(default_factory=list)
    leads_to: list[str] = field(default_factory=list)
    extends: list[str] = field(default_factory=list)
    contradicts: list[str] = field(default_factory=list)
    implements: list[str] = field(default_factory=list)
    prerequisite: list[str] = field(default_factory=list)
    topics: list[str] = field(default_factory=list)
    proposed_clusters: list[ClusterProposal] = field(default_factory=list)
    relations: list[Relation] = field(default_factory=list)
    cognitive_weight: float = 1.0
    lifecycle_state: NoteLifecycleState = NoteLifecycleState.ACTIVE
    raw_post: Any = field(default=None, repr=False, compare=False)

    def extract_wikilinks_and_topics(self) -> list[str]:
        """Extract semantic wikilinks and hashtags while filtering out media assets and placeholders."""
        wikilinks = re.findall(r"\[\[(.*?)\]\]", self.content)
        hashtags = re.findall(r"#([a-zA-Z0-9_\-]+)", self.content)
        concepts: set[str] = set()
        for w in wikilinks:
            concept = w.split("|")[0].split("#")[0].strip()
            if (
                concept
                and "],[" not in concept
                and not re.match(r"^[\d\s.,/\-]+$", concept)
                and not re.search(r"\.(png|jpg|jpeg|gif|webp|svg|pdf|mp4|mov)$", concept, re.IGNORECASE)
                and not re.match(r"^(image|untitled)[_\-\d]*$", concept, re.IGNORECASE)
            ):
                concepts.add(concept)
        for h in hashtags:
            if (
                h.lower() not in ("header", "title", "toc", "hub")
                and not re.match(r"^(image|untitled)[_\-\d]*$", h, re.IGNORECASE)
                and not re.search(r"\.(png|jpg|jpeg|gif)$", h, re.IGNORECASE)
            ):
                concepts.add(h)
        return sorted(concepts)

    def generate_obsidian_tags(self) -> list[str]:
        """Build clean tag slugs excluding broad domain names to avoid redundant graph noise."""
        tags_set: set[str] = set()
        cat_slugs = [
            re.sub(r"[^\w-]", "", str(c).replace("[[", "").replace("]]", "").lower().replace(" ", "-")).strip("-")
            for c in self.cluster
        ]
        for t in self.topics + self.extract_wikilinks_and_topics():
            tag_slug = re.sub(r"[^\w-]", "", t.lower().replace(" ", "-")).strip("-")
            if (
                tag_slug
                and len(tag_slug) > 2
                and tag_slug not in cat_slugs
                and not re.search(r"(png|jpg|jpeg|gif|untitled)", tag_slug)
                and not tag_slug.startswith("image")
            ):
                tags_set.add(tag_slug)
        return sorted(tags_set)

    def is_confirmed(self) -> bool:
        return self.proposal_state == ProposalState.CONFIRMED

    def suggest_filename(self) -> str:
        """Derive a human-readable Obsidian filename from the first non-empty heading or line."""
        first_line = next((line for line in self.content.strip().splitlines() if line.strip()), "")
        if not first_line:
            return self.id
        title = first_line.lstrip("#").strip()
        slug = re.sub(r"[^\w\s-]", "", title, flags=re.UNICODE).strip()
        slug = re.sub(r"[\s-]+", "_", slug)
        slug = slug[:60].strip("_")
        return slug or self.id

    def satisfies_connectivity_invariant(self) -> bool:
        """Ensure confirmed units are anchored to at least one domain/cluster or explicit relation."""
        if not self.is_confirmed():
            return True
        return bool(self.cluster) or bool(self.domain) or bool(self.relations)

    def confirm_clusters(self, chosen_clusters: list[str]) -> None:
        """Lock in user-approved clusters and transition proposal state to confirmed."""
        if not chosen_clusters:
            raise ValueError("Cannot confirm a UCM without at least one cluster or relation.")
        self.cluster = chosen_clusters
        self.proposal_state = ProposalState.CONFIRMED

    def compute_weight_and_state(
        self,
        inactivity_days: int,
        inbound_links_count: int,
        inactivity_threshold_days: int = 90,
        decay_factor: float = 0.3,
    ) -> tuple[float, NoteLifecycleState]:
        """
        Compute cognitive weight and lifecycle state from inbound citations and recency.
        Inbound links protect a note from decay because downstream notes still depend on it.
        """
        if inbound_links_count > 0 or inactivity_days <= inactivity_threshold_days:
            return 1.0, NoteLifecycleState.ACTIVE

        if inactivity_days > (inactivity_threshold_days * 2):
            weight = round(max(0.1, decay_factor / 2.0), 2)
            return weight, NoteLifecycleState.ARCHIVED

        weight = round(max(0.1, decay_factor), 2)
        return weight, NoteLifecycleState.DORMANT
