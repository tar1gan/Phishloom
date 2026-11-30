from __future__ import annotations

import csv
import io
import json
from typing import Any

import aiosqlite

from phishloom.core.inference import (
    compute_open_status,
    first_event_time,
    has_event,
)
from phishloom.db.models import EventType, OpenStatus


async def build_campaign_export(
    db: aiosqlite.Connection, campaign_id: str
) -> list[dict[str, Any]]:
    async with db.execute(
        """SELECT t.id, t.email, t.first_name, t.last_name, t.department, t.position,
                  ct.status as engagement_status
           FROM targets t
           JOIN campaign_targets ct ON t.id = ct.target_id
           WHERE ct.campaign_id = ?""",
        (campaign_id,),
    ) as cur:
        targets = [dict(r) for r in await cur.fetchall()]

    rows = []
    for tgt in targets:
        tid = tgt["id"]

        async with db.execute(
            "SELECT * FROM events WHERE campaign_id = ? AND target_id = ? ORDER BY timestamp ASC",
            (campaign_id, tid),
        ) as cur:
            events = [dict(r) for r in await cur.fetchall()]

        async with db.execute(
            "SELECT * FROM submissions WHERE campaign_id = ? AND target_id = ? ORDER BY timestamp ASC LIMIT 1",
            (campaign_id, tid),
        ) as cur:
            sub_row = await cur.fetchone()
        sub = dict(sub_row) if sub_row else {}

        open_status = compute_open_status(events)

        geo = json.loads(sub.get("geo") or "{}") if sub else {}
        bf = json.loads(sub.get("browser_fingerprint") or "{}") if sub else {}

        rows.append({
            "target_email": tgt["email"],
            "target_name": f"{tgt['first_name'] or ''} {tgt['last_name'] or ''}".strip(),
            "department": tgt["department"] or "",
            "position": tgt["position"] or "",
            "email_sent_at": first_event_time(events, EventType.EMAIL_SENT.value) or "",
            "open_status": open_status.value,
            "email_opened_at": first_event_time(events, EventType.PIXEL_OPENED.value) or "",
            "untracked_open": open_status == OpenStatus.UNTRACKED_OPEN,
            "link_clicked_at": first_event_time(events, EventType.LINK_CLICKED.value) or "",
            "qr_scanned_at": first_event_time(events, EventType.QR_SCANNED.value) or "",
            "attachment_opened_at": first_event_time(events, EventType.ATTACHMENT_OPENED.value) or "",
            "submitted_at": sub.get("timestamp") or "",
            "captured_username": sub.get("username") or "",
            "captured_password": sub.get("password") or "",
            "captured_otp": sub.get("otp") or "",
            "time_on_page_sec": sub.get("time_on_page") or "",
            "source_ip": sub.get("source_ip") or (
                next((e["source_ip"] for e in events if e["source_ip"]), "")
            ),
            "user_agent": sub.get("user_agent") or (
                next((e["user_agent"] for e in events if e["user_agent"]), "")
            ),
            "browser_lang": bf.get("language") or "",
            "geo_location": f"{geo.get('city', '')}, {geo.get('country', '')}".strip(", "),
            "training_acknowledged": has_event(events, EventType.TRAINING_ACKNOWLEDGED.value),
            "training_acknowledged_at": first_event_time(events, EventType.TRAINING_ACKNOWLEDGED.value) or "",
            "reported_phish": has_event(events, EventType.REPORTED.value),
            "reported_at": first_event_time(events, EventType.REPORTED.value) or "",
        })

    return rows


def rows_to_csv(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return ""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()
