---
tags: [pretext, credential-steal]
difficulty: ★★ to ★★★★★
authority: IT Security / SOC
target: non-IT staff
expected-click-rate: 25-40%
---

# Pretext: DLP Notification

## Psychology
**Fear + Compliance Pressure + Technical Intimidation**

Fear of disciplinary action. IT security notifications are rarely questioned. Technical jargon intimidates non-IT users. "Violation" = high urgency.

## Attack Flow
```
Email from "IT Security" → click link → ServiceNow / IT portal clone
→ "Log in to review the incident and acknowledge the violation"
→ Credential harvested → fake "acknowledged" confirmation page
→ Training awareness page
```

## Email Template (Mixed EN/ID)
```
From: dlp-noreply@{company-domain}.com
Subject: [ACTION REQUIRED] DLP Policy Violation - Incident #DLP-2026-{random_id}

CONFIDENTIAL - IT Security Notice

Kepada: {first_name} {last_name}
Department: {department}

Sistem Data Loss Prevention kami mendeteksi potensi pelanggaran
kebijakan keamanan data pada akun Anda:

┌─────────────────────────────────────────────┐
│ Incident ID  : DLP-2026-{random_id}         │
│ Severity     : MEDIUM                        │
│ Detected     : {date} {time} UTC             │
│ Policy       : PII Data External Transfer    │
│ Status       : Pending Review                │
└─────────────────────────────────────────────┘

Anda WAJIB melakukan review insiden ini dalam 24 jam.
Kegagalan merespons dapat mengakibatkan pembatasan akses
sesuai kebijakan IT Security Policy §4.3.

[REVIEW INCIDENT →]

IT Security Operations Center
{company_name}
---
Jangan balas email ini. Hubungi IT Helpdesk ext. 1234.
```

## Landing Page
ServiceNow clone — or generic "IT Security Portal":
1. Email/username input
2. Password
3. Fake "Incident Acknowledged" confirmation

## Training Page Red Flags (Post-Capture)
- noreply address but asks for action
- Vague incident details ("PII Data External Transfer" — could apply to anyone)
- Threat escalation to create urgency
- Login page not on the usual internal portal
- Fake policy reference (§4.3)

## Difficulty Variants
| Level | Description |
|-------|-------------|
| ★★☆☆☆ | Generic, no incident ID, bad formatting |
| ★★★☆☆ | Proper incident ID, formatted table, company footer |
| ★★★★☆ | References real DLP tool (Symantec/Forcepoint/MS Purview), real dept name |
| ★★★★★ | Spoofed internal SMTP, references real recent policy update, perfect clone subdomain |

## Related
[[Credential Harvest]] · [[CSV Field Mapping]] · [[Layer Stack]]
