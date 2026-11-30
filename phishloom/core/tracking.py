from __future__ import annotations

import json
import secrets
import uuid
from datetime import datetime, timezone
from typing import Any

import aiosqlite

from phishloom.db.models import ChannelCode, EventType


def generate_token(campaign_id: str, target_id: str, channel: ChannelCode) -> str:
    camp_short = campaign_id.replace("-", "")[:6]
    target_short = target_id.replace("-", "")[:6]
    rand = secrets.token_hex(4)
    return f"{camp_short}-{target_short}-{channel.value}-{rand}"


async def create_token(
    db: aiosqlite.Connection,
    campaign_id: str,
    target_id: str,
    channel: ChannelCode,
    payload_url: str | None = None,
) -> str:
    token = generate_token(campaign_id, target_id, channel)
    now = datetime.now(timezone.utc).isoformat()
    await db.execute(
        """INSERT OR IGNORE INTO tokens (token, campaign_id, target_id, channel, payload_url, created_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (token, campaign_id, target_id, channel.value, payload_url, now),
    )
    await db.commit()
    return token


async def resolve_token(
    db: aiosqlite.Connection, token: str
) -> dict[str, Any] | None:
    async with db.execute(
        "SELECT * FROM tokens WHERE token = ?", (token,)
    ) as cur:
        row = await cur.fetchone()
    if not row:
        return None
    return dict(row)


async def record_event(
    db: aiosqlite.Connection,
    token: str,
    event_type: EventType,
    source_ip: str | None = None,
    user_agent: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> str:
    token_row = await resolve_token(db, token)
    if not token_row:
        raise ValueError(f"Unknown token: {token}")

    event_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()

    await db.execute(
        """INSERT INTO events
           (id, token, campaign_id, target_id, event_type, channel, timestamp, source_ip, user_agent, metadata)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            event_id,
            token,
            token_row["campaign_id"],
            token_row["target_id"],
            event_type.value,
            token_row["channel"],
            now,
            source_ip,
            user_agent,
            json.dumps(metadata or {}),
        ),
    )
    await db.commit()
    return event_id


async def get_target_events(
    db: aiosqlite.Connection, campaign_id: str, target_id: str
) -> list[dict[str, Any]]:
    async with db.execute(
        """SELECT * FROM events
           WHERE campaign_id = ? AND target_id = ?
           ORDER BY timestamp ASC""",
        (campaign_id, target_id),
    ) as cur:
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


async def get_campaign_events(
    db: aiosqlite.Connection, campaign_id: str
) -> list[dict[str, Any]]:
    async with db.execute(
        "SELECT * FROM events WHERE campaign_id = ? ORDER BY timestamp ASC",
        (campaign_id,),
    ) as cur:
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


async def record_submission(
    db: aiosqlite.Connection,
    token: str,
    username: str | None,
    password: str | None,
    otp: str | None = None,
    form_fields: dict[str, Any] | None = None,
    browser_fingerprint: dict[str, Any] | None = None,
    geo: dict[str, Any] | None = None,
    time_on_page: int | None = None,
    source_ip: str | None = None,
    user_agent: str | None = None,
    referrer: str | None = None,
) -> str:
    token_row = await resolve_token(db, token)
    if not token_row:
        raise ValueError(f"Unknown token: {token}")

    sub_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()

    await db.execute(
        """INSERT INTO submissions
           (id, token, campaign_id, target_id, username, password, otp,
            form_fields, browser_fingerprint, geo, time_on_page,
            source_ip, user_agent, referrer, timestamp)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            sub_id,
            token,
            token_row["campaign_id"],
            token_row["target_id"],
            username,
            password,
            otp,
            json.dumps(form_fields or {}),
            json.dumps(browser_fingerprint or {}),
            json.dumps(geo or {}),
            time_on_page,
            source_ip,
            user_agent,
            referrer,
            now,
        ),
    )

    await record_event(
        db, token, EventType.CRED_SUBMITTED,
        source_ip=source_ip, user_agent=user_agent,
        metadata={"has_password": bool(password), "has_otp": bool(otp)},
    )
    return sub_id
