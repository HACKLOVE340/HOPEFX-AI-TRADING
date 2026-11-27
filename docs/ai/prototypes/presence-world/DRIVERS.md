# Presence world prototype: test driver index (2026-11-27)

PRIVATE REVIEW ONLY: the built page these drivers open embeds Mixamo-derived models and the owner's picture; the repository is private.

Status: a dated record (tier T3). The drivers are headless Chromium (software GL) scripts in `source/proto/`. They need a BUILT page
(`proto.local.html`), which the repository cannot hold (see `built/README.md`); build it in a scratch copy, then run the one runner:

    node source/proto/run_drivers.cjs --build /path/to/scratch/proto            # default tier, prints one summary table
    node source/proto/run_drivers.cjs --build DIR --only tm29b,tx --jobs 2      # a subset
    node source/proto/run_drivers.cjs --build DIR --all-variants                # also reduced-motion and slow variants
    node source/proto/run_drivers.cjs --list                                    # the manifest only
    node source/proto/test_adapter.cjs                                          # the adapter tests: no build, no browser

Playwright must be resolvable (`NODE_PATH`). The runner exits 1 if an assert driver is not PASS, an exploratory driver crashed, or a driver
was skipped for a missing file. `RAN` means "completed", never "correct". Manifest: `source/proto/drivers.manifest.json`.

