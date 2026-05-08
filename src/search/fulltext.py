"""
Enrichissement des articles avec le texte complet.

Stratégies dans l'ordre :
  1. PMC (PubMed Central) — via NCBI efetch XML
  2. Europe PMC full text API — pour articles OA indexés
  3. Unpaywall — trouve la version OA légale par DOI
  4. Fallback — abstract existant conservé

Le texte extrait est limité à MAX_CHARS pour rester dans les limites de Claude.
"""
import os
import re
import time
import requests
from src.utils.logger import get_logger

logger = get_logger(__name__)

MAX_CHARS = 6000
TIMEOUT = 15

EFETCH_PMC = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
EUROPEPMC_FT = "https://www.ebi.ac.uk/europepmc/webservices/rest/{source}/{id}/fullTextXML"
UNPAYWALL = "https://api.unpaywall.org/v2/{doi}"

TARGET_SECTIONS = {
    "introduction", "background", "discussion", "conclusion",
    "conclusions", "results", "résumé", "abstract",
}


# ── Utilitaires ──────────────────────────────────────────────────────────────

def _truncate(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text[:MAX_CHARS] + "…" if len(text) > MAX_CHARS else text


def _extract_pmc_id(article: dict) -> str | None:
    """Récupère le PMC ID depuis l'URL ou les métadonnées."""
    url = article.get("url", "")
    m = re.search(r"PMC(\d+)", url, re.IGNORECASE)
    if m:
        return m.group(1)
    pmid = article.get("pmid", "")
    # Certaines sources stockent le PMC ID dans pmid avec préfixe
    if pmid.upper().startswith("PMC"):
        return pmid[3:]
    return None


def _get_unpaywall_email() -> str:
    return os.getenv("CROSSREF_EMAIL", "veille@ceeso.fr")


# ── Stratégie 1 : PMC XML ────────────────────────────────────────────────────

def _fetch_pmc(pmc_id: str) -> str:
    try:
        params = {
            "db": "pmc",
            "id": pmc_id,
            "rettype": "full",
            "retmode": "xml",
        }
        api_key = os.getenv("NCBI_API_KEY")
        if api_key:
            params["api_key"] = api_key

        resp = requests.get(EFETCH_PMC, params=params, timeout=TIMEOUT)
        resp.raise_for_status()

        from bs4 import BeautifulSoup
        soup = BeautifulSoup(resp.text, "lxml-xml")

        parts = []

        # Abstract
        abstract_el = soup.find("abstract")
        if abstract_el:
            parts.append("RÉSUMÉ : " + abstract_el.get_text(" ", strip=True))

        # Sections ciblées (intro, discussion, conclusion)
        for sec in soup.find_all("sec"):
            title_el = sec.find("title")
            if not title_el:
                continue
            title = title_el.get_text(strip=True).lower()
            if any(t in title for t in TARGET_SECTIONS):
                body = sec.get_text(" ", strip=True)
                parts.append(f"{title_el.get_text(strip=True).upper()} : {body}")

        text = "\n\n".join(parts)
        if text:
            logger.info(f"PMC full text fetched (PMC{pmc_id}) — {len(text)} chars")
            return _truncate(text)

    except Exception as e:
        logger.debug(f"PMC fetch error (PMC{pmc_id}): {e}")
    return ""


# ── Stratégie 2 : Europe PMC full text XML ───────────────────────────────────

def _fetch_europepmc(article: dict) -> str:
    pmid = article.get("pmid", "")
    if not pmid:
        return ""
    try:
        url = EUROPEPMC_FT.format(source="MED", id=pmid)
        resp = requests.get(url, timeout=TIMEOUT)
        if resp.status_code != 200:
            return ""

        from bs4 import BeautifulSoup
        soup = BeautifulSoup(resp.text, "lxml-xml")

        parts = []

        abstract_el = soup.find("abstract")
        if abstract_el:
            parts.append("RÉSUMÉ : " + abstract_el.get_text(" ", strip=True))

        for sec in soup.find_all("sec"):
            title_el = sec.find("title")
            if not title_el:
                continue
            title = title_el.get_text(strip=True).lower()
            if any(t in title for t in TARGET_SECTIONS):
                body = sec.get_text(" ", strip=True)
                parts.append(f"{title_el.get_text(strip=True).upper()} : {body}")

        text = "\n\n".join(parts)
        if text:
            logger.info(f"Europe PMC full text fetched (PMID {pmid}) — {len(text)} chars")
            return _truncate(text)

    except Exception as e:
        logger.debug(f"Europe PMC full text error (PMID {pmid}): {e}")
    return ""


# ── Stratégie 3 : Unpaywall ──────────────────────────────────────────────────

def _query_unpaywall(doi: str) -> str:
    """Retourne l'URL de la version OA si disponible, sinon ''."""
    try:
        url = UNPAYWALL.format(doi=doi)
        resp = requests.get(
            url,
            params={"email": _get_unpaywall_email()},
            timeout=TIMEOUT,
        )
        if resp.status_code != 200:
            return ""
        data = resp.json()
        if not data.get("is_oa"):
            return ""
        loc = data.get("best_oa_location") or {}
        return loc.get("url_for_landing_page") or loc.get("url") or ""
    except Exception as e:
        logger.debug(f"Unpaywall error (DOI {doi}): {e}")
    return ""


def _fetch_html_fulltext(page_url: str) -> str:
    """Tente d'extraire les sections clés d'une page HTML OA."""
    try:
        headers = {"User-Agent": "VeilleScientifiqueCEESO/1.0"}
        resp = requests.get(page_url, headers=headers, timeout=TIMEOUT)
        if resp.status_code != 200 or "text/html" not in resp.headers.get("Content-Type", ""):
            return ""

        from bs4 import BeautifulSoup
        soup = BeautifulSoup(resp.text, "html.parser")

        # Supprimer nav, footer, scripts
        for tag in soup(["nav", "footer", "script", "style", "aside", "header"]):
            tag.decompose()

        parts = []

        # Chercher sections par attributs communs (PMC, PLOS, BMC, Europe PMC HTML)
        for candidate in soup.find_all(
            ["section", "div", "article"],
            attrs={"id": True},
        ):
            el_id = candidate.get("id", "").lower()
            el_class = " ".join(candidate.get("class", [])).lower()
            combined = el_id + " " + el_class
            if any(t in combined for t in TARGET_SECTIONS):
                text = candidate.get_text(" ", strip=True)
                if len(text) > 100:
                    parts.append(text)

        # Fallback : balises <p> de l'article principal
        if not parts:
            main = soup.find("main") or soup.find("article") or soup
            paragraphs = [p.get_text(" ", strip=True) for p in main.find_all("p") if len(p.get_text()) > 80]
            parts = paragraphs[:20]

        text = "\n\n".join(parts)
        if len(text) > 300:
            logger.info(f"HTML full text extracted from {page_url[:60]} — {len(text)} chars")
            return _truncate(text)

    except Exception as e:
        logger.debug(f"HTML fetch error ({page_url[:60]}): {e}")
    return ""


def _enrich_one(article: dict) -> dict:
    abstract = article.get("abstract") or ""

    # Déjà substantiel — pas besoin de chercher plus
    if len(abstract) > 1500:
        return article

    # Stratégie 1 : PMC
    pmc_id = _extract_pmc_id(article)
    if not pmc_id and article.get("is_open_access") and article.get("pmid"):
        # Tenter de récupérer le PMC ID via esearch
        try:
            resp = requests.get(
                "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/elink.fcgi",
                params={
                    "dbfrom": "pubmed",
                    "db": "pmc",
                    "id": article["pmid"],
                    "retmode": "json",
                },
                timeout=TIMEOUT,
            )
            links = resp.json().get("linksets", [{}])[0].get("linksetdbs", [])
            for link in links:
                if link.get("dbto") == "pmc":
                    ids = link.get("links", [])
                    if ids:
                        pmc_id = str(ids[0])
                        break
        except Exception:
            pass

    if pmc_id:
        text = _fetch_pmc(pmc_id)
        if text:
            article["abstract"] = text
            article["fulltext_source"] = "pmc"
            return article

    # Stratégie 2 : Europe PMC full text
    if article.get("is_open_access") and article.get("pmid"):
        text = _fetch_europepmc(article)
        if text:
            article["abstract"] = text
            article["fulltext_source"] = "europe_pmc_ft"
            return article

    # Stratégie 3 : Unpaywall
    doi = article.get("doi", "")
    if doi:
        oa_url = _query_unpaywall(doi)
        if oa_url:
            text = _fetch_html_fulltext(oa_url)
            if text:
                article["abstract"] = text
                article["fulltext_source"] = "unpaywall"
                return article

    article["fulltext_source"] = "abstract_only"
    return article


# ── Point d'entrée ───────────────────────────────────────────────────────────

def enrich_with_fulltext(articles: list[dict]) -> list[dict]:
    """
    Tente d'enrichir chaque article avec le texte complet.
    Respecte un délai entre requêtes pour ne pas surcharger les APIs.
    """
    enriched = []
    sources_count: dict[str, int] = {}

    for i, article in enumerate(articles):
        result = _enrich_one(article)
        source = result.get("fulltext_source", "abstract_only")
        sources_count[source] = sources_count.get(source, 0) + 1
        enriched.append(result)
        time.sleep(0.5)  # Politesse APIs

    logger.info(f"Full text enrichment summary: {sources_count}")
    return enriched
