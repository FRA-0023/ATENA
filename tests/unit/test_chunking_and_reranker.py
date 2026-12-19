"""Unit tests for Parent-Child ChunkingService and LLMRerankerAdapter."""

from atena.adapters.llm_reranker import LLMRerankerAdapter
from atena.services.chunking_service import ChunkingService


def test_chunking_splits_by_headings_and_preserves_parent() -> None:
    chunker = ChunkingService(max_words=60, overlap_words=10)
    md = (
        "Introductory paragraph.\n\n"
        "## Section Alpha\n"
        + " ".join(f"alpha{i}" for i in range(80))
        + "\n\n## Section Beta\nShort beta text."
    )
    chunks = chunker.split_note("ucm-1", "Test Note", md)
    assert len(chunks) >= 3
    alpha_chunks = [c for c in chunks if c.parent_heading == "Section Alpha"]
    assert len(alpha_chunks) == 2
    assert "alpha79" in alpha_chunks[0].parent_content


def test_llm_reranker_scores_and_falls_back_on_error() -> None:
    class GoodLLM:
        def generate(self, prompt: str, system_instruction: str = "") -> str:
            return '[{"id": "c2", "score": 0.95}, {"id": "c1", "score": 0.40}]'

    reranker = LLMRerankerAdapter(GoodLLM())
    res = reranker.rerank("query", [("c1", "text1"), ("c2", "text2")], top_k=2)
    assert res[0] == ("c2", 0.95)

    class BrokenLLM:
        def generate(self, prompt: str, system_instruction: str = "") -> str:
            raise RuntimeError("API offline")

    fallback = LLMRerankerAdapter(BrokenLLM()).rerank("query", [("c1", "text1"), ("c2", "text2")], top_k=2)
    assert [doc_id for doc_id, _ in fallback] == ["c1", "c2"]
