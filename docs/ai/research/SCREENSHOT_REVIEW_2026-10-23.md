# Screenshot review: what the owner's three captures show, and what was done

**Date:** 23 October 2026. **Source:** three captures attached to the conversation (IMG_3242, IMG_3243, IMG_3244). Each point below says whether it is fixed in code, verified by a test, or open.

## Capture 1: Presence (preview, 10:15)

| What it shows | Finding | Status |
|---|---|---|
| The figure is green, with a green band across the head. | The capture predates commit `ea2ef57`. In that build the body took the state tone (green), and the visor sat across the face. The current code uses `--presence-hue` for the body and a crown status light. | **Not verified on a live build.** Needs a redeploy and a look. |
| The dark pillars behind the figure. | That is `AIHubThreeScene` in world mode: the background, not the figure. | Noted. Not changed. |
| The five cards are light, grey and washed out on a dark page. | The card tokens resolved through the page's light theme. The presence stage is always dark. | **Fixed in code.** The card layer sets `data-theme="dark"`, so the dark presence tokens apply. Test: `presence_reference_zoom.test.tsx`. Not visually verified. |
| The Market card covers the figure's legs and the text "Nothing needs you…". | Layout: the Market card sits at the bottom centre, where the figure stands. | **Open.** Needs a visual check before a placement change. |
| The chat bubble covers the command bar and the search pill covers its left edge. | Global chrome, not the presence layer. | **Open.** Outside this change. |
| "66 of 96 actions wired" against the earlier "49 of 54". | The capture is from a different build from the one in the repo. Counts come from live data. | Noted. |

## Capture 2: AI Council

| What it shows | Finding | Status |
|---|---|---|
| "System Ops" three times in "Not measured", and three times as rows. | Each row is one read-only action, and the panel labelled rows by department only. Three actions on `system_ops` looked like three copies. | **Fixed in code.** Each row names its action. The "Not measured" line lists each department once. Tests: `ai_core_council_rows.test.tsx` (3 tests) and the existing council tests (7 passing in total). |
| "measured, no council rule yet" on several rows. | Reads that arrived but that the council has no rule to judge. The text is accurate but hard to read. | **Open.** A wording change to be decided with the owner. |
| The concern row runs under the chat bubble. | Global chrome. | **Open.** As above. |
| The page is in the light (cream) theme while Presence is dark. | AI Core tabs use the light theme. The owner's colour direction is blue-indigo for presence and gold for trading. | **Open.** This is a design decision, not a bug fix. |

## Capture 3: AI Core, Calls

| What it shows | Finding | Status |
|---|---|---|
| One reasoning call took 55,853 ms on `ollama`, `llama3.2:1b`. | Model latency, not a UI fault. | **Reported.** A latency budget or a faster model is a decision for the owner. |
| `tool_bus` rows repeat the same digests at 07:17:32 and 07:32:32. | Verified in code: `core/startup_factories.py` `init_ai_agent_sweep` runs `run_orchestrated_health_sweep` every `AI_AGENT_SWEEP_INTERVAL_S` seconds, default 900 (15 minutes), over `system_ops` by default. Identical digests mean the checked state did not change between runs. It is the scheduled sweep recording each run, not a duplicate write. | **Explained.** Not a fault. Whether each run should be written at all is a product choice for the owner. |
| The table is readable and the retention note is accurate. | None. | No change. |

## Follow-up: the council reading (owner's paste, same day)

