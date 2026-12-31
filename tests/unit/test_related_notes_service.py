"""Unit tests for diversified cross-domain link selection in RelatedNotesService."""

from pathlib import Path

from atena.adapters.json_state_manifest import JsonStateManifest
from atena.services.related_notes_service import RelatedNotesService


class MockEmbeddingProvider:
    def embed(self, text: str) -> list[float]:
        return [0.1, 0.2, 0.3]


class MockClusterIndex:
    def get_embedding(self, ucm_id: str) -> list[float] | None:
        return [0.1, 0.2, 0.3]

    def find_similar_notes(self, embedding: list[float], top_k: int = 5) -> list[tuple[str, float]]:
        return [
            ("ucm-intra-1", 0.90),
            ("ucm-intra-2", 0.85),
            ("ucm-intra-3", 0.82),
            ("ucm-bridge-1", 0.78),
        ]


def test_related_notes_reserves_cross_domain_bridge_slot(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()

    (vault_dir / "Source.md").write_text("---\nid: ucm-src\ndomain: AI\ncategories: ['[[AI]]']\n---\nBody", encoding="utf-8")
    (vault_dir / "Intra1.md").write_text("---\nid: ucm-intra-1\ndomain: AI\ncategories: ['[[AI]]']\n---\nBody", encoding="utf-8")
    (vault_dir / "Intra2.md").write_text("---\nid: ucm-intra-2\ndomain: AI\ncategories: ['[[AI]]']\n---\nBody", encoding="utf-8")
    (vault_dir / "Intra3.md").write_text("---\nid: ucm-intra-3\ndomain: AI\ncategories: ['[[AI]]']\n---\nBody", encoding="utf-8")
    (vault_dir / "Bridge1.md").write_text("---\nid: ucm-bridge-1\ndomain: Economics\ncategories: ['[[Economics]]']\n---\nBody", encoding="utf-8")

    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    svc = RelatedNotesService(
        vault_dir=vault_dir,
        cluster_index=MockClusterIndex(),
        embeddings=MockEmbeddingProvider(),
        manifest=manifest,
        max_related=3,
        min_score=0.15,
    )
    counts = svc.recalculate_all()
    assert counts["updated"] == 5

    src_text = (vault_dir / "Source.md").read_text(encoding="utf-8")
    assert "[[Bridge1]]" in src_text
    assert "[[Intra1]]" in src_text


def test_related_notes_filters_weak_cross_domain_bridges(tmp_path: Path) -> None:
    class WeakBridgeClusterIndex:
        def get_embedding(self, ucm_id: str) -> list[float] | None:
            return [0.1, 0.2, 0.3]

        def find_similar_notes(self, embedding: list[float], top_k: int = 5) -> list[tuple[str, float]]:
            return [("ucm-intra-1", 0.72), ("ucm-bridge-weak", 0.64)]

    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()
    (vault_dir / "Source.md").write_text("---\nid: ucm-src\ndomain: AI\ncategories: ['[[AI]]']\n---\nBody", encoding="utf-8")
    (vault_dir / "Intra1.md").write_text("---\nid: ucm-intra-1\ndomain: AI\ncategories: ['[[AI]]']\n---\nBody", encoding="utf-8")
    (vault_dir / "BridgeWeak.md").write_text("---\nid: ucm-bridge-weak\ndomain: Economics\ncategories: ['[[Economics]]']\n---\nBody", encoding="utf-8")

    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    svc = RelatedNotesService(
        vault_dir=vault_dir,
        cluster_index=WeakBridgeClusterIndex(),
        embeddings=MockEmbeddingProvider(),
        manifest=manifest,
        max_related=3,
        min_score=0.62,
    )
    svc.recalculate_all()

    src_text = (vault_dir / "Source.md").read_text(encoding="utf-8")
    assert "[[Intra1]]" in src_text
    assert "[[BridgeWeak]]" not in src_text


def test_related_notes_uses_intra_domain_fallback_below_min_score(tmp_path: Path) -> None:
    class FallbackClusterIndex:
        def get_embedding(self, ucm_id: str) -> list[float] | None:
            return [0.1, 0.2, 0.3]

        def find_similar_notes(self, embedding: list[float], top_k: int = 5) -> list[tuple[str, float]]:
            return [("ucm-intra-1", 0.55), ("ucm-cross-1", 0.58)]

    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()
    (vault_dir / "Source.md").write_text("---\nid: ucm-src\ndomain: AI\ncategories: ['[[AI]]']\n---\nBody", encoding="utf-8")
    (vault_dir / "Intra1.md").write_text("---\nid: ucm-intra-1\ndomain: AI\ncategories: ['[[AI]]']\n---\nBody", encoding="utf-8")
    (vault_dir / "Cross1.md").write_text("---\nid: ucm-cross-1\ndomain: Economics\ncategories: ['[[Economics]]']\n---\nBody", encoding="utf-8")

    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    svc = RelatedNotesService(
        vault_dir=vault_dir,
        cluster_index=FallbackClusterIndex(),
        embeddings=MockEmbeddingProvider(),
        manifest=manifest,
        max_related=3,
        min_score=0.60,
        min_fallback_score=0.50,
    )
    svc.recalculate_all()

    src_text = (vault_dir / "Source.md").read_text(encoding="utf-8")
    assert "[[Intra1]]" in src_text
    assert "[[Cross1]]" not in src_text


def test_related_notes_groups_strictly_by_primary_domain_over_secondary_categories(tmp_path: Path) -> None:
    class SecondaryOverlapClusterIndex:
        def get_embedding(self, ucm_id: str) -> list[float] | None:
            return [0.1, 0.2, 0.3]

        def find_similar_notes(self, embedding: list[float], top_k: int = 5) -> list[tuple[str, float]]:
            return [("ucm-same-dom", 0.62), ("ucm-diff-dom", 0.68)]

    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()
    (vault_dir / "Source.md").write_text(
        "---\nid: ucm-src\ndomain: AI\ncategories: ['[[AI]]', '[[Economics]]']\n---\nBody", encoding="utf-8"
    )
    (vault_dir / "SameDom.md").write_text(
        "---\nid: ucm-same-dom\ndomain: AI\ncategories: ['[[AI]]']\n---\nBody", encoding="utf-8"
    )
    (vault_dir / "DiffDom.md").write_text(
        "---\nid: ucm-diff-dom\ndomain: Economics\ncategories: ['[[Economics]]', '[[AI]]']\n---\nBody",
        encoding="utf-8",
    )

    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    svc = RelatedNotesService(
        vault_dir=vault_dir,
        cluster_index=SecondaryOverlapClusterIndex(),
        embeddings=MockEmbeddingProvider(),
        manifest=manifest,
        max_related=3,
        min_score=0.58,
        min_bridge_score=0.76,
    )
    svc.recalculate_all()

    src_text = (vault_dir / "Source.md").read_text(encoding="utf-8")
    assert "[[SameDom]]" in src_text
    assert "[[DiffDom]]" not in src_text


def test_related_notes_falls_back_to_shared_category_or_best_neighbor(tmp_path: Path) -> None:
    class CrossAnchorClusterIndex:
        def get_embedding(self, ucm_id: str) -> list[float] | None:
            return [0.1, 0.2, 0.3]

        def find_similar_notes(self, embedding: list[float], top_k: int = 5) -> list[tuple[str, float]]:
            return [("ucm-best-any", 0.61), ("ucm-shared-cat", 0.59)]

    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()
    (vault_dir / "Source.md").write_text(
        "---\nid: ucm-src\ndomain: Law & Society\ncategories: ['[[Law & Society]]', '[[Software & Agents]]']\n---\nBody",
        encoding="utf-8",
    )
    (vault_dir / "SharedCat.md").write_text(
        "---\nid: ucm-shared-cat\ndomain: Artificial Intelligence & ML\ncategories: ['[[Software & Agents]]']\n---\nBody",
        encoding="utf-8",
    )
    (vault_dir / "BestAny.md").write_text(
        "---\nid: ucm-best-any\ndomain: Data Science & Analytics\ncategories: ['[[Data Science & Analytics]]']\n---\nBody",
        encoding="utf-8",
    )

    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    svc = RelatedNotesService(
        vault_dir=vault_dir,
        cluster_index=CrossAnchorClusterIndex(),
        embeddings=MockEmbeddingProvider(),
        manifest=manifest,
        max_related=3,
        min_score=0.58,
        min_bridge_score=0.70,
        min_fallback_score=0.48,
    )
    svc.recalculate_all()

    src_text = (vault_dir / "Source.md").read_text(encoding="utf-8")
    assert "[[SharedCat]]" in src_text


def test_related_notes_caps_multi_part_series_and_respects_related_locked(tmp_path: Path) -> None:
    class SeriesFloodClusterIndex:
        def get_embedding(self, ucm_id: str) -> list[float] | None:
            return [0.1, 0.2, 0.3]

        def find_similar_notes(self, embedding: list[float], top_k: int = 5) -> list[tuple[str, float]]:
            return [
                ("ucm-yc-1", 0.90),
                ("ucm-yc-2", 0.89),
                ("ucm-yc-3", 0.88),
                ("ucm-tech", 0.80),
            ]

    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()
    (vault_dir / "Source.md").write_text(
        "---\nid: ucm-src\ndomain: Data Science & Analytics\n---\nBody", encoding="utf-8"
    )
    (vault_dir / "Locked.md").write_text(
        "---\nid: ucm-locked\ndomain: Data Science & Analytics\nrelated_locked: true\nrelated: ['[[ManualNote]]']\n---\nBody",
        encoding="utf-8",
    )
    (vault_dir / "YC Library - Founder Track - 01 KPI.md").write_text(
        "---\nid: ucm-yc-1\ndomain: Data Science & Analytics\n---\nBody", encoding="utf-8"
    )
    (vault_dir / "YC Library - Founder Track - 02 Metrics.md").write_text(
        "---\nid: ucm-yc-2\ndomain: Data Science & Analytics\n---\nBody", encoding="utf-8"
    )
    (vault_dir / "YC Library - Founder Track - 03 Growth.md").write_text(
        "---\nid: ucm-yc-3\ndomain: Data Science & Analytics\n---\nBody", encoding="utf-8"
    )
    (vault_dir / "Distributed Systems.md").write_text(
        "---\nid: ucm-tech\ndomain: Data Science & Analytics\n---\nBody", encoding="utf-8"
    )

    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    svc = RelatedNotesService(
        vault_dir=vault_dir,
        cluster_index=SeriesFloodClusterIndex(),
        embeddings=MockEmbeddingProvider(),
        manifest=manifest,
        max_related=3,
        min_score=0.58,
        max_per_series=1,
    )
    svc.recalculate_all()

    src_text = (vault_dir / "Source.md").read_text(encoding="utf-8")
    yc_hits = src_text.count("YC Library - Founder Track")
    assert yc_hits == 1
    assert "[[Distributed Systems]]" in src_text

    locked_text = (vault_dir / "Locked.md").read_text(encoding="utf-8")
    assert "[[ManualNote]]" in locked_text
    assert "Distributed Systems" not in locked_text


def test_related_notes_llm_verification_keeps_multiple_valid_same_series_links(tmp_path: Path) -> None:
    from unittest.mock import MagicMock

    class PairClusterIndex:
        def get_embedding(self, ucm_id: str) -> list[float] | None:
            return [0.1, 0.2, 0.3]

        def find_similar_notes(self, embedding: list[float], top_k: int = 5) -> list[tuple[str, float]]:
            return [
                ("ucm-tm-1", 0.86),
                ("ucm-tm-2", 0.84),
                ("ucm-noise", 0.82),
            ]

    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()
    (vault_dir / "Clustering.md").write_text(
        "---\nid: ucm-src\ndomain: Artificial Intelligence & ML\n---\nK-means and vector clustering.",
        encoding="utf-8",
    )
    (vault_dir / "TM - Series - 01 Text Clustering.md").write_text(
        "---\nid: ucm-tm-1\ndomain: Artificial Intelligence & ML\n---\nDocument clustering algorithms.",
        encoding="utf-8",
    )
    (vault_dir / "TM - Series - 02 Word Embeddings.md").write_text(
        "---\nid: ucm-tm-2\ndomain: Artificial Intelligence & ML\n---\nDense embeddings for similarity.",
        encoding="utf-8",
    )
    (vault_dir / "Generic Survey.md").write_text(
        "---\nid: ucm-noise\ndomain: Artificial Intelligence & ML\n---\nBroad literature overview.",
        encoding="utf-8",
    )

    llm = MagicMock()
    llm.generate.return_value = '{"keep": [1, 2]}'
    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    svc = RelatedNotesService(
        vault_dir=vault_dir,
        cluster_index=PairClusterIndex(),
        embeddings=MockEmbeddingProvider(),
        manifest=manifest,
        max_related=3,
        min_score=0.58,
        llm_provider=llm,
    )
    svc.recalculate_all()

    src_text = (vault_dir / "Clustering.md").read_text(encoding="utf-8")
    assert "[[TM - Series - 01 Text Clustering]]" in src_text
    assert "[[TM - Series - 02 Word Embeddings]]" in src_text
    assert "[[Generic Survey]]" not in src_text


def test_related_notes_excludes_self_match_from_adaptive_gap_floor(tmp_path: Path) -> None:
    class SelfMatchClusterIndex:
        def get_embedding(self, ucm_id: str) -> list[float] | None:
            return [0.1, 0.2, 0.3]

        def find_similar_notes(self, embedding: list[float], top_k: int = 5) -> list[tuple[str, float]]:
            return [
                ("ucm-src", 1.00),
                ("ucm-coint", 0.77),
                ("ucm-arma", 0.72),
                ("ucm-weak", 0.59),
            ]

    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()
    (vault_dir / "ADL schema completo.md").write_text(
        "---\nid: ucm-src\ndomain: Data Science & Analytics\n---\nADL model", encoding="utf-8"
    )
    (vault_dir / "Cointegration.md").write_text(
        "---\nid: ucm-coint\ndomain: Data Science & Analytics\n---\nCointegration", encoding="utf-8"
    )
    (vault_dir / "ARMA.md").write_text(
        "---\nid: ucm-arma\ndomain: Data Science & Analytics\n---\nARMA", encoding="utf-8"
    )
    (vault_dir / "WeakNote.md").write_text(
        "---\nid: ucm-weak\ndomain: Data Science & Analytics\n---\nWeak", encoding="utf-8"
    )

    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    svc = RelatedNotesService(
        vault_dir=vault_dir,
        cluster_index=SelfMatchClusterIndex(),
        embeddings=MockEmbeddingProvider(),
        manifest=manifest,
        max_related=3,
        min_score=0.58,
        relative_gap=0.12,
    )
    svc.recalculate_all()

    src_text = (vault_dir / "ADL schema completo.md").read_text(encoding="utf-8")
    assert "[[Cointegration]]" in src_text
    assert "[[ARMA]]" in src_text
    assert "[[WeakNote]]" not in src_text


def test_related_notes_recalculate_for_paths_updates_only_selected_note(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()
    (vault_dir / "Target.md").write_text(
        "---\nid: ucm-src\ndomain: AI\ncategories: ['[[AI]]']\n---\nBody", encoding="utf-8"
    )
    (vault_dir / "Untouched.md").write_text(
        "---\nid: ucm-other\ndomain: AI\ncategories: ['[[AI]]']\n---\nBody", encoding="utf-8"
    )
    (vault_dir / "Intra1.md").write_text(
        "---\nid: ucm-intra-1\ndomain: AI\ncategories: ['[[AI]]']\n---\nBody", encoding="utf-8"
    )

    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    svc = RelatedNotesService(
        vault_dir=vault_dir,
        cluster_index=MockClusterIndex(),
        embeddings=MockEmbeddingProvider(),
        manifest=manifest,
        max_related=3,
        min_score=0.58,
    )
    counts = svc.recalculate_for_paths(["Target.md"])
    assert counts == {"updated": 1, "skipped": 0, "errors": 0}
    assert "[[Intra1]]" in (vault_dir / "Target.md").read_text(encoding="utf-8")
    assert "related:" not in (vault_dir / "Untouched.md").read_text(encoding="utf-8")


def test_related_notes_opens_llm_circuit_breaker_after_consecutive_failures(tmp_path: Path) -> None:
    from unittest.mock import MagicMock

    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()
    for name, uid in [("A.md", "ucm-a"), ("B.md", "ucm-b"), ("C.md", "ucm-c"), ("Intra1.md", "ucm-intra-1")]:
        (vault_dir / name).write_text(
            f"---\nid: {uid}\ndomain: AI\ncategories: ['[[AI]]']\n---\nBody", encoding="utf-8"
        )

    llm = MagicMock()
    llm.generate.side_effect = RuntimeError("503 UNAVAILABLE")
    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    svc = RelatedNotesService(
        vault_dir=vault_dir,
        cluster_index=MockClusterIndex(),
        embeddings=MockEmbeddingProvider(),
        manifest=manifest,
        max_related=3,
        min_score=0.58,
        llm_provider=llm,
        llm_failure_threshold=2,
    )
    counts = svc.recalculate_all()
    assert counts["errors"] == 0
    assert llm.generate.call_count == 2
    assert "[[Intra1]]" in (vault_dir / "C.md").read_text(encoding="utf-8")


def test_related_notes_skips_vector_and_llm_work_when_related_locked(tmp_path: Path) -> None:
    from unittest.mock import MagicMock

    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()
    (vault_dir / "Locked.md").write_text(
        "---\nid: ucm-locked\ndomain: AI\nrelated_locked: true\nrelated: ['[[Manual]]']\n---\nBody",
        encoding="utf-8",
    )

    cluster_index = MagicMock()
    embeddings = MagicMock()
    llm = MagicMock()
    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))

    svc = RelatedNotesService(
        vault_dir=vault_dir,
        cluster_index=cluster_index,
        embeddings=embeddings,
        manifest=manifest,
        llm_provider=llm,
    )
    counts = svc.recalculate_all()

    assert counts == {"updated": 0, "skipped": 1, "errors": 0}
    cluster_index.get_embedding.assert_not_called()
    cluster_index.find_similar_notes.assert_not_called()
    embeddings.embed.assert_not_called()
    llm.generate.assert_not_called()


def test_find_changed_note_paths_excludes_hidden_and_system_files(tmp_path: Path) -> None:
    from recalculate_related import _find_changed_note_paths

    vault_dir = tmp_path / "vault"
    (vault_dir / ".obsidian").mkdir(parents=True)
    (vault_dir / "Knowledge" / "Categories").mkdir(parents=True)
    (vault_dir / "Knowledge" / "Vault_Health_Report.md").write_text("# Report\n", encoding="utf-8")
    (vault_dir / "Knowledge" / "log.md").write_text("# Log\n", encoding="utf-8")
    (vault_dir / "Home.md").write_text("# Home\n", encoding="utf-8")
    (vault_dir / ".obsidian" / "workspace.md").write_text("# WS\n", encoding="utf-8")
    (vault_dir / "Knowledge" / "Categories" / "AI.md").write_text("# AI\n", encoding="utf-8")
    (vault_dir / "Knowledge" / "Real_Note.md").write_text("---\nid: ucm-1\n---\n# Real\n", encoding="utf-8")

    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    changed = _find_changed_note_paths(vault_dir, manifest)

    assert changed == ["Knowledge/Real_Note.md"]

