"""Unit tests for BM25Index and Reciprocal Rank Fusion (RRF)."""

from atena.adapters.bm25_index import (
    BM25Index,
    compute_corpus_fingerprint,
    reciprocal_rank_fusion,
)


def test_bm25_ranks_exact_acronyms_higher() -> None:
    idx = BM25Index()
    idx.index_documents(
        {
            "d1": "General notes on machine learning and neural architectures.",
            "d2": "ATENA uses Okapi BM25 and RRF for exact acronym matching.",
        }
    )
    scores = idx.get_scores("BM25 RRF")
    assert scores[0][0] == "d2"


def test_reciprocal_rank_fusion_combines_rankings() -> None:
    dense = [("d1", 0.9), ("d2", 0.8), ("d3", 0.7)]
    sparse = [("d2", 5.2), ("d4", 3.1), ("d1", 1.0)]
    fused = reciprocal_rank_fusion(dense, sparse, top_k=3)
    top_ids = [doc_id for doc_id, _ in fused]
    assert set(top_ids[:2]) == {"d1", "d2"}


def test_bm25_save_and_load_with_fingerprint(tmp_path) -> None:
    idx = BM25Index()
    idx.index_documents({"c1": "ATENA fast query cache", "c2": "Obsidian graph links"})
    cache_file = tmp_path / "bm25_cache.json"
    idx.save(cache_file, fingerprint="2:42")

    loaded = BM25Index.load(cache_file, expected_fingerprint="2:42")
    assert loaded is not None
    assert loaded.get_scores("ATENA")[0][0] == "c1"
    assert BM25Index.load(cache_file, expected_fingerprint="stale") is None


def test_corpus_fingerprint_detects_equal_length_edits() -> None:
    fp_a = compute_corpus_fingerprint([("u1", "Decision", "status: pending")])
    fp_b = compute_corpus_fingerprint([("u1", "Decision", "status: settled")])
    assert fp_a != fp_b
    assert fp_a == compute_corpus_fingerprint([("u1", "Decision", "status: pending")])


def test_cli_search_reuses_persisted_bm25_cache(tmp_path, capsys) -> None:
    from datetime import datetime
    from unittest.mock import MagicMock, patch

    from atena.domain.entities import UCM, ConsolidationState, ProposalState
    from atena_cli import cmd_search

    chroma_dir = tmp_path / "data" / "chroma"
    chroma_dir.mkdir(parents=True)
    note = UCM(
        id="ucm-1",
        timestamp=datetime(2026, 1, 1),
        origin="test",
        content="# Cache Note\n\n## Retrieval\nBM25 exact acronym hit.",
        consolidation_state=ConsolidationState.ALONE,
        proposal_state=ProposalState.CONFIRMED,
        domain="Software & Agents",
        cluster=["Software & Agents"],
    )
    mock_storage = MagicMock()
    mock_storage.list_all_ucm.return_value = [note]
    mock_storage.load_ucm.return_value = note
    mock_emb = MagicMock()
    mock_emb.embed.return_value = [0.1, 0.2]
    mock_idx = MagicMock()
    mock_idx.find_similar_chunks.return_value = []
    cfg = {"vault_dir": str(tmp_path), "chroma_dir": str(chroma_dir)}

    with (
        patch("atena_cli.get_components", return_value=(cfg, str(tmp_path), mock_emb, mock_idx, mock_storage)),
        patch("atena_cli.OllamaManager"),
    ):
        cmd_search("BM25", top_k=2, as_json=True, hybrid=True)
        cache_file = tmp_path / "data" / "bm25_index.json"
        assert cache_file.exists()
        capsys.readouterr()

        with patch("atena_cli.BM25Index.index_documents", side_effect=AssertionError("Should reuse cache")):
            cmd_search("BM25", top_k=2, as_json=True, hybrid=True)
        out = capsys.readouterr().out
        assert "ucm-1" in out
