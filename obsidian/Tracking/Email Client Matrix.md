---
tags: [tracking, field-research]
---

# Email Client Matrix

Field test results — tracking method behavior per email client environment.

## Results

| Method | Mobile App | Web App | Desktop (accept) | Desktop (block) |
|--------|-----------|---------|-----------------|-----------------|
| `<img>` pixel | ✅ | ✅~ | ⚠️ ask user | ❌ blocked |
| CSS `background-image` | ✅ | ✅~ | ⚠️ ask user | ❌ blocked |
| Read-receipt | ⚠️ ask | ⚠️ ask | ⚠️ ask (default) | ⚠️ ask |
| JavaScript | ❌ | ❌ | ❌ | ❌ |

## Key Findings

- **JavaScript cannot be used** in the email body
- **Read-receipt** Outlook default = `always ask` → user can reject → not reliable
- **Desktop block mode** = zero pixel/CSS coverage → only link clicks can be detected
- **CSS background** sometimes gets through in clients that block `<img>` — worth stacking
- No single method is 100% reliable

## Implication

→ Need [[Layer Stack]] (4-layer combination) + [[Inference Engine]] to maximize coverage and derive `untracked_open`

## Coverage Estimate

| Environment | Combined Coverage |
|-------------|------------------|
| Mobile (Outlook/Gmail) | ~95% |
| Web (OWA/Gmail web) | ~90% |
| Desktop (accept mode) | ~80% |
| Desktop (block mode) | click-only + inference |
