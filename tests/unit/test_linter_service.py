"""Unit tests for LinterService structural and decision auditing."""

from datetime import date, timedelta
from pathlib import Path

from atena.services.linter_service import LinterService


def test_linter_detects_dangling_links_orphans_and_overdue_decisions(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    decisions = vault / "Knowledge" / "Decisions"
    decisions.mkdir(parents=True)

    (vault / "Connected.md").write_text(
        "---\nid: ucm-1\n---\n# Connected\nReferences [[Missing_Stub]] and [[Orphan_Note]]?\n",
        encoding="utf-8",
    )
    (vault / "Isolated.md").write_text("---\nid: ucm-2\n---\n# Isolated\nNo links here.\n", encoding="utf-8")
    overdue = (date.today() - timedelta(days=2)).isoformat()
    (decisions / "Dec1.md").write_text(
        f"---\nid: dec-1\ntags: [decision]\ndecision_state: active\nreview_date: '{overdue}'\n---\n# Dec1\n",
        encoding="utf-8",
    )

    linter = LinterService(vault)
    report = linter.run_audit()

    assert report.total_notes_scanned == 3
    assert any(d.target == "Missing_Stub" for d in report.dangling_links)
    assert "Isolated" in report.orphan_notes
    assert len(report.decision_issues) == 1


def test_linter_detects_duplicate_and_alias_knowledge_folders(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    (vault / "Knowledge" / "Business & Strategy").mkdir(parents=True)
    (vault / "Knowledge" / "Business Strategy").mkdir(parents=True)
    (vault / "Knowledge" / "Projects").mkdir(parents=True)

    report = LinterService(vault).run_audit()

    flagged = {(d.folder, d.canonical) for d in report.duplicate_folders}
    assert ("Business Strategy", "Business & Strategy") in flagged
    assert not any(d.folder == "Business & Strategy" for d in report.duplicate_folders)


def test_linter_ignores_non_decision_titles_relative_paths_and_future_reviews(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    econ = vault / "Knowledge" / "UNIBS" / "Econometrics"
    mozi = vault / "Knowledge" / "Mozi Advices"
    career = vault / "Knowledge" / "Career"
    econ.mkdir(parents=True)
    mozi.mkdir(parents=True)
    career.mkdir(parents=True)

    (econ / "Introduction to econometrics.md").write_text("---\nid: ucm-e1\n---\n# Intro\n", encoding="utf-8")
    (econ / "Lecture 1.md").write_text(
        "---\nid: ucm-e2\n---\nSee [[Knowledge/UNIBS/Econometrics/Introduction to econometrics]].\n",
        encoding="utf-8",
    )
    (mozi / "My Highest ROI Decisions.md").write_text(
        "---\nid: ucm-m1\n---\n# ROI\nLinks [[Lecture 1]].\n",
        encoding="utf-8",
    )
    due_soon = (date.today() + timedelta(days=5)).isoformat()
    (career / "Career_CONTEXT.md").write_text(
        f"---\nid: ucm-c1\nvolatility: high\nverification_status: verified\ndata_review: '{due_soon}'\n---\n[[Lecture 1]]\n",
        encoding="utf-8",
    )

    report = LinterService(vault).run_audit()

    assert not report.decision_issues
    assert not report.freshness_issues
    assert not report.dangling_links


def test_linter_heal_creates_topic_hubs_and_links_orphans(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir(parents=True)

    for idx in range(3):
        (vault / f"Note_{idx}.md").write_text(
            f"---\nid: ucm-{idx}\n---\nReferences [[Strategy]] and [[Rare_Typo]]\n"
            if idx == 0
            else f"---\nid: ucm-{idx}\n---\nReferences [[Strategy]]\n",
            encoding="utf-8",
        )
    orphan_path = vault / "Lonely.md"
    orphan_path.write_text("---\nid: ucm-lonely\n---\n# Lonely\n", encoding="utf-8")

    class _FakeRelatedService:
        def __init__(self) -> None:
            self.called_with: list[Path] = []

        def recalculate_for_paths(self, paths: list[Path]) -> dict[str, int]:
            self.called_with = list(paths)
            return {"updated": len(paths), "skipped": 0, "errors": 0}

    linter = LinterService(vault)
    fake_related = _FakeRelatedService()
    initial = linter.run_audit(min_dangling_citations=2)
    summary = linter.heal(report=initial, related_notes_service=fake_related, topic_hub_threshold=3)

    assert summary.topic_hubs_created == ["Strategy"]
    assert (vault / "Knowledge" / "Topics" / "Strategy.md").exists()
    assert summary.orphans_linked == 1
    assert fake_related.called_with == [orphan_path]

    after = linter.run_audit(min_dangling_citations=2)
    assert not any(d.target == "Strategy" for d in after.dangling_links)