Measured on 2026-11-27 (this session, software GL, one scratch build of the current sources). **Baseline before this change (REMAINING I-2):**
59 driver files plus `assert_helper.cjs` and its self-test; 52 carried "TODO: no assertions yet" and exited 1 ("zero checks ran") by construction;
7 asserted. The baseline run was cut off after about 25 drivers, so the exit codes of the rest are UNVERIFIED (not run): see the table for the final measurement.
Classes: `assert` = real checks (expected values from the recorded `m*_results.txt`, `PROGRESS.md`, `USER_GUIDE.md` or the driver's own stated condition);
`smoke only` = asserts only that the page loads, renders and records no error; exploratory = observations and screenshots, nothing asserted.
Where a recorded expectation described the old risk-limit scenario (removed under directive 15) it is not asserted.

| Driver (id) | What it checks | Kind | Asserts | Last result |
|---|---|---|---|---|
| `probe_boot.cjs` | Boot probe at 6x CPU throttle: page element, visible content, no errors (structural only) | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `probe_nojs.cjs` | No-JS view of the built artifact: poster text and image (needs artifact_wip.html from mkart.py) | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tnojs.cjs` | JavaScript disabled: poster, text and image still shown | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tposter.cjs` | Poster visible before any script runs; page goes live once the engine arrives | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tbug:base` | Resilience mode "base": poster-first boot, zero-size iframe, lost context, missing engine, blocked rAF, throttle, delayed model | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tbug:zero` | Resilience mode "zero": poster-first boot, zero-size iframe, lost context, missing engine, blocked rAF, throttle, delayed model | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tbug:lost` | Resilience mode "lost": poster-first boot, zero-size iframe, lost context, missing engine, blocked rAF, throttle, delayed model | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tbug:noengine` | Resilience mode "noengine": poster-first boot, zero-size iframe, lost context, missing engine, blocked rAF, throttle, delayed model | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tbug:raf` | Resilience mode "raf": poster-first boot, zero-size iframe, lost context, missing engine, blocked rAF, throttle, delayed model | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tbug:throttle` | Resilience mode "throttle": poster-first boot, zero-size iframe, lost context, missing engine, blocked rAF, throttle, delayed model (extra variant) | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tbug:delay` | Resilience mode "delay": poster-first boot, zero-size iframe, lost context, missing engine, blocked rAF, throttle, delayed model (extra variant) | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `t2.cjs` | All scenarios (explain, display, build, act, refuse, roam, stop) finish idle; act never proposes a risk limit | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `t2:reduced` | Same as t2, reduced motion (extra variant) | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `t5.cjs` | Data states (unmeasured, denied, degraded) on display and act; focus restoration after a dialog and a room | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `t6.cjs` | 2D fallback message, focus on the approval card, Escape stops a scenario | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `t15.cjs` | Camera presets (default, face, hands) in both motion settings; a scenario returns the view to default | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tx.cjs` | All 12 form-to-form transformations end with only the target form | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tt.cjs` | Accessory and clothing toggles are disabled on forms without them | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tform.cjs` | Each form: explain, refuse, roam in and out (reduced motion) | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tform:full` | Same as tform, full motion (extra variant) | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tlast.cjs` | Focus restoration, denied act, 2D fallback panel, phone overflow | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tcopy.cjs` | Copy slots: change, pause, admin rejections, audit line, save failure and retry, reduced-motion pause, phone overflow | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tenv.cjs` | Poster is gone when the forms exist (a screenshot is a live frame) | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tover.cjs` | No sideways page scroll at 390 px | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tnarrow.cjs` | Room console placed below the frame, 12px type, no overflow at 390 px | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tm10:board` | Room consoles, boards, summon, roster, help: group "board" | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tm10:rooms` | Room consoles, boards, summon, roster, help: group "rooms" | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tm10:summon` | Room consoles, boards, summon, roster, help: group "summon" | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tm10:roster` | Room consoles, boards, summon, roster, help: group "roster" | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tm10:help` | Room consoles, boards, summon, roster, help: group "help" | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tm20.cjs` | Residents: never inside furniture, send away and in, help visit, looks vary | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tm20:reduced` | Same as tm20, reduced motion (extra variant) | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tm23.cjs` | Summon palette: catalogue coverage, L0 to L2 flow, owner self-approval (mock), expiry, money-page refusal, 12 L3 refusals, terminal tile locked | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tm23:reduced` | Same as tm23, reduced motion (extra variant) | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tm24.cjs` | Adapter readings in six data states: 0 violations | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tm25.cjs` | Solidity: 100-cycle leak check, keyboard names and Escape, overflow at three sizes, DOM contrast | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tm26.cjs` | Geospatial globes: markers, filters, poll diff, five data states, no external request | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tm26:reduced` | Same as tm26, reduced motion (extra variant) | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tm27.cjs` | World map: travel, keyboard select, forward and back, palette summon | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tm27:reduced` | Same as tm27, reduced motion (extra variant) | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tm28.cjs` | Card slots: swap, size, focus, explain | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tm28:reduced` | Same as tm28, reduced motion (extra variant) | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tm29.cjs` | Room boards: plain background and legible screen sizes | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tm29b.cjs` | Incident view: map and honest no-camera empty state (camera tiles removed 2026-11-27) | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tm29b:reduced` | Same as tm29b, reduced motion (extra variant) | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `t360.cjs` | 360 look-around: world and rooms at 0/90/180/270, front wall, touch | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `tdept.cjs` | Department rooms: enter, residents, registry card by keyboard, Escape, toggle off, governor level 2 | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `trooms.cjs` | Every department room entered and photographed without errors (19) | assert | yes | NOT RUN in this pass (extra variant or not reached) |
| `t1.cjs` | Smoke: page loads, WebGL, frames render, no errors | assert | smoke only | NOT RUN in this pass (extra variant or not reached) |
| `t3.cjs` | Smoke: frames render, no errors | assert | smoke only | NOT RUN in this pass (extra variant or not reached) |
| `tf.cjs` | Smoke: model and forms load, no errors | assert | smoke only | NOT RUN in this pass (extra variant or not reached) |
| `tg.cjs` | Smoke: model state defined, no errors | assert | smoke only | NOT RUN in this pass (extra variant or not reached) |
| `tg2.cjs` | Smoke: build, explain and refuse stop cleanly, no errors | assert | smoke only | NOT RUN in this pass (extra variant or not reached) |
| `tr.cjs` | Smoke: forms exist, no errors | assert | smoke only | NOT RUN in this pass (extra variant or not reached) |
| `tr2.cjs` | Smoke: form changes, hologram look and transform previews, no errors | assert | smoke only | NOT RUN in this pass (extra variant or not reached) |
| `t11.cjs` | Smoke: phone and tablet layouts run three scenarios without errors | assert | smoke only | NOT RUN in this pass (extra variant or not reached) |
| `t12.cjs` | Smoke: tablet layout viewport buttons, no errors | assert | smoke only | NOT RUN in this pass (extra variant or not reached) |
| `t13.cjs` | Smoke: display scenario on a phone-sized viewport | assert | smoke only | NOT RUN in this pass (extra variant or not reached) |
| `tstack.cjs` | Smoke: 25 s with no uncaught error and frames render | assert | smoke only | NOT RUN in this pass (extra variant or not reached) |
| `t4.cjs` | Pixel comparison with the owner picture, phone and 2D views (numbers printed, no threshold) | exploratory | no (exploratory) | NOT RUN in this pass (extra variant or not reached) |
| `t7.cjs` | Pixel comparison with the owner picture (numbers printed, no threshold) | exploratory | no (exploratory) | NOT RUN in this pass (extra variant or not reached) |
| `t8.cjs` | Close-up screenshots | exploratory | no (exploratory) | NOT RUN in this pass (extra variant or not reached) |
| `t9.cjs` | Lists point and sprite objects | exploratory | no (exploratory) | NOT RUN in this pass (extra variant or not reached) |
| `t10.cjs` | Light rays and walk screenshots | exploratory | no (exploratory) | NOT RUN in this pass (extra variant or not reached) |
| `t14.cjs` | Face, hands, torso screenshots | exploratory | no (exploratory) | NOT RUN in this pass (extra variant or not reached) |
| `t360q.cjs` | Yaw screenshots | exploratory | no (exploratory) | NOT RUN in this pass (extra variant or not reached) |
| `tcmp.cjs` | Model comparison page | exploratory | no (exploratory) | NOT RUN in this pass (extra variant or not reached) |
| `tcmp2.cjs` | Head comparison page | exploratory | no (exploratory) | NOT RUN in this pass (extra variant or not reached) |
| `tcmp3.cjs` | Classification comparison page | exploratory | no (exploratory) | NOT RUN in this pass (extra variant or not reached) |
| `tdbg.cjs` | Form geometry numbers | exploratory | no (exploratory) | NOT RUN in this pass (extra variant or not reached) |
| `tdbg2.cjs` | Load-time samples | exploratory | no (exploratory) | NOT RUN in this pass (extra variant or not reached) |
| `tprobe.cjs` | Head raycast numbers | exploratory | no (exploratory) | NOT RUN in this pass (extra variant or not reached) |
| `tprobe2.cjs` | Iris raycast numbers | exploratory | no (exploratory) | NOT RUN in this pass (extra variant or not reached) |
| `tshot.cjs` | Generic screenshot tool | exploratory | no (exploratory) | NOT RUN in this pass (extra variant or not reached) |
| `troom.cjs` | Generic single-room screenshot tool | exploratory | no (exploratory) | NOT RUN in this pass (extra variant or not reached) |
| `tstab.cjs` | Frame rectangle drift samples | exploratory | no (exploratory) | NOT RUN in this pass (extra variant or not reached) |
| `tx2.cjs` | Transform preview screenshots | exploratory | no (exploratory) | NOT RUN in this pass (extra variant or not reached) |

`assert_helper.cjs` and `assert_helper.selftest.cjs` are the helper and its self-test (exit 0, 1, 1 by design); they are not in the manifest.
`test_adapter.cjs` is listed with the drivers although it needs no browser.
