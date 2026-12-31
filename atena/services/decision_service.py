"""
Decision Ledger validation service (Layer 2).
Scans Obsidian notes tagged with #decision to surface missing review dates
and overdue post-mortem evaluations without blocking template-based capture.
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, TypedDict

import frontmatter

from atena.domain.ports import VaultStorage


class DecisionValidation(TypedDict):
    id: str
    title: str
    status: str
    message: str
    overdue: bool


ACTION_STATES: tuple[str, ...] = ("pending", "executed", "deliberate-hold", "decayed")


class DecisionService:
    """Audits active strategic decisions for review deadlines and metadata completeness."""

    def __init__(self, storage: VaultStorage) -> None:
        self._storage = storage

    def analyze_decisions_health(self) -> list[DecisionValidation]:
        decisions = self._storage.search_notes_by_tag("decision")
        report: list[DecisionValidation] = []
        today = date.today()

        for dec in decisions:
            post = getattr(dec, "raw_post", None) or {}
            state = post.get("decision_state") or post.get("stato_decisione") or "attiva"
            review_date_raw = post.get("review_date") or post.get("data_review")
            title = self._extract_title(dec.content, dec.id)

            if state not in ("active", "attiva", "under-review", "sotto-review"):
                continue

            if not review_date_raw or str(review_date_raw).strip() == "YYYY-MM-DD":
                report.append(
                    DecisionValidation(
                        id=dec.id,
                        title=title,
                        status="warning",
                        message="Review date is missing or unconfigured.",
                        overdue=False,
                    )
                )
                continue

            try:
                review_dt = (
                    review_date_raw
                    if isinstance(review_date_raw, date)
                    else date.fromisoformat(str(review_date_raw)[:10])
                )
                if review_dt <= today:
                    report.append(
                        DecisionValidation(
                            id=dec.id,
                            title=title,
                            status="action_required",
                            message=f"Review overdue since {review_dt.isoformat()}. Empirical post-mortem required.",
                            overdue=True,
                        )
                    )
            except (ValueError, TypeError):
                report.append(
                    DecisionValidation(
                        id=dec.id,
                        title=title,
                        status="error",
                        message=f"Invalid review date format: {review_date_raw}. Expected YYYY-MM-DD.",
                        overdue=False,
                    )
                )

        return report

    @staticmethod
    def _extract_title(content: str, fallback_id: str) -> str:
        for line in content.splitlines():
            if line.startswith("# "):
                return line[2:].strip()
        return fallback_id

    def create_decision(
        self,
        title: str,
        content: str | None = None,
        context: str | None = None,
        choice: str | None = None,
        alternatives: str | None = None,
        assumptions: str | None = None,
        kill_switch: str | None = None,
        review_date: str | None = None,
        review_days: int = 90,
        origin: str = "atena-agent-cli",
        action_status: str = "pending",
        derived_from: list[str] | None = None,
        projects: list[str] | None = None,
    ) -> dict[str, Any]:
        """Create a structured Decision Ledger note using VaultStorage frontmatter serialization."""
        vault_dir = self._storage.vault_dir
        decisions_dir = vault_dir / "Knowledge" / "Decisions"
        decisions_dir.mkdir(parents=True, exist_ok=True)

        today = date.today()
        today_str = today.isoformat()
        rev_str = review_date or (today + timedelta(days=review_days)).isoformat()

        safe_title = re.sub(r'[\\/*?:"<>|]', "", title.replace(" ", "_").replace("/", "-")).replace("..", "").strip()
        if not safe_title:
            safe_title = f"Decision_{today_str}_{uuid.uuid4().hex[:4]}"
        file_path = (decisions_dir / f"{safe_title}.md").resolve()
        if not file_path.is_relative_to(decisions_dir.resolve()):
            raise ValueError(f"Invalid decision title path: {title}")

        if not content or not content.strip():
            default_alt = "- **Alternative option:** Rejected due to unfavorable risk-reward trade-off."
            default_ass = "- **Assumption 1:** [Hypothesis]\n  - **Falsifier 1:** [Falsification condition]"
            default_kill = f"- **Trigger:** Review deadline on {rev_str} or invalidation of core assumptions."
            body = "\n".join(
                [
                    f"## 1. Context & Critical Variable\n{context or '_Context and core bottleneck._'}\n",
                    f"## 2. Operational Choice\n{choice or '_Selected course of action._'}\n",
                    f"## 3. Opportunity Cost (Rejected Alternatives)\n{alternatives or default_alt}\n",
                    f"## 4. Falsifiable Assumptions\n{assumptions or default_ass}\n",
                    f"## 5. Review Trigger / Kill-Switch\n{kill_switch or default_kill}\n",
                    "---\n## Post-Mortem Log (Complete at Review)\n- **Actual Outcome:** \n- **Key Learnings:** ",
                ]
            )
        else:
            body = content.strip()
            if "## Post-Mortem Log" not in body:
                body += "\n\n---\n## Post-Mortem Log (Complete at Review)\n- **Actual Outcome:** \n- **Key Learnings:** "

        if action_status not in ACTION_STATES:
            raise ValueError(f"Invalid action_status '{action_status}'. Expected one of {ACTION_STATES}.")

        post = frontmatter.Post(content=f"# Decision: {title}\n\n{body}\n")
        post["domain"] = "Decision Theory & Systems"
        post["type"] = "decision"
        post["categories"] = ["[[Decision Theory & Systems]]"]
        if projects:
            post["projects"] = [f"[[{p.replace('[[', '').replace(']]', '').strip()}]]" for p in projects if p.strip()]
        if derived_from:
            post["derived_from"] = [
                f"[[{s.replace('[[', '').replace(']]', '').strip()}]]" for s in derived_from if s.strip()
            ]
        post["tags"] = ["decision"]
        post["decision_state"] = "active"
        post["action_status"] = action_status
        post["decision_date"] = today_str
        post["review_date"] = rev_str
        post["origin"] = origin
        post["id"] = f"ucm-decision-{uuid.uuid4().hex[:8]}"
        post["timestamp"] = datetime.now().isoformat()

        self._storage.write_post(file_path, post)
        return {
            "success": True,
            "filename": file_path.stem,
            "path": f"Knowledge/Decisions/{file_path.name}",
            "review_date": rev_str,
            "action_status": action_status,
        }

    def record_post_mortem(
        self,
        title_or_id: str,
        outcome: str,
        learning: str,
        new_state: str = "validated",
        action_status: str | None = None,
    ) -> dict[str, Any]:
        """Update a Decision Ledger note's frontmatter state and post-mortem log atomically."""
        decisions_dir = self._storage.vault_dir / "Knowledge" / "Decisions"
        if not decisions_dir.exists():
            return {"success": False, "error": f"Decision '{title_or_id}' not found in Knowledge/Decisions/"}

        target_file: Path | None = None
        safe_slug = title_or_id.replace(" ", "_").replace("/", "-")
        decision_files = sorted(decisions_dir.glob("*.md"), key=lambda p: p.name.lower())

        for f in decision_files:
            if f.stem.lower() == safe_slug.lower() or f.stem.lower() == title_or_id.lower():
                target_file = f
                break

        if target_file is None:
            for f in decision_files:
                try:
                    candidate_post, _ = self._storage.read_post(f)
                    if str(candidate_post.get("id") or "").lower() == title_or_id.lower():
                        target_file = f
                        break
                except Exception:
                    continue

        if target_file is None:
            for f in decision_files:
                if title_or_id.lower() in f.stem.lower():
                    target_file = f
                    break

        if not target_file or not target_file.exists():
            return {"success": False, "error": f"Decision '{title_or_id}' not found in Knowledge/Decisions/"}

        post, _ = self._storage.read_post(target_file)
        today_str = date.today().isoformat()

        post["decision_state"] = new_state
        post.metadata.pop("stato_decisione", None)
        if action_status is not None:
            if action_status not in ACTION_STATES:
                raise ValueError(f"Invalid action_status '{action_status}'. Expected one of {ACTION_STATES}.")
            post["action_status"] = action_status
        effective_action = post.get("action_status", "pending")
        if "post_mortem_date" not in post.metadata:
            post["post_mortem_date"] = today_str

        pm_block = (
            f"\n- **Post-Mortem Date:** {today_str}\n"
            f"- **Final State:** {new_state.upper()}\n"
            f"- **Action Status:** {effective_action}\n"
            f"- **Actual Outcome:** {outcome.strip()}\n"
            f"- **Key Learnings:** {learning.strip()}\n"
        )

        body = post.content
        if "## Post-Mortem Log" in body:
            body = re.sub(
                r"## Post-Mortem Log.*$",
                f"## Post-Mortem Log (Completed {today_str})\n{pm_block}",
                body,
                flags=re.DOTALL,
            )
        else:
            body += f"\n\n---\n## Post-Mortem Log (Completed {today_str})\n{pm_block}"

        post.content = body
        self._storage.write_post(target_file, post)
        return {
            "success": True,
            "filename": target_file.stem,
            "new_state": new_state,
            "action_status": effective_action,
            "post_mortem_date": today_str,
            "path": f"Knowledge/Decisions/{target_file.name}",
        }
