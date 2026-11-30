---
tags: [pretext, credential-steal]
difficulty: ★★ to ★★★★★
authority: HR / People & Culture
target: all-employees
expected-click-rate: 35-50%
---

# Pretext: Employee Mental Health Survey

## Psychology
**Obligation + Empathy + Normalization**

Post-COVID mental health programs have become common in modern corporate culture. Employees feel obliged to participate. Emotional topics → critical thinking drops. External survey tools (Forms, SurveyMonkey) are common → external links aren't suspicious.

## Attack Flow
```
Email from "HR" → click link → Microsoft Forms clone
→ "Log in with your corporate account to verify identity before filling it in"
→ Credential harvested → redirect ke survey asli (real Google Form)
→ Training awareness page
```

## Email Template (Mixed EN/ID)
```
From: hr-wellbeing@{company-domain-typo}.com
Subject: [Wajib] Survey Kesehatan Mental Karyawan Q3 2026

Yth. {first_name},

Sebagai bagian dari program Employee Wellbeing, Divisi People & Culture
mengadakan survey kesehatan mental yang WAJIB diisi oleh seluruh karyawan.

Survey ini bersifat anonim dan hasilnya akan digunakan untuk
meningkatkan program kesejahteraan karyawan.

[MULAI SURVEY →]

Batas waktu: {deadline}
Durasi pengisian: ±5 menit

Terima kasih,
Tim People & Culture
{company_name}
```

## Landing Page
Microsoft Forms clone — progressive:
1. Email input
2. Corporate SSO "verification" (password capture)
3. Redirect to real survey (for realism)

## Training Page Red Flags (Post-Capture)
- Sender domain differs from the company's official domain
- External link, not an internal portal
- Login request for a supposedly "anonymous" survey — contradiction!
- Artificial urgency ("mandatory to fill out")

## Difficulty Variants
| Level | Description |
|-------|-------------|
| ★★☆☆☆ | Obvious typo domain, generic greeting, no branding |
| ★★★☆☆ | Correct-looking domain, personalized name, company logo |
| ★★★★☆ | Spoofed internal domain, reference manager name, real HR template style |
| ★★★★★ | Sent from compromised internal mailbox, perfect clone |

## Related
[[Credential Harvest]] · [[CSV Field Mapping]] · [[Layer Stack]]
