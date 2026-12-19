"""Unit tests for CLI Decision Ledger commands (decide and post-mortem)."""

from pathlib import Path
from unittest.mock import patch

from atena_cli import cmd_decide, cmd_post_mortem


def test_cli_decide_and_post_mortem(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()

    with patch("atena_cli.get_components", return_value=({}, str(vault), None, None, None)):
        cmd_decide(title="Adopt Chunked RAG", review_days=30, as_json=True)
        decision_file = vault / "Knowledge" / "Decisions" / "Adopt_Chunked_RAG.md"
        assert decision_file.exists()
        assert "decision_state: active" in decision_file.read_text(encoding="utf-8")

        cmd_post_mortem(
            title_or_id="Adopt_Chunked_RAG",
            outcome="Precision improved on multi-topic notes.",
            learning="Parent-child chunking outperforms doc-level truncation.",
            new_state="validated",
            as_json=True,
        )
        updated = decision_file.read_text(encoding="utf-8")
        assert "decision_state: validated" in updated
        assert "Parent-child chunking" in updated
