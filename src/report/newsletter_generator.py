"""
Génère la newsletter HTML mensuelle à partir d'un template fixe.
Claude fournit le contenu en JSON — Python assemble le HTML.
"""
import json
import os
from pathlib import Path
from datetime import datetime
import anthropic
from src.utils.logger import get_logger

logger = get_logger(__name__)

TEMPLATE_PATH = Path(__file__).parent.parent.parent / "templates" / "newsletter_template.html"
PROMPTS_DIR = Path(__file__).parent.parent.parent / "prompts"

FRENCH_MONTHS = {
    1: "Janvier", 2: "Février", 3: "Mars", 4: "Avril",
    5: "Mai", 6: "Juin", 7: "Juillet", 8: "Août",
    9: "Septembre", 10: "Octobre", 11: "Novembre", 12: "Décembre",
}


def get_french_month_label(dt: datetime | None = None) -> str:
    """
    Label du mois de PARUTION, en français : ex. « Octobre 2026 ».

    La newsletter est produite le dernier vendredi du mois mais couvre le mois
    suivant : un numéro généré fin septembre s'intitule « Octobre 2026 ».
    """
    if dt is None:
        dt = datetime.now()
    mois = dt.month % 12 + 1
    annee = dt.year + (1 if dt.month == 12 else 0)
    return f"{FRENCH_MONTHS[mois]} {annee}"


def _render_article(art: dict, index: int) -> str:
    a_retenir_items = "".join(f"<li>{p}</li>" for p in (art.get("a_retenir") or []))
    lien = art.get("lien") or "#"
    return f"""
    <div class="article-card">
      <div class="article-num">Article {index}</div>
      <div class="article-journal">{art.get("journal", "")}</div>
      <div class="article-title">
        <a href="{lien}" target="_blank">{art.get("titre", "")}</a>
      </div>
      <p class="article-synthese">{art.get("synthese", "")}</p>
      {"<div class='a-retenir'><div class='a-retenir-label'>✅ À retenir</div><ul>" + a_retenir_items + "</ul></div>" if a_retenir_items else ""}
      <p class="application"><strong>🩺 Application :</strong> {art.get("application", "")}</p>
    </div>"""


def _render_en_bref(art: dict) -> str:
    lien = art.get("lien") or "#"
    return f"""
    <div class="en-bref-card">
      <div class="article-journal">{art.get("journal", "")}</div>
      <div class="article-title">
        <a href="{lien}" target="_blank">{art.get("titre", "")}</a>
      </div>
      <p>{art.get("resume_court", "")}</p>
    </div>"""


_ENCOURAGE_HTML = """
  <div class="encourage-block">
    <p>📖 <strong>Notre conseil :</strong> Les synthèses présentées ici sont un point de départ — rien ne remplace la lecture complète de l'article original pour se forger un avis critique éclairé. Prenez le temps de consulter les études qui vous interpellent !</p>
  </div>"""


