from __future__ import annotations

import json
import logging
import os
from typing import Any

import aiosqlite
from fastapi import APIRouter, Depends, Form, Request, Response
from fastapi.responses import RedirectResponse
from jinja2 import Environment, FileSystemLoader, TemplateNotFound, select_autoescape

from phishloom.core.tracking import record_event, record_submission, resolve_token
from phishloom.deps import get_db_conn, get_resources
from phishloom.db.models import EventType

logger = logging.getLogger(__name__)

router = APIRouter()

# 1x1 transparent GIF
_TRANSPARENT_GIF = (
    b'\x47\x49\x46\x38\x39\x61\x01\x00\x01\x00\x80\x00\x00\xff\xff\xff'
    b'\x00\x00\x00\x21\xf9\x04\x00\x00\x00\x00\x00\x2c\x00\x00\x00\x00'
    b'\x01\x00\x01\x00\x00\x02\x02\x44\x01\x00\x3b'
)

# 1x1 transparent PNG
_TRANSPARENT_PNG = (
    b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00'
    b'\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc'
    b'\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82'
)

_DEFAULT_DATA_DIR = os.environ.get("DATA_DIR", "./data")
_ASSETS_DIR = os.environ.get("ASSETS_DIR", os.path.join(_DEFAULT_DATA_DIR, "assets"))
_QR_DIR = os.environ.get("QR_DIR", os.path.join(_DEFAULT_DATA_DIR, "qr"))

_templates_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "training")
_jinja_env = Environment(
    loader=FileSystemLoader(_templates_dir),
    autoescape=select_autoescape(["html", "xml"]),
)

_NO_CACHE_HEADERS = {
    "Cache-Control": "no-cache, no-store, must-revalidate",
    "Pragma": "no-cache",
    "Expires": "0",
}


def _source_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _user_agent(request: Request) -> str | None:
    return request.headers.get("user-agent")


