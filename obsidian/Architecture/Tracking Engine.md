---
tags: [architecture, tracking]
---

# Tracking Engine

`phishloom/core/tracking.py` — central nervous system. All modules depend on this.

## Responsibilities
- Token generation per target per channel
- Event recording (universal sink)
- Token resolution (token → campaign + target)

## Token Format
```
{campaign_short}-{target_short}-{channel_code}-{random8hex}

Example: c3a1f2-t8b4e1-EL-a7f3c912
```

### Channel Codes
| Code | Channel |
|------|---------|
| EL | email_link |
| EP | email_pixel |
| CSS | css_background |
| ASSET | asset_image |
| QR | qr_code |
| LP | landing_page |
| CB | callback |
| EX | evilginx_lure |
| DOC | document (attachment) |

## Event Types
| Event | Trigger |
|-------|---------|
| `email_sent` | GoPhish webhook |
| `pixel_opened` | pixel img load |
| `css_opened` | CSS background load |
| `asset_loaded` | asset img load |
| `link_clicked` | link redirect |
| `qr_scanned` | QR redirect |
| `attachment_opened` | remote template fetch |
| `cred_submitted` | form POST |
| `session_captured` | Evilginx poll |
| `callback_initiated` | multi-stage |
| `stage_advanced` | multi-stage engine |
| `training_acknowledged` | awareness page button |
| `reported` | manual / gateway |

## GoPhish vs Phishloom Metric Gap

| Metric | GoPhish | Phishloom |
|--------|---------|-----------|
| Email Sent | ✅ | sync API |
| Email Opened | ✅ pixel only | **4-layer** |
| Untracked Open | ❌ | **[[Inference Engine]]** |
| Link Clicked | ✅ | enhanced (own chain) |
| Attachment Opened | ❌ | **remote template** |
| Submitted Data | ⚠️ basic | **full plain + metadata** |
| Training Acknowledged | ❌ | **BUILD** |
| Reported Phish | ❌ | **BUILD** |

## Related
[[Layer Stack]] · [[Inference Engine]] · [[Database Schema]]
