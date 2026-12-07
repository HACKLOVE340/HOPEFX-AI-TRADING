# Branch salvage triage, 2026-11-13

Scope: the conflicting patches of `arena/340fc2bc-hopefx-ai-trading` and the non-dependency `pr/*` patches (185 unique patches). Rule from the owner: port only a fix whose defect is STILL present on current `origin/main`, proven by running a test on main first. Method: each patch's own test files were copied into a clean `origin/main` checkout and run on 3.12 (`-x`); pass = ALREADY-FIXED-ON-MAIN, fail = candidate, then triaged by the failure. Areas come from the changed code paths. Nothing was force-applied.

## Counts

| Area | PORTED | ALREADY-FIXED-ON-MAIN | OBSOLETE | NEEDS-OWNER-DECISION |
|---|---:|---:|---:|---:|
| money | 0 | 0 | 0 | 4 |
| exec | 0 | 5 | 0 | 8 |
| sec | 2 | 3 | 0 | 4 |
| ml | 1 | 0 | 0 | 0 |
| other | 1 | 6 | 122 | 29 |
| total | 4 | 14 | 122 | 45 |

Limits: "NEEDS-OWNER-DECISION" with a missing module/file means the patch belongs to a feature stack (e.g. `ai.media`, `hopefx_runner`, `execution-kits/`) absent from main, so porting one patch is not a fix. A docs-only patch is listed OBSOLETE because it changes no behaviour.

Not yet isolated (honest limit): the NEEDS-OWNER rows whose evidence is a bare assertion failure on main (for example `c9ac9169a` superadmin phantom zeros, `4ecc17fbd` backtest all-symbols, `a7e02e112` watchlist, `1297c4510` leaderboard durable ranking, `78b71f0a3` order book decisions, `6f4655d4b` REDIS_URL sites) may hide a real still-present defect; each needs a per-patch look before it is called obsolete. Ported fixes are listed with their commit; `security/diagnostics.py` and the census gate from `874d0ad98` were deliberately not taken.

## Triage table

