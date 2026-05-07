import json
from pathlib import Path
from src.utils.logger import get_logger

logger = get_logger(__name__)

WHITELIST_PATH = Path(__file__).parent.parent.parent / "config" / "journals_whitelist.json"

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
    "fascia",
    "somatic dysfunction",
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
    "pediatr",
    "obstetric",
    "gynecol",
]


def _load_whitelist() -> dict:
    if WHITELIST_PATH.exists():
        try:
            return json.loads(WHITELIST_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


_WHITELIST = _load_whitelist()


def _journal_bonus(journal: str) -> tuple[float, bool]:
    """Returns (bonus_score, is_open_access_override)."""
    journal_lower = journal.lower()
    for name, props in _WHITELIST.items():
        if name.lower() in journal_lower or journal_lower in name.lower():
            return props.get("bonus", 0.0), props.get("is_open_access", False)
    return 0.0, False


def _score_article(article: dict) -> float:
    score = 0.0
    abstract = article.get("abstract") or ""
    title = article.get("title") or ""
    text = (title + " " + abstract).lower()

    # --- Pertinence thématique ---
    relevance_hits = sum(1 for kw in RELEVANCE_KEYWORDS if kw.lower() in text)
    score += relevance_hits * 1.0

    # Pénalité hors domaine
    for kw in EXCLUSION_KEYWORDS:
        if kw.lower() in text:
            score -= 3.0

    # --- Niveau de preuve ---
    pub_types = [pt.lower() for pt in (article.get("pub_types") or [])]
    if any("meta-analysis" in pt for pt in pub_types):
        score += 5.0
    elif any("systematic review" in pt for pt in pub_types):
        score += 4.0
    elif any("randomized controlled trial" in pt for pt in pub_types):
        score += 3.0
    elif any("review" in pt for pt in pub_types):
        score += 2.0

    # --- Open Access ---
    is_oa = article.get("is_open_access", False)
    journal_bonus, journal_oa = _journal_bonus(article.get("journal", ""))
    if is_oa or journal_oa:
        score += 5.0

    # --- Qualité de l'abstract ---
    abstract_len = len(abstract.strip())
    if abstract_len > 200:
        score += 3.0
    elif abstract_len > 50:
        score += 1.0
    elif abstract_len == 0 and not is_oa and not journal_oa:
        score -= 5.0  # Sans abstract ET sans OA = pénalité forte

    # --- Journal whitelist ---
    score += journal_bonus

    # --- DOI disponible ---
    if article.get("doi"):
        score += 0.5

    # --- Citations ---
    cited = article.get("cited_by", 0)
    if cited and isinstance(cited, (int, float)) and cited > 0:
        score += min(cited / 10, 3.0)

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
    logger.info(f"Filtering {len(articles)} articles before deduplication")

    deduped = _deduplicate(articles)
    logger.info(f"After deduplication: {len(deduped)} articles")

    deduped = [a for a in deduped if (a.get("title") or "").strip()]

    scored = [(art, _score_article(art)) for art in deduped]

    oa_count = sum(1 for art, _ in scored if art.get("is_open_access"))
    logger.info(f"Open Access articles detected: {oa_count}/{len(scored)}")

    scored = [(art, score) for art, score in scored if score > 0]
    scored.sort(key=lambda x: x[1], reverse=True)

    top = [art for art, _ in scored[:max_results]]
    logger.info(f"Selected {len(top)} articles after scoring (max={max_results})")
    return top
