"""Unit tests for OllamaManager lifecycle handling."""

from unittest.mock import MagicMock, patch

from atena.adapters.ollama_lifecycle import OllamaManager


def test_ollama_manager_does_not_start_or_stop_when_already_running() -> None:
    with (
        patch("atena.adapters.ollama_lifecycle.is_ollama_running", return_value=True),
        patch("atena.adapters.ollama_lifecycle.start_ollama") as mock_start,
        patch("atena.adapters.ollama_lifecycle.stop_ollama") as mock_stop,
    ):
        with OllamaManager():
            pass
        mock_start.assert_not_called()
        mock_stop.assert_not_called()


def test_ollama_manager_starts_and_stops_when_offline() -> None:
    fake_proc = MagicMock()
    with (
        patch("atena.adapters.ollama_lifecycle.is_ollama_running", return_value=False),
        patch("atena.adapters.ollama_lifecycle.start_ollama", return_value=(fake_proc, 123)) as mock_start,
        patch("atena.adapters.ollama_lifecycle.stop_ollama") as mock_stop,
    ):
        with OllamaManager():
            pass
        mock_start.assert_called_once()
        mock_stop.assert_called_once_with(fake_proc, 123)


def test_start_ollama_cleans_up_when_readiness_times_out() -> None:
    from atena.adapters.ollama_lifecycle import start_ollama

    fake_proc = MagicMock()
    fake_proc.poll.return_value = 1

    with (
        patch("atena.adapters.ollama_lifecycle.subprocess.Popen", return_value=fake_proc),
        patch("atena.adapters.ollama_lifecycle._create_kill_on_close_job", return_value=456),
        patch("atena.adapters.ollama_lifecycle._assign_process_to_job", return_value=True),
        patch("atena.adapters.ollama_lifecycle.is_ollama_running", return_value=False),
        patch("atena.adapters.ollama_lifecycle.stop_ollama") as mock_stop,
    ):
        proc, job = start_ollama(timeout_seconds=1.0)
        assert proc is None
        assert job is None
        mock_stop.assert_called_once_with(fake_proc, 456)
