---
tags: [phishloom, index, moc]
---

# Phishloom — Map of Content

GoPhish companion module for authorized phishing simulations. Not a replacement — an orchestrator + enhancer.

> **Note for the public repo.** The documents in this vault explain concepts and designs using real-brand examples (M365, GWS, ServiceNow, GlobalProtect) because that's how AitM scenarios and corporate pretexts work in the field. The assets **shipped** in this repo have been neutralized: all landing pages use the fictional **Acme Corp** brand, with no logos or clones of real brands. `config/phishlets/` is intentionally empty — operators supply their own phishlets for engagements that already have authorization.

## Architecture
- [[System Overview]]
- [[Tracking Engine]]
- [[Database Schema]]

## Scenarios
- [[Credential Harvest]]
- [[AitM MFA Bypass]]
- [[Quishing]]
- [[Multi-stage]]

## Pretexts (3 Core)
- [[Mental Health Survey]]
- [[DLP Notification]]
- [[VPN Renewal]]

## Tracking
- [[Layer Stack]] — 4-layer email tracking method
- [[Email Client Matrix]] — field test results per client
- [[Inference Engine]] — untracked open logic

## Reporting
- [[CSV Field Mapping]]

## Status
- Blueprint: ✅ approved
- Implementation: ✅ complete (31 tests + smoke passing)
- Presentation deck: ✅ presentation/index.html
