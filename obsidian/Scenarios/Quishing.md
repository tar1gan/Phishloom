---
tags: [scenario, module]
module: quishing.py
bypass: email-link-scanner
---

# Scenario: Quishing (QR Code Phishing)

QR code embedded in email — bypasses email link scanners that can't inspect URLs inside images.

## Why It Works
Email security gateway scan clickable URLs. QR code = image. URL is inside the image → scanner cannot extract it → link goes uninspected.

Additionally: targets scan the QR with a **mobile device** → mobile browsers are often more permissive, with less corporate proxying and less EDR coverage.

## arm() Flow
1. Generate unique QR per target — encodes `/t/qr/{token}`
2. QR image: `qrcode[pil]` library, optional logo overlay
3. Embed QR as a CID inline attachment in the GoPhish email template (not an external link)
4. Destination: credential harvest landing page OR Evilginx lure (configurable)

```
Email content:
  "Scan QR code berikut untuk mengakses [survey/portal/VPN]"
  [QR IMAGE — inline CID attachment]
```

No clickable link in email body → link scanner has nothing to scan.

## Tracking Flow
```
Target scans QR → /t/qr/{token} (recorded: qr_scanned, mobile device)
→ redirect to landing page
→ normal credential harvest flow → cred_submitted
```

## Source IP Pattern
QR scans will come from different IPs than email open tracking — mobile carrier IP vs corporate network. Interesting data for the report: evidence that the target used a personal phone to scan.

## Endpoint
`GET /t/qr/{token}` — records `qr_scanned` event, extracts user_agent (mobile browser), redirect to payload URL.

## Bulk Generation
`GET /api/v1/campaigns/{id}/qr/bulk` → ZIP file of all QR images per campaign.

## Related
[[Credential Harvest]] · [[Layer Stack]] · [[CSV Field Mapping]]
