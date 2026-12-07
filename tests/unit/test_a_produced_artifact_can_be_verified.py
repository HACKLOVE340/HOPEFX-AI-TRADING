# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Verification is something an operator does, not a digest they are asked to trust.

The job console could say "artifact report.json, sha256 3d82faff…" and nothing more,
because nothing served the bytes. A digest nobody can re-hash is a claim, not
evidence — and the whole point of the execution kit is that a reviewer can check
what ran instead of believing a summary of it.

So the runner serves its own artifacts, and the serving path is where the honesty
lives:

* **the bytes are re-measured before they are handed over.** A record says "this job
  produced these bytes". If the file has changed since, the record is describing
  something that no longer exists, and serving it under the recorded digest would
  present altered evidence as verified evidence. That is the adversarial case this
  file is built around, and it is tested by altering the file.
* **the digest travels with the bytes**, so a client comparing what it hashed
  against what it was told is comparing two values the runner produced.
* **an artifact the record does not declare is refused by name**, traversal
  included: the name never becomes a path component the store did not write.
* **an unauthenticated request gets no bytes and no digest.**

The live runner and the real handler are used throughout; the artifact under test is
one a real job really produced.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import shutil
import threading
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
SECRET = "artifact-runner-shared-secret"  # pragma: allowlist secret — a test fixture the runner is started with


@pytest.fixture
def live_runner(tmp_path: Path):
    """A real bounded runner, plus one real job that really produced an artifact."""
    from hopefx_runner.service import RunnerConfig, build_server

    registry = json.loads(
        (REPO / "execution-kits" / "datasets" / "approved-snapshots.json").read_text(encoding="utf-8")
    )
    entry = next(e for e in registry["snapshots"] if e["dataset_ref"] == registry["default_snapshot_ref"])
    datasets = tmp_path / "datasets"
    datasets.mkdir()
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
    base_url = f"http://{host}:{port}"

    from ai.job_runner_client import RunnerClient, RunnerJobRequest, verify_and_pin

    request = RunnerJobRequest(
        job_type="report", approval_ref="APR-ARTIFACT-1", requested_by="artifact-operator", profile="standard"
    )
    verdict, pinned = verify_and_pin(request)
    assert verdict.allowed, [r.as_dict() for r in verdict.refusals]
    client = RunnerClient(base_url=base_url, secret=SECRET)
    accepted = asyncio.run(client.submit(pinned))

    import time

    deadline = time.monotonic() + 120.0
    record: dict = {}
    while time.monotonic() < deadline:
        record = asyncio.run(client.get(accepted["job_id"]))
        if record.get("terminal"):
            break
        time.sleep(0.2)
    assert record.get("state") == "succeeded", record
    assert record["artifacts"], "the job succeeded and produced no artifact to verify"

    try:
        yield {
            "base_url": base_url,
            "job_id": accepted["job_id"],
            "record": record,
            "artifact": record["artifacts"][0],
            "artifacts_dir": Path(tmp_path) / "state" / "jobs" / accepted["job_id"] / "artifacts",
        }
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _fetch(live_runner, name: str, *, secret: str | None = SECRET):
    import httpx

    headers = {} if secret is None else {"X-Runner-Secret": secret}
    return httpx.get(
        f"{live_runner['base_url']}/v1/jobs/{live_runner['job_id']}/artifacts/{name}", headers=headers, timeout=30.0
    )


# ── the happy path: the bytes are the bytes ───────────────────────────────────


def test_the_artifact_a_job_produced_is_served_and_hashes_to_its_recorded_digest(live_runner) -> None:
    """The console's verify step, end to end, against the real file."""
    artifact = live_runner["artifact"]
    response = _fetch(live_runner, artifact["name"])

    assert response.status_code == 200
    assert len(response.content) == artifact["bytes"], "the served length is not the recorded length"
    measured = hashlib.sha256(response.content).hexdigest()
    assert measured == artifact["sha256"], "the served bytes do not hash to the digest in the record"
    # The header carries the same value, so a client that trusts the header and a
    # client that re-hashes agree — one comparison rather than two claims.
    assert response.headers["X-Artifact-Sha256"] == artifact["sha256"]
    assert int(response.headers["Content-Length"]) == artifact["bytes"]
    assert response.headers["Content-Type"] == artifact["media_type"]


