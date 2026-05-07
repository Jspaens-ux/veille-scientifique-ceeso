"""
Script utilitaire — sauvegarde des articles analysés dans le cache mensuel.
Appelé automatiquement à la fin de run_weekly.py chaque vendredi.
"""
import sys
import json
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent))

CACHE_PATH = Path("cache/monthly_articles.json")


def append_to_monthly_cache(analysed_articles: list[dict]) -> None:
    CACHE_PATH.parent.mkdir(exist_ok=True)

    existing: list[dict] = []
    if CACHE_PATH.exists():
        try:
            existing = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        except Exception:
            existing = []

    # Dédupliquer par titre
    existing_titles = {a.get("titre", "").lower() for a in existing}
    new_articles = [
        a for a in analysed_articles
        if a.get("titre", "").lower() not in existing_titles
    ]

    combined = existing + new_articles
    CACHE_PATH.write_text(json.dumps(combined, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Cache mensuel mis à jour : {len(combined)} articles ({len(new_articles)} nouveaux)")


def reset_monthly_cache() -> None:
    """Vider le cache au début d'un nouveau mois."""
    CACHE_PATH.parent.mkdir(exist_ok=True)
    CACHE_PATH.write_text("[]", encoding="utf-8")
    print("Cache mensuel réinitialisé")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "reset":
        reset_monthly_cache()
