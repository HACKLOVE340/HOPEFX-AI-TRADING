# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Proof that `gate_background_task_handles` can fail, and refuses to fail on the wrong things.

The rule under test — "an asyncio task created and not stored" — is invisible to any
check that only looks for exceptions, because the defect is a *value nobody kept*. So the
tests here are injection fixtures in the style `test_gate_frontend_initial_payload.py`
established: build a tree, put the defect in it, confirm the exit code moves — and
confirm the shape that merely *looks* like the defect does not.

That second half is not decoration. `ai/jobs/durable.py` really does contain
`self._store.create_task(tid, spec)`, which is a persistence call, not an asyncio one:
a gate that flags it is a gate someone turns off inside a week.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GATE = ROOT / "scripts" / "ci" / "gate_background_task_handles.py"

pytestmark = pytest.mark.unit


def _load():
    spec = importlib.util.spec_from_file_location("_gate_bth", GATE)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    # Register before exec: the gate declares a @dataclass, and dataclasses resolves
    # string annotations through sys.modules[cls.__module__] — an unregistered
    # importlib module is absent there, and the load raises AttributeError.
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _run(root: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(GATE), "--root", str(root), *extra],
        capture_output=True,
        text=True,
        check=False,
    )


def _tree(tmp_path: Path, files: dict[str, str]) -> Path:
    for rel, body in files.items():
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
    return tmp_path


# The defect: a task created in statement position, handle thrown away.
DISCARD = """
import asyncio


async def _close_position(pos):
    await pos.close()


def poll(self):
    asyncio.create_task(_close_position(self.pos))
"""

# Same call, but retained — the fix this gate exists to require.
RETAINED = """
import asyncio


async def _close_position(pos):
    await pos.close()


def poll(self):
    task = asyncio.create_task(_close_position(self.pos))
    self._held.add(task)
"""

# Our own helper is the retained shape with the reference inside it.
VIA_SPAWN = """
from core.task_handles import spawn


async def _close_position(pos):
    await pos.close()


def poll(self):
    spawn(_close_position(self.pos), name="close")
"""

# A method that merely shares asyncio's name (`ai/jobs/durable.py`).
STORE_METHOD = """
class Store:
    def create_task(self, task_id, spec):
        self.rows[task_id] = spec


class Scheduler:
    def submit(self, spec):
        self._store.create_task(spec.id, spec)
        return spec.id
"""

# Awaiting a freshly created task is not a discard: the reference lives on the stack.
AWAITED = """
import asyncio


async def work():
    return 1


async def caller():
    return await asyncio.create_task(work())
"""


def test_clean_tree_passes(tmp_path):
    root = _tree(
        tmp_path,
        {"app/poll.py": RETAINED, "app/spawn.py": VIA_SPAWN, "app/await.py": AWAITED, "jobs/store.py": STORE_METHOD},
    )
    proc = _run(root)
    assert proc.returncode == 0, proc.stderr
    assert "0 discarded" in proc.stdout


def test_discarded_handle_fails_and_names_it(tmp_path):
    root = _tree(tmp_path, {"app/poll.py": DISCARD})
    proc = _run(root)
    assert proc.returncode == 1, f"expected failure, got {proc.returncode}: {proc.stdout}"
    assert "app/poll.py:10" in proc.stderr, proc.stderr


def test_the_injection_actually_landed(tmp_path):
    """Guard against the mistake this project already recorded once.

    `test_gate_frontend_initial_payload` lost two fixtures to injections that landed
    outside the region the checker reads, and so 'proved' a pass. Here the same class of
    error is caught by asserting on the parsed count, not only the exit code: if the
    fixture had not been seen, `task_calls` would be 0 and this test fails.
    """
    gate = _load()
    root = _tree(tmp_path, {"app/poll.py": DISCARD, "app/ok.py": RETAINED})
    result = gate.scan(root)
    assert result.task_calls == 2, result
    assert result.discarded == ["app/poll.py:10"], result.discarded
    assert result.blind is False and result.no_files is False


def test_loop_variable_spelling_is_caught(tmp_path):
    """`loop.create_task(...)` is the shape three of the real sites used."""
    src = """
import asyncio


async def work():
    return 1


async def push(event):
    loop = asyncio.get_running_loop()
    loop.create_task(broadcast(event))
"""
    root = _tree(tmp_path, {"app/push.py": src})
    proc = _run(root)
    assert proc.returncode == 1, proc.stdout
    assert "app/push.py" in proc.stderr


