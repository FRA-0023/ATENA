"""Local Ollama LLM adapter implementing LLMProvider."""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any, Literal

import ollama

from atena.adapters.logger import get_logger, redact_secrets
from atena.domain.ports import LLMProvider

logger = get_logger(__name__)


class OllamaLLMAdapter(LLMProvider):
    """Decouples domain services from direct HTTP calls to the local Ollama server."""

    def __init__(
        self,
        model_name: str = "qwen3:8b",
        timeout: float = 60.0,
        keep_alive: str | None = None,
        format_json: bool = False,
        think: bool | None = None,
        options: dict[str, object] | None = None,
    ) -> None:
        self.model_name = model_name
        self._client = ollama.Client(timeout=timeout)
        self._keep_alive = keep_alive if keep_alive is not None else os.getenv("OLLAMA_KEEP_ALIVE", "5m")
        self._format_json = format_json
        self._think = think
        self._options: Mapping[str, Any] | None = options

    def generate(self, prompt: str, system_instruction: str = "") -> str:
        fmt: Literal["json"] | None = "json" if self._format_json else None
        try:
            response = self._client.generate(
                model=self.model_name,
                prompt=prompt,
                system=system_instruction,
                stream=False,
                keep_alive=self._keep_alive,
                format=fmt,
                think=self._think,
                options=self._options,
            )
            return str(response.get("response", "") or "")
        except Exception as exc:
            safe_exc = redact_secrets(str(exc))
            logger.error("Ollama generate error (%s): %s", self.model_name, safe_exc)
            raise RuntimeError(f"Ollama inference error: {safe_exc}") from exc
