# Branch inventory, 2026-11-12

Read-only measurement for the "one project line" consolidation. Counts are from `git fetch --unshallow`
of all three repos; "B/A" is `git rev-list --left-right --count origin/main...<ref>` (behind/ahead);
"cherry" is `git cherry origin/main <ref>` (`+` = patch not in main). Only PR #414 is open (GitHub
`list_pull_requests state=open`); the other 104 `pr/*` refs are closed or merged PRs, not re-queried
one by one. CI status for #414 was not read.

## HOPEFX-AI-TRADING (origin/main = e71fa09e3, 2026-11-08)

| Branch | Last commit | B/A | Merge base | Files vs main | Cherry | PR | Class | Evidence |
|---|---|---|---|---|---|---|---|---|
| claude/brave-hamilton-f9ih9s | 2026-11-12 Claude | 3/117 | 10be56ab (real) | 513 | +116/116 | none | VALUABLE-UNMERGED | The working line; contains the two Claude branches below. Dry-run `merge --no-ff origin/main`: clean, 0 conflicts |
| claude/hopefx-60-domain-register | 2026-11-11 | 3/84 | 10be56ab | 361 | +84/84 | #414 open, draft, base main | SUPERSEDED | Strict ancestor of brave-hamilton (0 commits unique) |
| claude/local-ci | 2026-11-09 | 3/63 | 10be56ab | 334 | +63/63 | none found | SUPERSEDED | Ancestor of brave-hamilton |
| claude/arena-60-domain-register | 2026-11-08 | 3/1 | 10be56ab | 4 | +1/1 | none found | SUPERSEDED | `git cherry brave-hamilton` = 0 unique |
| chore/regenerate-lockfile | 2026-11-07 | 99/2 | 1b3f2ed6 | 2 | +1/2 | #413 merged | SUPERSEDED | Lock + cover.png; main moved 99 commits and regenerates both |
| codex/scale-concurrency-20261013 | 2026-11-06 | 159/1 | 60733a5c | 0 | +0/1 | #410 merged | ALREADY-IN-MAIN | No file diff |
| arena/340fc2bc-hopefx-ai-trading | 2026-10-19 | 1072/214 | da63e400 and eb367d49 (two bases) | 1594 | +213/214 | none | ABANDONED (confirm) | 1,072 behind; diff vs main is -948k/+141k lines, i.e. a stale fork of the pre-#315 tree. Owner should confirm nothing is wanted |
| gh-pages | 2026-03-29 | 7990/50 | NONE | 0 | +49/50 | n/a | UNKNOWN | Unrelated history by design (Pages publish branch); do not merge |

## `pr/*` refs (105)

| Class | Count | Rule / evidence |
|---|---|---|
| ALREADY-IN-MAIN | 66 | ancestor of main (62) or every patch equivalent in main (4: #300, #301, #311, #318) |
| STALE-BASE (SUPERSEDED/ABANDONED) | 34 | 1 commit each, 1,700-2,626 behind main: 19 dependabot, 14 HACKLOVE340 (lockfile regenerations, #399/#402/#403/#405 "Ai ..." squashes, #344-#353, #390), 1 Vercel analytics (#313). Not individually diffed |
| UNKNOWN | 5 | #393, #396, #411 (lockfile, 99 behind, same family as #413), #395 (copilot, 240 behind, 16 unique patches: test(ml) fixtures), #414 = hopefx-60-domain-register (see above) |

Note: #392 (arena/ba94b376, 70 unique patches, 1,077 behind) is counted in the 34 STALE-BASE refs only by the behind-count rule; treat as ABANDONED pending owner confirmation, not as verified-empty.

## hopefx-ai-execution-kits (main = 2412e62, 2026-10-14)

| Branch | B/A | Files | Cherry | Class |
|---|---|---|---|---|
| docs/runner-allowlist-approval | 0/1 | 3 | +1 | VALUABLE-UNMERGED (fast-forward of main, 1 docs commit) |

## hopefx-ai-job-runner (main = e535322, 2026-10-12)

| Branch | B/A | Files | Cherry | Class |
|---|---|---|---|---|
| ci/runner-verification | 0/1 | 1 | +1 | VALUABLE-UNMERGED (ff) |
| feature/approved-execution-kits | 0/4 | 42 | +4 | VALUABLE-UNMERGED (ff) |
| manus/current-main-path-containment-20261012 | 1/0 | 0 | 0 | ALREADY-IN-MAIN |
| manus/hardening-p0 | 4/2 | 22 | +2 | SUPERSEDED (main has containment merge; confirm) |
| manus/phase3-integrated | 4/5 | 22 | +3 | UNKNOWN (diverged from main; owner to decide) |

## Totals (named branches, 3 repos, excluding `pr/*`)

ALREADY-IN-MAIN 2, SUPERSEDED 6, VALUABLE-UNMERGED 4, ABANDONED 1, UNKNOWN 2 (gh-pages, phase3-integrated).
