# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The bounded runner's HTTP surface: four routes, and the checks in front of them.

    GET  /v1/catalog              — what this runner implements (secret required)
    GET  /v1/jobs                 — what this runner has actually run (secret required)
    POST /v1/jobs                 — verify, then dispatch (secret + signature)
    GET  /v1/jobs/{job_id}        — the record, including progress
    GET  /v1/jobs/{job_id}/artifacts/{name} — the evidence itself, re-measured before it is served
    POST /v1/jobs/{job_id}/cancel — ask the running child to stop
    GET  /healthz                 — liveness only, no job data, no secret

The route set is exactly what ``ai/job_runner_client.py`` calls and nothing more.
That is a deliberate ceiling rather than an incomplete implementation: this process
can be reached by anything holding the shared secret, so every route added here is
a route added to the attack surface of the one component allowed to execute code.
There is no route that takes a path, a command, an expression or a URL.

## Order of operations on a dispatch, and why it is this order

1. **secret** — constant-time compare. Anything else is a 401 with no body detail.
2. **signature** — HMAC-SHA256 over the canonical JSON of the payload without the
   ``signature`` field, compared with ``hmac.compare_digest``. The secret alone
   authenticates the *caller*; the signature binds the *content*, which is what
   makes a replay or an edited body detectable.
3. **shape** — parse into :class:`JobRequest`; a malformed body is refused by field.
4. **expiry** — the manifest carries ``expires_at``; the control plane sets it 300
   seconds out. Honouring it means a dispatch that sat in a queue overnight does
   not execute against a world that has moved.
5. **the constitution** — ``network`` must be ``disabled`` and ``environment`` must
   be ``paper``. Both are checked here even though the control plane refuses
   anything stronger, because this is the process that would have to live with the
   consequence, and a boundary that trusts the other side of itself is not one.
6. **kit identity** — resolve against *this runner's* catalogue, then the review
   gates, then re-hash the handler bytes.
7. **dataset** — resolve the basename under the runner's own read-only datasets
   root and measure its digest against the pin.
8. **execute** in a child process, with the deadline.

Steps 1-7 all happen before a child exists. A refused job costs one refusal and no
process, which is what makes ``test_a_refused_job_never_starts_a_child`` a
meaningful assertion rather than a description of the code.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from . import release as release_module
from .contracts import (
    MAX_OUTPUT_BYTES,
    MAX_TIMEOUT_SECONDS,
    MAX_REQUEST_BYTES,
    REFUSAL_DATASET_ABSENT,
    REFUSAL_DATASET_DIGEST_MISMATCH,
    REFUSAL_DATASET_UNKNOWN,
    REFUSAL_ENVIRONMENT_NOT_PAPER,
    REFUSAL_EXPIRED,
    REFUSAL_NETWORK_REQUESTED,
    REFUSAL_REQUEST_MALFORMED,
    REFUSAL_SECRET_MISSING,
    REFUSAL_SIGNATURE_INVALID,
    STATE_CANCELLED,
    STATE_FAILED,
    STATE_REFUSED,
    STATE_RUNNING,
    STATE_SUCCEEDED,
    STATE_TIMED_OUT,
    STATE_VERIFIED,
    TERMINAL_STATES,
    Artifact,
    JobRecord,
    JobRequest,
    RequestRefused,
    canonical_bytes,
)
from .release import RunnerCatalog
from .sandbox import run_child
from .store import JobStore


class RunnerConfig:
    """Everything the runner needs that is not a job. Passed in, never discovered."""

    def __init__(
        self,
        *,
        secret: str,
        state_dir: Path,
        datasets_root: Path,
        runner_root: Path,
        host: str = "127.0.0.1",
        port: int = 8770,
        max_concurrent_jobs: int = 2,
        address_space_bytes: int = 2 * 1024**3,
    ) -> None:
        self.secret = secret
        self.state_dir = Path(state_dir)
        self.datasets_root = Path(datasets_root)
        self.runner_root = Path(runner_root)
        self.host = host
        self.port = port
        #: A job here is CPU-bound and its own child process. Admitting more than a
        #: couple at once turns the runner into the bottleneck whose deadline it is
        #: then unable to honour, so the ceiling is explicit rather than emergent.
        self.max_concurrent_jobs = max(1, int(max_concurrent_jobs))
        self.address_space_bytes = int(address_space_bytes)