| What it shows | Finding | Status |
|---|---|---|
| "11% agreement" in the synthesis. | Confidence is agreement among readings that took a stance, multiplied down by each missing measurement. One concern, no clears, and eight unknowns give 1/9. The number is correct for that formula, but the label said "agreement", which it is not. | **Fixed.** The label now reads "confidence", and the panel says what it measures and how many readings took a stance. |
| Rows marked "NOT MEASURED" whose text said "measured, no council rule yet". | The backend mapped measured readings with no rule to `unknown`, so they were drawn and listed as gaps. | **Fixed.** A new `no_rule` stance is drawn as a solid, muted node. It is listed on its own line, "Measured, no council rule yet", and it does not lower confidence. Only real gaps are under "Not measured". Tests: `test_ai_core_council.py`, `ai_core_council_rows.test.tsx`. |
| "System Ops" three times in the synthesis's unresolved list. | The list was built per action, not per department. | **Fixed at the source.** Unresolved and unmapped lists are one entry per department. |
| "1451 candidate secret matches, not confirmed; fixtures are included, so triage first." | Measured from the committed `.secrets.baseline`: 1,451 matches. 1,382 are "Hex High Entropy String". 1,355 are in three evidence JSON files under `docs/audit/evidence/`, probably hashes, not credentials. Only 26 are in test paths. The fixture split is a path heuristic, so it does not separate hashes from secrets. | **Improved, not resolved.** The reading now names the largest file group and the detector counts. Confirming any match is still a manual triage. Nothing is confirmed as a leak. |

## Contrast audit (presence and council tokens, WCAG 2.x)

Computed from the token values in `frontend/src/index.css`. Text needs 4.5:1, graphics 3:1. Glass cards are composited over the page colour.

