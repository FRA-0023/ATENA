"""Unit tests for automatic volatility classification on newly synced notes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import frontmatter

from atena.adapters.json_state_manifest import JsonStateManifest
from atena.services.sync_service import VaultSyncService


class _FakeEmbeddings:
    def embed(self, text: str) -> list[float]:
        return [0.1, 0.2, 0.3]

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        return [[0.1, 0.2, 0.3] for _ in texts]


class _FakeClusterIndex:
    def upsert_chunks(self, chunks: list[Any], embeddings: list[list[float]]) -> None:
        return None

    def delete_note(self, ucm_id: str) -> None:
        return None

    def get_all_ids(self) -> set[str]:
        return set()


class _FakeLLM:
    def __init__(self, response: str) -> None:
        self._response = response
        self.calls: int = 0

    def generate(self, prompt: str) -> str:
        self.calls += 1
        return self._response


def _build_sync(tmp_path: Path, llm: Any = None) -> tuple[Path, VaultSyncService]:
    vault = tmp_path / "vault"
    vault.mkdir(parents=True)
    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    svc = VaultSyncService(
        vault_dir=str(vault),
        manifest=manifest,
        embeddings=_FakeEmbeddings(),  # type: ignore[arg-type]
        cluster_index=_FakeClusterIndex(),  # type: ignore[arg-type]
        llm=llm,
    )
    return vault, svc


def test_sync_assigns_volatility_via_llm_and_preserves_existing(tmp_path: Path) -> None:
    llm = _FakeLLM('{"volatility": "medium"}')
    vault, svc = _build_sync(tmp_path, llm=llm)

    new_note = vault / "Knowledge" / "WebClips" / "Platform Algorithm Shift.md"
    new_note.parent.mkdir(parents=True)
    new_note.write_text("# Platform Algorithm Shift\nHow LinkedIn distribution changed this quarter.\n", encoding="utf-8")

    existing_note = vault / "Knowledge" / "UNIMIB" / "Math Theory.md"
    existing_note.parent.mkdir(parents=True)
    existing_note.write_text("---\nvolatility: low\n---\n# Math Theory\nLinear algebra proofs.\n", encoding="utf-8")

    svc.sync_vault()

    post_new = frontmatter.load(new_note)
    assert post_new.get("volatility") == "medium"
    assert post_new.get("verification_status") == "unverified"
    assert post_new.get("data_review") is not None

    post_existing = frontmatter.load(existing_note)
    assert post_existing.get("volatility") == "low"
    assert llm.calls == 1


def test_sync_volatility_multi_signal_fallback_without_llm(tmp_path: Path) -> None:
    vault, svc = _build_sync(tmp_path, llm=None)

    high_note = vault / "Knowledge" / "Agents" / "API Pricing 2027.md"
    high_note.parent.mkdir(parents=True)
    high_note.write_text(
        "# API Pricing 2027\nSee https://openai.com/pricing for token pricing ($5/1M) and tier quotas.\n",
        encoding="utf-8",
    )

    med_note = vault / "Knowledge" / "WebClips" / "EU AI Act Guide.md"
    med_note.parent.mkdir(parents=True)
    med_note.write_text(
        "# EU AI Act Guide\nCompliance timeline under AI Act and GDPR for LLM deployments in 2027.\n",
        encoding="utf-8",
    )

    low_note = vault / "Knowledge" / "UNIBS" / "Linear Algebra.md"
    low_note.parent.mkdir(parents=True)
    low_note.write_text("# Linear Algebra\nEigenvalues, eigenvectors, and orthogonal projections.\n", encoding="utf-8")

    svc.sync_vault()

    assert frontmatter.load(high_note).get("volatility") == "high"
    assert frontmatter.load(high_note).get("verification_status") == "unverified"
    assert frontmatter.load(med_note).get("volatility") == "medium"
    assert frontmatter.load(low_note).get("volatility") == "low"
