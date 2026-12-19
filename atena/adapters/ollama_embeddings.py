"""Local Ollama embedding adapter implementing EmbeddingProvider."""

from __future__ import annotations

import os
import time

import ollama

from atena.adapters.logger import redact_secrets


class OllamaEmbeddingProvider:
    def __init__(
        self,
        model: str = "bge-m3",
        timeout: float = 300.0,
        keep_alive: str | None = None,
    ) -> None:
        self._model = model
        # 300s timeout absorbs cold-start model loading into RAM on 16 GB machines
        self._client = ollama.Client(timeout=timeout)
        self._keep_alive = keep_alive if keep_alive is not None else os.getenv("OLLAMA_KEEP_ALIVE", "5m")

    def embed(self, text: str) -> list[float]:
        max_retries = 3
        base_delay = 2.0

        for attempt in range(max_retries):
            try:
                response = self._client.embeddings(
                    model=self._model,
                    prompt=text,
                    keep_alive=self._keep_alive,
                )
                return response["embedding"]
            except Exception as exc:
                if attempt == max_retries - 1:
                    raise RuntimeError(
                        f"Ollama embedding failed after {max_retries} attempts: {redact_secrets(str(exc))}"
                    ) from exc
                time.sleep(base_delay * (2**attempt))
        return []

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Embed multiple texts in a single /api/embed request, falling back to serial calls if unsupported."""
        if not texts:
            return []
        if not hasattr(self._client, "embed"):
            return [self.embed(t) for t in texts]

        max_retries = 3
        base_delay = 2.0
        for attempt in range(max_retries):
            try:
                response = self._client.embed(
                    model=self._model,
                    input=texts,
                    keep_alive=self._keep_alive,
                )
                return [list(vec) for vec in response["embeddings"]]
            except Exception as exc:
                if attempt == max_retries - 1:
                    return [self.embed(t) for t in texts]
                time.sleep(base_delay * (2**attempt))
        return []
