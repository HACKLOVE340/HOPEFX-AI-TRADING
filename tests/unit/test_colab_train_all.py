"""The Colab training runner enforces its rules in code (scripts/colab_train_all.py).

Run with ``pytest --noconftest tests/unit/test_colab_train_all.py``; standard library only.
"""

from __future__ import annotations

import datetime as dt
import gzip
import json
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts import colab_train_all as ct

CUT = dt.date(2024, 7, 10)


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    r = tmp_path / "repo"
    (r / "ml" / "benchmark").mkdir(parents=True)
    (r / "ml" / "benchmark" / "data.py").write_text("FROZEN_TEST_START = dt.date(2024, 7, 10)\n")
    (r / "ml" / "saved_models").mkdir()
    (r / "ml" / "saved_models" / "registry.json").write_text('{"active": "a"}\n')
    (r / "data").mkdir()
    (r / "data" / "prices.csv").write_text("Date,close\n2024-07-09,1\n2024-07-10,2\n")
    _git(r, "init", "-q")
    _git(r, "-c", "user.email=t@t", "-c", "user.name=t", "add", ".")
    _git(r, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init")
    _git(r, "remote", "add", "origin", "https://example.invalid/repo.git")
    return r


# ---------------------------------------------------------------- sealed window


def test_the_sealed_date_is_read_from_the_benchmark_module() -> None:
    assert ct.frozen_test_start(ROOT) == CUT


@pytest.mark.parametrize(
    ("name", "header", "rows"),
    [
        ("iso.csv", "Date,close", ["2024-07-08,1", "2024-07-09,2", "2024-07-10,3", "2026-01-01,4"]),
        ("epoch_s.csv", "timestamp,close", ["1720483200,1", "1720569600,2", "1720656000,3"]),
        ("epoch_ms.csv", "timestamp,close", ["1720483200000,1", "1720569600000,2"]),
        ("utc.csv.gz", "timestamp_utc,close", ["2024-07-09T00:00:00Z,1", "2024-07-10T00:00:00Z,2"]),
    ],
)
def test_cut_leaves_no_row_on_or_after_the_sealed_date(tmp_path: Path, name: str, header: str, rows: list[str]) -> None:
    p = tmp_path / name
    text = "\n".join([header, *rows]) + "\n"
    p.write_bytes(gzip.compress(text.encode()) if name.endswith(".gz") else text.encode())
    report = ct.cut_at(p, CUT)
    assert report.rows_kept < report.rows_before
    assert report.last_kept is not None and dt.date.fromisoformat(report.last_kept) < CUT
    assert ct.verify_cut(p, CUT) < CUT


def test_verify_refuses_a_file_that_still_holds_sealed_rows(tmp_path: Path) -> None:
    p = tmp_path / "x.csv"
    p.write_text("Date,close\n2024-07-09,1\n2024-07-10,2\n")
    with pytest.raises(RuntimeError, match="still holds 1 rows"):
        ct.verify_cut(p, CUT)


def test_every_committed_input_cuts_cleanly(tmp_path: Path) -> None:
    for rel in ct.SEALED_INPUTS:
        src = ROOT / rel
        assert src.is_file(), f"{rel} is not committed"
        copy = tmp_path / src.name
        shutil.copy(src, copy)
        report = ct.cut_at(copy, CUT)
        assert report.rows_kept > 0, rel
        assert dt.date.fromisoformat(report.last_kept) < CUT, rel


# ---------------------------------------------------------------- data boundary


def test_untracked_data_refuses_the_run(repo: Path, tmp_path: Path) -> None:
    (repo / "data" / "local_extra.csv").write_text("Date,close\n2020-01-01,1\n")
    with pytest.raises(RuntimeError, match="not committed"):
        ct.prepare(repo, tmp_path / "out", None)


def test_a_dukascopy_export_refuses_the_run(repo: Path) -> None:
    raw = repo / "data" / "approved_sources" / "raw"
    raw.mkdir(parents=True)
    (raw / "EURUSD_H1_raw.csv").write_text("timestamp,close\n1,1\n")
    assert any("Dukascopy" in p for p in ct.restricted_data(repo))


def test_the_wrong_commit_refuses_the_run(repo: Path, tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="expected"):
        ct.prepare(repo, tmp_path / "out", "0" * 40)


def test_prepare_cuts_and_disables_push(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ct, "SEALED_INPUTS", ("data/prices.csv",))
    meta = ct.prepare(repo, tmp_path / "out", None)
    assert meta["sealed_cuts"][0]["rows_kept"] == 1
    push = subprocess.run(
        ["git", "remote", "get-url", "--push", "origin"], cwd=repo, capture_output=True, text=True, check=False
    )
    assert "DISABLED" in push.stdout


# ---------------------------------------------------------------- no network, paper only


def _child(code: str) -> subprocess.CompletedProcess:
    env = {"PATH": os.environ.get("PATH", ""), "HOPEFX_NO_NETWORK": "1", "PYTHONPATH": str(ct.SITECUSTOMIZE_DIR)}
    return subprocess.run(
        [sys.executable, "-c", textwrap.dedent(code)], env=env, capture_output=True, text=True, timeout=60, check=False
    )


def test_a_job_cannot_open_an_outside_connection() -> None:
    res = _child(
        """
        import socket
        try:
            socket.create_connection(("203.0.113.9", 443), timeout=2)
        except OSError as e:
            print("BLOCKED", e)
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.connect(("203.0.113.9", 443))
        except ConnectionRefusedError as e:
            print("REFUSED", e)
        """
    )
    assert "BLOCKED" in res.stdout and res.stdout.count("network is disabled") == 2, res.stdout + res.stderr
    assert "REFUSED network is disabled" in res.stdout, res.stderr


def test_a_job_cannot_resolve_an_outside_host() -> None:
    res = _child(
        """
        import socket
        try:
            socket.getaddrinfo("api-fxpractice.oanda.com", 443)
        except socket.gaierror as e:
            print("NONAME", e)
        """
    )
    assert "NONAME" in res.stdout and "network is disabled" in res.stdout, res.stdout + res.stderr


def test_loopback_still_works_inside_a_job() -> None:
    res = _child(
        """
        import socket
        srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1)
        c = socket.create_connection(srv.getsockname(), timeout=2)
        print("LOOPBACK OK"); c.close(); srv.close()
        """
    )
    assert "LOOPBACK OK" in res.stdout, res.stderr


def test_the_job_environment_drops_secrets_and_forces_paper() -> None:
    env = ct.job_env(
        ROOT,
        {
            "PATH": "/bin",
            "OANDA_API_KEY": "secret",  # pragma: allowlist secret
            "DATABASE_URL": "postgres://x",
            "LIVE_TRADING_ENABLED": "true",
        },
    )
    assert "OANDA_API_KEY" not in env and "DATABASE_URL" not in env
    assert env["LIVE_TRADING_ENABLED"] == "false" and env["TRADING_MODE"] == "paper"
    assert env["HOPEFX_NO_NETWORK"] == "1"
    assert env["PYTHONPATH"].split(os.pathsep)[0] == str(ct.SITECUSTOMIZE_DIR)


# ---------------------------------------------------------------- nothing registered


def test_a_job_that_rewrites_the_registry_is_a_violation_and_is_undone(repo: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    code = (
        "import pathlib; p = pathlib.Path('ml/saved_models'); "
        "(p / 'registry.json').write_text('{\"active\": \"new\"}'); (p / 'new.pkl').write_bytes(b'x')"
    )
    job = ct.Job("writes_registry", ("{python}", "-c", code), (), "test")
    res = ct.run_job(job, repo, out, "tester", sys.executable)
    assert res.status == "VIOLATION"
    assert json.loads((repo / "ml/saved_models/registry.json").read_text()) == {"active": "a"}
    assert not (repo / "ml/saved_models/new.pkl").exists()
    assert (out / "quarantine" / "writes_registry" / "ml/saved_models/new.pkl").is_file()


def test_a_clean_job_passes_and_a_failing_one_does_not_stop_the_run(repo: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    ok = ct.Job(
        "ok",
        ("{python}", "-c", "import json,sys; open(sys.argv[1],'w').write('{}')", "{out}/ok.json"),
        ("ok.json",),
        "test",
    )
    bad = ct.Job("bad", ("{python}", "-c", "raise SystemExit(3)"), (), "test")
    results = [ct.run_job(j, repo, out, "tester", sys.executable) for j in (bad, ok)]
    assert [r.status for r in results] == ["FAIL", "PASS"]
    assert results[0].returncode == 3


def test_an_output_that_claims_a_frozen_read_is_a_violation(repo: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    code = "import json,sys; json.dump({'frozen_test_read': True}, open(sys.argv[1],'w'))"
    job = ct.Job("leaky", ("{python}", "-c", code, "{out}/r.json"), ("r.json",), "test")
    assert ct.run_job(job, repo, out, "tester", sys.executable).status == "VIOLATION"


def test_every_job_writes_only_to_the_output_folder() -> None:
    for job in ct.JOBS:
        for flag in ("--out", "--store"):
            if flag in job.argv:
                assert job.argv[job.argv.index(flag) + 1].startswith("{out}/"), (job.name, flag)
        assert "--register" not in job.argv


def test_the_output_folder_may_not_be_inside_the_repository(repo: Path) -> None:
    assert ct.main(["--out", str(repo / "x"), "--author", "t", "--repo", str(repo), "--dry-run"]) == 2


def test_cost_rules_are_read_from_the_repository() -> None:
    rules = ct.cost_rules(ROOT)
    assert rules["stress_cost_bps"] == 6.0
    assert rules["measured_cost_bps"] is not None and rules["measured_cost_bps"] > 4.0
