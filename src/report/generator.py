"""
Génère le rapport HTML hebdomadaire à partir d'un template fixe.
Claude fournit uniquement le contenu (JSON analysé + conclusion éditoriale).
Python assemble — format identique à chaque run.
"""
from pathlib import Path
from src.utils.logger import get_logger

logger = get_logger(__name__)

TEMPLATE_PATH = Path(__file__).parent.parent.parent / "templates" / "weekly_report_template.html"


def _badge_niveau(niveau: str) -> str:
    colors = {
        "1a": "#1a7f4b", "1b": "#2e9e60",
        "2a": "#4a90d9", "2b": "#6aaee8",
        "3": "#e8a020", "4": "#d0601a", "5": "#b0b0b0",
    }
    color = colors.get(niveau.lower().replace("niveau ", ""), "#888")
    return f'<span class="badge" style="background:{color}">Niveau {niveau.upper()}</span>'


def _render_article(art: dict, index: int) -> str:
    forces = "".join(f"<li>{f}</li>" for f in (art.get("forces") or []))
    limites = "".join(f"<li>{l}</li>" for l in (art.get("limites") or []))
    lien = art.get("lien") or art.get("url") or "#"
    oa_badge = '<span class="oa-badge">🔓 Open Access</span>' if art.get("is_open_access") else ""

    return f"""
    <div class="article-card">
      <div class="article-header">
        <span class="article-number">{index}</span>
        {_badge_niveau(art.get("niveau_preuve", "?"))}
        <span class="study-type">{art.get("type_etude", "")}</span>
        {oa_badge}
      </div>
      <div class="journal-name">{art.get("journal", "")}</div>
      <h3 class="article-title">
        <a href="{lien}" target="_blank">{art.get("titre") or art.get("title", "")}</a>
      </h3>
      <p class="resume">{art.get("resume", "")}</p>
      <div class="analysis-grid">
        <div class="forces">
          <h4>⬆ Forces</h4>
          <ul>{forces}</ul>
        </div>
        <div class="limites">
          <h4>⬇ Limites</h4>
          <ul>{limites}</ul>
        </div>
      </div>
      <div class="clinique">
        <h4>🩺 Application clinique</h4>
        <p>{art.get("application_clinique", "")}</p>
      </div>
      <div class="pedagogique">
        <h4>🎓 Intérêt pédagogique</h4>
        <p>{art.get("interet_pedagogique", "")}</p>
      </div>
    </div>"""


def _render_premium(art: dict, index: int) -> str:
    return f"""
    <div class="article-card premium">
      <div class="article-header">
        <span class="article-number">{index}</span>
        <span class="badge" style="background:#888">Accès limité</span>
      </div>
      <div class="journal-name">{art.get("journal", "")}</div>
      <h3 class="article-title">{art.get("titre") or art.get("title", "")}</h3>
      <p class="resume">{art.get("resume", "")}</p>
      <p class="premium-note"><em>Accès complet non disponible — abstract seul analysé.</em></p>
    </div>"""


def build_report(
    analysed_articles: list[dict],
    week_label: str,
    conclusion: str,
) -> str:
    template = TEMPLATE_PATH.read_text(encoding="utf-8")

    majeurs = [a for a in analysed_articles if a.get("statut") == "majeur"][:5]
    secondaires = [a for a in analysed_articles if a.get("statut") == "secondaire"][:10]
    premium = [a for a in analysed_articles if a.get("statut") == "premium_inaccessible"][:3]

    total = len(majeurs) + len(secondaires) + len(premium)
    logger.info(f"Building report: {len(majeurs)} majeurs, {len(secondaires)} secondaires, {len(premium)} premium")

    majeurs_html = "".join(_render_article(a, i + 1) for i, a in enumerate(majeurs))
    secondaires_html = "".join(_render_article(a, i + 1) for i, a in enumerate(secondaires))
    premium_html = "".join(_render_premium(a, i + 1) for i, a in enumerate(premium))

    return (
        template
        .replace("{{WEEK_LABEL}}", week_label)
        .replace("{{TOTAL_ARTICLES}}", str(total))
        .replace("{{COUNT_MAJEURS}}", str(len(majeurs)))
        .replace("{{COUNT_SECONDAIRES}}", str(len(secondaires)))
        .replace("{{COUNT_PREMIUM}}", str(len(premium)))
        .replace("{{ARTICLES_MAJEURS}}", majeurs_html)
        .replace("{{ARTICLES_SECONDAIRES}}", secondaires_html)
        .replace("{{ARTICLES_PREMIUM}}", premium_html)
        .replace("{{CONCLUSION}}", conclusion)
    )
