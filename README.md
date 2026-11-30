# Phishloom

[![CI](https://github.com/tar1gan/phishloom/actions/workflows/ci.yml/badge.svg)](https://github.com/tar1gan/phishloom/actions/workflows/ci.yml)
![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)
![Python](https://img.shields.io/badge/python-3.12%2B-blue.svg)

**A GoPhish companion for *authorized* phishing simulations** — it manages tracking tokens, landing pages, QR (quishing) campaigns, post-click training, and evidence packages. GoPhish only sends email; Phishloom owns the redirect chain:

```
GoPhish {{.URL}}  →  /t/{token}  →  landing page  →  /t/submit/{token}  →  /training/{token}
                         │
                         ├─ /t/px/{token}     (pixel open)
                         ├─ /t/css/{token}    (CSS background open)
                         ├─ /t/asset/...      (asset load)
                         └─ /t/qr/{token}     (QR scan)
```

Python 3.12+ · FastAPI · aiosqlite · SQLite (WAL).

---

## ⚠️ Legal & authorization

**Do not use this tool to target people without written authorization.**

Phishloom is meant for internal security-awareness programs and red-team engagements covered by a signed Rules of Engagement from the organization that owns the targets. Unauthorized access, credential capture, and impersonation are illegal in most jurisdictions; check and comply with applicable local law and policy. The operator is fully responsible for scope, notification, and retention of simulation data.

- Credentials submitted by targets are stored **in plaintext** in `data/phishloom.db`. That is required for evidence, so encrypt the database at rest and delete it after reporting.
- All bundled landing pages use the fictional **Acme Corp** brand. No real company logos or clones ship with this repository. Do not add third-party brands without permission.
- The MIT license covers the source code only. It is neither a grant of rights to third-party marks nor a substitute for written authorization.

---

## Features

| Area | Contents |
|---|---|
| Scenarios | `credential_harvest`, `quishing`, `aitm_mfa` (Evilginx), `multistage` |
| Email pretexts | `mental_health_survey`, `vpn_renewal`, `dlp_notification` |
| Tracking | 4 email layers (link, pixel, CSS background, asset) plus QR, DOCX, and click events |
| Inference | Open status: `unopened` / `opened` / `untracked_open` / `reported` (see `core/inference.py`) |
| QR | Per-target PNG, `/t/qr/{token}` endpoint, bulk ZIP archive |
| Training | Automatic post-submit awareness page with an acknowledgment button |
| Evidence | Per-target CSV export, executive summary, engagement checklist, emergency stop |
| OPSEC | Bot/scanner UA blocking, honeypot 404s, rate limits, token-reuse anomaly flags, `Server: nginx`, `no-store` caching |
| Webhooks | GoPhish event intake with HMAC verification (`X-Gophish-Signature`) |

---

## Quickstart

### Local

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
cp .env.example .env
# set SECRET_KEY, TRACKING_BASE_URL, GOPHISH_API_KEY
.venv/bin/phishloom            # http://localhost:8443
```

`.env` is loaded automatically at startup (`python-dotenv`). `SECRET_KEY=changeme` **disables operator authentication** — local development only.

### Docker Compose

```bash
cp .env.example .env
# required: a random SECRET_KEY and GOPHISH_API_KEY
docker compose up -d --build
```

| Service | Ports | Notes |
|---|---|---|
| `phishloom` | 8443 | Dashboard + API + tracking |
| `gophish` | 3333 (admin), 8081 (phishing server) | Email delivery |
| `evilginx` | 443, 53/udp | AitM scenario only |

> The AitM scenario shells out to `docker exec`, so Compose mounts `/var/run/docker.sock`. That is root-equivalent on the host — remove the socket mount and the `evilginx` service if you do not use AitM.

**First-run bootstrap:** `GOPHISH_API_KEY` does not exist until GoPhish is up. Run `docker compose up -d gophish` first, open `http://<host>:3333`, copy the API key from the *Users* page into `.env`, then start the full stack with `docker compose up -d --build`. The GoPhish admin interface intentionally uses plain HTTP on port 3333; terminate TLS at a reverse proxy in production.

---

## Configuration

| Env var | Default | Purpose |
|---|---|---|
| `SECRET_KEY` | `changeme` | Operator API key + webhook HMAC secret. **Must be changed.** |
| `DATABASE_URL` | `sqlite+aiosqlite:///./data/phishloom.db` | DB path (prefix is stripped internally) |
| `TRACKING_BASE_URL` | `http://localhost:8443` | Absolute base URL embedded in tracking links |
| `CORS_ORIGINS` | `localhost:8443` | Browser origins allowed to call the operator API |
| `QR_DIR` | `./data/qr` | Output directory for QR PNGs |
| `ASSETS_DIR` | `./data/assets` | Asset/tracking logo directory |
| `GOPHISH_URL` | `https://gophish:3333` | GoPhish REST API |
| `GOPHISH_API_KEY` | — | GoPhish API key |
| `EVILGINX_CONTAINER` | `evilginx` | Container name used by `docker exec` |

`config/*.example.yaml` are examples only. The application does **not** read YAML — real campaign configuration is stored as JSON in the `campaigns.config` column.

---

## API walkthrough

Every operator endpoint requires `X-API-Key: <SECRET_KEY>` (except `/t/...`, `/training/...`, the webhook, and `/api/health`).

```bash
# 1. Import targets (CSV: email, first_name, last_name, department, position)
curl -X POST localhost:8443/api/v1/targets/import \
  -H 'X-API-Key: <key>' -F file=@targets.csv

# 2. Create a campaign and attach targets (target_ids is optional)
curl -X POST localhost:8443/api/v1/campaigns -H 'X-API-Key: <key>' \
  -H 'Content-Type: application/json' \
  -d '{"name":"Q3 Awareness","scenario_type":"credential_harvest",
       "pretext":"mental_health_survey","target_ids":["<target-uuid>"],
       "config":{"sending_profile":{"name":"SMTP","host":"smtp:25",
                 "from_address":"hr@acme.example"},
                 "template_vars":{"company_name":"Acme Corp"}}}'

# 3. ARM (GoPhish provisioning + mint per-target tokens), then LAUNCH
curl -X POST localhost:8443/api/v1/campaigns/<id>/arm -H 'X-API-Key: <key>'
curl -X POST localhost:8443/api/v1/campaigns/<id>/launch -H 'X-API-Key: <key>'

# 4. Monitor and collect evidence
curl localhost:8443/api/v1/campaigns/<id>/metrics -H 'X-API-Key: <key>'
curl localhost:8443/api/v1/campaigns/<id>/events -H 'X-API-Key: <key>'
curl localhost:8443/api/v1/campaigns/<id>/export/csv -H 'X-API-Key: <key>' -o report.csv

# 5. Kill switch
curl -X POST localhost:8443/api/v1/campaigns/<id>/emergency-stop -H 'X-API-Key: <key>'
```

Operator dashboard: **`http://localhost:8443/dashboard/`**. Enter the API key in the top-right field (stored in `localStorage`).

Campaign lifecycle: `DRAFT → ARMED → ACTIVE → MONITORING → CLOSED`.

---

## Sample landing pages

`phishloom/landing/` contains four Jinja2 templates using the fictional **Acme Corp** brand:

| Folder | Pretext |
|---|---|
| `sso/` | Acme Corp single sign-on (two steps) |
| `vpn/` | Remote access / VPN renewal |
| `servicedesk/` | IT service desk login |
| `generic/` | Neutral login |

Templates use `{{ token }}` and `{{ redirect_url }}` placeholders and submit to `POST /t/submit/{token}`. These files are **not served automatically** — the operator renders/places them in a GoPhish landing page or on their own server. Do not add real-brand clones.

Email templates live in `phishloom/templates/*.html`. Default variables (`company_name`, `deadline`, `expiry_date`, etc.) can be overridden through `config.template_vars`. A body created through `POST /api/v1/templates/` can be selected with `config.template_id`; its `html_body` is rendered with the same tracking variables and takes precedence over the bundled files.

---

## Layout

```
phishloom/
  main.py              # App, middleware (LIFO), routers, dashboard
  deps.py              # env, lifespan, API-key dependency
  core/                # tracking, inference, lifecycle, CSV export
  modules/             # one ScenarioModule per scenario; registry in routes/campaigns.py
  integrations/        # GoPhishClient (REST), EvilginxClient (docker exec)
  routes/              # operator API + victim-facing /t/... endpoints
  middleware/          # bot-detect, rate-limit, opsec
  db/                  # raw aiosqlite, models.py ↔ migrations.py
  templates/           # email templates (Jinja2)
  landing/             # fictional Acme Corp landing samples (Jinja2)
  training/            # post-submit training pages
  static/dashboard/    # operator dashboard (vanilla HTML/JS)
obsidian/              # design notes (English)
tests/                 # unit tests (no Docker / GoPhish / Evilginx)
```

---

## Testing

```bash
.venv/bin/python -m pytest           # 31 unit tests
.venv/bin/python -m pytest --cov=phishloom
```

Tests are pure unit tests with temporary SQLite databases created via `run_migrations`. No containers are needed.

For a manual smoke run, start the app with a non-default `SECRET_KEY` and check `/api/health`, the dashboard, target import, campaign creation, `/qr`, `/t/{token}`, and `/export/csv`.

---

## Known limitations

- **GoPhish cannot personalize HTML per recipient.** Email tracking URLs are built from the first target's tokens. For truly per-recipient uniqueness, create one GoPhish campaign per target (see `credential_harvest.arm`).
- There is no built-in SMTP server — email delivery is entirely delegated to GoPhish.
- The AitM scenario requires Evilginx plus `docker exec` access and cannot be exercised without containers.
- `DATA_DIR` changes the data root; the more specific `QR_DIR` / `ASSETS_DIR` override it.
- Open statistics depend on images/CSS being loaded by the email client. Many clients proxy images, so `untracked_open` marks clicks without a verifiable pixel callback.

---

## License

MIT — see [LICENSE](LICENSE). Usage must still respect the authorization policy above and [SECURITY.md](SECURITY.md).
