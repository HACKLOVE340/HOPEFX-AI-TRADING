# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The drill-down ratchet must be able to refuse, and must actually be run.

The owner's core frontend complaint — measured 2026-10-09, and the reason this
script exists — is that data is displayed but cannot be extended: news items
with no article view, price rows that do not open the instrument, tables with no
row drill-in. `scripts/frontend_drilldown_ratchet.py` measures that shape.

It had no test and no hook, which is worse than either alone. On 2026-10-16 it
was found reporting `3 display-only, 0 thin` on a tree where the megapage split
had just moved seven workspaces' lists into new files, and the only thing
standing between that number and `--adopt` was a reviewer's memory: the debt
file carried `{}`, so banking it would have converted a zero contract into a
record of debt nobody decided to take.

Three defects are pinned here, each against a real throwaway tree:

  * raw `text.count(".map(")` / `re.findall("onClick")` read PROSE as code, so a
    comment line cleared a display-only page without adding an affordance —
    F255, the fourth time this repository has paid for that;
  * a scan that matches no files printed `0 display-only, 0 thin` and exited 0,
    which is indistinguishable from a clean tree;
  * `--adopt` banked whatever it measured, so the file's own rule ("the number
    may only fall") was documentation rather than a control.

The last two tests are the floor and the wiring: the first asserts the committed
record still describes a real tree, and the second runs the script the way the
hook runs it, because a ratchet with no test and no hook is measured by nobody.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "frontend_drilldown_ratchet.py"
DEBT = REPO / "docs" / "FRONTEND_DRILLDOWN_DEBT.json"

#: One list, nothing to open. This is the shape the gate exists to find.
DISPLAY_ONLY = "export default () => <div>{rows.map((r) => <p>{r.name}</p>)}</div>;\n"

#: Three lists, one affordance. Half a page of drill-down is still a page where
#: two lists are dead ends, which is what `thin` records.
THIN = (
    "export default () => <div onClick={open}>"
    "{a.map((r) => <p>{r}</p>)}{b.map((r) => <p>{r}</p>)}{c.map((r) => <p>{r}</p>)}</div>;\n"
)

#: Two lists, two affordances: every list has somewhere to go.
DRILLS_DOWN = "export default () => <div>{a.map((r) => <p onClick={pick}>{r}</p>)}{b.map((r) => <p onClick={pick}>{r}</p>)}</div>;\n"


