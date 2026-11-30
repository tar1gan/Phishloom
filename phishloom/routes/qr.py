from __future__ import annotations

import io
import logging
import zipfile
from typing import Any

import aiosqlite
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from phishloom.core.tracking import create_token, resolve_token
from phishloom.deps import get_db_conn, get_resources, AppResources, verify_api_key
from phishloom.db.models import ChannelCode

try:
    import qrcode
    from qrcode.image.pil import PilImage as _PilImage  # noqa: F401
    _QR_AVAILABLE = True
except ImportError:
    _QR_AVAILABLE = False

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["qr"], dependencies=[Depends(verify_api_key)])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_qr_png(url: str) -> bytes:
    """Render a QR code for *url* and return the PNG bytes."""
    if not _QR_AVAILABLE:
        raise RuntimeError("qrcode package is not installed")
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


async def _get_or_create_qr_token(
    db: aiosqlite.Connection,
    campaign_id: str,
    target_id: str,
    base_url: str,
) -> tuple[str, str]:
    """Return (token, qr_url) — creates a token if one does not exist for QR channel."""
    async with db.execute(
        """SELECT token FROM tokens
           WHERE campaign_id = ? AND target_id = ? AND channel = ?
           LIMIT 1""",
        (campaign_id, target_id, ChannelCode.QR_CODE.value),
    ) as cur:
        row = await cur.fetchone()

    if row:
        token: str = row["token"]
    else:
        qr_url_placeholder = f"{base_url}/t/qr/PLACEHOLDER"
        token = await create_token(
            db,
            campaign_id=campaign_id,
            target_id=target_id,
            channel=ChannelCode.QR_CODE,
            payload_url=qr_url_placeholder,
        )

    qr_url = f"{base_url}/t/qr/{token}"
    return token, qr_url


async def _require_campaign_target(
    db: aiosqlite.Connection, campaign_id: str, target_id: str
) -> None:
    """Raise 404 if the campaign or the target assignment does not exist."""
    async with db.execute(
        "SELECT id FROM campaigns WHERE id = ?", (campaign_id,)
    ) as cur:
        if not await cur.fetchone():
            raise HTTPException(status_code=404, detail=f"Campaign {campaign_id!r} not found")

    async with db.execute(
        "SELECT 1 FROM campaign_targets WHERE campaign_id = ? AND target_id = ?",
        (campaign_id, target_id),
    ) as cur:
        if not await cur.fetchone():
            raise HTTPException(
                status_code=404,
                detail=f"Target {target_id!r} not assigned to campaign {campaign_id!r}",
            )


async def _get_campaign_targets_with_tokens(
    db: aiosqlite.Connection,
    campaign_id: str,
    base_url: str,
) -> list[dict[str, Any]]:
    """Return all QR tokens (creating missing ones) for a campaign's targets."""
    async with db.execute(
        "SELECT target_id FROM campaign_targets WHERE campaign_id = ?",
        (campaign_id,),
    ) as cur:
        rows = await cur.fetchall()

    results: list[dict[str, Any]] = []
    for row in rows:
        target_id: str = row["target_id"]
        token, qr_url = await _get_or_create_qr_token(db, campaign_id, target_id, base_url)
        results.append({
            "target_id": target_id,
            "token": token,
            "qr_url": qr_url,
        })
    return results


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("/campaigns/{campaign_id}/qr/bulk")
async def bulk_qr_zip(
    campaign_id: str,
    db: aiosqlite.Connection = Depends(get_db_conn),
    resources: AppResources = Depends(get_resources),
) -> Response:
    """Generate a ZIP archive of all QR PNG images for a campaign."""
    async with db.execute(
        "SELECT id FROM campaigns WHERE id = ?", (campaign_id,)
    ) as cur:
        if not await cur.fetchone():
            raise HTTPException(status_code=404, detail=f"Campaign {campaign_id!r} not found")

    token_list = await _get_campaign_targets_with_tokens(db, campaign_id, resources.tracking_base_url)

    zip_buf = io.BytesIO()
    errors: list[str] = []

    with zipfile.ZipFile(zip_buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for entry in token_list:
            target_id: str = entry["target_id"]
            token: str = entry["token"]
            qr_url: str = entry["qr_url"]

            try:
                png_bytes = _make_qr_png(qr_url)
                zf.writestr(f"{target_id}_{token}.png", png_bytes)
            except Exception as exc:
                logger.warning("QR generation failed for target %s: %s", target_id, exc)
                errors.append(target_id)

    if errors:
        logger.warning("Bulk QR: %d targets failed to generate: %s", len(errors), errors)

    zip_buf.seek(0)
    filename = f"{campaign_id}_qr_codes.zip"
    return Response(
        content=zip_buf.read(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )



@router.get("/campaigns/{campaign_id}/qr/{target_id}")
async def get_qr_for_target(
    campaign_id: str,
    target_id: str,
    db: aiosqlite.Connection = Depends(get_db_conn),
    resources: AppResources = Depends(get_resources),
) -> Response:
    """Generate (or retrieve) a QR PNG for a specific target."""
    await _require_campaign_target(db, campaign_id, target_id)

    token, qr_url = await _get_or_create_qr_token(
        db, campaign_id, target_id, resources.tracking_base_url
    )

    try:
        png_bytes = _make_qr_png(qr_url)
    except Exception as exc:
        logger.exception("QR generation failed for token %s", token)
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return Response(content=png_bytes, media_type="image/png")


@router.get("/campaigns/{campaign_id}/qr")
async def list_qr_tokens(
    campaign_id: str,
    db: aiosqlite.Connection = Depends(get_db_conn),
    resources: AppResources = Depends(get_resources),
) -> list[dict[str, Any]]:
    """List all QR tokens for a campaign (creates missing ones)."""
    async with db.execute(
        "SELECT id FROM campaigns WHERE id = ?", (campaign_id,)
    ) as cur:
        if not await cur.fetchone():
            raise HTTPException(status_code=404, detail=f"Campaign {campaign_id!r} not found")

    return await _get_campaign_targets_with_tokens(db, campaign_id, resources.tracking_base_url)
