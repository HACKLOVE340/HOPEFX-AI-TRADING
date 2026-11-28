"""local_ci's opt-in mutation job and the mutmut config it relies on.

``mutmut run`` could not start: setup.cfg [mutmut] was written for mutmut v3
while requirements-dev.txt pins mutmut<3 (2.5.1), and 2.x answered "You must
specify a list of paths to mutate". These tests pin the 2.x keys, start the
real mutmut on a tiny module, and keep an unmeasured job from being a pass.
"""

from __future__ import annotations

import configparser
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from scripts import local_ci

pytestmark = pytest.mark.unit

MUTMUT = shutil.which("mutmut", path=str(Path(sys.executable).parent))


# ── the config mutmut 2.x actually reads ────────────────────────────────────


def _mutmut_section() -> configparser.SectionProxy:
    cp = configparser.ConfigParser()
    cp.read(REPO / "setup.cfg", encoding="utf-8")
    return cp["mutmut"]


def test_setup_cfg_uses_only_mutmut_2_keys() -> None:
    section = _mutmut_section()
    v3_only = {"pytest_add_cli_args", "do_not_mutate", "also_copy", "max_stack_depth"}
    assert not v3_only & set(section), f"mutmut v3 keys in a mutmut<3 project: {sorted(v3_only & set(section))}"
    assert section.get("paths_to_mutate", "").strip(), "mutmut 2 needs paths_to_mutate"
    assert section.get("runner", "").strip(), "name the pytest files that cover the target"


def test_setup_cfg_targets_exist_and_runner_names_real_tests() -> None:
    section = _mutmut_section()
    for path in section["paths_to_mutate"].split(","):
        assert (REPO / path.strip()).is_file(), f"paths_to_mutate names a missing file: {path}"
    runner_tests = [tok for tok in section["runner"].split() if tok.startswith("tests/")]
    assert runner_tests, "the runner names no test file"
    for tok in runner_tests:
        assert (REPO / tok).is_file(), f"runner names a missing test file: {tok}"


def test_requirements_dev_pins_the_mutmut_major_the_config_is_written_for() -> None:
    pin = next(ln for ln in (REPO / "requirements-dev.txt").read_text().splitlines() if ln.startswith("mutmut"))
    assert "<3" in pin, pin


@pytest.mark.skipif(MUTMUT is None, reason="mutmut is not installed in this interpreter's environment")
def test_mutmut_starts_on_a_tiny_module(tmp_path: Path) -> None:
    """The real mutmut, the 2.x keys: it must mutate, kill the killable, and report the survivor."""
    (tmp_path / "gate.py").write_text("def allowed(n):\n    return n < 10\n\n\ndef untested(n):\n    return n + 1\n")
    (tmp_path / "test_gate.py").write_text(
        "from gate import allowed\n\ndef test_gate():\n    assert allowed(1)\n    assert not allowed(10)\n    assert not allowed(99)\n"
    )
    (tmp_path / "setup.cfg").write_text(
        f"[mutmut]\npaths_to_mutate=gate.py\ntests_dir=.\nrunner={sys.executable} -m pytest -x -q -p no:cacheprovider "
        f"-o addopts= test_gate.py\n"
    )
    env = {**os.environ, "PYTHONPATH": str(tmp_path)}
    run = subprocess.run(
        [MUTMUT, "run", "--no-progress"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=240,
    )
    assert "You must specify a list of paths" not in run.stdout + run.stderr
    assert not run.returncode & 1, f"fatal error:\n{run.stdout}\n{run.stderr}"
    counts = local_ci.mutmut_counts(tmp_path, MUTMUT)
    assert sum(counts.values()) >= 2, counts
    assert counts["survived"] >= 1, f"the untested function's mutants survive: {counts}"
    assert counts["killed"] >= 1, counts


# ── the job: what counts as measured ────────────────────────────────────────


def test_mutation_targets_name_real_files() -> None:
    assert local_ci.MUTATION_TARGETS, "no named module list"
    for module, tests in local_ci.MUTATION_TARGETS.items():
        assert (REPO / module).is_file(), module
        assert tests and all((REPO / t).is_file() for t in tests), (module, tests)


def test_survivors_fail_the_job_and_are_listed() -> None:
    job = local_ci.Job("mutation", "3.12", ["mutmut"])
    local_ci.classify_mutation(
        job, exit_code=2, counts={"killed": 5, "survived": 3, "timeout": 0, "suspicious": 0}, ids=[4, 7, 9]
    )
    assert job.status == local_ci.FAILED
    assert job.extra["mutants"]["survived"] == 3 and job.extra["survivor_ids"] == [4, 7, 9]


def test_all_killed_passes_only_with_mutants_counted() -> None:
    job = local_ci.Job("mutation", "3.12", ["mutmut"])
    local_ci.classify_mutation(
        job, exit_code=0, counts={"killed": 5, "survived": 0, "timeout": 0, "suspicious": 0}, ids=[]
    )
    assert job.status == local_ci.PASSED
    empty = local_ci.Job("mutation", "3.12", ["mutmut"])
    local_ci.classify_mutation(
        empty, exit_code=0, counts={"killed": 0, "survived": 0, "timeout": 0, "suspicious": 0}, ids=[]
    )
    assert empty.status == local_ci.UNMEASURED, "zero mutants is not a clean result"


@pytest.mark.parametrize("exit_code", [1, 3])
def test_a_fatal_mutmut_exit_is_unmeasured_not_failed(exit_code: int) -> None:
    job = local_ci.Job("mutation", "3.12", ["mutmut"])
    local_ci.classify_mutation(
        job, exit_code=exit_code, counts={"killed": 1, "survived": 0, "timeout": 0, "suspicious": 0}, ids=[]
    )
    assert job.status == local_ci.UNMEASURED


def test_a_job_name_with_a_path_in_it_still_gets_a_log(tmp_path: Path) -> None:
    """`mutation:risk/approval_tokens.py` made run_job write into a missing directory and crash."""
    job = local_ci.Job("mutation:risk/approval_tokens.py", "3.12", [sys.executable, "-c", "print(1)"])
    local_ci.run_job(job, tmp_path, tmp_path / "logs", dict(os.environ), 30)
    assert job.status == local_ci.PASSED
    logs = list((tmp_path / "logs").iterdir())
    assert len(logs) == 1 and logs[0].read_text().strip() == "1"