@router.get("/t/{token}")
async def track_link_click(
    token: str,
    request: Request,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> Response:
    token_row = await resolve_token(db, token)
    if not token_row:
        return Response(status_code=404, content="Not found")

    try:
        await record_event(
            db,
            token,
            EventType.LINK_CLICKED,
            source_ip=_source_ip(request),
            user_agent=_user_agent(request),
        )
    except Exception:
        logger.exception("Failed to record link_clicked for token %s", token)

    payload_url = token_row.get("payload_url") or "/"
    return RedirectResponse(url=payload_url, status_code=302)


@router.get("/t/px/{token}")
async def track_pixel_open(
    token: str,
    request: Request,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> Response:
    try:
        await record_event(
            db,
            token,
            EventType.PIXEL_OPENED,
            source_ip=_source_ip(request),
            user_agent=_user_agent(request),
        )
    except Exception:
        logger.exception("Failed to record pixel_opened for token %s", token)

    return Response(
        content=_TRANSPARENT_GIF,
        media_type="image/gif",
        headers=_NO_CACHE_HEADERS,
    )


@router.get("/t/css/{token}")
async def track_css_open(
    token: str,
    request: Request,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> Response:
    try:
        await record_event(
            db,
            token,
            EventType.CSS_OPENED,
            source_ip=_source_ip(request),
            user_agent=_user_agent(request),
        )
    except Exception:
        logger.exception("Failed to record css_opened for token %s", token)

    return Response(
        content=_TRANSPARENT_PNG,
        media_type="image/png",
        headers=_NO_CACHE_HEADERS,
    )


@router.get("/t/qr-image/{token}")
async def serve_qr_image(
    token: str,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> Response:
    token_row = await resolve_token(db, token)
    if not token_row:
        return Response(status_code=404)
    qr_file = os.path.join(
        os.environ.get("QR_DIR", _QR_DIR),
        f"{token_row['campaign_id']}_{token_row['target_id']}.png",
    )
    if os.path.isfile(qr_file):
        with open(qr_file, "rb") as fh:
            return Response(content=fh.read(), media_type="image/png")
    return Response(status_code=404)


@router.get("/t/asset/{token}/{filename}")
async def track_asset_load(
    token: str,
    filename: str,
    request: Request,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> Response:
    # Sanitise filename before logging to avoid recording unsanitized input
    safe_name = os.path.basename(filename)
    try:
        await record_event(
            db,
            token,
            EventType.ASSET_LOADED,
            source_ip=_source_ip(request),
            user_agent=_user_agent(request),
            metadata={"filename": safe_name},
        )
    except Exception:
        logger.exception("Failed to record asset_loaded for token %s", token)

    asset_path = os.path.join(_ASSETS_DIR, safe_name)

    if os.path.isfile(asset_path):
        with open(asset_path, "rb") as fh:
            content = fh.read()
    else:
        content = _TRANSPARENT_PNG

    return Response(content=content, media_type="image/png")


@router.get("/t/qr/{token}")
async def track_qr_scan(
    token: str,
    request: Request,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> Response:
    token_row = await resolve_token(db, token)
    if not token_row:
        return Response(status_code=404, content="Not found")

    try:
        await record_event(
            db,
            token,
            EventType.QR_SCANNED,
            source_ip=_source_ip(request),
            user_agent=_user_agent(request),
        )
    except Exception:
        logger.exception("Failed to record qr_scanned for token %s", token)

    payload_url = token_row.get("payload_url") or "/"
    return RedirectResponse(url=payload_url, status_code=302)


# Minimal valid DOCX — a ZIP with just the required content-types stub.
# Word will warn but will not crash; sufficient to trigger a remote-template callback.
_MINIMAL_DOCX = (
    b'PK\x03\x04\x14\x00\x00\x00\x08\x00'
    b'\x00\x00!\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00'
    b'\x13\x00\x00\x00[Content_Types].xml'
    b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    b'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    b'<Default Extension="xml" ContentType="application/xml"/>'
    b'</Types>'
    b'PK\x05\x06\x00\x00\x00\x00\x01\x00\x01\x00A\x00\x00\x00\x00\x00\x00\x00'
)


@router.get("/t/doc/{token}")
async def track_attachment_open(
    token: str,
    request: Request,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> Response:
    try:
        await record_event(
            db,
            token,
            EventType.ATTACHMENT_OPENED,
            source_ip=_source_ip(request),
            user_agent=_user_agent(request),
        )
    except Exception:
        logger.exception("Failed to record attachment_opened for token %s", token)

    return Response(
        content=_MINIMAL_DOCX,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


@router.post("/t/submit/{token}")
async def track_credential_submission(
    token: str,
    request: Request,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> Response:
    form = await request.form()

    username: str | None = (
        form.get("username") or form.get("email") or form.get("user") or None
    )
    password: str | None = form.get("password") or form.get("pass") or None
    otp: str | None = form.get("otp") or form.get("mfa") or form.get("code") or None

    # Browser fingerprint — optional JSON blob
    browser_fingerprint: dict[str, Any] = {}
    bf_raw = form.get("__bf")
    if bf_raw:
        try:
            browser_fingerprint = json.loads(str(bf_raw))
        except (json.JSONDecodeError, TypeError):
            pass

    # Time on page in seconds
    time_on_page: int | None = None
    top_raw = form.get("__top")
    if top_raw:
        try:
            time_on_page = int(str(top_raw))
        except (ValueError, TypeError):
            pass

    # Collect all submitted form fields (excluding sentinel fields)
    _sentinel_fields = {"__bf", "__top"}
    form_fields: dict[str, Any] = {
        k: str(v)
        for k, v in form.multi_items()
        if k not in _sentinel_fields
    }

    try:
        await record_submission(
            db,
            token,
            username,
            password,
            otp=otp,
            form_fields=form_fields,
            browser_fingerprint=browser_fingerprint,
            geo={},
            time_on_page=time_on_page,
            source_ip=_source_ip(request),
            user_agent=_user_agent(request),
            referrer=request.headers.get("referer"),
        )
    except ValueError:
        logger.warning("Submission for unknown token %s — ignoring", token)
        return Response(status_code=204)
    except Exception:
        logger.exception("Error recording submission for token %s", token)

    # Redirect to training page
    return RedirectResponse(url=f"/training/{token}", status_code=302)


@router.get("/t/ack/{token}")
async def track_training_ack(
    token: str,
    request: Request,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> dict[str, bool]:
    try:
        await record_event(
            db,
            token,
            EventType.TRAINING_ACKNOWLEDGED,
            source_ip=_source_ip(request),
            user_agent=_user_agent(request),
        )
    except Exception:
        logger.exception("Failed to record training_acknowledged for token %s", token)

    return {"acknowledged": True}


_GENERIC_TRAINING_HTML = """<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><title>Security Awareness Training</title>
<style>body{font-family:sans-serif;max-width:680px;margin:3rem auto;padding:1rem}
h1{color:#c0392b}ul{line-height:1.8}</style></head>
<body>
<h1>You were part of a phishing simulation</h1>
<p>This exercise was conducted by your security team to measure awareness and improve resilience.</p>
<h2>Red flags you may have missed</h2>
<ul>
  <li>Unexpected urgency or pressure</li>
  <li>Requests for credentials or sensitive information</li>
  <li>Sender address that doesn't match the claimed organisation</li>
  <li>Links pointing to unfamiliar domains</li>
</ul>
<p>If you have questions, contact: <strong>{{ helpdesk_contact }}</strong></p>
<button onclick="fetch('/t/ack/{{ token }}').then(()=>this.textContent='Acknowledged ✓')">
  I understand — mark as acknowledged
</button>
</body>
</html>"""


@router.get("/training/{token}")
async def serve_training_page(
    token: str,
    request: Request,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> Response:
    token_row = await resolve_token(db, token)

    campaign_config: dict[str, Any] = {}
    pretext: str = "custom"

    if token_row:
        campaign_id = token_row.get("campaign_id", "")
        if campaign_id:
            async with db.execute(
                "SELECT pretext, config FROM campaigns WHERE id = ?", (campaign_id,)
            ) as cur:
                row = await cur.fetchone()
            if row:
                pretext = row["pretext"] or "custom"
                try:
                    campaign_config = json.loads(row["config"] or "{}")
                except (json.JSONDecodeError, TypeError):
                    pass

    helpdesk_contact = campaign_config.get("helpdesk_contact", "security@company.com")
    red_flags: list[str] = campaign_config.get("red_flags", [])

    ctx = {
        "token": token,
        "helpdesk_contact": helpdesk_contact,
        "red_flags": red_flags,
    }

    # Try to load pretext-specific template, fall back to generic
    template_name = f"{pretext}.html"
    try:
        tmpl = _jinja_env.get_template(template_name)
        html = tmpl.render(**ctx)
    except TemplateNotFound:
        try:
            tmpl = _jinja_env.get_template("generic.html")
            html = tmpl.render(**ctx)
        except TemplateNotFound:
            # Inline fallback — no file needed
            from jinja2 import Template
            html = Template(_GENERIC_TRAINING_HTML).render(**ctx)

    return Response(content=html, media_type="text/html")
