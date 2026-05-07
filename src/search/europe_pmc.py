import requests
from datetime import datetime, timedelta
from src.utils.logger import get_logger

logger = get_logger(__name__)

BASE_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"

QUERIES = [
    (
        '("musculoskeletal pain" OR "low back pain" OR "neck pain") '
        'AND ("manual therapy" OR "osteopathy" OR "physiotherapy") '
        'AND (ARTICLE_TYPE:"research-article" OR ARTICLE_TYPE:"review")'
    ),
    '("osteopathic manipulative treatment" OR "osteopathic manipulation") AND (SRC:MED)',
    '("biopsychosocial model") AND ("musculoskeletal" OR "chronic pain")',
]


def _get_date_filter(days: int = 7) -> str:
    start = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    end = datetime.now().strftime("%Y-%m-%d")
    return f"FIRST_PDATE:[{start} TO {end}]"


def search(days: int = 7) -> list[dict]:
    date_filter = _get_date_filter(days)
    seen_ids: set[str] = set()
    articles: list[dict] = []

    for query in QUERIES:
        full_query = f"({query}) AND {date_filter}"
        params = {
            "query": full_query,
            "resultType": "core",
            "pageSize": 50,
            "format": "json",
            "sort": "CITED desc",
        }

        try:
            resp = requests.get(BASE_URL, params=params, timeout=20)
            resp.raise_for_status()
            results = resp.json().get("resultList", {}).get("result", [])
            logger.info(f"Europe PMC query returned {len(results)} articles")

            for item in results:
                uid = item.get("id", "")
                if not uid or uid in seen_ids:
                    continue
                seen_ids.add(uid)

                authors_list = (
                    item.get("authorList", {}).get("author", [])
                    if isinstance(item.get("authorList"), dict)
                    else []
                )
                authors = [
                    a.get("fullName", a.get("lastName", ""))
                    for a in authors_list[:3]
                ]

                pub_types_raw = item.get("pubTypeList", {})
                pub_types = (
                    pub_types_raw.get("pubType", [])
                    if isinstance(pub_types_raw, dict)
                    else []
                )

                articles.append({
                    "pmid": item.get("pmid", ""),
                    "title": item.get("title", ""),
                    "authors": authors,
                    "journal": item.get("journalTitle", ""),
                    "pub_date": item.get("firstPublicationDate", ""),
                    "doi": item.get("doi", ""),
                    "abstract": item.get("abstractText", ""),
                    "pub_types": pub_types if isinstance(pub_types, list) else [pub_types],
                    "source": "europe_pmc",
                    "is_open_access": item.get("isOpenAccess", "N") == "Y",
                    "url": (
                        f"https://doi.org/{item['doi']}"
                        if item.get("doi")
                        else f"https://europepmc.org/article/med/{item.get('pmid', uid)}"
                    ),
                    "cited_by": item.get("citedByCount", 0),
                })

        except Exception as e:
            logger.error(f"Europe PMC search error: {e}")

    logger.info(f"Europe PMC total unique articles: {len(articles)}")
    return articles
