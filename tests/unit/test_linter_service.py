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


def test_linter_treats_derived_from_and_leads_to_as_graph_links(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "Source_Note.md").write_text("---\nid: ucm-1\n---\n# Source\nBody.\n", encoding="utf-8")
    (vault / "Derived_Decision.md").write_text(
        "---\nid: ucm-2\nderived_from:\n- '[[Source_Note]]'\n---\n# Derived\nBody.\n",
        encoding="utf-8",
    )

    report = LinterService(vault).run_audit()
    assert "Source_Note" not in report.orphan_notes
    assert "Derived_Decision" not in report.orphan_notes

