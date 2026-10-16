# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The child process: install the guards, load the reviewed handler, call ``run``.

Run as ``python child.py <job.json>``, always by ``sandbox.run_child``, never by a
handler. Its stdout is a control channel and the handler cannot write to it — the
handler's ``ctx.log`` goes through here — so a handler that prints cannot corrupt
the protocol that reports whether it succeeded.

Every message the parent reads is a single line of JSON. The first is
``guards``, which states which controls were actually installed and which resource
limits were actually applied; the last is ``result`` or ``error``. Nothing else is
emitted, and anything else appearing on stdout is reported by the parent as an
unstructured line rather than silently dropped.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

# The child is started as a script, so its package is not on the path. Adding it
# explicitly is what lets this module use the same absolute imports as the rest of
# the runner without the parent having to install anything.
_HERE = Path(__file__).resolve().parent
if str(_HERE.parent) not in sys.path:
    sys.path.insert(0, str(_HERE.parent))

from hopefx_runner.contracts import MAX_PROGRESS_EVENTS
from hopefx_runner import release as release_module
from hopefx_runner import sandbox


_CHILD_ARGV_LENGTH = 2


def _emit(message: dict) -> None:
    """Write one protocol line and flush it, so a killed child still reported."""
    sys.stdout.write(json.dumps(message, default=str) + "\n")
    sys.stdout.flush()


class _Context:
    """The handler's whole world: its parameters, its dataset, and a way to speak."""

    def __init__(self, job: dict, dataset: dict, deadline: float) -> None:
        self.parameters = dict(job.get("parameters") or {})
        self.manifest = dict(job.get("context") or {})
        self._deadline = deadline
        self._dataset = dataset
        self._event_count = 0

    # ── inputs ────────────────────────────────────────────────────────────────

    @property
    def dataset(self):
        return _DatasetView(self._dataset)

    # ── the progress channel ──────────────────────────────────────────────────

    def emit(self, stage: str, message: str = "", **fields) -> None:
        """Report one step. Stages are free-form; there is no percentage, by design."""
        if self._event_count >= MAX_PROGRESS_EVENTS:
            return
        self._event_count += 1
        _emit(
            {
                "type": "progress",
                "stage": str(stage)[:64],
                "message": str(message)[:500],
                **{k: v for k, v in fields.items() if isinstance(v, (str, int, float, bool, type(None)))},
            }
        )

    def log(self, message: str) -> None:
        self.emit("log", message)

    # ── bounds the handler may interrogate ────────────────────────────────────

    def remaining_seconds(self) -> float:
        import time

        return max(0.0, self._deadline - time.monotonic())


class _DatasetView:
    """A read-only view of the pinned dataset. No writer, no other path."""

    def __init__(self, data: dict) -> None:
        self._data = data

    @property
    def path(self) -> str:
        return str(self._data["path"])

    @property
    def ref(self) -> str:
        return str(self._data.get("ref") or "")

    @property
    def file(self) -> str:
        return str(self._data.get("file") or "")

    @property
    def sha256(self) -> str:
        return str(self._data.get("measured_sha256") or "")

    @property
    def rows(self):
        return self._data.get("rows")


