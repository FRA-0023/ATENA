"""Unit tests for MasterHubService hub and dashboard generation."""

from pathlib import Path

from atena.services.master_hub_service import MasterHubService


def test_regenerates_semantic_hub_and_home(tmp_path: Path) -> None:
    svc = MasterHubService(tmp_path)
    cat_map = {
        "Artificial Intelligence & ML": {"Transformers", "BGE_M3"},
        "Software & Agents": {"ATENA_Overview"},
    }

    svc.regenerate_semantic_hub(cat_map)
    svc.regenerate_home(cat_map)

    hub_text = (tmp_path / "000_Hub_Semantico.md").read_text(encoding="utf-8")
    home_text = (tmp_path / "Home.md").read_text(encoding="utf-8")

    assert "[[Artificial Intelligence & ML]]" in hub_text
    assert "`Transformers`" in hub_text
    assert "[[Transformers]]" not in hub_text
    assert "ATENA — Second Brain Dashboard" in home_text
    assert "[[Software & Agents]]" in home_text
