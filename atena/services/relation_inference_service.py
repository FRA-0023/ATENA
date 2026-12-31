"""
Typed directional relation inference service.
Extracts semantic predicates (`extends`, `contradicts`, `implements`, `prerequisite`)
between high-similarity notes using structured JSON output.
"""

from __future__ import annotations

import json

from atena.adapters.logger import get_logger
from atena.domain.ports import ClusterIndex, EmbeddingProvider, LLMProvider, VaultStorage

logger = get_logger(__name__)

VALID_EDGE_TYPES: tuple[str, ...] = ("extends", "contradicts", "implements", "prerequisite")
MIN_CONTRADICTION_REASON_LEN: int = 15

EDGE_DEFINITIONS_BLOCK: str = (
    "Predicate definitions (apply strictly):\n"
    "- 'extends': Note A builds on, complements, deepens, or applies Note B's idea from another angle.\n"
    "- 'implements': Note A turns Note B's theory/principle into concrete code, steps, script, or workflow.\n"
    "- 'prerequisite': Understanding Note B is required before Note A makes sense.\n"
    "- 'contradicts': STRICT ONLY when Note A and Note B discuss the exact same topic/claim/mechanism "
    "and assert mutually exclusive or directly opposing conclusions. Complementary strategies, "
    "different abstraction levels, or distinct tools that help each other are 'extends' or 'none'.\n"
    "- 'none': Weak, tangential, or unrelated."
)


def validate_edge_decision(edge_type: str, reason: str = "") -> str:
    """Reject unsubstantiated `contradicts` edges lacking a concrete opposing-claim justification."""
    normalized = str(edge_type or "none").strip().lower()
    if normalized not in VALID_EDGE_TYPES:
        return "none"
    if normalized == "contradicts" and len(str(reason or "").strip()) < MIN_CONTRADICTION_REASON_LEN:
        logger.debug("Rejected unjustified 'contradicts' edge (reason too short: %r).", reason)
        return "none"
    return normalized


