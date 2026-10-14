# Census artifacts

Rendered-contrast censuses, copied here from `/tmp` when a pass finishes, because `/tmp` does not
survive a sandbox recycle and a number in the register without its artifact is a claim.

`browser/summarise_census.py <file> --routes ../browser/routes.txt` prints the summary; `--against`
diffs one pass against another (route coverage, live rows, element count).

| file | theme | build | result |
|---|---|---|---|
| `light97e.json` | light | #5 12:30Z | 97 routes (one wildcard entry per line at the time), 0 live |
| `light97g.json` | light | #6 13:17:35Z | 96/96, 6,626 elements, 0 live, wildcard measured=10 |
| `light97h.json` | light | #7 14:02:06Z | 96/96, 6,709 elements, 0 live, `worst_frame: true`, 5 routes/6 elements pinned |
| `dark97e.json` | dark | #5 12:30Z | 97 routes, `/reliability` + `/system-reliability` at 136 elements, 0 live |
| `dark97g.json` | dark | #6 13:17:35Z | 96/96 — the pass that found `UNKNOWN` at **4.16:1** (`#e7595d` on `#33252b`, a `--loss` ink on its own 12 % wash over `--raised`), the row F-126 pinned |
| `light97i.json` | light | #8 14:35Z | 96/96, 6,535 elements, 0 live, `worst_frame: true`, 12 animating elements pinned across 5 routes, 0 unresolved-by-method |
| `dark97i.json` | dark | #8 14:35Z | **the F-126 acceptance**: the 4.16:1 loss-on-loss row is gone and both reliability pages are back to 136 measured elements — but 8 elements read **4.50:1** (`#8d9399` `--text-muted` on `#342b1c`, the *warning* status tile) on `/reliability` + `/system-reliability`. That follow-on neutral-ink row was fixed in the working tree (`--text-dim`) and re-walked on build #9; this file is the record of what build #8 measured. |
| `light97j.json` | light | #9 15:18Z | 96/96 measured · 6361 elements · 1 route(s) with live rows (/notifications) |
| `dark97j.json` | dark | #9 15:18Z | 96/96 measured · 6364 elements · 0 route(s) with live rows · 0 live |
| `build10-chip-light.json` | light | #10 16:23Z | targeted re-walk of `/notifications`, `/reliability`, `/system-reliability` (3 routes, 298 elements) · **0 live** — the F-126 chip-on-chip row is gone. Not a whole-bundle pass: quote it for those three routes only. |
| `build10-chip-dark.json` | dark | #10 16:24Z | same three routes · **0 live** · reliability pages 136 measured each |
