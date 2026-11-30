---
tags: [pretext, credential-steal]
difficulty: ★★ to ★★★★★
authority: IT Infrastructure
target: remote/hybrid workers
expected-click-rate: 40-55%
---

# Pretext: VPN Access Renewal

## Psychology
**Fear of Losing Access + Routine Familiarity + Remote Work Dependency**

VPN = lifeline for remote/hybrid workers. Renewal requests are common and expected. Time-bound fear ("expires tomorrow"). Simple action — "just re-login" feels low-risk → guard drops.

## Attack Flow
```
Email from "IT Infra" → click link → VPN portal clone (GlobalProtect/FortiClient)
→ "Re-authenticate to extend access"
→ Credential harvested → "Akses berhasil diperpanjang hingga {date+90days}"
→ Training awareness page
```

## Email Template (Mixed EN/ID)
```
From: it-infrastructure@{company-domain}.com
Subject: VPN Access Renewal Required - Expires {expiry_date}

Yth. {first_name},

Akses VPN Anda akan berakhir pada {expiry_date}.
Untuk memastikan konektivitas remote tidak terganggu,
silakan lakukan perpanjangan akses sebelum tanggal tersebut.

Informasi akses Anda:
• Username  : {email}
• VPN Group : {department}-vpn
• Berlaku   : {current_date} s/d {expiry_date}
• Status    : ⚠ Perlu Perpanjangan

[PERPANJANG AKSES VPN →]

Proses perpanjangan memerlukan verifikasi ulang kredensial
sebagai bagian dari kebijakan Zero Trust Security.

Jika akses tidak diperpanjang, koneksi VPN akan otomatis
dinonaktifkan pada {expiry_date} pukul 23:59 UTC.

IT Infrastructure Team — Helpdesk: ext. 5555
```

## Landing Page
VPN web portal clone — match target environment:
- GlobalProtect (Palo Alto)
- FortiClient Web Portal
- Cisco AnyConnect

Progressive: username → password → "Renewal successful" confirmation page

## Training Page Red Flags (Post-Capture)
- Link points to an external URL, not the internal VPN client
- Credential request via web form — VPN renewal is usually done via IT portal/ticket
- "Zero Trust" jargon used to justify an unreasonable credential request
- Fabricated expiry date — doesn't match the actual VPN lease
- "Automatically deactivated" — artificial urgency

## Difficulty Variants
| Level | Description |
|-------|-------------|
| ★★☆☆☆ | Generic VPN portal, no personalization |
| ★★★☆☆ | Correct VPN product branding, personalized username + VPN group |
| ★★★★☆ | Clone exact VPN web portal UI, uses real IT team names from LinkedIn/website |
| ★★★★★ | Subdomain on company-lookalike, valid SSL cert, matches real renewal cycle timing |

## Related
[[Credential Harvest]] · [[CSV Field Mapping]] · [[Layer Stack]]
