"""Unit tests for ChatService two-stage retrieval, HyDE, Reranker, and save_synthesis."""

from datetime import datetime
from unittest.mock import MagicMock

from atena.domain.entities import UCM, ConsolidationState, ProposalState
from atena.services.chat_service import ChatService


def test_save_synthesis_persists_ucm_with_facets() -> None:
    mock_storage = MagicMock()
    chat_svc = ChatService(
        llm=MagicMock(),
        embedding_provider=MagicMock(),
        cluster_index=MagicMock(),
        vault_storage=mock_storage,
    )

    filename = chat_svc.save_synthesis(
        title="Antifragile RAG Architecture",
        content="Synthesized insight on two-stage retrieval.",
        categories=["Software & Agents"],
    )

    assert filename == "Antifragile_RAG_Architecture"
    mock_storage.save_ucm.assert_called_once()
    saved: UCM = mock_storage.save_ucm.call_args[0][0]
    assert saved.consolidation_state == ConsolidationState.ALONE
    assert saved.proposal_state == ProposalState.CONFIRMED
    assert saved.domain == "Software & Agents"


def test_chat_runs_two_stage_pipeline_with_reranker_and_graph() -> None:
    mock_llm = MagicMock()
    mock_llm.generate.side_effect = [
        '{"sub_queries": ["hybrid search"], "hyde_passage": "Hybrid search combines BM25 and dense vectors via RRF."}',
        "Final synthesis citing [[Hybrid_Search]].",
    ]
    mock_emb = MagicMock()
    mock_emb.embed.return_value = [0.1, 0.2]

    mock_index = MagicMock()
    mock_index.find_similar_chunks.return_value = [
        {
            "chunk_id": "ucm-1::chunk_0",
            "ucm_id": "ucm-1",
            "score": 0.91,
            "parent_heading": "RRF Fusion",
            "content": "RRF combines sparse and dense rankings.",
            "parent_content": "## RRF Fusion\nRRF combines sparse and dense rankings without calibration.",
        }
    ]

    ucm1 = UCM(
        id="ucm-1",
        timestamp=datetime.now(),
        origin="vault",
        content="# Hybrid Search\n## RRF Fusion\nRRF combines sparse and dense rankings.",
        extends=["Cross_Encoder_Rerank"],
    )
    ucm_adj = UCM(
        id="ucm-2",
        timestamp=datetime.now(),
        origin="vault",
        content="# Cross Encoder Rerank\nScores query and chunk pairs jointly for hybrid search.",
    )

    mock_storage = MagicMock()
    mock_storage.list_all_ucm.return_value = [ucm1, ucm_adj]
    mock_storage.load_ucm.return_value = ucm1
    mock_storage.load_by_title.return_value = ucm_adj
    mock_storage.search_notes_by_tag.return_value = []

    mock_reranker = MagicMock()
    mock_reranker.rerank.return_value = [("ucm-1::chunk_0", 0.98)]

    svc = ChatService(
        llm=mock_llm,
        embedding_provider=mock_emb,
        cluster_index=mock_index,
        vault_storage=mock_storage,
        reranker=mock_reranker,
        enable_hyde=True,
        enable_rerank=True,
    )
    reply = svc.chat("How does hybrid search work?")

    assert "[[Hybrid_Search]]" in reply
    mock_reranker.rerank.assert_called_once()


def test_chat_uses_batch_embeddings_batch_chroma_and_bm25_cache(tmp_path) -> None:
    class BatchEmb:
        def __init__(self) -> None:
            self.batch_calls = 0

        def embed(self, text: str) -> list[float]:
            raise AssertionError("Single embed should not be called when embed_batch exists")

        def embed_batch(self, texts: list[str]) -> list[list[float]]:
            self.batch_calls += 1
            return [[0.1, 0.2] for _ in texts]

    class BatchIndex:
        def __init__(self) -> None:
            self.batch_calls = 0

        def find_similar_chunks_batch(self, embeddings: list[list[float]], top_k: int = 20):
            self.batch_calls += 1
            return [
                [
                    {
                        "chunk_id": "ucm-1::chunk_0",
                        "ucm_id": "ucm-1",
                        "score": 0.92,
                        "parent_heading": "Batching",
                        "content": "Batching cuts round-trips.",
                        "parent_content": "## Batching\nBatching cuts round-trips.",
                    }
                ]
                for _ in embeddings
            ]

        def find_similar_chunks(self, embedding: list[float], top_k: int = 20):
            raise AssertionError("Single find_similar_chunks should not be called")

        def find_similar_notes(self, embedding: list[float], top_k: int = 5):
            return []

    mock_llm = MagicMock()
    mock_llm.generate.side_effect = [
        '{"sub_queries": ["batching"], "hyde_passage": "Batching reduces HTTP overhead."}',
        "Answer using [[Batch_Note]].",
        '{"sub_queries": ["batching"], "hyde_passage": "Batching reduces HTTP overhead."}',
        "Second answer using [[Batch_Note]].",
    ]
    ucm1 = UCM(
        id="ucm-1",
        timestamp=datetime.now(),
        origin="vault",
        content="# Batch Note\n## Batching\nBatching cuts round-trips.",
    )
    mock_storage = MagicMock()
    mock_storage.list_all_ucm.return_value = [ucm1]
    mock_storage.search_notes_by_tag.return_value = []

    emb = BatchEmb()
    idx = BatchIndex()
    bm25_cache = tmp_path / "bm25.json"
    svc = ChatService(
        llm=mock_llm,
        embedding_provider=emb,
        cluster_index=idx,
        vault_storage=mock_storage,
        enable_rerank=False,
        bm25_cache_path=bm25_cache,
    )

    reply1 = svc.chat("How does batching help?")
    reply2 = svc.chat("How does batching help again?")

    assert "[[Batch_Note]]" in reply1
    assert "[[Batch_Note]]" in reply2
    assert emb.batch_calls == 2
    assert idx.batch_calls == 2
    assert bm25_cache.exists()


