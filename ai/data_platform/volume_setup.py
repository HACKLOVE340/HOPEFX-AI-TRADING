# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Lay out the owner's vault volume on locations A and B, and check it afterwards.

Dry run by default: :func:`setup` reports what it would do and writes nothing
unless ``apply=True``. It refuses system paths, relative paths, the home
directory itself and any path inside this repository; it checks each root is a
mount point (a warning when not, because the data would land on the parent
filesystem), that A and B are on different devices (a warning when they share
one: one disk failure would then take the primary and its backup), and that
each root's device has the free space its planned capacity claims (an error).

On ``apply`` it writes, under each root, ``hopefx-vault/`` with ``store/objects``
and ``store/backups`` (mode 0700), the plan as ``vault-config.json`` and a
``vault-manifest.json`` holding its sha256 (mode 0600). :func:`verify` re-reads
both and checks modes, the manifest hash, devices and free space. It never
repairs. ``os.stat``, ``os.statvfs`` and ``os.path.ismount`` are injected so the
checks are testable without real disks. Nothing here touches the network.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat as _stat
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ai.data_platform.volume import VolumePlan, format_size

VAULT_DIR = "hopefx-vault"
CONFIG_NAME = "vault-config.json"
MANIFEST_NAME = "vault-manifest.json"
LAYOUT: tuple[str, ...] = ("", "store", "store/objects", "store/backups")
DIR_MODE = 0o700
FILE_MODE = 0o600
REPO_ROOT = Path(__file__).resolve().parents[2]
_SYSTEM = ("/bin", "/boot", "/dev", "/etc", "/lib", "/lib32", "/lib64", "/proc", "/root", "/run", "/sbin",
           "/sys", "/usr", "/var", "/System", "/Library", "/Applications", "/private/etc",
           "C:\\Windows", "C:\\Program Files")  # fmt: skip


def path_problems(path: str) -> list[str]:
    """Why this path may not hold the vault (empty when it may)."""
    p = Path(path)
    if not p.is_absolute():
        return [f"{path}: not an absolute path"]
    resolved = p.resolve()
    out = []
    if resolved == Path(resolved.anchor):
        out.append(f"{path}: a filesystem root is not a vault root")
    if any(resolved == Path(s) or Path(s) in resolved.parents for s in _SYSTEM):
        out.append(f"{path}: a system path is refused")
    if resolved == Path.home().resolve():
        out.append(f"{path}: the home directory itself is refused; use a dedicated volume or subdirectory")
    if resolved == REPO_ROOT or REPO_ROOT in resolved.parents:
        out.append(f"{path}: inside the repository; vault data must never be near git")
    return out


@dataclass
class SetupResult:
    applied: bool = False
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _free_bytes(statvfs_fn: Callable[[Any], Any], path: Path) -> int:
    st = statvfs_fn(str(path))
    return int(st.f_bavail) * int(st.f_frsize)


def _device_checks(
    roots: dict[str, list[Path]],
    stat_fn: Callable[[Any], Any],
    ismount_fn: Callable[[Any], bool],
    result: SetupResult,
) -> None:
    devs: dict[str, set[int]] = {}
    for loc, paths in roots.items():
        for p in paths:
            if not p.is_dir():
                result.errors.append(f"location {loc}: {p} does not exist or is not a directory (mount it first)")
                continue
            if not ismount_fn(str(p)):
                result.warnings.append(
                    f"location {loc}: {p} is not a mount point; data would land on its parent filesystem"
                )
            devs.setdefault(loc, set()).add(int(stat_fn(str(p)).st_dev))
    if devs.get("A") and devs.get("B") and devs["A"] & devs["B"]:
        result.warnings.append(
            "locations A and B are on the same device: one disk failure would take a primary and its backup"
        )


