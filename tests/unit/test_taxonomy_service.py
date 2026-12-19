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