def generate_newsletter(selected_articles: list[dict], month_label: str) -> str:
    """
    Génère la newsletter HTML complète.
    Claude produit le contenu structuré en JSON, Python assemble le template.
    """
    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    system_prompt = (PROMPTS_DIR / "newsletter.md").read_text(encoding="utf-8")
    template = TEMPLATE_PATH.read_text(encoding="utf-8")

    # Préparer le résumé des articles pour Claude
    articles_block = "\n\n".join(
        f"Article {i+1} — {a.get('titre') or a.get('title', '')}\n"
        f"Journal: {a.get('journal', '')}\n"
        f"Lien: {a.get('lien') or a.get('url', '')}\n"
        f"Résumé: {a.get('resume', '')}\n"
        f"Application clinique: {a.get('application_clinique', '')}\n"
        f"Intérêt pédagogique: {a.get('interet_pedagogique', '')}"
        for i, a in enumerate(selected_articles)
    )

    user_message = (
        f"Mois : {month_label}\n\n"
        f"Articles sélectionnés ({len(selected_articles)}) :\n\n{articles_block}\n\n"
        "Génère le contenu de la newsletter en JSON UNIQUEMENT (sans texte avant ou après) :\n"
        "{\n"
        '  "newsletter_titre": "Titre accrocheur pour ce mois en français",\n'
        '  "edito": "<p>3-4 phrases de contexte du mois en HTML.</p>",\n'
        '  "conclusion_edito": "2 phrases de conclusion dynamique. Sans balise HTML.",\n'
        '  "articles": [\n'
        '    {\n'
        '      "titre": "Titre article",\n'
        '      "journal": "Nom du journal",\n'
        '      "lien": "URL ou DOI",\n'
        '      "synthese": "Synthèse accessible et détaillée en 4-6 lignes",\n'
        '      "a_retenir": ["Point clé 1 complet et informatif", "Point clé 2 complet et informatif", "Point clé 3 optionnel"],\n'
        '      "application": "Ce que ça change concrètement pour le praticien en consultation, 2-3 lignes"\n'
        '    }\n'
        '  ],\n'
        '  "en_bref": [\n'
        '    {\n'
        '      "titre": "Titre court",\n'
        '      "journal": "Journal",\n'
        '      "lien": "URL",\n'
        '      "resume_court": "2-3 lignes"\n'
        '    }\n'
        '  ],\n'
        '  "conclusion": "<p>Paragraphe de conclusion du numéro : synthèse des grands enseignements du mois, lien entre les thèmes, invitation à approfondir. 4-6 phrases en HTML.</p>"\n'
        "}\n\n"
        "Mets les articles les plus importants dans 'articles' (max 7), "
        "les autres dans 'en_bref' (max 3). Tout en français. JSON uniquement."
    )

    logger.info(f"Generating newsletter content for {month_label} ({len(selected_articles)} articles)")

    try:
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=8192,
            system=system_prompt,
            messages=[{"role": "user", "content": user_message}],
        )
        raw = response.content[0].text.strip()
        start = raw.find("{")
        end = raw.rfind("}") + 1
        data = json.loads(raw[start:end])
    except Exception as e:
        logger.error(f"Newsletter content generation error: {e}")
        return ""

    # Assembler le HTML
    articles_html = "".join(
        _render_article(a, i + 1) for i, a in enumerate(data.get("articles", []))
    )

    en_bref_list = data.get("en_bref", [])
    if en_bref_list:
        en_bref_cards = "".join(_render_en_bref(a) for a in en_bref_list)
        en_bref_section = f"""
  <div class="section">
    <div class="section-header">
      <span class="section-icon">⚡</span>
      <span class="section-title">En bref</span>
    </div>
    {en_bref_cards}
  </div>"""
    else:
        en_bref_section = ""

    # Bloc conclusion de l'édito
    conclusion_edito = data.get("conclusion_edito", "").strip()
    if conclusion_edito:
        edito_conclusion_block = f'<div class="edito-conclusion">💡 {conclusion_edito}</div>'
    else:
        edito_conclusion_block = ""

    # Section conclusion finale du numéro
    conclusion_text = data.get("conclusion", "").strip()
    if conclusion_text:
        conclusion_section = f"""
  <div class="conclusion">
    <div class="conclusion-label">✍️ Conclusion du numéro</div>
    {conclusion_text}
  </div>"""
    else:
        conclusion_section = ""

    total = len(data.get("articles", [])) + len(en_bref_list)

    return (
        template
        .replace("{{MONTH_LABEL}}", month_label)
        .replace("{{NEWSLETTER_TITRE}}", data.get("newsletter_titre", f"Newsletter CEESO — {month_label}"))
        .replace("{{COUNT_ARTICLES}}", str(total))
        .replace("{{EDITO}}", data.get("edito", ""))
        .replace("{{EDITO_CONCLUSION_BLOCK}}", edito_conclusion_block)
        .replace("{{ENCOURAGE_BLOCK}}", _ENCOURAGE_HTML)
        .replace("{{ARTICLES}}", articles_html)
        .replace("{{EN_BREF_SECTION}}", en_bref_section)
        .replace("{{CONCLUSION_SECTION}}", conclusion_section)
    )
