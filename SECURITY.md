# Security policy

## Authorized use only

Phishloom is a phishing **simulation** platform. It is intended for internal security-awareness programs and authorized red-team engagements with written scope from the organization that owns the targets.

Using it against people or systems outside that authorization is not supported and is likely illegal in most jurisdictions; check applicable local law. The maintainers will not assist with such use.

## Reporting a vulnerability

Use GitHub's **Report a vulnerability** button under the Security tab of this repository (Security → Advisories). Include:

- affected version or commit,
- reproduction steps,
- impact and a suggested fix,
- whether the issue affects operator authentication, tracking tokens, or stored data.

Do **not** post exploit details in a public issue. You should expect an acknowledgment within 7 days.

## Deployment hardening checklist

1. Set a random `SECRET_KEY` — never leave `changeme` on a reachable host.
2. Place the operator API and dashboard behind VPN/SSO; only `/t/...` and `/training/...` need to be publicly reachable.
3. Terminate TLS at a reverse proxy and set `TRACKING_BASE_URL` to the public HTTPS URL.
4. Restrict `CORS_ORIGINS` to the dashboard's origin.
5. Treat `data/phishloom.db` as sensitive: it contains target PII, tokens, and captured credentials. Encrypt it at rest and delete it after reporting.
6. Mount the Docker socket only if you use the AitM scenario — it is root-equivalent on the host.
7. Keep `data/` out of version control (already covered by `.gitignore`).
