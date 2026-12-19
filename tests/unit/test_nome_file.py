"""Unit tests for UCM filename slug generation."""

from datetime import datetime

from atena.domain.entities import UCM


def test_suggest_filename_from_heading() -> None:
    ucm = UCM(
        id="ucm-123",
        timestamp=datetime.now(),
        origin="test",
        content="# Strategic Pricing: B2B SaaS!\n\nBody text.",
    )
    assert ucm.suggest_filename() == "Strategic_Pricing_B2B_SaaS"


def test_suggest_filename_falls_back_to_id() -> None:
    ucm = UCM(id="ucm-fallback", timestamp=datetime.now(), origin="test", content="   \n  ")
    assert ucm.suggest_filename() == "ucm-fallback"
