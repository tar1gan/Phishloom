---
tags: [scenario, module]
module: aitm_mfa.py
tool: evilginx
---

# Scenario: AitM + MFA Bypass

Evilginx-based adversary-in-the-middle. Capture session token POST-MFA — bypass 2FA entirely.

## Why This Beats Classic Harvest
Classic credential harvest only gets username + password. With MFA enabled, creds alone aren't enough. AitM proxies all real traffic → captures session cookie AFTER MFA succeeds → session ready to use immediately.

## arm() Flow
1. Enable Evilginx phishlet (o365 / google)
2. Create lure per target — embed tracking token as query param: `?t={token}`
3. Create GoPhish email template — link = Evilginx lure URL (not GoPhish landing)
4. Configure GoPhish to NOT use its own landing page

## Launch Flow
```
Email → target click → Evilginx lure URL
→ Evilginx proxy real M365/GWS login
→ Target enter creds + complete MFA
→ Evilginx captures: session cookies + auth tokens
→ Target redirected to real app (transparent)
```

## Session Correlation
Evilginx session contains referrer/URL with `?t={token}` param → Phishloom resolves token → links session to specific target.

## poll() — Session Capture
Phishloom polls Evilginx via CLI subprocess (`docker exec evilginx sessions`) or BoltDB direct read. New sessions → record `session_captured` event + store in `evilginx_sessions` table.

## teardown()
- Disable phishlet
- Delete all lures
- Invalidate/discard sessions per OPSEC discipline

## Evilginx Integration
Via CLI subprocess — `docker exec evilginx evilginx <cmd>`. Shared Docker volume for BoltDB session polling. See [[System Overview]].

## Supported Phishlets
- `o365` — Microsoft 365
- `google` — Google Workspace
- Others: depends on phishlet availability

## Related
[[System Overview]] · [[Database Schema]] · [[Tracking Engine]]
