# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The runner's own history: what it has actually run, and what a listing may not do.

The job console tracked only the ids submitted from the browser it was open in, and
said so in its own copy, because no route answered this question. The runner keeps
one record per job on disk, so it is the only component that can answer "what has
executed here" — a job run from another session, or before a reload, was invisible.

These tests are about the difference between a history and a claim:

* the row must describe a job that **really ran**, with the identity tuple that the
  record by id reports — not a plausible-looking summary of nothing;
* an **empty store is an empty list**, not an error and not a blank that a console
  could render as a healthy zero;
* an **unreadable record is listed**, because dropping it is how an operator
  concludes a job never ran;
* a **non-integer limit is refused by name**, and the runner's own ceiling holds —
  a bounds check the console would otherwise have to duplicate;
* the listing needs the **secret**, like every other route that carries job data;
* a summary stays a summary: the whole progress ledger and every artifact belong to
  the detail route, and a listing that quietly grew into a second copy of it is how
  a console's history becomes a megabyte nobody expands.

The runner is real and on a real socket, started the same way the console's traffic
reaches it. Nothing here is stubbed.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import threading
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
SECRET = "listing-runner-shared-secret"  # pragma: allowlist secret — a test fixture the runner is started with


@pytest.fixture
def live_runner(tmp_path: Path):
    """A real bounded runner on a real socket, with a byte-identical datasets root."""
    from hopefx_runner.service import RunnerConfig, build_server

    registry = json.loads(
        (REPO / "execution-kits" / "datasets" / "approved-snapshots.json").read_text(encoding="utf-8")
    )
    datasets = tmp_path / "datasets"
    datasets.mkdir()
    # The pinned bytes, copied — never an invented CSV. A fabricated input makes a
    # digest test pass on a file the runner would really have refused. Every approved
    # snapshot is staged: a runner serves only datasets it holds, and the warnings
    # under test come from the contaminated history, which must therefore be here.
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


def _client(base_url: str):
    from ai.job_runner_client import RunnerClient

    return RunnerClient(base_url=base_url, secret=SECRET)


def _submit(job_type: str, base_url: str, **fields) -> dict:
    from ai.job_runner_client import RunnerJobRequest, verify_and_pin

    request = RunnerJobRequest(job_type=job_type, approval_ref="APR-LIST-1", requested_by="listing-operator", **fields)
    verdict, pinned = verify_and_pin(request)
    assert verdict.allowed, [r.as_dict() for r in verdict.refusals]
    return asyncio.run(_client(base_url).submit(pinned))


def _wait_for_terminal(base_url: str, job_id: str, timeout: float = 120.0) -> dict:
    deadline = __import__("time").monotonic() + timeout
    last: dict = {}
    while __import__("time").monotonic() < deadline:
        last = asyncio.run(_client(base_url).get(job_id))
        if last.get("terminal"):
            return last
        __import__("time").sleep(0.2)
    raise AssertionError(f"job {job_id} did not settle within {timeout}s; last record: {last}")


# ── what the listing must describe ────────────────────────────────────────────


def test_the_listing_names_the_job_that_really_ran(live_runner) -> None:
    """A row must be the record, summarised — not a description of a request."""
    accepted = _submit("report", live_runner["base_url"], profile="smoke")
    job_id = accepted["job_id"]
    record = _wait_for_terminal(live_runner["base_url"], job_id)

    listing = asyncio.run(_client(live_runner["base_url"]).list_jobs())
    row = next((entry for entry in listing["jobs"] if entry["job_id"] == job_id), None)
    assert row is not None, f"{job_id} ran and is not in the listing: {listing}"

    # The identity tuple is the point of the row: an operator scanning the history
    # is asking which code ran, over which bytes, and whether it produced anything.
    assert row["state"] == "succeeded"
    assert row["terminal"] is True
    for field in ("kit", "kit_version", "handler_digest", "dataset_ref", "dataset_sha256"):
        assert row[field] == record[field], f"{field} differs between the listing and the record"
        assert row[field], f"{field} is empty on a job that really ran"
    assert row["artifact_count"] == len(record["artifacts"]) == 1
    assert row["progress_count"] == len(record["progress"]) > 0
    assert row["finished_at"] is not None and row["started_at"] is not None
    assert listing["state_counts"] == {"succeeded": 1}