def setup(
    plan: VolumePlan,
    *,
    apply: bool = False,
    stat_fn: Callable[[Any], Any] = os.stat,
    statvfs_fn: Callable[[Any], Any] = os.statvfs,
    ismount_fn: Callable[[Any], bool] = os.path.ismount,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> SetupResult:
    result = SetupResult()
    try:
        result.warnings += plan.validate()
    except ValueError as exc:
        result.errors.append(str(exc))
        return result
    roots = {loc.name: [Path(r.path) for r in loc.roots] for loc in plan.internal()}
    for loc in plan.internal():
        for r in loc.roots:
            result.errors += path_problems(r.path)
    if result.errors:
        return result
    _device_checks(roots, stat_fn, ismount_fn, result)
    for loc in plan.internal():
        for r in loc.roots:
            p = Path(r.path)
            if not p.is_dir():
                continue
            existing = p / VAULT_DIR
            free = _free_bytes(statvfs_fn, p)
            if free < r.capacity_bytes and not existing.exists():
                result.errors.append(
                    f"location {loc.name}: {p} has {format_size(free)} free, "
                    f"the plan claims {format_size(r.capacity_bytes)}"
                )
            for sub in LAYOUT:
                result.actions.append(f"mkdir 0700 {p / VAULT_DIR / sub}")
            result.actions.append(f"write 0600 {p / VAULT_DIR / CONFIG_NAME} and {MANIFEST_NAME}")
    if not apply or result.errors:
        return result
    config = json.dumps({"version": 1, **plan.as_dict()}, indent=1, sort_keys=True).encode() + b"\n"
    manifest = {
        "version": 1,
        "config_sha256": hashlib.sha256(config).hexdigest(),
        "layout": list(LAYOUT),
        "created_at": now().isoformat(),
        "written_by": "scripts/vault_volume_setup.py",
    }
    for paths in roots.values():
        for p in paths:
            base = p / VAULT_DIR
            for sub in LAYOUT:
                d = base / sub if sub else base
                d.mkdir(parents=True, exist_ok=True)
                os.chmod(d, DIR_MODE)
            for name, body in ((CONFIG_NAME, config), (MANIFEST_NAME, json.dumps(manifest, indent=1).encode())):
                f = base / name
                tmp = base / f".{name}.tmp"
                fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, FILE_MODE)
                with os.fdopen(fd, "wb") as fh:
                    fh.write(body)
                os.chmod(tmp, FILE_MODE)
                os.replace(tmp, f)
    result.applied = True
    return result


@dataclass
class VerifyResult:
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def verify(
    *,
    plan_roots: Sequence[str],
    stat_fn: Callable[[Any], Any] = os.stat,
    statvfs_fn: Callable[[Any], Any] = os.statvfs,
    ismount_fn: Callable[[Any], bool] = os.path.ismount,
) -> VerifyResult:
    """Re-read each root's config and manifest; check modes, hash, devices and free space. Never repairs."""
    out = VerifyResult()
    configs: dict[str, bytes] = {}
    for root in plan_roots:
        base = Path(root) / VAULT_DIR
        if not base.is_dir():
            out.problems.append(f"{root}: no {VAULT_DIR} layout (run scripts/vault_volume_setup.py --apply)")
            continue
        for sub in LAYOUT:
            d = base / sub if sub else base
            if not d.is_dir():
                out.problems.append(f"{d}: missing")
                continue
            mode = _stat.S_IMODE(os.stat(d).st_mode)
            if mode != DIR_MODE:
                out.problems.append(f"{d}: mode {oct(mode)}, expected 0o700")
        try:
            cfg = (base / CONFIG_NAME).read_bytes()
            man = json.loads((base / MANIFEST_NAME).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            out.problems.append(f"{base}: config/manifest unreadable: {type(exc).__name__}")
            continue
        for name in (CONFIG_NAME, MANIFEST_NAME):
            mode = _stat.S_IMODE(os.stat(base / name).st_mode)
            if mode != FILE_MODE:
                out.problems.append(f"{base / name}: mode {oct(mode)}, expected 0o600")
        if hashlib.sha256(cfg).hexdigest() != man.get("config_sha256"):
            out.problems.append(f"{base / CONFIG_NAME}: does not match its manifest hash (changed after setup)")
        configs[root] = cfg
    if len(set(configs.values())) > 1:
        out.problems.append("the roots carry different configs")
    if configs:
        doc = json.loads(next(iter(configs.values())))
        roots = {
            loc["name"]: [Path(r["path"]) for r in loc["roots"]] for loc in doc["locations"] if not loc["external"]
        }
        tmp = SetupResult()
        _device_checks(roots, stat_fn, ismount_fn, tmp)
        out.problems += tmp.errors
        out.warnings += tmp.warnings
        for loc in doc["locations"]:
            for r in loc["roots"]:
                if Path(r["path"]).is_dir():
                    out.warnings.append(f"{r['path']}: {format_size(_free_bytes(statvfs_fn, Path(r['path'])))} free")
    return out
