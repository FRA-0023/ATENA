"""Unit tests for ChromaClusterIndex cluster proposal and chunk metadata lookup."""

from pathlib import Path
from unittest.mock import MagicMock

from atena.adapters.chroma_cluster_index import ChromaClusterIndex
from atena.domain.entities import ChunkRecord
from atena.services.taxonomy_service import TaxonomyService


def test_propose_clusters_reads_domain_from_chunks_and_clamps_top_k(tmp_path: Path) -> None:
    index = ChromaClusterIndex(db_path=str(tmp_path / "chroma"), collection_name="test_chunks")
    chunk = ChunkRecord(
        chunk_id="ucm-1::chunk_0",
        ucm_id="ucm-1",
        parent_heading="RAG",
        content="Hybrid retrieval with dense embeddings.",
        parent_content="## RAG\nHybrid retrieval with dense embeddings.",
        metadata={"domain": "Software & Agents", "type": "concept"},
    )
    index.register_chunks([chunk], [[1.0, 0.0, 0.0]])

    proposals = index.propose_clusters([1.0, 0.0, 0.0], top_k=5)
    assert len(proposals) == 1
    assert proposals[0].cluster == "Software & Agents"
    assert proposals[0].score >= 0.99

    emb = MagicMock()
    emb.embed.return_value = [1.0, 0.0, 0.0]
    facets = TaxonomyService().infer_facets(
        content="Untagged note with zero keyword matches.",
        raw_categories=[],
        rel_parents=[],
        embedding_provider=emb,
        cluster_index=index,
    )
    assert facets.domain == "Software & Agents"


def test_propose_clusters_prefers_legacy_cluster_and_handles_empty_index(tmp_path: Path) -> None:
    index = ChromaClusterIndex(db_path=str(tmp_path / "chroma_empty"), collection_name="test_legacy")
    assert index.propose_clusters([1.0, 0.0, 0.0], top_k=5) == []

    index.register("ucm-doc", [0.0, 1.0, 0.0], ["Data Science & Analytics"])
    proposals = index.propose_clusters([0.0, 1.0, 0.0], top_k=3)
    assert len(proposals) == 1
    assert proposals[0].cluster == "Data Science & Analytics"
    assert index.propose_clusters([0.0, 1.0, 0.0], top_k=0) == []


def test_chroma_similarity_guards_nonpositive_top_k_and_resolves_chunk_embeddings(tmp_path: Path) -> None:
    index = ChromaClusterIndex(db_path=str(tmp_path / "chroma_guards"), collection_name="test_guards")
    chunk = ChunkRecord(
        chunk_id="ucm-1::chunk_0",
        ucm_id="ucm-1",
        parent_heading="RAG",
        content="Hybrid retrieval.",
        parent_content="## RAG\nHybrid retrieval.",
        metadata={"domain": "Software & Agents", "type": "concept"},
    )
    index.register_chunks([chunk], [[1.0, 0.0, 0.0]])

    assert index.find_similar_chunks([1.0, 0.0, 0.0], top_k=0) == []
    assert index.find_similar_chunks_batch([[1.0, 0.0, 0.0]], top_k=0) == [[]]
    assert index.find_similar_notes([1.0, 0.0, 0.0], top_k=0) == []
    assert index.find_similar_notes([1.0, 0.0, 0.0], top_k=2) == [("ucm-1", 1.0)]
    emb = index.get_embedding("ucm-1")
    assert emb is not None
    assert len(emb) == 3

