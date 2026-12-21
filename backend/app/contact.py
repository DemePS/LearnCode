"""The contact page's own form (open to signed-out visitors too -- see schemas.ContactRequest),
sent as a real email through Resend's HTTP API rather than stored anywhere here. There is no
database table for this on purpose: a message either reaches the inbox it was meant for or it
doesn't, and there is nothing else in this app that would ever read a contact message back."""

from __future__ import annotations

import logging
import os

import httpx
from fastapi import APIRouter, HTTPException

from .schemas import ContactRequest

router = APIRouter(prefix="/api/contact")
_log = logging.getLogger(__name__)

RESEND_API_URL = "https://api.resend.com/emails"
# Resend's own sandbox sender, usable with no domain verification at all -- but it can only deliver
# to the Resend account's own email, so it is a fallback for before learn-code-build.com is verified,
# not a real "from" address visitors should ever see.
_SANDBOX_FROM = "onboarding@resend.dev"
FROM_EMAIL = os.environ.get("CONTACT_FROM_EMAIL") or _SANDBOX_FROM
TO_EMAIL = os.environ.get("CONTACT_TO_EMAIL") or "souleye.deme1902@gmail.com"

TIMEOUT = 10.0


def _api_key() -> str:
    key = os.environ.get("RESEND_API_KEY")
    if not key:
        raise HTTPException(503, "Contact form is not configured yet -- RESEND_API_KEY is unset.")
    return key


@router.post("")
def send_contact(body: ContactRequest) -> dict:
    """Send the visitor's message to TO_EMAIL via Resend, with their own address as reply-to so a
    reply goes straight back to them rather than to FROM_EMAIL."""
    if not body.email.strip() or not body.message.strip():
        raise HTTPException(422, "Both an email address and a message are required.")
    sender_label = f"{body.name.strip()} (via LearnCode contact form)" if body.name.strip() \
        else "LearnCode contact form"
    try:
        response = httpx.post(
            RESEND_API_URL,
            headers={"Authorization": f"Bearer {_api_key()}"},
            json={
                "from": f"LearnCode <{FROM_EMAIL}>",
                "to": [TO_EMAIL],
                "reply_to": body.email.strip(),
                "subject": f"New contact form message from {sender_label}",
                "text": body.message.strip(),
            },
            timeout=TIMEOUT,
        )
    except httpx.HTTPError as e:
        _log.exception("contact form: could not reach Resend")
        raise HTTPException(502, f"Could not reach the email service ({type(e).__name__}).") from e
    if response.status_code >= 400:
        _log.error("contact form: Resend rejected the message: %s %s",
                    response.status_code, response.text[:500])
        raise HTTPException(502, "The email service rejected the message.")
    return {"ok": True}