def _load(root: Path, scan: Path, debt: Path) -> ModuleType:
    """Import the script with its scan pointed at a throwaway tree.

    ROOT is patched too: `measure()` keys its record by a path relative to the
    repository root, and a tmp tree is not under it.
    """
    spec = importlib.util.spec_from_file_location("drilldown_ratchet", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.ROOT = root
    mod.SCAN = [scan]
    mod.DEBT = debt
    return mod


def _tree(tmp_path: Path, files: dict[str, str]) -> tuple[Path, Path, Path]:
    pages = tmp_path / "frontend" / "src" / "pages"
    for rel, body in files.items():
        target = pages / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
    return tmp_path, pages, tmp_path / "FRONTEND_DRILLDOWN_DEBT.json"


def _debt(measured: dict[str, str] | None = None) -> dict:
    """A committed baseline in the file's own shape."""
    rows = measured or {}
    return {
        "_comment": "recorded",
        "display_only": {k: {"class": "display-only", "lists": 1} for k, v in rows.items() if v == "display-only"},
        "thin": {k: {"class": "thin", "lists": 2, "affordances": 1} for k, v in rows.items() if v == "thin"},
    }


def _run_cli(mod: ModuleType, monkeypatch: pytest.MonkeyPatch, *args: str) -> int:
    monkeypatch.setattr(sys, "argv", ["frontend_drilldown_ratchet.py", *args])
    return mod.main()


def test_a_list_with_nothing_to_open_is_display_only(tmp_path: Path) -> None:
    root, pages, debt = _tree(tmp_path, {"Alpha.tsx": DISPLAY_ONLY})
    mod = _load(root, pages, debt)
    measured = mod.measure()
    assert measured["frontend/src/pages/Alpha.tsx"]["class"] == "display-only"
    assert measured["frontend/src/pages/Alpha.tsx"]["lists"] == 1


def test_one_affordance_across_many_lists_is_thin(tmp_path: Path) -> None:
    root, pages, debt = _tree(tmp_path, {"Alpha.tsx": THIN})
    mod = _load(root, pages, debt)
    measured = mod.measure()
    assert measured["frontend/src/pages/Alpha.tsx"] == {"class": "thin", "lists": 3, "affordances": 1}


def test_a_list_with_its_own_affordance_is_not_debt(tmp_path: Path) -> None:
    """The classifier must not be 'this file renders a list'.

    A gate that flags every page with `{items.map(...)}` would be switched off
    within a week, and a gate that is switched off measures nothing.
    """
    root, pages, debt = _tree(tmp_path, {"Alpha.tsx": DRILLS_DOWN, "Beta.tsx": DISPLAY_ONLY})
    mod = _load(root, pages, debt)
    measured = mod.measure()
    assert "frontend/src/pages/Alpha.tsx" not in measured
    assert "frontend/src/pages/Beta.tsx" in measured, "the same scan must still find the page that does not drill down"


# ── the gate must read code, not prose ───────────────────────────────────────
#
# Injection-proven 2026-10-16 against the real scanner: `Alpha.tsx` above, with
# the single line
#
#     // TODO: add an onClick here so the row opens the instrument
#
# appended, and no change of any kind to what the page renders, measured as
# not-debt. The comment cleared it. The pages most likely to carry that TODO are
# exactly the ones still display-only, so the injection inverts the control
# precisely where it matters.


def test_a_comment_mentioning_onclick_is_not_an_affordance(tmp_path: Path) -> None:
    root, pages, debt = _tree(
        tmp_path,
        {"Alpha.tsx": DISPLAY_ONLY + "// TODO: add an onClick here so the row opens the instrument\n"},
    )
    mod = _load(root, pages, debt)
    assert mod.measure()["frontend/src/pages/Alpha.tsx"]["class"] == "display-only"


def test_a_string_mentioning_onclick_is_not_an_affordance(tmp_path: Path) -> None:
    root, pages, debt = _tree(
        tmp_path, {"Alpha.tsx": DISPLAY_ONLY + "const hint = 'click to open'; const p = 'onClick';\n"}
    )
    mod = _load(root, pages, debt)
    assert mod.measure()["frontend/src/pages/Alpha.tsx"]["class"] == "display-only"


def test_a_comment_mentioning_map_is_not_a_list(tmp_path: Path) -> None:
    """The same defect in the other direction: prose must not invent a list."""
    root, pages, debt = _tree(
        tmp_path,
        {"Alpha.tsx": "export default () => <div onClick={open}>// items.map((r) => r)\n</div>;\n"},
    )
    mod = _load(root, pages, debt)
    assert "frontend/src/pages/Alpha.tsx" not in mod.measure()


# ── a confident wrong answer is the failure mode, not a crash ───────────────


def test_it_refuses_to_report_a_figure_when_it_can_find_no_files(tmp_path: Path) -> None:
    """Zero findings from a broken glob is not a clean tree.

    `frontend_colour_ratchet` learned this the hard way and
    `scripts/pre_commit_coverage.py` learned it twice. If `frontend/src/pages`
    moves, the honest output is a refusal, not `0 display-only, 0 thin`.
    """
    root, pages, debt = _tree(tmp_path, {})
    mod = _load(root, pages, debt)
    with pytest.raises(SystemExit) as exc:
        mod.measure()
    assert "matched no .tsx files" in str(exc.value)


def test_check_refuses_debt_the_baseline_never_agreed_to(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root, pages, debt = _tree(tmp_path, {"Alpha.tsx": DISPLAY_ONLY})
    debt.write_text(json.dumps(_debt()), encoding="utf-8")
    mod = _load(root, pages, debt)
    assert _run_cli(mod, monkeypatch, "--check") == 1


def test_check_refuses_an_entry_that_describes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The other half of 'may only fall'.

    A baseline line whose file no longer has the debt is a standing permission
    for work that is already done, and it is how a ratchet stops being one.
    """
    root, pages, debt = _tree(tmp_path, {"Alpha.tsx": DISPLAY_ONLY})
    debt.write_text(json.dumps(_debt({"frontend/src/pages/Gone.tsx": "display-only"})), encoding="utf-8")
    (pages / "Alpha.tsx").write_text(DRILLS_DOWN, encoding="utf-8")
    mod = _load(root, pages, debt)
    assert _run_cli(mod, monkeypatch, "--check") == 1


def test_check_passes_when_the_tree_matches_the_baseline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A control that cannot pass is refused too, for the same reason."""
    root, pages, debt = _tree(tmp_path, {"Alpha.tsx": DISPLAY_ONLY})
    debt.write_text(json.dumps(_debt({"frontend/src/pages/Alpha.tsx": "display-only"})), encoding="utf-8")
    mod = _load(root, pages, debt)
    assert _run_cli(mod, monkeypatch, "--check") == 0


def test_adopt_refuses_to_bank_debt_the_baseline_never_agreed_to(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The 2026-10-16 near-miss, as a test.

    The debt file carried `display_only: {}` while seven workspaces had just
    become display-only lists by being split out of megapages. `--adopt` would
    have written thirteen rows into a file whose contract was zero, and the diff
    would have looked like routine housekeeping.
    """
    root, pages, debt = _tree(tmp_path, {"Alpha.tsx": DISPLAY_ONLY})
    debt.write_text(json.dumps(_debt()), encoding="utf-8")
    before = debt.read_text(encoding="utf-8")
    mod = _load(root, pages, debt)
    assert _run_cli(mod, monkeypatch, "--adopt") == 1
    assert debt.read_text(encoding="utf-8") == before, "a refused adopt must not touch the baseline"


def test_adopt_banks_a_lower_baseline_and_deletes_the_vanished_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Adopting downward is the documented path, and it must also clean up."""
    root, pages, debt = _tree(tmp_path, {"Alpha.tsx": THIN})
    debt.write_text(json.dumps(_debt({"frontend/src/pages/Alpha.tsx": "thin"})), encoding="utf-8")
    (pages / "Alpha.tsx").write_text(DRILLS_DOWN, encoding="utf-8")
    mod = _load(root, pages, debt)
    assert _run_cli(mod, monkeypatch, "--adopt") == 0
    written = json.loads(debt.read_text(encoding="utf-8"))
    assert written["display_only"] == {} and written["thin"] == {}, written


def test_adopt_force_banks_the_widening_deliberately(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root, pages, debt = _tree(tmp_path, {"Alpha.tsx": DISPLAY_ONLY})
    debt.write_text(json.dumps(_debt()), encoding="utf-8")
    mod = _load(root, pages, debt)
    assert _run_cli(mod, monkeypatch, "--adopt", "--force") == 0
    assert "frontend/src/pages/Alpha.tsx" in json.loads(debt.read_text(encoding="utf-8"))["display_only"]


# ── the floor, and the wiring ───────────────────────────────────────────────


def test_the_committed_debt_file_describes_the_real_tree() -> None:
    """A sanity floor on the population, not on the debt.

    The floor belongs on whether the scan found a tree at all: a floor on how
    much work is left holds only until the work succeeds, and then reports a
    finished job as a broken scanner. Equality still matters in both directions
    — a listed file that no longer has the debt must have its line deleted.
    """
    spec = importlib.util.spec_from_file_location("drilldown_ratchet_real", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    files = [f for root in mod.SCAN for f in sorted(root.rglob("*.tsx"))]
    assert len(files) > 100, f"the scan walked only {len(files)} files — it is blind, not clean"
    assert any(".map(" in f.read_text(errors="ignore") for f in files), "no scanned file renders a list"

    recorded = json.loads(DEBT.read_text(encoding="utf-8"))
    owed = set(recorded.get("display_only", {})) | set(recorded.get("thin", {}))
    measured = mod.measure()
    assert owed == set(measured), (
        "the committed baseline and the measurement disagree; fix the page so it drills down, "
        "then run --adopt to bank the fall (never hand-edit this file)"
    )
    for rel in owed:
        assert (REPO / rel).is_file(), f"{rel} is recorded but does not exist"


def test_the_ratchet_is_wired_into_the_commit_path() -> None:
    """A gate nobody runs is not a gate.

    This one had neither a test nor a hook while it was reporting on a tree that
    had just changed under it. The hook is asserted here so removing it fails a
    test rather than quietly restoring the blind spot.
    """
    config = yaml.safe_load((REPO / ".pre-commit-config.yaml").read_text(encoding="utf-8"))
    hooks = [hook for repo in config["repos"] for hook in repo.get("hooks", [])]
    wired = [hook for hook in hooks if "frontend_drilldown_ratchet.py" in str(hook.get("entry", ""))]
    assert wired, "scripts/frontend_drilldown_ratchet.py is wired into no pre-commit hook"
    hook = wired[0]
    assert "--check" in hook["entry"], f"the hook must compare against the baseline, not just report: {hook['entry']}"
    assert hook.get("pass_filenames") is False, "the gate reads the whole tree; a staged subset cannot evaluate it"
    assert "pre-commit" in (hook.get("stages") or []), hook.get("stages")
    files = hook.get("files", "")
    for scope in ("frontend/src/pages/", "frontend/src/components/panels/", "frontend/src/components/intelligence/"):
        assert scope in files, f"a change under {scope} must run the gate: {files}"


def test_it_runs_the_way_the_hook_runs_it() -> None:
    """The script itself, on the real tree, through the real entry point."""
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--check"],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "display-only" in proc.stdout, proc.stdout
