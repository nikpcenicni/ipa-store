"""Fire-and-forget notifications (Gotify / SMTP). Never raises."""
import logging
import smtplib
import threading
from email.message import EmailMessage
import httpx
from ..config import settings

log = logging.getLogger(__name__)


def gotify_enabled() -> bool:
    return bool(settings.gotify_url and settings.gotify_token)


def email_enabled() -> bool:
    return bool(settings.smtp_host and settings.notify_email_to)


def enabled() -> bool:
    return gotify_enabled() or email_enabled()


def _send_gotify(title: str, message: str):
    httpx.post(f"{settings.gotify_url}/message", params={"token": settings.gotify_token},
               json={"title": title, "message": message, "priority": 5}, timeout=10)


def _send_email(title: str, message: str):
    msg = EmailMessage()
    msg["Subject"] = f"[ipa-store] {title}"
    msg["From"] = settings.smtp_from or settings.smtp_user or "ipa-store@localhost"
    msg["To"] = settings.notify_email_to
    msg.set_content(message)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as s:
        try:
            s.starttls()
        except smtplib.SMTPException:
            pass
        if settings.smtp_user:
            s.login(settings.smtp_user, settings.smtp_password)
        s.send_message(msg)


def _run(title: str, message: str):
    for ok, fn in ((gotify_enabled(), _send_gotify), (email_enabled(), _send_email)):
        if ok:
            try:
                fn(title, message)
            except Exception as e:  # noqa: BLE001
                log.warning("notification via %s failed: %s", fn.__name__, e)


def send(title: str, message: str) -> bool:
    """Returns False (and does nothing) when no channel is configured."""
    if not enabled():
        return False
    threading.Thread(target=_run, args=(title, message), daemon=True).start()
    return True
