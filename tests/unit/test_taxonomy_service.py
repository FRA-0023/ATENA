"""Unit tests for Controlled Facet TaxonomyService."""

from atena.services.taxonomy_service import CONTROLLED_DOMAINS, TaxonomyService


def test_normalize_merges_duplicates_and_fixes_typos() -> None:
    svc = TaxonomyService()
    assert svc.normalize_domain("Casual Networks") == "Data Science & Analytics"
    assert svc.normalize_domain("Business Strategy") == "Business & Strategy"
    assert svc.normalize_domain("Career Development") == "Cognitive Sciences & Growth"
    assert svc.normalize_domain("Machine Learning") == "Artificial Intelligence & ML"


def test_infer_facets_separates_domain_type_and_source() -> None:
    svc = TaxonomyService()
    facets = svc.infer_facets(
        content="Gradient boosting and neural networks for tabular prediction.",
        raw_categories=["WebClips"],
        rel_parents=["Knowledge", "WebClips"],
    )
    assert facets.source_channel == "webclip"
    assert facets.doc_type == "source-summary"
    assert facets.domain in CONTROLLED_DOMAINS
    assert facets.domain == "Artificial Intelligence & ML"


def test_normalize_categories_excludes_general_knowledge_when_specific_domain_exists() -> None:
    svc = TaxonomyService()
    cats = svc.normalize_categories(
        ["[[Software & Agents]]", "[[Documenti]]", "[[Reading List]]"],
        ["Knowledge", "Documenti"],
    )
    assert cats == ["Software & Agents"]
    assert svc.normalize_domain("Econometrics") == "Data Science & Analytics"
    projs, courses = svc.extract_projects_and_courses(
        ["Knowledge", "Projects", "ATENA"],
        ["[[ATENA]]", "[[Documenti]]"],
        ["[[Documenti]]", "[[Econometrics]]"],
    )
    assert projs == ["ATENA"]
    assert courses == ["Econometrics"]


def test_normalize_categories_preserves_priority_order_and_explicit_domain() -> None:
    svc = TaxonomyService()
    cats = svc.normalize_categories(
        ["[[Marketing & Sales]]", "[[Cognitive Sciences & Growth]]"],
        [],
    )
    assert cats == ["Marketing & Sales", "Cognitive Sciences & Growth"]

    facets = svc.infer_facets(
        content="Strategia competitiva e posizionamento sul mercato.",
        raw_categories=["[[Cognitive Sciences & Growth]]", "[[Marketing & Sales]]"],
        rel_parents=["Knowledge", "Reading List"],
        explicit_domain="Business & Strategy",
    )
    assert facets.domain == "Business & Strategy"
    assert facets.categories[0] == "Business & Strategy"


def test_infer_facets_supports_italian_keywords() -> None:
    svc = TaxonomyService()
    facets = svc.infer_facets(
        content="Analisi di strategia, posizionamento sul mercato e vantaggio competitivo sui competitor.",
        raw_categories=[],
        rel_parents=["Knowledge", "Reading List"],
    )
    assert facets.domain == "Business & Strategy"


def test_infer_facets_level1_embeddings_skips_llm_when_confident() -> None:
    from unittest.mock import MagicMock

    from atena.domain.entities import ClusterProposal

    svc = TaxonomyService()
    emb = MagicMock()
    emb.embed.return_value = [0.1, 0.2, 0.3]
    idx = MagicMock()
    idx.propose_clusters.return_value = [
        ClusterProposal(cluster="Artificial Intelligence & ML", score=0.84),
        ClusterProposal(cluster="Cognitive Sciences & Growth", score=0.52),
    ]
    llm = MagicMock()

    facets = svc.infer_facets(
        content="This paper focuses on representation learning for text summarization.",
        raw_categories=[],
        rel_parents=[],
        llm=llm,
        embedding_provider=emb,
        cluster_index=idx,
    )
    assert facets.domain == "Artificial Intelligence & ML"
    assert facets.categories == ["Artificial Intelligence & ML"]
    llm.generate.assert_not_called()


def test_infer_facets_level2_llm_tiebreaks_ambiguous_embeddings() -> None:
    from unittest.mock import MagicMock

    from atena.domain.entities import ClusterProposal

    svc = TaxonomyService()
    emb = MagicMock()
    emb.embed.return_value = [0.1, 0.2, 0.3]
    idx = MagicMock()
    idx.propose_clusters.return_value = [
        ClusterProposal(cluster="Data Science & Analytics", score=0.66),
        ClusterProposal(cluster="Artificial Intelligence & ML", score=0.64),
    ]
    llm = MagicMock()
    llm.generate.return_value = '{"domain": "Artificial Intelligence & ML"}'

    facets = svc.infer_facets(
        content="Hybrid retrieval with dense embeddings and neural rerankers.",
        raw_categories=[],
        rel_parents=[],
        llm=llm,
        embedding_provider=emb,
        cluster_index=idx,
    )
    assert facets.domain == "Artificial Intelligence & ML"
    assert "Data Science & Analytics" in facets.categories
    llm.generate.assert_called_once()


def test_infer_facets_respects_domain_locked_metadata() -> None:
    from unittest.mock import MagicMock

    svc = TaxonomyService()
    emb = MagicMock()
    idx = MagicMock()
    llm = MagicMock()

    facets = svc.infer_facets(
        content="Focus on discipline and learning in neural networks.",
        raw_categories=["[[Artificial Intelligence & ML]]", "[[Data Science & Analytics]]"],
        rel_parents=[],
        explicit_domain="Artificial Intelligence & ML",
        embedding_provider=emb,
        cluster_index=idx,
        llm=llm,
        domain_locked=True,
    )
    assert facets.domain == "Artificial Intelligence & ML"
    assert facets.categories == ["Artificial Intelligence & ML", "Data Science & Analytics"]
    emb.embed.assert_not_called()
    idx.propose_clusters.assert_not_called()
    llm.generate.assert_not_called()


def test_keyword_matching_uses_word_boundaries_and_secondary_threshold() -> None:
    svc = TaxonomyService()
    inferred = svc.infer_domains_from_keywords(
        "Strategia per convincere il cliente a raggiungere la vendita con una offerta chiara e una singola api."
    )
    assert inferred == ["Marketing & Sales"]
    assert "Software & Agents" not in inferred


def test_synonym_map_covers_unibs_course_folders_without_technology_spillover() -> None:
    svc = TaxonomyService()
    assert svc.normalize_domain("Diritto Pubblico e dell’informatica") == "Law & Society"
    assert svc.normalize_domain("Gestione Aziendale") == "Business & Strategy"
    assert svc.normalize_domain("Data Visualization") == "Data Science & Analytics"
    assert svc.normalize_domain("Text Mining and Search") == "Artificial Intelligence & ML"
    assert svc.normalize_domain("Technology") == "General Knowledge"
