import json
import os
from pathlib import Path
import anthropic
from src.utils.logger import get_logger

logger = get_logger(__name__)

PROMPTS_DIR = Path(__file__).parent.parent.parent / "prompts"


def _load_prompt(filename: str) -> str:
    return (PROMPTS_DIR / filename).read_text(encoding="utf-8")


def _build_articles_block(articles: list[dict]) -> str:
    lines = []
    for i, art in enumerate(articles, 1):
        lines.append(f"--- ARTICLE {i} ---")
        lines.append(f"Titre: {art.get('title', '')}")
        lines.append(f"Journal: {art.get('journal', '')}")
        lines.append(f"Auteurs: {', '.join(art.get('authors', []))}")
        lines.append(f"Date: {art.get('pub_date', '')}")
        lines.append(f"DOI: {art.get('doi', '')}")
        lines.append(f"URL: {art.get('url', '')}")
        lines.append(f"Types: {', '.join(art.get('pub_types', []))}")
        lines.append(f"is_open_access: {art.get('is_open_access', False)}")
        lines.append(f"fulltext_source: {art.get('fulltext_source', 'abstract_only')}")
        abstract = art.get("abstract", "")
        if abstract:
            lines.append(f"Abstract: {abstract[:1500]}")
        lines.append("")
    return "\n".join(lines)


def _repair_truncated_json(raw: str) -> list[dict]:
    """
    Tente de récupérer les objets JSON complets si la réponse est tronquée.
    Cherche le dernier '}' valide et ferme le tableau.
    """
    start = raw.find("[")
    if start == -1:
        return []
    # Chercher la dernière accolade fermante complète
    last_close = raw.rfind("}")
    if last_close == -1:
        return []
    candidate = raw[start:last_close + 1] + "]"
    try:
        result = json.loads(candidate)
        logger.warning(f"Partial JSON recovered: {len(result)} articles from truncated response")
        return result
    except json.JSONDecodeError:
        return []


def _analyse_batch(client, system_prompt: str, batch: list[dict]) -> list[dict]:
    articles_block = _build_articles_block(batch)
    user_message = (
        f"Voici {len(batch)} articles scientifiques à analyser.\n\n"
        f"{articles_block}\n\n"
        "Pour chaque article, produis une analyse au format JSON comme défini dans tes instructions. "
        "Réponds avec un tableau JSON uniquement, sans texte avant ou après. "
        "Classe chaque article comme 'majeur', 'secondaire', ou 'suggere' "
        "('suggere' si l'abstract est absent ou très court et que l'accès semble limité). "
        "Limite-toi aux articles fournis, n'en invente aucun."
    )

    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=8192,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}],
    )

    raw = response.content[0].text.strip()
    start = raw.find("[")
    end = raw.rfind("]") + 1

    if start == -1 or end == 0:
        logger.error("Claude response does not contain a JSON array — attempting repair")
        return _repair_truncated_json(raw)

    try:
        return json.loads(raw[start:end])
    except json.JSONDecodeError as e:
        logger.warning(f"JSON parse error: {e} — attempting partial recovery")
        return _repair_truncated_json(raw[start:])


def analyse_articles(articles: list[dict], batch_size: int = 5) -> list[dict]:
    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    system_prompt = _load_prompt("system_prompt.md")

    logger.info(f"Sending {len(articles)} articles to Claude in batches of {batch_size}")

    all_results: list[dict] = []
    batches = [articles[i:i + batch_size] for i in range(0, len(articles), batch_size)]

    for i, batch in enumerate(batches):
        logger.info(f"Processing batch {i + 1}/{len(batches)} ({len(batch)} articles)")
        try:
            results = _analyse_batch(client, system_prompt, batch)
            all_results.extend(results)
            logger.info(f"Batch {i + 1} OK — {len(results)} articles analysed")
        except json.JSONDecodeError as e:
            logger.error(f"JSON parse error on batch {i + 1}: {e}")
        except Exception as e:
            logger.error(f"Claude analysis error on batch {i + 1}: {e}")

    logger.info(f"Claude analysed {len(all_results)} articles total")
    return all_results


def generate_editorial_conclusion(analysed_articles: list[dict], week_label: str) -> str:
    """Génère uniquement le texte de conclusion éditoriale (HTML snippet)."""
    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    system_prompt = _load_prompt("system_prompt.md")

    majeurs = [a for a in analysed_articles if a.get("statut") == "majeur"][:5]
    themes = list({a.get("type_etude", "") for a in majeurs if a.get("type_etude")})

    titres = "\n".join(
        f"- {a.get('titre') or a.get('title', '')} ({a.get('niveau_preuve', '')})"
        for a in majeurs
    )

    prompt = (
        f"Semaine du {week_label}. Articles majeurs de la semaine :\n{titres}\n\n"
        "Rédige une conclusion éditoriale de la semaine en 4 à 6 phrases.\n"
        "Elle doit : synthétiser la tendance scientifique de la semaine, pointer 1 ou 2 implications "
        "cliniques ou pédagogiques clés, et terminer par une perspective ou une question ouverte.\n"
        "Réponds en HTML simple (balises <p> uniquement, pas de titre, pas de liste). "
        "Français exclusivement."
    )

    logger.info("Generating editorial conclusion")
    try:
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=1000,
            system=system_prompt,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.content[0].text
    except Exception as e:
        logger.error(f"Editorial conclusion error: {e}")
        return "<p>Synthèse éditoriale non disponible cette semaine.</p>"


def generate_newsletter(selected_articles: list[dict], month_label: str) -> str:
    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    newsletter_prompt = _load_prompt("newsletter.md")

    content = (
        f"{newsletter_prompt}\n\n"
        f"Mois : {month_label}\n\n"
        f"ARTICLES SÉLECTIONNÉS ({len(selected_articles)}) :\n"
        f"{json.dumps(selected_articles, ensure_ascii=False, indent=2)}\n\n"
        "Génère maintenant la newsletter HTML complète."
    )

    logger.info("Generating monthly newsletter with Claude")

    try:
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=8000,
            system=newsletter_prompt,
            messages=[{"role": "user", "content": content}],
        )
        return response.content[0].text
    except Exception as e:
        logger.error(f"Newsletter generation error: {e}")
        return ""