def main(argv: list[str]) -> int:
    import time

    if len(argv) != _CHILD_ARGV_LENGTH:
        _emit({"type": "error", "error": "child.py takes exactly one argument: the job json path"})
        return 2

    job_path = Path(argv[1])
    job = json.loads(job_path.read_text(encoding="utf-8"))
    timeout_seconds = int(job.get("timeout_seconds") or 60)

    installed = sandbox.install_guards()
    limits = sandbox.apply_resource_limits(
        cpu_seconds=timeout_seconds,
        address_space_bytes=int(job.get("address_space_bytes") or 2 * 1024**3),
        file_size_bytes=int(job.get("max_artifact_bytes") or 16_000_000),
    )
    _emit({"type": "guards", "installed": installed, "limits": limits})

    deadline = time.monotonic() + timeout_seconds

    # ── the release identity, re-checked inside the child ─────────────────────
    release_dir = Path(job["release_dir"])
    record_path = release_dir / "release.json"
    if not record_path.is_file():
        _emit({"type": "error", "error": f"release record {record_path} is missing in the child"})
        return 3
    record = json.loads(record_path.read_text(encoding="utf-8"))
    handler_path = release_dir / str(record.get("handler") or "handler.py")
    if not handler_path.is_file():
        _emit({"type": "error", "error": f"handler bytes {handler_path} are missing in the child"})
        return 3

    expected_digest = str(job.get("handler_digest") or "")
    measured = release_module.sha256_file(handler_path)
    if not expected_digest or measured != expected_digest:
        # Re-measured here as well as in the parent. The parent's check decides
        # whether the job is dispatched; this one decides what the process that is
        # actually about to execute the bytes has in front of it.
        _emit(
            {
                "type": "error",
                "error": (
                    "handler digest changed between dispatch and execution: "
                    f"pinned {expected_digest[:16]}…, measured in child {measured[:16]}…"
                ),
            }
        )
        return 3

    release = release_module.HandlerRelease(
        kit=str(record.get("kit")),
        version=str(record.get("version")),
        handler_path=handler_path,
        recorded_digest=measured,
        security_review="reviewed",
        review_ref=record.get("review_ref"),
        test_evidence=list(record.get("test_evidence") or []),
        dependencies=list(record.get("dependencies") or []),
        source_revision=record.get("source_revision"),
        released_at=record.get("released_at"),
        revoked=False,
        revocation_reason=None,
        limits=dict(record.get("limits") or {}),
    )
    module = release_module.load_handler(release)

    ctx = _Context(job, dict(job.get("dataset") or {}), deadline)
    ctx.emit("loaded", f"{release.kit} {release.version}, handler api {module.HANDLER_API}, digest verified in child")

    try:
        result = module.run(ctx)
    except Exception as exc:  # the handler's failure, reported as its failure
        import traceback

        _emit(
            {
                "type": "error",
                "error": f"the handler raised {type(exc).__name__}: {exc}"[:1000],
                "traceback_tail": "".join(traceback.format_exc().splitlines(keepends=True)[-6:])[:2000],
            }
        )
        return 4

    if not isinstance(result, dict):
        _emit({"type": "error", "error": f"the handler returned {type(result).__name__}, not a result object"})
        return 4

    # ── artifacts are staged here, hashed here, and re-hashed by the parent ───
    staged_dir = job_path.parent / "artifacts"
    staged_dir.mkdir(exist_ok=True)
    declared = []
    total = 0
    max_artifact_bytes = int(job.get("max_artifact_bytes") or 16_000_000)
    for artifact in result.get("artifacts") or []:
        if not isinstance(artifact, dict):
            continue
        name = str(artifact.get("name") or "")
        content = artifact.get("content")
        if not name or content is None:
            continue
        payload = content.encode("utf-8") if isinstance(content, str) else bytes(content)
        total += len(payload)
        if total > max_artifact_bytes:
            _emit({"type": "error", "error": f"artifacts exceed the {max_artifact_bytes}-byte job ceiling"})
            return 5
        path = staged_dir / name
        try:
            resolved = path.resolve()
            if staged_dir.resolve() not in resolved.parents:
                _emit({"type": "error", "error": f"artifact {name!r} resolves outside the staging directory"})
                return 5
            path.write_bytes(payload)
        except OSError as exc:
            _emit({"type": "error", "error": f"artifact {name!r} could not be staged: {exc}"})
            return 5
        declared.append(
            {
                "name": name,
                "kind": str(artifact.get("kind") or "document"),
                "media_type": str(artifact.get("media_type") or "application/octet-stream"),
                "sha256": hashlib.sha256(payload).hexdigest(),
                "bytes": len(payload),
                "staged_path": str(path),
            }
        )

    _emit(
        {
            "type": "result",
            "status": str(result.get("status") or "succeeded"),
            "summary": str(result.get("summary") or "")[:2000],
            "metrics": dict(result.get("metrics") or {}),
            "warnings": list(result.get("warnings") or []),
            "unavailable": list(result.get("unavailable") or []),
            "refusals": list(result.get("refusals") or []),
            "artifacts": declared,
            "guards": installed,
            "limits": limits,
            "event_count": ctx._event_count,
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
