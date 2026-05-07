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
        abstract = art.get("abstract", "")
        if abstract:
            lines.append(f"Abstract: {abstract[:1500]}")
        lines.append("")
    return "\n".join(lines)


def _analyse_batch(client, system_prompt: str, batch: list[dict]) -> list[dict]:
    articles_block = _build_articles_block(batch)
    user_message = (
        f"Voici {len(batch)} articles scientifiques à analyser.\n\n"
        f"{articles_block}\n\n"
        "Pour chaque article, produis une analyse au format JSON comme défini dans tes instructions. "
        "Réponds avec un tableau JSON uniquement, sans texte avant ou après. "
        "Classe chaque article comme 'majeur', 'secondaire', ou 'premium_inaccessible' "
        "(premium_inaccessible si l'abstract est absent et que l'accès semble limité). "
        "Limite-toi aux articles fournis, n'en invente aucun."
    )

    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=8000,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}],
    )

    raw = response.content[0].text.strip()
    start = raw.find("[")
    end = raw.rfind("]") + 1
    if start == -1 or end == 0:
        logger.error("Claude response does not contain a JSON array")
        return []

    return json.loads(raw[start:end])


def analyse_articles(articles: list[dict], batch_size: int = 10) -> list[dict]:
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


def _generate_section(client, system_prompt: str, prompt: str) -> str:
    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=16000,
        system=system_prompt,
        messages=[{"role": "user", "content": prompt}],
    )
    return response.content[0].text


def generate_weekly_report(analysed_articles: list[dict], week_label: str) -> str:
    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    system_prompt = _load_prompt("system_prompt.md")
    report_prompt = _load_prompt("weekly_report.md")

    majeurs = [a for a in analysed_articles if a.get("statut") == "majeur"][:5]
    secondaires = [a for a in analysed_articles if a.get("statut") == "secondaire"][:10]
    premium = [a for a in analysed_articles if a.get("statut") == "premium_inaccessible"][:3]

    logger.info(f"Generating report: {len(majeurs)} majeurs, {len(secondaires)} secondaires, {len(premium)} premium")

    try:
        # Section 1 : en-tête + articles majeurs
        prompt_majeurs = (
            f"{report_prompt}\n\n"
            f"Semaine du {week_label}\n"
            f"Statistiques : {len(majeurs)} majeurs · {len(secondaires)} secondaires · {len(premium)} premium\n\n"
            f"ARTICLES MAJEURS ({len(majeurs)}) :\n{json.dumps(majeurs, ensure_ascii=False, indent=2)}\n\n"
            "Génère l'en-tête HTML du rapport (balises <html>, <head>, styles CSS intégrés) "
            "et la section complète des articles majeurs. "
            "Termine par une balise <!-- SUITE --> sans fermer le HTML."
        )
        logger.info("Generating section 1/3 (header + majeurs)")
        part1 = _generate_section(client, system_prompt, prompt_majeurs)

        # Section 2 : articles secondaires
        prompt_secondaires = (
            f"Semaine du {week_label} — Suite du rapport hebdomadaire\n\n"
            f"ARTICLES SECONDAIRES ({len(secondaires)}) :\n{json.dumps(secondaires, ensure_ascii=False, indent=2)}\n\n"
            "Génère uniquement la section HTML des articles secondaires (pas d'en-tête, pas de fermeture). "
            "Termine par une balise <!-- SUITE -->."
        )
        logger.info("Generating section 2/3 (secondaires)")
        part2 = _generate_section(client, system_prompt, prompt_secondaires)

        # Section 3 : premium + conclusion
        prompt_conclusion = (
            f"Semaine du {week_label} — Fin du rapport hebdomadaire\n\n"
            f"ARTICLES PREMIUM INACCESSIBLES ({len(premium)}) :\n{json.dumps(premium, ensure_ascii=False, indent=2)}\n\n"
            "Génère la section 'À Surveiller (accès limité)', la conclusion éditoriale de la semaine, "
            "et ferme proprement le HTML (</body></html>)."
        )
        logger.info("Generating section 3/3 (premium + conclusion)")
        part3 = _generate_section(client, system_prompt, prompt_conclusion)

        # Assembler en nettoyant les marqueurs intermédiaires
        full_report = (
            part1.replace("<!-- SUITE -->", "")
            + "\n"
            + part2.replace("<!-- SUITE -->", "")
            + "\n"
            + part3
        )
        logger.info("Weekly HTML report generated successfully")
        return full_report

    except Exception as e:
        logger.error(f"Weekly report generation error: {e}")
        return ""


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
