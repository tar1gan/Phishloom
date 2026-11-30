---
tags: [scenario, module]
module: multistage.py
---

# Scenario: Multi-stage Campaign

Event-driven stage machine. A target only advances to the next stage if the trigger event from the previous stage is satisfied.

## Design Principle
Targets that don't engage in Stage 1 never see Stage 2 → more realistic, less noise.

## Stage Definition (campaign YAML)
```yaml
stages:
  - number: 1
    type: credential_harvest
    pretext: mental_health_survey
    trigger: null          # Stage 1 always launches when the campaign is active
  - number: 2
    type: callback
    trigger: cred_submitted  # only targets that submitted at stage 1
    config:
      email_subject: "Tindak lanjut: Verifikasi Akun Anda"
      callback_number: "+62-xxx-xxxx"
```

## Database
- `stages` table — flow definition per campaign
- `target_stage` table — current stage per target

## Engine Loop
Background asyncio task polls every N seconds:
```
for each target in campaign:
    current_stage = get_current_stage(target)
    next_stage = stages[current_stage + 1]
    trigger_event = next_stage.trigger_event
    
    if target has event matching trigger_event:
        arm next stage for this target
        launch next stage for this target
        update target_stage
```

## Example Flow: Email → Callback
```
Stage 1: Mental health survey email
  → Target clicks + submits creds (trigger: cred_submitted)
  
Stage 2: Follow-up email
  "Tim IT perlu verifikasi akun Anda. Hubungi helpdesk di +62-xxx"
  
Stage 3: Target calls (vishing)
  Operator conducts live vishing call
  → Record callback_initiated event manually
```

## Stage Types Available
- `credential_harvest` — any pretext
- `callback` — follow-up email prompting phone call
- `quishing` — QR code follow-up
- Custom: any ScenarioModule implementation

## Related
[[Credential Harvest]] · [[Quishing]] · [[Database Schema]] · [[Tracking Engine]]
