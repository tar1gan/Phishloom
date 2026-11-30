---
tags: [reporting, export]
---

# CSV Field Mapping

Primary report output. Per-target row — flat denormalized view joining campaigns + targets + events + submissions.

## Columns

```csv
target_email, target_name, department, position,
email_sent_at,
open_status, email_opened_at, untracked_open,
link_clicked_at,
attachment_opened_at,
submitted_at,
captured_username, captured_password, captured_otp,
time_on_page_sec,
source_ip, user_agent, browser_lang, geo_location,
training_acknowledged, training_acknowledged_at,
reported_phish, reported_at
```

## open_status Values
- `confirmed_open` — pixel/css/asset fired
- `untracked_open` — took action but no pixel → [[Inference Engine]]
- `unknown` — no signal at all
- `not_sent` — email not delivered

## Captured Credentials
Stored plain text per client requirement. Includes:
- Username (email input)
- Password
- OTP/MFA code (if fake MFA step shown)
- All raw form fields (`form_fields` JSON — additional hidden fields, etc.)

## Metadata Captured on Submit
- `source_ip` — victim's IP
- `user_agent` — browser/OS string
- `browser_lang` — navigator.language
- `geo_location` — IP geolookup (country, city)
- `time_on_page_sec` — seconds from page load to submit

## Sample Row
```csv
john@company.com,John Doe,Finance,Staff,
2026-07-03T09:00:00,
confirmed_open,2026-07-03T09:15:00,false,
2026-07-03T09:16:00,
,
2026-07-03T09:17:00,
john@company.com,P@ssw0rd123,,
45,
103.xx.xx.xx,Mozilla/5.0 Chrome/126,id-ID,"Jakarta, ID",
true,2026-07-03T09:18:00,
false,
```

## Related
[[Tracking Engine]] · [[Inference Engine]] · [[Database Schema]]
