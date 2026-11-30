# Contributing

Thanks for helping improve Phishloom. Please read the authorization policy in [README.md](README.md) and [SECURITY.md](SECURITY.md) before contributing.

## Scope

Contributions are welcome for:

- tracking layers and open-status inference,
- scenario modules (`credential_harvest`, `quishing`, `aitm_mfa`, `multistage`),
- GoPhish / Evilginx integration,
- evidence export and dashboard UX,
- documentation and tests.

Contributions that add real-brand login clones or make unauthorized targeting easier will not be accepted. Landing samples must stay fictional (Acme Corp).

## Development setup

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
cp .env.example .env          # set a random SECRET_KEY for local work
.venv/bin/python -m pytest
.venv/bin/phishloom           # http://localhost:8443
```

No Docker, GoPhish, or Evilginx instance is needed for unit tests. The GoPhish connection is expected to be unreachable in local tests and should fail gracefully.

## Conventions

- Keep `db/models.py` and `db/migrations.py` in sync.
- Register new scenario modules in `MODULE_REGISTRY` in `routes/campaigns.py`.
- Do not commit `data/`, `.env`, API keys, captured credentials, or generated QR images.
- Do not translate or rewrite code blocks, endpoint paths, or env var names when editing docs.
- The OPSEC middleware is intentional; do not remove it as "dead code".

## Pull requests

- Keep changes focused; one concern per PR.
- Add or update tests for behavior changes.
- Run `.venv/bin/python -m pytest` before opening the PR — CI runs the same command.
- Fill in the PR template, including how you verified the change.

## Security issues

Do not open a public issue for a vulnerability. Use the repository's Security → Advisories → **Report a vulnerability** flow.
