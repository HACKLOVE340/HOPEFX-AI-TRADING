# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Knowledge-vault placement: isolated zones over two storage backends.

Rules this module enforces (and tests prove):

* every object (identified by its sha256) lives in EXACTLY ONE backend and ONE
  zone; writing the same bytes again is a no-op and never creates a second copy;
* zones are a fixed set with their own allowed content kinds; the same bytes
  cannot be filed under two zones;
* capacity is the SUM of the configured backend capacities. Each zone has a
  reserved minimum and may borrow from a shared overflow pool, so partitioning
  never strands free space and no zone can eat another zone's reserved minimum;
* moving an object between backends is an explicit, two-person, audited
  operation: copy, read back and re-hash, record the new location, only then
  delete the old copy. A failure before the record leaves the original intact;
* nothing is deleted without a reason and an approver other than the proposer;
* every put / move / delete is appended to a hash-chained audit log, and the
  location map is rebuilt by replaying that log;
* ``verify()`` re-hashes every object and reports missing / corrupt ones. It
  never repairs.

Backups (owner correction): "exactly one backend" governs PRIMARY placement.
On top of it, a backup policy classifies each object. IRREPLACEABLE objects
(ingested documents, eval sets, distillation data, own models, ...) need a
sha256-verified backup copy on the OPPOSITE backend, in the ``backups`` area;
REPRODUCIBLE ones (rebuildable indexes, third-party weights pinned by manifest)
do not. A put of an irreplaceable object reports backup ``pending`` until
``backup()`` has copied and re-hashed it. Backup copies, and the room reserved
for pending ones, count against the opposite backend's capacity, so
irreplaceable data consumes capacity twice. ``restore()`` is audited and never
replaces a healthy primary without a second person.

The Hugging Face backend talks only to an injected client (``HfClient``). This
module imports no hub library, makes no network call and never sees a token:
credentials belong to whoever builds the client.

Boundary guard (owner directive 63.7): nothing leaves our boundary without the
owner's approval for that run. Any backend with ``external = True`` (the Hugging
Face backend) accepts a write only when the write carries a KNOWN, exportable
``boundary_class`` and a valid, unexpired, bounded :class:`BoundaryApproval`
whose approver differs from its proposer. A CLOSED set of restricted classes
(trading data, user data, credentials, Dukascopy, CANDOR) is refused on an
external backend always: the rule reads no process setting, flag or
configuration, so nothing can unlock it. By default no object may leave.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Protocol

_SHA = re.compile(r"[0-9a-f]{64}")
GENESIS = "0" * 64

# Directive 63.7: these classes NEVER go to an external backend. Closed set; no
# approval, flag or setting can add an exception.
RESTRICTED_CLASSES: frozenset[str] = frozenset({"trading_data", "user_data", "credentials", "dukascopy", "candor"})
# The only classes that may leave, and only with a per-run approval. Anything not
# listed here (including a typo or a sub-class of a restricted name) is refused.
EXPORTABLE_CLASSES: frozenset[str] = frozenset(
    {"public_reference", "own_research", "public_eval", "third_party_pinned", "registry_snapshot"}
)
_MIN_BACKENDS_FOR_BACKUP = 2

ZONE_NAMES: tuple[str, ...] = (
    "raw_documents",
    "derived_indexes",
    "eval_sets",
    "distillation_data",
    "model_artifacts",
    "backups",
)


class UnsafePath(ValueError):
    """A hash or path would leave the backend root, or goes through a symlink."""


class CorruptObject(ValueError):
    """Stored or supplied bytes do not hash to their name."""


class CapacityExceeded(RuntimeError):
    """No backend has room within its configured capacity."""


class QuotaExceeded(RuntimeError):
    """The zone's reserved minimum plus its share of the overflow pool is used."""


class ZoneConflict(ValueError):
    """The same content is already filed under a different zone."""


class ZoneKindError(ValueError):
    """The content kind is not allowed in this zone."""


class MoveFailed(RuntimeError):
    """A move did not complete; the original copy is untouched."""


class OrphanCopy(MoveFailed):
    """The move completed (new copy recorded) but the old copy could not be removed."""


class BackupUnavailable(CapacityExceeded):
    """An irreplaceable object cannot be stored because no opposite backend exists."""


class BackupFailed(RuntimeError):
    """A backup copy was not made or did not verify; the object stays pending."""


class RestoreFailed(RuntimeError):
    """A restore did not complete."""


class BoundaryViolation(PermissionError):
    """A write would leave our boundary without a valid per-run approval, or is restricted."""


class AuditTampered(RuntimeError):
    """The audit hash chain does not verify."""


def _check_sha(sha: str) -> str:
    if not isinstance(sha, str) or not _SHA.fullmatch(sha):
        raise UnsafePath("not a sha256 digest")
    return sha


def sha256_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --------------------------------------------------------------------- zones
@dataclass(frozen=True)
class Zone:
    name: str
    kinds: frozenset[str]
    default_backend: str
    fallback_backends: tuple[str, ...] = ()
    reserved_bytes: int = 0  # quota policy: guaranteed minimum; the rest is the shared pool

    def __post_init__(self) -> None:
        if self.reserved_bytes < 0:
            raise ValueError("reserved_bytes must be >= 0")

    @property
    def backends(self) -> tuple[str, ...]:
        return (self.default_backend, *self.fallback_backends)


