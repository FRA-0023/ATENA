"""
Master Hub generation service for Obsidian.
Maintains `000_Hub_Semantico.md` (analytical domain index) and `Home.md` (operational dashboard).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path


class MasterHubService:
    """Regenerates top-level Obsidian navigation hubs from the normalized domain map."""

    def __init__(self, vault_dir: str | Path) -> None:
        self._vault_dir = Path(vault_dir)

    def regenerate_semantic_hub(self, category_map: dict[str, set[str]]) -> None:
        master_file = self._vault_dir / "000_Hub_Semantico.md"

        sorted_cats = sorted(c for c in category_map if c and c not in ("Categories", "Knowledge"))
        total_notes = sum(len(notes) for cat, notes in category_map.items() if cat in sorted_cats)
        updated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        index_lines = [f"- [[{cat}]] ({len(category_map[cat])} notes)" for cat in sorted_cats]
        index_grid = "\n".join(index_lines)

        sections = []
        for cat in sorted_cats:
            notes = sorted(category_map[cat])
            links = "\n".join(f"- `{title}`" for title in notes if title != cat)
            sections.append(f"## [[{cat}]] ({len(notes)})\n\n{links}\n")

        sections_body = "\n---\n\n".join(sections)

        content = (
            f"---\n"
            f"domain: General Knowledge\n"
            f"type: hub\n"
            f"categories:\n"
            f"- '[[General Knowledge]]'\n"
            f"tags:\n"
            f"- hub-master\n"
            f"origin: atena-master-hub-service\n"
            f"id: ucm-hub-semantico-master\n"
            f"timestamp: '{datetime.now().isoformat()}'\n"
            f"---\n\n"
            f"# Semantic Hub — Vault Operational Map\n\n"
            f"> Generated automatically by **ATENA MasterHubService**.\n\n"
            f"| Metric | Value |\n"
            f"| :--- | :--- |\n"
            f"| **Total Tracked Notes** | `{total_notes}` |\n"
            f"| **Active Domains** | `{len(sorted_cats)}` |\n"
            f"| **Last Sync** | `{updated_at}` |\n\n"
            f"---\n\n"
            f"## Domain Quick Navigation\n\n"
            f"{index_grid}\n\n"
            f"---\n\n"
            f"{sections_body}\n"
        )
        master_file.write_text(content, encoding="utf-8")

    def regenerate_home(self, category_map: dict[str, set[str]]) -> None:
        home_file = self._vault_dir / "Home.md"
        sorted_cats = sorted(c for c in category_map if c and c not in ("Categories", "Knowledge"))
        total_notes = sum(len(notes) for cat, notes in category_map.items() if cat in sorted_cats)
        updated_at = datetime.now().strftime("%Y-%m-%d %H:%M")

        rows = "\n".join(
            f"| [[{cat}]] | `{len(category_map[cat])}` |" for cat in sorted_cats
        )

        content = (
            f"---\n"
            f"domain: General Knowledge\n"
            f"type: hub\n"
            f"tags:\n"
            f"- home\n"
            f"- dashboard\n"
            f"origin: atena-master-hub-service\n"
            f"id: ucm-home-dashboard\n"
            f"timestamp: '{datetime.now().isoformat()}'\n"
            f"---\n\n"
            f"# ATENA — Second Brain Dashboard\n\n"
            f"> Updated `{updated_at}` | **{total_notes}** tracked notes across **{len(sorted_cats)}** domains.\n\n"
            f"## Quick Links\n"
            f"- [[000_Hub_Semantico]] — Full Semantic Map\n"
            f"- `Knowledge/Vault_Health_Report.md` — Structural & Decision Linter Report\n"
            f"- `Knowledge/log.md` — Sync Activity Log\n\n"
            f"## Controlled Domains\n\n"
            f"| Domain | Notes |\n"
            f"| :--- | :---: |\n"
            f"{rows}\n"
        )
        home_file.write_text(content, encoding="utf-8")
