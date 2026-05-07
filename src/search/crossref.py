import os
import requests
from datetime import datetime, timedelta
from src.utils.logger import get_logger

logger = get_logger(__name__)

BASE_URL = "https://api.crossref.org/works"

QUERIES = [
    "manual therapy musculoskeletal pain randomized controlled trial",
    "osteopathy osteopathic manipulative treatment clinical trial",
    "physiotherapy low back pain systematic review",
    "biopsychosocial model chronic pain musculoskeletal",
    "neck pain manual therapy meta-analysis",
]


def _get_from_date(days: int = 7) -> str:
    return (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")


def search(days: int = 7) -> list[dict]:
    from_date = _get_from_date(days)
    email = os.getenv("CROSSREF_EMAIL", "veille@ceeso.fr")
    headers = {"User-Agent": f"VeilleScientifiqueCEESO/1.0 (mailto:{email})"}

    seen_dois: set[str] = set()
    articles: list[dict] = []

    for query in QUERIES:
        params = {
            "query": query,
            "filter": f"from-pub-date:{from_date},type:journal-article",
            "rows": 30,
            "sort": "relevance",
            "select": "DOI,title,author,published,container-title,abstract,type,is-referenced-by-count,URL,license",
        }

        try:
            resp = requests.get(BASE_URL, params=params, headers=headers, timeout=20)
            resp.raise_for_status()
            items = resp.json().get("message", {}).get("items", [])
            logger.info(f"CrossRef query '{query[:40]}...' returned {len(items)} articles")

            for item in items:
                doi = item.get("DOI", "")
                if not doi or doi in seen_dois:
                    continue
                seen_dois.add(doi)

                title_raw = item.get("title", [])
                title = title_raw[0] if title_raw else ""

                authors_raw = item.get("author", [])[:3]
                authors = [
                    f"{a.get('given', '')} {a.get('family', '')}".strip()
                    for a in authors_raw
                ]

                journal_raw = item.get("container-title", [])
                journal = journal_raw[0] if journal_raw else ""

                pub_info = item.get("published", {}).get("date-parts", [[]])[0]
                pub_date = "-".join(str(p) for p in pub_info) if pub_info else ""

                licenses = item.get("license", [])
                is_oa = any(
                    "creativecommons.org" in lic.get("URL", "") or
                    "europepmc.org" in lic.get("URL", "")
                    for lic in licenses
                    if isinstance(lic, dict)
                )

                articles.append({
                    "pmid": "",
                    "title": title,
                    "authors": authors,
                    "journal": journal,
                    "pub_date": pub_date,
                    "doi": doi,
                    "abstract": item.get("abstract", ""),
                    "pub_types": [item.get("type", "journal-article")],
                    "source": "crossref",
                    "url": item.get("URL", f"https://doi.org/{doi}"),
                    "cited_by": item.get("is-referenced-by-count", 0),
                    "is_open_access": is_oa,
                })

        except Exception as e:
            logger.error(f"CrossRef search error: {e}")

    logger.info(f"CrossRef total unique articles: {len(articles)}")
    return articles
