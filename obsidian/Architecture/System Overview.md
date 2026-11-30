---
tags: [architecture, phishloom]
---

# System Overview

## Stack
- Python 3.12, FastAPI, uvicorn
- httpx · aiosqlite · Pydantic v2
- qrcode[pil] · Jinja2 · python-dotenv · python-multipart
- SQLite (POC) → PostgreSQL-ready schema

## Deployment
Docker Compose — 3 containers:
1. `phishloom` — FastAPI/uvicorn (API + victim-facing tracking endpoints)
2. `gophish` — official image (email delivery)
3. `evilginx` — phishlets volume (AitM proxy)

## Design Principle
Phishloom **owns the redirect chain**. GoPhish `{{.URL}}` → `/t/{token}` → destination. Unified tracking across all channels through one event pipeline.

## Key Integrations
- **GoPhish** via REST API (templates, groups, campaigns, webhooks)
- **Evilginx** via CLI subprocess `docker exec` (phishlets, lures, BoltDB session poll)

## Campaign Lifecycle
```
DRAFT → ARMED → ACTIVE → MONITORING → CLOSED
```

## Module Map
```
phishloom/
├── core/
│   ├── tracking.py       ← [[Layer Stack]]
│   ├── inference.py      ← [[Inference Engine]]
│   ├── campaign.py       ← lifecycle state machine
│   └── export.py         ← [[CSV Field Mapping]]
├── integrations/
│   ├── gophish_client.py
│   └── evilginx_client.py
├── modules/              ← [[Credential Harvest]] [[AitM MFA Bypass]] [[Quishing]] [[Multi-stage]]
├── routes/
│   └── tracking.py       ← victim-facing endpoints
├── landing/              ← pixel-perfect clones
└── training/             ← post-capture awareness pages
```

## Related
[[Database Schema]] · [[Tracking Engine]]
