"""Unit tests for JournalService operational friction analysis."""

from datetime import datetime
from unittest.mock import MagicMock

from atena.domain.entities import UCM
from atena.services.journal_service import JournalService


def test_analyze_friction_matches_decisions_and_models() -> None:
    dec = UCM(
        id="dec-1",
        timestamp=datetime.now(),
        origin="vault",
        content="# Pricing Strategy\nKill switch if churn exceeds threshold.",
    )
    dec.raw_post = {"decision_state": "active"}

    model = UCM(
        id="mod-1",
        timestamp=datetime.now(),
        origin="vault",
        content="# Antifragility\nGain from volatility via bounded downside.",
    )

    mock_storage = MagicMock()
    mock_storage.search_notes_by_tag.return_value = [dec]
    mock_storage.load_ucm.return_value = model

    mock_index = MagicMock()
    mock_index.find_similar_notes.return_value = [("mod-1", 0.88)]

    mock_emb = MagicMock()
    mock_emb.embed.return_value = [0.1, 0.2]

    mock_llm = MagicMock()
    mock_llm.generate.return_value = "Dialectical synthesis output."

    svc = JournalService(
        vault_storage=mock_storage,
        cluster_index=mock_index,
        embedding_provider=mock_emb,
        llm=mock_llm,
    )
    result = svc.analyze_friction("Hesitating on pricing tier launch", save_to_vault=False)

    assert result["success"] is True
    assert len(result["involved_decisions"]) == 1
    assert len(result["conceptual_models"]) == 1
    assert result["dialectical_synthesis"] == "Dialectical synthesis output."