_ZONE_SPEC: dict[str, tuple[frozenset[str], str, str]] = {
    "raw_documents": (frozenset({"document", "web_page", "pdf_text", "note"}), "hf", "local"),
    "derived_indexes": (frozenset({"embedding_index", "bm25_index", "graph_index"}), "local", "hf"),
    "eval_sets": (frozenset({"eval_set", "benchmark"}), "local", "hf"),
    "distillation_data": (frozenset({"distillation_pair", "teacher_output"}), "hf", "local"),
    "model_artifacts": (frozenset({"model_weights", "adapter", "tokenizer", "manifest"}), "local", "hf"),
    "backups": (frozenset({"backup"}), "hf", "local"),
}


def default_zones(reserved_bytes: Mapping[str, int] | None = None) -> dict[str, Zone]:
    """The fixed zone set, with an optional per-zone reserved minimum (default 0)."""
    reserved = dict(reserved_bytes or {})
    if unknown := set(reserved) - set(ZONE_NAMES):
        raise ValueError(f"unknown zone(s): {sorted(unknown)}")
    return {
        n: Zone(n, kinds, default, (fallback,), int(reserved.get(n, 0)))
        for n, (kinds, default, fallback) in _ZONE_SPEC.items()
    }


# ------------------------------------------------------------ boundary guard
def normalize_class(boundary_class: object) -> str:
    """Canonical class name (case, spaces and hyphens folded); ``""`` when absent."""
    if not isinstance(boundary_class, str):
        return ""
    return boundary_class.strip().lower().replace("-", "_").replace(" ", "_")


@dataclass(frozen=True)
class BoundaryApproval:
    """The owner's approval for ONE run to send bytes to an external backend.

    ``approver`` must differ from ``proposer``; the approval expires; and it is
    bounded by ``max_uses`` (default one write) and/or ``byte_budget``. Usage is
    recorded in the audit log, so it survives a restart.
    """

    run_id: str
    proposer: str
    approver: str
    reason: str
    expires_at: float
    max_uses: int | None = 1
    byte_budget: int | None = None

    def problems(self, now: float) -> list[str]:
        out: list[str] = []
        for name in ("run_id", "proposer", "approver", "reason"):
            v = getattr(self, name)
            if not isinstance(v, str) or not v.strip():
                out.append(f"{name} is required")
        if (
            isinstance(self.proposer, str)
            and isinstance(self.approver, str)
            and self.proposer.strip().casefold() == self.approver.strip().casefold()
        ):
            out.append("approver must differ from proposer")
        if not isinstance(self.expires_at, (int, float)) or not self.expires_at > now:
            out.append("approval is expired")
        if self.max_uses is None and self.byte_budget is None:
            out.append("approval must be bounded (max_uses or byte_budget)")
        if self.max_uses is not None and self.max_uses < 1:
            out.append("max_uses must be >= 1")
        if self.byte_budget is not None and self.byte_budget < 1:
            out.append("byte_budget must be >= 1")
        return out


# ------------------------------------------------------------------ backends
AREAS: tuple[str, ...] = ("objects", "backups")


def _check_area(area: str) -> str:
    if area not in AREAS:
        raise UnsafePath(f"unknown area {area!r}")
    return area


class Backend(Protocol):
    capacity_bytes: int

    def put(self, sha: str, data: bytes, *, area: str = "objects") -> None: ...
    def get(self, sha: str, *, area: str = "objects") -> bytes: ...
    def exists(self, sha: str, *, area: str = "objects") -> bool: ...
    def delete(self, sha: str, *, audit_ref: str, area: str = "objects") -> None: ...
    def usage(self) -> int: ...


def _need_audit_ref(audit_ref: str) -> None:
    if not isinstance(audit_ref, str) or not audit_ref.strip():
        raise ValueError("delete requires an audit reference")


class LocalVolumeBackend:
    """Content-addressed directory: ``<root>/<area>/<sha[:2]>/<sha>``. Root-confined, no symlinks."""

    external = False  # inside our boundary

    def __init__(self, root: str | Path, *, capacity_bytes: int) -> None:
        if capacity_bytes < 0:
            raise ValueError("capacity_bytes must be >= 0")
        self.capacity_bytes = capacity_bytes
        Path(root).mkdir(parents=True, exist_ok=True)
        self.root = Path(root).resolve()

    def _locate(self, sha: str, area: str) -> tuple[Path, Path]:
        _check_sha(sha)
        a = self.root / _check_area(area)
        d = a / sha[:2]
        f = d / sha
        if a.is_symlink() or d.is_symlink() or f.is_symlink():
            raise UnsafePath("symlink inside the volume")
        if d.exists() and (d.resolve().parent != a.resolve() or a.resolve().parent != self.root):
            raise UnsafePath("path escapes the volume root")
        return d, f

    def exists(self, sha: str, *, area: str = "objects") -> bool:
        return self._locate(sha, area)[1].is_file()

    def put(self, sha: str, data: bytes, *, area: str = "objects") -> None:
        if sha256_of(data) != _check_sha(sha):
            raise CorruptObject("bytes do not hash to the given sha256")
        d, f = self._locate(sha, area)
        if f.is_file():
            return
        if self.usage() + len(data) > self.capacity_bytes:
            raise CapacityExceeded("local volume capacity exceeded")
        d.mkdir(parents=True, exist_ok=True)
        self._locate(sha, area)  # re-check after creating the directory
        tmp = d / f"{sha}.tmp"
        tmp.write_bytes(data)
        tmp.replace(f)

    def get(self, sha: str, *, area: str = "objects") -> bytes:
        return self._locate(sha, area)[1].read_bytes()

    def delete(self, sha: str, *, audit_ref: str, area: str = "objects") -> None:
        _need_audit_ref(audit_ref)
        f = self._locate(sha, area)[1]
        if f.is_file():
            f.unlink()

    def usage(self) -> int:
        total = 0
        for p in self.root.rglob("*"):
            st = p.lstat()
            if p.is_file() and not p.is_symlink():
                total += st.st_size
        return total


