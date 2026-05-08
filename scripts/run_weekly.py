"""
Script principal — rapport hebdomadaire.
Exécuté chaque vendredi à 8h via GitHub Actions.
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
from src.analysis.claude_analysis import analyse_articles, generate_editorial_conclusion
from src.report.generator import build_report
from src.delivery.gmail import send_email
from src.delivery.telegram import send_weekly_notification
from src.utils.logger import get_logger
from scripts.save_monthly_cache import append_to_monthly_cache

logger = get_logger("weekly")


def main():
    logger.info("=== Démarrage de la veille hebdomadaire ===")

    # 1. Recherche
    logger.info("Étape 1/5 : Recherche des articles")
    raw_articles = []
    raw_articles += pubmed.search(days=7)
    raw_articles += europe_pmc.search(days=7)
    raw_articles += crossref.search(days=7)
    logger.info(f"Total brut : {len(raw_articles)} articles")

    if not raw_articles:
        logger.warning("Aucun article trouvé. Arrêt.")
        return

    # 2. Filtrage et ranking
    logger.info("Étape 2/5 : Filtrage et classement")
    filtered = filter_and_rank(raw_articles, max_results=25)

    # 2b. Enrichissement texte complet
    logger.info("Étape 2b : Enrichissement avec le texte complet")
    filtered = enrich_with_fulltext(filtered)
    logger.info(f"Articles retenus après filtrage : {len(filtered)}")

    if not filtered:
        logger.warning("Aucun article pertinent après filtrage. Arrêt.")
        return

    # 3. Analyse Claude
    logger.info("Étape 3/5 : Analyse des articles par Claude")
    analysed = analyse_articles(filtered)
    logger.info(f"Articles analysés par Claude : {len(analysed)}")

    if not analysed:
        logger.error("Échec de l'analyse Claude. Arrêt.")
        return

    # 4. Génération du rapport HTML (template fixe + conclusion Claude)
    logger.info("Étape 4/5 : Génération du rapport hebdomadaire")
    week_label = datetime.now().strftime("%-d %B %Y")

    conclusion = generate_editorial_conclusion(analysed, week_label)
    html_report = build_report(analysed, week_label, conclusion)

    if not html_report:
        logger.error("Échec de la génération du rapport. Arrêt.")
        return

    # 5. Envoi
    logger.info("Étape 5/5 : Envoi du rapport")
    subject = f"Veille scientifique CEESO — Semaine du {week_label}"
    email_ok = send_email(subject=subject, html_body=html_report)

    article_count = len([a for a in analysed if a.get("statut") != "premium_inaccessible"])
    telegram_ok = send_weekly_notification(article_count, week_label)

    if email_ok:
        logger.info("Email envoyé avec succès")
    else:
        logger.error("Échec de l'envoi de l'email")

    if telegram_ok:
        logger.info("Notification Telegram envoyée")
    else:
        logger.error("Échec de la notification Telegram")

    # Mise à jour du cache mensuel
    append_to_monthly_cache(analysed)
    logger.info("Cache mensuel mis à jour")

    logger.info("=== Veille hebdomadaire terminée ===")


if __name__ == "__main__":
    main()