def test_the_served_artifact_is_the_document_the_handler_composed(live_runner) -> None:
    """Not just any bytes with the right digest — the handler's own output."""
    response = _fetch(live_runner, live_runner["artifact"]["name"])
    document = json.loads(response.content)
    assert document["generated_by"]["kit"] == "report"
    platform = document["sections"]["platform"]
    assert platform["dataset_sha256_measured"] == live_runner["record"]["dataset_sha256"]
    assert platform["dataset_digest_agrees"] is True
    # The job's identity reaches the artifact, so an artifact found later can be
    # traced to the job that made it without the runner being up.
    assert platform["job_id"] == live_runner["job_id"]
    assert platform["approval_ref"] == "APR-ARTIFACT-1"


# ── the case this route exists for ────────────────────────────────────────────


def test_bytes_altered_after_the_measurement_are_refused_not_served(live_runner) -> None:
    """An artifact that no longer matches its record is not evidence any more.

    This is the adversarial case: something rewrote the file after the runner
    measured it. Serving it under the recorded digest would make the console's
    verify step succeed on tampered evidence, which is worse than failing.
    """
    artifact = live_runner["artifact"]
    path = live_runner["artifacts_dir"] / artifact["name"]
    original = path.read_bytes()
    try:
        path.write_bytes(original + b"\n")
        response = _fetch(live_runner, artifact["name"])
        assert response.status_code == 409
        detail = response.json()["detail"]
        assert detail["reason"] == "artifact_bytes_changed_since_measurement"
        # The refusal says which digest it measured, so an operator can tell a
        # rewrite from a corruption without guessing.
        assert artifact["sha256"][:16] in detail["detail"]
    finally:
        path.write_bytes(original)

    # …and the original bytes are served again once the file is put back, which is
    # what makes this a measurement rather than a latch.
    restored = _fetch(live_runner, artifact["name"])
    assert restored.status_code == 200
    assert hashlib.sha256(restored.content).hexdigest() == artifact["sha256"]


def test_an_artifact_the_record_does_not_declare_is_refused_by_name(live_runner) -> None:
    """The name never becomes a path the store did not write."""
    for name in ("report.json.bak", "not-produced.json"):
        response = _fetch(live_runner, name)
        assert response.status_code == 409, name
        assert response.json()["detail"]["reason"] == "artifact_not_in_record"

    # A traversal attempt is refused for the same reason and by the same rule: the
    # artifact-name pattern has no separator in it.
    traversal = _fetch(live_runner, "..%2F..%2Fjob.json")
    assert traversal.status_code in {409, 404}, "a traversal-shaped name reached the store"
    if traversal.status_code == 409:
        assert traversal.json()["detail"]["reason"] in {"artifact_not_in_record", "request_malformed"}


def test_an_unknown_job_is_refused_by_name(live_runner) -> None:
    """A different fault gets a different name, so an operator looks in one place."""
    import httpx

    response = httpx.get(
        f"{live_runner['base_url']}/v1/jobs/00000000-0000-0000-0000-000000000000/artifacts/report.json",
        headers={"X-Runner-Secret": SECRET},
        timeout=30.0,
    )
    assert response.status_code == 409
    assert response.json()["detail"]["reason"] == "job_not_found"


# ── the artifact route is behind the same gate as everything else ─────────────


def test_the_artifact_route_needs_the_secret_and_returns_no_bytes(live_runner) -> None:
    """A digest is job data; an unauthenticated caller gets neither bytes nor one."""
    artifact = live_runner["artifact"]
    for headers in ({}, {"X-Runner-Secret": "the-wrong-secret"}):  # pragma: allowlist secret — a value that must fail
        import httpx

        response = httpx.get(
            f"{live_runner['base_url']}/v1/jobs/{live_runner['job_id']}/artifacts/{artifact['name']}",
            headers=headers,
            timeout=30.0,
        )
        assert response.status_code == 401
        assert artifact["sha256"] not in response.text
        assert response.content != _fetch(live_runner, artifact["name"]).content
