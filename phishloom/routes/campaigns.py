from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

import aiosqlite
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query

from phishloom.core import campaign as campaign_core
from phishloom.core.tracking import get_campaign_events
from phishloom.deps import get_db_conn, get_resources, AppResources, verify_api_key
from phishloom.db.models import (
    CampaignCreate,
    CampaignMetrics,
    CampaignStatus,
    EventType,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/campaigns",
    tags=["campaigns"],
    dependencies=[Depends(verify_api_key)],
)

# ---------------------------------------------------------------------------
# Module registry
# ---------------------------------------------------------------------------

from phishloom.modules.base import ArmResult
from phishloom.modules.credential_harvest import CredentialHarvestModule
from phishloom.modules.quishing import QuishingModule
from phishloom.modules.aitm_mfa import AitmMfaModule
from phishloom.modules.multistage import MultistageModule

MODULE_REGISTRY: dict[str, Any] = {
    "credential_harvest": CredentialHarvestModule(),
    "quishing": QuishingModule(),
    "aitm_mfa": AitmMfaModule(),
    "multistage": MultistageModule(),
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _compute_metrics(
    db: aiosqlite.Connection,
    campaign_id: str,
) -> CampaignMetrics:
    """Derive CampaignMetrics by counting distinct targets per event_type."""

    async with db.execute(
        "SELECT COUNT(DISTINCT target_id) FROM campaign_targets WHERE campaign_id = ?",
        (campaign_id,),
    ) as cur:
        row = await cur.fetchone()
    total = (row[0] if row else 0) or 0

    async with db.execute(
        """SELECT event_type, COUNT(DISTINCT target_id) as cnt
           FROM events
           WHERE campaign_id = ?
           GROUP BY event_type""",
        (campaign_id,),
    ) as cur:
        counts: dict[str, int] = {r["event_type"]: r["cnt"] for r in await cur.fetchall()}

    return CampaignMetrics(
        total_targets=total,
        emails_sent=counts.get(EventType.EMAIL_SENT.value, 0),
        emails_opened=counts.get(EventType.PIXEL_OPENED.value, 0)
                      + counts.get(EventType.CSS_OPENED.value, 0),
        untracked_opens=0,  # derived by inference layer; kept 0 here for raw counts
        links_clicked=counts.get(EventType.LINK_CLICKED.value, 0),
        qr_scanned=counts.get(EventType.QR_SCANNED.value, 0),
        attachments_opened=counts.get(EventType.ATTACHMENT_OPENED.value, 0),
        creds_submitted=counts.get(EventType.CRED_SUBMITTED.value, 0),
        sessions_captured=counts.get(EventType.SESSION_CAPTURED.value, 0),
        callbacks_initiated=counts.get(EventType.CALLBACK_INITIATED.value, 0),
        training_acknowledged=counts.get(EventType.TRAINING_ACKNOWLEDGED.value, 0),
        reported=counts.get(EventType.REPORTED.value, 0),
    )


def _require_campaign(campaign: dict[str, Any] | None, campaign_id: str) -> dict[str, Any]:
    if campaign is None:
        raise HTTPException(status_code=404, detail=f"Campaign {campaign_id!r} not found")
    return campaign


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.post("", status_code=201, include_in_schema=False)
@router.post("/", status_code=201)
async def create_campaign(
    body: CampaignCreate,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> dict[str, Any]:
    if body.target_ids:
        async with db.execute("SELECT id FROM targets") as cur:
            known = {row["id"] for row in await cur.fetchall()}
        unknown = [tid for tid in body.target_ids if tid not in known]
        if unknown:
            raise HTTPException(
                status_code=422,
                detail=f"Unknown target id(s): {', '.join(unknown)}",
            )

    campaign_id = await campaign_core.create_campaign(
        db,
        name=body.name,
        scenario_type=body.scenario_type,
        pretext=body.pretext.value,
        config=body.config,
    )

    if body.target_ids:
        await campaign_core.add_targets(db, campaign_id, body.target_ids)

    campaign = await campaign_core.get_campaign(db, campaign_id)
    if campaign is None:
        raise HTTPException(status_code=500, detail="Campaign creation failed unexpectedly")
    return {
        "id": campaign["id"],
        "status": campaign["status"],
        "created_at": campaign["created_at"],
        "targets": len(body.target_ids),
    }


@router.get("", include_in_schema=False)
@router.get("/")
async def list_campaigns(
    status: str | None = Query(default=None),
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> list[dict[str, Any]]:
    return await campaign_core.list_campaigns(db, status=status)


@router.get("/{campaign_id}")
async def get_campaign(
    campaign_id: str,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> dict[str, Any]:
    campaign = _require_campaign(
        await campaign_core.get_campaign(db, campaign_id), campaign_id
    )
    metrics = await _compute_metrics(db, campaign_id)
    campaign["metrics"] = metrics.model_dump()
    return campaign


@router.post("/{campaign_id}/arm")
async def arm_campaign(
    campaign_id: str,
    db: aiosqlite.Connection = Depends(get_db_conn),
    resources: AppResources = Depends(get_resources),
) -> dict[str, Any]:
    campaign = _require_campaign(
        await campaign_core.get_campaign(db, campaign_id), campaign_id
    )

    if campaign["status"] not in (CampaignStatus.DRAFT.value, CampaignStatus.ARMED.value):
        raise HTTPException(
            status_code=409,
            detail=f"Campaign is {campaign['status']!r} — can only arm a DRAFT or re-arm an ARMED campaign",
        )

    scenario_type = campaign["scenario_type"]
    module = MODULE_REGISTRY.get(scenario_type)
    if module is None:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown scenario_type: {scenario_type!r}",
        )

    targets = await campaign_core.get_campaign_targets(db, campaign_id)
    if not targets:
        raise HTTPException(status_code=422, detail="No targets assigned to campaign")

    try:
        arm_result = await module.arm(campaign, targets, campaign["config"], db, resources)
    except Exception as exc:
        logger.exception("arm() failed for campaign %s", campaign_id)
        if isinstance(exc, httpx.HTTPError):
            detail = f"GoPhish unreachable: {exc}"
        else:
            detail = f"arm() failed ({type(exc).__name__}): {exc}"
        raise HTTPException(status_code=502, detail=detail) from exc

    # Persist gophish IDs and module extra state back into config for launch/teardown
    if isinstance(arm_result, ArmResult) and arm_result.success:
        updated_config = {
            **campaign["config"],
            "gophish_ids": arm_result.gophish_ids,
            "arm_extra": arm_result.extra,
        }
        await db.execute(
            "UPDATE campaigns SET config = ? WHERE id = ?",
            (json.dumps(updated_config), campaign_id),
        )
        await db.commit()
    elif isinstance(arm_result, ArmResult) and not arm_result.success:
        # Do not promote a campaign to ARMED when provisioning failed —
        # the operator must fix the cause and re-arm.
        raise HTTPException(
            status_code=502,
            detail=f"arm() failed: {arm_result.error or 'unknown error'}",
        )

    await campaign_core.set_status(db, campaign_id, CampaignStatus.ARMED)

    return {
        "campaign_id": campaign_id,
        "status": CampaignStatus.ARMED.value,
        "arm_result": arm_result,
    }


@router.post("/{campaign_id}/launch")
async def launch_campaign(
    campaign_id: str,
    db: aiosqlite.Connection = Depends(get_db_conn),
    resources: AppResources = Depends(get_resources),
) -> dict[str, Any]:
    campaign = _require_campaign(
        await campaign_core.get_campaign(db, campaign_id), campaign_id
    )

    if campaign["status"] != CampaignStatus.ARMED.value:
        raise HTTPException(
            status_code=409,
            detail=f"Campaign must be ARMED before launching (currently {campaign['status']!r})",
        )

    scenario_type = campaign["scenario_type"]
    module = MODULE_REGISTRY.get(scenario_type)
    if module is None:
        raise HTTPException(status_code=422, detail=f"Unknown scenario_type: {scenario_type!r}")

    arm_result = ArmResult(
        success=True,
        gophish_ids=campaign["config"].get("gophish_ids") or {},
        extra=campaign["config"].get("arm_extra") or {},
    )

    try:
        await module.launch(campaign, arm_result, db, resources)
    except Exception as exc:
        logger.exception("launch() failed for campaign %s", campaign_id)
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    await campaign_core.set_status(db, campaign_id, CampaignStatus.ACTIVE)

    return {
        "campaign_id": campaign_id,
        "status": CampaignStatus.ACTIVE.value,
        "launched_at": _now_iso(),
    }


@router.post("/{campaign_id}/close")
async def close_campaign(
    campaign_id: str,
    db: aiosqlite.Connection = Depends(get_db_conn),
    resources: AppResources = Depends(get_resources),
) -> dict[str, Any]:
    campaign = _require_campaign(
        await campaign_core.get_campaign(db, campaign_id), campaign_id
    )

    if campaign["status"] == CampaignStatus.CLOSED.value:
        raise HTTPException(status_code=409, detail="Campaign is already CLOSED")

    scenario_type = campaign["scenario_type"]
    module = MODULE_REGISTRY.get(scenario_type)
    if module is not None:
        try:
            arm_result = ArmResult(
                success=True,
                gophish_ids=campaign["config"].get("gophish_ids") or {},
                extra=campaign["config"].get("arm_extra") or {},
            )
            await module.teardown(campaign, arm_result, db, resources)
        except Exception:
            logger.exception("teardown() failed for campaign %s — closing anyway", campaign_id)

    await campaign_core.set_status(db, campaign_id, CampaignStatus.CLOSED)

    return {
        "campaign_id": campaign_id,
        "status": CampaignStatus.CLOSED.value,
        "closed_at": _now_iso(),
    }


@router.get("/{campaign_id}/events")
async def list_campaign_events(
    campaign_id: str,
    target_id: str | None = Query(default=None),
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> list[dict[str, Any]]:
    _require_campaign(
        await campaign_core.get_campaign(db, campaign_id), campaign_id
    )

    if target_id:
        async with db.execute(
            """SELECT * FROM events
               WHERE campaign_id = ? AND target_id = ?
               ORDER BY timestamp ASC""",
            (campaign_id, target_id),
        ) as cur:
            rows = [dict(r) for r in await cur.fetchall()]
    else:
        rows = await get_campaign_events(db, campaign_id)

    return rows


@router.get("/{campaign_id}/metrics")
async def get_campaign_metrics(
    campaign_id: str,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> dict[str, Any]:
    _require_campaign(
        await campaign_core.get_campaign(db, campaign_id), campaign_id
    )
    metrics = await _compute_metrics(db, campaign_id)
    return metrics.model_dump()
