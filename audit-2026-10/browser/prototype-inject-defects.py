"""Deliberate-defect control for the prototype harness. Runs from the repo root:

  python audit-2026-10/browser/prototype-inject-defects.py


A control that cannot fail is not a control, so the harness's own gate is measured
against a disposable copy carrying the four defects it claims to detect:

  1. the row-clicks-twice bug (the guard removed)          -> "renders once" checks
  2. wrapping rows / auto table layout (the pre-fix grid)   -> density checks
  3. the hard-coded scene list (an unmeasured claim)        -> export checks
  4. a leaked `undefined` in a cell                         -> unmeasured-value check
  5. the responsive column rule removed                     -> horizontal-scroll check
  6. the pre-fix two-line row                               -> density checks
  7. the fixed opener floating over the frame                -> chrome-geometry checks

The real prototype is never touched: the copy is written to /tmp.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]   # the repository root
SRC = ROOT / "docs/audit/prototypes/WP-12-alert-to-incident/alert-to-incident.html"
DST = Path("/tmp/proto-injected/alert-to-incident.html")
DST.parent.mkdir(parents=True, exist_ok=True)
s = SRC.read_text(encoding="utf-8")
applied = []

# 1 — the double-fire guard
old = """      if (el.tagName === "TR" && e.target.closest("button")) return;"""
assert s.count(old) == 1
s = s.replace(old, "", 1)
applied.append("row double-fire")

# 2 — wrapping rows: auto table layout, no nowrap/ellipsis
old = "main table { width:100%; border-collapse:collapse; font-size:var(--row-type); table-layout:fixed; }"
assert s.count(old) == 1
s = s.replace(old, "main table { width:100%; border-collapse:collapse; font-size:var(--row-type); }", 1)
old = """  main tbody td { height:var(--row-h); padding:0 10px; border-bottom:1px solid #1c2027;
             vertical-align:middle; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }"""
assert s.count(old) == 1
s = s.replace(old, "  main tbody td { height:var(--row-h); padding:0 10px; border-bottom:1px solid #1c2027; vertical-align:middle; }", 1)
applied.append("wrapping rows")

# 3 — the hard-coded claim about traversed scenes
old = """    scenes_opened: SCENES.filter(x => S.visited.has(x)),
    scenes_not_opened: SCENES.filter(x => !S.visited.has(x)),"""
assert s.count(old) == 1
s = s.replace(old, """    scenes_opened: SCENES,
    scenes_not_opened: [],""", 1)
applied.append("hard-coded scene list")

# 4 — a leaked unmeasured value
old = """            <td class="muted" title="${esc(r.detail)}">${esc(r.detail)}</td>"""
assert s.count(old) == 2   # both list tables carry this cell
s = s.replace(old, """            <td class="muted" title="${esc(r.detail)}">${esc(r.detail)} undefined</td>""")
applied.append("leaked undefined")

# 5 — the responsive column rule
old2 = """  @media (max-width: 560px) {
    main .col-rule, main .col-when { display:none; }
    main th.w-sev { width:96px; }
    main th.w-act { width:84px; }
  }"""
assert s.count(old2) == 1
s = s.replace(old2, "", 1)
applied.append("responsive columns removed")

# 6 — the pre-fix two-line row: secondary identification inside the row again
old = """            <td class="col-rule" title="rule ${esc(r.rule_id)}">${esc(r.rule_name)}</td>"""
assert s.count(old) == 1
s = s.replace(old, """            <td class="col-rule" title="rule ${esc(r.rule_id)}">${esc(r.rule_name)}<div class="muted mono" style="font-size:10px">${esc(r.rule_id)}</div></td>""", 1)
applied.append("two-line rows (the pre-fix grid)")

# 7 — the pre-fix review chrome: the opener always rendered, parked at right:352px,
#     which measured x 1445-1568 against the topbar's identity chip at x 1526-1665
old = """                padding:6px 10px; cursor:pointer; font:12px ui-monospace, monospace;
                display:none; }"""
assert s.count(old) == 1
s = s.replace(old, """                padding:6px 10px; cursor:pointer; font:12px ui-monospace, monospace; right:352px; }""", 1)
applied.append("review opener floating over the product frame")

DST.write_text(s, encoding="utf-8")
print("injected into", DST)
for a in applied:
    print("  -", a)
