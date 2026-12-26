"""
Hexagonal architecture ports (Protocol interfaces).

Services depend strictly on these protocols so infrastructure adapters
(ChromaDB, Ollama, Gemini, Obsidian filesystem) remain swappable.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol

from atena.domain.entities import UCM, ChunkRecord, ClusterProposal


class EmbeddingProvider(Protocol):
    """Converts text into a dense floating-point vector."""

    def embed(self, text: str) -> list[float]: ...


class BatchEmbeddingProvider(EmbeddingProvider, Protocol):
    """Optional batch extension for embedding multiple queries in one round-trip."""

    def embed_batch(self, texts: list[str]) -> list[list[float]]: ...


class LLMProvider(Protocol):
    """Generative language model interface for planning, HyDE, and synthesis."""

    def generate(self, prompt: str, system_instruction: str = "") -> str: ...


class RerankerProvider(Protocol):
    """Second-stage precision reranker scoring query-document relevance pairs."""

    def rerank(
        self,
        query: str,
        documents: list[tuple[str, str]],
        top_k: int = 5,
    ) -> list[tuple[str, float]]: ...


class ClusterIndex(Protocol):
    """Vector index supporting both document-level similarity and chunk-level retrieval."""

    def propose_clusters(self, embedding: list[float], top_k: int = 3) -> list[ClusterProposal]: ...

    def register(
        self,
        ucm_id: str,
        embedding: list[float],
        clusters: list[str],
        cognitive_weight: float = 1.0,
        lifecycle_state: str = "attiva",
    ) -> None: ...

    def update(
        self,
        ucm_id: str,
        embedding: list[float],
        clusters: list[str],
        cognitive_weight: float = 1.0,
        lifecycle_state: str = "attiva",
    ) -> None: ...

    def register_chunks(
        self,
        chunks: list[ChunkRecord],
        embeddings: list[list[float]],
    ) -> None: ...

    def remove(self, ucm_id: str) -> None: ...

    def remove_by_ucm(self, ucm_id: str) -> None: ...

    def find_similar_notes(self, embedding: list[float], top_k: int = 5) -> list[tuple[str, float]]: ...

    def find_similar_chunks(self, embedding: list[float], top_k: int = 20) -> list[dict[str, Any]]: ...

    def update_metadata(self, ucm_id: str, metadatas: dict[str, Any]) -> None: ...

    def get_embedding(self, ucm_id: str) -> list[float] | None: ...


class StateManifest(Protocol):
    """Tracks SHA-256 content hashes to skip unchanged vault files during incremental sync."""

    def get_entry(self, relative_path: str) -> dict[str, Any] | None: ...

    def save_entry(
        self,
        relative_path: str,
        ucm_id: str,
        content_hash: str,
        modified_timestamp: str,
        status: str = "indexed",
        file_size: int | None = None,
        mtime_ns: int | None = None,
        categories: list[str] | None = None,
        body_hash: str | None = None,
    ) -> None: ...

    def remove_entry(self, relative_path: str) -> None: ...

    def list_all(self) -> dict[str, Any]: ...

    def compute_hash(self, text: str) -> str: ...


class VaultStorage(Protocol):
    """Persistence interface for reading and writing UCM markdown notes in Obsidian."""

    @property
    def vault_dir(self) -> Path: ...

    def read_raw_notes(self) -> list[tuple[str, str]]: ...

    def save_ucm(self, ucm: UCM) -> None: ...

    def remove_raw(self, file_path: str) -> None: ...

    def load_ucm(self, ucm_id: str) -> UCM: ...

    def load_by_title(self, title_or_stem: str) -> UCM | None: ...

    def update_ucm(self, ucm: UCM) -> None: ...

    def search_notes_by_tag(self, tag: str) -> list[UCM]: ...

    def list_all_ucm(self) -> list[UCM]: ...

    def iter_note_paths(
        self,
        exclude_hubs: bool = True,
        exclude_categories: bool = True,
    ) -> list[Path]: ...

    def read_post(self, file_path: Path) -> tuple[Any, str]: ...

    def write_post(self, file_path: Path, post: Any) -> str: ...
