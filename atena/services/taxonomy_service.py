"""
Controlled Facet Taxonomy Service for ATENA.
Separates orthogonal classification axes (domain, type, source) to eliminate
dimensional collisions between topics, document formats, and origin channels.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from atena.domain.ports import ClusterIndex, EmbeddingProvider, LLMProvider


CONTROLLED_DOMAINS: tuple[str, ...] = (
    "Artificial Intelligence & ML",
    "Data Science & Analytics",
    "Economics & Finance",
    "Business & Strategy",
    "Marketing & Sales",
    "Decision Theory & Systems",
    "Software & Agents",
    "Cognitive Sciences & Growth",
    "Law & Society",
    "General Knowledge",
)

DOCUMENT_TYPES: tuple[str, ...] = (
    "concept",
    "decision",
    "project",
    "source-summary",
    "journal",
    "hub",
)

SOURCE_CHANNELS: tuple[str, ...] = (
    "webclip",
    "university",
    "book",
    "conversation",
    "manual",
)

# Maps legacy fragmented labels, synonyms, and typos to the closed controlled domain vocabulary
SYNONYM_MAP: dict[str, str] = {
    "artificial intelligence": "Artificial Intelligence & ML",
    "artificial intelligence & ml": "Artificial Intelligence & ML",
    "machine learning": "Artificial Intelligence & ML",
    "text mining and search": "Artificial Intelligence & ML",
    "information retrieval": "Artificial Intelligence & ML",
    "agents": "Software & Agents",
    "atena": "Software & Agents",
    "guida agentica": "Software & Agents",
    "computational methods": "Data Science & Analytics",
    "data science": "Data Science & Analytics",
    "data science & analytics": "Data Science & Analytics",
    "data science lab": "Data Science & Analytics",
    "data management": "Data Science & Analytics",
    "data analysis": "Data Science & Analytics",
    "data strategy": "Data Science & Analytics",
    "data visualization": "Data Science & Analytics",
    "big data": "Data Science & Analytics",
    "statistical modelling": "Data Science & Analytics",
    "time series analysis": "Data Science & Analytics",
    "casual networks": "Data Science & Analytics",
    "causal networks": "Data Science & Analytics",
    "ricerca operativa": "Decision Theory & Systems",
    "decision making": "Decision Theory & Systems",
    "decision models": "Decision Theory & Systems",
    "decisions": "Decision Theory & Systems",
    "modelli mentali": "Decision Theory & Systems",
    "econometrics": "Data Science & Analytics",
    "macroeconomia": "Economics & Finance",
    "microeconomia": "Economics & Finance",
    "politica economica": "Economics & Finance",
    "investments": "Economics & Finance",
    "business": "Business & Strategy",
    "business strategy": "Business & Strategy",
    "strategy": "Business & Strategy",
    "gestione aziendale": "Business & Strategy",
    "fondamenti di economia aziendale": "Business & Strategy",
    "enterprise architectures": "Business & Strategy",
    "projects": "Business & Strategy",
    "marketing": "Marketing & Sales",
    "marketers": "Marketing & Sales",
    "marketing analytics": "Marketing & Sales",
    "sales": "Marketing & Sales",
    "sales and negotiation": "Marketing & Sales",
    "sales & negotiation": "Marketing & Sales",
    "communication": "Marketing & Sales",
    "public speaking": "Marketing & Sales",
    "networking": "Marketing & Sales",
    "mozi advices": "Business & Strategy",
    "career": "Cognitive Sciences & Growth",
    "career development": "Cognitive Sciences & Growth",
    "personal growth": "Cognitive Sciences & Growth",
    "mental health": "Cognitive Sciences & Growth",
    "psychology": "Cognitive Sciences & Growth",
    "philosophy": "Cognitive Sciences & Growth",
    "leadership": "Cognitive Sciences & Growth",
    "learning and education": "Cognitive Sciences & Growth",
    "time management": "Cognitive Sciences & Growth",
    "time": "Cognitive Sciences & Growth",
    "action": "Cognitive Sciences & Growth",
    "juridical and social issues in information society": "Law & Society",
    "diritto pubblico e dell'informatica": "Law & Society",
    "diritto pubblico e dell’informatica": "Law & Society",
    "culture and society": "Law & Society",
    "literature and art": "General Knowledge",
}

NOISE_LABELS: frozenset[str] = frozenset(
    {
        "webclips",
        "ibicocca",
        "notes - ibicocca",
        "unimib",
        "unibs",
        "documenti",
        "knowledge",
        "knowledge base",
        "appunti random",
        "categories",
        "reading list",
        "courses",
        "projects",
        "decisions",
    }
)

DOMAIN_KEYWORDS: dict[str, list[str]] = {
    "Artificial Intelligence & ML": [
        "artificial intelligence", "machine learning", "deep learning", "neural",
        "llm", "gpt", "generative ai", "prompt", "nlp", "transformer", "embedding",
        "intelligenza artificiale", "rete neurale", "apprendimento automatico",
    ],
    "Software & Agents": [
        "agent", "atena", "python", "fastapi", "docker", "api", "hexagonal",
        "chromadb", "rag", "automation", "cli", "git", "architecture",
        "agente", "automazione", "architettura software", "codice", "script",
    ],
    "Data Science & Analytics": [
        "data science", "analytics", "statistics", "regression", "clustering",
        "sql", "dashboard", "dataset", "causal", "time series", "econometrics",
        "statistica", "econometria", "analisi dati", "data strategy", "metriche", "kpi",
    ],
    "Business & Strategy": [
        "business", "entrepreneur", "startup", "revenue", "profit", "scale",
        "founder", "investor", "strategy", "b2b", "saas", "moat",
        "strategia", "impresa", "azienda", "mercato", "competitor", "vantaggio competitivo",
        "guerra", "conflitto", "posizionamento",
    ],
    "Marketing & Sales": [
        "marketing", "funnel", "conversion", "lead", "copywriting", "seo",
        "brand", "audience", "sales", "negotiation", "closing", "pitch",
        "vendita", "vendite", "negoziazione", "copy", "cliente", "offerta",
    ],
    "Decision Theory & Systems": [
        "decision", "antifragility", "systems thinking", "payoff", "kill switch",
        "post-mortem", "mental model", "optimization", "trade-off",
        "decisione", "antifragile", "pensiero sistemico", "modello mentale", "ottimizzazione",
    ],
    "Economics & Finance": [
        "macroeconomics", "microeconomics", "portfolio", "sharpe", "interest rate",
        "inflation", "market equilibrium", "game theory", "pricing",
        "economia", "finanza", "portafoglio", "inflazione", "tasso", "teoria dei giochi",
    ],
    "Cognitive Sciences & Growth": [
        "mindset", "habit", "productivity", "focus", "discipline", "psychology",
        "mental health", "learning", "leadership", "career",
        "psicologia", "abitudini", "produttività", "disciplina", "crescita", "apprendimento",
    ],
    "Law & Society": [
        "regulation", "gdpr", "privacy", "compliance", "copyright", "legal",
        "ethics", "society", "policy",
        "normativa", "legge", "diritto", "etica", "società", "contratto",
    ],
}


@dataclass(frozen=True)
class FacetClassification:
    """Orthogonal facet assignment separating topic domain, format type, and origin channel."""

    domain: str
    doc_type: str
    source_channel: str
    categories: list[str]


class TaxonomyService:
    """Enforces closed-vocabulary domain mapping and orthogonal facet normalization."""

    def normalize_domain(self, raw_label: str) -> str:
        clean = str(raw_label).replace("[[", "").replace("]]", "").strip()
        if not clean:
            return "General Knowledge"
        if clean in CONTROLLED_DOMAINS:
            return clean
        lowered = clean.lower()
        if lowered in SYNONYM_MAP:
            return SYNONYM_MAP[lowered]
        return "General Knowledge"

    def normalize_categories(self, cat_list: list[str], rel_parents: list[str]) -> list[str]:
        """Map legacy folder paths and raw categories onto the closed controlled domain set, preserving priority order."""
        specific_domains: list[str] = []
        for c in cat_list:
            clean = str(c).replace("[[", "").replace("]]", "").strip()
            if not clean:
                continue
            low = clean.lower()
            if low in NOISE_LABELS:
                continue
            mapped = self.normalize_domain(clean)
            if mapped != "General Knowledge" and mapped not in specific_domains:
                specific_domains.append(mapped)

        for parent in rel_parents:
            low_p = parent.lower()
            if low_p in NOISE_LABELS:
                continue
            if low_p in SYNONYM_MAP:
                mapped = SYNONYM_MAP[low_p]
                if mapped != "General Knowledge" and mapped not in specific_domains:
                    specific_domains.append(mapped)

        if specific_domains:
            return specific_domains
        return ["General Knowledge"]

    def infer_facets(
        self,
        content: str,
        raw_categories: list[str],
        rel_parents: list[str],
        llm: LLMProvider | None = None,
        explicit_domain: str | None = None,
        embedding_provider: EmbeddingProvider | None = None,
        cluster_index: ClusterIndex | None = None,
        domain_locked: bool = False,
        note_embedding: list[float] | None = None,
        min_confidence: float = 0.62,
        min_margin: float = 0.05,
    ) -> FacetClassification:
        """
        Determine (domain, doc_type, source_channel) using:
        - locked/confirmed metadata preservation when domain_locked is True,
        - Level 1 semantic kNN via embeddings + ClusterIndex,
        - Level 2 structured LLM tie-breaker on low-confidence or ambiguous cases,
        - keyword scoring strictly as last-resort fallback.
        """
        parents_lower = [p.lower() for p in rel_parents]

        # Infer source channel strictly from structural origin
        source_channel = "manual"
        if "webclips" in parents_lower:
            source_channel = "webclip"
        elif any(u in parents_lower for u in ("unimib", "unibs", "courses", "ibicocca")):
            source_channel = "university"
        elif "reading list" in parents_lower:
            source_channel = "book"

        # Infer document type from structural role
        doc_type = "concept"
        if "decisions" in parents_lower:
            doc_type = "decision"
        elif "projects" in parents_lower:
            doc_type = "project"
        elif "journal" in parents_lower or "daily" in parents_lower:
            doc_type = "journal"
        elif source_channel in ("webclip", "book"):
            doc_type = "source-summary"

        normalized_domains = self.normalize_categories(raw_categories, rel_parents)
        if explicit_domain:
            mapped_explicit = self.normalize_domain(explicit_domain)
            if mapped_explicit != "General Knowledge":
                normalized_domains = [mapped_explicit] + [
                    d for d in normalized_domains if d != mapped_explicit and d != "General Knowledge"
                ]
        primary_domain = normalized_domains[0]

        if domain_locked and primary_domain != "General Knowledge":
            return FacetClassification(
                domain=primary_domain,
                doc_type=doc_type,
                source_channel=source_channel,
                categories=normalized_domains,
            )

        if primary_domain == "General Knowledge" and content.strip():
            emb_domains, is_confident = self.infer_domains_from_embeddings(
                content=content,
                embedding_provider=embedding_provider,
                cluster_index=cluster_index,
                note_embedding=note_embedding,
                min_confidence=min_confidence,
                min_margin=min_margin,
            )
            if is_confident and emb_domains:
                primary_domain = emb_domains[0]
                normalized_domains = emb_domains
            elif llm is not None:
                llm_domain = self._classify_domain_with_llm(content, llm, candidate_domains=emb_domains or None)
                if llm_domain:
                    primary_domain = llm_domain
                    normalized_domains = [llm_domain]
                    for extra in emb_domains:
                        if extra != llm_domain and extra not in normalized_domains:
                            normalized_domains.append(extra)
                            break

            # Prefer even a low-margin semantic vector match over brittle keyword hits.
            if primary_domain == "General Knowledge" and emb_domains:
                primary_domain = emb_domains[0]
                normalized_domains = emb_domains

            if primary_domain == "General Knowledge":
                inferred = self.infer_domains_from_keywords(content)
                if inferred:
                    primary_domain = inferred[0]
                    normalized_domains = inferred

        return FacetClassification(
            domain=primary_domain,
            doc_type=doc_type,
            source_channel=source_channel,
            categories=normalized_domains,
        )

    def infer_domains_from_embeddings(
        self,
        content: str,
        embedding_provider: EmbeddingProvider | None = None,
        cluster_index: ClusterIndex | None = None,
        note_embedding: list[float] | None = None,
        top_k: int = 5,
        min_confidence: float = 0.62,
        min_margin: float = 0.05,
        secondary_threshold: float = 0.68,
    ) -> tuple[list[str], bool]:
        """Classify domains from vector neighborhood similarity and report confidence."""
        if cluster_index is None:
            return [], False
        if note_embedding is None:
            if embedding_provider is None or not content.strip():
                return [], False
            try:
                note_embedding = embedding_provider.embed(content[:2000])
            except Exception:
                return [], False

        try:
            proposals = cluster_index.propose_clusters(note_embedding, top_k=top_k)
        except Exception:
            return [], False

        domain_scores: dict[str, float] = {}
        for prop in proposals:
            mapped = self.normalize_domain(prop.cluster)
            if mapped == "General Knowledge":
                continue
            score = float(prop.score)
            if score > domain_scores.get(mapped, -1.0):
                domain_scores[mapped] = score

        if not domain_scores:
            return [], False

        ranked = sorted(domain_scores.items(), key=lambda x: x[1], reverse=True)
        top_domain, top_score = ranked[0]
        second_score = ranked[1][1] if len(ranked) > 1 else 0.0
        is_confident = top_score >= min_confidence and (
            len(ranked) == 1 or (top_score - second_score) >= min_margin
        )

        selected = [top_domain]
        if len(ranked) > 1 and ranked[1][1] >= secondary_threshold:
            selected.append(ranked[1][0])
        return selected, is_confident

    def infer_domains_from_keywords(
        self,
        content: str,
        max_domains: int = 2,
        min_secondary_hits: int = 2,
    ) -> list[str]:
        """Deterministic keyword-scoring fallback when LLM classification is unavailable."""
        text_lower = content[:4000].lower()
        scores: dict[str, int] = {}
        for domain, keywords in DOMAIN_KEYWORDS.items():
            hits = sum(1 for kw in keywords if re.search(rf"\b{re.escape(kw)}\b", text_lower))
            if hits > 0:
                scores[domain] = hits

        if not scores:
            return []
        ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
        selected = [ranked[0][0]]
        for domain, hits in ranked[1:max_domains]:
            if hits >= min_secondary_hits:
                selected.append(domain)
        return selected

    def _classify_domain_with_llm(
        self,
        content: str,
        llm: LLMProvider,
        candidate_domains: list[str] | None = None,
    ) -> str | None:
        hint = f" Top vector candidates: {candidate_domains}." if candidate_domains else ""
        system_instruction = (
            "Classify the note into exactly ONE primary domain from this closed list: "
            f"{list(CONTROLLED_DOMAINS)}.{hint} "
            'Return ONLY a JSON object: {"domain": "<exact_domain_name>"}.'
        )
        try:
            raw = llm.generate(prompt=content[:2000], system_instruction=system_instruction)
            cleaned = raw.replace("```json", "").replace("```", "").strip()
            data = json.loads(cleaned)
            candidate = str(data.get("domain", "")).strip()
            if candidate in CONTROLLED_DOMAINS:
                return candidate
        except Exception:
            pass
        return None

    @staticmethod
    def extract_projects_and_courses(
        rel_parents: list[str],
        existing_projects: list[str],
        existing_courses: list[str],
    ) -> tuple[list[str], list[str]]:
        projects = {
            str(p).replace("[[", "").replace("]]", "").strip()
            for p in existing_projects
            if str(p).strip()
            and str(p).replace("[[", "").replace("]]", "").strip().lower() not in NOISE_LABELS
        }
        courses = {
            str(c).replace("[[", "").replace("]]", "").strip()
            for c in existing_courses
            if str(c).strip()
            and str(c).replace("[[", "").replace("]]", "").strip().lower() not in NOISE_LABELS
        }

        for idx, p in enumerate(rel_parents):
            if p.lower() == "projects" and idx + 1 < len(rel_parents):
                cand = rel_parents[idx + 1]
                if cand.lower() not in NOISE_LABELS:
                    projects.add(cand)
            if p.lower() in ("unimib", "unibs") and idx + 1 < len(rel_parents):
                cand = rel_parents[idx + 1]
                if cand.lower() not in NOISE_LABELS:
                    courses.add(cand)

        return sorted(projects), sorted(courses)

    @staticmethod
    def resolve_hub_path(vault_dir: Path, domain: str) -> Path:
        clean = str(domain).replace("[[", "").replace("]]", "").strip()
        hub_dir = vault_dir / "Knowledge" / "Categories"
        hub_dir.mkdir(parents=True, exist_ok=True)
        return hub_dir / f"{clean}.md"
