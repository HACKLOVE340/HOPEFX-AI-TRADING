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
| `tool_bus` rows repeat the same digests at 07:17:32 and 07:32:32. | Three tool calls, every 15 minutes, with the same digests. This looks like a scheduled sweep. Not verified as a fault. | **Open.** Needs the sweep's schedule checked before it is called a duplicate. |
| The table is readable and the retention note is accurate. | None. | No change. |

## Honest limits

- No browser is available in this sandbox, so no capture here is re-run. Each "fixed" item is covered by a test on behaviour or on the source, not by a look at the rendered page.
- The preview in capture 1 predates the current build. A redeploy from the branch head is needed before the figure can be judged.