def test_select_diverse_chunks_caps_per_note_to_avoid_microclustering() -> None:
    pool = {
        "a::0": {"ucm_id": "a"},
        "a::1": {"ucm_id": "a"},
        "a::2": {"ucm_id": "a"},
        "a::3": {"ucm_id": "a"},
        "b::0": {"ucm_id": "b"},
        "c::0": {"ucm_id": "c"},
        "d::0": {"ucm_id": "d"},
    }
    ranked = ["a::0", "a::1", "a::2", "a::3", "b::0", "c::0", "d::0"]
    selected = ChatService._select_diverse_chunks(ranked, pool, max_chunks=5, max_per_note=2)
    assert selected == ["a::0", "a::1", "b::0", "c::0", "d::0"]


def test_is_project_status_query_detects_bilingual_operational_cues() -> None:
    assert ChatService._is_project_status_query("A che punto è il progetto ATENA?") is True
    assert ChatService._is_project_status_query("Quali sono i blocchi aperti e il prossimo passo?") is True
    assert ChatService._is_project_status_query("What is the current status and blockers?") is True
    assert ChatService._is_project_status_query("Cos'è il principio di antifragilità?") is False


def test_boost_project_candidates_promotes_project_docs_over_logs() -> None:
    proj_ucm = UCM(
        id="proj-1",
        timestamp=datetime.now(),
        origin="vault",
        content="# Alpha Project\nCurrent state.",
        doc_type="project",
    )
    log_ucm = UCM(
        id="log-1",
        timestamp=datetime.now(),
        origin="vault",
        content="# Old Meeting Log\nOld notes.",
        doc_type="journal",
    )
    chunk_pool = {
        "log-1::0": {"ucm_id": "log-1"},
        "proj-1::0": {"ucm_id": "proj-1"},
        "meta-proj::0": {"ucm_id": "meta-proj", "metadata": {"type": "project"}},
    }
    candidates = [
        ("log-1::0", 0.030),
        ("proj-1::0", 0.025),
        ("meta-proj::0", 0.024),
    ]

    boosted = ChatService._boost_project_candidates(
        candidates, chunk_pool, {"proj-1": proj_ucm, "log-1": log_ucm}
    )

    assert [cid for cid, _ in boosted] == ["proj-1::0", "meta-proj::0", "log-1::0"]


def test_chat_matches_prior_decisions_using_token_overlap() -> None:
    mock_llm = MagicMock()
    mock_llm.generate.side_effect = [
        '{"sub_queries": ["What pricing tier fits enterprise B2B SaaS?"], "hyde_passage": "Enterprise pricing relies on value tiers."}',
        "Answer citing [[SaaS_Pricing_Choice]].",
    ]
    mock_emb = MagicMock()
    mock_emb.embed.return_value = [0.1, 0.2]

    mock_index = MagicMock()
    mock_index.find_similar_chunks.return_value = [
        {
            "chunk_id": "ucm-1::chunk_0",
            "ucm_id": "ucm-1",
            "score": 0.9,
            "parent_heading": "Overview",
            "content": "Enterprise SaaS packaging notes.",
            "parent_content": "## Overview\nEnterprise SaaS packaging notes.",
        }
    ]
    note = UCM(id="ucm-1", timestamp=datetime.now(), origin="vault", content="# Packaging\nEnterprise SaaS packaging notes.")
    decision = UCM(
        id="dec-pricing",
        timestamp=datetime.now(),
        origin="vault",
        content="# Decision: SaaS Pricing Strategy\n\nChosen usage-based tiering for enterprise accounts.",
        topics=["decision"],
    )

    mock_storage = MagicMock()
    mock_storage.list_all_ucm.return_value = [note, decision]
    mock_storage.load_ucm.return_value = note
    mock_storage.search_notes_by_tag.return_value = [decision]

    svc = ChatService(
        llm=mock_llm,
        embedding_provider=mock_emb,
        cluster_index=mock_index,
        vault_storage=mock_storage,
        enable_rerank=False,
    )
    svc.chat("Which pricing tier should we use for B2B SaaS?")

    synth_prompt = mock_llm.generate.call_args_list[1].kwargs["prompt"]
    assert "PRIOR DECISIONS IN LEDGER" in synth_prompt
    assert "Decision_SaaS_Pricing_Strategy" in synth_prompt


