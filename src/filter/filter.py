"""
Filtrage et scoring des articles.
Sélectionne exactement 9 articles en 3 catégories :
  - MAJEUR (3) : OA ou full text + journal tier élevé + preuve haute
  - SECONDAIRE (3) : abstract complet + pertinence confirmée
  - SUGGÉRÉ (3) : très pertinent mais inaccessible
"""
import json
from pathlib import Path
from src.utils.logger import get_logger

logger = get_logger(__name__)

WHITELIST_PATH = Path(__file__).parent.parent.parent / "config" / "journals_whitelist.json"

RELEVANCE_KEYWORDS = [
    "musculoskeletal", "low back pain", "neck pain", "shoulder pain",
    "manual therapy", "osteopath", "physiotherap", "manipulat",
    "mobilization", "biopsychosocial", "chronic pain", "spinal",
    "lumbar", "cervical", "thoracic", "myofascial", "trigger point",
    "exercise therapy", "rehabilitation", "fascia", "somatic dysfunction",
    "pain management", "musculo", "manual medicine",
]

EXCLUSION_KEYWORDS = [
    "animal model", "in vitro", "in vivo", "rat model", "mouse model",
    "dental", "ophthalmol", "cardiol", "oncol", "dermatol",
    "pediatr", "obstetric", "gynecol",
]


def _load_whitelist() -> dict:
    if WHITELIST_PATH.exists():
        try:
            data = json.loads(WHITELIST_PATH.read_text(encoding="utf-8"))
            return {k: v for k, v in data.items() if not k.startswith("_")}
        except Exception:
            pass
    return {}


_WHITELIST = _load_whitelist()


def _journal_props(journal: str) -> dict:
    journal_lower = journal.lower()
    for name, props in _WHITELIST.items():
        if name.lower() in journal_lower or journal_lower in name.lower():
            return props
    return {"tier": 0, "bonus": 0.0, "is_open_access": False}


def _abstract_quality(abstract: str) -> str:
    """Retourne 'full', 'partial', ou 'none'."""
    l = len((abstract or "").strip())
    if l > 800:
        return "full"
    elif l > 100:
        return "partial"
    return "none"


def _score_article(article: dict) -> float:
    score = 0.0
    abstract = article.get("abstract") or ""
    title = article.get("title") or ""
    text = (title + " " + abstract).lower()

    # Pertinence thématique
    hits = sum(1 for kw in RELEVANCE_KEYWORDS if kw.lower() in text)
    score += hits * 1.0

    # Exclusions
    for kw in EXCLUSION_KEYWORDS:
        if kw.lower() in text:
            score -= 4.0

    # Niveau de preuve
    pub_types = [pt.lower() for pt in (article.get("pub_types") or [])]
    if any("meta-analysis" in pt for pt in pub_types):
        score += 6.0
    elif any("systematic review" in pt for pt in pub_types):
        score += 5.0
    elif any("randomized controlled trial" in pt for pt in pub_types):
        score += 4.0
    elif any("review" in pt for pt in pub_types):
        score += 2.0

    # Journal tier
    props = _journal_props(article.get("journal", ""))
    score += props.get("bonus", 0.0)

    # Open Access (source API + journal whitelist)
    is_oa = article.get("is_open_access", False) or props.get("is_open_access", False)
    if is_oa:
        score += 5.0
        article["is_open_access"] = True

    # Qualité abstract / full text
    aq = _abstract_quality(abstract)
    ft_source = article.get("fulltext_source", "abstract_only")
    has_fulltext = ft_source in ("pmc", "europe_pmc_ft", "unpaywall")

    if has_fulltext:
        score += 4.0
    elif aq == "full":
        score += 3.0
    elif aq == "partial":
        score += 1.0
    elif aq == "none" and not is_oa:
        score -= 5.0

    # DOI
    if article.get("doi"):
        score += 0.5

    # Citations
    cited = article.get("cited_by", 0)
    if cited and isinstance(cited, (int, float)) and cited > 0:
        score += min(cited / 10, 3.0)

    # Mémoriser le score pour la classification
    article["_score"] = round(score, 2)
    article["_journal_tier"] = props.get("tier", 0)
    article["_abstract_quality"] = aq
    article["_has_fulltext"] = has_fulltext

    return score


def _deduplicate(articles: list[dict]) -> list[dict]:
    seen_dois: set[str] = set()
    seen_pmids: set[str] = set()
    unique: list[dict] = []
    for art in articles:
        doi = (art.get("doi") or "").lower().strip()
        pmid = (art.get("pmid") or "").strip()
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
    """
    Retourne jusqu'à max_results articles scorés et triés.
    La sélection finale 3+3+3 est faite dans generator.py après analyse Claude.
    """
    logger.info(f"Filtering {len(articles)} articles")
    deduped = _deduplicate(articles)
    deduped = [a for a in deduped if (a.get("title") or "").strip()]
    logger.info(f"After deduplication: {len(deduped)} articles")

    scored = [(art, _score_article(art)) for art in deduped]

    oa_count = sum(1 for art, _ in scored if art.get("is_open_access"))
    logger.info(f"Open Access: {oa_count} | Total scored: {len(scored)}")

    scored = [(art, s) for art, s in scored if s > 0]
    scored.sort(key=lambda x: x[1], reverse=True)

    top = [art for art, _ in scored[:max_results]]
    logger.info(f"Selected top {len(top)} articles for Claude analysis")
    return top
