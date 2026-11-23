"""scripts/local_ci.py: evidence chain, dirty-tree refusal, error != pass, register integration."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from scripts import ai_capability_crosswalk as crosswalk
from scripts import ai_domain_capabilities as domains
from scripts import local_ci
from scripts.git_env import scrubbed_env

TEST_FILE = "tests/unit/test_thing.py"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True, env=scrubbed_env()
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.invalid")
    _git(tmp_path, "config", "user.name", "t")
    (tmp_path / "a.txt").write_text("a\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-qm", "c1")
    local_ci._chain_cache.clear()
    return tmp_path


def _body(repo: Path, counts: dict | None = None, status: str = "PASSED") -> dict:
    counts = counts if counts is not None else {"passed": 3, "failed": 0, "errors": 0, "skipped": 0}
    return {
        "schema": local_ci.SCHEMA,
        "commit": _git(repo, "rev-parse", "HEAD"),
        "verdict": status,
        "jobs": [{"name": "pytest-fast", "python": "3.12", "status": status, "test_files": {TEST_FILE: counts}}],
    }


def _ref(repo: Path) -> str:
    return f"local-ci:{_git(repo, 'rev-parse', 'HEAD')}:{TEST_FILE}"


def test_chain_verifies_and_links(repo: Path) -> None:
    local_ci.append_record(repo, _body(repo), None)
    (repo / "b.txt").write_text("b\n")
    _git(repo, "add", "b.txt")
    _git(repo, "commit", "-qm", "c2")
    local_ci.append_record(repo, _body(repo), None)
    entries = local_ci.verify_chain(repo)
    assert [e["seq"] for e in entries] == [1, 2]
    second = json.loads((repo / local_ci.EVIDENCE_DIR / entries[1]["path"]).read_text())
    assert second["prev_record_sha256"] == entries[0]["record_sha256"]
    assert second["signature"]["status"] == "unsigned"


def test_edited_record_is_detected(repo: Path) -> None:
    path = local_ci.append_record(repo, _body(repo), None)
    data = json.loads(path.read_text())
    data["verdict"] = "PASSED-ish"
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    with pytest.raises(local_ci.EvidenceBroken, match="edited"):
        local_ci.verify_chain(repo)


def test_deleted_index_line_is_detected(repo: Path) -> None:
    local_ci.append_record(repo, _body(repo), None)
    local_ci.append_record(repo, _body(repo), None)
    index = repo / local_ci.EVIDENCE_DIR / local_ci.INDEX_NAME
    lines = index.read_text().splitlines()
    index.write_text(lines[1] + "\n")
    with pytest.raises(local_ci.EvidenceBroken):
        local_ci.verify_chain(repo)


def test_signature_detects_forged_rebuild(repo: Path) -> None:
    path = local_ci.append_record(repo, _body(repo), "k1")
    local_ci.verify_chain(repo, "k1")
    with pytest.raises(local_ci.EvidenceBroken, match="HMAC"):
        local_ci.verify_chain(repo, "other-key")
    assert json.loads(path.read_text())["signature"]["status"] == "signed"


def test_dirty_tree_is_refused(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (repo / "a.txt").write_text("changed\n")
    assert local_ci.dirty_paths(repo) == ["a.txt"]
    monkeypatch.setattr(local_ci, "REPO", repo)
    assert local_ci.main([]) == 3
    assert not (repo / local_ci.EVIDENCE_DIR).exists()


@pytest.mark.parametrize(
    ("exit_code", "expected"), [(0, "PASSED"), (1, "FAILED"), (2, "UNMEASURED"), (5, "UNMEASURED")]
)
def test_pytest_error_is_never_a_pass(tmp_path: Path, exit_code: int, expected: str) -> None:
    junit = tmp_path / "j.xml"
    junit.write_text(
        '<testsuites><testsuite><testcase classname="x" name="t" file="tests/x.py"/></testsuite></testsuites>'
    )
    job = local_ci.Job("pytest-fast", "3.12", [], exit_code=exit_code)
    assert local_ci.classify_pytest(job, junit).status == expected


def test_exit_zero_without_results_is_unmeasured(tmp_path: Path) -> None:
    job = local_ci.Job("pytest-fast", "3.12", [], exit_code=0)
    assert local_ci.classify_pytest(job, tmp_path / "missing.xml").status == "UNMEASURED"


def test_unmeasured_job_blocks_a_passed_verdict(repo: Path) -> None:
    jobs = [local_ci.Job("a", None, [], status="PASSED"), local_ci.Job("b", None, [], status="UNMEASURED")]
    body = local_ci.build_record(repo, "full", [], jobs, [])
    assert body["verdict"] == "UNMEASURED"


def test_runtime_evidence_accepts_a_passing_ancestor(repo: Path) -> None:
    local_ci.append_record(repo, _body(repo), None)
    assert local_ci.check_runtime_evidence(_ref(repo), repo) is None


def test_runtime_evidence_rejects_non_ancestor(repo: Path) -> None:
    _git(repo, "checkout", "-qb", "side")
    (repo / "s.txt").write_text("s\n")
    _git(repo, "add", "s.txt")
    _git(repo, "commit", "-qm", "side")
    local_ci.append_record(repo, _body(repo), None)
    ref = _ref(repo)
    _git(repo, "checkout", "-q", "main")
    local_ci._chain_cache.clear()
    assert "not an ancestor" in (local_ci.check_runtime_evidence(ref, repo) or "")


def test_runtime_evidence_rejects_failed_or_missing_test(repo: Path) -> None:
    local_ci.append_record(repo, _body(repo, {"passed": 2, "failed": 1, "errors": 0, "skipped": 0}, "FAILED"), None)
    assert "did not pass" in (local_ci.check_runtime_evidence(_ref(repo), repo) or "")
    other = _ref(repo).replace(TEST_FILE, "tests/unit/test_other.py")
    assert "did not run" in (local_ci.check_runtime_evidence(other, repo) or "")


def test_runtime_evidence_rejects_broken_chain_and_bad_form(repo: Path) -> None:
    path = local_ci.append_record(repo, _body(repo), None)
    assert "not of the form" in (local_ci.check_runtime_evidence("CI run 123", repo) or "")
    path.write_text(path.read_text().replace('"PASSED"', '"FAILED"', 1))
    local_ci._chain_cache.clear()
    assert "does not verify" in (local_ci.check_runtime_evidence(_ref(repo), repo) or "")


def _register(tmp: Path, status: str, runtime: list[str]) -> Path:
    path = tmp / "reg.toml"
    rt = ", ".join(json.dumps(r) for r in runtime)
    path.write_text(
        f'[meta]\nentries = 1\n\n[domain-01]\nlayer = "A"\ntitle = "T"\nstatus = "{status}"\n'
        f'evidence = ["a.txt"]\ngap = ""\nruntime_evidence = [{rt}]\n'
    )
    return path


def test_register_verified_needs_valid_local_ci(repo: Path) -> None:
    local_ci.append_record(repo, _body(repo), None)
    good = domains.check(_register(repo, "VERIFIED_EXISTING", [_ref(repo)]), repo=repo)
    assert not [b for b in good.blocking if b.startswith("domain-01")]
    bad = domains.check(_register(repo, "VERIFIED_EXISTING", ["github run 1"]), repo=repo)
    assert any("not of the form" in b for b in bad.blocking)
    none = domains.check(_register(repo, "VERIFIED_EXISTING", []), repo=repo)
    assert any("needs runtime_evidence" in b for b in none.blocking)


def test_crosswalk_uses_the_same_rule() -> None:
    assert crosswalk.domains.runtime_evidence_problems is domains.runtime_evidence_problems


def test_hook_installs_and_refuses_foreign(repo: Path) -> None:
    hook = local_ci.install_hook(repo)
    assert "--profile fast" in hook.read_text()
    hook.write_text("#!/bin/sh\necho mine\n")
    with pytest.raises(local_ci.EvidenceBroken):
        local_ci.install_hook(repo)


def test_an_unparseable_junit_report_is_logged_not_swallowed(tmp_path, caplog):
    junit = tmp_path / "junit.xml"
    junit.write_text("<testsuite><testcase")  # truncated mid-write
    with caplog.at_level("WARNING"):
        assert local_ci._failing_ids(junit) == []
    assert any("could not parse junit report" in r.getMessage() for r in caplog.records)
