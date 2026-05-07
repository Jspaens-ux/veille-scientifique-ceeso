from src.utils.logger import get_logger

logger = get_logger(__name__)

HIGH_EVIDENCE_TYPES = {
    "meta-analysis",
    "systematic review",
    "randomized controlled trial",
    "review",
    "journal-article",
}

RELEVANCE_KEYWORDS = [
    "musculoskeletal",
    "low back pain",
    "neck pain",
    "shoulder pain",
    "manual therapy",
    "osteopath",
    "physiotherap",
    "manipulat",
    "mobilization",
    "biopsychosocial",
    "chronic pain",
    "spinal",
    "lumbar",
    "cervical",
    "thoracic",
    "myofascial",
    "trigger point",
    "exercise therapy",
    "rehabilitation",
]

EXCLUSION_KEYWORDS = [
    "animal model",
    "in vitro",
    "in vivo",
    "rat model",
    "mouse model",
    "dental",
    "ophthalmol",
    "cardiol",
    "oncol",
    "dermatol",
]


def _score_article(article: dict) -> float:
    score = 0.0
    text = (
        (article.get("title") or "")
        + " "
        + (article.get("abstract") or "")
    ).lower()

    # Pertinence thématique
    for kw in RELEVANCE_KEYWORDS:
        if kw.lower() in text:
            score += 1.0

    # Pénalité hors domaine
    for kw in EXCLUSION_KEYWORDS:
        if kw.lower() in text:
            score -= 3.0

    # Bonus niveau de preuve
    pub_types_raw = article.get("pub_types", [])
    pub_types = [pt.lower() for pt in pub_types_raw]
    if any("meta-analysis" in pt for pt in pub_types):
        score += 5.0
    elif any("systematic review" in pt for pt in pub_types):
        score += 4.0
    elif any("randomized controlled trial" in pt for pt in pub_types):
        score += 3.0
    elif any("review" in pt for pt in pub_types):
        score += 2.0

    # Bonus abstract disponible
    if article.get("abstract"):
        score += 1.0

    # Bonus DOI disponible
    if article.get("doi"):
        score += 0.5

    # Bonus citations (Europe PMC / CrossRef)
    cited = article.get("cited_by", 0)
    if cited and isinstance(cited, int) and cited > 0:
        score += min(cited / 10, 3.0)

    return score


def _deduplicate(articles: list[dict]) -> list[dict]:
    seen_dois: set[str] = set()
    seen_pmids: set[str] = set()
    unique: list[dict] = []

    for art in articles:
        doi = art.get("doi", "").lower().strip()
        pmid = art.get("pmid", "").strip()

        if doi and doi in seen_dois:
            continue
        if pmid and pmid in seen_pmids:
            continue

        if doi:
            seen_dois.add(doi)
        if pmid:
            seen_pmids.add(pmid)

        unique.append(art)

    return unique


def filter_and_rank(articles: list[dict], max_results: int = 25) -> list[dict]:
    logger.info(f"Filtering {len(articles)} articles before deduplication")

    deduped = _deduplicate(articles)
    logger.info(f"After deduplication: {len(deduped)} articles")

    # Exclure les articles sans titre
    deduped = [a for a in deduped if a.get("title", "").strip()]

    scored = [(art, _score_article(art)) for art in deduped]
    scored = [(art, score) for art, score in scored if score > 0]
    scored.sort(key=lambda x: x[1], reverse=True)

    top = [art for art, _ in scored[:max_results]]
    logger.info(f"Selected {len(top)} articles after scoring (max={max_results})")
    return top
