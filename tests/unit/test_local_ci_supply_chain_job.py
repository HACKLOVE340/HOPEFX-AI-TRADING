"""local_ci.py: a real supply-chain pickle-scan job, not a no-op.

GitHub Actions is billing-blocked (CLAUDE.md, LOCAL_CI), so local_ci.py
reproduces ci.yml's jobs here. It had no job that actually scans the
committed model artifacts for a denylisted pickle callable. This wires
ai.supply_chain's scanner in as its own job: PASSED only when it ran and
found nothing dangerous, FAILED if it ran and found something, and
UNMEASURED (never PASSED) if it could not run at all -- "could not run is
never passed" (CLAUDE.md).
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from scripts import local_ci


def _find(jobs: list[local_ci.Job], name: str) -> local_ci.Job:
    matches = [j for j in jobs if j.name == name]
    assert len(matches) == 1, f"expected exactly one {name!r} job, found {len(matches)}"
    return matches[0]


def _usable_interp() -> local_ci.Interp:
    """This worktree's venvs may lack a usable local_ci interpreter; point at the
    interpreter this whole task is run with instead (per the workflow instructions)."""
    return local_ci.Interp(version="test", path=sys.executable, has_deps=True, full_version=sys.version.split()[0])


def test_plan_jobs_includes_a_supply_chain_scan_job() -> None:
    interps = [_usable_interp()]
    jobs = local_ci.plan_jobs("fast", interps, REPO, frontend=False, pytest_args=[])
    job = _find(jobs, "supply-chain-scan")
    assert job.argv, "the job must actually invoke something, not be a no-op"


def test_supply_chain_job_actually_scans_and_passes_on_the_real_tree(tmp_path: Path) -> None:
    """Executed for real (no mocking the scanner): the committed artifacts have
    0 denylisted callables today, so the job must come back PASSED, not merely
    exit 0 by construction."""
    interps = [_usable_interp()]
    jobs = local_ci.plan_jobs("fast", interps, REPO, frontend=False, pytest_args=[])
    job = _find(jobs, "supply-chain-scan")
    local_ci.execute([job], interps, REPO, tmp_path, timeout=120)
    assert job.status == local_ci.PASSED, (job.status, job.reason, job.log_tail)
    assert "files=" in job.log_tail and "dangerous=0" in job.log_tail


def test_supply_chain_job_is_unmeasured_not_passed_with_no_usable_interpreter(tmp_path: Path) -> None:
    """No interpreter with test dependencies available -> UNMEASURED, never PASSED
    (mirrors the existing register-checks fallback for the same situation)."""
    jobs = local_ci.plan_jobs("fast", [], REPO, frontend=False, pytest_args=[])
    job = _find(jobs, "supply-chain-scan")
    local_ci.execute([job], [], REPO, tmp_path, timeout=120)
    assert job.status != local_ci.PASSED
    assert job.status == local_ci.UNMEASURED


def test_supply_chain_job_fails_if_a_denylisted_callable_is_found(tmp_path: Path, monkeypatch) -> None:
    """Flip the scan target to a directory holding one hostile pickle and confirm
    the job genuinely fails -- it is not a no-op that always exits 0."""
    import os
    import pickle

    evil_dir = tmp_path / "evil"
    evil_dir.mkdir()

    class _Evil:
        def __init__(self, fn, *args):
            self.fn, self.args = fn, args

        def __reduce__(self):
            return (self.fn, self.args)

    (evil_dir / "bad.pkl").write_bytes(pickle.dumps(_Evil(os.system, "true"), protocol=4))

    primary = local_ci.Interp(version="test", path=sys.executable, has_deps=True)
    interps = [primary]
    code = (
        f"import sys; sys.path.insert(0, {str(REPO)!r})\n"
        "from ai.supply_chain import scan_directory\n"
        f"rows = scan_directory({str(evil_dir)!r})\n"
        "dangerous = sum(len(r.dangerous) for r in rows)\n"
        "print(f'files={len(rows)} dangerous={dangerous}')\n"
        "sys.exit(1 if dangerous else 0)\n"
    )
    job = local_ci.Job("supply-chain-scan", primary.version, [primary.path, "-c", code])
    local_ci.execute([job], interps, REPO, tmp_path, timeout=120)
    assert job.status == local_ci.FAILED
    assert "dangerous=1" in job.log_tail
