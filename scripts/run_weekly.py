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
from src.utils.article_history import filter_unseen, mark_as_sent
from scripts.save_monthly_cache import append_to_monthly_cache

logger = get_logger("weekly")

# Nombre minimum d'articles à atteindre avant de passer à Claude
MIN_ARTICLES = 9


def _search_all(days: int) -> list[dict]:
    """Lance les 3 sources sur une fenêtre donnée et retourne les articles bruts."""
    raw = []
    raw += pubmed.search(days=days)
    raw += europe_pmc.search(days=days)
    raw += crossref.search(days=days)
    return raw


def main():
    logger.info("=== Démarrage de la veille hebdomadaire ===")

    # ── 1. Recherche (fenêtre 7 jours) ────────────────────────────────────────
    logger.info("Étape 1/5 : Recherche des articles (7 jours)")
    raw_articles = _search_all(days=7)
    logger.info(f"Total brut 7j : {len(raw_articles)} articles")

    if not raw_articles:
        logger.warning("Aucun article trouvé. Arrêt.")
        return

    # ── 2. Filtrage + exclusion historique ────────────────────────────────────
    logger.info("Étape 2/5 : Filtrage, ranking et exclusion historique")
    filtered = filter_and_rank(raw_articles, max_results=30)
    filtered = filter_unseen(filtered)

    # Si pas assez d'articles nouveaux, étendre à 14 jours
    if len(filtered) < MIN_ARTICLES:
        logger.warning(
            f"Seulement {len(filtered)} articles nouveaux après 7j — extension à 14 jours"
        )
        raw_extended = _search_all(days=14)
        # Ne garder que ceux pas déjà dans raw_articles (éviter doublons avant filtre)
        known_dois = {(a.get("doi") or "").lower() for a in raw_articles}
        known_pmids = {(a.get("pmid") or "") for a in raw_articles}
        extra = [
            a for a in raw_extended
            if (a.get("doi") or "").lower() not in known_dois
            and (a.get("pmid") or "") not in known_pmids
        ]
        raw_all = raw_articles + extra
        logger.info(f"Pool étendu : {len(raw_all)} articles bruts")
        filtered = filter_and_rank(raw_all, max_results=30)
        filtered = filter_unseen(filtered)
        logger.info(f"Articles nouveaux après extension 14j : {len(filtered)}")

    if not filtered:
        logger.warning("Aucun article pertinent après filtrage. Arrêt.")
        return

    # ── 2b. Enrichissement texte complet ──────────────────────────────────────
    logger.info("Étape 2b : Enrichissement avec le texte complet")
    filtered = enrich_with_fulltext(filtered)
    logger.info(f"Articles retenus pour analyse Claude : {len(filtered)}")

    # ── 3. Analyse Claude ─────────────────────────────────────────────────────
    logger.info("Étape 3/5 : Analyse des articles par Claude")
    analysed = analyse_articles(filtered)
    logger.info(f"Articles analysés par Claude : {len(analysed)}")

    if not analysed:
        logger.error("Échec de l'analyse Claude. Arrêt.")
        return

    # Vérification du minimum 3+3+3 (warning, pas d'arrêt)
    majeurs_count = sum(1 for a in analysed if a.get("statut") == "majeur")
    secondaires_count = sum(1 for a in analysed if a.get("statut") == "secondaire")
    suggeres_count = sum(1 for a in analysed if a.get("statut") in ("suggere", "premium_inaccessible"))
    logger.info(
        f"Classification Claude : {majeurs_count} majeurs, "
        f"{secondaires_count} secondaires, {suggeres_count} suggérés"
    )
    if majeurs_count + secondaires_count + suggeres_count < MIN_ARTICLES:
        logger.warning(
            f"Rapport partiel : {majeurs_count + secondaires_count + suggeres_count} articles "
            f"au lieu de {MIN_ARTICLES} minimum"
        )

    # ── 4. Génération du rapport HTML ─────────────────────────────────────────
    logger.info("Étape 4/5 : Génération du rapport hebdomadaire")
    week_label = datetime.now().strftime("%-d %B %Y")

    conclusion = generate_editorial_conclusion(analysed, week_label)
    html_report = build_report(analysed, week_label, conclusion)

    if not html_report:
        logger.error("Échec de la génération du rapport. Arrêt.")
        return

    # ── 5. Envoi ──────────────────────────────────────────────────────────────
    logger.info("Étape 5/5 : Envoi du rapport")
    subject = f"Veille scientifique CEESO — Semaine du {week_label}"
    email_ok = send_email(subject=subject, html_body=html_report)

    article_count = len([a for a in analysed if a.get("statut") != "suggere"])
    telegram_ok = send_weekly_notification(article_count, week_label)

    if email_ok:
        logger.info("Email envoyé avec succès")
        # Marquer comme envoyés SEULEMENT si l'email a réussi
        sent_count = mark_as_sent(analysed)
        logger.info(f"{sent_count} articles ajoutés à l'historique")
    else:
        logger.error("Échec de l'envoi de l'email — historique non mis à jour")

    if telegram_ok:
        logger.info("Notification Telegram envoyée")
    else:
        logger.error("Échec de la notification Telegram")

    # Mise à jour du cache mensuel (newsletter)
    append_to_monthly_cache(analysed)
    logger.info("Cache mensuel mis à jour")

    logger.info("=== Veille hebdomadaire terminée ===")


if __name__ == "__main__":
    main()
