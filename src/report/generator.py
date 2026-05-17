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


def _render_suggere(art: dict, index: int) -> str:
    lien = art.get("lien") or art.get("url") or "#"
    forces = "".join(f"<li>{f}</li>" for f in (art.get("forces") or []))
    return f"""
    <div class="article-card suggere">
      <div class="article-header">
        <span class="article-number">{index}</span>
        <span class="badge" style="background:#b06820">À lire</span>
        <span class="study-type">{art.get("type_etude", "")}</span>
      </div>
      <div class="journal-name">{art.get("journal", "")}</div>
      <h3 class="article-title">
        <a href="{lien}" target="_blank">{art.get("titre") or art.get("title", "")}</a>
      </h3>
      <p class="resume">{art.get("resume", "")}</p>
      {"<div class='forces' style='margin-top:12px'><h4>⬆ Pourquoi le lire</h4><ul>" + forces + "</ul></div>" if forces else ""}
      <div class="clinique">
        <h4>🩺 Application clinique</h4>
        <p>{art.get("application_clinique", "")}</p>
      </div>
      <p class="suggere-note">Accès complet non disponible — analyse basée sur l'abstract.</p>
    </div>"""


def build_report(
    analysed_articles: list[dict],
    week_label: str,
    conclusion: str,
) -> str:
    template = TEMPLATE_PATH.read_text(encoding="utf-8")

    # Parmi les majeurs, prioriser ceux avec accès complet ou OA
    majeurs_raw = [a for a in analysed_articles if a.get("statut") == "majeur"]
    majeurs_oa = [a for a in majeurs_raw if a.get("is_open_access") or a.get("_has_fulltext")]
    majeurs_other = [a for a in majeurs_raw if a not in majeurs_oa]
    majeurs = (majeurs_oa + majeurs_other)[:3]

    secondaires = [a for a in analysed_articles if a.get("statut") == "secondaire"][:3]
    suggeres = [a for a in analysed_articles if a.get("statut") in ("suggere", "premium_inaccessible")][:3]

    # ── Fallback cascade pour garantir le minimum 3+3+3 ──────────────────────
    # Passe 1 : compléter les majeurs avec les meilleurs secondaires non encore pris
    if len(majeurs) < 3:
        pool = [a for a in analysed_articles if a.get("statut") == "secondaire" and a not in secondaires]
        majeurs += pool[:3 - len(majeurs)]

    # Passe 2 : compléter les secondaires avec tout ce qui reste hors des 2 autres listes
    if len(secondaires) < 3:
        pool = [a for a in analysed_articles if a not in majeurs and a not in secondaires and a not in suggeres]
        secondaires += pool[:3 - len(secondaires)]

    # Passe 3 : compléter les suggérés avec tout ce qui reste
    if len(suggeres) < 3:
        pool = [a for a in analysed_articles if a not in majeurs and a not in secondaires and a not in suggeres]
        suggeres += pool[:3 - len(suggeres)]

    # Passe 4 : si toujours pas assez de majeurs (ex. tous les articles sont secondaires),
    # promouvoir depuis secondaires même si ça les enlève de cette liste
    if len(majeurs) < 3 and secondaires:
        needed = 3 - len(majeurs)
        promoted = secondaires[:needed]
        majeurs += promoted
        secondaires = [a for a in secondaires if a not in promoted]
        # Recompléter secondaires depuis les suggérés
        if len(secondaires) < 3 and suggeres:
            fill = suggeres[:3 - len(secondaires)]
            secondaires += fill
            suggeres = [a for a in suggeres if a not in fill]

    total = len(majeurs) + len(secondaires) + len(suggeres)
    logger.info(f"Building 3+3+3 report: {len(majeurs)} majeurs, {len(secondaires)} secondaires, {len(suggeres)} suggérés")

    majeurs_html = "".join(_render_article(a, i + 1) for i, a in enumerate(majeurs))
    secondaires_html = "".join(_render_article(a, i + 1) for i, a in enumerate(secondaires))
    suggeres_html = "".join(_render_suggere(a, i + 1) for i, a in enumerate(suggeres))

    return (
        template
        .replace("{{WEEK_LABEL}}", week_label)
        .replace("{{TOTAL_ARTICLES}}", str(total))
        .replace("{{COUNT_MAJEURS}}", str(len(majeurs)))
        .replace("{{COUNT_SECONDAIRES}}", str(len(secondaires)))
        .replace("{{COUNT_SUGGERES}}", str(len(suggeres)))
        .replace("{{ARTICLES_MAJEURS}}", majeurs_html)
        .replace("{{ARTICLES_SECONDAIRES}}", secondaires_html)
        .replace("{{ARTICLES_SUGGERES}}", suggeres_html)
        .replace("{{CONCLUSION}}", conclusion)
    )
