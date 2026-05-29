"""
Script de récupération du cache mensuel.
Lance une recherche sur 30 jours, analyse les articles, sauvegarde en cache.
NE PAS utiliser en routine — uniquement si le cache mensuel est vide accidentellement.
"""
import sys
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv(Path(__file__).parent.parent / ".env")

from src.search import pubmed, europe_pmc, crossref
from src.search.fulltext import enrich_with_fulltext
from src.filter.filter import filter_and_rank
from src.analysis.claude_analysis import analyse_articles
from src.utils.logger import get_logger
from scripts.save_monthly_cache import append_to_monthly_cache

logger = get_logger("repopulate")


def main():
    logger.info("=== Récupération du cache mensuel (fenêtre 30 jours) ===")

    raw = []
    raw += pubmed.search(days=30)
    raw += europe_pmc.search(days=30)
    raw += crossref.search(days=30)
    logger.info(f"Total brut 30j : {len(raw)} articles")

    filtered = filter_and_rank(raw, max_results=30)
    logger.info(f"Après filtrage : {len(filtered)} articles")

    filtered = enrich_with_fulltext(filtered)

    analysed = analyse_articles(filtered)
    logger.info(f"Articles analysés par Claude : {len(analysed)}")

    append_to_monthly_cache(analysed)
    logger.info(f"Cache mensuel mis à jour — prêt pour la newsletter")


if __name__ == "__main__":
    main()
