"""Fire-and-forget notifications (Gotify / SMTP). Never raises."""
import logging
import smtplib
import ssl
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
    # token in a header, not the query string, so it stays out of proxy and access logs
    httpx.post(f"{settings.gotify_url}/message", headers={"X-Gotify-Key": settings.gotify_token},
               json={"title": title, "message": message, "priority": 5}, timeout=10)


def _send_email(title: str, message: str):
    msg = EmailMessage()
    msg["Subject"] = f"[ipa-store] {title}"
    msg["From"] = settings.smtp_from or settings.smtp_user or "ipa-store@localhost"
    msg["To"] = settings.notify_email_to
    msg.set_content(message)
    with _smtp_connect() as s:
        if settings.smtp_user:
            s.login(settings.smtp_user, settings.smtp_password)
        s.send_message(msg)


def _smtp_connect() -> smtplib.SMTP:
    """Connect per SMTP_TLS. TLS failures are errors: credentials are never sent unencrypted."""
    mode, ctx = settings.smtp_tls, ssl.create_default_context()  # verifies the certificate and hostname
    if mode == "ssl":
        return smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15, context=ctx)
    if mode == "none":
        if settings.smtp_user:
            raise RuntimeError("SMTP_TLS=none cannot be used with SMTP_USER (credentials would be sent unencrypted)")
        return smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
    if mode != "starttls":
        raise RuntimeError(f"unknown SMTP_TLS {mode!r} (use starttls, ssl or none)")
    s = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
    try:
        s.starttls(context=ctx)  # raises if the server does not offer STARTTLS
    except BaseException:
        s.close()
        raise
    return s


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
