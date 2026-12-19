"""Unit tests for FastAPI endpoints (/api/chat and /api/save_note)."""

from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from api import app, app_state


def test_chat_returns_503_when_service_uninitialized() -> None:
    app_state.clear()
    client = TestClient(app, raise_server_exceptions=False)
    res = client.post("/api/chat", json={"message": "hello"})
    assert res.status_code == 503


def test_chat_validates_empty_message_and_handles_success_and_error() -> None:
    mock_svc = MagicMock()
    mock_svc.chat.return_value = "Synthesized answer"
    app_state["chat_service"] = mock_svc

    client = TestClient(app, raise_server_exceptions=False)

    empty_res = client.post("/api/chat", json={"message": ""})
    assert empty_res.status_code == 422

    ok_res = client.post("/api/chat", json={"message": "What is antifragility?"})
    assert ok_res.status_code == 200
    assert ok_res.json()["reply"] == "Synthesized answer"

    mock_svc.chat.side_effect = RuntimeError("internal secret path /tmp/secret")
    err_res = client.post("/api/chat", json={"message": "trigger error"})
    assert err_res.status_code == 500
    assert "/tmp/secret" not in err_res.text
    app_state.clear()


def test_save_note_sanitizes_and_handles_errors() -> None:
    mock_svc = MagicMock()
    mock_svc.save_synthesis.return_value = "Clean_Title"
    app_state["chat_service"] = mock_svc

    client = TestClient(app, raise_server_exceptions=False)
    res = client.post(
        "/api/save_note",
        json={"title": "../../Clean:Title?", "content": "Body", "categories": ["../Agents"]},
    )
    assert res.status_code == 200
    assert res.json()["success"] is True
    assert res.json()["filename"] == "Clean_Title"

    mock_svc.save_synthesis.side_effect = OSError("disk failure")
    err_res = client.post("/api/save_note", json={"title": "Test", "content": "Body"})
    assert err_res.status_code == 500
    assert "disk failure" not in err_res.text
    app_state.clear()
