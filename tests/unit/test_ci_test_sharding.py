"""The suite is split across hosted jobs; no test may be lost or run twice in the split.

2026-12-04: the single hosted ``test`` job hit its 60-minute timeout at 27% / 21% of the
suite (run 47250410883), so the 70% coverage gate never ran. ``scripts/ci/shard_tests.py``
splits the suite by file after pytest's own collection; these tests hold it to three
properties: every collected file lands in exactly one shard, the assignment is the same
everywhere, and the combining job refuses a missing or overlapping shard instead of
reporting a lower coverage figure.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
import yaml

from scripts.ci import shard_tests as st

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO / ".github" / "workflows"


def _on_disk_test_files() -> list[str]:
    return sorted(p.relative_to(REPO).as_posix() for p in (REPO / "tests").rglob("test_*.py"))


# ── the partition ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("shards", [1, 2, 6, 8, 13])
def test_every_test_file_lands_in_exactly_one_shard(shards):
    files = _on_disk_test_files()
    durations, default = st.load_durations()
    plan = st.partition(files, shards, durations, default)
    assert len(plan) == shards
    flat = [f for s in plan for f in s]
    assert len(flat) == len(set(flat)), "a file was assigned to two shards"
    assert set(flat) == set(files), "a file was assigned to no shard"


def test_the_assignment_does_not_depend_on_input_order():
    files = _on_disk_test_files()
    durations, default = st.load_durations()
    forward = st.partition(files, 8, durations, default)
    backward = st.partition(list(reversed(files)), 8, durations, default)
    assert forward == backward


def test_heavy_files_are_spread_not_stacked():
    durations = {"a.py": 100.0, "b.py": 90.0, "c.py": 80.0, "d.py": 1.0}
    plan = st.partition(durations, 3, durations, 1.0)
    loads = st.shard_loads(plan, durations, 1.0)
    assert max(loads) == 100.0, f"the three heavy files share a shard: {plan}"


def test_the_recorded_durations_are_well_formed():
    durations, default = st.load_durations()
    assert durations, "the durations file is empty, so the shards are unbalanced"
    assert default > 0
    assert all(name.startswith("tests/") and name.endswith(".py") for name in durations)


def test_a_malformed_durations_file_is_refused(tmp_path):
    bad = tmp_path / "d.json"
    bad.write_text(json.dumps({"durations": {"tests/x.py": -1}}))
    with pytest.raises(ValueError):
        st.load_durations(bad)


# ── the verifier the coverage job runs ───────────────────────────────────────


def _manifest(index, count, selected, total, items_selected, items_total):
    return {
        "shard_index": index,
        "shard_count": count,
        "files_total": total,
        "files_selected": selected,
        "items_total": items_total,
        "items_selected": items_selected,
        "completed": True,
    }


def _good_manifests():
    total = ["t/a.py", "t/b.py", "t/c.py"]
    return [
        _manifest(0, 2, ["t/a.py", "t/c.py"], total, 5, 8),
        _manifest(1, 2, ["t/b.py"], total, 3, 8),
    ]


def test_a_complete_partition_verifies():
    assert st.verify_manifests(_good_manifests(), 2) == []


def test_a_missing_shard_is_unmeasured_not_a_lower_number():
    errors = st.verify_manifests(_good_manifests()[:1], 2)
    assert any("UNMEASURED" in e for e in errors), errors


def test_a_file_run_twice_is_refused():
    ms = _good_manifests()
    ms[1]["files_selected"] = ["t/b.py", "t/a.py"]
    assert any("t/a.py ran in shard 0 and shard 1" in e for e in st.verify_manifests(ms, 2))


def test_a_file_run_nowhere_is_refused():
    ms = _good_manifests()
    ms[1]["files_selected"] = []
    ms[1]["items_selected"] = 0
    errors = st.verify_manifests(ms, 2)
    assert any("ran in no shard" in e for e in errors), errors
    assert any("shards ran 5 items" in e for e in errors), errors


def test_shards_that_collected_different_suites_are_refused():
    ms = _good_manifests()
    ms[1]["files_total"] = ["t/a.py", "t/b.py"]
    ms[1]["items_total"] = 7
    errors = st.verify_manifests(ms, 2)
    assert any("different file sets" in e for e in errors), errors
    assert any("different item counts" in e for e in errors), errors


# ── the plugin, end to end, in a throwaway project ───────────────────────────


def test_the_plugin_splits_a_real_collection_without_losing_an_item(tmp_path):
    project = tmp_path / "proj"
    (project / "tests" / "sub").mkdir(parents=True)
    (project / "pytest.ini").write_text("[pytest]\nmarkers =\n    slow: slow\n")
    for i in range(7):
        body = "".join(f"def test_{j}():\n    pass\n" for j in range(i + 1))
        (project / "tests" / ("sub" if i % 2 else "") / f"test_m{i}.py").write_text(body)
    # A slow-marked test must be removed by `-m` BEFORE the split, as in CI.
    (project / "tests" / "test_slow.py").write_text("import pytest\n@pytest.mark.slow\ndef test_s():\n    pass\n")
    out = tmp_path / "manifests"
    env = {**os.environ, "PYTHONPATH": str(REPO)}
    for index in range(3):
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
                "-p",
                "scripts.ci.shard_tests",
                "-m",
                "not slow",
                "--shard-count",
                "3",
                "--shard-index",
                str(index),
                "--shard-manifest",
                str(out / f"shard-manifest-{index}.json"),
                "--shard-durations",
                str(tmp_path / "none.json"),
                "tests",
            ],
            cwd=project,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
        assert result.returncode == 0, result.stdout + result.stderr
    manifests = st.load_manifests(out)
    assert st.verify_manifests(manifests, 3) == []
    assert manifests[0]["items_total"] == sum(range(1, 8))
    assert "tests/test_slow.py" not in manifests[0]["files_total"]
    assert sum(m["items_selected"] for m in manifests) == 28
    assert all(m.get("completed") is True for m in manifests), "a shard that ran to the end must say so"


def test_the_verifier_cli_fails_on_a_missing_shard(tmp_path):
    for m in _good_manifests()[:1]:
        (tmp_path / f"shard-manifest-{m['shard_index']}.json").write_text(json.dumps(m))
    result = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "ci" / "shard_tests.py"), "--shards", "2", "--verify", str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 1
    assert "UNMEASURED" in result.stderr


# ── the workflows actually use it ─────────────────────────────────────────────


def _jobs(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))["jobs"]


@pytest.mark.parametrize("workflow", ["ci.yml"])  # the one workflow that runs the suite (2026-12-14)
def test_the_test_job_is_sharded_and_the_coverage_job_verifies_every_shard(workflow):
    jobs = _jobs(workflow)
    matrix = jobs["test"]["strategy"]["matrix"]
    shard_values = matrix["shard"]
    assert sorted(shard_values) == list(range(len(shard_values))) and len(shard_values) >= 2
    run = "\n".join(str(s.get("run", "")) for s in jobs["test"]["steps"])
    assert "-p scripts.ci.shard_tests" in run
    assert "--shard-count" in run and "--shard-index" in run
    # .coveragerc sets fail_under = 70, and pytest-cov enforces it on any run that
    # passes --cov. Measured in hosted run 47288838320: every shard failed on its own
    # partial figure (shard 0: "total of 18.73 is less than fail-under=70.00") with
    # every test green. A shard must switch the floor OFF explicitly; the floor
    # belongs to the combined figure in the coverage job.
    assert "--cov-fail-under=0" in run, "a shard inherits .coveragerc's 70% floor unless it disables it"
    assert [f for f in run.split() if f.startswith("--cov-fail-under")] == ["--cov-fail-under=0"], (
        "one shard cannot carry the whole-suite floor"
    )

    combine = jobs["coverage"]
    assert "test" in combine["needs"]
    combine_run = "\n".join(str(s.get("run", "")) for s in combine["steps"])
    assert f"--shards {len(shard_values)}" in combine_run
    assert "--verify" in combine_run
    assert "coverage combine" in combine_run
    assert "--fail-under=70" in combine_run


@pytest.mark.parametrize("workflow", ["ci.yml"])  # the one workflow that runs the suite (2026-12-14)
def test_shard_coverage_data_is_uploaded_even_when_tests_fail(workflow):
    steps = _jobs(workflow)["test"]["steps"]
    uploads = [
        s for s in steps if "upload-artifact" in str(s.get("uses", "")) and "coverage-data" in str(s.get("with", {}))
    ]
    assert uploads, "the shard's coverage data is never uploaded"
    step = uploads[0]
    assert "always()" in str(step.get("if", ""))
    assert step["with"].get("include-hidden-files") is True
    assert step["with"].get("if-no-files-found") == "error"


def test_the_suite_shards_both_interpreters_eight_ways():
    """Since 2026-12-14 ci.yml is the only workflow that runs the suite.

    This replaced a check that tests.yml and ci.yml sharded the same way.
    test_ci_workflow_parity.py refuses a second copy of the suite.
    """
    matrix = _jobs("ci.yml")["test"]["strategy"]["matrix"]
    assert matrix["shard"] == list(range(8))
    assert matrix["python-version"] == ["3.11", "3.12"]
    assert "test" not in _jobs("tests.yml")


def test_the_durations_file_names_its_source():
    doc = json.loads((REPO / "scripts" / "ci" / "test_durations.json").read_text())
    assert "47288838320" in doc["_source"]
    assert doc["measured_files"] >= 2000, "every collected file was measured in the sharded run"
    assert textwrap.dedent(doc["_source"]).strip()


def test_shards_balanced_on_different_durations_are_refused():
    """Measured 2026-12-04: one shard planned without the durations file and the
    verifier reported 300+ files run twice. Say the cause, not only the symptom."""
    ms = _good_manifests()
    ms[0]["durations_sha256"] = "a" * 64
    ms[1]["durations_sha256"] = None
    errors = st.verify_manifests(ms, 2)
    assert any("different durations files" in e for e in errors), errors


def test_a_shard_that_was_cancelled_mid_run_is_refused():
    """Measured 2026-12-04, run 47288838320: test (3.12, 6) hit the 60-minute timeout
    and was cancelled at 70%, yet the coverage job verified "8 shards ... none lost"
    and gated a combined figure that silently lacked the rest of that shard. The
    manifest is written at collection; only a shard that reaches the end of its
    session may count as having run its files."""
    ms = _good_manifests()
    del ms[1]["completed"]
    errors = st.verify_manifests(ms, 2)
    assert any("did not finish" in e and "shard 1" in e for e in errors), errors