| Area | Patch | Source | Subject | Status | Evidence |
|---|---|---|---|---|---|
| money | 0cac25308 | pr/405 | Lifecycle audit guidance  (#404) | NEEDS-OWNER-DECISION | code without a runnable test pair of its own, so not proven on main |
| money | 1a065a184 | pr/399 | Ai gateway  (#398) | NEEDS-OWNER-DECISION | test fails on main (E       auth.service.TokenRevocationUnavailable: Token revocation store is unavailable; refusing the); not yet isolated to a defect |
| money | 79a40b45c | pr/402 | Ai mobile group (#401) | NEEDS-OWNER-DECISION | code without a runnable test pair of its own, so not proven on main |
| money | 7c999691d | pr/403 | AI chart proven  (#397) | NEEDS-OWNER-DECISION | code without a runnable test pair of its own, so not proven on main |
| exec | 2fce5203e | arena/340fc2bc,pr/392 | F-78: the highest-risk actions are authorized by a proof of the person | ALREADY-FIXED-ON-MAIN | its own test(s) pass on origin/main: 49 passed in 10.60s |
| exec | 3bc1297b8 | arena/340fc2bc,pr/392 | F-93: an advanced order was reported as submitted while nothing held i | ALREADY-FIXED-ON-MAIN | its own test(s) pass on origin/main: 52 passed in 2.00s |
| exec | a690cb409 | arena/340fc2bc,pr/392 | F-77: the pre-trade decision now outlives the response it was made in | ALREADY-FIXED-ON-MAIN | its own test(s) pass on origin/main: 29 passed in 1.94s |
| exec | d3e894492 | arena/340fc2bc,pr/392 | F-75: the operator surface gets its authorized action path — request,  | ALREADY-FIXED-ON-MAIN | its own test(s) pass on origin/main: 21 passed in 2.49s |
| exec | daf6eb51f | arena/340fc2bc,pr/392 | WP-10 (backend): saved views, and the counts-match-the-scope rule as a | ALREADY-FIXED-ON-MAIN | its own test(s) pass on origin/main: 19 passed in 3.18s |
| exec | 1c763ed92 | arena/340fc2bc | Every traded symbol has a long history now — and the run says which ki | NEEDS-OWNER-DECISION | depends on code/files absent from main (E       ModuleNotFoundError: No module named 'backtesting.symbol_history'); feature stack, not a single fix |
| exec | 587c0d1ad | arena/340fc2bc,pr/392 | F-141/F-142: show real pre-trade limits, restore breach listening, pro | NEEDS-OWNER-DECISION | test fails on main (E       AssertionError: The gate's comment blocks number 1-10 because `position_state` was inserted ); not yet isolated to a defect |
| exec | 67f1ca3f3 | arena/340fc2bc,pr/392 | F-131…F-136: a page reading fields its API never sent, one flag with t | NEEDS-OWNER-DECISION | test fails on main (E       AssertionError: assert 'Broker not initialised' in 'Authentication required'); not yet isolated to a defect |
| exec | 6f4655d4b | arena/340fc2bc,pr/392 | F-33 closed: 26 remaining REDIS_URL sites → 0, ratchet zero-tolerance | NEEDS-OWNER-DECISION | test fails on main (E       AssertionError: assert <starlette.responses.JSONResponse object at 0x7fa0cd005130> == {'read); not yet isolated to a defect |
| exec | 78b71f0a3 | arena/340fc2bc | feat(orders): the book, its decisions, and a ticket that shows its own | NEEDS-OWNER-DECISION | depends on code/files absent from main (E       KeyError: 'measured'); feature stack, not a single fix |
| exec | 894df5667 | arena/340fc2bc | Fold main, PR #386 and PR #385 into the owner's newest arc; clear ever | NEEDS-OWNER-DECISION | depends on code/files absent from main (E   ModuleNotFoundError: No module named 'ai.media'); feature stack, not a single fix |
| exec | bd913d7fe | arena/340fc2bc | Every symbol's regime is its own, and the AI core can finally reach th | NEEDS-OWNER-DECISION | depends on code/files absent from main (E       FileNotFoundError: [Errno 2] No such file or directory: '/tmp/wt-main/execution-ki); feature stack, not a single fix |
| exec | cdc6ae3e3 | arena/340fc2bc | Derive the permitted instruments from one catalogue, so nine symbols s | NEEDS-OWNER-DECISION | test fails on main (E       AssertionError: Trading.tsx no longer reads the shared symbol catalogue. If the page has gro); not yet isolated to a defect |
| sec | 3651156d1 | arena/340fc2bc,pr/392 | The revocation store opens the deployment's Redis, or nothing (F-33, s | ALREADY-FIXED-ON-MAIN | its own test(s) pass on origin/main: 8 passed in 0.89s |
| sec | bad54f906 | arena/340fc2bc,pr/392 | Readiness follows the auth store, and the 503 names it (F-33, part) | ALREADY-FIXED-ON-MAIN | its own test(s) pass on origin/main: 10 passed in 9.30s |
| sec | c1165c554 | arena/340fc2bc,pr/392 | F-128/129/130: three live defects found while verifying F-47 — and fix | ALREADY-FIXED-ON-MAIN | F-129/F-130 tests (10) pass on origin/main; F-128 `_sharpe_se` already returns None on main |
| sec | 2c8b75312 | arena/340fc2bc,pr/392 | F-84: the step-up surface, driven end-to-end — and the two defects tha | NEEDS-OWNER-DECISION | test fails on main (E       auth.service.TokenRevocationUnavailable: Token revocation store is unavailable; refusing the); not yet isolated to a defect |
| sec | aebfa394b | arena/340fc2bc | Close the seven sweep failures at their causes, not by relaxing the ga | NEEDS-OWNER-DECISION | depends on code/files absent from main (E       AttributeError: module 'pre_commit_coverage' has no attribute '_EXPLICIT_PAIRINGS'); feature stack, not a single fix |
| sec | cbd01c830 | arena/340fc2bc,pr/392 | F-43 + F-38: the neutral ramp follows the theme, and the palette clear | NEEDS-OWNER-DECISION | code without a runnable test pair of its own, so not proven on main |
| sec | ddf2a15ce | arena/340fc2bc,pr/392 | Remediate dependency chains and repair public record/credential contro | NEEDS-OWNER-DECISION | dependency/lock refresh (oauthlib pin, braces patch): use scripts/refresh_security_lock.py per CLAUDE.md, not a cherry-pick |
| sec | 874d0ad98 | arena/340fc2bc | F-50 reader half: a read that failed is not an empty answer, and the c | PORTED | commit 7d7233b44 (api/ + tests, adapted; security/diagnostics.py and census gate not taken): loaders returned [] for unreadable store |
| sec | dff2c3106 | arena/340fc2bc | A superadmin control with no store no longer reports that it acted (F- | PORTED | commit 92bcdbc1b: block_ip & 18 more controls answered ok:true with no store; new test failed on main, passes |
| ml | ce40a23a5 | pr/390 | fix: require human authorization for model promotion | PORTED | commit 6c2c54ded: auto-promotion by the background loop; test failed on main, 163 pass after (endpoint half already on main) |
| other | 0457cafa5 | arena/340fc2bc,pr/392 | F-103 closed: dark grounds and fixed-role rgba swept, 76 chip fills pi | ALREADY-FIXED-ON-MAIN | its own test(s) pass on origin/main: 14 passed in 1.90s |
| other | 1742cb082 | arena/340fc2bc,pr/392 | geospatial: the map and location surface an operator can reach | ALREADY-FIXED-ON-MAIN | its own test(s) pass on origin/main: 41 passed in 4.56s |
| other | 3a876e279 | arena/340fc2bc,pr/392 | F-88, F-89: the sandbox recycle found two things the register had assu | ALREADY-FIXED-ON-MAIN | its own test(s) pass on origin/main: 18 passed in 37.84s |
| other | 8828ba02a | arena/340fc2bc,pr/392 | F-99: the app could not be rendered in a hosted preview | ALREADY-FIXED-ON-MAIN | its own test(s) pass on origin/main: 16 passed in 1.15s |
| other | 8c29b5d4e | arena/340fc2bc,pr/392 | F-76: the AI Hub's tool surface stops reporting a denial as a success | ALREADY-FIXED-ON-MAIN | its own test(s) pass on origin/main: 10 passed in 1.24s |
| other | d700308f1 | arena/340fc2bc,pr/392 | F-98: the replay session's own transport, and a ticket that lied twice | ALREADY-FIXED-ON-MAIN | its own test(s) pass on origin/main: 6 passed, 2 warnings in 5.24s |
| other | 020d4b692 | arena/340fc2bc | F-267 (F198): the last unreachable page — /mobile | NEEDS-OWNER-DECISION | test fails on main (E       AssertionError: these declared SPA routes answered with something other than the built shell); not yet isolated to a defect |
| other | 0c1d66461 | arena/340fc2bc | The requested window is honoured on the committed path too, and the li | NEEDS-OWNER-DECISION | depends on code/files absent from main (E       ModuleNotFoundError: No module named 'backtesting.symbol_history'); feature stack, not a single fix |
| other | 1297c4510 | arena/340fc2bc,pr/392 | F-137 + MC-19/MC-20: the leaderboard ranks from the durable store, the | NEEDS-OWNER-DECISION | test fails on main (E       assert 503 == 404 E        +  where 503 = <Response [503 Service Unavailable]>.status_code); not yet isolated to a defect |
| other | 34b314e78 | arena/340fc2bc | A job now carries the identity of the code that will run it | NEEDS-OWNER-DECISION | depends on code/files absent from main (E       FileNotFoundError: [Errno 2] No such file or directory: '/tmp/wt-main/execution-ki); feature stack, not a single fix |
| other | 3d6bbab37 | arena/340fc2bc | Record the live allowlist proof, and land the coverage budget the firs | NEEDS-OWNER-DECISION | code without a runnable test pair of its own, so not proven on main |
| other | 3d715d8a4 | arena/340fc2bc | ai hub: one console, nineteen real routes — the megapage is split, and | NEEDS-OWNER-DECISION | test fails on main (E       AssertionError: a regex containing a quote hid a real fetch E       assert ['frontend/sr...g); not yet isolated to a defect |
| other | 4a30d8e60 | arena/340fc2bc | F-35, F-274..F-276: the doors that could not be relabelled now act in  | NEEDS-OWNER-DECISION | depends on code/files absent from main (E   ImportError: cannot import name 'docs_library' from 'api' (/tmp/wt-main/api/__init__.p); feature stack, not a single fix |
| other | 4d735c6bf | arena/340fc2bc | Density: the blotter's banked spacing literals become ultra-exact role | NEEDS-OWNER-DECISION | code without a runnable test pair of its own, so not proven on main |
| other | 4ecc17fbd | arena/340fc2bc | backtest: run ALL available symbols (owner directive 2026-10-15) | NEEDS-OWNER-DECISION | test fails on main (E       assert None == 0.5); not yet isolated to a defect |
| other | 504f5674c | arena/340fc2bc | Repair the journal contract on a clean checkout; close F-202, F-203, F | NEEDS-OWNER-DECISION | depends on code/files absent from main (E       AttributeError: module 'pre_commit_coverage' has no attribute '_EXPLICIT_PAIRINGS'); feature stack, not a single fix |
| other | 54e948701 | arena/340fc2bc | Add bounded temporary chat subagents through the existing tool runtime | NEEDS-OWNER-DECISION | test fails on main (E       AssertionError: False is not true : missing child factory); not yet isolated to a defect |
| other | 6382d2c0f | arena/340fc2bc | Serve the real pricing page; give the public pages a record and a word | NEEDS-OWNER-DECISION | test fails on main (E       AssertionError: these declared SPA routes answered with something other than the built shell); not yet isolated to a defect |
| other | 6b07ae019 | arena/340fc2bc | Make the capability policy apply to every agent, and stop the bus auth | NEEDS-OWNER-DECISION | depends on code/files absent from main (E   ImportError: cannot import name 'agent_capabilities' from 'ai.departments' (/tmp/wt-ma); feature stack, not a single fix |
| other | 76be82371 | arena/340fc2bc | Make /nuclear say what it knows and stop it claiming what it does not | NEEDS-OWNER-DECISION | test fails on main (E       AssertionError: these endpoints have no auth gate this check can find, and are not on the de); not yet isolated to a defect |
| other | 9a8626e08 | arena/340fc2bc | F-149+F-150: the repo-wide lint gate and the package-ownership gate no | NEEDS-OWNER-DECISION | test fails on main (E       AssertionError: {"detail":"eval suite could not run: test_a_failing_report_is_filed_and_the_); not yet isolated to a defect |
| other | 9daa1fd85 | arena/340fc2bc | The readiness probe stops contradicting the startup gate (F-34) | NEEDS-OWNER-DECISION | depends on code/files absent from main (E   ImportError: cannot import name '_startup_component' from 'api.health' (/tmp/wt-main/a); feature stack, not a single fix |
| other | 9dfaec125 | arena/340fc2bc,pr/392 | The landing page draws, and a refusal is not a zero | NEEDS-OWNER-DECISION | test fails on main (E       sqlite3.OperationalError: no such table: market_data E       sqlalchemy.exc.OperationalError); not yet isolated to a defect |
| other | a150181b1 | arena/340fc2bc | F-262..F-265: one read, many surfaces — the board stops needing wiring | NEEDS-OWNER-DECISION | code without a runnable test pair of its own, so not proven on main |
| other | a66b8b7ae | arena/340fc2bc | Close the job console's loop: the runner's own history, and artifacts  | NEEDS-OWNER-DECISION | depends on code/files absent from main (E       ModuleNotFoundError: No module named 'hopefx_runner'); feature stack, not a single fix |
| other | a7e02e112 | arena/340fc2bc | feat(watchlist): the board edits itself, and a first add keeps the boa | NEEDS-OWNER-DECISION | test fails on main (E       AssertionError: assert ['AUDUSD'] == ['XAUUSD', 'E...SD', 'AUDUSD'] E         ); not yet isolated to a defect |
| other | aaa64a025 | arena/340fc2bc | The seven workspaces drill down, and the ratchet that measures it is w | NEEDS-OWNER-DECISION | depends on code/files absent from main (E       KeyError: 'frontend/src/pages/Alpha.tsx'); feature stack, not a single fix |
| other | b3e9ed408 | arena/340fc2bc | Every page offers every traded symbol, and the price channel can send  | NEEDS-OWNER-DECISION | depends on code/files absent from main (E       FileNotFoundError: [Errno 2] No such file or directory: '/tmp/wt-main/frontend/src); feature stack, not a single fix |
| other | b50c712e1 | arena/340fc2bc,pr/392 | F-95..F-97: the supervised-agent surface an operator can actually reac | NEEDS-OWNER-DECISION | test fails on main (E       AssertionError: {"detail":"eval suite could not run: test_a_failing_report_is_filed_and_the_); not yet isolated to a defect |
| other | c73c41d57 | arena/340fc2bc | fix(ai-core): derive the defensive strip's claims from its payload | NEEDS-OWNER-DECISION | depends on code/files absent from main (E       KeyError: 'status'); feature stack, not a single fix |
| other | c9ac9169a | arena/340fc2bc | fix(superadmin): a figure no source answered for is an em dash and a r | NEEDS-OWNER-DECISION | test fails on main (E       AssertionError: {"detail":"Superadmin nuclear operations require 2FA verification. Log in ag); not yet isolated to a defect |
| other | e773a9088 | arena/340fc2bc | Stop handing the contaminated history to every job that does not pin o | NEEDS-OWNER-DECISION | depends on code/files absent from main (E       ModuleNotFoundError: No module named 'hopefx_runner'); feature stack, not a single fix |
| other | ee0141534 | arena/340fc2bc | AI Command Center made real; MA crossover confidence dead-lock fixed;  | NEEDS-OWNER-DECISION | test fails on main (E       sqlite3.OperationalError: no such table: market_data E       sqlalchemy.exc.OperationalError); not yet isolated to a defect |
| other | ee965aaf4 | arena/340fc2bc | feat(ui): a drill-down that reaches five levels, on the page it belong | NEEDS-OWNER-DECISION | depends on code/files absent from main (E       KeyError: 'status'); feature stack, not a single fix |
| other | f7c2cf580 | arena/340fc2bc | Stage bounded animation contracts and renderer supervision | NEEDS-OWNER-DECISION | depends on code/files absent from main (E   ModuleNotFoundError: No module named 'ai.media'); feature stack, not a single fix |
| other | 003d8afb8 | arena/340fc2bc | docs: register whole application Arena repair directive | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 006d22706 | arena/340fc2bc | fix(routes): /superadmin serves the console instead of rewriting the a | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 018a4e3e0 | arena/340fc2bc | every AI surface identifies itself as AI, with the measured route besi | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 05a0b2594 | arena/340fc2bc | feat(dashboard): the desk as records, and a drill that ends in the pay | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 06f1c1407 | arena/340fc2bc,pr/392 | F-124 + F-125: the wildcard route's session, and 75 colours resolved a | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 0812b0a5a | arena/340fc2bc | handover: page-sweep + operate-live checkpoint — items 1 and 3 substan | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 08d535c5d | arena/340fc2bc,pr/392 | audit instruments: a census summariser, census provenance, and the gro | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 0a1c51b04 | arena/340fc2bc | operate-live: hubs, AI operations, and all 53 Settings tabs — proven,  | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 0c549ec66 | arena/340fc2bc | feat(alerts): rules as records that act, and a scene that paints its f | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 0e338a5fb | arena/340fc2bc,pr/392 | F-102, F-103, MC-20: the AI ramp, the literal dark surfaces, and an in | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 0f32c082c | arena/340fc2bc,pr/392 | register: F-122 re-measured clean; MC-17 result; MC-20 addendum (the c | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 11fc8798d | arena/340fc2bc | WP-10: saved views reach the blotter — the verdict was GO, and the UI  | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 13453e714 | arena/340fc2bc,pr/392 | F-140: say which build is on screen, and finish the dashboard's visual | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 15ed30ab4 | arena/340fc2bc | Document hybrid adaptive model routing and warm-pool delivery | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 1707e3a31 | arena/340fc2bc | Light mode: one theme authority — Settings Appearance drives ThemeCont | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 1721602c4 | arena/340fc2bc,pr/392 | geospatial: the map screen, its live control, and the harnesses that c | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 1726f6594 | arena/340fc2bc | Handover §0.12 — the drill-down checkpoint, including the full suite t | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 18699372c | arena/340fc2bc | Derive the last two liveness labels, and record the zeros next to one  | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 1a9857191 | arena/340fc2bc | Fix AI Hub voice lifecycle and document Stage B review | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 1c9c94313 | arena/340fc2bc | handover: AI hub reality pass, MA dead-lock, zero-signal honesty — nex | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 1d172f1df | arena/340fc2bc,pr/392 | register: F-122 (the 21 measured rows, fixed) and MC-17 (the census th | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 215b87d83 | arena/340fc2bc,pr/392 | audit-2026-10: ruff clean across the instruments, with behaviour held | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 227163a3f | arena/340fc2bc | Fix the Jobs workspace crash: the console read four fields the runner  | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 25825c8ed | arena/340fc2bc | feat(wallet): the ledger is silent, and the board says so | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 2cf0811c8 | arena/340fc2bc | handover: night checkpoint — all-symbols backtest landed, gate traps r | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 2e4ee32de | arena/340fc2bc,pr/392 | F-101: the AA gate measured ten tokens; the palette renders words in s | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 2eb7ae9b2 | arena/340fc2bc | Handover §0.17 carries the live confirmation of the reader half | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 314af6fdf | arena/340fc2bc | The workspaces say what they read, and the page audit's last floors cl | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 329fac914 | arena/340fc2bc | Apply the handed-over Replay repair: the page shows its own result, or | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 33da16a1c | arena/340fc2bc | Handover §0.12 records the live console sweep that the checkpoint actu | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 36fe30dcd | arena/340fc2bc,pr/392 | F-46 reconciled: verified fixed on the running platform, row closed | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 3ac11634d | arena/340fc2bc | Score the operating-page test so deliberate navigation is not called a | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 3b152c4d5 | arena/340fc2bc | Record the fifteenth checkpoint: F-201 settled by measurement, the con | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 3c5b3314b | arena/340fc2bc | docs: register 50 product dashboard research | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 3da72ad8d | arena/340fc2bc | Fix Stage B prototype fixture markup | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 3eb10b4aa | arena/340fc2bc | ai hub: the action lifecycle and the trust surface — two more workspac | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 3fe2ce46b | arena/340fc2bc | docs(handover): resolve the /ai-core dark-vs-light observation | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 404805693 | arena/340fc2bc | Handover §0.16 carries the live evidence, and the kill-switch latch it | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 44e9b52a4 | arena/340fc2bc | handover addendum: queue item 3 closed; detail-route fixture honestly  | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 49df7ff2d | arena/340fc2bc | Derive the AI hub's authority map from the server, not from a constant | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 4ae06a234 | arena/340fc2bc | F-268: /backtest and /walk-forward open the reads they are built on | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 4af78c63e | arena/340fc2bc | Five more surfaces on the generic board; stop provenance borrowing | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 4ef048bb3 | arena/340fc2bc | Fence cancelled speech and record active gold presence scope | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 4f48a4e42 | arena/340fc2bc,pr/392 | register: F-123 — the dark theme's four root causes behind 24 rows (65 | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 4fd54b17a | arena/340fc2bc | F-266 (F-35): a door says where it goes | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 50a650c39 | arena/340fc2bc | feat(correlation): an unavailable report is not a trading direction | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 523c5cef1 | arena/340fc2bc,pr/392 | F-100: the AI surface declared a ground it never painted | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 54a0e92fc | arena/340fc2bc | F-50's residue is measured: 6 readers fabricate an empty list and 21 e | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 5a8865459 | arena/340fc2bc,pr/392 | census instrument: scroll the element that actually scrolls; veil camp | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 5b10317ee | arena/340fc2bc | feat(analytics): the curve as records, and a null ratio that says why | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 5b21ab80c | arena/340fc2bc | Record what the frontend was actually re-verified at in this checkpoin | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 60ded4a5f | arena/340fc2bc | Let the dashboard's figures answer where they are asked | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 61cb9f80e | arena/340fc2bc,pr/392 | evidence: keep the census artifacts, and measure F-33's residual | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 622aa19aa | arena/340fc2bc | docs(nuclear): the eighteenth proof, and the suite's flake named | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 6281e13c4 | arena/340fc2bc | feat(intelligence): the console opens on its nine sources | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 628b0f5c6 | arena/340fc2bc,pr/392 | F-110/F-111/F-112/F-113 — the light theme measures clean on all 12 foc | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 62a015496 | arena/340fc2bc | The skill ledger was still binding a strategy that changed six commits | OBSOLETE | tests only, no code |
| other | 657256ed6 | arena/340fc2bc | Document the fifth reference, the checkpoint's evidence, and the check | OBSOLETE | tests only, no code |
| other | 6695fa53e | pr/313 | Install Vercel Web Analytics | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 67bf1bbba | arena/340fc2bc | F-286: the census gains a rule, the record gains a size, the alerts ga | OBSOLETE | tests only, no code |
| other | 69b9e29ec | arena/340fc2bc | fix(orders): one reader for the book, and a suite that can see it | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 6f80d7550 | arena/340fc2bc,pr/392 | F-126: the veil gate read one palette twice, and capped by the wrong t | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 7038da9a3 | arena/340fc2bc,pr/392 | F-55 residue: the audit's own tools are inside the undefined-name swee | OBSOLETE | tests only, no code |
| other | 719ccc98d | arena/340fc2bc,pr/392 | WP-10 (review surface): traversed, with the counts rule read back from | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 7272ec5c3 | arena/340fc2bc | F-285: every door names its page; the record pages are proven in a bro | OBSOLETE | tests only, no code |
| other | 74b1d5a10 | arena/340fc2bc | Master Control + Orders operate live; internal links navigate client-s | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 75e3f06f6 | arena/340fc2bc | feat(replay): the sessions the endpoint returned are the sessions the  | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 75fc1d762 | arena/340fc2bc,pr/392 | F-94: 33 call sites named a design token that is declared nowhere | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 7797388fd | arena/340fc2bc | Derive the nuclear page's header badge from the same rule as its bar | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 7b779e310 | arena/340fc2bc | fix(trading): /trading renders the terminal in place instead of redire | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 7c18fbfc6 | arena/340fc2bc | The census stops calling working controls dead, and every one of them  | OBSOLETE | tests only, no code |
| other | 7d789415a | arena/340fc2bc | docs(correlation): the full suite after the board | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 7ea950913 | arena/340fc2bc,pr/392 | The audit's own work, served by the platform it audits (F-80) | OBSOLETE | asserts audit-document counts that differ by design: E       AssertionError: the page says 92 findings; the register has 10 |
| other | 841ceb25b | arena/340fc2bc | handover: AI identity addendum + the test-double trap that cost this r | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 8a35fab1d | arena/340fc2bc | F-270: four more pages open the reads behind their figures (/academy,  | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 8d3cee8fa | arena/340fc2bc | F-277..F-283: the census sees a field, the order names its gate, four  | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 91b59b6bf | arena/340fc2bc | F-269: transparency, observability, TCA and copy-trading open their ow | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 943e21010 | arena/340fc2bc,pr/392 | F-77 verification: the reads now have a reachability control, and the  | OBSOLETE | tests only, no code |
| other | 97e272e9f | arena/340fc2bc | Map Bops capabilities to HOPEFX evidence and remaining work | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 9b112bb8a | arena/340fc2bc,pr/392 | F-104, F-105, MC-20 re-applied: the terminal chrome family, the invisi | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | 9e159a783 | arena/340fc2bc,pr/392 | Stop lying at shutdown, meter work instead of bytes (F-81, F-82, F-83) | OBSOLETE | asserts audit-document counts that differ by design: E       AssertionError: the page says 92 findings; the register has 10 |
| other | 9f4859f3b | arena/340fc2bc | Derive the P&L equity badge from the read that happened | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | a48dd97fc | arena/340fc2bc,pr/392 | docs: WP-10's landed commit reference is daf6eb5, not the placeholder  | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | a70f133de | arena/340fc2bc | feat(spatial): the drill-down's ceiling was the payload's shape, not t | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | a77b3739f | arena/340fc2bc | live page sweep: every routed page rendered against the live backend | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | ac4f0ea77 | arena/340fc2bc | Rewrite the leaderboard and deployment tests to the rules they now gua | OBSOLETE | tests only, no code |
| other | b0f51ac6c | arena/340fc2bc,pr/392 | WP-12: restore the deleted prototype, make its control a real control | OBSOLETE | asserts audit-document counts that differ by design: E       AssertionError: the page says 92 findings; the register has 10 |
| other | b2e01d873 | arena/340fc2bc,pr/392 | F-139: the landing page gets a command strip and a blotter that sorts | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | b7cbac5e0 | arena/340fc2bc,pr/392 | review surfaces: a control is a run that states its accounting, not a  | OBSOLETE | asserts audit-document counts that differ by design: E       AssertionError: the page says 92 findings; the register has 10 |
| other | b98d95bd5 | arena/340fc2bc,pr/392 | F-41/F-143: make the trade blotter operable without broadening close s | OBSOLETE | asserts audit-document counts that differ by design: E       AssertionError: REMAINING.md is stale. Run: python audit-2026- |
| other | b9f21236b | arena/340fc2bc,pr/392 | F-106, F-107, F-108: the AI surface inherited a theme it does not use, | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | baafe3ee6 | arena/340fc2bc,pr/392 | audit instrument: four unrunnable instruments, and the stale inventory | OBSOLETE | asserts audit-document counts that differ by design: E       AssertionError: the page says 92 findings; the register has 10 |
| other | bc9775a64 | arena/340fc2bc,pr/392 | F-126 accepted on build #8; F-127's re-measurement landed; the follow- | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | bddec09ed | arena/340fc2bc,pr/392 | F-79: what a screen can reach is measured now, and the measurement fou | OBSOLETE | tests only, no code |
| other | be4ebdfc7 | arena/340fc2bc,pr/392 | register: F-124 verified by measurement; the light pass on the 13:17 b | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | bf1c2ea17 | arena/340fc2bc,pr/392 | F-109: 87 inks sitting on a solid fill that is not their ground, --foc | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | c12099ee3 | arena/340fc2bc | F-271: the board every page gets without writing one | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | c4c8a6bf8 | arena/340fc2bc | Make the World Monitor card say what it can see, and write down what " | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | c8f0f4284 | arena/340fc2bc | Tell the truth in the chart's empty state, and stop the AI banner sque | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | c93cd3c5d | arena/340fc2bc | Link the standing directive into the backlog and record the verified l | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | ca0771ac4 | arena/340fc2bc | Record the thirteenth checkpoint: the fold, the recycle, and the recov | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | ca0ae70c3 | arena/340fc2bc,pr/392 | WP-07 step 3 (review surface): the evidence inspector, and the hop the | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | cec03b75a | arena/340fc2bc | F-272: the whole application measured at once — 98 routes, 96 boards,  | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | d2f910406 | arena/340fc2bc | Record the sixth reference as an AI-Hub composition standard, not a te | OBSOLETE | tests only, no code |
| other | d5373fde5 | arena/340fc2bc | Three hubs become workspaces, and the API surface gets a census | OBSOLETE | tests only, no code |
| other | d815193ec | arena/340fc2bc,pr/392 | F-123: the dark theme's four root causes (24 measured rows) and the ro | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | d896cde3d | arena/340fc2bc | F-111: the dark subtrees follow the theme — owner ruling executed acro | OBSOLETE | asserts audit-document counts that differ by design: E       AssertionError: F-111 read as 'open' — its cell says '**PARTLY |
| other | dd10a2105 | arena/340fc2bc | feat(settings): twelve stored objects, and a control that acts where i | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | dfe47bdf9 | arena/340fc2bc,pr/392 | F-122: 14 residual contrast rows fixed at the mechanism (light + dark) | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | e25dffd38 | arena/340fc2bc | feat(nuclear): one board for two risk feeds, and a chart that states i | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | e53074440 | arena/340fc2bc,pr/392 | F-85: one artifact's verdict shape took the whole register page down | OBSOLETE | asserts audit-document counts that differ by design: E       AssertionError: the page says 92 findings; the register has 10 |
| other | e552f6bcc | arena/340fc2bc,pr/392 | F-103: 87 dark literals swept by role, and the var() fallback that was | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | e7cc4498e | arena/340fc2bc,pr/392 | F-117…F-121: reveal-pass measurement, the light theme's last ink failu | OBSOLETE | asserts audit-document counts that differ by design: E       AssertionError: duplicate ranks read: ['1', '10', '11', '12',  |
| other | e7dadfd83 | arena/340fc2bc | feat(master-control): the control room states the gate and names every | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | e7df356e8 | arena/340fc2bc | F-273: the assistant that is actually on the page | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | eb209add5 | arena/340fc2bc,pr/392 | F-84 opened: the biometric authorization has no front end | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | ed8ca48b3 | arena/340fc2bc | feat(pnl): the engine has not started, and the board says what that me | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | ee7301c9d | arena/340fc2bc | docs: record the full-suite result for F-267 and F-268 (4 846 · 4 819  | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | f1932ff47 | pr/312 | Install and configure Vercel Speed Insights | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | f23e08584 | arena/340fc2bc | docs(audit): sixteen proofs in one pass, 83 checks, zero failures | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | f5d9c164f | arena/340fc2bc | feat(operations): the control plane operates, and the order path agree | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | fc6cc39e4 | arena/340fc2bc | Light mode completeness: the last deliberately-dark surfaces follow th | OBSOLETE | docs/audit-only patch: no runtime code to port |
| other | d88f08467 | arena/340fc2bc | feat(portfolio): the open book as records, and an endpoint that stops  | PORTED | commit a476368ca (api/portfolio.py only): unread book reported as empty/total 0; test failed on main, 4 pass |
