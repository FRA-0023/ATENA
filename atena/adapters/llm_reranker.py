"""
Lightweight LLM-based precision reranker implementing RerankerProvider.
Avoids heavy local PyTorch/Cross-Encoder dependencies while delivering second-stage
query-chunk relevance scoring with deterministic fallback to RRF order.
"""

from __future__ import annotations

import json

from atena.adapters.logger import get_logger
from atena.domain.ports import LLMProvider

logger = get_logger(__name__)


class LLMRerankerAdapter:
    """Scores candidate (doc_id, text) pairs against a query in a single batched LLM call."""

    def __init__(self, llm: LLMProvider) -> None:
        self._llm = llm

    def rerank(
        self,
        query: str,
        documents: list[tuple[str, str]],
        top_k: int = 5,
    ) -> list[tuple[str, float]]:
        if not documents:
            return []

        candidates_payload = [
            {"id": doc_id, "snippet": text[:600].replace("\n", " ").strip()}
            for doc_id, text in documents
        ]

        system_instruction = (
            "You are a precision Information Retrieval reranker. "
            "Score each candidate snippet from 0.0 to 1.0 based on how directly it answers or provides "
            "factual evidence for the user query. "
            "Return ONLY a JSON array of objects: [{\"id\": \"...\", \"score\": 0.95}, ...] sorted descending by score."
        )
        prompt = f"QUERY: {query}\n\nCANDIDATES:\n{json.dumps(candidates_payload, ensure_ascii=False)}"

        try:
            raw = self._llm.generate(prompt=prompt, system_instruction=system_instruction)
            cleaned = raw.replace("```json", "").replace("```", "").strip()
            parsed = json.loads(cleaned)
            if not isinstance(parsed, list):
                raise ValueError("Reranker output is not a JSON list.")

            valid_ids = {doc_id for doc_id, _ in documents}
            scored: list[tuple[str, float]] = []
            seen: set[str] = set()
            for item in parsed:
                if not isinstance(item, dict):
                    continue
                doc_id = str(item.get("id", ""))
                if doc_id in valid_ids and doc_id not in seen:
                    score = float(item.get("score", 0.0))
                    scored.append((doc_id, max(0.0, min(1.0, score))))
                    seen.add(doc_id)

            if not scored:
                raise ValueError("Reranker returned no valid candidate IDs.")

            scored.sort(key=lambda x: x[1], reverse=True)
            return scored[:top_k]
        except Exception as exc:
            # Preserve Stage-1 RRF order if the LLM reranker is unavailable or returns malformed JSON
            logger.warning("Reranker fallback triggered (%s); keeping Stage-1 RRF order.", exc)
            return [(doc_id, round(1.0 / (idx + 1), 4)) for idx, (doc_id, _) in enumerate(documents[:top_k])]
