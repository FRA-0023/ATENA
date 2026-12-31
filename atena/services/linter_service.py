"""
Semantic & Structural Vault Linter (Layer 4).
Audits the Obsidian Vault for:
1. Dangling Wikilinks (frequently cited stubs lacking an .md file)
2. Decision Ledger health (missing review dates or overdue post-mortems)
3. Orphan notes (zero inbound and zero outbound links)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

import frontmatter

from atena.adapters.logger import get_logger
from atena.adapters.obsidian_vault_storage import ObsidianVaultStorage
from atena.domain.ports import VaultStorage

logger = get_logger("LinterService")


@dataclass
class DanglingLink:
    target: str
    referenced_in: list[str] = field(default_factory=list)
    count: int = 0


@dataclass
class DecisionIssue:
    file_name: str
    path: str
    issue: str
    review_date: str | None = None


@dataclass
class ConsolidationCandidate:
    category: str
    notes: list[str]
    reason: str


@dataclass
class FreshnessIssue:
    file_name: str
    path: str
    volatility: str
    issue: str
    review_date: str | None = None


@dataclass
class FreshnessCandidate:
    file_name: str
    path: str
    signals: list[str] = field(default_factory=list)


_VOLATILE_SOURCE_RE = re.compile(
    r"(https?://(?:www\.)?(?:vercel|stripe|openai|anthropic|ai\.google\.dev|deepseek|"
    r"cloudflare|oracle|supabase|neon|sentry|posthog|agenziaentrate|inps|eur-lex|"
    r"github\.com/features/copilot/plans|cursor\.com/pricing|mistral\.ai))",
    re.IGNORECASE,
)


def evaluate_freshness_warning(post: frontmatter.Post, today: date | None = None) -> tuple[str, str, str | None] | None:
    """Return (volatility, message, review_iso) when a tagged note is overdue, due soon, or unverified."""
    volatility = str(post.get("volatility") or "").strip().lower()
    if volatility not in ("high", "medium"):
        return None
    ref_day = today or date.today()
    ver_status = str(post.get("verification_status") or "").strip().lower()
    rev_raw = post.get("data_review") or post.get("review_date")
    rev_iso: str | None = None
    days_left: int | None = None
    if rev_raw:
        try:
            rev_dt = rev_raw if isinstance(rev_raw, date) else date.fromisoformat(str(rev_raw)[:10])
            rev_iso = rev_dt.isoformat()
            days_left = (rev_dt - ref_day).days
        except Exception:
            return (volatility, f"Invalid data_review format: {rev_raw}.", str(rev_raw))

    if days_left is not None and days_left < 0:
        return (volatility, f"OVERDUE by {abs(days_left)} day(s) (review date: {rev_iso}).", rev_iso)
    if days_left == 0:
        return (volatility, f"DUE TODAY ({rev_iso}): verify against primary sources.", rev_iso)
    if days_left is not None and days_left <= 7:
        return (volatility, f"DUE SOON in {days_left} day(s) ({rev_iso}).", rev_iso)
    if volatility == "high" and ver_status == "unverified":
        due_txt = f" (review by {rev_iso})" if rev_iso else ""
        return (volatility, f"High-volatility note pending verification against primary sources{due_txt}.", rev_iso)
    return None


@dataclass
class LintReport:
    total_notes_scanned: int = 0
    dangling_links: list[DanglingLink] = field(default_factory=list)
    decision_issues: list[DecisionIssue] = field(default_factory=list)
    freshness_issues: list[FreshnessIssue] = field(default_factory=list)
    freshness_candidates: list[FreshnessCandidate] = field(default_factory=list)
    orphan_notes: list[str] = field(default_factory=list)
    consolidation_candidates: list[ConsolidationCandidate] = field(default_factory=list)
    implicit_decisions: list[str] = field(default_factory=list)
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())

    def format_markdown(self) -> str:
        lines = [
            "# ATENA — Vault Health Report",
            f"> Scan completed on **{datetime.now().strftime('%Y-%m-%d %H:%M')}** across **{self.total_notes_scanned}** notes.",
            "",
            "---",
            "",
            f"## 1. Priority Missing Concepts (Dangling Wikilinks: {len(self.dangling_links)})",
            "Concepts referenced via `[[...]]` without an existing `.md` note:",
            "",
        ]

        if not self.dangling_links:
            lines.append("*No dangling wikilinks detected.*")
        else:
            for stub in self.dangling_links[:15]:
                refs = ", ".join(f"`{r}`" for r in stub.referenced_in[:3])
                extra = f" (+{len(stub.referenced_in) - 3} more)" if len(stub.referenced_in) > 3 else ""
                lines.append(f"- **`{stub.target}`** (cited {stub.count} times in: {refs}{extra})")

        lines.extend(
            [
                "",
                "---",
                "",
                f"## 2. Decision Ledger Health ({len(self.decision_issues)} issues)",
            ]
        )
        if not self.decision_issues:
            lines.append("*All active decisions are valid and within review schedule.*")
        else:
            for di in self.decision_issues:
                lines.append(f"- **`{di.file_name}`**: {di.issue}")

        lines.extend(
            [
                "",
                "---",
                "",
                f"## 3. Freshness & Verification Audit ({len(self.freshness_issues)} issues)",
            ]
        )
        if not self.freshness_issues:
            lines.append("*All tracked volatile notes are verified and within review schedule.*")
        else:
            for fi in self.freshness_issues:
                lines.append(f"- **`{fi.file_name}`** (`{fi.volatility}`): {fi.issue}")

        if self.freshness_candidates:
            lines.extend(
                [
                    "",
                    "### Passive Volatility Candidates (manual review suggested)",
                ]
            )
            for fc in self.freshness_candidates:
                sigs = ", ".join(fc.signals[:3])
                lines.append(f"- **`{fc.file_name}`** (`{fc.path}`): detects `{sigs}`")

        lines.extend(
            [
                "",
                "---",
                "",
                f"## 4. Orphan Notes ({len(self.orphan_notes)})",
            ]
        )
        if not self.orphan_notes:
            lines.append("*No orphan notes detected.*")
        else:
            for orphan in self.orphan_notes[:25]:
                lines.append(f"- `{orphan}`")

        return "\n".join(lines) + "\n"


class LinterService:
    """Runs structural, graph-connectivity, and decision-ledger audits over the Vault."""

    def __init__(self, vault_dir: str | Path, vault_storage: VaultStorage | None = None) -> None:
        self._vault_dir = Path(vault_dir)
        self._vault_storage = vault_storage or ObsidianVaultStorage(str(self._vault_dir))

    def run_audit(self) -> LintReport:
        report = LintReport()
        if not self._vault_dir.exists():
            return report

        existing_stems: set[str] = set()
        notes_data: list[tuple[Path, str, frontmatter.Post]] = []

        for p in self._vault_storage.iter_note_paths(exclude_hubs=False, exclude_categories=False):
            existing_stems.add(p.stem.lower())
            try:
                post, _ = self._vault_storage.read_post(p)
                notes_data.append((p, p.stem, post))
            except Exception:
                continue

        report.total_notes_scanned = len(notes_data)

        dangling_map: dict[str, set[str]] = {}
        outbound_counts: dict[str, int] = {}
        inbound_counts: dict[str, int] = {}
        today = date.today()

        for path, stem, post in notes_data:
            rel_path = path.relative_to(self._vault_dir).as_posix()
            if "Knowledge/Categories" in rel_path or stem in ("Home", "000_Hub_Semantico", "Vault_Health_Report"):
                continue

            # Extract all wikilinks from body and relational frontmatter fields
            links: set[str] = set()
            for match in re.findall(r"\[\[(.*?)\]\]", post.content):
                target = match.split("|")[0].split("#")[0].strip()
                if (
                    target
                    and "],[" not in target
                    and not re.match(r"^[\d\s.,/\-]+$", target)
                    and not re.search(r"\.(png|jpg|jpeg|gif|webp|svg|pdf|mp4)$", target, re.IGNORECASE)
                ):
                    links.add(target)

            for field_key in (
                "related",
                "projects",
                "courses",
                "extends",
                "contradicts",
                "implements",
                "prerequisite",
                "derived_from",
                "leads_to",
            ):
                vals: Any = post.get(field_key) or []
                if isinstance(vals, str):
                    vals = [vals]
                for v in vals:
                    clean = str(v).replace("[[", "").replace("]]", "").strip()
                    if clean and clean != "Documenti":
                        links.add(clean)

            outbound_counts[stem.lower()] = len(links)
            for target in links:
                t_low = target.lower()
                if t_low in existing_stems:
                    inbound_counts[t_low] = inbound_counts.get(t_low, 0) + 1
                else:
                    dangling_map.setdefault(target, set()).add(stem)

            # Audit Decision Ledger notes
            tags: Any = post.get("tags") or []
            if isinstance(tags, str):
                tags = [tags]
            if "decision" in tags or "Decisions" in rel_path:
                state = post.get("decision_state") or post.get("stato_decisione") or "active"
                if state in ("active", "attiva", "under-review", "sotto-review"):
                    rev_raw = post.get("review_date") or post.get("data_review")
                    if not rev_raw or str(rev_raw).strip() == "YYYY-MM-DD":
                        report.decision_issues.append(
                            DecisionIssue(file_name=stem, path=rel_path, issue="Missing review_date.")
                        )
                    else:
                        try:
                            rev_dt = rev_raw if isinstance(rev_raw, date) else date.fromisoformat(str(rev_raw)[:10])
                            if rev_dt <= today:
                                report.decision_issues.append(
                                    DecisionIssue(
                                        file_name=stem,
                                        path=rel_path,
                                        issue=f"Review overdue since {rev_dt.isoformat()}.",
                                        review_date=rev_dt.isoformat(),
                                    )
                                )
                        except Exception:
                            report.decision_issues.append(
                                DecisionIssue(file_name=stem, path=rel_path, issue=f"Invalid review_date: {rev_raw}")
                            )

            # Audit time-sensitive notes explicitly tagged with volatility
            fresh_alert = evaluate_freshness_warning(post, today=today)
            if fresh_alert is not None:
                vol, msg, rev_iso = fresh_alert
                report.freshness_issues.append(
                    FreshnessIssue(
                        file_name=stem,
                        path=rel_path,
                        volatility=vol,
                        issue=msg,
                        review_date=rev_iso,
                    )
                )
            elif not post.get("volatility") and any(
                rel_path.startswith(f"Knowledge/{f}/")
                for f in ("Agents", "Business Strategy", "Business & Strategy", "Career", "Projects", "Decisions")
            ):
                hits = sorted({m.group(1).lower() for m in _VOLATILE_SOURCE_RE.finditer(post.content)})
                if hits:
                    report.freshness_candidates.append(
                        FreshnessCandidate(file_name=stem, path=rel_path, signals=hits)
                    )

        for target, refs in dangling_map.items():
            report.dangling_links.append(
                DanglingLink(target=target, referenced_in=sorted(refs), count=len(refs))
            )
        report.dangling_links.sort(key=lambda x: x.count, reverse=True)

        for path, stem, _post in notes_data:
            low = stem.lower()
            rel_path = path.relative_to(self._vault_dir).as_posix()
            if "Knowledge/Categories" in rel_path or stem in ("Home", "000_Hub_Semantico", "Vault_Health_Report", "log"):
                continue
            if outbound_counts.get(low, 0) == 0 and inbound_counts.get(low, 0) == 0:
                report.orphan_notes.append(stem)

        return report

    def save_report(self, report: LintReport) -> Path:
        out_path = self._vault_dir / "Knowledge" / "Vault_Health_Report.md"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report.format_markdown(), encoding="utf-8")
        return out_path
