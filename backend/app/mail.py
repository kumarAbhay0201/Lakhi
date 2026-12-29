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


# The animated banner lives in frontend/public. Mail apps cache it, so use a new file name when it changes.
BANNER_PATH = "/email/welcome-v1.gif"
MONO = "'JetBrains Mono',Consolas,Menlo,monospace"


def _step(command: str, note: str) -> str:
    return (
        f'<tr><td style="padding:14px 0;border-top:1px solid #24242a;font-family:{MONO}">'
        f'<div style="font-size:15px;font-weight:700;color:#f5f5f7"><span style="color:#6c6b72">&#10095;</span> {command}</div>'
        f'<div style="padding-top:4px;font-size:13px;line-height:1.6;color:#8a888f"># {note}</div></td></tr>'
    )


def welcome_message(name: str | None, studio_url: str) -> tuple[str, str, str]:
    """(subject, html, text). The name is escaped: it comes from a Google profile."""
    first = (name or "").strip().split(" ")[0]
    hello = f"Hi {escape(first)}," if first else "Hi,"
    hello_text = f"Hi {first}," if first else "Hi,"
    subject = "Welcome to Sublimer"
    text = (
        f"{hello_text}\n\n"
        "Your studio is ready.\n\n"
        "1. Upload: drop your clips, up to 3 minutes in total.\n"
        "2. Caption: fix any word and pick a style.\n"
        "3. Export: download your video and post it.\n\n"
        "Coming soon in V2: full videos with motion graphics and color grading. No editor to hire.\n\n"
        f"Make your first video: {studio_url}\n\n"
        "Stuck? Just reply to this email.\n\n"
        "The Sublimer team\n"
    )
    banner_url = studio_url.rsplit("/", 1)[0] + BANNER_PATH
    steps = (
        _step("upload", "Drop your clips. Up to 3 minutes in total.")
        + _step("caption", "Fix any word, pick a style.")
        + _step("export", "Download your video and post it.")
    )
    html = f"""<!doctype html>
<html><head><meta charset="utf-8"></head><body style="margin:0;background:#000000">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#000000"><tr><td align="center" style="padding:20px 12px">
<table role="presentation" width="520" cellspacing="0" cellpadding="0" style="width:100%;max-width:520px;background:#0a0a0c;border-radius:18px;overflow:hidden">
<tr><td><img src="{escape(banner_url)}" width="520" alt="Welcome to Sublimer. Your studio is ready." style="display:block;width:100%;height:auto;border:0;color:#f5f5f7;font-family:{MONO};font-size:16px"></td></tr>
<tr><td style="padding:8px 34px 18px;font-family:{MONO};font-size:14px;line-height:1.6;color:#f5f5f7">{hello}<br><span style="color:#8a888f">your first video is three commands away.</span></td></tr>
<tr><td style="padding:0 34px"><table role="presentation" width="100%" cellspacing="0" cellpadding="0">{steps}
<tr><td style="padding:14px 16px;border:1px dashed #4a494f;border-radius:10px;font-family:{MONO}"><div style="font-size:14px;font-weight:700;color:#f5f5f7">v2 <span style="color:#eb4d64">[coming soon]</span></div><div style="padding-top:4px;font-size:13px;line-height:1.6;color:#8a888f"># full videos with motion graphics and color grading. no editor to hire.</div></td></tr></table></td></tr>
<tr><td style="padding:14px 34px 0"><a href="{escape(studio_url)}" style="display:block;text-align:center;background:#f5f5f7;color:#0b0b0d;text-decoration:none;font-family:{MONO};font-weight:700;font-size:16px;padding:17px;border-radius:10px"><span style="color:#eb4d64">&#10095;</span> make my first video</a></td></tr>
<tr><td style="padding:22px 34px 26px;text-align:center;font-family:{MONO};font-size:11px;line-height:2;color:#6c6b72">en &middot; de &middot; fr &middot; es &middot; it &middot; nl<br># stuck? just reply to this email</td></tr>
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
