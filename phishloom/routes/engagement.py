from __future__ import annotations

import io
import json
import logging
import zipfile
from datetime import datetime, timezone
from typing import Any

import aiosqlite
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from phishloom.core import campaign as campaign_core
from phishloom.core.export import build_campaign_export, rows_to_csv
from phishloom.db.models import CampaignStatus
from phishloom.deps import AppResources, get_db_conn, get_resources, verify_api_key

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["engagement"], dependencies=[Depends(verify_api_key)])


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Emergency Stop
# ---------------------------------------------------------------------------

@router.post("/campaigns/{campaign_id}/emergency-stop")
async def emergency_stop(
    campaign_id: str,
    db: aiosqlite.Connection = Depends(get_db_conn),
    resources: AppResources = Depends(get_resources),
) -> dict[str, Any]:
    """Immediate kill-switch — teardown all infra and mark campaign CLOSED."""
    campaign = await campaign_core.get_campaign(db, campaign_id)
    if campaign is None:
        raise HTTPException(status_code=404, detail=f"Campaign {campaign_id!r} not found")

    if campaign["status"] == CampaignStatus.CLOSED.value:
        return {"campaign_id": campaign_id, "status": "already_closed"}

    teardown_errors: list[str] = []

    # Attempt module teardown (Evilginx disable phishlet / GoPhish complete)
    from phishloom.modules.base import ArmResult
    from phishloom.routes.campaigns import MODULE_REGISTRY
    module = MODULE_REGISTRY.get(campaign["scenario_type"])
    if module is not None:
        try:
            arm_result = ArmResult(
                success=True,
                gophish_ids=campaign["config"].get("gophish_ids") or {},
                extra=campaign["config"].get("arm_extra") or {},
            )
            await module.teardown(campaign, arm_result, db, resources)
        except Exception as exc:
            msg = f"teardown() partial failure: {exc}"
            teardown_errors.append(msg)
            logger.warning("emergency_stop teardown error campaign=%s: %s", campaign_id, msg)

    await campaign_core.set_status(db, campaign_id, CampaignStatus.CLOSED)

    logger.info("emergency_stop campaign=%s at=%s", campaign_id, _now_iso())

    return {
        "campaign_id": campaign_id,
        "status": CampaignStatus.CLOSED.value,
        "stopped_at": _now_iso(),
        "teardown_errors": teardown_errors,
    }


# ---------------------------------------------------------------------------
# Evidence Package
# ---------------------------------------------------------------------------

async def _build_timeline(db: aiosqlite.Connection, campaign_id: str) -> str:
    async with db.execute(
        """SELECT e.timestamp, t.email, e.event_type, e.source_ip, e.user_agent
           FROM events e
           JOIN targets t ON e.target_id = t.id
           WHERE e.campaign_id = ?
           ORDER BY e.timestamp ASC""",
        (campaign_id,),
    ) as cur:
        rows = [dict(r) for r in await cur.fetchall()]

    lines = ["# Event Timeline\n", f"Campaign: {campaign_id}\n", f"Generated: {_now_iso()}\n\n"]
    for r in rows:
        lines.append(
            f"[{r['timestamp']}] {r['event_type']:30s} | {r['email']:40s} | {r['source_ip'] or 'n/a'}\n"
        )
    return "".join(lines)


async def _build_submissions_json(db: aiosqlite.Connection, campaign_id: str) -> str:
    async with db.execute(
        """SELECT s.*, t.email,
                  TRIM(COALESCE(t.first_name,'') || ' ' || COALESCE(t.last_name,'')) AS target_name
           FROM submissions s
           JOIN targets t ON s.target_id = t.id
           WHERE s.campaign_id = ?
           ORDER BY s.timestamp ASC""",
        (campaign_id,),
    ) as cur:
        rows = [dict(r) for r in await cur.fetchall()]
    return json.dumps(rows, indent=2, default=str)


