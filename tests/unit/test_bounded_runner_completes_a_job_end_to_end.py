# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""One job, all the way through: request, plan, delegation, execution, artifact, verification.

This is the vertical slice, asserted. Every layer is the real one:

* the request is a real ``RunnerJobRequest`` verified and pinned by
  ``ai.hub.kit_verifier`` — the control plane's own rules;
* the delegation is the real ``RunnerClient``: real ``httpx``, real
  ``X-Runner-Secret`` header, real HMAC-SHA256 signature over the real payload;
* the execution is the real bounded runner over HTTP on a real socket, the real
  ``RunnerCatalog``, the real digest re-measurement, the real child process and the
  real handler bytes under ``execution-kits/releases/``;
* the artifact is the real file the runner wrote, and the test hashes it itself
  rather than trusting the digest in the response.

Nothing is stubbed, so a change that breaks any link in the chain fails here. That
is the difference between a demonstration and a test: a demonstration shows the
chain working today, and this shows when it stops.

The runner is started on an ephemeral port in a background thread and torn down in
the fixture, so the suite needs no external service and no fixed port.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import threading
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
SECRET = "e2e-runner-shared-secret"  # pragma: allowlist secret — a test fixture the runner is started with


@pytest.fixture
def live_runner(tmp_path: Path):
    """A real bounded runner on a real socket, with a byte-identical datasets root."""
    import shutil

    from hopefx_runner.service import RunnerConfig, build_server

    registry = json.loads(
        (REPO / "execution-kits" / "datasets" / "approved-snapshots.json").read_text(encoding="utf-8")
    )
    datasets = tmp_path / "datasets"
    datasets.mkdir()
    # Every registered snapshot is staged, not just the default. A runner refuses a
    # dataset it does not hold ("dataset_absent"), so a box provisioned with the
    # approved set is what lets a test pin one deliberately — which is how the F-207
    # repair keeps proving that the coherence check can still fail.
    for entry in registry["snapshots"]:
        shutil.copyfile(REPO / entry["file"], datasets / Path(entry["file"]).name)

    config = RunnerConfig(
        secret=SECRET,
        state_dir=tmp_path / "state",
        datasets_root=datasets,
        runner_root=REPO / "execution-kits" / "runner",
        host="127.0.0.1",
        port=0,
        max_concurrent_jobs=2,
    )
    server = build_server(config)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    try:
        yield {"base_url": f"http://{host}:{port}", "state_dir": tmp_path / "state"}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _submit(job_type: str, base_url: str, **fields):
    """Build the dispatch the way the platform does, then send it with the real client."""
    from ai.job_runner_client import RunnerClient, RunnerJobRequest, verify_and_pin

    request = RunnerJobRequest(job_type=job_type, approval_ref="APR-E2E-1", requested_by="e2e-operator", **fields)
    verdict, pinned = verify_and_pin(request)
    assert verdict.allowed, [r.as_dict() for r in verdict.refusals]
    client = RunnerClient(base_url=base_url, secret=SECRET)
    return verdict, asyncio.run(client.submit(pinned))


def _a_contaminated_snapshot_ref() -> str | None:
    """A registered snapshot the measurement found incoherent — for exercising the check.

    Read from the registry rather than hardcoded, because hardcoding the file is how the
    previous version of the test ended up asserting the defect: it named `XAUUSD_40Y.csv`
    as "the" default and would have kept passing only while the default stayed bad.
    """
    registry = json.loads(
        (Path(__file__).resolve().parents[2] / "execution-kits" / "datasets" / "approved-snapshots.json").read_text(
            encoding="utf-8"
        )
    )
    for entry in registry.get("snapshots") or []:
        if (entry.get("quality") or {}).get("contaminated") and entry.get("dataset_ref") != registry.get(
            "default_snapshot_ref"
        ):
            return str(entry["dataset_ref"])
    return None


def _wait_for_terminal(base_url: str, job_id: str, timeout: float = 120.0) -> dict:
    """Poll the runner the way the console does, and fail loudly on a timeout."""
    from ai.job_runner_client import RunnerClient

    client = RunnerClient(base_url=base_url, secret=SECRET)
    deadline = time.monotonic() + timeout
    last: dict = {}
    while time.monotonic() < deadline:
        last = asyncio.run(client.get(job_id))
        if last.get("terminal"):
            return last
        time.sleep(0.2)
    raise AssertionError(f"job {job_id} did not reach a terminal state within {timeout}s; last record: {last}")