class HfClient(Protocol):
    """What the Hugging Face backend needs from an injected client."""

    def upload_file(self, path_in_repo: str, data: bytes) -> None: ...
    def download_file(self, path_in_repo: str) -> bytes: ...
    def list_files(self) -> list[str]: ...
    def repo_size(self) -> int: ...
    def delete_file(self, path_in_repo: str) -> None: ...


class HfPrivateRepoBackend:
    """A private Hugging Face repo, reached only through an injected ``HfClient``.

    ``capacity_bytes`` is configuration (the free tier is documented at 100 GB;
    nothing here assumes it).

    ``external = True``: bytes written here leave our boundary, so ``Placement``
    guards every write with a boundary class and a per-run approval. Delete is
    final on a bucket (non-versioned): a client that offers ``armed_delete`` is
    armed only for the duration of an audited ``delete``.
    """

    external = True

    def __init__(self, client: HfClient, capacity_bytes: int, *, prefix: str = "objects") -> None:
        if capacity_bytes < 0:
            raise ValueError("capacity_bytes must be >= 0")
        self._client = client
        self.capacity_bytes = capacity_bytes
        self._prefix = prefix.strip("/")

    def _path(self, sha: str, area: str) -> str:
        _check_sha(sha)
        return f"{self._prefix}/{_check_area(area)}/{sha[:2]}/{sha}"

    def exists(self, sha: str, *, area: str = "objects") -> bool:
        return self._path(sha, area) in set(self._client.list_files())

    def put(self, sha: str, data: bytes, *, area: str = "objects") -> None:
        if sha256_of(data) != _check_sha(sha):
            raise CorruptObject("bytes do not hash to the given sha256")
        if self.exists(sha, area=area):
            return
        if self.usage() + len(data) > self.capacity_bytes:
            raise CapacityExceeded("private repo capacity exceeded")
        self._client.upload_file(self._path(sha, area), data)

    def get(self, sha: str, *, area: str = "objects") -> bytes:
        return self._client.download_file(self._path(sha, area))

    def delete(self, sha: str, *, audit_ref: str, area: str = "objects") -> None:
        _need_audit_ref(audit_ref)
        if self.exists(sha, area=area):
            arm = getattr(self._client, "armed_delete", None)
            if arm is None:
                self._client.delete_file(self._path(sha, area))
            else:
                with arm(audit_ref):
                    self._client.delete_file(self._path(sha, area))

    def usage(self) -> int:
        return int(self._client.repo_size())


# --------------------------------------------------------------------- audit
@dataclass(frozen=True)
class AuditEntry:
    seq: int
    at: float
    kind: str
    actor: str
    sha256: str
    detail: dict[str, Any]
    prev_hash: str
    hash: str

    def as_record(self) -> dict[str, Any]:
        return {
            "seq": self.seq, "at": self.at, "kind": self.kind, "actor": self.actor,
            "sha256": self.sha256, "detail": self.detail, "prev_hash": self.prev_hash, "hash": self.hash,
        }  # fmt: skip


def _digest(seq: int, at: float, kind: str, actor: str, sha: str, detail: dict[str, Any], prev: str) -> str:
    body = json.dumps([seq, at, kind, actor, sha, detail, prev], sort_keys=True, default=str)
    return hashlib.sha256(body.encode()).hexdigest()


def _chain_ok(entries: list[AuditEntry]) -> bool:
    prev = GENESIS
    for i, e in enumerate(entries):
        if (
            e.seq != i
            or e.prev_hash != prev
            or e.hash != _digest(e.seq, e.at, e.kind, e.actor, e.sha256, e.detail, prev)
        ):
            return False
        prev = e.hash
    return True


# ----------------------------------------------------------------- placement
IRREPLACEABLE = "irreplaceable"
REPRODUCIBLE = "reproducible"


def default_criticality(zone: str, kind: str, meta: Mapping[str, str]) -> str:
    """Backup policy. Anything not provably rebuildable is irreplaceable.

    REPRODUCIBLE: rebuildable derived indexes, objects in the backups zone (they
    are the backup), and third-party weights pinned by a manifest at their
    origin. IRREPLACEABLE: everything else -- ingested documents, eval sets,
    distillation data, own models and checkpoints.
    """
    if zone in ("derived_indexes", "backups"):
        return REPRODUCIBLE
    if zone == "model_artifacts" and meta.get("origin") == "third_party_pinned" and meta.get("manifest_sha256"):
        return REPRODUCIBLE
    return IRREPLACEABLE


def criticality_requiring_backup(origins: Iterable[str]) -> Callable[[str, str, Mapping[str, str]], str]:
    """A classifier that treats objects whose ``meta['origin']`` is in ``origins`` as irreplaceable.

    The default treats manifest-pinned third-party weights as reproducible (no backup).
    An owner who wants them backed up anyway (2026-12-04: pinned Qwen weights also go to
    the private HF repo) passes this as ``Placement.classifier``. Default behaviour is
    unchanged unless this is used.
    """
    required = frozenset(origins)

    def classify(zone: str, kind: str, meta: Mapping[str, str]) -> str:
        if meta.get("origin") in required:
            return IRREPLACEABLE
        return default_criticality(zone, kind, meta)

    return classify


