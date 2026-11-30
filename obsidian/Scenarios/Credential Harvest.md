---
tags: [scenario, module]
module: credential_harvest.py
pretexts: [mental-health-survey, dlp-notification, vpn-renewal]
---

# Scenario: Credential Harvest

Base scenario for all 3 pretexts. Module: `phishloom/modules/credential_harvest.py`

## Interface (ScenarioModule)
```
arm()      → create GoPhish template + landing + generate tokens
launch()   → trigger GoPhish campaign send
poll()     → query GoPhish results + phishloom tracking events
teardown() → complete GoPhish campaign
```

## arm() Flow
1. Create GoPhish email template (Jinja2 rendered from pretext)
2. Create enhanced landing page (pixel-perfect clone from `landing/{type}/`)
3. Create GoPhish target group
4. Generate tokens per target per channel (EL, EP, CSS, ASSET)
5. GoPhish `{{.URL}}` → `/t/{token}` (Phishloom owns redirect chain)

## Landing Page — Progressive Form
M365-style 2-step (matches real UX → reduces suspicion):
1. Email input → submit → "verifying..."
2. Password input → submit
3. Optional: fake MFA prompt (OTP capture)
4. Redirect → training awareness page

## Credential Capture (POST /t/submit/{token})
Captured per submission → [[CSV Field Mapping]]:
- username, password, otp (plain text)
- all raw form fields
- source_ip, user_agent, browser fingerprint
- geo (country, city)
- time_on_page_sec

## Tracking
Uses full [[Layer Stack]] — pixel + CSS + asset + link click embedded in email.

## Post-Capture
Redirect to per-pretext training awareness page. Bilingual EN/ID, non-judgmental, specific red flags. "Saya Mengerti" button → `training_acknowledged` event.

## Pretexts Using This Scenario
- [[Mental Health Survey]]
- [[DLP Notification]]
- [[VPN Renewal]]

## Related
[[Tracking Engine]] · [[Layer Stack]] · [[Database Schema]]
