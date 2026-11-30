from __future__ import annotations

import hashlib
import hmac
import json
import logging
from typing import Any

import aiosqlite
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from phishloom.core.tracking import record_event, resolve_token
from phishloom.deps import get_db_conn, get_resources
from phishloom.db.models import EventType

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks"])

# ---------------------------------------------------------------------------
# GoPhish message → Phishloom EventType mapping
# ---------------------------------------------------------------------------
_GOPHISH_EVENT_MAP: dict[str, EventType] = {
    "Email Sent": EventType.EMAIL_SENT,
    "Email Opened": EventType.PIXEL_OPENED,
    "Clicked Link": EventType.LINK_CLICKED,
    "Submitted Data": EventType.CRED_SUBMITTED,
}


async def _find_campaign_by_gophish_id(
    db: aiosqlite.Connection, gophish_campaign_id: int
) -> dict[str, Any] | None:
    """Look up the Phishloom campaign by its stored gophish_campaign_id column."""
    async with db.execute(
        "SELECT id, config FROM campaigns WHERE gophish_campaign_id = ?",
        (gophish_campaign_id,),
    ) as cur:
        row = await cur.fetchone()
    if not row:
        return None
    try:
        config = json.loads(row["config"] or "{}")
    except (json.JSONDecodeError, TypeError):
        config = {}
    return {"campaign_id": row["id"], "config": config}


async def _find_token_for_target_email(
    db: aiosqlite.Connection, campaign_id: str, email: str
) -> str | None:
    """Find a tracking token for the given email + campaign combination."""
    async with db.execute(
        """SELECT tk.token
           FROM tokens tk
           JOIN targets t ON tk.target_id = t.id
           WHERE tk.campaign_id = ? AND LOWER(t.email) = LOWER(?)
           LIMIT 1""",
        (campaign_id, email),
    ) as cur:
        row = await cur.fetchone()
    return row["token"] if row else None


@router.post("/gophish")
async def receive_gophish_webhook(
    request: Request,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> dict[str, str]:
    """Receive GoPhish webhook events and translate them into Phishloom events."""
    body = await request.body()

    # Verify HMAC-SHA256 signature when GoPhish webhook secret is configured.
    # Set GOPHISH_WEBHOOK_SECRET env var to match the secret in GoPhish webhook settings.
    webhook_secret = get_resources().secret_key
    sig_header = request.headers.get("X-Gophish-Signature", "")
    if webhook_secret and webhook_secret != "changeme" and sig_header:
        expected = "sha256=" + hmac.new(
            webhook_secret.encode(), body, hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(expected, sig_header):
            raise HTTPException(status_code=401, detail="Invalid webhook signature")

    try:
        payload = json.loads(body)
    except Exception:
        logger.warning("GoPhish webhook received non-JSON body")
        return {"status": "ok"}

    gophish_campaign_id: int | None = payload.get("campaign_id")
    message: str = payload.get("message", "")
    details: dict[str, Any] = payload.get("details") or {}

    event_type = _GOPHISH_EVENT_MAP.get(message)
    if event_type is None:
        logger.debug("GoPhish message %r has no Phishloom mapping — ignoring", message)
        return {"status": "ok"}

    if gophish_campaign_id is None:
        logger.warning("GoPhish webhook missing campaign_id field")
        return {"status": "ok"}

    campaign_info = await _find_campaign_by_gophish_id(db, gophish_campaign_id)
    if campaign_info is None:
        logger.warning(
            "No Phishloom campaign maps to GoPhish campaign_id=%s", gophish_campaign_id
        )
        return {"status": "ok"}

    campaign_id: str = campaign_info["campaign_id"]

    # Extract email from GoPhish details payload
    email: str | None = None
    if isinstance(details, dict):
        email = details.get("email") or details.get("Email")

    source_ip: str | None = details.get("ip") if isinstance(details, dict) else None
    user_agent: str | None = details.get("user-agent") if isinstance(details, dict) else None

    if not email:
        logger.info(
            "GoPhish event %r for campaign %s has no target email — recording without token",
            message,
            campaign_id,
        )
        return {"status": "ok"}

    token = await _find_token_for_target_email(db, campaign_id, email)
    if token is None:
        logger.info(
            "No token found for email %r in campaign %s — skipping event %r",
            email,
            campaign_id,
            message,
        )
        return {"status": "ok"}

    try:
        await record_event(
            db,
            token,
            event_type,
            source_ip=source_ip,
            user_agent=user_agent,
            metadata={"gophish_campaign_id": gophish_campaign_id, "details": details},
        )
        logger.info(
            "Recorded %s event for campaign %s / token %s", event_type.value, campaign_id, token
        )
    except Exception:
        logger.exception(
            "Failed to record GoPhish event %r for token %s", message, token
        )

    return {"status": "ok"}
