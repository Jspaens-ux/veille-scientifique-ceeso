"""
Historique des articles déjà parus, pour ne pas republier un numéro à l'autre.

Le cache mensuel n'est vidé qu'après un envoi réussi : si l'envoi échoue, les
mêmes articles sont proposés le mois suivant. Cet historique ferme la brèche
indépendamment du sort du cache.

Il est versionné dans data/articles_publies.json plutôt que placé dans cache/ :
les caches GitHub Actions sont supprimés après sept jours sans usage, or la
newsletter est mensuelle. L'historique y serait perdu entre deux numéros.
"""
import json
import re
from pathlib import Path

from src.utils.logger import get_logger

logger = get_logger(__name__)

HISTORIQUE_PATH = Path("data/articles_publies.json")

# Au-delà, les entrées les plus anciennes sont oubliées : un article vieux de
# deux ans peut légitimement reparaître, et le fichier n'enfle pas sans fin.
MAX_ENTREES = 400


def _cle(article: dict) -> str:
    """
    Identifiant stable d'un article : son DOI si disponible, sinon son titre
    normalisé. Le lien complet ne convient pas — une même référence peut être
    servie par doi.org, PubMed ou l'éditeur.
    """
    lien = str(article.get("lien") or article.get("url") or article.get("doi") or "")
    doi = re.search(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+", lien)
    if doi:
        return doi.group(0).lower().rstrip(".")

    titre = str(article.get("titre") or article.get("title") or "")
    normalise = re.sub(r"[^a-z0-9]+", " ", titre.lower()).strip()
    return normalise[:70]


def charger() -> dict:
    """Historique sous la forme {clé: {"mois": ..., "titre": ...}}."""
    if not HISTORIQUE_PATH.exists():
        return {}
    try:
        return json.loads(HISTORIQUE_PATH.read_text(encoding="utf-8"))
    except Exception as e:
        logger.warning(f"Historique illisible, reparti de zero : {e}")
        return {}


def filtrer_nouveaux(articles: list[dict]) -> tuple[list[dict], list[dict]]:
    """Sépare les articles jamais parus de ceux déjà publiés."""
    historique = charger()
    if not historique:
        return articles, []

    nouveaux, deja_vus = [], []
    for art in articles:
        cle = _cle(art)
        if cle and cle in historique:
            art["_paru_en"] = historique[cle].get("mois", "")
            deja_vus.append(art)
        else:
            nouveaux.append(art)

    if deja_vus:
        logger.info(
            f"Historique : {len(deja_vus)} article(s) deja parus ecartes, "
            f"{len(nouveaux)} restants"
        )
    return nouveaux, deja_vus


def enregistrer(articles: list[dict], mois: str) -> None:
    """
    Ajoute les articles d'un numéro à l'historique.

    À n'appeler qu'après un envoi réussi : enregistrer plus tôt ferait
    disparaître ces articles d'un numéro qui n'est jamais parti.
    """
    historique = charger()
    ajoutes = 0
    for art in articles:
        cle = _cle(art)
        if not cle or cle in historique:
            continue
        historique[cle] = {
            "mois": mois,
            "titre": (art.get("titre") or art.get("title") or "")[:120],
        }
        ajoutes += 1

    if len(historique) > MAX_ENTREES:
        # Les entrées sont insérées dans l'ordre chronologique : les plus
        # anciennes sont en tête du dictionnaire.
        a_garder = list(historique.items())[-MAX_ENTREES:]
        historique = dict(a_garder)

    HISTORIQUE_PATH.parent.mkdir(exist_ok=True)
    HISTORIQUE_PATH.write_text(
        json.dumps(historique, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    logger.info(
        f"Historique mis a jour : +{ajoutes} article(s), {len(historique)} au total"
    )
