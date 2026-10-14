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
| `light97i.json` | light | #8 14:35Z | the F-103 sweep's pass |
| `dark97i.json` | dark | #8 14:35Z | the F-126 acceptance pass |
