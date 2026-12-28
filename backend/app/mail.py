"""Transactional email through ZeptoMail (Zoho). Today it sends one message: the welcome email.

The welcome email goes out once per person, the first time they open the studio while
active. `welcome_email_sent_at` is claimed in the database before sending, so two
tabs opening at once cannot send it twice. If the send fails the claim is released
and the next visit tries again. With no token configured, nothing is claimed or sent.
"""

import logging
from html import escape
from typing import Any
from uuid import UUID

import httpx

from .config import get_settings
from .db import connection

log = logging.getLogger("sublimer.mail")

TOKEN_PREFIX = "Zoho-enczapikey"


def configured() -> bool:
    s = get_settings()
    return bool(s.zeptomail_api_token and s.mail_from_address)


def _authorization(token: str) -> str:
    token = token.strip()
    return token if token.startswith(TOKEN_PREFIX) else f"{TOKEN_PREFIX} {token}"


def send(*, to_email: str, to_name: str | None, subject: str, html: str, text: str) -> None:
    """Send one email. Raises on any failure so the caller can decide what to do."""
    s = get_settings()
    payload: dict[str, Any] = {
        "from": {"address": s.mail_from_address, "name": s.mail_from_name},
        "to": [{"email_address": {"address": to_email, "name": to_name or to_email}}],
        "subject": subject,
        "htmlbody": html,
        "textbody": text,
    }
    response = httpx.post(
        f"https://{s.zeptomail_api_host}/v1.1/email",
        json=payload,
        headers={
            "Authorization": _authorization(s.zeptomail_api_token),
            "Accept": "application/json",
        },
        timeout=8.0,
    )
    response.raise_for_status()


def welcome_message(name: str | None, studio_url: str) -> tuple[str, str, str]:
    """(subject, html, text). The name is escaped: it comes from a Google profile."""
    first = (name or "").strip().split(" ")[0]
    hello = f"Hi {escape(first)}," if first else "Hi,"
    hello_text = f"Hi {first}," if first else "Hi,"
    subject = "Welcome to Sublimer"
    text = (
        f"{hello_text}\n\n"
        "You're in. Sublimer turns your raw clips into captioned, upload-ready videos.\n\n"
        "1. Upload one or more clips (up to 3 minutes in total).\n"
        "2. We write the captions. Fix any word and pick a style in the review room.\n"
        "3. Export and download your video.\n\n"
        f"Open the studio: {studio_url}\n\n"
        "Reply to this email if anything is unclear. We read every message.\n\n"
        "The Sublimer team\n"
    )
    html = f"""<!doctype html>
<html><body style="margin:0;background:#0b0b0c;font-family:Arial,Helvetica,sans-serif;color:#f5f5f7">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#0b0b0c"><tr><td align="center" style="padding:32px 16px">
<table role="presentation" width="520" cellspacing="0" cellpadding="0" style="max-width:520px;width:100%;background:#131315;border:1px solid #2a2a2e;border-radius:14px">
<tr><td style="padding:32px 32px 8px;font-size:20px;font-weight:700;letter-spacing:-.02em">Sublimer</td></tr>
<tr><td style="padding:8px 32px 0;font-size:26px;line-height:1.2;font-weight:700;letter-spacing:-.03em">Welcome. <span style="color:#eb4d64">You&#39;re in.</span></td></tr>
<tr><td style="padding:16px 32px 0;font-size:15px;line-height:1.6;color:#c4c2c6">{hello}<br><br>
Sublimer turns your raw clips into captioned, upload-ready videos.</td></tr>
<tr><td style="padding:16px 32px 0;font-size:15px;line-height:1.7;color:#c4c2c6">
<strong style="color:#f5f5f7">1.</strong> Upload one or more clips (up to 3 minutes in total).<br>
<strong style="color:#f5f5f7">2.</strong> We write the captions. Fix any word and pick a style in the review room.<br>
<strong style="color:#f5f5f7">3.</strong> Export and download your video.</td></tr>
<tr><td style="padding:28px 32px"><a href="{escape(studio_url)}" style="display:inline-block;background:#eb4d64;color:#fff;text-decoration:none;font-weight:700;font-size:15px;padding:13px 22px;border-radius:8px">Open the studio</a></td></tr>
<tr><td style="padding:0 32px 32px;font-size:13px;line-height:1.6;color:#8a888d">Reply to this email if anything is unclear. We read every message.</td></tr>
</table></td></tr></table></body></html>"""
    return subject, html, text


def _claim(user_id: UUID) -> dict[str, Any] | None:
    """Mark the welcome as sent for an active person who has not had it. None if not due."""
    with connection() as conn:
        return conn.execute(
            """
            UPDATE app_users SET welcome_email_sent_at = now()
            WHERE id = %s AND access_status = 'active' AND welcome_email_sent_at IS NULL
            RETURNING email, display_name
            """,
            (user_id,),
        ).fetchone()


def _release(user_id: UUID) -> None:
    with connection() as conn:
        conn.execute("UPDATE app_users SET welcome_email_sent_at = NULL WHERE id = %s", (user_id,))


def send_welcome_if_due(user_id: UUID) -> bool:
    """Send the welcome email once. Never raises: a mail problem must not break the studio."""
    if not configured():
        return False
    try:
        row = _claim(user_id)
    except Exception:
        log.exception("welcome email: could not check whether it is due")
        return False
    if row is None:
        return False
    studio_url = f"{get_settings().site_url.rstrip('/')}/studio"
    subject, html, text = welcome_message(row["display_name"], studio_url)
    try:
        send(to_email=row["email"], to_name=row["display_name"], subject=subject, html=html, text=text)
    except Exception as exc:  # noqa: BLE001 - any failure must be survivable
        status = getattr(getattr(exc, "response", None), "status_code", None)
        log.error("welcome email failed (%s, status %s); will retry on the next visit", type(exc).__name__, status)
        try:
            _release(user_id)
        except Exception:
            log.exception("welcome email: could not release the claim")
        return False
    return True
