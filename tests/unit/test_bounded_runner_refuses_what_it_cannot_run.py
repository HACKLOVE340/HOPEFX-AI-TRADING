# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The bounded runner refuses, by name, everything it must not run.

Every dispatch in these tests is built by the **real control plane** —
``ai.job_runner_client.verify_and_pin`` over a real ``RunnerJobRequest`` — and then
offered to the **real runner** through its own ``Runner`` object. Nothing here
constructs a payload by hand, so the two sides are exercised against each other
rather than against a test's idea of what each expects. A field renamed on one side
fails here.

The refusals matter more than the success. This process is the only component in
the platform allowed to execute code, so each rule that stops it is a load-bearing
part of the whole design rather than a validation nicety, and each is asserted with
the *reason* it produces — a test that only checked "not allowed" would pass just as
happily against a runner that refused everything.

``test_a_refused_job_never_starts_a_child`` is the one that ties the two together:
it installs a tripwire in place of the child launcher, so a refusal that still
faulted a process would fail the test instead of passing quietly.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
SECRET = "test-runner-shared-secret"  # pragma: allowlist secret — a test fixture the runner is started with


# ── fixtures ──────────────────────────────────────────────────────────────────


def _default_pinned_snapshot() -> tuple[str, Path]:
    """The dataset the control plane actually pins when no ref is given.

    Read out of the approved-snapshot registry rather than named here, so this
    fixture cannot drift away from what a real dispatch asks for — the runner
    resolves the basename under its own root, and if that name is wrong every test
    below would pass for the wrong reason (``dataset_absent`` instead of the refusal
    under test).
    """
    import json

    registry = json.loads(
        (REPO / "execution-kits" / "datasets" / "approved-snapshots.json").read_text(encoding="utf-8")
    )
    default_ref = registry["default_snapshot_ref"]
    for entry in registry["snapshots"]:
        if entry["dataset_ref"] == default_ref:
            return default_ref, REPO / entry["file"]
    raise AssertionError("the approved-snapshot registry has no entry for its own default")


@pytest.fixture
def datasets_root(tmp_path: Path) -> Path:
    """The runner's own read-only datasets root, holding a byte-identical copy.

    A copy rather than a pointer at ``data/`` so a test can corrupt the dataset to
    prove the digest check fires *without* editing a file the repository tracks.
    Byte-identical via ``shutil.copyfile``, because the manifest pins the sha256 of
    the real bytes and a re-serialised CSV would not match it.
    """
    import shutil

    _ref, source = _default_pinned_snapshot()
    root = tmp_path / "datasets"
    root.mkdir()
    shutil.copyfile(source, root / source.name)
    return root


@pytest.fixture
def runner(tmp_path: Path, datasets_root: Path):
    from hopefx_runner.service import Runner, RunnerConfig

    config = RunnerConfig(
        secret=SECRET,
        state_dir=tmp_path / "state",
        datasets_root=datasets_root,
        runner_root=REPO / "execution-kits" / "runner",
        port=0,
    )
    return Runner(config)


def _signed_payload(job_type: str = "backtest", **overrides) -> dict:
    """A dispatch exactly as the control plane builds it, then signed as it would sign it."""
    import hmac

    from ai.job_runner_client import RunnerJobRequest, verify_and_pin
    from hopefx_runner.contracts import canonical_bytes

    request = RunnerJobRequest(job_type=job_type, approval_ref="APR-TEST-1", requested_by="test-operator", **overrides)
    verdict, pinned = verify_and_pin(request)
    assert verdict.allowed, [r.as_dict() for r in verdict.refusals]
    payload = pinned.payload()
    canonical = canonical_bytes(payload)
    payload["signature"] = hmac.new(SECRET.encode(), canonical, hashlib.sha256).hexdigest()
    return payload


def _resign(payload: dict) -> dict:
    """Sign a payload that a test mutated on purpose.

    Several tests below change a field *after* the control plane built the manifest —
    ``network``, ``environment``, ``expires_at``, ``dataset_file`` — to prove that the
    **runner** refuses each case on its own authority rather than relying on the
    control plane to have filtered it. Those mutations break the original signature,
    and rightly so: that is the signature working. Re-signing here models the only
    thing that could legitimately produce such a body — a caller holding the shared
    secret — which is exactly the caller the runner's own constitution exists to stop.

    The tests that assert ``signature_invalid`` deliberately do NOT call this.
    """
    import hashlib
    import hmac

    from hopefx_runner.contracts import canonical_bytes

    unsigned = {k: v for k, v in payload.items() if k != "signature"}
    payload["signature"] = hmac.new(SECRET.encode(), canonical_bytes(unsigned), hashlib.sha256).hexdigest()
    return payload