@router.get("/campaigns/{campaign_id}/evidence")
async def download_evidence(
    campaign_id: str,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> Response:
    """Download a ZIP evidence package: CSV results + events JSON + submissions JSON + timeline."""
    campaign = await campaign_core.get_campaign(db, campaign_id)
    if campaign is None:
        raise HTTPException(status_code=404, detail=f"Campaign {campaign_id!r} not found")

    try:
        csv_rows = await build_campaign_export(db, campaign_id)
        csv_content = rows_to_csv(csv_rows)

        async with db.execute(
            "SELECT * FROM events WHERE campaign_id = ? ORDER BY timestamp ASC",
            (campaign_id,),
        ) as cur:
            events = [dict(r) for r in await cur.fetchall()]

        submissions_json = await _build_submissions_json(db, campaign_id)
        timeline_md = await _build_timeline(db, campaign_id)
        campaign_json = json.dumps(dict(campaign), indent=2, default=str)

    except Exception as exc:
        logger.exception("evidence build failed for campaign %s", campaign_id)
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{campaign_id}/results.csv", csv_content)
        zf.writestr(f"{campaign_id}/events.json", json.dumps(events, indent=2, default=str))
        zf.writestr(f"{campaign_id}/submissions.json", submissions_json)
        zf.writestr(f"{campaign_id}/timeline.txt", timeline_md)
        zf.writestr(f"{campaign_id}/campaign.json", campaign_json)
    buf.seek(0)

    filename = f"evidence_{campaign_id}.zip"
    return Response(
        content=buf.read(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---------------------------------------------------------------------------
# Pre-Engagement Checklist
# ---------------------------------------------------------------------------

_CHECKLIST: list[dict[str, Any]] = [
    {"id": "scope",        "category": "Legal",        "item": "Signed SOW / Rules of Engagement received"},
    {"id": "domain",       "category": "Legal",        "item": "Target domain(s) and IP ranges documented in writing"},
    {"id": "timeline",     "category": "Legal",        "item": "Engagement window (start/end datetime) confirmed"},
    {"id": "exfil_limit",  "category": "Legal",        "item": "Data retention and destruction terms agreed"},
    {"id": "dns",          "category": "Infrastructure","item": "Phishing domain registered, SPF/DKIM/DMARC configured"},
    {"id": "ssl",          "category": "Infrastructure","item": "TLS certificate valid (Let's Encrypt / commercial)"},
    {"id": "gophish",      "category": "Infrastructure","item": "GoPhish instance reachable, API key set in .env"},
    {"id": "evilginx",     "category": "Infrastructure","item": "Evilginx running (if AitM scenario), phishlet loaded"},
    {"id": "smtp",         "category": "Infrastructure","item": "SMTP relay tested — test email delivered to controlled inbox"},
    {"id": "tracking_url", "category": "Infrastructure","item": "TRACKING_BASE_URL set to public-facing HTTPS URL"},
    {"id": "targets_csv",  "category": "Campaign",     "item": "Target list imported and verified (no out-of-scope emails)"},
    {"id": "templates",    "category": "Campaign",     "item": "Email templates reviewed for typos and locale accuracy"},
    {"id": "landing",      "category": "Campaign",     "item": "Landing page renders correctly on mobile + desktop"},
    {"id": "training",     "category": "Campaign",     "item": "Training awareness page reviewed for tone and accuracy"},
    {"id": "test_hit",     "category": "Campaign",     "item": "Full test run to operator-controlled target — all events recorded"},
    {"id": "csv_export",   "category": "Campaign",     "item": "CSV export verified — all columns present"},
    {"id": "kill_switch",  "category": "OPSEC",        "item": "Emergency-stop endpoint tested — confirm campaign closes cleanly"},
    {"id": "log_rotation", "category": "OPSEC",        "item": "Server logs rotation configured — no PII in plaintext log files"},
    {"id": "infra_cleanup","category": "OPSEC",        "item": "Post-engagement destruction plan documented"},
]


@router.get("/engagement/checklist")
async def get_checklist() -> dict[str, Any]:
    """Return the pre-engagement checklist grouped by category."""
    grouped: dict[str, list[dict]] = {}
    for item in _CHECKLIST:
        grouped.setdefault(item["category"], []).append(
            {"id": item["id"], "item": item["item"]}
        )
    return {
        "total": len(_CHECKLIST),
        "categories": grouped,
        "generated_at": _now_iso(),
    }
