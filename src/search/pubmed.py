import os
import time
import requests
from datetime import datetime, timedelta
from typing import Optional
from src.utils.logger import get_logger

logger = get_logger(__name__)

ESEARCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
EFETCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
ESUMMARY_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"

QUERIES = [
    (
        '("musculoskeletal pain" OR "low back pain" OR "neck pain") '
        'AND ("manual therapy" OR "osteopathy" OR "physiotherapy") '
        'AND ("randomized controlled trial"[pt] OR "systematic review"[pt] OR "meta-analysis"[pt])'
    ),
    '("low back pain") AND ("manual therapy") AND ("randomized controlled trial"[pt])',
    '("neck pain") AND ("physiotherapy") AND ("systematic review"[pt])',
    '("osteopathy" OR "osteopathic manipulative treatment") AND ("clinical trial"[pt])',
    '("biopsychosocial" OR "biopsychosocial model") AND ("musculoskeletal" OR "pain")',
]


def _get_date_range(days: int = 7) -> tuple[str, str]:
    end = datetime.now()
    start = end - timedelta(days=days)
    return start.strftime("%Y/%m/%d"), end.strftime("%Y/%m/%d")


def _search_ids(query: str, days: int, api_key: Optional[str]) -> list[str]:
    min_date, max_date = _get_date_range(days)
    params = {
        "db": "pubmed",
        "term": query,
        "retmax": 50,
        "retmode": "json",
        "mindate": min_date,
        "maxdate": max_date,
        "datetype": "pdat",
        "usehistory": "n",
    }
    if api_key:
        params["api_key"] = api_key

    try:
        resp = requests.get(ESEARCH_URL, params=params, timeout=15)
        resp.raise_for_status()
        ids = resp.json().get("esearchresult", {}).get("idlist", [])
        logger.info(f"PubMed query returned {len(ids)} IDs")
        return ids
    except Exception as e:
        logger.error(f"PubMed search error: {e}")
        return []


def _fetch_summaries(pmids: list[str], api_key: Optional[str]) -> list[dict]:
    if not pmids:
        return []

    params = {
        "db": "pubmed",
        "id": ",".join(pmids),
        "retmode": "json",
    }
    if api_key:
        params["api_key"] = api_key

    try:
        resp = requests.get(ESUMMARY_URL, params=params, timeout=30)
        resp.raise_for_status()
        result = resp.json().get("result", {})
        articles = []
        for pmid in pmids:
            item = result.get(pmid)
            if not item or not isinstance(item, dict):
                continue
            try:
                if "error" in item:
                    continue
                article_ids = item.get("articleids", [])
                doi = next(
                    (aid.get("value", "") for aid in article_ids if aid.get("idtype") == "doi"),
                    "",
                )
                has_pmc = any(aid.get("idtype") == "pmc" for aid in article_ids)
                authors = [a.get("name", "") for a in item.get("authors", [])[:3]]
                articles.append({
                    "pmid": pmid,
                    "title": item.get("title", ""),
                    "authors": authors,
                    "journal": item.get("fulljournalname", item.get("source", "")),
                    "pub_date": item.get("pubdate", ""),
                    "doi": doi,
                    "abstract": "",
                    "pub_types": [pt.get("value", "") for pt in item.get("pubtype", [])],
                    "source": "pubmed",
                    "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                    "is_open_access": has_pmc,
                })
            except (AttributeError, TypeError):
                continue
        return articles
    except Exception as e:
        logger.error(f"PubMed fetch summaries error: {e}")
        return []


def _fetch_abstracts(pmids: list[str], api_key: Optional[str]) -> dict[str, str]:
    if not pmids:
        return {}

    params = {
        "db": "pubmed",
        "id": ",".join(pmids),
        "rettype": "abstract",
        "retmode": "text",
    }
    if api_key:
        params["api_key"] = api_key

    try:
        resp = requests.get(EFETCH_URL, params=params, timeout=30)
        resp.raise_for_status()
        # Parse raw text — abstracts separated by blank lines + PMID header
        abstracts = {}
        current_pmid = None
        current_lines = []
        in_abstract = False

        for line in resp.text.splitlines():
            if line.startswith("PMID-"):
                if current_pmid and current_lines:
                    abstracts[current_pmid] = " ".join(current_lines).strip()
                current_pmid = line.split("-", 1)[1].strip()
                current_lines = []
                in_abstract = False
            elif line.startswith("AB  -"):
                in_abstract = True
                current_lines.append(line[6:].strip())
            elif in_abstract and line.startswith("      "):
                current_lines.append(line.strip())
            elif in_abstract and line.strip() == "":
                in_abstract = False

        if current_pmid and current_lines:
            abstracts[current_pmid] = " ".join(current_lines).strip()

        return abstracts
    except Exception as e:
        logger.error(f"PubMed fetch abstracts error: {e}")
        return {}


def search(days: int = 7) -> list[dict]:
    api_key = os.getenv("NCBI_API_KEY")
    seen_ids: set[str] = set()
    all_ids: list[str] = []

    for query in QUERIES:
        ids = _search_ids(query, days, api_key)
        for pmid in ids:
            if pmid not in seen_ids:
                seen_ids.add(pmid)
                all_ids.append(pmid)
        time.sleep(0.4)

    logger.info(f"PubMed total unique articles: {len(all_ids)}")

    articles = _fetch_summaries(all_ids, api_key)
    time.sleep(0.4)

    abstracts = _fetch_abstracts(all_ids, api_key)
    for art in articles:
        art["abstract"] = abstracts.get(art["pmid"], "")

    return articles
