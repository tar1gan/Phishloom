---
tags: [tracking, implementation]
---

# Tracking Layer Stack

4 layers embedded in every email. None is 100% reliable on its own — it is the combination that is strong.

## Layer 1 — Tracking Pixel (Primary)
```html
<img src="https://phishloom/t/px/{token}" width="1" height="1" alt="">
```
Endpoint: `GET /t/px/{token}` → return 1x1 transparent GIF + record `pixel_opened`

## Layer 2 — CSS Background (Fallback)
```html
<div style="background-image:url('https://phishloom/t/css/{token}');
            height:1px;width:1px;position:absolute;"></div>
```
Endpoint: `GET /t/css/{token}` → return 1x1 PNG + record `css_opened`

Catches clients that block `<img>` but still render inline CSS backgrounds.

## Layer 3 — Asset Tracking (Stealthy)
```html
<img src="https://phishloom/t/asset/{token}/logo.png" 
     alt="Company Logo" width="200">
```
Endpoint: `GET /t/asset/{token}/{filename}` → serve real image file + record `asset_loaded`

Looks like ordinary content (logo, banner, footer) — less likely to be blocked because it is expected.

## Layer 4 — Link Click (Definitive)
```
Target clicks → /t/{token} → redirect to landing page
```
Endpoint: `GET /t/{token}` → record `link_clicked` + redirect

This is definitive proof of engagement. It cannot be mistaken for a false positive.

## Attachment Tracking (Bonus Layer)

**Primary: Attachment Fetch**
`GET /t/doc/{token}` serves a minimal, valid `.docx`; Word fetching that URL records `attachment_opened`
- No macro, no VBA, works on modern Office
- Endpoint serves benign template content

**Optional: Embedded Image**
A document or PDF can embed a remote image via the existing `/t/px/{token}` endpoint — same limitation as the email pixel, but covers document/PDF viewers. The shipped minimal `.docx` does not embed an image; operators add one if needed.

## All Victim-Facing Endpoints

| Endpoint | Layer | Event Recorded |
|----------|-------|---------------|
| `GET /t/{token}` | 4 | `link_clicked` |
| `GET /t/px/{token}` | 1 | `pixel_opened` |
| `GET /t/css/{token}` | 2 | `css_opened` |
| `GET /t/asset/{token}/{file}` | 3 | `asset_loaded` |
| `GET /t/qr/{token}` | QR | `qr_scanned` |
| `GET /t/doc/{token}` | attach | `attachment_opened` |
| `POST /t/submit/{token}` | — | `cred_submitted` |
| `POST /t/ack/{token}` | — | `training_acknowledged` |

## Related
[[Email Client Matrix]] · [[Inference Engine]] · [[Tracking Engine]]
