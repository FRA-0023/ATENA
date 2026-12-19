"""Unit tests for BM25Index and Reciprocal Rank Fusion (RRF)."""

from atena.adapters.bm25_index import BM25Index, reciprocal_rank_fusion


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
