"""
Historique des articles déjà envoyés — évite les doublons inter-semaines.
Stocké dans cache/sent_dois.json, persisté via GitHub Actions cache.

Identifiants utilisés (par ordre de priorité) :
  1. DOI (canonique, insensible à la casse)
  2. PMID préfixé "pmid:<id>"
  3. Titre normalisé "title:<slug>" en dernier recours

Exception : les études ouvertes (living reviews, Cochrane updates)
peuvent légitimement réapparaître — on ne peut pas les détecter
automatiquement, donc elles sont simplement ré-incluses si leur DOI
n'est pas dans l'historique (ce qui est le cas si l'article a été mis à jour).
"""
import json
import re
from pathlib import Path
from src.utils.logger import get_logger

logger = get_logger(__name__)

HISTORY_PATH = Path("cache/sent_dois.json")


def _article_id(art: dict) -> str | None:
    """Retourne l'identifiant canonique d'un article."""
    doi = (art.get("doi") or "").lower().strip()
    if doi:
        return doi
    pmid = (art.get("pmid") or "").strip()
    if pmid:
        return f"pmid:{pmid}"
    titre = (art.get("titre") or art.get("title") or "").strip()
    if titre:
        slug = re.sub(r"[^a-z0-9]", "", titre.lower())[:60]
        return f"title:{slug}"
    return None


def load_sent_ids() -> set[str]:
    """Charge l'ensemble des identifiants d'articles déjà envoyés."""
    if not HISTORY_PATH.exists():
        logger.info("No article history found — starting fresh")
        return set()
    try:
        data = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
        ids = set(data)
        logger.info(f"Article history loaded: {len(ids)} sent articles")
        return ids
    except Exception as e:
        logger.warning(f"Could not load article history: {e}")
        return set()


def filter_unseen(articles: list[dict]) -> list[dict]:
    """Retourne uniquement les articles pas encore envoyés."""
    sent = load_sent_ids()
    if not sent:
        return articles

    unseen = []
    skipped = 0
    for art in articles:
        art_id = _article_id(art)
        if art_id and art_id in sent:
            skipped += 1
            logger.debug(f"Already sent, skipping: {art_id}")
        else:
            unseen.append(art)

    logger.info(f"History filter: {skipped} already-sent articles removed, {len(unseen)} remaining")
    return unseen


def mark_as_sent(articles: list[dict]) -> int:
    """
    Ajoute les identifiants des articles envoyés à l'historique persistant.
    Retourne le nombre de nouveaux identifiants ajoutés.
    """
    existing = load_sent_ids()
    before = len(existing)

    for art in articles:
        art_id = _article_id(art)
        if art_id:
            existing.add(art_id)

    added = len(existing) - before
    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    HISTORY_PATH.write_text(
        json.dumps(sorted(existing), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    logger.info(f"Article history updated: {len(existing)} total IDs ({added} new)")
    return added