@dataclass(frozen=True)
class Location:
    sha256: str
    zone: str
    backend: str
    size: int
    kind: str
    criticality: str = REPRODUCIBLE
    backup: str = "none"  # none | pending | verified | stale (a view, filled on read)
    boundary_class: str = ""  # "" = unclassified: may stay local, may never leave


@dataclass(frozen=True)
class VerifyReport:
    checked: int
    ok_count: int
    missing: tuple[str, ...]
    corrupt: tuple[str, ...]
    audit_ok: bool
    backup_failures: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        """Any missing/corrupt object, or irreplaceable object without a verified backup, is a failure."""
        return self.audit_ok and not (self.missing or self.corrupt or self.backup_failures)


@dataclass
class _Proposal:
    sha256: str
    proposer: str
    reason: str


@dataclass
class _Backup:
    state: str  # pending | verified
    backend: str | None = None


@dataclass
class Placement:
    """The one registry mapping a content hash to a single primary (zone, backend)."""

    backends: Mapping[str, Backend]
    zones: Mapping[str, Zone]
    now: Callable[[], float] = time.time
    audit_path: str | Path | None = None
    classifier: Callable[[str, str, Mapping[str, str]], str] = default_criticality
    # Optional: which backend holds each backend's backups ("opposite LOCATION").
    # None keeps the original rule (the first other backend by name). The owner's
    # volume layer (ai/data_platform/volume.py) maps A->B, B->A and hf->A. A
    # restricted object is still never backed up onto an external backend.
    backup_partner: Mapping[str, str] | None = None
    # Optional: boundary class -> the ONLY backend that may hold its backup (no fallback).
    # A backup onto an external backend still needs a BoundaryApproval per run.
    class_backup_partner: Mapping[str, str] | None = None
    _loc: dict[str, Location] = field(default_factory=dict, init=False, repr=False)
    _backup: dict[str, _Backup] = field(default_factory=dict, init=False, repr=False)
    _entries: list[AuditEntry] = field(default_factory=list, init=False, repr=False)
    _proposals: dict[str, _Proposal] = field(default_factory=dict, init=False, repr=False)
    _bclass: dict[str, str] = field(default_factory=dict, init=False, repr=False)
    _spent: dict[str, list[int]] = field(default_factory=dict, init=False, repr=False)  # run_id -> [uses, bytes]
    _put_approval: dict[str, BoundaryApproval] = field(default_factory=dict, init=False, repr=False)

    def __post_init__(self) -> None:
        if set(self.zones) != set(ZONE_NAMES):
            raise ValueError(f"zone set is fixed: {list(ZONE_NAMES)}")
        for z in self.zones.values():
            if missing := set(z.backends) - set(self.backends):
                raise ValueError(f"zone {z.name} names unknown backend(s) {sorted(missing)}")
        for src, dst in (self.backup_partner or {}).items():
            if src not in self.backends or dst not in self.backends or src == dst:
                raise ValueError(f"backup_partner {src!r} -> {dst!r} must name two different known backends")
        for bclass, dst in (self.class_backup_partner or {}).items():
            if dst not in self.backends:
                raise ValueError(f"class_backup_partner {bclass!r} -> {dst!r} names an unknown backend")
            if bclass in RESTRICTED_CLASSES and getattr(self.backends[dst], "external", False):
                raise ValueError(f"restricted class {bclass!r} may never have an external backup partner")
        if sum(z.reserved_bytes for z in self.zones.values()) > self.total_capacity():
            raise ValueError("reserved minimums exceed total capacity")
        if self.audit_path is not None:
            self._load(Path(self.audit_path))

    # -- capacity ------------------------------------------------------------
    def total_capacity(self) -> int:
        """The SUM of configured backend capacities. Not unlimited."""
        return sum(b.capacity_bytes for b in self.backends.values())

    def pool_size(self) -> int:
        return self.total_capacity() - sum(z.reserved_bytes for z in self.zones.values())

    def zone_usage(self, zone: str) -> int:
        used = sum(loc.size for loc in self._loc.values() if loc.zone == zone)
        if zone == "backups":  # backup copies (and the room held for pending ones) are charged here
            used += sum(self._loc[sha].size for sha in self._backup)
        return used

    def _quota_ok(self, charges: Mapping[str, int]) -> bool:
        total = sum(max(0, self.zone_usage(n) + charges.get(n, 0) - z.reserved_bytes) for n, z in self.zones.items())
        return total <= self.pool_size()

    def _opposite(self, backend: str) -> str | None:
        if self.backup_partner and backend in self.backup_partner:
            return self.backup_partner[backend]
        others = sorted(n for n in self.backends if n != backend)
        return others[0] if others else None

    def _is_external(self, backend: str) -> bool:
        return bool(getattr(self.backends[backend], "external", False))

    def _backup_target(self, backend: str, bclass: str) -> str | None:
        """Where the backup goes. A restricted object may only be backed up to a non-external backend."""
        if self.class_backup_partner and bclass in self.class_backup_partner:
            only = self.class_backup_partner[bclass]
            return only if only != backend else None
        others = sorted(n for n in self.backends if n != backend)
        if self.backup_partner and backend in self.backup_partner:
            partner = self.backup_partner[backend]
            others = [partner, *(n for n in others if n != partner)]
        if bclass in RESTRICTED_CLASSES:
            others = [n for n in others if not self._is_external(n)]
        return others[0] if others else None

    # -- boundary guard ---------------------------------------------------------
    def _external_problem(self, bclass: str, approval: BoundaryApproval | None, size: int) -> str | None:
        """Why a write of ``size`` bytes of ``bclass`` may not leave, or None."""
        if not bclass:
            return "missing boundary_class: unclassified data may not leave"
        if bclass in RESTRICTED_CLASSES:
            return f"boundary_class {bclass!r} is restricted and never leaves our boundary"
        if bclass not in EXPORTABLE_CLASSES:
            return f"unknown boundary_class {bclass!r}: refused (fail closed)"
        if approval is None:
            return "no BoundaryApproval for this run"
        if bad := approval.problems(float(self.now())):
            return "invalid approval: " + "; ".join(bad)
        uses, spent = self._spent.get(approval.run_id, [0, 0])
        if approval.max_uses is not None and uses + 1 > approval.max_uses:
            return "approval exhausted (max_uses)"
        if approval.byte_budget is not None and spent + size > approval.byte_budget:
            return "approval exhausted (byte_budget)"
        return None

    def _release(
        self, backend: str, sha: str, bclass: str, approval: BoundaryApproval | None, size: int, op: str
    ) -> None:
        """Authorize a write to an external backend or raise; records the spend BEFORE the bytes move."""
        if (why := self._external_problem(bclass, approval, size)) is not None or approval is None:
            raise BoundaryViolation(f"{op} to external backend {backend!r} refused: {why}")
        self._append(
            "boundary_release", approval.approver, sha,
            run_id=approval.run_id, proposer=approval.proposer, op=op, backend=backend,
            boundary_class=bclass, size=size, reason=approval.reason,
        )  # fmt: skip
        cur = self._spent.setdefault(approval.run_id, [0, 0])
        cur[0] += 1
        cur[1] += size

    def _candidates(
        self, zone: str, backend: str | None, bclass: str, approval: BoundaryApproval | None, size: int
    ) -> list[str]:
        """Backends to try. External ones are used only with an approval, and a bad approval raises."""
        names = [backend] if backend is not None else list(self.zones[zone].backends)
        out: list[str] = []
        for n in names:
            if not self._is_external(n):
                out.append(n)
            elif backend is None and approval is None:
                continue  # default: nothing leaves; auto-routing stays inside the boundary
            elif (why := self._external_problem(bclass, approval, size)) is not None:
                raise BoundaryViolation(f"write to external backend {n!r} refused: {why}")
            else:
                out.append(n)
        return out

    def _room(self, backend: str, size: int) -> bool:
        """Free room, counting space already promised to pending backups."""
        b = self.backends[backend]
        held = sum(
            self._loc[sha].size
            for sha, rec in self._backup.items()
            if rec.state == "pending"
            and self._backup_target(self._loc[sha].backend, self._bclass.get(sha, "")) == backend
        )
        return b.usage() + held + size <= b.capacity_bytes

    def _charges(self, zone: str, size: int, criticality: str) -> dict[str, int]:
        c = {zone: size}
        if criticality == IRREPLACEABLE:
            c["backups"] = c.get("backups", 0) + size
        return c

    def can_store(
        self,
        zone: str,
        sha: str,
        size: int,
        *,
        kind: str = "",
        meta: Mapping[str, str] | None = None,
        boundary_class: str | None = None,
        approval: BoundaryApproval | None = None,
    ) -> bool:
        """True if ``put`` of this content would be accepted now (already present counts)."""
        if sha in self._loc:
            return self._loc[sha].zone == zone
        crit = self.classifier(zone, kind, meta or {})
        bc = normalize_class(boundary_class)
        try:
            cands = self._candidates(zone, None, bc, approval, size)
        except BoundaryViolation:
            return False
        return self._quota_ok(self._charges(zone, size, crit)) and any(self._fits(b, size, crit, bc) for b in cands)

    def _fits(self, backend: str, size: int, crit: str, bclass: str = "") -> bool:
        if not self._room(backend, size):
            return False
        if crit != IRREPLACEABLE:
            return True
        opp = self._backup_target(backend, bclass)
        return opp is not None and self._room(opp, size)

    # -- audit ---------------------------------------------------------------
    def _append(self, etype: str, actor: str, sha: str, /, **detail: Any) -> AuditEntry:
        prev = self._entries[-1].hash if self._entries else GENESIS
        seq, at = len(self._entries), float(self.now())
        e = AuditEntry(
            seq, at, etype, actor, sha, dict(detail), prev, _digest(seq, at, etype, actor, sha, dict(detail), prev)
        )
        self._entries.append(e)
        if self.audit_path is not None:
            with open(self.audit_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(e.as_record(), sort_keys=True) + "\n")
        return e

    def audit_entries(self) -> tuple[AuditEntry, ...]:
        return tuple(self._entries)

    def verify_audit(self) -> bool:
        return _chain_ok(self._entries)

    def _load(self, path: Path) -> None:
        if not path.exists():
            return
        entries = [AuditEntry(**json.loads(line)) for line in path.read_text(encoding="utf-8").splitlines() if line]
        if not _chain_ok(entries):
            raise AuditTampered("audit hash chain does not verify")
        for e in entries:
            self._replay(e)
        self._entries = entries

    def _replay(self, e: AuditEntry) -> None:
        d = e.detail
        if e.kind == "put":
            crit = d.get("criticality", REPRODUCIBLE)
            bc = d.get("boundary_class", "")
            self._loc[e.sha256] = Location(e.sha256, d["zone"], d["backend"], d["size"], d["kind"], crit, "none", bc)
            self._bclass[e.sha256] = bc
            if crit == IRREPLACEABLE:
                self._backup[e.sha256] = _Backup("pending")
        elif e.kind == "boundary_release":
            cur = self._spent.setdefault(d["run_id"], [0, 0])
            cur[0] += 1
            cur[1] += int(d["size"])
        elif e.kind == "move":
            self._loc[e.sha256] = replace(self._loc[e.sha256], backend=d["to"])
        elif e.kind == "delete" and d.get("area") != "backups":
            self._loc.pop(e.sha256, None)
            self._backup.pop(e.sha256, None)
            self._bclass.pop(e.sha256, None)
        elif e.kind == "backup_verified":
            self._backup[e.sha256] = _Backup("verified", d["backend"])
        elif e.kind == "backup_removed" and e.sha256 in self._backup:
            self._backup[e.sha256] = _Backup("pending")
        elif e.kind == "delete_proposed":
            self._proposals[d["proposal"]] = _Proposal(e.sha256, e.actor, d["reason"])
        elif e.kind == "delete_intent":
            self._proposals.pop(d.get("proposal", ""), None)

    # -- reads ---------------------------------------------------------------
    def backup_state(self, sha: str, *, check: bool = False) -> str:
        """none | pending | verified | stale. ``check=True`` re-hashes the backup copy."""
        rec = self._backup.get(sha)
        if rec is None:
            return "none"
        if rec.state == "verified" and check and not self._backup_ok(sha, rec):
            return "stale"
        return rec.state

    def _backup_ok(self, sha: str, rec: _Backup) -> bool:
        try:
            b = self.backends[rec.backend or ""]
            return b.exists(sha, area="backups") and sha256_of(b.get(sha, area="backups")) == sha
        except Exception:
            return False

    def location(self, sha: str) -> Location | None:
        loc = self._loc.get(sha)
        return None if loc is None else replace(loc, backup=self.backup_state(sha))

    def locations(self) -> tuple[Location, ...]:
        """Every registered object, sorted by hash (a read-only view)."""
        return tuple(replace(self._loc[sha], backup=self.backup_state(sha)) for sha in sorted(self._loc))

    def get(self, sha: str) -> bytes:
        loc = self._loc[sha]
        data = self.backends[loc.backend].get(sha)
        if sha256_of(data) != sha:
            raise CorruptObject(f"{sha} is corrupt in backend {loc.backend}")
        return data

    # -- writes --------------------------------------------------------------
    def put(
        self,
        data: bytes,
        *,
        zone: str,
        kind: str,
        actor: str,
        backend: str | None = None,
        meta: Mapping[str, str] | None = None,
        boundary_class: str | None = None,
        approval: BoundaryApproval | None = None,
    ) -> Location:
        """Store the primary copy. An irreplaceable object comes back with backup ``pending``.

        Default: the object stays inside our boundary. An external backend needs a
        known exportable ``boundary_class`` and a valid ``approval``; a restricted
        class is refused there always (``BoundaryViolation``).
        """
        if not actor.strip():
            raise ValueError("actor is required")
        if zone not in self.zones:
            raise ZoneKindError(f"unknown zone {zone}")
        z = self.zones[zone]
        if kind not in z.kinds:
            raise ZoneKindError(f"kind {kind!r} is not allowed in zone {zone}")
        sha = sha256_of(data)
        if sha in self._loc:
            if self._loc[sha].zone != zone:
                raise ZoneConflict(f"content already filed under zone {self._loc[sha].zone}")
            return self.location(sha)  # type: ignore[return-value]  # idempotent: never a second copy
        size = len(data)
        crit = self.classifier(zone, kind, meta or {})
        bc = normalize_class(boundary_class)
        if backend is not None and backend not in z.backends:
            raise ValueError(f"backend {backend} is not allowed for zone {zone}")
        if crit == IRREPLACEABLE and len(self.backends) < _MIN_BACKENDS_FOR_BACKUP:
            raise BackupUnavailable("an irreplaceable object needs a second backend for its backup")
        if not self._quota_ok(self._charges(zone, size, crit)):
            raise QuotaExceeded(f"zone {zone}: reserved minimum and overflow share are used")
        candidates = self._candidates(zone, backend, bc, approval, size)
        chosen = next((b for b in candidates if self._fits(b, size, crit, bc)), None)
        if chosen is None:
            if crit == IRREPLACEABLE and bc in RESTRICTED_CLASSES:
                raise BoundaryViolation(
                    f"{bc!r} data is irreplaceable and may never leave: no placement with a non-external backup"
                )
            raise CapacityExceeded("no backend has room (including room for the required backup)")
        if self._is_external(chosen):
            self._release(chosen, sha, bc, approval, size, "put")
        self.backends[chosen].put(sha, data)
        self._append(
            "put", actor, sha, zone=zone, backend=chosen, size=size, kind=kind, criticality=crit,
            meta=dict(meta or {}), boundary_class=bc,
        )  # fmt: skip
        self._loc[sha] = Location(sha, zone, chosen, size, kind, crit, "none", bc)
        self._bclass[sha] = bc
        if approval is not None:
            self._put_approval[sha] = approval
        if crit == IRREPLACEABLE:
            self._backup[sha] = _Backup("pending")
        return self.location(sha)  # type: ignore[return-value]

    # -- backups ---------------------------------------------------------------
    def backup(self, sha: str, *, actor: str, approval: BoundaryApproval | None = None) -> str:
        """Copy to the opposite backend's backups area and verify sha256. Returns the new state.

        A backup onto an external backend is a write that leaves our boundary: it
        needs the same class and approval (the one given to ``put`` is reused when
        none is passed). A restricted object is only ever backed up to a
        non-external backend; if none exists the backup is refused, never skipped.
        """
        if not actor.strip():
            raise ValueError("actor is required")
        loc = self._loc[sha]
        rec = self._backup.get(sha)
        if rec is None:
            return "none"
        state = self.backup_state(sha, check=True)
        if state == "verified":
            return state
        bc = self._bclass.get(sha, "")
        opp = self._backup_target(loc.backend, bc)
        if opp is None:
            if bc in RESTRICTED_CLASSES:
                raise BoundaryViolation(f"{bc!r} backup refused: no non-external backend to hold it")
            raise BackupUnavailable("no opposite backend")
        dst = self.backends[opp]
        if self._is_external(opp):
            self._release(opp, sha, bc, approval or self._put_approval.get(sha), loc.size, "backup")
        try:
            data = self.backends[loc.backend].get(sha)
            if sha256_of(data) != sha:
                raise CorruptObject("primary is corrupt; refusing to back up a bad copy")
            if state == "stale":
                intent = self._append("backup_delete_intent", actor, sha, backend=rec.backend)
                self.backends[rec.backend or opp].delete(sha, audit_ref=intent.hash, area="backups")
            dst.put(sha, data, area="backups")
            if sha256_of(dst.get(sha, area="backups")) != sha:
                raise CorruptObject("backup copy did not verify after write")
        except Exception as exc:
            self._append("backup_failed", actor, sha, error=type(exc).__name__)
            raise BackupFailed(f"backup not verified: {type(exc).__name__}") from exc
        self._append("backup_verified", actor, sha, backend=opp)
        self._backup[sha] = _Backup("verified", opp)
        return "verified"

    def backup_pending(self, *, actor: str, approval: BoundaryApproval | None = None) -> dict[str, str]:
        """Try every object whose backup is not verified; failures are reported, not raised."""
        out: dict[str, str] = {}
        for sha in sorted(self._backup):
            if self.backup_state(sha, check=True) == "verified":
                continue
            try:
                out[sha] = self.backup(sha, actor=actor, approval=approval)
            except BackupFailed as exc:
                out[sha] = f"failed: {exc}"
            except (BoundaryViolation, BackupUnavailable) as exc:  # reported, never silently skipped
                out[sha] = f"refused: {exc}"
        return out

    def _drop_backup_copy(self, sha: str, *, actor: str, then_pending: bool) -> None:
        rec = self._backup.get(sha)
        if rec is None or rec.backend is None:
            return
        intent = self._append("backup_delete_intent", actor, sha, backend=rec.backend)
        self.backends[rec.backend].delete(sha, audit_ref=intent.hash, area="backups")
        self._append("delete", actor, sha, intent=intent.hash, area="backups")
        if then_pending:
            self._append("backup_removed", actor, sha)
            self._backup[sha] = _Backup("pending")
        else:
            self._backup.pop(sha, None)

    def restore(self, sha: str, *, proposer: str, reason: str, approver: str | None = None) -> Location:
        """Copy the primary back from its verified backup, re-hash, record it.

        A healthy primary is only replaced with an approver other than the proposer.
        """
        if not proposer.strip() or not reason.strip():
            raise ValueError("proposer and reason are required")
        loc = self._loc[sha]
        rec = self._backup.get(sha)
        if rec is None or rec.state != "verified" or self.backup_state(sha, check=True) != "verified":
            raise RestoreFailed("no verified backup to restore from")
        prim = self.backends[loc.backend]
        bc = self._bclass.get(sha, "")
        if self._is_external(loc.backend) and (bc in RESTRICTED_CLASSES or bc not in EXPORTABLE_CLASSES):
            raise BoundaryViolation(f"restore onto external backend refused: class {bc!r} may not live there")
        try:
            healthy = prim.exists(sha) and sha256_of(prim.get(sha)) == sha
        except Exception:
            healthy = False
        if healthy and (not approver or not approver.strip() or approver == proposer):
            raise PermissionError("primary is healthy: restore needs an approver other than the proposer")
        src = self.backends[rec.backend or ""]
        data = src.get(sha, area="backups")
        if sha256_of(data) != sha:
            raise RestoreFailed("backup copy is corrupt")
        intent = self._append("restore_intent", proposer, sha, backend=loc.backend, healthy=healthy, reason=reason)
        try:
            prim.delete(sha, audit_ref=intent.hash)
            prim.put(sha, data)
            if sha256_of(prim.get(sha)) != sha:
                raise CorruptObject("restored copy did not verify")
        except Exception as exc:
            self._append("restore_failed", proposer, sha, error=type(exc).__name__)
            raise RestoreFailed(f"restore failed: {type(exc).__name__}") from exc
        self._append("restore", proposer, sha, backend=loc.backend, approver=approver or "")
        return self.location(sha)  # type: ignore[return-value]

    def snapshot_registry(
        self, *, actor: str, audit_home: str = "local", approval: BoundaryApproval | None = None
    ) -> Location:
        """Store the audit log (the placement registry, replayable) in the backups zone.

        It goes to the backend OPPOSITE ``audit_home`` (where the live log file sits).
        On an external backend it needs ``approval`` (class ``registry_snapshot``) and is
        refused while any restricted object is registered, because the log describes it.
        """
        opp = self._opposite(audit_home)
        if opp is None:
            raise BackupUnavailable("no opposite backend for the registry snapshot")
        if self._is_external(opp) and any(c in RESTRICTED_CLASSES for c in self._bclass.values()):
            raise BoundaryViolation("registry snapshot refused: the log describes restricted objects")
        blob = ("\n".join(json.dumps(e.as_record(), sort_keys=True) for e in self._entries) + "\n").encode()
        return self.put(
            blob,
            zone="backups",
            kind="backup",
            actor=actor,
            backend=opp,
            meta={"registry_snapshot": str(len(self._entries))},
            boundary_class="registry_snapshot",
            approval=approval,
        )

    def move(
        self,
        sha: str,
        to_backend: str,
        *,
        proposer: str,
        approver: str,
        reason: str,
        approval: BoundaryApproval | None = None,
    ) -> Location:
        """Copy, verify, record the new location, and only then delete the old copy.

        A move onto an external backend is a put and goes through the same guard.
        """
        if not proposer.strip() or not approver.strip() or not reason.strip():
            raise ValueError("proposer, approver and reason are required")
        if approver == proposer:
            raise PermissionError("approver must differ from proposer")
        loc = self._loc[sha]
        if to_backend == loc.backend:
            raise ValueError("object is already in that backend")
        if to_backend not in self.zones[loc.zone].backends:
            raise ValueError(f"backend {to_backend} is not allowed for zone {loc.zone}")
        src, dst = self.backends[loc.backend], self.backends[to_backend]
        if self._is_external(to_backend):
            self._release(to_backend, sha, self._bclass.get(sha, ""), approval, loc.size, "move")
        copied = False
        try:
            data = src.get(sha)
            if sha256_of(data) != sha:
                raise CorruptObject("source copy is corrupt; refusing to propagate it")
            if not dst.exists(sha):
                if not self._room(to_backend, loc.size):
                    raise CapacityExceeded("target backend is full")
                dst.put(sha, data)
                copied = True
            if sha256_of(dst.get(sha)) != sha:
                raise CorruptObject("copy did not verify after write")
        except Exception as exc:
            abort = self._append("move_aborted", proposer, sha, to=to_backend, error=type(exc).__name__)
            if copied:
                with contextlib.suppress(Exception):  # best effort; the original is intact
                    dst.delete(sha, audit_ref=abort.hash)
            raise MoveFailed(f"move aborted, original untouched: {type(exc).__name__}") from exc
        self._append("move", proposer, sha, **{"from": loc.backend, "to": to_backend}, approver=approver, reason=reason)
        new = replace(loc, backend=to_backend)
        self._loc[sha] = new
        try:
            self._remove(src, sha, actor=approver)
            rec = self._backup.get(sha)
            if rec is not None and rec.backend == to_backend:
                # the backup would now sit beside its primary: re-home it (state -> pending)
                self._drop_backup_copy(sha, actor=approver, then_pending=True)
        except Exception as exc:
            raise OrphanCopy("moved and recorded, but cleanup of the old copy did not finish") from exc
        return self.location(sha)  # type: ignore[return-value]

    def _remove(self, backend: Backend, sha: str, *, actor: str, proposal: str = "") -> None:
        intent = self._append("delete_intent", actor, sha, proposal=proposal)
        backend.delete(sha, audit_ref=intent.hash)
        self._append("delete", actor, sha, intent=intent.hash, proposal=proposal)

    def propose_delete(self, sha: str, *, proposer: str, reason: str) -> str:
        if not proposer.strip() or not reason.strip():
            raise ValueError("proposer and reason are required")
        if sha not in self._loc:
            raise KeyError(sha)
        pid = f"del-{len(self._entries)}"
        self._append("delete_proposed", proposer, sha, proposal=pid, reason=reason)
        self._proposals[pid] = _Proposal(sha, proposer, reason)
        return pid

    def approve_delete(self, proposal_id: str, *, approver: str) -> None:
        prop = self._proposals[proposal_id]
        if not approver.strip() or approver == prop.proposer:
            raise PermissionError("approver must be someone other than the proposer")
        loc = self._loc[prop.sha256]
        rec = self._backup.get(prop.sha256)
        self._remove(self.backends[loc.backend], prop.sha256, actor=approver, proposal=proposal_id)
        self._loc.pop(prop.sha256, None)
        self._backup.pop(prop.sha256, None)
        self._proposals.pop(proposal_id, None)
        if rec is not None and rec.backend is not None:  # the backup copy goes with its object
            intent = self._append("backup_delete_intent", approver, prop.sha256, backend=rec.backend)
            self.backends[rec.backend].delete(prop.sha256, audit_ref=intent.hash, area="backups")
            self._append("delete", approver, prop.sha256, intent=intent.hash, area="backups")

    # -- verification --------------------------------------------------------
    def verify(self) -> VerifyReport:
        """Re-hash every located object and backup. Reports; never repairs."""
        missing: list[str] = []
        corrupt: list[str] = []
        no_backup: list[str] = []
        for sha, loc in sorted(self._loc.items()):
            b = self.backends[loc.backend]
            try:
                if not b.exists(sha):
                    missing.append(sha)
                elif sha256_of(b.get(sha)) != sha:
                    corrupt.append(sha)
            except Exception:
                corrupt.append(sha)
            if loc.criticality == IRREPLACEABLE and self.backup_state(sha, check=True) != "verified":
                no_backup.append(sha)
        n = len(self._loc)
        return VerifyReport(
            n, n - len(missing) - len(corrupt), tuple(missing), tuple(corrupt), self.verify_audit(), tuple(no_backup)
        )
