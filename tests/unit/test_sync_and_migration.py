"""Unit tests for VaultSyncService and MigrationService with Parent-Child chunking."""

from pathlib import Path

from atena.adapters.json_state_manifest import JsonStateManifest
from atena.services.migration_service import MigrationService
from atena.services.sync_service import VaultSyncService


class MockEmbeddingProvider:
    def embed(self, text: str) -> list[float]:
        return [0.1, 0.2, 0.3]


class MockClusterIndex:
    def __init__(self) -> None:
        self.registered_chunks: list = []
        self.removed_ucms: list[str] = []

    def register_chunks(self, chunks, embeddings) -> None:
        self.registered_chunks.extend(chunks)

    def remove_by_ucm(self, ucm_id: str) -> None:
        self.removed_ucms.append(ucm_id)

    def remove(self, ucm_id: str) -> None:
        self.removed_ucms.append(ucm_id)


def test_sync_indexes_chunks_and_skips_unchanged(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    note = vault / "Pricing_Notes.md"
    note.write_text(
        "---\ncategories:\n- '[[Business]]'\n---\n\n# Pricing\n## Tiering\nValue-based pricing.\n",
        encoding="utf-8",
    )

    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    idx = MockClusterIndex()
    svc = VaultSyncService(str(vault), manifest, MockEmbeddingProvider(), idx)

    first = svc.sync_vault()
    assert first.updated == 1
    assert len(idx.registered_chunks) >= 1

    second = svc.sync_vault()
    assert second.unchanged == 1


def test_migration_assigns_facets_and_chunks(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    webclips = vault / "Knowledge" / "WebClips"
    webclips.mkdir(parents=True)
    (webclips / "LLM_Agents.md").write_text(
        "# LLM Agents\nAutonomous prompt and agent workflows.\n",
        encoding="utf-8",
    )

    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    idx = MockClusterIndex()
    mig = MigrationService(str(vault), manifest, MockEmbeddingProvider(), idx)
    report = mig.migrate_vault()

    assert report.total_found == 1
    assert report.normalized == 1
    assert report.indexed == 1
    updated_text = (webclips / "LLM_Agents.md").read_text(encoding="utf-8")
    assert "source: webclip" in updated_text
    assert "type: source-summary" in updated_text


def test_sync_removes_obsolete_category_hub_without_name_error(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    cat_dir = vault / "Knowledge" / "Categories"
    cat_dir.mkdir(parents=True)
    stale_hub = cat_dir / "ObsoleteDomain.md"
    stale_hub.write_text("# ObsoleteDomain\n", encoding="utf-8")

    (vault / "Note.md").write_text(
        "---\ncategories:\n- '[[Business & Strategy]]'\n---\n\n# Note\nBody.\n",
        encoding="utf-8",
    )

    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    idx = MockClusterIndex()
    svc = VaultSyncService(str(vault), manifest, MockEmbeddingProvider(), idx)
    report = svc.sync_vault()

    assert report.updated == 2
    assert not stale_hub.exists()
    assert (cat_dir / "Business & Strategy.md").exists()


def test_sync_uses_stat_cache_and_skips_hub_rewrite_when_unchanged(tmp_path: Path) -> None:
    from unittest.mock import patch

    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "Fast_Note.md").write_text(
        "---\ncategories:\n- '[[Business & Strategy]]'\n---\n\n# Fast\nBody.\n",
        encoding="utf-8",
    )

    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    idx = MockClusterIndex()
    svc = VaultSyncService(str(vault), manifest, MockEmbeddingProvider(), idx)

    first = svc.sync_vault()
    assert first.updated == 1
    home_mtime_first = (vault / "Home.md").stat().st_mtime_ns

    with patch.object(svc._vault_storage, "read_post", side_effect=AssertionError("Should skip read_post via stat cache")):
        second = svc.sync_vault()

    assert second.unchanged >= 1
    assert second.updated == 0
    assert (vault / "Home.md").stat().st_mtime_ns == home_mtime_first


def test_sync_preserves_functional_tags_across_legacy_and_new_notes(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    dec = vault / "Dec_1.md"
    dec.write_text(
        "---\ntags:\n- decision\n- ai-synthesis\n- random-noise-tag\n---\n\n# Dec\nBody.\n",
        encoding="utf-8",
    )

    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    idx = MockClusterIndex()
    svc = VaultSyncService(str(vault), manifest, MockEmbeddingProvider(), idx)
    svc.sync_vault()

    text = dec.read_text(encoding="utf-8")
    assert "decision" in text
    assert "ai-synthesis" in text
    assert "random-noise-tag" not in text


def test_sync_strips_inline_hashtags_from_webclips_while_preserving_code_and_posts(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    webclips = vault / "Knowledge" / "WebClips"
    posts = vault / "Knowledge" / "Personal Branding" / "posts"
    webclips.mkdir(parents=True)
    posts.mkdir(parents=True)

    clip = webclips / "Clipped_Article.md"
    clip.write_text(
        "# Clipped Title\n\n"
        "Insight with [anchor](https://example.com#section) and `#inline_code`.\n\n"
        "```python\n#python_comment\n```\n\n"
        "#webclip-noise #startup #ai\n",
        encoding="utf-8",
    )

    social = posts / "Post_1.md"
    social.write_text("# LinkedIn Post\n\nGreat hook.\n\n#BehavioralEconomics #Strategy\n", encoding="utf-8")

    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    idx = MockClusterIndex()
    svc = VaultSyncService(str(vault), manifest, MockEmbeddingProvider(), idx)
    svc.sync_vault()

    clip_text = clip.read_text(encoding="utf-8")
    assert "#webclip-noise" not in clip_text
    assert "#startup" not in clip_text
    assert "https://example.com#section" in clip_text
    assert "`#inline_code`" in clip_text
    assert "#python_comment" in clip_text

    social_text = social.read_text(encoding="utf-8")
    assert "#BehavioralEconomics" in social_text


def test_sync_promotes_inline_project_tag_to_frontmatter(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    note = vault / "Proj_Note.md"
    note.write_text("# Proj\n\nIdea body.\n\n#project #noise-tag\n", encoding="utf-8")

    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    idx = MockClusterIndex()
    svc = VaultSyncService(str(vault), manifest, MockEmbeddingProvider(), idx)
    svc.sync_vault()

    text = note.read_text(encoding="utf-8")
    assert "- project" in text
    assert "#project" not in text
    assert "#noise-tag" not in text


def test_sync_skips_reembedding_on_frontmatter_only_edit(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    note = vault / "Meta_Note.md"
    note.write_text(
        "---\ncategories:\n- '[[Business & Strategy]]'\nvolatility: low\n---\n\n# Title\nStable body.\n",
        encoding="utf-8",
    )

    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    idx = MockClusterIndex()
    svc = VaultSyncService(str(vault), manifest, MockEmbeddingProvider(), idx)

    first = svc.sync_vault()
    assert first.updated == 1
    assert first.body_changed_paths == ["Meta_Note.md"]
    # Second pass indexes the newly created category hub so the third pass isolates Meta_Note.md.
    svc.sync_vault()
    chunks_before_edit = len(idx.registered_chunks)

    text = note.read_text(encoding="utf-8").replace("volatility: low", "volatility: medium")
    note.write_text(text, encoding="utf-8")

    third = svc.sync_vault()
    assert third.updated == 0
    assert third.body_changed_paths == []
    assert len(idx.registered_chunks) == chunks_before_edit


def test_sync_handles_scalar_string_projects_and_courses_without_char_splitting(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    note = vault / "Scalar_Meta.md"
    note.write_text(
        "---\ncategories:\n- '[[Software & Agents]]'\nprojects: ATENA\ncourses: Econometrics\n---\n\n# Scalar\nBody.\n",
        encoding="utf-8",
    )

    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    idx = MockClusterIndex()
    svc = VaultSyncService(str(vault), manifest, MockEmbeddingProvider(), idx)
    report = svc.sync_vault()

    assert report.updated == 1
    rendered = note.read_text(encoding="utf-8")
    assert "[[ATENA]]" in rendered
    assert "[[Econometrics]]" in rendered
    assert "'[[A]]'" not in rendered


def test_manifest_batch_coalesces_disk_writes_and_persists_on_exit(tmp_path: Path) -> None:
    from unittest.mock import patch

    manifest = JsonStateManifest(str(tmp_path / "manifest.json"))
    with patch.object(manifest, "_save", wraps=manifest._save) as spy_save:
        with manifest.batch(flush_every=10):
            for idx in range(5):
                manifest.save_entry(f"note_{idx}.md", f"ucm-{idx}", f"hash-{idx}", "2026-01-01T00:00:00")
            assert spy_save.call_count == 0
        assert spy_save.call_count == 1

    reloaded = JsonStateManifest(str(tmp_path / "manifest.json"))
    assert len(reloaded.list_all()) == 5

