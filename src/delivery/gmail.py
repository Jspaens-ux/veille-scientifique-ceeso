import base64
import os
import re
import unicodedata
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from pathlib import Path

from src.utils.logger import get_logger

logger = get_logger(__name__)

SCOPES = ["https://www.googleapis.com/auth/gmail.send"]

# Dernière erreur d'envoi, pour distinguer une panne de jeton d'un autre échec
# et afficher le mode d'emploi correspondant.
_DERNIERE_ERREUR = ""


def derniere_erreur_est_token_expire() -> bool:
    """Vrai si le dernier échec vient d'un jeton OAuth expiré ou révoqué."""
    return "invalid_grant" in _DERNIERE_ERREUR


TOKEN_PATH = Path("config/gmail_token.json")
CREDENTIALS_PATH = Path("config/gmail_credentials.json")


def _smtp_configure() -> bool:
    """Vrai si un envoi SMTP est configuré (mot de passe d'application Gmail)."""
    return bool(os.environ.get("SMTP_PASSWORD") and os.environ.get("SMTP_USER"))


def _envoyer_smtp(msg, sender: str, recipient: str) -> bool:
    """
    Envoi via SMTP authentifié par mot de passe d'application.

    Préféré à l'API Gmail quand il est configuré : un mot de passe
    d'application n'expire pas, là où le jeton OAuth du scope restreint
    gmail.send a été révoqué à plusieurs reprises, bloquant l'envoi du mois.
    """
    import smtplib

    host = os.environ.get("SMTP_HOST", "smtp.gmail.com")
    port = int(os.environ.get("SMTP_PORT", "587"))
    user = os.environ["SMTP_USER"]
    password = os.environ["SMTP_PASSWORD"]

    try:
        with smtplib.SMTP(host, port, timeout=30) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(user, password)
            server.sendmail(sender, recipient, msg.as_bytes())
        logger.info(f"Email sent via SMTP to {recipient}")
        return True
    except Exception as e:
        global _DERNIERE_ERREUR
        _DERNIERE_ERREUR = str(e)
        logger.error(f"SMTP send error: {e}")
        return False


def _get_service():
    creds = None

    if TOKEN_PATH.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(
                str(CREDENTIALS_PATH), SCOPES
            )
            creds = flow.run_local_server(port=0)

        TOKEN_PATH.parent.mkdir(exist_ok=True)
        TOKEN_PATH.write_text(creds.to_json())

    return build("gmail", "v1", credentials=creds)


def nom_fichier_newsletter(month_label: str) -> str:
    """
    Nom du fichier joint, par exemple « Newsletter-CEESO-Aout-2026.html ».

    Les accents sont retirés : certains clients mail les transforment en
    caractères illisibles au téléchargement.
    """
    sans_accents = (
        unicodedata.normalize("NFKD", month_label)
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    propre = re.sub(r"[^A-Za-z0-9]+", "-", sans_accents).strip("-")
    return f"Newsletter-CEESO-{propre}.html"


def send_email(
    subject: str,
    html_body: str,
    to: str | None = None,
    attachment_name: str | None = None,
) -> bool:
    """
    Envoie la newsletter en HTML.

    attachment_name : si renseigné, le même HTML est joint sous ce nom, en
    fichier téléchargeable. Utile pour archiver le numéro, le transférer, ou
    le consulter en entier lorsque la messagerie tronque les messages longs.
    """
    recipient = to or os.environ["GMAIL_RECIPIENT"]
    sender = os.environ.get("GMAIL_SENDER", recipient)

    corps = MIMEMultipart("alternative")
    corps.attach(MIMEText(html_body, "html", "utf-8"))

    if attachment_name:
        # multipart/mixed est nécessaire dès qu'une pièce jointe accompagne
        # le corps : le corps devient une partie parmi les autres.
        msg = MIMEMultipart("mixed")
        msg.attach(corps)

        piece = MIMEApplication(html_body.encode("utf-8"), _subtype="octet-stream")
        piece.add_header(
            "Content-Disposition", "attachment", filename=attachment_name
        )
        msg.attach(piece)
        logger.info(
            f"Piece jointe ajoutee : {attachment_name} "
            f"({len(html_body.encode('utf-8'))/1024:.0f} Ko)"
        )
    else:
        msg = corps

    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = recipient

    # SMTP prioritaire dès qu'il est configuré : un mot de passe d'application
    # n'expire pas. L'API Gmail reste utilisée tant que SMTP ne l'est pas,
    # pour ne rien casser.
    if _smtp_configure():
        return _envoyer_smtp(msg, sender, recipient)

    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()

    try:
        service = _get_service()
        service.users().messages().send(
            userId="me", body={"raw": raw}
        ).execute()
        logger.info(f"Email sent to {recipient}: {subject}")
        return True
    except Exception as e:
        global _DERNIERE_ERREUR
        _DERNIERE_ERREUR = str(e)
        if "invalid_grant" in _DERNIERE_ERREUR:
            logger.error(
                f"Gmail send error: {e}\n"
                "Le jeton de rafraîchissement a expiré. Cela se produit tous les "
                "7 jours tant que l'application OAuth reste en mode « Test » dans "
                "Google Cloud Console. Publier l'application en « Production » "
                "supprime cette expiration."
            )
        else:
            logger.error(f"Gmail send error: {e}")
        return False
