"""Unit tests for DecisionService review auditing."""

from datetime import date, datetime, timedelta
from unittest.mock import MagicMock

from atena.domain.entities import UCM
from atena.services.decision_service import DecisionService


def _make_decision_ucm(ucm_id: str, title: str, review_date: str | None, state: str = "active") -> UCM:
    ucm = UCM(id=ucm_id, timestamp=datetime.now(), origin="vault", content=f"# {title}\nBody")
    ucm.raw_post = {"decision_state": state, "review_date": review_date}
    return ucm


def test_detects_overdue_and_missing_review_decisions() -> None:
    overdue_dt = (date.today() - timedelta(days=5)).isoformat()
    future_dt = (date.today() + timedelta(days=30)).isoformat()

    mock_storage = MagicMock()
    mock_storage.search_notes_by_tag.return_value = [
        _make_decision_ucm("dec-1", "Overdue Choice", overdue_dt),
        _make_decision_ucm("dec-2", "Missing Date Choice", None),
        _make_decision_ucm("dec-3", "Healthy Choice", future_dt),
        _make_decision_ucm("dec-4", "Closed Choice", overdue_dt, state="validated"),
    ]

    svc = DecisionService(storage=mock_storage)
    issues = svc.analyze_decisions_health()

    assert len(issues) == 2
    assert issues[0]["id"] == "dec-1"
    assert issues[0]["overdue"] is True
    assert issues[1]["id"] == "dec-2"
    assert issues[1]["status"] == "warning"
