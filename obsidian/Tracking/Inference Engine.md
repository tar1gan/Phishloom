---
tags: [tracking, implementation]
---

# Inference Engine

Derives `open_status` per target from a combination of signals. File: `phishloom/core/inference.py`

## Logic

```
IF   pixel_opened OR css_opened OR asset_loaded → CONFIRMED_OPEN
ELIF link_clicked OR qr_scanned OR cred_submitted OR attachment_opened
     AND no pixel/css/asset fired               → UNTRACKED_OPEN
ELIF nothing fired                              → UNKNOWN
```

### CONFIRMED_OPEN
Tracking layer successfully fired. The email was opened and the client loaded remote content.

### UNTRACKED_OPEN
The target performed an action (click/submit/scan) but the pixel never fired.
- The client blocks remote images (Outlook Privacy Protection, a corporate gateway strips the pixel)
- The email was definitely opened — since the target could act — but we cannot claim a pixel open
- **This is the main differentiator from GoPhish** — GoPhish has no such metric

### UNKNOWN
- It may have been opened but all tracking was blocked
- It may genuinely not have been opened yet
- It cannot be distinguished without an action from the target

## open_status Enum (CSV)
`confirmed_open | untracked_open | unknown | not_sent`

## Reporting Value
Clients can see that even with image-blocking, employees still fall for phishing. Strong justification: email security controls alone are not enough — security awareness training is needed.

## Related
[[Layer Stack]] · [[Email Client Matrix]] · [[CSV Field Mapping]]