def test_an_empty_store_lists_nothing_without_failing(live_runner) -> None:
    """No jobs is a fact the console renders as one; it must not be an error."""
    listing = asyncio.run(_client(live_runner["base_url"]).list_jobs())
    assert listing["jobs"] == []
    assert listing["available"] == 0
    assert listing["returned"] == 0
    assert listing["state_counts"] == {}
    assert listing["scan_truncated"] is False


def test_the_listing_is_total_and_the_limit_is_the_runners_own(live_runner) -> None:
    """Order is total and reproducible; the ceiling is enforced where it is defined.

    Note what is NOT asserted: that two jobs submitted a moment apart come back in
    submission order. ``created_at`` is whole seconds, so two dispatches inside the
    same second tie, and the tie is broken on the job id — which is a uuid and
    orders by nothing. Asserting submission order here passed on a fast machine
    only because the runner happened to take more than a second over the first job,
    which makes it a test of the machine rather than of the listing. The order by
    ``created_at`` is proven below against records whose timestamps the test owns.
    """
    from hopefx_runner.store import MAX_LISTED_JOBS

    first = _submit("report", live_runner["base_url"], profile="smoke")["job_id"]
    _wait_for_terminal(live_runner["base_url"], first)
    second = _submit("report", live_runner["base_url"], profile="standard")["job_id"]
    _wait_for_terminal(live_runner["base_url"], second)

    client = _client(live_runner["base_url"])
    listing = asyncio.run(client.list_jobs())
    ids = [row["job_id"] for row in listing["jobs"]]
    assert sorted(ids) == sorted([first, second]), f"the listing lost a job: {ids}"
    assert listing["available"] == 2
    assert _order_key(listing["jobs"]) == sorted(_order_key(listing["jobs"]), reverse=True), (
        "the listing is not in its documented newest-first order"
    )

    one = asyncio.run(client.list_jobs(limit=1))
    assert len(one["jobs"]) == 1 and one["jobs"][0]["job_id"] == ids[0], "limit=1 is not the head of the listing"
    # `available` still counts past the limit, so a console can say "showing 1 of 2"
    # rather than implying the store holds one job.
    assert one["available"] == 2 and one["returned"] == 1 and one["limit"] == 1

    # A limit of zero would be an empty page for a caller who asked for a page;
    # an enormous limit must not become an unbounded read.
    assert asyncio.run(client.list_jobs(limit=0))["limit"] == 1
    assert asyncio.run(client.list_jobs(limit=10**6))["limit"] == MAX_LISTED_JOBS


def _order_key(rows) -> list[tuple[int, str]]:
    """The listing's own sort key, so the assertion is about the order it documents."""
    return [(int(row.get("created_at") or 0), str(row.get("job_id") or "")) for row in rows]


def test_newest_first_is_ordered_by_the_records_own_timestamp(tmp_path: Path) -> None:
    """Not by directory name and not by mtime — both of which order by nothing.

    A job id is a uuid, so a store listing sorted on it would look arbitrary; and a
    file's mtime moves when anything writes into the job's directory, which would
    make a job appear to have happened again. The record's ``created_at`` is the
    only field that means when the job was asked for.
    """
    from hopefx_runner.store import JobStore

    store = JobStore(tmp_path / "state")
    wanted = [("aaaa1111", 100), ("bbbb2222", 300), ("cccc3333", 200)]
    for job_id, created in wanted:
        directory = store.jobs_dir / job_id
        directory.mkdir(parents=True)
        (directory / "job.json").write_text(
            json.dumps(
                {
                    "job_id": job_id,
                    "created_at": created,
                    "state": "succeeded",
                    "progress": [],
                    "artifacts": [],
                }
            ),
            encoding="utf-8",
        )

    listing = JobStore(tmp_path / "state").list_records()
    assert [row["job_id"] for row in listing["jobs"]] == ["bbbb2222", "cccc3333", "aaaa1111"]
    assert listing["scanned"] == 3 and listing["scan_truncated"] is False