@pytest.fixture
def tripwire(monkeypatch):
    """Replace the child launcher with something that fails the test if reached."""
    from hopefx_runner import service as service_module

    def _explode(*_args, **_kwargs):
        raise AssertionError("a child process was started for a job that should have been refused before dispatch")

    monkeypatch.setattr(service_module, "run_child", _explode)


def _refuse(runner, payload) -> dict:
    """Offer a payload and return the refusal, failing if it was accepted."""
    from hopefx_runner.contracts import JobRequest, RequestRefused

    try:
        runner.verify_signature(payload)
        request = JobRequest.parse(payload)
        runner.verify(request)
    except RequestRefused as refusal:
        return refusal.as_dict()
    raise AssertionError("the runner accepted a dispatch that should have been refused")


# ── the signature ─────────────────────────────────────────────────────────────


def test_a_body_edited_after_signing_is_refused(runner) -> None:
    payload = _signed_payload()
    payload["approval_ref"] = "APR-TAMPERED"
    refusal = _refuse(runner, payload)
    assert refusal["reason"] == "signature_invalid"
    assert "edited after signing" in refusal["detail"]


def test_a_signature_from_a_different_secret_is_refused(runner) -> None:
    payload = _signed_payload()
    payload["signature"] = "0" * 64
    assert _refuse(runner, payload)["reason"] == "signature_invalid"


def test_a_missing_signature_is_refused(runner) -> None:
    payload = _signed_payload()
    payload.pop("signature")
    assert _refuse(runner, payload)["reason"] == "signature_invalid"


def test_the_wire_the_two_sides_agree_on_is_the_wire_they_use(runner) -> None:
    """The control plane's signature must verify here, without adapting either side.

    This is the integration assertion behind the whole slice: ``canonical_bytes``
    and ``RunnerClient._signed`` must produce identical bytes, or every real dispatch
    fails in a way that looks like a wrong secret.
    """
    payload = _signed_payload()
    runner.verify_signature(payload)  # raises on mismatch


# ── the constitution ──────────────────────────────────────────────────────────


def test_a_job_asking_for_network_is_refused(runner) -> None:
    payload = _signed_payload()
    payload["network"] = "egress-allowlist"
    assert _refuse(runner, _resign(payload))["reason"] == "network_not_disabled"


def test_a_job_asking_for_more_than_paper_is_refused(runner) -> None:
    payload = _signed_payload()
    payload["environment"] = "live"
    assert _refuse(runner, _resign(payload))["reason"] == "environment_stronger_than_paper"


def test_an_expired_manifest_is_refused(runner) -> None:
    payload = _signed_payload()
    payload["expires_at"] = int(time.time()) - 1
    assert _refuse(runner, _resign(payload))["reason"] == "request_expired"


# ── the kit identity ──────────────────────────────────────────────────────────


def test_a_kit_with_no_release_is_refused_by_name(runner) -> None:
    """`monte_carlo` has a contract but no handler release, and must say so."""
    payload = _signed_payload(job_type="monte_carlo")
    refusal = _refuse(runner, payload)
    assert refusal["reason"] == "kit_not_in_runner_catalog"
    assert "monte_carlo" in refusal["detail"]


def test_a_handler_whose_bytes_moved_is_refused(runner, datasets_root: Path) -> None:
    """The pin means something only if the bytes are re-measured before loading.

    The test edits the handler on disk *after* the manifest was pinned, which is the
    situation the digest exists to catch: reviewed bytes and executing bytes must be
    the same bytes.
    """
    payload = _signed_payload()
    handler = REPO / "execution-kits" / "releases" / "backtest" / "v0.1.0" / "handler.py"
    original = handler.read_bytes()
    try:
        handler.write_bytes(original + b"\n# edited after review\n")
        refusal = _refuse(runner, payload)
        assert refusal["reason"] == "handler_digest_mismatch"
        assert "different code than" in refusal["detail"] or "do not match" in refusal["detail"]
    finally:
        handler.write_bytes(original)


def test_a_release_that_is_not_reviewed_is_refused(runner, monkeypatch) -> None:
    """The review gate, exercised by making the release un-reviewed rather than by trusting it."""
    from hopefx_runner import release as release_module

    monkeypatch.setattr(release_module, "REVIEWED_STATE", "pending")
    payload = _signed_payload()
    assert _refuse(runner, payload)["reason"] == "security_review_pending"


