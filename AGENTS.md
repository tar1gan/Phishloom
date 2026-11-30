# AGENTS.md

**Phishloom** — GoPhish companion for *authorized* phishing simulations. Python 3.12+ / FastAPI / aiosqlite. Public GitHub repository — never commit secrets or `data/`.

## Commands
- Create a local venv (gitignored): `python3 -m venv .venv && .venv/bin/python -m pip install -e ".[dev]"`; then use `.venv/bin/python`
- Tests: `.venv/bin/python -m pytest` (31 tests, fast; pytest-asyncio in `auto` mode, tests in `tests/`)
- Run app: `.venv/bin/python -m phishloom` → `0.0.0.0:8443` (uvicorn, proxy-headers)
- Docker Compose: `phishloom:8443`, `gophish:3333/8081`, `evilginx:443/53`
- No linter/formatter configured. No `run` script.

## Architecture (top-down)
- Entrypoint `phishloom/main.py` — mounts operator routers and victim-facing tracking. Operator dashboard at `/dashboard` (static HTML).
- `core/` — tracking (tokens/events), inference (open status), campaign lifecycle (`DRAFT → ARMED → ACTIVE → MONITORING → CLOSED`), CSV export.
- `modules/` — one `ScenarioModule` (arm/launch/poll/teardown) per scenario. `MODULE_REGISTRY` lives in `routes/campaigns.py`. **Adding a scenario = new module + register there.**
- `integrations/` — `GoPhishClient` (REST, must be used as an `async with` context manager) and `EvilginxClient` (no REST API — `docker exec` subprocess; requires `docker` and the evilginx container).
- `db/` — raw `aiosqlite`, **no ORM**. Pydantic models in `db/models.py` mirror the SQLite schema in `db/migrations.py` — keep both in sync.
- `obsidian/` — design notes. Best source for "why".

## Gotchas (read before editing)
- **Middleware order is LIFO** (FastAPI `add_middleware`): CORS → BotDetect → RateLimit → Opsec. Opsec is innermost and spoofs `Server: nginx` on every response.
- **Two auth surfaces**: victim-facing `/t/...` and `/training/{token}` have no API key (tokens travel in emails). Operator `/api/...` routes require `X-API-Key`. With the default `SECRET_KEY=changeme`, authentication is bypassed (`verify_api_key` returns `"dev"`).
- **Route prefixes are inconsistent** — do not assume. `routes/templates.py` declares `prefix="/templates"` and is mounted with `prefix="/api/v1"` → final path `/api/v1/templates`. Other routers declare their full `/api/v1/...` prefixes themselves.
- **Migrations**: `run_migrations` uses `CREATE TABLE IF NOT EXISTS` plus idempotent backfill of new columns (`_COLUMN_ADDITIONS` in `db/migrations.py`). New columns must be added in **both** places or existing databases break.
- **DB**: WAL mode. `sqlite+aiosqlite:///...` → the prefix is stripped to obtain the path. `data/phishloom.db` by default.
- **Email templates**: `_render_email_html` resolves `config['template_id']` (an `html_body` row from `/api/v1/templates/`, loaded by `load_template_html`) → `email/{pretext}.html` → `{pretext}.html` → `email/generic.html` → `generic.html` → bare shell. Bundled templates read `tracking_link` (an alias of `link_url`), `company_domain`, `deadline`, `expiry_date`, `incident_id`, etc. Defaults live in the renderer and can be overridden via `config['template_vars']`.
- **Config is JSON in the DB** (`campaigns.config` column), not the YAML files. `config/*.example.yaml` are examples only. `.env` is loaded at import time via `load_dotenv()`; Docker Compose injects its own env. `GOPHISH_WEBHOOK_SECRET` == `SECRET_KEY`.
- **QR codes** are written to `QR_DIR` (default `./data/qr`, `/app/data/qr` in Docker) as `{campaign_id}_{target_id}.png`; `/t/qr-image/{token}` serves them from disk. `ASSETS_DIR` defaults to `./data/assets`.
- **Token format**: `{campaign6}-{target6}-{CHANNEL}-{8hex}`, where CHANNEL is a 2-4 char `ChannelCode` (EL/EP/CSS/ASSET/QR/EX/DOC). The Opsec middleware treats `/t/{path}` last segments longer than 8 chars as token candidates.
- **GoPhish credentials go in the `Authorization` header** (raw API key, no `ApiKey ` prefix). `verify_ssl=False` by default. GoPhish wraps responses in `{"success":..., "data":...}` — parsed in `_parse`.
- **Tests**: pure unit tests with temporary SQLite DBs via `run_migrations`; no Docker/GoPhish/Evilginx needed. Do not add integration tests that require live containers. `tests/test_templates.py` guards the renderer wiring.
- **OPSEC surface is intentional** — bot-detect (scanner UA block, honeypot 404s), rate limits (tight on `/api/`, loose on `/t/`), token-reuse anomaly flagging, no-store caching on tracking. Do not "clean up" this as dead code.
- **Multi-target caveat**: GoPhish cannot personalize per-recipient HTML, so tracking tokens are baked in from the *first* target. Per-recipient uniqueness needs one GoPhish campaign per target (see `credential_harvest.arm`).
- **Landing samples are fictional**: `landing/{sso,vpn,servicedesk,generic}/` all use the Acme Corp brand. No real company logos — keep it that way.
- **AitM needs the Docker socket**: `EvilginxClient` shells out to `docker exec`. Compose mounts `/var/run/docker.sock`; removing it disables AitM only.
- **Failed `arm()` does not promote to ARMED**: the route returns 502 and leaves the campaign DRAFT; GoPhish connection errors are reported as `GoPhish unreachable`.

## Design principle
Phishloom **owns the redirect chain**: GoPhish `{{.URL}}` → `/t/{token}` → destination. GoPhish only sends email; Phishloom serves landing pages, QR codes, tracking, and post-capture training pages.
