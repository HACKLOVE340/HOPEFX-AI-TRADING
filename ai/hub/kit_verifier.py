# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Verify a job manifest against the approved-kit catalogue before it is dispatched.

The blueprint's §11.3 makes a job's identity an immutable tuple rather than a
free-form request::

    {job_type, execution_kit, execution_kit_sha256, strategy_ref, dataset_ref,
     environment, network, approval_ref, expires_at}

and names nine classes of refusal. Before this module existed, a job manifest
carried none of it: `dataset_ref` was the literal string
``"approved_local_snapshot"`` — a placeholder that matches no file on disk, so
nothing could check it — and there was no kit field at all. The Jobs console
printed ``kit:unstated`` because the platform genuinely did not know which code
would run.

## What this module is allowed to be

This is CONTROL-PLANE code. It reads two generated data files and does
arithmetic on hashes. It opens no socket, imports no HTTP client, and never names
the runner's endpoint variable — that one endpoint may be named only by
``ai/job_runner_client.py``, a rule the test suite enforces by grepping the
application source for it. The verifier decides whether a job may be
*dispatched*; the runner decides, from its own catalog, whether an approved job
may *run*.

## The nine refusals, one by one

The blueprint's names map onto this module's refusal reasons as follows. The
list is closed: a reason that is not here is a bug, and
`REFUSAL_REASONS` is asserted against the tests.

======================  ==========================================================
 blueprint               refusal reason(s)
======================  ==========================================================
 absent kit              ``execution_kit_absent``, ``execution_kit_unknown``
 version not allowed     ``execution_kit_version_not_allowed``
 checksum mismatch       ``execution_kit_sha256_mismatch``, ``dataset_sha256_mismatch``,
                         ``execution_kit_sha256_missing``
 revoked kit             ``execution_kit_revoked``
 type mismatch           ``job_type_kit_mismatch``
 stronger network        ``network_not_permitted``, ``environment_not_permitted``
 unapproved inputs       ``dataset_ref_unknown``, ``dataset_registry_unavailable``,
                         ``parameter_not_permitted``
 approval scope miss     ``approval_ref_missing``
 catalogue unreadable    ``catalogue_unavailable``
======================  ==========================================================

## Why some things are reported UNVERIFIED instead of allowed

A verifier that can only say "yes" and "no" has to lie about the middle. Three
things in a kit's identity genuinely cannot be checked today, because the
separate ``execution-kits`` repository and its release pipeline do not exist yet:

* the reviewed **handler digest** (there are no handler bytes in this tree),
* the **security review** state (nothing has been reviewed),
* the **dependency lock** and **source revision** of the runner release.

They are reported as named ``unverified`` items, never as passing, and a verdict
with an unverified handler is ``allowed`` (the control plane may propose and pin
it) but **not** ``runnable`` (the runner will refuse an unreviewed handler, which
is the correct outcome today). The console renders both. Filling those fields
with plausible-looking values would turn this module into the hand-typed-``True``
registry that F176 in this repository is the cautionary tale about.

## Determinism

Everything here is deterministic given ``now``; `verify_kit_request` takes it as
a parameter so a test can assert the exact manifest, including ``expires_at``.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Mapping

REPO_ROOT: Final = Path(__file__).resolve().parents[2]

#: Written by `scripts/build_kit_catalog.py` from `execution-kits/kits/*/contract.json`.
CATALOG_PATH: Final = REPO_ROOT / "execution-kits" / "catalog" / "approved-kits.json"
#: Written by `scripts/build_approved_snapshots.py` by HASHING the real CSV bytes.
SNAPSHOT_PATH: Final = REPO_ROOT / "execution-kits" / "datasets" / "approved-snapshots.json"

#: The job-lifecycle window the runner enforces. The manifest carries its own
#: expiry so a slow dispatch cannot become a job that outlives its approval.
JOB_EXPIRY_SECONDS: Final = 300

#: Everything executes in paper. `live` is not a value this module can return:
#: §11.6 keeps live trading behind the safety kernel, the live gate and
#: reconciliation, none of which a job manifest can satisfy.
ENVIRONMENT_CEILING: Final = ("sandbox", "paper")
NETWORK_CEILING: Final = ("disabled",)

