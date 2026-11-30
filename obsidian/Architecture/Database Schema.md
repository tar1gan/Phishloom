---
tags: [architecture, database]
---

# Database Schema

SQLite for POC. Schema uses no SQLite-specific features → PostgreSQL migration = change connection string only.

## Core Tables

### campaigns
| column | type | notes |
|--------|------|-------|
| id | TEXT PK | UUID |
| name | TEXT | |
| scenario_type | TEXT | credential_harvest \| aitm_mfa \| quishing \| multistage |
| pretext | TEXT | mental_health \| dlp \| vpn_renewal |
| status | TEXT | draft\|armed\|active\|monitoring\|closed |
| config | TEXT | JSON blob |
| gophish_campaign_id | INT | foreign ref |

### targets
| column | type |
|--------|------|
| id | TEXT PK |
| email | TEXT |
| first_name, last_name | TEXT |
| position, department, segment | TEXT |
| tags | TEXT (JSON array) |

### campaign_targets
Many-to-many. `status`: pending → sent → engaged → completed

### tokens
| column | type | notes |
|--------|------|-------|
| token | TEXT PK | `{camp_short}-{target_short}-{channel_code}-{random8hex}` |
| campaign_id | TEXT | |
| target_id | TEXT | |
| channel | TEXT | EL\|EP\|QR\|LP\|CB\|EX\|CSS\|ASSET\|DOC |
| payload_url | TEXT | redirect destination |

### events ← source of truth
| column | type |
|--------|------|
| id | TEXT PK |
| token | TEXT FK |
| campaign_id | TEXT | denormalized |
| target_id | TEXT | denormalized |
| event_type | TEXT | see [[Tracking Engine]] |
| channel | TEXT | |
| timestamp | TEXT | |
| source_ip | TEXT | |
| user_agent | TEXT | |
| metadata | TEXT | JSON — scenario-specific payload |

### submissions
Plain text credential storage per engagement requirement.
| column | notes |
|--------|-------|
| username | plain text |
| password | plain text |
| otp | plain text |
| form_fields | JSON — all raw form fields |
| browser_fingerprint | JSON — screen, timezone, lang |
| geo | JSON — country, city |
| time_on_page | seconds |

### stages + target_stage
Multi-stage flow definition + per-target progress. See [[Multi-stage]].

### pretext_templates
Reusable email + landing configs. See [[Mental Health Survey]] [[DLP Notification]] [[VPN Renewal]].

### evilginx_sessions
Cached AitM captures. Correlated to targets via token in lure URL query param. See [[AitM MFA Bypass]].

## Related
[[System Overview]] · [[CSV Field Mapping]]
