from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

import aiosqlite

from phishloom.db.models import CampaignStatus, ScenarioType


async def create_campaign(
    db: aiosqlite.Connection,
    name: str,
    scenario_type: ScenarioType,
    pretext: str,
    config: dict[str, Any],
) -> str:
    campaign_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    await db.execute(
        """INSERT INTO campaigns (id, name, scenario_type, pretext, status, config, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (campaign_id, name, scenario_type.value, pretext, CampaignStatus.DRAFT.value,
         json.dumps(config), now),
    )
    await db.commit()
    return campaign_id


async def get_campaign(
    db: aiosqlite.Connection, campaign_id: str
) -> dict[str, Any] | None:
    async with db.execute(
        "SELECT * FROM campaigns WHERE id = ?", (campaign_id,)
    ) as cur:
        row = await cur.fetchone()
    if not row:
        return None
    d = dict(row)
    d["config"] = json.loads(d["config"])
    return d


async def list_campaigns(
    db: aiosqlite.Connection, status: str | None = None
) -> list[dict[str, Any]]:
    if status:
        async with db.execute(
            "SELECT * FROM campaigns WHERE status = ? ORDER BY created_at DESC", (status,)
        ) as cur:
            rows = await cur.fetchall()
    else:
        async with db.execute(
            "SELECT * FROM campaigns ORDER BY created_at DESC"
        ) as cur:
            rows = await cur.fetchall()
    result = []
    for r in rows:
        d = dict(r)
        d["config"] = json.loads(d["config"])
        result.append(d)
    return result


async def set_status(
    db: aiosqlite.Connection,
    campaign_id: str,
    status: CampaignStatus,
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    ts_col = {
        CampaignStatus.ARMED: "armed_at",
        CampaignStatus.ACTIVE: "launched_at",
        CampaignStatus.CLOSED: "closed_at",
    }.get(status)

    if ts_col:
        await db.execute(
            f"UPDATE campaigns SET status = ?, {ts_col} = ? WHERE id = ?",
            (status.value, now, campaign_id),
        )
    else:
        await db.execute(
            "UPDATE campaigns SET status = ? WHERE id = ?",
            (status.value, campaign_id),
        )
    await db.commit()


async def add_targets(
    db: aiosqlite.Connection,
    campaign_id: str,
    target_ids: list[str],
) -> None:
    rows = [(campaign_id, tid, "pending") for tid in target_ids]
    await db.executemany(
        "INSERT OR IGNORE INTO campaign_targets (campaign_id, target_id, status) VALUES (?, ?, ?)",
        rows,
    )
    await db.commit()


async def get_campaign_targets(
    db: aiosqlite.Connection, campaign_id: str
) -> list[dict[str, Any]]:
    async with db.execute(
        """SELECT t.*, ct.status as engagement_status
           FROM targets t
           JOIN campaign_targets ct ON t.id = ct.target_id
           WHERE ct.campaign_id = ?""",
        (campaign_id,),
    ) as cur:
        rows = await cur.fetchall()
    result = []
    for r in rows:
        d = dict(r)
        d["tags"] = json.loads(d.get("tags") or "[]")
        result.append(d)
    return result


async def upsert_target(
    db: aiosqlite.Connection,
    email: str,
    first_name: str | None = None,
    last_name: str | None = None,
    position: str | None = None,
    department: str | None = None,
    segment: str | None = None,
    tags: list[str] | None = None,
) -> str:
    async with db.execute("SELECT id FROM targets WHERE email = ?", (email,)) as cur:
        row = await cur.fetchone()

    if row:
        target_id = row["id"]
        await db.execute(
            """UPDATE targets SET first_name=?, last_name=?, position=?, department=?, segment=?, tags=?
               WHERE id=?""",
            (first_name, last_name, position, department, segment,
             json.dumps(tags or []), target_id),
        )
    else:
        target_id = str(uuid.uuid4())
        await db.execute(
            """INSERT INTO targets (id, email, first_name, last_name, position, department, segment, tags)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (target_id, email, first_name, last_name, position, department, segment,
             json.dumps(tags or [])),
        )
    await db.commit()
    return target_id
