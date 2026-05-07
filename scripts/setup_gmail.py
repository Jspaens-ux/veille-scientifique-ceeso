"""
Script one-shot — à exécuter une seule fois en local pour autoriser Gmail.
Génère config/gmail_token.json à copier dans les secrets GitHub.

Usage :
  1. Placer gmail_credentials.json dans config/
  2. python scripts/setup_gmail.py
  3. Copier le contenu de config/gmail_token.json dans le secret GitHub GMAIL_TOKEN_JSON
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.delivery.gmail import _get_service

if __name__ == "__main__":
    creds_path = Path("config/gmail_credentials.json")
    if not creds_path.exists():
        print("ERREUR : Placer le fichier gmail_credentials.json dans config/")
        print("Téléchargeable depuis Google Cloud Console > APIs & Services > Credentials")
        sys.exit(1)

    print("Ouverture du navigateur pour autoriser l'accès Gmail...")
    service = _get_service()
    print("Autorisation réussie !")
    print()
    print("Prochaine étape : copier le contenu de config/gmail_token.json")
    print("dans le secret GitHub Actions nommé GMAIL_TOKEN_JSON")
    token_content = Path("config/gmail_token.json").read_text()
    print()
    print("=== Contenu à copier ===")
    print(token_content)