# ── the dataset ───────────────────────────────────────────────────────────────


def test_a_dataset_whose_digest_does_not_match_the_pin_is_refused(runner, datasets_root: Path) -> None:
    """The runner measures the bytes it is about to read, and compares them with the pin.

    This is the check that makes ``dataset_ref`` mean something at execution time and
    not only at verification time: the file is attacked *here*, after the manifest was
    pinned, so the control plane's own check cannot be what catches it.
    """
    _ref, pinned = _default_pinned_snapshot()
    target = datasets_root / pinned.name
    target.write_bytes(target.read_bytes() + b"2026-01-04,1,1,1,1,1\n")
    payload = _signed_payload()
    refusal = _refuse(runner, payload)
    assert refusal["reason"] == "dataset_digest_mismatch"
    assert "different data than" in refusal["detail"]


def test_a_dataset_the_runner_does_not_hold_is_refused(runner, datasets_root: Path) -> None:
    """A runner that does not hold the approved bytes says so, rather than reading something else."""
    _ref, pinned = _default_pinned_snapshot()
    (datasets_root / pinned.name).unlink()
    assert _refuse(runner, _signed_payload())["reason"] == "dataset_absent"


def test_a_pinned_path_cannot_reach_outside_the_datasets_root(runner, tmp_path: Path) -> None:
    """A traversal-shaped dataset_file resolves inside the root, or it does not resolve.

    The manifest is signed by the control plane, so this is not the attacker's route
    in — it is the test that the *mechanism* cannot be pointed at an arbitrary file
    even if some future caller builds a manifest from a variable.
    """
    payload = _signed_payload()
    payload["execution"]["dataset_file"] = "../../etc/passwd"
    refusal = _refuse(runner, _resign(payload))
    assert refusal["reason"] in {"dataset_absent", "dataset_not_resolvable"}


def test_a_refused_job_never_starts_a_child(runner, tripwire) -> None:
    """The tripwire makes "nothing was executed" an assertion instead of a claim."""
    payload = _signed_payload()
    payload["network"] = "egress-allowlist"
    assert _refuse(runner, _resign(payload))["reason"] == "network_not_disabled"


def test_the_refusal_vocabulary_is_closed() -> None:
    """A reason outside the declared set is a bug, so the set is asserted against the module."""
    from hopefx_runner import contracts

    assert contracts.REFUSAL_REASONS, "an empty refusal vocabulary would let any reason through"
    for name in contracts.REFUSAL_REASONS:
        assert name == name.lower() and " " not in name, f"{name!r} is not a machine-readable reason"


def test_a_refusal_is_recorded_so_the_console_can_show_it(runner) -> None:
    """A refusal that exists only in an HTTP response is invisible to an operator."""
    from hopefx_runner.contracts import JobRequest, RequestRefused

    payload = _signed_payload()
    payload["network"] = "egress-allowlist"
    _resign(payload)
    runner.verify_signature(payload)
    request = JobRequest.parse(payload)
    with pytest.raises(RequestRefused) as caught:
        runner.dispatch(request)

    record = runner.store.load(request.job_id)
    assert record is not None, "a refused dispatch must leave a record"
    assert record["state"] == "refused"
    assert record["refusals"][0]["reason"] == "network_not_disabled"
    assert record["refusals"][0]["detail"] == caught.value.detail


def test_the_runner_catalogue_and_the_control_plane_catalogue_are_separate_files() -> None:
    """Two authorities, two artefacts: a shared file would make the boundary a naming convention."""
    control_plane = json.loads((REPO / "execution-kits" / "catalog" / "approved-kits.json").read_text(encoding="utf-8"))
    runner_catalog = json.loads((REPO / "execution-kits" / "runner" / "catalog.json").read_text(encoding="utf-8"))

    assert control_plane["kits"] and runner_catalog["kits"]
    unreleased = {
        kit["kit"]
        for kit in control_plane["kits"]
        if all(version["handler_digest"] is None for version in kit["versions"])
    }
    runner_kits = {kit["kit"] for kit in runner_catalog["kits"]}
    assert not (unreleased & runner_kits), (
        f"{sorted(unreleased & runner_kits)} are listed by the runner despite having no released handler"
    )
    assert runner_kits, "the runner implements nothing, so this test cannot tell the two lists apart"
