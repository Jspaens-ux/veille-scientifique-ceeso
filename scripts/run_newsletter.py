"""
Script principal — newsletter mensuelle.
Exécuté le dernier vendredi du mois via GitHub Actions.
Flow :
  1. Charger les articles analysés du mois (depuis le cache JSON)
  2. Envoyer un message Telegram avec la liste des articles
  3. Attendre la sélection de l'utilisateur (max 24h)
  4. Générer la newsletter HTML
  5. Envoyer par email
"""
import sys
import json
import os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv(Path(__file__).parent.parent / ".env")

from src.report.newsletter_generator import generate_newsletter, get_french_month_label
from src.delivery.gmail import send_email, nom_fichier_newsletter
from src.utils.historique import filtrer_nouveaux, enregistrer
from src.delivery.telegram import (
    send_message,
    send_newsletter_prompt,
    wait_for_reply,
    parse_article_selection,
)
from src.utils.logger import get_logger

logger = get_logger("newsletter")

CACHE_PATH = Path("cache/monthly_articles.json")

# Nombre maximal de fiches rendues dans la newsletter : 7 articles détaillés
# plus 3 en bref, conformément au gabarit de rédaction.
MAX_ARTICLES = 10


def load_monthly_articles() -> list[dict]:
    """
    Articles du mois, reconstitués à la volée si le cache a disparu.

    Le cache vit dans le cache GitHub Actions, que GitHub supprime après sept
    jours sans usage et qu'un changement de visibilité du dépôt efface. À une
    cadence mensuelle, il manque donc souvent — et la newsletter échouait en
    demandant de lancer un autre workflow à la main.
    """
    if CACHE_PATH.exists():
        data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        if data:
            logger.info(f"Chargé {len(data)} articles depuis le cache mensuel")
            return data
        logger.warning("Cache mensuel présent mais vide.")
    else:
        logger.warning(f"Cache introuvable : {CACHE_PATH}")

    logger.info("Reconstitution du cache mensuel (fenêtre 30 jours)…")
    send_message(
        "🔄 Cache mensuel absent — reconstitution en cours.\n"
        "La recherche prend quelques minutes, la sélection suivra."
    )
    try:
        from scripts.repopulate_cache import main as repopuler
        repopuler()
    except Exception as e:
        logger.error(f"Échec de la reconstitution du cache : {e}")
        return []

    if not CACHE_PATH.exists():
        logger.error("Reconstitution terminée mais le cache reste absent.")
        return []
    data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    logger.info(f"Cache reconstitué : {len(data)} articles")
    return data


def build_article_list_message(articles: list[dict]) -> str:
    lines = ["*Articles disponibles ce mois-ci :*\n"]
    for i, art in enumerate(articles[:20], 1):
        titre = art.get("titre", art.get("title", "Sans titre"))[:80]
        statut = art.get("statut", "")
        emoji = "🔵" if statut == "majeur" else "⚪️"
        lines.append(f"{emoji} *{i}.* {titre}")
    lines.append("\nRéponds avec les numéros (ex: 1, 3, 5) ou *tous*")
    return "\n".join(lines)