# ── the slice ─────────────────────────────────────────────────────────────────


def test_the_catalog_route_reports_what_the_runner_implements(live_runner) -> None:
    from ai.job_runner_client import RunnerClient

    catalog = asyncio.run(RunnerClient(base_url=live_runner["base_url"], secret=SECRET).catalog())
    kits = {entry["kit"]: entry for entry in catalog["kits"]}
    assert "report" in kits and "backtest" in kits
    for kit in kits.values():
        for version in kit["versions"]:
            assert version["handler_digest_agrees"] is True, "the runner listed a release whose bytes do not match"
            assert version["runnable"] is True


def test_a_report_job_completes_with_a_measured_artifact(live_runner) -> None:
    """The whole slice: verified, dispatched, executed, artifact written, digest measured."""
    verdict, accepted = _submit("report", live_runner["base_url"], profile="standard")
    job_id = accepted["job_id"]

    assert accepted["state"] in {"verified", "running", "succeeded"}
    assert accepted["kit"] == "report"
    assert accepted["handler_digest"] == verdict.manifest["handler_digest"]
    assert accepted["dataset_sha256"] == verdict.manifest["dataset_sha256"]
    # `kit_verification` is added by the control-plane route, not by the runner, so it
    # is asserted where it is produced (api/ai_core_jobs.submit) and not here. What
    # this layer must echo is the identity it actually verified against.
    assert accepted["kit_version"] == verdict.manifest["execution_kit_version"]

    final = _wait_for_terminal(live_runner["base_url"], job_id)
    assert final["state"] == "succeeded", final.get("error")
    assert final["summary"]
    assert final["artifacts"], "a succeeded job must produce an artifact"

    # Progress is a ledger, not a percentage: named stages, in order, each stamped.
    stages = [event["stage"] for event in final["progress"]]
    assert "verified" in stages and "loaded" in stages and "measure" in stages
    assert all("at" in event for event in final["progress"]), "an event without a timestamp cannot be a ledger"
    assert all("percent" not in event for event in final["progress"]), (
        "the runner cannot know what fraction of a handler's work is done, so it must not emit a percentage"
    )

    # The artifact: hashed here, by the test, rather than trusting the response.
    artifact = final["artifacts"][0]
    path = live_runner["state_dir"] / "jobs" / job_id / "artifacts" / artifact["name"]
    assert path.is_file(), f"the runner reported {artifact['name']} but it is not on disk"
    measured = hashlib.sha256(path.read_bytes()).hexdigest()
    assert measured == artifact["sha256"], "the reported artifact digest is not the digest of the bytes on disk"

    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["sections"]["platform"]["dataset_digest_agrees"] is True
    data = document["sections"]["data"]
    assert data["rows_used"] > 100, "the default snapshot has hundreds of bars at least"
    # F-207 changed what the default IS: the registry's rule now prefers a snapshot with no
    # measured OHLC coherence violation, so an unpinned job reads a clean file and the report
    # says so. Asserting `coherent is False` here — the previous form of this test — pinned
    # the defect in place: it passed only while the default was the contaminated
    # `XAUUSD_50Y.csv` that `ml/train_advanced.py` refuses by name. The check's ability to
    # FAIL is proven below by running it over that file deliberately, which is what this
    # assertion was always trying to establish.
    assert data["coherence"]["coherent"] is True, (
        "the default snapshot is contaminated again — the registry's default rule should not select a file "
        "with OHLC coherence violations while a clean one exists (F-207)"
    )

    # …and the check still discriminates: pin the contaminated history explicitly and it
    # must be reported as incoherent, with a warning, by the same code path.
    dirty_ref = _a_contaminated_snapshot_ref()
    assert dirty_ref, "no contaminated snapshot is registered — the measurement or the files changed"
    _, dirty_accepted = _submit("report", live_runner["base_url"], profile="standard", dataset_ref=dirty_ref)
    dirty_final = _wait_for_terminal(live_runner["base_url"], dirty_accepted["job_id"])
    assert dirty_final["state"] == "succeeded", dirty_final.get("error")
    dirty_artifact = dirty_final["artifacts"][0]
    dirty_path = live_runner["state_dir"] / "jobs" / dirty_accepted["job_id"] / "artifacts" / dirty_artifact["name"]
    dirty_document = json.loads(dirty_path.read_text(encoding="utf-8"))
    dirty_data = dirty_document["sections"]["data"]
    assert dirty_data["coherence"]["coherent"] is False, (
        f"the report found the contaminated snapshot {dirty_ref} coherent; either the check stopped running or "
        "the file changed"
    )
    assert dirty_final["warnings"], "an incoherent snapshot must produce a warning the operator can read"
    assert data["flat_bars"]["count"] > 0