| Theme | Pair | Ratio | Result |
|---|---|---|---|
| dark | muted text on page (#7a8087 on #0e1013) | 4.78:1 | pass (need 4.5) |
| dark | faint text on page (not measured chip) (#6e7681 on #0e1013) | 4.15:1 | **fail** (need 4.5) |
| dark | faint text on surface (#6e7681 on #14171b) | 3.91:1 | **fail** (need 4.5) |
| dark | dim text on page (#a8adb5 on #0e1013) | 8.45:1 | pass (need 4.5) |
| dark | presence heading on glass card (#c7d2fe on #0f1122) | 12.53:1 | pass (need 4.5) |
| dark | warn text on page (concern chip) (#f5a524 on #0e1013) | 9.34:1 | pass (need 4.5) |
| dark | bull text on page (clear chip) (#22c55e on #0e1013) | 8.36:1 | pass (need 4.5) |
| dark | bear text on page (#f43f5e on #0e1013) | 5.19:1 | pass (need 4.5) |
| dark | presence hue on page (figure, graphics) (#818cf8 on #0e1013) | 6.39:1 | pass (need 3.0) |
| dark | faint stroke on page (unknown node) (#6e7681 on #0e1013) | 4.15:1 | pass (need 3.0) |
| dark | warn stroke on page (concern node) (#f5a524 on #0e1013) | 9.34:1 | pass (need 3.0) |
| dark | bull stroke on page (clear node) (#22c55e on #0e1013) | 8.36:1 | pass (need 3.0) |
| dark | muted stroke on page (no-rule node) (#7a8087 on #0e1013) | 4.78:1 | pass (need 3.0) |
| light | muted text on page (#6b675f on #f4f2ee) | 5.03:1 | pass (need 4.5) |
| light | faint text on page (not measured chip) (#7d786f on #f4f2ee) | 3.92:1 | **fail** (need 4.5) |
| light | faint text on surface (#7d786f on #ffffff) | 4.39:1 | **fail** (need 4.5) |
| light | dim text on page (#57534a on #f4f2ee) | 6.85:1 | pass (need 4.5) |
| light | presence heading on glass card (#3730a3 on #fdfcfb) | 9.69:1 | pass (need 4.5) |
| light | warn text on page (concern chip) (#9a7010 on #f4f2ee) | 4.00:1 | **fail** (need 4.5) |
| light | bull text on page (clear chip) (#0b8f5a on #f4f2ee) | 3.69:1 | **fail** (need 4.5) |
| light | bear text on page (#c22f2f on #f4f2ee) | 5.02:1 | pass (need 4.5) |
| light | presence hue on page (figure, graphics) (#4f46e5 on #f4f2ee) | 5.62:1 | pass (need 3.0) |
| light | faint stroke on page (unknown node) (#7d786f on #f4f2ee) | 3.92:1 | pass (need 3.0) |
| light | warn stroke on page (concern node) (#9a7010 on #f4f2ee) | 4.00:1 | pass (need 3.0) |
| light | bull stroke on page (clear node) (#0b8f5a on #f4f2ee) | 3.69:1 | pass (need 3.0) |
| light | muted stroke on page (no-rule node) (#6b675f on #f4f2ee) | 5.03:1 | pass (need 3.0) |

**Fixed in code.** The council chips now use `--warn-ink` and `--ok-ink`. These are darker in the light theme and equal to the marks in the dark theme. The unknown chip uses `--text-muted`. `tests/unit/test_council_text_contrast.py` pins these against the real stylesheet.

## Colour-vision check (simulated, reproducible)

`scripts/colour_vision_audit.py` simulates protanopia, deuteranopia and tritanopia (Machado et al. 2009, severity 1.0) and measures CIE76 delta-E between the colours that must be told apart. A delta-E of about 20 or more is clearly separate in practice. Below about 10, two colours look alike.

| Pair | Theme | Normal | Protan | Deutan | Tritan | Reading |
|---|---|---|---|---|---|---|
| Council concern vs clear node | dark | 87.7 | 22.7 | 36.4 | 88.5 | Separate under every simulation. |
| Council concern vs clear node | light | 63.6 | 33.4 | 40.5 | 63.6 | Separate under every simulation. |
| Council concern vs not-measured node | dark | 84.8 | 81.9 | 83.5 | 56.2 | Separate. The not-measured node is also dashed. |
| Council clear vs not-measured node | dark | 80.1 | 61.6 | 47.5 | 44.8 | Separate. |
| Council chip inks, concern vs clear | light | 54.2 | 26.5 | 33.7 | 54.6 | Separate. |
| Presence hue vs clear | dark | 128.9 | 105.7 | 93.4 | 31.3 | Separate. |
| **Trading bull vs bear** | dark | 132.5 | 48.8 | **8.1** | 132.3 | **Not separable by hue under deuteranopia.** |

**Conclusion for the council.** The stance colours can be told apart under all three simulations, so colour is not the only cue. The stance is also in the row text ("concern", "clear", "not measured", "no rule yet") and, for the not-measured node, in the dash.

**Trading bull and bear: triage (`scripts/bullbear_triage.py`, heuristic).** 27 files use bull or bear colour. Most of them also carry a sign or direction in the text (for example signed P&L, BUY and SELL labels, arrows). Three files carry no sign hint at all:

- `ui/StatusDot.tsx`: **fixed.** Without a visible label, the dot was colour-only. It now gives the status name to screen readers and in the tooltip. `status_dot_not_colour_only.test.tsx` pins this. The visible dot is still colour-only when a caller passes no label. The dot is decorative, so this is a caller choice.
- `ui/Badge.tsx`: shows whatever text its caller passes, so direction depends on the caller. Not changed.
- `terminal/AccountBar.tsx`: P&L is a number that carries its own minus sign. Not changed.

**Still open, owner decision.** Bull and bear are almost identical in hue under deuteranopia (delta-E 8.1). Changing the trading colours is a design decision. The triage shows the information is mostly also in text, so this is a lower-severity issue than the raw numbers suggest.

**Open, owner decision.** `--text-faint` is below 4.5:1 on the page and surfaces in both themes. It is used across the app, not only in the council, so changing its value is a global design change. The council and presence panels no longer depend on it for text. The colour-vision check on the stance colours (concern amber, clear green, unknown grey) is not done. Stance is also carried by shape and dash, so it does not depend on hue alone, but this has not been tested with simulated colour blindness.

## Honest limits

- No browser is available in this sandbox, so no capture here is re-run. Each "fixed" item is covered by a test on behaviour or on the source, not by a look at the rendered page.
- The preview in capture 1 predates the current build. A redeploy from the branch head is needed before the figure can be judged.
