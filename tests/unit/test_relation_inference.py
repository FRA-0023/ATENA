"""Unit tests for RelationInferenceService using VaultStorage and LLMProvider."""

from datetime import datetime
from pathlib import Path

from atena.adapters.obsidian_vault_storage import ObsidianVaultStorage
from atena.domain.entities import UCM, ConsolidationState, ProposalState
from atena.services.relation_inference_service import RelationInferenceService


class _MockEmbeddingProvider:
    def embed(self, text: str) -> list[float]:
        return [0.1, 0.2, 0.3]


class _MockClusterIndex:
    def find_similar_notes(self, embedding: list[float], top_k: int = 5) -> list[tuple[str, float]]:
        return [("ucm-b", 0.85)]


class _MockLLMProvider:
    def generate(self, prompt: str, system_instruction: str = "") -> str:
        return '{"relation": "extends"}'


def test_infer_vault_relations_adds_typed_edge(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    storage = ObsidianVaultStorage(str(vault))

    ucm_a = UCM(
        id="ucm-a",
        timestamp=datetime(2026, 9, 1, 10, 0),
        origin="unit-test",
        content="# Note A\n\nBuilds on Note B.",
        consolidation_state=ConsolidationState.ALONE,
        proposal_state=ProposalState.CONFIRMED,
        domain="Software & Agents",
        cluster=["Software & Agents"],
    )
    ucm_b = UCM(
        id="ucm-b",
        timestamp=datetime(2026, 9, 1, 10, 0),
        origin="unit-test",
        content="# Note B\n\nFoundational concept.",
        consolidation_state=ConsolidationState.ALONE,
        proposal_state=ProposalState.CONFIRMED,
        domain="Software & Agents",
        cluster=["Software & Agents"],
    )
    storage.save_ucm(ucm_a)
    storage.save_ucm(ucm_b)

    svc = RelationInferenceService(
        vault_storage=storage,
        cluster_index=_MockClusterIndex(),
        embedding_provider=_MockEmbeddingProvider(),
        llm_provider=_MockLLMProvider(),
    )
    result = svc.infer_vault_relations()
    assert result["notes_analyzed"] == 2
    assert result["relations_added"] >= 1

    reloaded_a = storage.load_ucm("ucm-a")
    assert "Note_B" in reloaded_a.extends


def test_infer_vault_relations_preserves_custom_frontmatter_metadata(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "Alpha Note.md").write_text(
        "---\nid: ucm-a\ndomain: Software & Agents\ncategories:\n- '[[Software & Agents]]'\nnotion_id: abc-123\nauthor: Alice\n---\n# Alpha\n\nBody A",
        encoding="utf-8",
    )
    (vault / "Beta Note.md").write_text(
        "---\nid: ucm-b\ndomain: Software & Agents\ncategories:\n- '[[Software & Agents]]'\n---\n# Beta\n\nBody B",
        encoding="utf-8",
    )
    storage = ObsidianVaultStorage(str(vault))
    svc = RelationInferenceService(
        vault_storage=storage,
        cluster_index=_MockClusterIndex(),
        embedding_provider=_MockEmbeddingProvider(),
        llm_provider=_MockLLMProvider(),
    )
    svc.infer_vault_relations()
    updated_text = (vault / "Alpha Note.md").read_text(encoding="utf-8")
    assert "notion_id: abc-123" in updated_text
    assert "author: Alice" in updated_text
    assert "[[Beta Note]]" in updated_text


def test_infer_vault_relations_batches_multiple_candidates_per_note(tmp_path: Path) -> None:
    class _MultiClusterIndex:
        def find_similar_notes(self, embedding: list[float], top_k: int = 5) -> list[tuple[str, float]]:
            return [("ucm-b", 0.88), ("ucm-c", 0.79)]

    class _CountingBatchLLM:
        def __init__(self) -> None:
            self.calls = 0

        def generate(self, prompt: str, system_instruction: str = "") -> str:
            self.calls += 1
            return '{"relations": {"1": "extends", "2": "prerequisite"}}'

    vault = tmp_path / "vault"
    vault.mkdir()
    for uid, fname in [("ucm-a", "Source"), ("ucm-b", "Target1"), ("ucm-c", "Target2")]:
        (vault / f"{fname}.md").write_text(
            f"---\nid: {uid}\ndomain: Software & Agents\ncategories:\n- '[[Software & Agents]]'\n---\n# {fname}\n\nBody",
            encoding="utf-8",
        )

    storage = ObsidianVaultStorage(str(vault))
    llm = _CountingBatchLLM()
    svc = RelationInferenceService(
        vault_storage=storage,
        cluster_index=_MultiClusterIndex(),
        embedding_provider=_MockEmbeddingProvider(),
        llm_provider=llm,
    )
    svc.infer_vault_relations(directory_filter="")
    assert llm.calls == 3  # 1 batched call per note, never 2 per note
    reloaded = storage.load_ucm("ucm-a")
    assert "Target1" in reloaded.extends
    assert "Target2" in reloaded.prerequisite


def test_infer_vault_relations_supports_start_index_and_flat_numeric_json(tmp_path: Path) -> None:
    class _MultiClusterIndex:
        def find_similar_notes(self, embedding: list[float], top_k: int = 5) -> list[tuple[str, float]]:
            return [("ucm-b", 0.88), ("ucm-c", 0.79)]

    class _FlatJsonLLM:
        def generate(self, prompt: str, system_instruction: str = "") -> str:
            return '{"1": "implements", "2": "none"}'

    vault = tmp_path / "vault"
    vault.mkdir()
    for uid, fname in [("ucm-a", "A"), ("ucm-b", "B"), ("ucm-c", "C")]:
        (vault / f"{fname}.md").write_text(
            f"---\nid: {uid}\ndomain: Software & Agents\ncategories:\n- '[[Software & Agents]]'\n---\n# {fname}\n\nBody",
            encoding="utf-8",
        )

    storage = ObsidianVaultStorage(str(vault))
    svc = RelationInferenceService(
        vault_storage=storage,
        cluster_index=_MultiClusterIndex(),
        embedding_provider=_MockEmbeddingProvider(),
        llm_provider=_FlatJsonLLM(),
    )
    res = svc.infer_vault_relations(start_index=2)
    assert res["notes_analyzed"] == 2
    assert storage.load_ucm("ucm-a").implements == []
    assert "B" in storage.load_ucm("ucm-c").implements
