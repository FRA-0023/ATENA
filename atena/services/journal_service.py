"""
Operational Reflection & Decision Falsification Service (Layers 2 & 3).
Anchors daily operational friction and strategic hesitation against:
1. Active Decision Ledger assumptions and kill-switches.
2. Conceptual mental models stored in the Obsidian Vault.
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Any

from atena.adapters.logger import get_logger
from atena.domain.entities import UCM, ConsolidationState, ProposalState
from atena.domain.ports import ClusterIndex, EmbeddingProvider, LLMProvider, VaultStorage

logger = get_logger("JournalService")


class JournalService:
    """Runs dialectical friction analysis against active decisions and vault mental models."""

    def __init__(
        self,
        vault_storage: VaultStorage,
        cluster_index: ClusterIndex,
        embedding_provider: EmbeddingProvider,
        llm: LLMProvider | None = None,
        vault_dir: str | Path | None = None,
    ) -> None:
        self.vault_storage = vault_storage
        self.cluster_index = cluster_index
        self.embedding_provider = embedding_provider
        self.llm = llm
        self.vault_dir = Path(vault_dir) if vault_dir else None

    def analyze_friction(
        self,
        friction_text: str,
        save_to_vault: bool = False,
        title: str | None = None,
    ) -> dict[str, Any]:
        logger.info("Running reflective friction analysis: %s...", friction_text[:80])

        matched_decisions = self._retrieve_relevant_decisions(friction_text)
        matched_models = self._retrieve_conceptual_models(
            friction_text,
            exclude_ids={d["id"] for d in matched_decisions},
        )
        synthesis = self._generate_synthesis(friction_text, matched_decisions, matched_models)

        result: dict[str, Any] = {
            "success": True,
            "friction_text": friction_text,
            "involved_decisions": matched_decisions,
            "conceptual_models": matched_models,
            "dialectical_synthesis": synthesis,
            "saved_file": None,
        }

        if save_to_vault:
            saved_file = self._save_journal_entry(
                friction_text=friction_text,
                synthesis=synthesis,
                involved_decisions=matched_decisions,
                title=title,
            )
            result["saved_file"] = saved_file

        return result

    def _retrieve_relevant_decisions(self, text: str, max_decisions: int = 3) -> list[dict[str, Any]]:
        decisions = self.vault_storage.search_notes_by_tag("decision")
        if not decisions:
            return []

        keywords = set(re.findall(r"\b[a-zA-Z]{4,}\b", text.lower()))
        candidates: list[dict[str, Any]] = []

        for dec in decisions:
            post = getattr(dec, "raw_post", None) or {}
            state = post.get("decision_state") or post.get("stato_decisione") or "active"
            if state not in ("active", "attiva", "under-review", "sotto-review"):
                continue

            dec_lower = dec.content.lower()
            name = dec.suggest_filename()
            overlap = sum(1 for kw in keywords if kw in dec_lower)
            if overlap > 0 or not keywords:
                candidates.append(
                    {
                        "id": dec.id,
                        "title": name,
                        "overlap": overlap,
                        "preview": dec.content[:400],
                    }
                )

        candidates.sort(key=lambda x: x["overlap"], reverse=True)
        return candidates[:max_decisions]

    def _retrieve_conceptual_models(
        self,
        text: str,
        exclude_ids: set[str],
        top_k: int = 3,
    ) -> list[dict[str, Any]]:
        models: list[dict[str, Any]] = []
        try:
            emb = self.embedding_provider.embed(text[:2000])
            hits = self.cluster_index.find_similar_notes(emb, top_k=top_k + len(exclude_ids))
            for uid, score in hits:
                if uid in exclude_ids:
                    continue
                try:
                    ucm = self.vault_storage.load_ucm(uid)
                    models.append(
                        {
                            "id": uid,
                            "title": ucm.suggest_filename(),
                            "score": round(score, 4),
                            "preview": ucm.content[:350],
                        }
                    )
                    if len(models) >= top_k:
                        break
                except Exception:
                    continue
        except Exception as exc:
            logger.warning("Conceptual model retrieval skipped: %s", exc)
        return models

    def _generate_synthesis(
        self,
        friction_text: str,
        decisions: list[dict[str, Any]],
        models: list[dict[str, Any]],
    ) -> str:
        if not self.llm:
            return (
                f"Friction recorded: {friction_text}\n"
                f"Active decisions matched: {[d['title'] for d in decisions]}\n"
                f"Vault models matched: {[m['title'] for m in models]}"
            )

        context_lines = [
            f"DECISION {d['title']}: {d['preview']}" for d in decisions
        ] + [
            f"MODEL {m['title']} (score {m['score']}): {m['preview']}" for m in models
        ]
        system_instruction = (
            "You are ATENA's Dialectical Coach. Confront the user's operational friction "
            "against their active Decision Ledger assumptions and stored mental models. "
            "Identify cognitive biases, falsification signals, and a concrete next action."
        )
        prompt = f"FRICTION:\n{friction_text}\n\nVAULT CONTEXT:\n" + "\n\n".join(context_lines)
        try:
            return self.llm.generate(prompt=prompt, system_instruction=system_instruction)
        except Exception as exc:
            logger.warning("Dialectical synthesis fallback: %s", exc)
            return f"Synthesis unavailable ({exc})."

    def _save_journal_entry(
        self,
        friction_text: str,
        synthesis: str,
        involved_decisions: list[dict[str, Any]],
        title: str | None = None,
    ) -> str:
        today_str = date.today().isoformat()
        entry_title = title or f"Journal_{today_str}_{uuid.uuid4().hex[:4]}"
        content = (
            f"# {entry_title}\n\n"
            f"## Operational Friction\n{friction_text}\n\n"
            f"## Dialectical Synthesis\n{synthesis}\n"
        )
        ucm = UCM(
            id=f"ucm-journal-{uuid.uuid4().hex[:8]}",
            timestamp=datetime.now(),
            origin="atena-journal",
            content=content,
            consolidation_state=ConsolidationState.ALONE,
            proposal_state=ProposalState.CONFIRMED,
            domain="Decision Theory & Systems",
            doc_type="journal",
            source_channel="manual",
            cluster=["Decision Theory & Systems"],
            related=[d["title"] for d in involved_decisions],
            topics=["journal", "reflection"],
        )
        self.vault_storage.save_ucm(ucm)
        return ucm.suggest_filename()
