from __future__ import annotations

import logging

import aiosqlite
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from phishloom.core import campaign as campaign_core
from phishloom.core.export import build_campaign_export, rows_to_csv
from phishloom.deps import get_db_conn, verify_api_key

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["export"], dependencies=[Depends(verify_api_key)])


@router.get("/campaigns/{campaign_id}/export/csv")
async def export_campaign_csv(
    campaign_id: str,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> Response:
    """Export all campaign results to CSV."""
    campaign = await campaign_core.get_campaign(db, campaign_id)
    if campaign is None:
        raise HTTPException(status_code=404, detail=f"Campaign {campaign_id!r} not found")

    try:
        rows = await build_campaign_export(db, campaign_id)
    except Exception as exc:
        logger.exception("Failed to build export for campaign %s", campaign_id)
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    csv_content = rows_to_csv(rows)

    filename = f"{campaign_id}_results.csv"
    return Response(
        content=csv_content.encode("utf-8"),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Type": "text/csv; charset=utf-8",
        },
    )