def test_get_running_loop_chain_is_caught(tmp_path):
    src = """
import asyncio


async def work():
    return 1


def start(rec):
    asyncio.get_event_loop().create_task(work())
"""
    root = _tree(tmp_path, {"app/chain.py": src})
    proc = _run(root)
    assert proc.returncode == 1, proc.stdout


def test_a_store_method_named_create_task_is_not_flagged(tmp_path):
    root = _tree(tmp_path, {"jobs/store.py": STORE_METHOD})
    proc = _run(root)
    assert proc.returncode == 0, f"false positive on a persistence method: {proc.stderr}"
    gate = _load()
    assert gate.scan(root).task_calls == 0


def test_unreadable_tree_is_unmeasured_not_clean(tmp_path):
    root = _tree(tmp_path, {"app/broken.py": "def oops(:\n    pass\n", "app/ok.py": RETAINED})
    # One bad file out of two is past the tolerance: the honest answer is exit 2.
    proc = _run(root)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "UNMEASURED" in proc.stderr


def test_empty_tree_is_unmeasured(tmp_path):
    proc = _run(tmp_path)
    assert proc.returncode == 2
    assert "no Python files" in proc.stderr


def test_the_repository_itself_is_clean():
    """The claim this gate defends, measured on the real tree right now."""
    proc = _run(ROOT)
    assert proc.returncode == 0, proc.stderr
    assert "0 discarded" in proc.stdout, proc.stdout
    # And the exemption ledger is empty. `notifications/email_triggers.py` is the only
    # entry it ever held: the site could not import `core` under `package_register.toml`,
    # and owner decision §A27 on 2026-11-17 granted the edge instead of leaving the
    # exemption, so the line was deleted in the same change. A second entry appearing here
    # is therefore a decision, not a convenience — and the gate prints every entry it does
    # hold, on every run.
    assert "ALLOWED" not in proc.stdout, proc.stdout


def test_a_stale_exemption_fails_the_gate(tmp_path, capsys):
    """An exemption for a defect that is no longer there is a hole, so it FAILs.

    Run in-process against `main`, not through a subprocess: the ledger lives in the
    module, so an injected entry would be invisible to a child process. The shape is the
    one that retires an entry — the file exists, the scan reads it, it is clean.
    """
    mod = _load()
    root = _tree(tmp_path, {"notifications/email_triggers.py": RETAINED})
    original = dict(mod.ALLOWED_DISCARDED)
    try:
        mod.ALLOWED_DISCARDED["notifications/email_triggers.py"] = "injected for the test"
        assert mod.main(["--root", str(root)]) == 1, "a stale exemption must not pass"
        assert "match nothing" in capsys.readouterr().err
    finally:
        mod.ALLOWED_DISCARDED.clear()
        mod.ALLOWED_DISCARDED.update(original)


def test_an_exemption_for_an_absent_file_is_not_called_stale(tmp_path, capsys):
    """`--root` on a partial tree is not a tree where the exempt site was fixed.

    Without this half the rule above becomes "the ledger must never contain a file that
    isn't in the scanned tree", which would make `--root` unusable for any fixture or
    sparse checkout — and an unusable rule gets deleted rather than obeyed.
    """
    mod = _load()
    root = _tree(tmp_path, {"app/ok.py": RETAINED})
    original = dict(mod.ALLOWED_DISCARDED)
    try:
        mod.ALLOWED_DISCARDED["notifications/email_triggers.py"] = "injected for the test"
        assert mod.main(["--root", str(root)]) == 0, "an absent file is not a stale entry"
        assert "match nothing" not in capsys.readouterr().err
    finally:
        mod.ALLOWED_DISCARDED.clear()
        mod.ALLOWED_DISCARDED.update(original)


def test_the_ledger_is_empty_so_every_site_on_this_branch_is_fixed():
    """The empty ledger is itself the claim: no site is exempted on this branch."""
    mod = _load()
    assert mod.ALLOWED_DISCARDED == {}, (
        "an exemption was added without an owner decision; see §A27 for the shape of that record"
    )


def test_json_output_reports_the_counts():
    import json

    proc = _run(ROOT, "--json")
    payload = json.loads(proc.stdout)
    assert payload["blocking"] == [], payload["blocking"]
    assert payload["stale_allowlist"] == [], payload["stale_allowlist"]
    assert payload["allowed"] == [], "the exemption ledger must be empty on this branch"
    assert payload["task_calls"] > 200, payload
    assert payload["files_scanned"] > 3000, payload
