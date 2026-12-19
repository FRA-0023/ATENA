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