def test_a_non_integer_limit_is_refused_by_name(live_runner) -> None:
    """Refused, not silently coerced — a defaulted answer to a wrong question."""
    import httpx

    response = httpx.get(
        f"{live_runner['base_url']}/v1/jobs",
        headers={"X-Runner-Secret": SECRET},
        params={"limit": "all-of-them"},
        timeout=10.0,
    )
    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail["reason"] == "limit_not_an_integer"
    assert "all-of-them" in detail["message"]


def test_the_listing_needs_the_secret_and_leaks_no_job_data(live_runner) -> None:
    """The route is behind the same gate as every other route that carries a record."""
    import httpx

    accepted = _submit("report", live_runner["base_url"], profile="smoke")
    _wait_for_terminal(live_runner["base_url"], accepted["job_id"])

    # The value that must NOT authenticate. detect-secrets flags it because of the
    # header name, which is what the assertion is about.
    wrong = "the-wrong-secret"  # pragma: allowlist secret — a value that must fail, not a credential
    for headers in ({}, {"X-Runner-Secret": wrong}):
        response = httpx.get(f"{live_runner['base_url']}/v1/jobs", headers=headers, timeout=10.0)
        assert response.status_code == 401
        body = response.text
        assert accepted["job_id"] not in body, "an unauthenticated listing repeated a job id"
        assert "handler_digest" not in body


def test_an_unreadable_record_is_listed_rather_than_dropped(live_runner) -> None:
    """ "No such job" sends an operator looking for the wrong problem."""
    jobs_dir = Path(live_runner["state_dir"]) / "jobs"
    broken = jobs_dir / "99999999-9999-9999-9999-999999999999"
    broken.mkdir(parents=True)
    (broken / "job.json").write_text("{not json at all", encoding="utf-8")

    listing = asyncio.run(_client(live_runner["base_url"]).list_jobs())
    row = next((entry for entry in listing["jobs"] if entry["job_id"] == broken.name), None)
    assert row is not None, "a record on disk that cannot be parsed vanished from the history"
    assert row["state"] == "unreadable"
    assert listing["state_counts"]["unreadable"] == 1


def test_a_summary_stays_a_summary(live_runner) -> None:
    """The ledger and the artifacts belong to the detail route, and only to it.

    The run deliberately pins the contaminated history: the counts under test are the ones
    that stand in for warnings that exist, and since F-207 the unpinned default is a clean
    snapshot that produces none. The count is still asserted by equality with the record —
    what changed is which data the run reads, not what the listing must prove.
    """
    registry = json.loads(
        (Path(__file__).resolve().parents[2] / "execution-kits" / "datasets" / "approved-snapshots.json").read_text(
            encoding="utf-8"
        )
    )
    dirty_ref = next(
        (
            str(entry["dataset_ref"])
            for entry in registry.get("snapshots") or []
            if (entry.get("quality") or {}).get("contaminated")
            and entry.get("dataset_ref") != registry.get("default_snapshot_ref")
        ),
        None,
    )
    assert dirty_ref, "no contaminated snapshot is registered to produce the warnings under test"
    accepted = _submit("report", live_runner["base_url"], profile="extended", dataset_ref=dirty_ref)
    record = _wait_for_terminal(live_runner["base_url"], accepted["job_id"])

    listing = asyncio.run(_client(live_runner["base_url"]).list_jobs())
    row = listing["jobs"][0]
    for heavy in ("progress", "artifacts", "metrics", "warnings", "unavailable", "refusals"):
        assert heavy not in row, f"the listing carries {heavy}; that is the record's job"
    # …and the counts that stand in for them are honest about a job that produced both.
    assert row["artifact_count"] == len(record["artifacts"]) == 1
    assert row["progress_count"] == len(record["progress"]) > 0
    assert row["warning_count"] == len(record["warnings"]) > 0
