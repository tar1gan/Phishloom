from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from phishloom.deps import lifespan
from phishloom.middleware import BotDetectMiddleware, OpsecMiddleware, RateLimitMiddleware
from phishloom.routes import (
    campaigns,
    engagement,
    export,
    qr,
    targets,
    templates,
    tracking,
    webhooks,
)

app = FastAPI(
    title="Phishloom",
    description="GoPhish companion module for authorized phishing simulations",
    version="0.1.0",
    lifespan=lifespan,
)

_ALLOWED_ORIGINS = [
    o.strip()
    for o in os.environ.get("CORS_ORIGINS", "http://localhost:8443,http://127.0.0.1:8443").split(",")
    if o.strip()
]

# add_middleware is LIFO: last-added = outermost on request path.
# Desired request order: CORS → BotDetect → RateLimit → Opsec → handlers
app.add_middleware(OpsecMiddleware)      # innermost
app.add_middleware(RateLimitMiddleware)
app.add_middleware(BotDetectMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_ALLOWED_ORIGINS,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-API-Key"],
)

# Victim-facing tracking endpoints (short URLs, no /api prefix)
app.include_router(tracking.router)

# Operator API — routers declare their own full prefixes
app.include_router(campaigns.router)
app.include_router(targets.router)
app.include_router(templates.router, prefix="/api/v1")
app.include_router(export.router)
app.include_router(webhooks.router)
app.include_router(qr.router)
app.include_router(engagement.router)


# Serve operator dashboard
_dashboard_path = os.path.join(os.path.dirname(__file__), "static", "dashboard")
if os.path.isdir(_dashboard_path):
    app.mount("/dashboard", StaticFiles(directory=_dashboard_path, html=True), name="dashboard")


@app.get("/api/health")
async def health() -> dict:
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
async def root() -> RedirectResponse:
    return RedirectResponse(url="/dashboard/", status_code=307)


@app.get("/api/v1/status")
async def status() -> dict:
    from phishloom.deps import get_resources
    from phishloom.integrations.gophish_client import GoPhishClient

    res = get_resources()
    gophish_ok = False
    try:
        async with GoPhishClient(res.gophish_url, res.gophish_api_key) as gp:
            await gp.get_campaigns()
        gophish_ok = True
    except Exception:
        pass

    return {
        "phishloom": "ok",
        "gophish": "ok" if gophish_ok else "unreachable",
        "tracking_base_url": res.tracking_base_url,
    }