def main():
    logger.info("=== Démarrage de la newsletter mensuelle ===")

    # 1. Charger les articles du mois
    articles = load_monthly_articles()
    if not articles:
        logger.error("Aucun article disponible pour la newsletter. Arrêt.")
        send_message(
            "❌ *Newsletter CEESO — Erreur*\n\n"
            "Aucun article disponible, et la reconstitution automatique du "
            "cache a échoué.\n\n"
            "👉 Vérifie les secrets `ANTHROPIC_API_KEY`, `NCBI_API_KEY` et "
            "`CROSSREF_EMAIL`, puis consulte les logs du run."
        )
        return

    # 1 bis. Écarter ce qui est déjà paru. Le cache n'étant vidé qu'après un
    # envoi réussi, un échec d'envoi faisait reproposer les mêmes articles.
    articles, deja_vus = filtrer_nouveaux(articles)
    if deja_vus:
        send_message(
            f"ℹ️ {len(deja_vus)} article(s) déjà parus dans un numéro précédent "
            f"ont été écartés. {len(articles)} restent disponibles."
        )
    if not articles:
        logger.error("Tous les articles du cache ont déjà été publiés.")
        send_message(
            "❌ *Newsletter CEESO — Erreur*\n\n"
            "Tous les articles du cache ont déjà paru dans un numéro précédent.\n\n"
            "👉 Lance le workflow *'Repopuler Cache Mensuel'* pour en collecter de nouveaux."
        )
        return

    # 2. Envoyer la liste sur Telegram
    logger.info("Étape 1/4 : Envoi de la liste Telegram")
    list_msg = build_article_list_message(articles)
    send_message(list_msg)
    send_newsletter_prompt()

    # 3. Attendre la réponse (5h max — aligné sur le timeout GitHub Actions de 330 min)
    logger.info("Étape 2/4 : Attente de la sélection utilisateur (max 5h)")
    send_message(
        "⏳ Tu as *5 heures* pour répondre à ce message.\n"
        "Réponds directement ici avec les numéros des articles (ex: `1, 3, 5`) ou *tous*.\n"
        "Sans réponse avant 13h30, les 10 meilleurs articles seront sélectionnés automatiquement."
    )

    # Rappel à 2h30 si pas encore de réponse
    import threading
    def send_reminder():
        import time
        time.sleep(9000)  # 2h30
        send_message(
            "⏰ *Rappel newsletter CEESO*\n\n"
            "Tu as encore *2h30* pour sélectionner les articles du mois.\n"
            "Réponds avec les numéros (ex: `1, 3, 5`) ou *tous*."
        )
    reminder_thread = threading.Thread(target=send_reminder, daemon=True)
    reminder_thread.start()

    reply = wait_for_reply(timeout_seconds=18000)

    if reply:
        indices = parse_article_selection(reply, len(articles))
        # La newsletter rend au maximum MAX_ARTICLES fiches. Au-delà, on
        # prévient explicitement plutôt que d'écarter en silence des articles
        # que l'utilisateur a nommément demandés.
        if len(indices) > MAX_ARTICLES:
            ecartes = indices[MAX_ARTICLES:]
            indices = indices[:MAX_ARTICLES]
            logger.warning(f"Sélection tronquée à {MAX_ARTICLES} — écartés : {ecartes}")
            send_message(
                f"⚠️ Tu as sélectionné {len(ecartes) + MAX_ARTICLES} articles, "
                f"or la newsletter en accueille *{MAX_ARTICLES}* au maximum.\n"
                f"Les numéros *{', '.join(str(n) for n in ecartes)}* n'ont pas été retenus."
            )
        selected = [articles[i - 1] for i in indices if 0 < i <= len(articles)]
        logger.info(f"Utilisateur a sélectionné {len(selected)} articles : {indices}")
    else:
        # Timeout — on prend automatiquement les 10 meilleurs
        logger.warning("Timeout Telegram — sélection automatique des 10 premiers articles")
        selected = articles[:MAX_ARTICLES]
        send_message(
            f"⏰ Pas de réponse reçue. La newsletter sera générée automatiquement "
            f"avec les {MAX_ARTICLES} premiers articles."
        )

    if not selected:
        logger.error("Aucun article sélectionné. Arrêt.")
        return

    # 4. Générer la newsletter
    logger.info("Étape 3/4 : Génération de la newsletter")
    month_label = get_french_month_label()
    html_newsletter = generate_newsletter(selected, month_label)

    if not html_newsletter:
        logger.error("Échec de la génération de la newsletter. Arrêt.")
        return

    # 5. Envoyer par email
    logger.info("Étape 4/4 : Envoi de la newsletter par email")
    subject = f"Newsletter scientifique CEESO — {month_label}"
    email_ok = send_email(
        subject=subject,
        html_body=html_newsletter,
        # Le numéro est aussi joint en fichier téléchargeable, pour archivage
        # et pour pallier la troncature des messages longs par Gmail.
        attachment_name=nom_fichier_newsletter(month_label),
    )

    if email_ok:
        logger.info("Newsletter envoyée avec succès")
        send_message(f"✅ Newsletter *{month_label}* envoyée par email.")
        # Historique enregistré seulement maintenant : un numéro qui n'est
        # jamais parti ne doit pas condamner ses articles.
        enregistrer(selected, month_label)
        # Réinitialiser le cache UNIQUEMENT après envoi réussi
        from scripts.save_monthly_cache import reset_monthly_cache
        reset_monthly_cache()
        logger.info("Cache mensuel réinitialisé pour le mois prochain")
    else:
        logger.error("Échec de l'envoi de la newsletter — cache mensuel conservé pour retry")
        from src.delivery.gmail import derniere_erreur_est_token_expire
        if derniere_erreur_est_token_expire():
            send_message(
                "❌ *Newsletter générée mais NON envoyée*\n"
                "Le token Gmail a expiré (`invalid_grant`).\n\n"
                "👉 En local : `rm config/gmail_token.json` puis "
                "`python3 scripts/setup_gmail.py`, et recopier le contenu du "
                "fichier dans le secret GitHub `GMAIL_TOKEN_JSON`.\n\n"
                "Le cache est conservé : relance ensuite le workflow, la "
                "sélection sera à refaire mais les articles sont gardés."
            )
        else:
            send_message(
                "❌ Erreur lors de l'envoi de la newsletter. Le cache est "
                "conservé — relance le workflow pour réessayer."
            )

    logger.info("=== Newsletter mensuelle terminée ===")


if __name__ == "__main__":
    main()
