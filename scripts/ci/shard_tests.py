"""Split the pytest suite into N deterministic shards, and prove none was lost.

Why this exists (2026-12-04): the hosted ``test`` job of ``tests.yml`` ran the whole
suite in one job and hit the 60-minute job timeout at 27% (Python 3.12) and 21%
(Python 3.11) in run 47250410883, so the 70% coverage gate after it never ran.
The owner chose to shard the suite across parallel jobs rather than raise the
timeout.

Two halves, one module:

* **A pytest plugin** (``python -m pytest -p scripts.ci.shard_tests --shard-count N
  --shard-index I``). Every shard collects the WHOLE tree exactly as an unsharded
  run would — same ``testpaths``, ``python_files``, ``-m`` expression, conftest
  ``collect_ignore`` — and then deselects the items whose file is not in shard I.
  Partitioning after pytest's own collection is the point: a sharder that globbed
  for ``test_*.py`` itself could drop a file pytest collects or force-collect one
  pytest ignores, and nothing would notice. Each shard writes a manifest of what
  it collected and what it kept.

* **A verifier** (``python scripts/ci/shard_tests.py --verify DIR --shards N``),
  run by the job that combines coverage. It refuses unless there are exactly N
  manifests, every shard saw the same collected set, the kept sets are disjoint,
  and their union is the collected set — so a lost shard or a lost file is a
  failure, never a quietly lower coverage figure.

Assignment is by FILE, greedy longest-processing-time on durations measured from a
real hosted run (``scripts/ci/test_durations.json``); a file with no measurement
weighs the measured mean. Ties and order are broken by path, so the assignment is
the same on every runner and every Python. No new dependency: stdlib only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DURATIONS = REPO_ROOT / "scripts" / "ci" / "test_durations.json"
MANIFEST_VERSION = 1

#: Weight of a file with no recorded duration when the durations file gives none.
FALLBACK_DEFAULT_SECONDS = 2.0


# ── pure assignment ──────────────────────────────────────────────────────────


def load_durations(path: Path | None = None) -> tuple[dict[str, float], float]:
    """Return ``(seconds_by_file, default_seconds)`` from a durations file.

    A missing file is not an error: every file then weighs the same and the
    assignment degrades to round-robin by path, which is still deterministic and
    still exhaustive. A malformed file IS an error, because a silently ignored
    durations file would hide that the balance it was meant to give is gone.
    """
    path = DEFAULT_DURATIONS if path is None else path
    if not path.exists():
        return {}, FALLBACK_DEFAULT_SECONDS
    doc = json.loads(path.read_text(encoding="utf-8"))
    raw = doc.get("durations")
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: no 'durations' object")
    durations: dict[str, float] = {}
    for name, value in raw.items():
        seconds = float(value)
        if not seconds >= 0:  # also refuses NaN
            raise ValueError(f"{path}: {name} has a negative or non-numeric duration")
        durations[str(name)] = seconds
    default = float(doc.get("default_seconds", FALLBACK_DEFAULT_SECONDS))
    if not default > 0:
        raise ValueError(f"{path}: default_seconds must be positive")
    return durations, default


def partition(
    files: Iterable[str],
    shards: int,
    durations: Mapping[str, float] | None = None,
    default_seconds: float = FALLBACK_DEFAULT_SECONDS,
) -> list[list[str]]:
    """Assign every file to exactly one of ``shards`` shards.

    Greedy LPT: heaviest file first into the currently lightest shard; equal
    weights are ordered by path and equal loads by shard index, so the result
    depends only on the inputs. Each returned shard is sorted by path.
    """
    if shards < 1:
        raise ValueError("shards must be at least 1")
    durations = durations or {}
    unique = sorted(set(files))
    weighted = sorted(unique, key=lambda f: (-durations.get(f, default_seconds), f))
    loads = [0.0] * shards
    out: list[list[str]] = [[] for _ in range(shards)]
    for name in weighted:
        target = min(range(shards), key=lambda i: (loads[i], i))
        out[target].append(name)
        loads[target] += durations.get(name, default_seconds)
    return [sorted(s) for s in out]


def shard_loads(
    assignment: Sequence[Sequence[str]],
    durations: Mapping[str, float],
    default_seconds: float,
) -> list[float]:
    return [sum(durations.get(f, default_seconds) for f in s) for s in assignment]


# ── verification ─────────────────────────────────────────────────────────────


def verify_manifests(manifests: Sequence[Mapping], shards: int) -> list[str]:
    """Return every reason the shard manifests do not add up to one full run."""
    errors: list[str] = []
    if len(manifests) != shards:
        errors.append(f"expected {shards} shard manifests, found {len(manifests)}")
    by_index: dict[int, Mapping] = {}
    for m in manifests:
        idx = m.get("shard_index")
        if m.get("shard_count") != shards:
            errors.append(f"manifest for shard {idx} says shard_count={m.get('shard_count')}")
        if idx in by_index:
            errors.append(f"shard {idx} reported twice")
        by_index[idx] = m
    unfinished = sorted(i for i, m in by_index.items() if m.get("completed") is not True)
    for idx in unfinished:
        # The manifest is written at collection; `completed` only at session end. A
        # shard cancelled by the job timeout leaves the first without the second, and
        # its coverage data covers only the tests it reached.
        errors.append(f"shard {idx} did not finish its session (cancelled or crashed): its files are UNMEASURED")
    missing = sorted(set(range(shards)) - set(by_index))
    if missing:
        errors.append(f"no manifest for shard(s) {missing}: that part of the suite is UNMEASURED")
    if not by_index:
        return errors

    totals = {json.dumps(sorted(m.get("files_total", []))) for m in by_index.values()}
    if len(totals) != 1:
        errors.append("shards collected different file sets; the partition is not of one suite")
    item_totals = {m.get("items_total") for m in by_index.values()}
    if len(item_totals) != 1:
        errors.append(f"shards collected different item counts: {sorted(map(str, item_totals))}")

    weights = {m.get("durations_sha256") for m in by_index.values()}
    if len(weights) != 1:
        errors.append("shards balanced on different durations files, so their partitions disagree")

    full = set(next(iter(by_index.values())).get("files_total", []))
    seen: dict[str, int] = {}
    for idx, m in sorted(by_index.items(), key=lambda kv: kv[0]):
        for f in m.get("files_selected", []):
            if f in seen:
                errors.append(f"{f} ran in shard {seen[f]} and shard {idx}")
            seen[f] = idx
    lost = sorted(full - set(seen))
    extra = sorted(set(seen) - full)
    if lost and not missing:
        errors.append(f"{len(lost)} collected file(s) ran in no shard, e.g. {lost[:5]}")
    if extra:
        errors.append(f"{len(extra)} file(s) ran that no shard collected, e.g. {extra[:5]}")
    if not missing and len(item_totals) == 1:
        selected = sum(int(m.get("items_selected", 0)) for m in by_index.values())
        total = int(next(iter(item_totals)) or 0)
        if selected != total:
            errors.append(f"shards ran {selected} items between them; the suite has {total}")
    return errors


def load_manifests(directory: Path) -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(directory.rglob("shard-manifest-*.json"))]


# ── pytest plugin ────────────────────────────────────────────────────────────


def pytest_addoption(parser) -> None:  # pragma: no cover - exercised in a subprocess
    group = parser.getgroup("shard", "deterministic suite sharding (scripts/ci/shard_tests.py)")
    group.addoption("--shard-count", type=int, default=None, help="number of shards")
    group.addoption("--shard-index", type=int, default=None, help="this shard, 0-based")
    group.addoption("--shard-manifest", default=None, help="write this shard's manifest here")
    group.addoption(
        "--shard-durations",
        default=str(DEFAULT_DURATIONS),
        help="per-file durations JSON used to balance the shards",
    )


def _item_file(item, rootpath: Path) -> str:
    path = Path(str(item.path))
    try:
        return path.resolve().relative_to(rootpath.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def pytest_collection_modifyitems(session, config, items) -> None:  # pragma: no cover
    count = config.getoption("--shard-count")
    index = config.getoption("--shard-index")
    if count is None and index is None:
        return
    if count is None or index is None or not 0 <= index < count:
        raise SystemExit(f"--shard-count/--shard-index invalid: count={count} index={index}")
    durations_path = Path(config.getoption("--shard-durations"))
    durations, default = load_durations(durations_path)
    rootpath = Path(str(config.rootpath))
    files_of = [_item_file(item, rootpath) for item in items]
    assignment = partition(files_of, count, durations, default)
    mine = set(assignment[index])
    keep, drop = [], []
    for item, name in zip(items, files_of, strict=True):
        (keep if name in mine else drop).append(item)
    if drop:
        config.hook.pytest_deselected(items=drop)
    manifest = {
        "version": MANIFEST_VERSION,
        "shard_index": index,
        "shard_count": count,
        "items_total": len(items),
        "items_selected": len(keep),
        "files_total": sorted(set(files_of)),
        "files_selected": sorted(mine & set(files_of)),
        "durations_sha256": (
            hashlib.sha256(durations_path.read_bytes()).hexdigest() if durations_path.exists() else None
        ),
        "nodeids_sha256": hashlib.sha256("\n".join(sorted(i.nodeid for i in items)).encode()).hexdigest(),
        "completed": False,
    }
    items[:] = keep
    out = config.getoption("--shard-manifest")
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")


def pytest_sessionfinish(session, exitstatus) -> None:  # pragma: no cover - exercised in a subprocess
    """Mark the manifest complete. Never reached when the job is cancelled mid-run."""
    out = session.config.getoption("--shard-manifest", default=None)
    if not out or not Path(out).exists():
        return
    manifest = json.loads(Path(out).read_text(encoding="utf-8"))
    manifest["completed"] = True
    manifest["exitstatus"] = int(exitstatus)
    Path(out).write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")


pytest_collection_modifyitems.trylast = True  # after `-m` has deselected


# ── CLI ──────────────────────────────────────────────────────────────────────


def _cli(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--shards", type=int, required=True)
    ap.add_argument("--verify", type=Path, help="directory holding shard-manifest-*.json")
    ap.add_argument("--plan", action="store_true", help="print the expected load per shard")
    ap.add_argument("--durations", type=Path, default=DEFAULT_DURATIONS)
    args = ap.parse_args(argv)

    if args.verify is not None:
        manifests = load_manifests(args.verify)
        errors = verify_manifests(manifests, args.shards)
        if errors:
            for e in errors:
                print(f"shard verification FAILED: {e}", file=sys.stderr)
            return 1
        total = manifests[0]["items_total"]
        print(
            f"{args.shards} shards ran {total} items over {len(manifests[0]['files_total'])} files; none lost, none twice"
        )
        return 0

    if args.plan:
        durations, default = load_durations(args.durations)
        files = sorted(p.relative_to(REPO_ROOT).as_posix() for p in (REPO_ROOT / "tests").rglob("test_*.py"))
        plan = partition(files, args.shards, durations, default)
        for i, (s, load) in enumerate(zip(plan, shard_loads(plan, durations, default), strict=True)):
            print(f"shard {i}: {len(s):4d} files, ~{load / 60:6.1f} min expected")
        return 0
    ap.error("give --verify DIR or --plan")
    return 2


if __name__ == "__main__":
    raise SystemExit(_cli())