#: The legacy literal in `RunnerJobRequest.dataset_ref`. It never named a file;
#: it means "the control plane selects an approved snapshot", so this module
#: RESOLVES it to a concrete registry entry and pins that entry's measured
#: digest. The alias survives so an existing caller is not broken by a rename,
#: and the manifest records which of the two ways it was chosen.
DEFAULT_DATASET_ALIAS: Final = "approved_local_snapshot"

#: Verdict flags that stop a job being RUNNABLE, while still allowing dispatch.
HANDLER_BLOCKERS: Final[frozenset[str]] = frozenset({"handler_release_absent", "security_review_pending"})

REFUSAL_REASONS: Final[tuple[str, ...]] = (
    "catalogue_unavailable",
    "execution_kit_absent",
    "execution_kit_unknown",
    "execution_kit_version_not_allowed",
    "execution_kit_revoked",
    "execution_kit_sha256_missing",
    "execution_kit_sha256_mismatch",
    "job_type_kit_mismatch",
    "parameter_not_permitted",
    "dataset_registry_unavailable",
    "dataset_ref_unknown",
    "dataset_sha256_mismatch",
    "network_not_permitted",
    "environment_not_permitted",
    "approval_ref_missing",
)


# ── the verdict ───────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Refusal:
    """A named, explainable reason a manifest was not allowed."""

    reason: str
    detail: str

    def as_dict(self) -> dict[str, str]:
        return {"reason": self.reason, "detail": self.detail}


@dataclass(frozen=True)
class Unverified:
    """Something the verdict could not check, reported rather than assumed.

    `item` is a stable key so a caller can branch on it; `detail` says who owns
    the check and why it cannot be made here.
    """

    item: str
    detail: str

    def as_dict(self) -> dict[str, str]:
        return {"item": self.item, "detail": self.detail}


@dataclass(frozen=True)
class KitVerdict:
    """The result of verifying one job manifest.

    `allowed` answers "may the control plane dispatch this?" — the runnable
    question belongs to the runner, which is why `runnable` is a separate field
    rather than being folded into `allowed`.
    """

    allowed: bool
    refusals: tuple[Refusal, ...] = ()
    unverified: tuple[Unverified, ...] = ()
    manifest: Mapping[str, Any] = None  # type: ignore[assignment]

    @property
    def runnable(self) -> bool:
        """Allowed AND every runner-side release check is verified."""
        return self.allowed and not any(u.item in HANDLER_BLOCKERS for u in self.unverified)

    @property
    def runnable_detail(self) -> str:
        if not self.allowed:
            return "Refused by the control plane; the reason is in `refusals`."
        blockers = [u for u in self.unverified if u.item in HANDLER_BLOCKERS]
        if blockers:
            return (
                "Allowed to dispatch, but the bounded runner will refuse it: "
                + "; ".join(u.item for u in blockers)
                + ". The approved-kit release pipeline is staged, not built."
            )
        return "Allowed to dispatch and release-verified."

    def as_dict(self) -> dict[str, Any]:
        manifest = dict(self.manifest or {})
        return {
            "allowed": self.allowed,
            "runnable": self.runnable,
            "runnable_detail": self.runnable_detail,
            "manifest": manifest,
            "refusals": [r.as_dict() for r in self.refusals],
            "unverified": [u.as_dict() for u in self.unverified],
            "verifier": "ai/hub/kit_verifier.py",
            "control_plane_note": (
                "This is the control plane's decision about dispatch. The bounded runner owns "
                "whether an approved manifest may run, from its own catalog."
            ),
        }


# ── reading the two generated registries ──────────────────────────────────────


