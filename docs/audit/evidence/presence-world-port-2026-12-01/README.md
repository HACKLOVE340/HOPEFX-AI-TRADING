# Presence world port: captures, 2026-12-01

Chromium (Playwright, `--use-gl=swiftshader`) against a local API
(`python run.py --mode api --broker paper`, its own Redis with the `.env`
password), signed in through the login page as the development superadmin with
TOTP. Commit `fbc8b42b2` (frontend rebuilt from it). No Mixamo or Rose file is
on this host, so every capture shows the built-in figure, and the caption says why.

| File | What it shows |
|---|---|
| `side-by-side-reference-vs-stage-1390x2000.png` | Left: `REFERENCE_RENDER_2026-11-30.png` (scene area). Right: the app's Stage at 1390x2000 (scene area) |
| `stage-1390x2000.png` | Stage (the World): glass panels, houses, rings, Summon and Super admin only pills, look-around, text equivalent |
| `command-1390x2000.png` | Command center after the overlap fixes: the wordmark has its own band, and the headroom readout is below the ring |
| `stage-phone-390x844.png`, `command-phone-390x844.png` | Phone width |
| `stage-reduced-motion-1390x2000.png` | OS reduced motion: one frame per change |
| `stage-2d-fallback-1390x2000.png` | WebGL refused: the approved artwork as Stage's 2D fallback, plus the text equivalent |
| `role-denied-admin-1390x2000.png` | Signed in as the development **admin**: `/ai-core` is a 404, so the presence is not shown |

Measured in the same run (card bounding boxes read twice, 6 s apart):
Stage 14 cards, 0 moved; Command center 6 cards, 0 moved. Jitter was **not
reproduced** here, so no jitter fix is claimed.

Still visibly different from the reference (judged by eye from the side by side, not measured):
- Houses are flat, bright blue; the reference's rooms are dark glass.
- Panels carry text only, with no sparkline, globe or chart.
- No cartoon character (the owner's Mixamo file is not installed here).
- The reference's corner write-ups are not ported.

Found, not fixed: **Command center at phone width overlaps**. The 12x9 grid
clips the PRESENCE and AGENTS cards and draws the headroom readout over the
MARKET card (`command-phone-390x844.png`).
