"""
Google Gemini LLM adapter implementing LLMProvider.
Retries transient rate-limit and network errors with exponential backoff.
"""

from __future__ import annotations

import os
import re
import time

from google import genai
from google.genai import types

from atena.adapters.logger import get_logger, redact_secrets
from atena.domain.ports import LLMProvider

logger = get_logger(__name__)


class GeminiLLMAdapter(LLMProvider):
    """Decouples domain services from the Google GenAI SDK."""

    def __init__(
        self,
        model_name: str = "gemini-2.5-flash",
        min_interval_seconds: float = 0.0,
        circuit_breaker_threshold: int = 3,
        circuit_cooldown_seconds: float = 120.0,
    ) -> None:
        self.api_key = os.getenv("GEMINI_API_KEY")
        self.client = genai.Client(api_key=self.api_key) if self.api_key else None
        if not self.client:
            logger.warning("GEMINI_API_KEY missing in .env; LLM reasoning features are disabled.")
        self.model_name = model_name
        self._min_interval_seconds = max(0.0, float(min_interval_seconds))
        self._last_call_ts = 0.0
        self._circuit_breaker_threshold = max(1, int(circuit_breaker_threshold))
        self._circuit_cooldown_seconds = max(0.0, float(circuit_cooldown_seconds))
        self._consecutive_transient_failures = 0
        self._circuit_open_until = 0.0

    @staticmethod
    def _is_transient_rate_or_unavailable(exc_text: str) -> bool:
        return any(code in exc_text for code in ("429", "503", "UNAVAILABLE", "RESOURCE_EXHAUSTED"))

    @staticmethod
    def _extract_retry_delay(exc_text: str) -> float | None:
        match = re.search(r"retry in ([0-9]+(?:\.[0-9]+)?)s|retryDelay['\"]?:\s*['\"]([0-9]+(?:\.[0-9]+)?)s", exc_text)
        if not match:
            return None
        val = match.group(1) or match.group(2)
        return float(val)

    def generate(self, prompt: str, system_instruction: str = "", max_retries: int = 4) -> str:
        """Generate text with exponential backoff on transient API failures."""
        if not self.client:
            raise RuntimeError("GEMINI_API_KEY is not configured in .env.")

        now = time.monotonic()
        if self._circuit_open_until > now:
            remaining = self._circuit_open_until - now
            raise RuntimeError(f"Gemini circuit breaker open ({remaining:.0f}s remaining).")

        config = types.GenerateContentConfig(
            system_instruction=system_instruction if system_instruction else None
        )

        delay = 2.0
        for attempt in range(max_retries):
            if self._min_interval_seconds > 0.0 and self._last_call_ts > 0.0:
                elapsed = time.monotonic() - self._last_call_ts
                if elapsed < self._min_interval_seconds:
                    time.sleep(self._min_interval_seconds - elapsed)
            try:
                self._last_call_ts = time.monotonic()
                response = self.client.models.generate_content(
                    model=self.model_name,
                    contents=prompt,
                    config=config,
                )
                self._consecutive_transient_failures = 0
                return response.text or ""
            except Exception as exc:
                exc_text = redact_secrets(str(exc))
                logger.warning("Gemini attempt %d/%d failed: %s", attempt + 1, max_retries, exc_text)
                if "PerDay" in exc_text or "daily" in exc_text.lower():
                    raise RuntimeError(f"Gemini daily quota exhausted: {exc_text}") from exc
                if self._is_transient_rate_or_unavailable(exc_text):
                    self._consecutive_transient_failures += 1
                    if self._consecutive_transient_failures >= self._circuit_breaker_threshold:
                        self._circuit_open_until = time.monotonic() + self._circuit_cooldown_seconds
                        logger.warning(
                            "Gemini circuit breaker tripped after %d transient failures; cooling down for %.0fs.",
                            self._consecutive_transient_failures,
                            self._circuit_cooldown_seconds,
                        )
                        raise RuntimeError(f"Gemini circuit breaker open: {exc_text}") from exc
                if attempt < max_retries - 1:
                    retry_hint = self._extract_retry_delay(exc_text)
                    wait_s = min(65.0, retry_hint + 1.5) if retry_hint is not None else delay
                    time.sleep(wait_s)
                    delay *= 2
                else:
                    logger.error("Gemini inference failed permanently: %s", exc_text)
                    raise RuntimeError(f"Gemini inference error: {exc_text}") from exc
        return ""
