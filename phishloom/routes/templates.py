from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

import aiosqlite
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from phishloom.deps import get_db_conn, verify_api_key

router = APIRouter(prefix="/templates", tags=["templates"], dependencies=[Depends(verify_api_key)])


class TemplateCreate(BaseModel):
    name: str
    category: str
    subject: str
    html_body: str
    text_body: str | None = None
    landing_type: str | None = None
    tags: list[str] = []


@router.post("", include_in_schema=False)
@router.post("/")
async def create_template(
    body: TemplateCreate,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> dict:
    tid = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    try:
        await db.execute(
            """INSERT INTO pretext_templates
               (id, name, category, subject, html_body, text_body, landing_type, tags, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (tid, body.name, body.category, body.subject, body.html_body,
             body.text_body, body.landing_type, json.dumps(body.tags), now),
        )
        await db.commit()
    except Exception as e:
        if "UNIQUE" in str(e):
            raise HTTPException(400, f"Template name '{body.name}' already exists")
        raise HTTPException(500, str(e))
    return {"id": tid, "name": body.name, "created_at": now}


@router.get("", include_in_schema=False)
@router.get("/")
async def list_templates(
    category: str | None = None,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> list[dict]:
    if category:
        async with db.execute(
            "SELECT id, name, category, subject, landing_type, tags, created_at FROM pretext_templates WHERE category = ?",
            (category,),
        ) as cur:
            rows = await cur.fetchall()
    else:
        async with db.execute(
            "SELECT id, name, category, subject, landing_type, tags, created_at FROM pretext_templates ORDER BY created_at DESC"
        ) as cur:
            rows = await cur.fetchall()
    result = []
    for r in rows:
        d = dict(r)
        d["tags"] = json.loads(d.get("tags") or "[]")
        result.append(d)
    return result


@router.get("/{template_id}")
async def get_template(
    template_id: str,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> dict:
    async with db.execute(
        "SELECT * FROM pretext_templates WHERE id = ?", (template_id,)
    ) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "Template not found")
    d = dict(row)
    d["tags"] = json.loads(d.get("tags") or "[]")
    return d


@router.put("/{template_id}")
async def update_template(
    template_id: str,
    body: TemplateCreate,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> dict:
    await db.execute(
        """UPDATE pretext_templates
           SET name=?, category=?, subject=?, html_body=?, text_body=?, landing_type=?, tags=?
           WHERE id=?""",
        (body.name, body.category, body.subject, body.html_body,
         body.text_body, body.landing_type, json.dumps(body.tags), template_id),
    )
    await db.commit()
    return {"id": template_id, "updated": True}


@router.delete("/{template_id}")
async def delete_template(
    template_id: str,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> dict:
    await db.execute("DELETE FROM pretext_templates WHERE id = ?", (template_id,))
    await db.commit()
    return {"deleted": True}


@router.get("/{template_id}/preview")
async def preview_template(
    template_id: str,
    db: aiosqlite.Connection = Depends(get_db_conn),
) -> dict:
    async with db.execute(
        "SELECT * FROM pretext_templates WHERE id = ?", (template_id,)
    ) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "Template not found")

    from jinja2 import Environment
    env = Environment(autoescape=False)
    sample = {
        "first_name": "John",
        "last_name": "Doe",
        "company_name": "Acme Corp",
        "deadline": "7 July 2026",
        "tracking_link": "https://example.com/t/sample-token",
        "pixel_url": "https://example.com/t/px/sample-token",
        "css_url": "https://example.com/t/css/sample-token",
        "asset_url": "https://example.com/t/asset/sample-token/logo.png",
        "incident_id": "DLP-2026-00042",
        "department": "Finance",
        "detected_date": "03 Jul 2026",
        "detected_time": "09:32 UTC",
        "target_email": "john.doe@company.com",
        "vpn_group": "finance-vpn",
        "expiry_date": "10 Jul 2026",
        "helpdesk_ext": "1234",
    }
    try:
        rendered = env.from_string(dict(row)["html_body"]).render(**sample)
    except Exception as e:
        rendered = f"<p>Render error: {e}</p>"

    return {"preview_html": rendered}