class Runner:
    """Verification and dispatch, separated from the HTTP layer."""

    def __init__(self, config: RunnerConfig) -> None:
        self.config = config
        self.catalog = RunnerCatalog(config.runner_root)
        self.store = JobStore(config.state_dir)
        self._slots = threading.Semaphore(config.max_concurrent_jobs)
        self._threads: list[threading.Thread] = []

    # ── verification ──────────────────────────────────────────────────────────

    def verify_signature(self, payload: dict[str, Any]) -> None:
        """Refuse a body that was not signed with the shared secret."""
        presented = str(payload.get("signature") or "")
        if not presented:
            raise RequestRefused(REFUSAL_SIGNATURE_INVALID, "the request carries no signature field")
        unsigned = {k: v for k, v in payload.items() if k != "signature"}
        expected = hmac.new(self.config.secret.encode(), canonical_bytes(unsigned), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, presented):
            raise RequestRefused(
                REFUSAL_SIGNATURE_INVALID,
                "the request signature does not match this body. The body was edited after signing, or the "
                "runner and the control plane do not share a secret.",
            )

    def resolve_dataset(self, request: JobRequest) -> dict[str, Any]:
        """Map the pinned dataset identity onto a file this runner will read.

        The manifest names a repository-relative path; the runner reads only the
        **basename** under its own datasets root. So a manifest naming
        ``../../etc/passwd`` resolves to a file inside the root that does not exist,
        and one naming ``data/XAUUSD_40Y.csv`` resolves to its own copy. The digest
        is then measured and compared with the pin — a path that resolved to the
        wrong file fails there as well, which is the check that actually binds.
        """
        execution = request.execution
        dataset_ref = str(execution.get("dataset_ref") or "")
        declared_file = str(execution.get("dataset_file") or "")
        pinned_digest = execution.get("dataset_sha256")

        if not dataset_ref or not declared_file:
            raise RequestRefused(
                REFUSAL_DATASET_UNKNOWN,
                "the manifest does not pin both dataset_ref and dataset_file, so the runner cannot say which "
                "approved snapshot this job reads",
            )

        candidate = (self.config.datasets_root / Path(declared_file).name).resolve()
        root = self.config.datasets_root.resolve()
        if root not in candidate.parents and candidate != root:
            raise RequestRefused(
                REFUSAL_DATASET_UNKNOWN,
                f"the pinned dataset path resolves outside the runner's read-only root: {declared_file!r}",
            )
        if not candidate.is_file():
            raise RequestRefused(
                REFUSAL_DATASET_ABSENT,
                f"{dataset_ref} names {declared_file!r}, which is not present under the runner's datasets root "
                f"({root}). The runner reads only approved snapshots it holds itself.",
            )

        measured = release_module.sha256_file(candidate)
        if not pinned_digest or measured != pinned_digest:
            raise RequestRefused(
                REFUSAL_DATASET_DIGEST_MISMATCH,
                f"the dataset digest does not match the pinned snapshot: pinned {str(pinned_digest)[:16]}…, "
                f"measured {measured[:16]}… in {candidate.name}. The job would have read different data than "
                "the manifest describes.",
            )

        return {
            "ref": dataset_ref,
            "file": declared_file,
            "path": str(candidate),
            "rows": execution.get("dataset_rows"),
            "sha256": pinned_digest,
            "measured_sha256": measured,
        }

    def verify(self, request: JobRequest) -> tuple[release_module.HandlerRelease, dict[str, Any]]:
        """Everything that must hold before a child process exists."""
        now = int(time.time())
        if request.expires_at < now:
            raise RequestRefused(
                REFUSAL_EXPIRED,
                f"this dispatch expired {now - request.expires_at} seconds ago; a manifest carries a deadline so "
                "a queued job does not execute against a world that moved",
            )
        if request.network != "disabled":
            raise RequestRefused(
                REFUSAL_NETWORK_REQUESTED,
                f"network={request.network!r}. This runner has no network policy other than 'disabled'; a handler "
                "that needs a socket is not a handler this gateway can host.",
            )
        if request.environment != "paper":
            raise RequestRefused(
                REFUSAL_ENVIRONMENT_NOT_PAPER,
                f"environment={request.environment!r}. Paper is the ceiling here; a job asking for more is asking "
                "the bounded runner to become a live trading system.",
            )

        kit = request.execution.get("kit")
        version = request.execution.get("kit_version")
        release = self.catalog.resolve(kit, version)
        self.catalog.assert_runnable(release)
        release.verify_bytes()

        # The manifest pinned the contract digest, not the handler digest; both are
        # in the manifest and the handler one is what this process is about to
        # execute, so it is compared explicitly rather than assumed equal.
        pinned = request.execution.get("handler_digest")
        if pinned and pinned != release.recorded_digest:
            raise RequestRefused(
                release_module.REFUSAL_HANDLER_DIGEST_MISMATCH,
                f"the manifest pinned handler digest {str(pinned)[:16]}… but this runner's reviewed release is "
                f"{release.recorded_digest[:16]}…. The job would have run code the control plane did not approve.",
            )

        dataset = self.resolve_dataset(request)
        return release, dataset

    # ── dispatch ──────────────────────────────────────────────────────────────

    def refuse(
        self, request: JobRequest | None, refusals: list[dict[str, str]], job_id: str | None = None
    ) -> dict[str, Any]:
        """Record a refusal so it is visible to the console, not only to the caller.

        A refusal that exists only in an HTTP response is invisible to the operator
        who was not watching, which is the same failure mode as an alert that only
        pages when someone is already looking.
        """
        identifier = job_id or (request.job_id if request else None) or f"refused-{int(time.time())}"
        record = JobRecord(
            job_id=identifier,
            job_type=(request.job_type if request else "unknown"),
            requested_by=(request.requested_by if request else "unknown"),
            approval_ref=(request.approval_ref if request else "unknown"),
            state=STATE_REFUSED,
            created_at=int(time.time()),
            expires_at=int(request.expires_at) if request else int(time.time()),
            refusals=refusals,
            finished_at=time.time(),
        )
        # An id the store will not accept cannot be recorded as a job. The refusal
        # is still returned; it just has no record to attach to.
        with contextlib.suppress(RequestRefused):
            self.store.create(record)
        return record.to_dict()

    def dispatch(self, request: JobRequest) -> dict[str, Any]:
        """Verify, record, and start the child. Returns immediately with the record."""
        try:
            release, dataset = self.verify(request)
        except RequestRefused as refusal:
            self.refuse(request, [refusal.as_dict()])
            raise

        record = JobRecord(
            job_id=request.job_id,
            job_type=request.job_type,
            requested_by=request.requested_by,
            approval_ref=request.approval_ref,
            state=STATE_VERIFIED,
            created_at=request.created_at,
            expires_at=request.expires_at,
            kit=release.kit,
            kit_version=release.version,
            handler_digest=release.recorded_digest,
            dataset_ref=dataset["ref"],
            dataset_sha256=dataset["measured_sha256"],
        )
        self.store.create(record)
        self.store.append_progress(
            record,
            {
                "stage": "verified",
                "message": (
                    f"kit {release.kit} {release.version} verified (handler {release.recorded_digest[:12]}…, "
                    f"security_review={release.security_review}); dataset {dataset['ref']} digest measured"
                ),
            },
        )

        thread = threading.Thread(target=self._run, args=(record, request, release, dataset), daemon=True)
        thread.start()
        self._threads.append(thread)
        return record.to_dict()

    def _run(self, record: JobRecord, request: JobRequest, release: Any, dataset: dict[str, Any]) -> None:
        with self._slots:
            if self.store.load(record.job_id) is None:  # pragma: no cover - defensive
                return
            timeout_seconds = min(int(request.resources.get("timeout_seconds") or 60), MAX_TIMEOUT_SECONDS)
            max_artifact_bytes = int(request.resources.get("max_artifact_bytes") or 16_000_000)
            max_output_bytes = min(int(request.resources.get("max_output_bytes") or MAX_OUTPUT_BYTES), MAX_OUTPUT_BYTES)

            record.state = STATE_RUNNING
            record.started_at = time.time()
            self.store.clear_work_dir(record.job_id)
            self.store.save(record)

            work = self.store.work_dir(record.job_id)
            cancel_flag = work / "cancel.requested"
            job_path = work / "job.json"
            job_path.write_text(
                json.dumps(
                    {
                        "job_id": record.job_id,
                        "parameters": request.parameters,
                        "dataset": dataset,
                        "manifest_digest": hashlib.sha256(canonical_bytes(request.execution)).hexdigest(),
                        # The context mirrors the dispatch payload's own shape, with the
                        # kit identity *nested* under "execution" exactly as the client
                        # sends it. The first version spread `request.execution` into the
                        # top level, so a handler reading `manifest["execution"]` — the
                        # shape the payload had taught it to expect — found nothing and
                        # reported the pinned dataset digest as absent, which read as a
                        # digest disagreement. The end-to-end test caught it by
                        # asserting the artifact's own claim about its inputs; a handler
                        # unit test could not have, because the shape is built here.
                        "context": {
                            "job_id": record.job_id,
                            "job_type": request.job_type,
                            "requested_by": request.requested_by,
                            "approval_ref": request.approval_ref,
                            "created_at": request.created_at,
                            "environment": request.environment,
                            "network": request.network,
                            "parameters": request.parameters,
                            "resources": request.resources,
                            "execution": request.execution,
                        },
                        "release_dir": str(Path(release.handler_path).parent),
                        "handler_digest": release.recorded_digest,
                        "timeout_seconds": timeout_seconds,
                        "max_artifact_bytes": max_artifact_bytes,
                        "address_space_bytes": self.config.address_space_bytes,
                    },
                    indent=2,
                    default=str,
                ),
                encoding="utf-8",
            )

            outcome = run_child(
                child_entry=Path(__file__).resolve().parent / "child.py",
                runner_root=self.config.runner_root,
                job_path=job_path,
                timeout_seconds=timeout_seconds,
                max_output_bytes=max_output_bytes,
                cancel_flag=cancel_flag,
            )

            for event in outcome.events:
                self.store.append_progress(record, event)
            record.progress = record.progress[-2000:]

            if outcome.timed_out:
                record.state = STATE_TIMED_OUT
                record.error = (
                    f"the handler exceeded its {timeout_seconds}-second deadline and was killed. The child's "
                    "stdout up to the kill is recorded above; nothing it was writing is treated as a result."
                )
            elif outcome.cancelled:
                record.state = STATE_CANCELLED
                record.error = "cancellation was requested and the child was stopped"
            elif outcome.truncated:
                record.state = STATE_FAILED
                record.error = f"the child exceeded the {max_output_bytes}-byte output ceiling and was killed"
            elif outcome.result is None:
                record.state = STATE_FAILED
                record.error = (
                    f"the child produced no result (exit code {outcome.exit_code}). "
                    f"{outcome.stderr_tail.strip()[-600:] or 'It wrote nothing to stderr either.'}"
                )
            else:
                self._apply_result(record, outcome.result)

            record.finished_at = time.time()
            self.store.append_progress(
                record,
                {
                    "stage": outcome.result.get("status", "finished") if outcome.result else record.state,
                    "message": f"job {record.state} after {outcome.duration_s:.2f}s",
                    "duration_s": round(outcome.duration_s, 3),
                    "exit_code": outcome.exit_code,
                },
            )

    def _apply_result(self, record: JobRecord, result: dict[str, Any]) -> None:
        """Move staged artifacts into the store, re-measuring everything.

        The child reported a digest for each artifact. The parent hashes the file
        again rather than recording the child's number: the child's digest was
        computed by the process the handler ran in, and a measurement taken by the
        thing being measured is not a measurement.
        """
        status = str(result.get("status") or "succeeded")
        record.summary = result.get("summary")
        record.metrics = dict(result.get("metrics") or {})
        record.warnings = list(result.get("warnings") or [])
        record.unavailable = list(result.get("unavailable") or [])
        record.refusals = list(result.get("refusals") or [])
        record.error = result.get("error")

        for declared in result.get("artifacts") or []:
            staged = Path(str(declared.get("staged_path") or ""))
            if not staged.is_file():
                record.warnings.append(f"artifact {declared.get('name')!r} was declared but is not on disk; dropped")
                continue
            payload = staged.read_bytes()
            measured = hashlib.sha256(payload).hexdigest()
            if measured != declared.get("sha256"):
                # The bytes changed between the child hashing them and the parent
                # reading them. There is no benign explanation for that.
                record.warnings.append(
                    f"artifact {declared.get('name')!r} digest disagreed between child and parent "
                    f"({str(declared.get('sha256'))[:12]}… vs {measured[:12]}…); the artifact was withheld"
                )
                continue
            try:
                path, size, digest = self.store.write_artifact(record.job_id, str(declared["name"]), payload)
            except RequestRefused as refusal:
                record.warnings.append(f"artifact {declared.get('name')!r} was refused: {refusal.detail}")
                continue
            record.artifacts.append(
                Artifact(
                    name=path.name,
                    kind=str(declared.get("kind") or "document"),
                    sha256=digest,
                    bytes=size,
                    media_type=str(declared.get("media_type") or "application/json"),
                    path=str(path),
                )
            )

        if status == "refused":
            record.state = STATE_REFUSED
        elif result.get("error"):
            record.state = STATE_FAILED
        else:
            record.state = STATE_SUCCEEDED

    def cancel(self, job_id: str) -> dict[str, Any] | None:
        record = self.store.load(job_id)
        if record is None:
            return None
        if record.get("state") in TERMINAL_STATES:
            return {**record, "cancel": {"accepted": False, "reason": f"the job is already {record['state']}"}}
        flag = self.store.work_dir(job_id) / "cancel.requested"
        flag.parent.mkdir(parents=True, exist_ok=True)
        flag.write_text(str(time.time()), encoding="utf-8")
        return {**record, "cancel": {"accepted": True, "reason": "the running child will be stopped at its next step"}}


