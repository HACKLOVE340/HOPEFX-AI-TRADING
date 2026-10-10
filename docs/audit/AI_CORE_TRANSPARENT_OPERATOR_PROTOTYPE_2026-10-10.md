# AI Core Transparent Operator Prototype — 2026-10-10

## Review target

A read-only, deterministic prototype embedded in the existing `/ai-core` host. Open it in development with `/ai-core?prototype=transparent-operator`.

## Compact design brief

- **Goal:** let an operator understand what AI Core observed, why it responded, what is unknown, and what safe next step exists.
- **Human and feel:** an evidence-led operator presence; precise in robot form, warmer in human-guide form, compact in neutral form.
- **Entry and exit:** existing AI Core Presence tab → prototype query parameter → return to normal `/ai-core`.
- **System:** existing shell, tokens, panels, speech vocabulary, focus, and reduced-motion conventions.
- **Signature:** the presence follows the generated layer being explained and highlights the current evidence step.
- **Feedback:** short spatial focus motion, step progress, transcript, and explicit interruption controls; no urgency or decorative loops.
- **Rejecting:** hidden chain-of-thought and fake live values; no real network mutations or external actions.
- **Variants:** desktop/tablet/mobile responsive layout; keyboard, screen-reader, and reduced-motion paths.

## State and transition map

| From | Trigger | Guard/input | To | Container | Feedback | Recovery/exit |
|---|---|---|---|---|---|---|
| Entry | Open prototype query | Dev build only | Measured | Inline host surface | Prototype banner | Return to normal AI Core |
| Any state | Evidence state picker | Deterministic local control | Selected state | Inline | State label and explanation update | Select another state |
| Any state | Form picker | Robot/human/neutral | Selected form | Inline | Presentation changes, evidence stays identical | Select another form |
| Any state | Explain next/previous | Step exists | Evidence step | Inline + target panel | Focus target and progress marker | Stop or return |
| Any state | Follow target | Target has measured position | Follow on/off | Inline | Target outline and anchor badge | Disable follow |
| Any state | Reduced motion | User preference/control | Reduced motion | Inline | Instant focus, no travel | Re-enable |
| Any state | Pause/stop | Speech or guided step active | Paused/stopped | Inline | Status and transcript update | Resume or restart |
| Any state | Approve/revise/reject | Local review note | Decision recorded locally | Review panel | Decision status | Change decision locally |
| Unavailable | Retry | Prototype local only | Measured or unavailable | Inline | Simulated retry note | Return/choose state |

## Prototype proof boundary

This prototype uses local fixture data only. It does not call backend APIs, write reviews, export reports, use credentials, speak through a native provider, vibrate, scan, trade, or execute tools. Browser speech, native haptics, production panel coordinates, and production performance remain unverified.

The production decision after review must select one presentation form, one explanation card structure, and one target-following behavior. Losing variants and developer controls must be removed or absorbed into production behavior after approval.