def test_a_backtest_job_completes_and_reports_baselines(live_runner) -> None:
    """The second kit, on the same wire, to show the runner is not one special case."""
    _verdict, accepted = _submit("backtest", live_runner["base_url"], profile="standard", years="8")
    final = _wait_for_terminal(live_runner["base_url"], accepted["job_id"])

    assert final["state"] == "succeeded", final.get("error")
    assert final["kit"] == "backtest"
    names = {artifact["name"] for artifact in final["artifacts"]}
    assert names == {"backtest_report.json", "equity_curve.json"}

    for artifact in final["artifacts"]:
        path = live_runner["state_dir"] / "jobs" / final["job_id"] / "artifacts" / artifact["name"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == artifact["sha256"]

    report = json.loads(
        (live_runner["state_dir"] / "jobs" / final["job_id"] / "artifacts" / "backtest_report.json").read_text(
            encoding="utf-8"
        )
    )
    assert report["results"]["baselines"]["always_long"]["total_return"] is not None
    assert any(item["measurement"] == "tradeable edge" for item in report["unavailable"])
    assert final["metrics"]["trades"] >= 0


def test_the_runner_refuses_a_dispatch_signed_with_the_wrong_secret(live_runner) -> None:
    """The live surface, not just the in-process object: a bad secret never reaches a child."""
    import httpx

    from ai.job_runner_client import RunnerClient  # noqa: F401  (imported to prove the module loads with the runner live)

    # The value that must NOT authenticate. detect-secrets flags it as a keyword
    # because of the header name, which is the point of the assertion.
    wrong = "the-wrong-secret"  # pragma: allowlist secret — a value that must fail, not a credential
    response = httpx.post(
        f"{live_runner['base_url']}/v1/jobs",
        headers={"X-Runner-Secret": wrong},
        json={"job_id": "00000000-0000-0000-0000-000000000000"},
        timeout=10.0,
    )
    assert response.status_code == 401
    assert response.json()["detail"]["reason"] == "signature_invalid"


def test_a_cancelled_job_stops_and_says_it_was_cancelled(live_runner) -> None:
    """Cancellation is a real stop of a real child, and it is recorded as one."""
    from ai.job_runner_client import RunnerClient

    _verdict, accepted = _submit("report", live_runner["base_url"], profile="extended")
    job_id = accepted["job_id"]
    client = RunnerClient(base_url=live_runner["base_url"], secret=SECRET)
    asyncio.run(client.cancel(job_id))

    final = _wait_for_terminal(live_runner["base_url"], job_id)
    # Either the cancellation landed before the handler finished, or the job won the
    # race. Both are correct outcomes; what must never happen is a job that reports
    # success after being cancelled, or a cancel that leaves the record untouched.
    assert final["state"] in {"cancelled", "succeeded"}
    if final["state"] == "cancelled":
        # A cancelled job must say so in its own words, and must not have gone on to
        # report a result: the failure mode this guards against is a cancel that is
        # acknowledged and then ignored.
        assert "cancel" in (final.get("error") or "").lower()
        assert final["artifacts"] == [], "a cancelled job must not present artifacts as if it finished"
    else:
        # The job won the race legitimately, and then the cancel response was honest
        # about not having stopped anything.
        assert final["finished_at"] is not None


def test_the_job_record_survives_the_process_that_made_it(live_runner) -> None:
    """The store is on disk, so the console is not a view of the runner's uptime."""
    _verdict, accepted = _submit("report", live_runner["base_url"], profile="smoke")
    final = _wait_for_terminal(live_runner["base_url"], accepted["job_id"])

    record_path = live_runner["state_dir"] / "jobs" / final["job_id"] / "job.json"
    assert record_path.is_file()
    on_disk = json.loads(record_path.read_text(encoding="utf-8"))
    assert on_disk["job_id"] == final["job_id"]
    assert on_disk["state"] == "succeeded"
    assert on_disk["artifacts"][0]["sha256"] == final["artifacts"][0]["sha256"]