class RelationInferenceService:
    """Infers directional typed edges across semantically close vault notes."""

    def __init__(
        self,
        vault_storage: VaultStorage,
        cluster_index: ClusterIndex,
        embedding_provider: EmbeddingProvider,
        llm_provider: LLMProvider | None = None,
        model_name: str = "qwen3:8b",
    ) -> None:
        self.vault_storage = vault_storage
        self.cluster_index = cluster_index
        self.embedding_provider = embedding_provider
        if llm_provider is None:
            from atena.adapters.ollama_llm import OllamaLLMAdapter

            self.llm_provider: LLMProvider = OllamaLLMAdapter(
                model_name=model_name,
                format_json=True,
            )
        else:
            self.llm_provider = llm_provider
        self.model_name = model_name

    def _call_llm_json(self, prompt: str) -> dict:
        try:
            res = self.llm_provider.generate(prompt=prompt)
            if "{" not in res or "}" not in res:
                return {}
            clean = res[res.find("{") : res.rfind("}") + 1]
            return json.loads(clean)
        except Exception as exc:
            logger.error("LLMProvider relation inference error: %s", exc)
            if "daily quota exhausted" in str(exc).lower():
                raise
            return {}

    def infer_vault_relations(self, directory_filter: str = "", start_index: int = 1) -> dict[str, int]:
        """Scan notes, locate vector candidates, and classify directional edge types."""
        # Sort paths so resumable --start-index offsets stay deterministic across OS filesystems.
        note_paths = sorted(
            (
                p
                for p in self.vault_storage.iter_note_paths(exclude_hubs=True, exclude_categories=True)
                if not directory_filter or directory_filter.lower() in str(p.parent).lower()
            ),
            key=lambda p: p.as_posix(),
        )
        total_notes = len(note_paths)
        notes_analyzed = 0
        relations_added = 0

        for idx, p in enumerate(note_paths, start=1):
            if idx < start_index:
                continue
            try:
                post, _ = self.vault_storage.read_post(p)
                ucm_id = post.get("id")
                if not ucm_id:
                    continue

                ucm = self.vault_storage.load_ucm(str(ucm_id))
                notes_analyzed += 1

                get_emb = getattr(self.cluster_index, "get_embedding", None)
                emb = (get_emb(ucm.id) if callable(get_emb) else None) or self.embedding_provider.embed(
                    ucm.content[:2000]
                )
                raw_candidates = self.cluster_index.find_similar_notes(emb, top_k=5)
                candidates = [(t_id, score) for t_id, score in raw_candidates if score >= 0.62][:3]

                existing_links = set(
                    ucm.extends + ucm.contradicts + ucm.implements + ucm.prerequisite + ucm.derived_from + ucm.leads_to
                )

                pending_targets: list[tuple[str, str]] = []
                for target_id, _score in candidates:
                    if target_id == ucm.id:
                        continue
                    try:
                        target_ucm = self.vault_storage.load_ucm(target_id)
                        find_path = getattr(self.vault_storage, "_find_path_by_id", None)
                        target_name = find_path(target_id).stem if callable(find_path) else target_ucm.suggest_filename()
                        if any(target_name in link for link in existing_links):
                            continue
                        pending_targets.append((target_name, target_ucm.content[:800]))
                    except Exception:
                        continue

                updated = False
                if len(pending_targets) == 1:
                    target_name, target_body = pending_targets[0]
                    prompt = (
                        "Determine the directional semantic relation from Note A to Note B.\n"
                        f"{EDGE_DEFINITIONS_BLOCK}\n\n"
                        "If returning 'contradicts', provide 'reason' quoting the two incompatible claims.\n"
                        'Return ONLY JSON: {"relation": "<type_or_none>", "reason": "<short_reason_if_contradicts>"}.\n\n'
                        f"Note A ({ucm.suggest_filename()}):\n{ucm.content[:1000]}\n\n"
                        f"Note B ({target_name}):\n{target_body}"
                    )
                    result = self._call_llm_json(prompt)
                    raw_edge = str(
                        result.get("relation")
                        or (result.get("relations", {}).get("1") if isinstance(result.get("relations"), dict) else None)
                        or result.get("1", "none")
                    )
                    raw_reason = str(
                        result.get("reason")
                        or (result.get("reasons", {}).get("1") if isinstance(result.get("reasons"), dict) else "")
                        or ""
                    )
                    edge_type = validate_edge_decision(raw_edge, raw_reason)
                    if edge_type in VALID_EDGE_TYPES:
                        getattr(ucm, edge_type).append(target_name)
                        existing_links.add(target_name)
                        relations_added += 1
                        updated = True
                elif len(pending_targets) > 1:
                    cand_blocks = "\n\n".join(
                        f"[{idx}] {t_name}:\n{t_body}" for idx, (t_name, t_body) in enumerate(pending_targets, start=1)
                    )
                    prompt = (
                        "Determine the directional semantic relation from Note A to each numbered candidate note.\n"
                        f"{EDGE_DEFINITIONS_BLOCK}\n\n"
                        "For any entry marked 'contradicts', include its justification in 'reasons' naming the two incompatible claims.\n"
                        'Return ONLY JSON: {"relations": {"1": "<type_or_none>", "2": "<type_or_none>"}, "reasons": {"1": "<only_if_contradicts>"}}.\n\n'
                        f"Note A ({ucm.suggest_filename()}):\n{ucm.content[:1000]}\n\n"
                        f"Candidates:\n{cand_blocks}"
                    )
                    result = self._call_llm_json(prompt)
                    rels_map = result.get("relations")
                    raw_reasons = result.get("reasons")
                    reasons_map: dict[object, object] = raw_reasons if isinstance(raw_reasons, dict) else {}
                    if not isinstance(rels_map, dict) and any(str(i) in result for i in range(1, len(pending_targets) + 1)):
                        rels_map = result
                    if isinstance(rels_map, dict):
                        for idx, (target_name, _t_body) in enumerate(pending_targets, start=1):
                            raw_edge = str(rels_map.get(str(idx), "none"))
                            raw_reason = str(reasons_map.get(str(idx), ""))
                            edge_type = validate_edge_decision(raw_edge, raw_reason)
                            if edge_type in VALID_EDGE_TYPES:
                                getattr(ucm, edge_type).append(target_name)
                                existing_links.add(target_name)
                                relations_added += 1
                                updated = True
                    elif "relation" in result:
                        raw_edge = str(result.get("relation", "none"))
                        raw_reason = str(result.get("reason", ""))
                        edge_type = validate_edge_decision(raw_edge, raw_reason)
                        if edge_type in VALID_EDGE_TYPES:
                            target_name = pending_targets[0][0]
                            getattr(ucm, edge_type).append(target_name)
                            existing_links.add(target_name)
                            relations_added += 1
                            updated = True

                if updated:
                    self.vault_storage.update_ucm(ucm)

            except Exception as exc:
                logger.warning("Failed relation inference on '%s': %s", p.name, exc)
                if "daily quota exhausted" in str(exc).lower():
                    logger.error("Stopping relation inference early due to daily API quota exhaustion.")
                    break

            if idx % 10 == 0 or idx == total_notes:
                logger.info(
                    "RelationInference progress: %d/%d notes (%d relations added)",
                    idx,
                    total_notes,
                    relations_added,
                )

        return {"notes_analyzed": notes_analyzed, "relations_added": relations_added}