def _read_json(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    """Read a registry file, returning (data, error) rather than raising.

    An unreadable registry must produce a refusal, not a traceback: a page that
    crashes tells an operator nothing, and a page that silently shows zero kits
    tells them something false.
    """
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        return (
            None,
            f"{path.relative_to(REPO_ROOT) if path.is_absolute() else path} is unreadable ({exc.__class__.__name__})",
        )
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return None, f"{path.name} is not valid JSON ({exc.msg} at line {exc.lineno})"
    if not isinstance(data, dict):
        return None, f"{path.name} must contain a JSON object"
    return data, None


def load_catalog() -> dict[str, Any]:
    """The control-plane kit catalogue, or a dict carrying `_error`."""
    data, error = _read_json(CATALOG_PATH)
    if data is None:
        return {"kits": [], "_error": error or "catalogue unavailable"}
    return data


def load_snapshots() -> dict[str, Any]:
    """The approved-snapshot registry, or a dict carrying `_error`."""
    data, error = _read_json(SNAPSHOT_PATH)
    if data is None:
        return {"snapshots": [], "_error": error or "snapshot registry unavailable"}
    return data


def default_snapshot_ref(snapshots: Mapping[str, Any]) -> str | None:
    """The snapshot the control plane selects when the caller pins none.

    The selection is DECLARED in the registry rather than guessed here: a
    preference order hidden in this function would be invisible to the person
    reviewing which history a default job reads.
    """
    explicit = snapshots.get("default_snapshot_ref")
    if isinstance(explicit, str) and explicit:
        return explicit
    for entry in snapshots.get("snapshots") or []:
        if isinstance(entry, Mapping) and entry.get("default") is True:
            ref = entry.get("dataset_ref")
            if isinstance(ref, str):
                return ref
    return None


def snapshot_by_ref(snapshots: Mapping[str, Any], ref: str) -> Mapping[str, Any] | None:
    for entry in snapshots.get("snapshots") or []:
        if isinstance(entry, Mapping) and entry.get("dataset_ref") == ref:
            return entry
    return None


def kit_by_id(catalog: Mapping[str, Any], kit_id: str) -> Mapping[str, Any] | None:
    for entry in catalog.get("kits") or []:
        if isinstance(entry, Mapping) and entry.get("kit") == kit_id:
            return entry
    return None


def kit_for_job_type(catalog: Mapping[str, Any], job_type: str) -> Mapping[str, Any] | None:
    """The catalogue kit that implements a job type, if exactly one does."""
    matches = [
        entry for entry in catalog.get("kits") or [] if isinstance(entry, Mapping) and entry.get("job_type") == job_type
    ]
    return matches[0] if len(matches) == 1 else None


def version_entry(kit: Mapping[str, Any], version: str) -> Mapping[str, Any] | None:
    for entry in kit.get("versions") or []:
        if isinstance(entry, Mapping) and entry.get("version") == version:
            return entry
    return None


# ── parameter checking against the contract's declared input domain ───────────


def _check_parameters(contract_inputs: Mapping[str, Any], parameters: Mapping[str, Any]) -> list[Refusal]:
    """Every requested parameter must be inside the kit's declared input domain.

    The kit contract declares each input as an enum or a bounded integer rather
    than a free string, so "run this with 100000 Monte Carlo draws" is refused by
    the control plane instead of becoming a denial-of-service on the runner. A
    parameter the contract does not declare at all is refused for the same
    reason: an undeclared input is a field nobody reviewed.
    """
    refusals: list[Refusal] = []
    for name, value in parameters.items():
        if value is None:
            continue
        declared = contract_inputs.get(name)
        if not isinstance(declared, Mapping):
            refusals.append(
                Refusal(
                    "parameter_not_permitted",
                    f"{name!r} is not declared by this kit's contract; an input nobody reviewed is not payable.",
                )
            )
            continue
        if declared.get("type") == "enum":
            allowed = declared.get("values") or []
            if value not in allowed:
                refusals.append(
                    Refusal(
                        "parameter_not_permitted",
                        f"{name}={value!r} is outside this kit's declared set {list(allowed)}.",
                    )
                )
        elif declared.get("type") == "integer":
            try:
                number = int(value)
            except (TypeError, ValueError):
                refusals.append(Refusal("parameter_not_permitted", f"{name}={value!r} is not an integer."))
                continue
            low, high = declared.get("min"), declared.get("max")
            if low is not None and number < int(low):
                refusals.append(
                    Refusal("parameter_not_permitted", f"{name}={number} is below the declared minimum {low}.")
                )
            if high is not None and number > int(high):
                refusals.append(
                    Refusal("parameter_not_permitted", f"{name}={number} is above the declared maximum {high}.")
                )
    return refusals


def missing_required_inputs(contract_inputs: Mapping[str, Any], parameters: Mapping[str, Any]) -> list[str]:
    """Declared-required inputs the caller did not supply."""
    return [
        name
        for name, declared in contract_inputs.items()
        if isinstance(declared, Mapping) and declared.get("required") is True and parameters.get(name) in (None, "")
    ]


# ── the verifier ──────────────────────────────────────────────────────────────


def verify_kit_request(
    *,
    job_type: str,
    parameters: Mapping[str, Any] | None = None,
    approval_ref: str | None = None,
    execution_kit: str | None = None,
    execution_kit_version: str | None = None,
    execution_kit_sha256: str | None = None,
    dataset_ref: str | None = None,
    dataset_sha256: str | None = None,
    environment: str = "paper",
    network: str = "disabled",
    now: int | None = None,
    catalog: Mapping[str, Any] | None = None,
    snapshots: Mapping[str, Any] | None = None,
) -> KitVerdict:
    """Verify one job manifest. Never raises on bad input; always returns a verdict.

    Every argument is keyword-only because the tuple has nine members and three
    of them are hash strings — a positional call would be a silent swap waiting
    to happen.
    """
    import time as _time

    stamp = int(_time.time()) if now is None else int(now)
    params = dict(parameters or {})
    refusals: list[Refusal] = []
    unverified: list[Unverified] = []

    book = load_catalog() if catalog is None else dict(catalog)
    registry = load_snapshots() if snapshots is None else dict(snapshots)

    if book.get("_error"):
        refusals.append(
            Refusal(
                "catalogue_unavailable",
                f"The approved-kit catalogue could not be read: {book['_error']}. "
                "Unverifiable is not the same as approved, so nothing is dispatched.",
            )
        )

    # ── 1. which kit? ────────────────────────────────────────────────────────
    # Two ways in, and the manifest records which one was used, because they mean
    # different things: a caller pin is an assertion this module checks, a
    # resolution is a choice this module makes.
    kit: Mapping[str, Any] | None
    if execution_kit is None:
        # Resolution is by job_type and must be UNAMBIGUOUS. A default kit is not
        # a convenience here: without it, every caller that does not pin one
        # would be pinned by nothing at all.
        kit = kit_for_job_type(book, job_type)
        if kit is None:
            implemented = sorted(
                {str(entry.get("job_type")) for entry in book.get("kits") or [] if isinstance(entry, Mapping)}
            )
            refusals.append(
                Refusal(
                    "execution_kit_absent",
                    f"No kit in the catalogue implements job_type {job_type!r}"
                    + (f" (the catalogue implements {implemented})" if implemented else "")
                    + ". A job type with no reviewed kit is not a job the platform can run.",
                )
            )
    else:
        kit = kit_by_id(book, execution_kit)
        if kit is None:
            known = sorted(str(e.get("kit")) for e in book.get("kits") or [] if isinstance(e, Mapping))
            refusals.append(
                Refusal(
                    "execution_kit_unknown",
                    f"{execution_kit!r} is not in the approved-kit catalogue"
                    + (f" (approved: {known})" if known else "")
                    + ". An unapproved kit is arbitrary code by another name.",
                )
            )

    contract_sha = str(kit.get("contract_sha256") or "") if kit else ""

    # ── 2. the contract, read once ───────────────────────────────────────────
    # Read before anything else is decided: the contract is what says whether
    # this job reads a dataset at all, and the input domain every requested
    # parameter is checked against.
    contract: Mapping[str, Any] | None = None
    contract_inputs: Mapping[str, Any] = {}
    if kit is not None:
        raw_contract, contract_error = _read_json(REPO_ROOT / str(kit.get("contract")))
        if raw_contract is None:
            refusals.append(
                Refusal(
                    "execution_kit_unknown",
                    f"The contract for {kit.get('kit')!r} could not be read: {contract_error}. "
                    "A kit whose contract is missing cannot be checked, so it cannot be pinned.",
                )
            )
        else:
            contract = raw_contract
            declared = contract.get("inputs")
            if isinstance(declared, Mapping):
                contract_inputs = declared

    # ── 3. does the kit implement THIS job type? ─────────────────────────────
    if kit is not None and kit.get("job_type") != job_type:
        refusals.append(
            Refusal(
                "job_type_kit_mismatch",
                f"Kit {kit.get('kit')!r} implements {kit.get('job_type')!r}, not {job_type!r}. "
                "A pinned kit and a requested job type must agree, or the manifest describes two different jobs.",
            )
        )

    # ── 4. version, revocation and digest ────────────────────────────────────
    chosen_version: Mapping[str, Any] | None = None
    if kit is not None:
        versions = [v for v in kit.get("versions") or [] if isinstance(v, Mapping)]
        wanted = execution_kit_version
        if wanted is None:
            # One approved version means the pin is not ambiguous. More than one
            # and the caller must say which — silently taking the newest is how a
            # version pin becomes decoration.
            wanted = versions[0].get("version") if len(versions) == 1 else None
        if wanted is None:
            refusals.append(
                Refusal(
                    "execution_kit_version_not_allowed",
                    f"Kit {kit.get('kit')!r} has {len(versions)} versions and the request pins none.",
                )
            )
        else:
            chosen_version = version_entry(kit, str(wanted))
            if chosen_version is None:
                refusals.append(
                    Refusal(
                        "execution_kit_version_not_allowed",
                        f"{kit.get('kit')}@{wanted} is not an allowed version "
                        f"(allowed: {[v.get('version') for v in versions]}).",
                    )
                )
            elif chosen_version.get("revoked") is True:
                refusals.append(
                    Refusal(
                        "execution_kit_revoked",
                        f"{kit.get('kit')}@{wanted} is revoked"
                        + (
                            f": {chosen_version.get('revocation_reason')}"
                            if chosen_version.get("revocation_reason")
                            else ""
                        )
                        + ". A revoked kit stays refused even if its digest still matches.",
                    )
                )
            if chosen_version is not None and chosen_version.get("control_plane_state") != "approved":
                refusals.append(
                    Refusal(
                        "execution_kit_version_not_allowed",
                        f"{kit.get('kit')}@{wanted} is {chosen_version.get('control_plane_state')!r} in the control plane, not 'approved'.",
                    )
                )

        # The digest is required from the caller only when the caller is the one
        # asserting which kit this is. When the control plane RESOLVES the kit
        # from the job type, the catalogue's digest IS the identity and is pinned
        # into the manifest below — demanding a digest for a kit the caller never
        # named would refuse every job that relies on resolution, which is most
        # of them.
        if execution_kit is not None:
            if not execution_kit_sha256:
                refusals.append(
                    Refusal(
                        "execution_kit_sha256_missing",
                        "The manifest pins a kit by name without the contract digest that was reviewed. "
                        f"The catalogue's digest for {kit.get('kit')} is {contract_sha[:16]}… — pin it, or omit "
                        "the kit and let the catalogue resolve one.",
                    )
                )
            elif contract_sha and execution_kit_sha256 != contract_sha:
                refusals.append(
                    Refusal(
                        "execution_kit_sha256_mismatch",
                        f"The pinned kit digest {execution_kit_sha256[:16]}… does not match the reviewed contract "
                        f"{contract_sha[:16]}… . This is the case the pin exists to catch.",
                    )
                )
        elif execution_kit_sha256 and contract_sha and execution_kit_sha256 != contract_sha:
            refusals.append(
                Refusal(
                    "execution_kit_sha256_mismatch",
                    f"The supplied kit digest {execution_kit_sha256[:16]}… does not match the resolved kit's "
                    f"reviewed contract {contract_sha[:16]}… .",
                )
            )

    # ── 5. the dataset, resolved against measured bytes ──────────────────────
    # A kit that does not read history (`test_suite`, `docs_check`) must NOT be
    # handed a dataset: a manifest that names a gold-price snapshot as an input
    # to a unit-test run is a false statement about what the job read.
    # The alias means "the control plane decides", and for a kit that reads no
    # history what it decides is NONE. Only an explicit concrete ref, or a kit
    # whose contract declares the input, asks for a dataset.
    declares_dataset = "dataset_ref" in contract_inputs
    explicit_pin = bool(dataset_ref) and dataset_ref != DEFAULT_DATASET_ALIAS
    if explicit_pin and not declares_dataset and contract is not None:
        # A kit that reads no history has nothing to resolve a pin to. Recording
        # the pin as though it were an input would put a gold-price snapshot in
        # the manifest of a unit-test run.
        refusals.append(
            Refusal(
                "parameter_not_permitted",
                f"job_type {job_type!r} reads no history — its contract declares no dataset_ref input — "
                f"so the dataset pin {dataset_ref!r} resolves to nothing.",
            )
        )
    wants_dataset = declares_dataset or explicit_pin
    dataset: Mapping[str, Any] | None = None
    selection: str
    resolved_ref: str | None = None
    if not wants_dataset:
        selection = "not_applicable"
    elif registry.get("_error"):
        refusals.append(
            Refusal(
                "dataset_registry_unavailable",
                f"The approved-snapshot registry could not be read: {registry['_error']}.",
            )
        )
        selection = "unresolved"
    else:
        if dataset_ref:
            selection = "pinned_by_caller"
            resolved_ref = dataset_ref
        else:
            selection = "control_plane_default"
            resolved_ref = default_snapshot_ref(registry)
            if resolved_ref is None:
                refusals.append(
                    Refusal(
                        "dataset_ref_unknown",
                        "No snapshot in the registry is marked as the default, so the alias "
                        f"{DEFAULT_DATASET_ALIAS!r} cannot be resolved to a file.",
                    )
                )
        if resolved_ref == DEFAULT_DATASET_ALIAS:
            # The legacy literal is an instruction, not a filename.
            selection = "control_plane_default"
            resolved_ref = default_snapshot_ref(registry)
        dataset = snapshot_by_ref(registry, resolved_ref) if resolved_ref else None
        if resolved_ref and dataset is None:
            known = [str(e.get("dataset_ref")) for e in registry.get("snapshots") or [] if isinstance(e, Mapping)]
            refusals.append(
                Refusal(
                    "dataset_ref_unknown",
                    f"{resolved_ref!r} is not an approved snapshot (approved: {known}). "
                    "A job reads measured bytes or it does not run.",
                )
            )
        elif dataset is not None:
            measured = str(dataset.get("sha256") or "")
            if dataset_sha256 and measured and dataset_sha256 != measured:
                refusals.append(
                    Refusal(
                        "dataset_sha256_mismatch",
                        f"The pinned dataset digest {dataset_sha256[:16]}… does not match the measured "
                        f"{measured[:16]}… for {dataset.get('file')}.",
                    )
                )

    # ── 6. environment and network ceilings ──────────────────────────────────
    if environment not in ENVIRONMENT_CEILING:
        refusals.append(
            Refusal(
                "environment_not_permitted",
                f"environment={environment!r} is above this control plane's ceiling {list(ENVIRONMENT_CEILING)}. "
                "Live trading stays behind the safety kernel, the live gate and reconciliation (§11.6) — "
                "a job manifest cannot satisfy any of them.",
            )
        )
    if network not in NETWORK_CEILING:
        refusals.append(
            Refusal(
                "network_not_permitted",
                f"network={network!r} is stronger than the control plane ceiling {list(NETWORK_CEILING)}; "
                "a job that can reach the network can reach anything the network can.",
            )
        )
    else:
        # The kit's own ceiling only adds information when the control plane's
        # ceiling did not already refuse: one reason per cause, or the console
        # shows the same policy twice and a reader counts two problems.
        declared_net = (kit.get("requirements") or {}).get("network") if kit else None
        if declared_net and network != declared_net:
            refusals.append(
                Refusal(
                    "network_not_permitted",
                    f"Kit {kit.get('kit')!r} requires network={declared_net!r}; the manifest asks for {network!r}.",
                )
            )

    # ── 7. approval reference ───────────────────────────────────────────────
    if approval_ref is None or not str(approval_ref).strip():
        refusals.append(
            Refusal(
                "approval_ref_missing",
                "A job without an approval reference has no one accountable for it.",
            )
        )
    else:
        # The approvals store is not wired to this path, so the scope behind a
        # reference cannot be resolved. Reported, not assumed: claiming the scope
        # was checked would be a claim this module cannot support.
        unverified.append(
            Unverified(
                "approval_scope_unresolvable",
                f"approval_ref {approval_ref!r} was carried into the manifest but its recorded scope could not be "
                "resolved: no approvals store is wired to the job path. The runner must re-check the scope it holds.",
            )
        )

    # ── 8. parameters: what was asked for, and what will be sent ────────────
    # Two different sets, deliberately kept apart:
    #
    #   requested  — the keys the CALLER named. Checked for being declared at all,
    #                and for being inside the declared domain. This is where an
    #                undeclared `shell:` parameter or `runs:"100000"` is refused.
    #   effective  — the kit's full declared input surface, with the caller's
    #                values where given, the contract's DEFAULT where not, and the
    #                resolved dataset_ref for the field the control plane owns.
    #                This is what the runner receives, so the manifest and the
    #                signed payload describe the same job.
    #
    # Without the second set the runner would apply defaults the manifest never
    # recorded; without the first, a caller could smuggle in a field nobody
    # reviewed and have it forwarded.
    requested: dict[str, Any] = dict(params)
    effective: dict[str, Any] = {}
    for name, declared in contract_inputs.items():
        if not isinstance(declared, Mapping):
            continue
        if name == "dataset_ref":
            effective[name] = dataset.get("dataset_ref") if dataset else None
        elif name in requested:
            effective[name] = requested[name]
        else:
            effective[name] = declared.get("default")
    if "dataset_ref" in requested and dataset is not None:
        effective["dataset_ref"] = dataset.get("dataset_ref")
    refusals.extend(_check_parameters(contract_inputs, requested))
    for name in missing_required_inputs(contract_inputs, effective):
        refusals.append(
            Refusal(
                "parameter_not_permitted",
                f"The contract declares {name!r} as required and the manifest does not resolve it.",
            )
        )
    if "strategy_ref" in contract_inputs and effective.get("strategy_ref") in (None, ""):
        unverified.append(
            Unverified(
                "strategy_not_pinned",
                "No strategy_ref is pinned, so the bounded runner selects its own default strategy. "
                "The manifest records the absence rather than a strategy this control plane did not choose.",
            )
        )

    # ── 9. the release facts that cannot be checked here ────────────────────
    if chosen_version is not None:
        if not chosen_version.get("handler_digest"):
            unverified.append(
                Unverified(
                    "handler_release_absent",
                    "No reviewed handler release exists for this kit version: the execution-kits repository and its "
                    "release pipeline are staged, not built, so there are no handler bytes to hash. The bounded "
                    "runner will refuse an unpinned handler.",
                )
            )
        if chosen_version.get("security_review") != "reviewed":
            unverified.append(
                Unverified(
                    "security_review_pending",
                    f"security_review is {chosen_version.get('security_review')!r}; a kit that has not been reviewed "
                    "is a capability the platform cannot claim.",
                )
            )

    allowed = not refusals
    manifest: dict[str, Any] = {
        "job_type": job_type,
        "verified_at": stamp,
        "expires_at": stamp + JOB_EXPIRY_SECONDS,
        "environment": environment,
        "network": network,
        "approval_ref": approval_ref,
        "execution_kit": kit.get("kit") if kit else execution_kit,
        "execution_kit_version": chosen_version.get("version") if chosen_version else execution_kit_version,
        "execution_kit_sha256": contract_sha or execution_kit_sha256,
        "execution_kit_contract": kit.get("contract") if kit else None,
        "execution_kit_effect_class": kit.get("effect_class") if kit else None,
        # Which of the two ways the kit was chosen. A pin is an assertion that
        # was checked; a resolution is a choice this module made.
        "execution_kit_source": "caller_pin" if execution_kit is not None else "control_plane_resolution",
        "handler_digest": chosen_version.get("handler_digest") if chosen_version else None,
        "security_review": chosen_version.get("security_review") if chosen_version else None,
        "dataset_ref": dataset.get("dataset_ref") if dataset else None,
        "dataset_sha256": dataset.get("sha256") if dataset else None,
        "dataset_file": dataset.get("file") if dataset else None,
        "dataset_rows": dataset.get("rows") if dataset else None,
        "dataset_span": [dataset.get("first_row"), dataset.get("last_row")] if dataset else None,
        "dataset_selection": selection,
        "strategy_ref": effective.get("strategy_ref"),
        # What the runner receives, and what the caller asked for. The console
        # shows both, because "you asked for X and the kit will receive Y" is the
        # difference between a parameter and a wish.
        "parameters": effective,
        "requested_parameters": requested,
        "allowed": allowed,
    }
    return KitVerdict(allowed=allowed, refusals=tuple(refusals), unverified=tuple(unverified), manifest=manifest)


# ── the read surface the Jobs console renders ─────────────────────────────────


def control_plane_surface(*, now: int | None = None) -> dict[str, Any]:
    """Everything the Jobs console needs to show kit identity honestly.

    Deliberately does NOT contact the bounded runner: this surface must work
    when the runner is down, which is the state it has always been in. The
    runner's own catalog is a separate call (`/api/ai-core/jobs/catalog`) that
    returns 503 when it is unreachable, and the console shows both.
    """
    import time as _time

    stamp = int(_time.time()) if now is None else int(now)
    book = load_catalog()
    registry = load_snapshots()
    default_ref = default_snapshot_ref(registry)

    kits = []
    for entry in book.get("kits") or []:
        if not isinstance(entry, Mapping):
            continue
        versions = [v for v in entry.get("versions") or [] if isinstance(v, Mapping)]
        approved = [v for v in versions if v.get("control_plane_state") == "approved" and not v.get("revoked")]
        unreleased = [v for v in approved if not v.get("handler_digest") or v.get("security_review") != "reviewed"]
        # The contract's own words for what this kit takes and what it will never
        # take. Read here rather than restated in the frontend, so the page cannot
        # describe a kit differently from the file the digest pins.
        contract, _contract_error = _read_json(REPO_ROOT / str(entry.get("contract") or ""))
        contract = contract or {}
        kits.append(
            {
                "kit": entry.get("kit"),
                "job_type": entry.get("job_type"),
                "title": entry.get("title"),
                "purpose": entry.get("purpose"),
                "effect_class": entry.get("effect_class"),
                "contract": entry.get("contract"),
                "contract_sha256": entry.get("contract_sha256"),
                "inputs": {
                    str(name): dict(declared) if isinstance(declared, Mapping) else {}
                    for name, declared in (contract.get("inputs") or {}).items()
                },
                "refused_for_this_kit": list(contract.get("refused_for_this_kit") or []),
                "refused_input_classes": list(contract.get("refused_input_classes") or []),
                "notes": contract.get("notes"),
                # Two separate statements, never merged into one badge.
                "dispatch_state": "approved" if approved else "not_approved",
                "run_state": "release_pending" if unreleased else ("released" if approved else "not_approved"),
                "versions": [
                    {
                        "version": v.get("version"),
                        "control_plane_state": v.get("control_plane_state"),
                        "handler_digest": v.get("handler_digest"),
                        "security_review": v.get("security_review"),
                        "revoked": bool(v.get("revoked")),
                        "revocation_reason": v.get("revocation_reason"),
                        "test_evidence": v.get("test_evidence"),
                    }
                    for v in versions
                ],
                "requirements": entry.get("requirements"),
            }
        )

    # Every job type the bounded runner implements, and whether a kit covers it.
    runner_job_types = [str(t) for t in book.get("runner_job_types") or []]
    covered = {str(k.get("job_type")) for k in kits}
    return {
        "generated_at": book.get("generated_at"),
        "source": str(CATALOG_PATH.relative_to(REPO_ROOT)),
        "snapshot_source": str(SNAPSHOT_PATH.relative_to(REPO_ROOT)),
        "ceiling": {"environment": list(ENVIRONMENT_CEILING), "network": list(NETWORK_CEILING)},
        "count": len(kits),
        "kits": kits,
        "uncovered_job_types": [t for t in runner_job_types if t not in covered],
        "default_version": book.get("default_version"),
        "default_dataset_ref": default_ref,
        "snapshots": [
            {
                "dataset_ref": s.get("dataset_ref"),
                "file": s.get("file"),
                "sha256": s.get("sha256"),
                "rows": s.get("rows"),
                "first_row": s.get("first_row"),
                "last_row": s.get("last_row"),
                "derived": (s.get("transformation") or {}).get("derived"),
                "is_default": s.get("dataset_ref") == default_ref,
                # F-207: the default used to be the contaminated file and nothing on
                # this surface said so. The verdict travels with the entry now.
                "verdict": (s.get("quality") or {}).get("verdict"),
                "ohlc_violations": (s.get("quality") or {}).get("ohlc_violations"),
                "flat_bars": (s.get("quality") or {}).get("flat_bars"),
            }
            for s in registry.get("snapshots") or []
            if isinstance(s, Mapping)
        ],
        "read_errors": [e for e in (book.get("_error"), registry.get("_error")) if e],
        "checked_at": stamp,
        "note": (
            "Control-plane catalogue: what may be PROPOSED and PINNED. `dispatch_state` is the control plane's "
            "decision; `run_state` is the runner-side release, which is pending because the execution-kits "
            "repository and its release pipeline are staged, not built."
        ),
    }


def contract_digest(path: Path) -> str:
    """The digest the catalogue records for a contract file. Used by tests."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


__all__ = [
    "CATALOG_PATH",
    "DEFAULT_DATASET_ALIAS",
    "ENVIRONMENT_CEILING",
    "HANDLER_BLOCKERS",
    "JOB_EXPIRY_SECONDS",
    "KitVerdict",
    "NETWORK_CEILING",
    "REFUSAL_REASONS",
    "Refusal",
    "SNAPSHOT_PATH",
    "Unverified",
    "contract_digest",
    "control_plane_surface",
    "default_snapshot_ref",
    "kit_by_id",
    "kit_for_job_type",
    "load_catalog",
    "load_snapshots",
    "snapshot_by_ref",
    "verify_kit_request",
]
