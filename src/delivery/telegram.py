import os
import json
import requests
from src.utils.logger import get_logger

logger = get_logger(__name__)

TELEGRAM_API = "https://api.telegram.org/bot{token}/{method}"


def _api_url(method: str) -> str:
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    return TELEGRAM_API.format(token=token, method=method)


def send_message(text: str, chat_id: str | None = None, parse_mode: str = "Markdown") -> bool:
    cid = chat_id or os.environ["TELEGRAM_CHAT_ID"]
    payload = {"chat_id": cid, "text": text, "parse_mode": parse_mode}

    try:
        resp = requests.post(_api_url("sendMessage"), json=payload, timeout=15)
        resp.raise_for_status()
        logger.info(f"Telegram message sent to {cid}")
        return True
    except Exception as e:
        logger.error(f"Telegram send error: {e}")
        return False


def send_weekly_notification(article_count: int, week_label: str) -> bool:
    text = (
        f"*Veille scientifique CEESO — Semaine du {week_label}*\n\n"
        f"Le rapport hebdomadaire est disponible.\n"
        f"*{article_count} articles* analysés cette semaine.\n\n"
        f"Consultez votre email pour le rapport complet."
    )
    return send_message(text)


def send_newsletter_prompt(chat_id: str | None = None) -> bool:
    text = (
        "*Newsletter mensuelle CEESO*\n\n"
        "Quels articles veux-tu garder pour la newsletter ce mois-ci ?\n\n"
        "Réponds avec les numéros des articles (ex: 1, 3, 5) ou 'tous' pour tous les sélectionner.\n"
        "_(maximum 10 articles)_"
    )
    return send_message(text, chat_id)


def get_updates(offset: int = 0) -> list[dict]:
    params = {"timeout": 30, "offset": offset}

    try:
        resp = requests.get(_api_url("getUpdates"), params=params, timeout=40)
        resp.raise_for_status()
        return resp.json().get("result", [])
    except Exception as e:
        logger.error(f"Telegram getUpdates error: {e}")
        return []


def wait_for_reply(timeout_seconds: int = 3600) -> str | None:
    """
    Attend une réponse Telegram de l'utilisateur.
    Retourne le texte du premier message reçu dans le délai imparti.
    Utilisé pour le flow mensuel interactif.
    """
    import time

    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    offset = 0
    deadline = time.time() + timeout_seconds
    last_update_id = None

    # Récupérer l'offset actuel pour ignorer les anciens messages
    existing = get_updates(offset=0)
    if existing:
        last_update_id = existing[-1]["update_id"]
        offset = last_update_id + 1

    logger.info(f"Waiting for Telegram reply (timeout={timeout_seconds}s)")

    while time.time() < deadline:
        updates = get_updates(offset=offset)
        for update in updates:
            offset = update["update_id"] + 1
            msg = update.get("message", {})
            if str(msg.get("chat", {}).get("id", "")) == str(chat_id):
                text = msg.get("text", "")
                logger.info(f"Received Telegram reply: {text}")
                return text
        time.sleep(5)

    logger.warning("Telegram reply timeout")
    return None


def parse_article_selection(reply: str, total: int) -> list[int]:
    """
    Extrait les indices d'articles choisis par l'utilisateur (base 1).

    Retourne TOUS les indices valides, sans les tronquer : c'est à l'appelant
    d'appliquer une limite et d'en informer l'utilisateur. Une troncature
    silencieuse ici écartait des articles explicitement demandés.
    """
    reply = reply.strip().lower()

    if reply in ("tous", "all", "tout"):
        return list(range(1, total + 1))

    indices = []
    for part in reply.replace(",", " ").split():
        try:
            n = int(part)
            if 1 <= n <= total and n not in indices:
                indices.append(n)
        except ValueError:
            pass

    return indices