class _Handler(BaseHTTPRequestHandler):
    server_version = "hopefx-bounded-runner/1"
    protocol_version = "HTTP/1.1"

    runner: Runner

    def log_message(self, fmt: str, *args: Any) -> None:  # pragma: no cover - noise control
        if self.path.split("?")[0] != "/healthz":
            super().log_message(fmt, *args)

    # ── plumbing ──────────────────────────────────────────────────────────────

    def _send(self, code: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if self.close_connection:
            # A refusal that did not read the request body must close, or the unread
            # bytes are parsed as the *next* request on this keep-alive connection.
            # The live test caught exactly that: a 401 left the JSON body in flight
            # and the server answered a 400 for a request nobody sent.
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, code: int, body: bytes, *, media_type: str, headers: dict[str, str] | None = None) -> None:
        """A body that is not JSON, sent with the same keep-alive rule as `_send`.

        Artifacts are the one response the runner does not parse, so they do not go
        through `_send` — but the connection handling is the same decision and is
        written the same way rather than assumed to be inherited.
        """

        self.send_response(code)
        self.send_header("Content-Type", media_type)
        self.send_header("Content-Length", str(len(body)))
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _authenticate(self) -> bool:
        presented = self.headers.get("X-Runner-Secret") or ""
        expected = self.runner.config.secret
        # Every refusal below leaves the request body unread, so the connection is
        # closed with the response rather than reused. Draining would work too, and
        # this is the cheaper half of the same guarantee.
        self.close_connection = True
        if not expected:
            # Refuse to run wide open. An unset secret is not "no authentication
            # required", it is "this gateway cannot verify anyone".
            self._send(
                503,
                {
                    "detail": {
                        "reason": REFUSAL_SECRET_MISSING,
                        "message": "the runner was started without a shared secret; it will not serve",
                    }
                },
            )
            return False
        if not hmac.compare_digest(presented, expected):
            self._send(
                401, {"detail": {"reason": REFUSAL_SIGNATURE_INVALID, "message": "X-Runner-Secret missing or wrong"}}
            )
            return False
        return True

    # ── routes ────────────────────────────────────────────────────────────────

    def do_GET(self) -> None:
        path = self.path.split("?")[0].rstrip("/") or "/"

        if path == "/healthz":
            self._send(200, {"status": "ok", "runner": "bounded", "jobs": self.runner.store.metrics()})
            return

        if not self._authenticate():
            return

        if path == "/v1/catalog":
            self._send(200, {**self.runner.catalog.surface(), "store": self.runner.store.metrics()})
            return

        if path == "/v1/jobs":
            # The runner's own history — the only component that can say what has
            # actually executed here. Bounded twice: ``?limit=`` caps the rows, and
            # the store's scan bound caps the work, reporting ``scan_truncated``
            # when the store is larger than either.
            query = urllib.parse.parse_qs(self.path.split("?", 1)[1] if "?" in self.path else "")
            raw_limit = (query.get("limit") or [None])[0]
            if raw_limit is None:
                listing = self.runner.store.list_records()
            else:
                try:
                    listing = self.runner.store.list_records(limit=int(raw_limit))
                except (TypeError, ValueError):
                    self._send(
                        400,
                        {
                            "detail": {
                                "reason": "limit_not_an_integer",
                                "message": f"limit={raw_limit!r} is not an integer; omit it for the default",
                            }
                        },
                    )
                    return
            self._send(200, listing)
            return

        if path.startswith("/v1/jobs/") and "/artifacts/" in path:
            # The evidence itself. The console's verify step fetches these bytes and
            # hashes them, so verification is a thing an operator does rather than a
            # digest they are asked to trust; the store re-measures before serving,
            # so a file altered after the fact is refused instead of handed over
            # under the recorded digest.
            job_id, _, name = path[len("/v1/jobs/") :].partition("/artifacts/")
            try:
                content, entry = self.runner.store.read_artifact(job_id, name)
            except RequestRefused as exc:
                self._send(409, {"detail": exc.as_dict()})
                return
            self._send_bytes(
                200,
                content,
                media_type=str(entry.get("media_type") or "application/octet-stream"),
                headers={
                    # The digest rides with the bytes, so a client comparing them is
                    # comparing two values the runner produced, not one it produced
                    # and one it was told.
                    "X-Artifact-Sha256": str(entry.get("sha256") or ""),
                    "X-Artifact-Kind": str(entry.get("kind") or ""),
                    "Content-Disposition": f'attachment; filename="{name}"',
                },
            )
            return

        if path.startswith("/v1/jobs/"):
            job_id = path[len("/v1/jobs/") :]
            record = self.runner.store.load(job_id)
            if record is None:
                self._send(
                    404, {"detail": {"reason": "job_not_found", "message": f"no job {job_id!r} in this runner's store"}}
                )
                return
            self._send(200, record)
            return

        self._send(404, {"detail": {"reason": "no_such_route", "message": f"{path} is not a route this runner serves"}})

    def do_POST(self) -> None:
        path = self.path.split("?")[0].rstrip("/") or "/"
        if not self._authenticate():
            return

        # Cancellation carries no body: the job id is the whole request, and the
        # client's own `cancel()` posts with no payload. Requiring a body here would
        # make the one route an operator reaches for in an emergency the one route
        # that refuses them — which is what the first version of this did, answering
        # 413 to every cancel until the end-to-end test caught it.
        if path.startswith("/v1/jobs/") and path.endswith("/cancel"):
            job_id = path[len("/v1/jobs/") : -len("/cancel")]
            result = self.runner.cancel(job_id)
            if result is None:
                self._send(
                    404, {"detail": {"reason": "job_not_found", "message": f"no job {job_id!r} in this runner's store"}}
                )
                return
            self._send(200, result)
            return

        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_REQUEST_BYTES:
            self._send(
                413,
                {"detail": {"reason": REFUSAL_REQUEST_MALFORMED, "message": f"body length {length} is not acceptable"}},
            )
            return
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode())
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._send(400, {"detail": {"reason": REFUSAL_REQUEST_MALFORMED, "message": f"body is not JSON: {exc}"}})
            return
        if not isinstance(payload, dict):
            self._send(400, {"detail": {"reason": REFUSAL_REQUEST_MALFORMED, "message": "body is not a JSON object"}})
            return

        if path == "/v1/jobs":
            self._post_jobs(payload)
            return

        self._send(404, {"detail": {"reason": "no_such_route", "message": f"{path} is not a route this runner serves"}})

    def _post_jobs(self, payload: dict[str, Any]) -> None:
        job_id: str | None = None
        try:
            job_id = str(payload.get("job_id") or "") or None
        except Exception:  # pragma: no cover - defensive
            job_id = None

        try:
            self.runner.verify_signature(payload)
            request = JobRequest.parse(payload)
            record = self.runner.dispatch(request)
        except RequestRefused as refusal:
            refusal_id = payload.get("job_id")
            self.runner.refuse(None, [refusal.as_dict()], job_id=str(refusal_id) if refusal_id else None)
            # 409 for an identity conflict, 400 for a malformed body: the control
            # plane's own surface distinguishes these, and collapsing them here
            # would make a tampered pin look like a typo.
            code = 400 if refusal.reason == REFUSAL_REQUEST_MALFORMED else 409
            self._send(
                code,
                {
                    "detail": {
                        "message": "this dispatch was refused by the bounded runner; nothing ran",
                        "refusals": [refusal.as_dict()],
                        "job_id": job_id,
                    }
                },
            )
            return
        except Exception as exc:  # pragma: no cover - anything the runner did not anticipate
            self._send(500, {"detail": {"reason": "runner_error", "message": f"{type(exc).__name__}: {exc}"}})
            return

        self._send(202, record)


