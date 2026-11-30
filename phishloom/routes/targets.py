from __future__ import annotations

import csv
import io
import json
import logging
from typing import Any

import aiosqlite
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile

from phishloom.core import campaign as campaign_core
from phishloom.deps import get_db_conn, verify_api_key

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/targets", tags=["targets"], dependencies=[Depends(verify_api_key)])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_tags(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [t.strip() for t in raw.split(",") if t.strip()]


async def _get_target(db: aiosqlite.Connection, target_id: str) -> dict[str, Any] | None:
    async with db.execute("SELECT * FROM targets WHERE id = ?", (target_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        return None
    d = dict(row)
    d["tags"] = json.loads(d.get("tags") or "[]")
    return d


async def _target_in_active_campaign(db: aiosqlite.Connection, target_id: str) -> bool:
    """Return True if the target belongs to any non-CLOSED campaign."""
    async with db.execute(
        """SELECT c.status
           FROM campaign_targets ct
           JOIN campaigns c ON ct.campaign_id = c.id
           WHERE ct.target_id = ? AND c.status != 'closed'""",
        (target_id,),
    ) as cur:
        row = await cur.fetchone()
    return row is not None


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.post("/import", status_code=200)
async def import_targets_csv(
    file: UploadFile = File(...),
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> dict[str, Any]:
    """Bulk-import targets from a CSV file.

    Expected columns (all optional except *email*):
        email, first_name, last_name, position, department, segment, tags, campaign_id
    """
    raw_bytes = await file.read()
    try:
        text = raw_bytes.decode("utf-8-sig")  # handle BOM
    except UnicodeDecodeError:
        text = raw_bytes.decode("latin-1")

    reader = csv.DictReader(io.StringIO(text))
    imported = 0
    errors: list[str] = []

    # Group target_ids by campaign_id so we can batch-add after all upserts
    campaign_targets: dict[str, list[str]] = {}

    for lineno, row in enumerate(reader, start=2):  # row 1 = header
        email = (row.get("email") or "").strip().lower()
        if not email:
            errors.append(f"Line {lineno}: missing email — skipped")
            continue

        try:
            target_id = await campaign_core.upsert_target(
                db,
                email=email,
                first_name=(row.get("first_name") or "").strip() or None,
                last_name=(row.get("last_name") or "").strip() or None,
                position=(row.get("position") or "").strip() or None,
                department=(row.get("department") or "").strip() or None,
                segment=(row.get("segment") or "").strip() or None,
                tags=_parse_tags(row.get("tags")),
            )
        except Exception as exc:
            errors.append(f"Line {lineno} ({email}): {exc}")
            continue

        campaign_id = (row.get("campaign_id") or "").strip()
        if campaign_id:
            campaign_targets.setdefault(campaign_id, []).append(target_id)

        imported += 1

    # Assign targets to campaigns
    for campaign_id, target_ids in campaign_targets.items():
        campaign = await campaign_core.get_campaign(db, campaign_id)
        if campaign is None:
            errors.append(f"Campaign {campaign_id!r} not found — targets not assigned")
            continue
        try:
            await campaign_core.add_targets(db, campaign_id, target_ids)
        except Exception as exc:
            errors.append(f"Failed to add targets to campaign {campaign_id}: {exc}")

    return {"imported": imported, "errors": errors}


@router.get("", include_in_schema=False)
@router.get("/")
async def list_targets(
    campaign_id: str | None = Query(default=None),
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> list[dict[str, Any]]:
    if campaign_id:
        async with db.execute(
            """SELECT t.*, ct.status AS engagement_status
               FROM targets t
               JOIN campaign_targets ct ON t.id = ct.target_id
               WHERE ct.campaign_id = ?
               ORDER BY t.email ASC""",
            (campaign_id,),
        ) as cur:
            rows = await cur.fetchall()
    else:
        async with db.execute("SELECT * FROM targets ORDER BY email ASC") as cur:
            rows = await cur.fetchall()
    result = []
    for r in rows:
        d = dict(r)
        d["tags"] = json.loads(d.get("tags") or "[]")
        result.append(d)
    return result


@router.get("/{target_id}")
async def get_target(
    target_id: str,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> dict[str, Any]:
    target = await _get_target(db, target_id)
    if target is None:
        raise HTTPException(status_code=404, detail=f"Target {target_id!r} not found")
    return target


@router.delete("/{target_id}", status_code=204)
async def delete_target(
    target_id: str,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> None:
    target = await _get_target(db, target_id)
    if target is None:
        raise HTTPException(status_code=404, detail=f"Target {target_id!r} not found")

    if await _target_in_active_campaign(db, target_id):
        raise HTTPException(
            status_code=409,
            detail="Target is part of an active campaign — close the campaign first",
        )

    await db.execute("DELETE FROM campaign_targets WHERE target_id = ?", (target_id,))
    await db.execute("DELETE FROM targets WHERE id = ?", (target_id,))
    await db.commit()