def build_server(config: RunnerConfig) -> ThreadingHTTPServer:
    runner = Runner(config)
    handler = type("_BoundHandler", (_Handler,), {"runner": runner})
    server = ThreadingHTTPServer((config.host, config.port), handler)
    server.daemon_threads = True
    return server


def serve(config: RunnerConfig) -> None:  # pragma: no cover - exercised by the live demo
    """Start serving, and print one line of startup fact rather than a banner.

    The line names the port the socket actually bound and the kits that are really
    runnable, and it is printed after the catalogue has been loaded — so a runner
    that started with an unreadable catalogue has already refused to start instead
    of announcing itself and then failing every dispatch.
    """
    server = build_server(config)
    runner: Runner = server.RequestHandlerClass.runner  # type: ignore[attr-defined]
    host, port = server.server_address[:2]
    surface = runner.catalog.surface()
    print(
        json.dumps(
            {
                "runner": "hopefx-bounded-runner",
                "listening": f"http://{host}:{port}",
                "state_dir": str(config.state_dir),
                "datasets_root": str(config.datasets_root),
                "max_concurrent_jobs": config.max_concurrent_jobs,
                "kits_runnable": {
                    entry["kit"]: entry["runnable_versions"] for entry in surface["kits"] if entry["runnable_versions"]
                },
                "kits_present_but_not_runnable": [
                    entry["kit"] for entry in surface["kits"] if not entry["runnable_versions"]
                ],
            }
        ),
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:  # pragma: no cover — an operator's Ctrl-C, not a failure
        print("runner: interrupted; shutting down", flush=True)
    finally:
        server.server_close()
