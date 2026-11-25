# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Owner-controlled local CI: run the ci.yml jobs here and keep tamper-evident evidence.

    python scripts/local_ci.py                  # full profile, writes an evidence record
    python scripts/local_ci.py --profile fast   # lint/compile/register checks, no record
    python scripts/local_ci.py --profile mutation   # opt-in, slow: mutmut on MUTATION_TARGETS, records
    LOCAL_CI_POSTGRES_URL=postgresql://u@127.0.0.1:5432/postgres python scripts/local_ci.py
    python scripts/local_ci.py --setup          # create .local_ci/venvs/py3.X for 3.11/3.12
    python scripts/local_ci.py --verify         # verify the evidence hash chain
    python scripts/local_ci.py --install-hook   # opt-in git pre-push hook (fast profile)

## Why this exists

GitHub Actions cannot run while the owner's billing is blocked, so no hosted CI
run exists to cite. This reproduces the jobs ``.github/workflows/ci.yml`` runs on
the interpreters present on this machine and writes what happened to
``docs/audit/evidence/local-ci/<commit>.json``.

## Rules it keeps

* A job is PASSED only when it ran and exited 0. A job that could not run (no
  interpreter dependencies, tool missing, timeout, pytest exit 2-5) is
  UNMEASURED, never passed. The overall verdict is PASSED only if every job is.
* A dirty working tree is refused: evidence names a commit, so the tree must
  BE that commit. A tree a job dirtied while running is recorded as a finding.
* Records form a sha256 hash chain through ``INDEX.jsonl`` (append-only). Each
  record names the previous record's hash; each index line hashes the previous
  line. ``--verify`` recomputes both and reports any edit, deletion or reorder.
* ``LOCAL_CI_SIGNING_KEY`` (no default) adds an HMAC-SHA256 signature. Without
  it the record says ``unsigned`` — a hash chain detects edits but anyone with
  write access can rebuild one, so an unsigned record is self-attested.

It is not GitHub CI: no redis service, no coverage floors, no mypy, pylint,
trivy, playwright or image builds. Those are listed as ``not_reproduced`` in each
record. The Postgres-marked tests run only when ``LOCAL_CI_POSTGRES_URL`` names a
server; without it the ``postgres-tests`` job is UNMEASURED, never passed.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import logging
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import time
import xml.etree.ElementTree as ET  # nosec B405 - parses junit files this script wrote
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

try:
    from scripts.git_env import scrubbed_env
except ImportError:  # run as `python scripts/<name>.py`: sys.path[0] is scripts/, not the repo root
    from git_env import scrubbed_env  # type: ignore[no-redef]

REPO = Path(__file__).resolve().parent.parent
EVIDENCE_DIR = Path("docs") / "audit" / "evidence" / "local-ci"
INDEX_NAME = "INDEX.jsonl"
WORK_DIR = Path(".local_ci")
_log = logging.getLogger(__name__)
SCHEMA = "hopefx.local-ci/1"
GENESIS = "0" * 64
LOG_TAIL = 4000

PASSED = "PASSED"
FAILED = "FAILED"
UNMEASURED = "UNMEASURED"

INTERPRETERS = ("3.11", "3.12", "3.13")

# ci.yml `test` job environment, minus the postgres/redis services this host lacks.
CI_ENV = {
    "CONFIG_ENCRYPTION_KEY": "a" * 64,  # pragma: allowlist secret
    "CONFIG_SALT": "b" * 32,  # pragma: allowlist secret
    "SECURITY_JWT_SECRET": "ci-test-secret-key-minimum-32-characters-long",  # pragma: allowlist secret
    "ENVIRONMENT": "testing",
    "OANDA_API_KEY": "ci-placeholder",  # pragma: allowlist secret
    "OANDA_ACCOUNT_ID": "ci-placeholder",
    "OANDA_PRACTICE": "true",
    "INITIAL_BALANCE": "100000",
    "ML_MIN_TRADE_PROB": "0.58",
    "STRATEGY_MIN_BARS": "100",
    "STRATEGY_TICKS_PER_BAR": "10",
    "FIX_CONFIG_FILE": "fix.cfg",
    "PYTHONDONTWRITEBYTECODE": "1",
}

# Register / ratchet checks that pre-commit and ci.yml run (`--check` mode).
CHECKS = (
    ("docs-registry", ["scripts/docs_registry.py", "--check"]),
    ("docs-freshness", ["scripts/docs_freshness.py", "--check"]),
    ("gate-evidence", ["scripts/gate_evidence.py", "--check"]),
    ("doc-metrics", ["scripts/doc_metrics.py", "--check"]),
    ("correction-register", ["scripts/correction_register.py", "--check"]),
    ("frontend-colour-ratchet", ["scripts/frontend_colour_ratchet.py", "--check"]),
    ("frontend-size-ratchet", ["scripts/frontend_size_ratchet.py", "--check"]),
    ("frontend-page-shell-ratchet", ["scripts/frontend_page_shell_ratchet.py", "--check"]),
    ("frontend-emoji-ratchet", ["scripts/frontend_emoji_ratchet.py", "--check"]),
    ("ai-platform-catalogue", ["scripts/ai_platform_catalogue.py", "--check"]),
    ("model-provenance-ratchet", ["scripts/model_provenance_report.py", "--check"]),
    ("schema-migration-check", ["scripts/schema_migration_check.py", "--check"]),
    ("spatial-capabilities", ["scripts/spatial_capabilities.py", "--check"]),
    ("aos-conformance", ["scripts/aos_conformance.py", "--check"]),
    ("ai-domain-capabilities", ["scripts/ai_domain_capabilities.py", "--check"]),
    ("ai-capability-crosswalk", ["scripts/ai_capability_crosswalk.py", "--check"]),
    ("invariant-coverage", ["scripts/invariant_coverage.py"]),
    ("verify-skill-claims", ["scripts/verify_skill_claims.py"]),
)

# Real pickletools scan (ai.supply_chain.scan_directory) over the two trees that
# hold every committed model artifact (CLAUDE.md: "ml/saved_models/", "ml/rl_models/").
# Never unpickles; UNMEASURED if ai.supply_chain cannot even be imported, FAILED if
# a denylisted callable is found, PASSED otherwise -- see execute()'s special case below.
SUPPLY_CHAIN_SCAN_CODE = (
    "import sys\n"
    "try:\n"
    "    from ai.supply_chain import scan_directory\n"
    "except Exception as e:\n"
    "    print('UNMEASURED: could not import ai.supply_chain:', e)\n"
    "    sys.exit(2)\n"
    "rows = []\n"
    "for root in ('ml/saved_models', 'ml/rl_models'):\n"
    "    rows += scan_directory(root, suffixes=('.pkl', '.pickle', '.joblib'))\n"
    "if not rows:\n"
    "    print('UNMEASURED: 0 artifacts found -- the scan target moved or is empty, not clean')\n"
    "    sys.exit(2)\n"
    "dangerous = sum(len(r.dangerous) for r in rows)\n"
    "partial = sum(1 for r in rows if not r.clean)\n"
    "print(f'files={len(rows)} dangerous={dangerous} partly_scannable={partial}')\n"
    "for r in rows:\n"
    "    for f in r.dangerous:\n"
    "        print(f'DANGEROUS {r.path}: {f.module}.{f.name}')\n"
    "sys.exit(1 if dangerous else 0)\n"
)

# Postgres-marked tests: they skip loudly without a server, so the job only counts
# as PASSED when they ran against one (HOPEFX_REQUIRE_POSTGRES=1, no skips).
POSTGRES_URL_ENV = "LOCAL_CI_POSTGRES_URL"
# The tests themselves read TEST_POSTGRES_URL / HOPEFX_TEST_PG_URL, so either enables the job too.
POSTGRES_URL_ENVS = (POSTGRES_URL_ENV, "TEST_POSTGRES_URL", "HOPEFX_TEST_PG_URL")
POSTGRES_TESTS = (
    "tests/unit/test_boolean_server_defaults_are_portable.py",
    "tests/unit/test_migration_chain_runs_on_postgres.py",
    "tests/integration/test_database_restore_postgres.py",
)

# Opt-in mutation testing (mutmut 2.x; requirements-dev.txt pins <3). One entry per
# module: the tests that must kill its mutants. Slow (about 7 s per mutant), so it
# runs only under ``--profile mutation``. Survivors are recorded, never hidden.
MUTATION_TARGETS: dict[str, tuple[str, ...]] = {
    "risk/approval_tokens.py": ("tests/unit/test_risk_approval_tokens_are_bound.py",),
}
MUTANT_STATUSES = ("killed", "survived", "timeout", "suspicious", "untested")

NOT_REPRODUCED = (
    "redis service (tests needing it skip)",
    "postgres is reproduced only when LOCAL_CI_POSTGRES_URL is set (see the postgres-tests job)",
    "mutation testing unless --profile mutation was run (see the mutation:* jobs)",
    "coverage floors (--cov-fail-under=70 and per-package gates)",
    "mypy, pylint W1300, flake8-bugbear, bandit, pip-audit, trivy, codeql",
    "playwright e2e (UNMEASURED: no browser runner here)",
    "docker image builds (UNMEASURED: no docker daemon here), cmake C++ shim",
)


class EvidenceBroken(RuntimeError):
    """The evidence could not be verified, so it must not be relied on."""


# ── git helpers ─────────────────────────────────────────────────────────────


def _git(repo: Path, *args: str) -> str:
    out = subprocess.run(  # nosec B603 B607 - fixed git argv
        ["git", *args], cwd=repo, capture_output=True, text=True, check=False, env=scrubbed_env()
    )
    if out.returncode != 0:
        raise EvidenceBroken(f"git {' '.join(args)} failed: {out.stderr.strip()}")
    return out.stdout.strip()


def dirty_paths(repo: Path) -> list[str]:
    """Tracked modifications and untracked, non-ignored files."""
    out = subprocess.run(  # nosec B603 B607 - fixed git argv
        ["git", "status", "--porcelain", "--untracked-files=normal"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        env=scrubbed_env(),
    )
    if out.returncode != 0:
        raise EvidenceBroken(f"git status failed: {out.stderr.strip()}")
    return [line[3:] for line in out.stdout.splitlines() if line.strip()]


def is_ancestor(repo: Path, commit: str, head: str = "HEAD") -> bool:
    out = subprocess.run(  # nosec B603 B607
        ["git", "merge-base", "--is-ancestor", commit, head],
        cwd=repo,
        capture_output=True,
        check=False,
        env=scrubbed_env(),
    )
    if out.returncode in (0, 1):
        return out.returncode == 0
    raise EvidenceBroken(f"cannot decide ancestry of {commit}: {out.stderr.decode().strip()}")


# ── hashing, chain, signature ───────────────────────────────────────────────


def canonical(obj: object) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sign(body: dict, key: str | None) -> dict:
    if not key:
        return {"status": "unsigned", "reason": "LOCAL_CI_SIGNING_KEY not set; record is self-attested"}
    mac = hmac.new(key.encode("utf-8"), canonical(body), hashlib.sha256).hexdigest()
    return {"status": "signed", "alg": "HMAC-SHA256", "value": mac}


def signature_valid(record: dict, key: str) -> bool:
    sig = record.get("signature") or {}
    if sig.get("status") != "signed":
        return False
    body = {k: v for k, v in record.items() if k != "signature"}
    expected = hmac.new(key.encode("utf-8"), canonical(body), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, str(sig.get("value", "")))


def _entry_hash(entry: dict) -> str:
    return sha256_bytes(canonical({k: v for k, v in entry.items() if k != "entry_hash"}))


def read_index(repo: Path) -> list[dict]:
    path = repo / EVIDENCE_DIR / INDEX_NAME
    if not path.exists():
        return []
    entries = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise EvidenceBroken(f"{INDEX_NAME} line {n} is not JSON: {exc}") from exc
    return entries


def verify_chain(repo: Path, key: str | None = None) -> list[dict]:
    """Recompute every link. Raise on the first break; return the entries on success."""
    entries = read_index(repo)
    prev_entry, prev_record = GENESIS, GENESIS
    for n, entry in enumerate(entries, 1):
        if entry.get("seq") != n:
            raise EvidenceBroken(f"index entry {n} has seq {entry.get('seq')!r} (deleted or reordered)")
        if entry.get("prev_entry_hash") != prev_entry:
            raise EvidenceBroken(f"index entry {n} does not link to entry {n - 1}")
        if _entry_hash(entry) != entry.get("entry_hash"):
            raise EvidenceBroken(f"index entry {n} was edited (entry hash mismatch)")
        rec_path = repo / EVIDENCE_DIR / str(entry.get("path", ""))
        if not rec_path.is_file():
            raise EvidenceBroken(f"index entry {n}: record {entry.get('path')!r} is missing")
        raw = rec_path.read_bytes()
        if sha256_bytes(raw) != entry.get("record_sha256"):
            raise EvidenceBroken(f"record {entry.get('path')} was edited (sha256 mismatch)")
        record = json.loads(raw)
        if record.get("prev_record_sha256") != prev_record:
            raise EvidenceBroken(f"record {entry.get('path')} does not link to the previous record")
        if record.get("commit") != entry.get("commit"):
            raise EvidenceBroken(f"record {entry.get('path')} names a different commit than its index entry")
        signed = record.get("signature", {}).get("status") == "signed"
        if key is not None and signed and not signature_valid(record, key):
            raise EvidenceBroken(f"record {entry.get('path')}: HMAC signature does not verify")
        prev_entry, prev_record = entry["entry_hash"], entry["record_sha256"]
    return entries


def append_record(repo: Path, record_body: dict, key: str | None) -> Path:
    """Link, sign and write a record, then append its index line. Never rewrites."""
    entries = verify_chain(repo)
    prev_entry = entries[-1]["entry_hash"] if entries else GENESIS
    prev_record = entries[-1]["record_sha256"] if entries else GENESIS
    body = dict(record_body)
    body["prev_record_sha256"] = prev_record
    body["signature"] = sign({k: v for k, v in body.items()}, key)
    out_dir = repo / EVIDENCE_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"{body['commit']}.json"
    n = 2
    while (out_dir / name).exists():
        name = f"{body['commit']}-{n}.json"
        n += 1
    raw = (json.dumps(body, indent=2, sort_keys=True) + "\n").encode("utf-8")
    (out_dir / name).write_bytes(raw)
    entry = {
        "seq": len(entries) + 1,
        "commit": body["commit"],
        "path": name,
        "record_sha256": sha256_bytes(raw),
        "verdict": body.get("verdict"),
        "prev_entry_hash": prev_entry,
    }
    entry["entry_hash"] = _entry_hash(entry)
    with (out_dir / INDEX_NAME).open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, sort_keys=True) + "\n")
    return out_dir / name


# ── runtime_evidence for the capability registers ───────────────────────────

_REF = re.compile(r"^local-ci:(?P<record>[0-9a-f]{7,40}(?:-\d+)?):(?P<test>tests/[\w./-]+\.py)$")
_chain_cache: dict[tuple[str, str | None], list[dict] | EvidenceBroken] = {}


def check_runtime_evidence(ref: str, repo: Path) -> str | None:
    """Return None when ``ref`` is valid runtime evidence, else the reason it is not.

    ``ref`` is ``local-ci:<record>:<test file>`` where <record> is the record file
    stem (a commit sha, or sha-N). Valid only if the hash chain verifies, the
    record's commit is an ancestor of HEAD, and the test file ran with at least
    one pass and no failure/error on every interpreter whose pytest job ran.
    """
    m = _REF.match(ref.strip())
    if not m:
        return f"runtime_evidence {ref!r} is not of the form local-ci:<commit>:tests/<file>.py"
    cache_key = (str(repo.resolve()), None)
    if cache_key not in _chain_cache:
        try:
            _chain_cache[cache_key] = verify_chain(repo)
        except (EvidenceBroken, json.JSONDecodeError) as exc:
            _chain_cache[cache_key] = EvidenceBroken(str(exc))
    chain = _chain_cache[cache_key]
    if isinstance(chain, EvidenceBroken):
        return f"local-ci hash chain does not verify: {chain}"
    stem, test = m.group("record"), m.group("test")
    matches = [e for e in chain if Path(e["path"]).stem == stem or e["commit"].startswith(stem)]
    if len(matches) != 1:
        return f"runtime_evidence {ref!r}: {len(matches)} local-ci records match {stem!r} (need exactly one)"
    entry = matches[0]
    record = json.loads((repo / EVIDENCE_DIR / entry["path"]).read_bytes())
    try:
        if not is_ancestor(repo, record["commit"]):
            return f"runtime_evidence {ref!r}: record commit {record['commit'][:12]} is not an ancestor of HEAD"
    except EvidenceBroken as exc:
        return f"runtime_evidence {ref!r}: {exc}"
    runs = [
        job
        for job in record.get("jobs", [])
        if job.get("name") == "pytest-fast" and job.get("status") in (PASSED, FAILED)
    ]
    if not runs:
        return f"runtime_evidence {ref!r}: the record has no pytest run that executed"
    for job in runs:
        counts = (job.get("test_files") or {}).get(test)
        where = f"python {job.get('python')}"
        if not counts:
            return f"runtime_evidence {ref!r}: {test} did not run under {where}"
        if counts.get("failed", 0) or counts.get("errors", 0) or counts.get("passed", 0) < 1:
            return f"runtime_evidence {ref!r}: {test} did not pass under {where} ({counts})"
    return None


# ── jobs ────────────────────────────────────────────────────────────────────


@dataclass
class Interp:
    version: str
    path: str | None
    full_version: str | None = None
    has_deps: bool = False
    reason: str = ""


@dataclass
class Job:
    name: str
    python: str | None
    argv: list[str]
    status: str = UNMEASURED
    exit_code: int | None = None
    duration_s: float = 0.0
    reason: str = ""
    log_sha256: str = ""
    log_tail: str = ""
    junit: dict | None = None
    test_files: dict | None = None
    extra: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        d = {
            "name": self.name,
            "python": self.python,
            "argv": self.argv,
            "status": self.status,
            "exit_code": self.exit_code,
            "duration_s": round(self.duration_s, 2),
            "reason": self.reason,
            "log_sha256": self.log_sha256,
            "log_tail": self.log_tail,
        }
        if self.junit is not None:
            d["junit"] = self.junit
        if self.test_files is not None:
            d["test_files"] = self.test_files
        d.update(self.extra)
        return d


def find_interpreters(repo: Path) -> list[Interp]:
    found = []
    for v in INTERPRETERS:
        venv = repo / WORK_DIR / "venvs" / f"py{v}" / "bin" / "python"
        path = str(venv) if venv.exists() else shutil.which(f"python{v}")
        it = Interp(version=v, path=path)
        if path is None:
            it.reason = f"python{v} not found on PATH"
        else:
            probe = subprocess.run(  # nosec B603
                [path, "-c", "import sys,pytest,fastapi,pandas;print(sys.version.split()[0])"],
                capture_output=True,
                text=True,
                check=False,
            )
            if probe.returncode == 0:
                it.has_deps, it.full_version = True, probe.stdout.strip()
            else:
                ver = subprocess.run([path, "-V"], capture_output=True, text=True, check=False)  # nosec B603
                it.full_version = ver.stdout.strip().split()[-1] if ver.stdout else None
                it.reason = (
                    f"python{v} lacks test dependencies ({probe.stderr.strip().splitlines()[-1:]}); "
                    "run `python scripts/local_ci.py --setup`"
                )
        found.append(it)
    return found


def parse_junit(path: Path) -> tuple[dict, dict]:
    tree = ET.parse(path)  # noqa: S314  # nosec B314 - our own pytest output
    totals = {"tests": 0, "passed": 0, "failed": 0, "errors": 0, "skipped": 0}
    files: dict[str, dict] = {}
    for case in tree.getroot().iter("testcase"):
        cls = case.get("classname", "") or ""
        fpath = case.get("file") or _classname_to_file(cls)
        outcome = "passed"
        for child in case:
            if child.tag == "failure":
                outcome = "failed"
            elif child.tag == "error":
                outcome = "errors"
            elif child.tag == "skipped" and outcome == "passed":
                outcome = "skipped"
        totals["tests"] += 1
        totals[outcome] += 1
        bucket = files.setdefault(fpath, {"passed": 0, "failed": 0, "errors": 0, "skipped": 0})
        bucket[outcome] += 1
    return totals, files


def _classname_to_file(classname: str) -> str:
    parts = classname.split(".")
    for i in range(len(parts), 0, -1):
        cand = "/".join(parts[:i]) + ".py"
        if (REPO / cand).exists():
            return cand
    return "/".join(parts) + ".py"


def run_job(job: Job, cwd: Path, logdir: Path, env: dict, timeout: int) -> Job:
    logdir.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", job.name)  # "mutation:risk/x.py" must not become a path
    log = logdir / f"{safe}-{job.python or 'any'}.log"
    start = time.monotonic()
    try:
        proc = subprocess.run(  # nosec B603 - argv built from constants above
            job.argv, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout, check=False
        )
        output = (proc.stdout or "") + (proc.stderr or "")
        job.exit_code = proc.returncode
    except subprocess.TimeoutExpired as exc:
        output = f"{exc.stdout or ''}{exc.stderr or ''}\nTIMEOUT after {timeout}s"
        job.reason = f"timed out after {timeout}s"
    except OSError as exc:
        output = f"could not start: {exc}"
        job.reason = output
    job.duration_s = time.monotonic() - start
    if isinstance(output, bytes):
        output = output.decode("utf-8", "replace")
    log.write_text(output, encoding="utf-8")
    job.log_sha256 = sha256_bytes(output.encode("utf-8"))
    job.log_tail = output[-LOG_TAIL:]
    job.extra["log_path"] = str(log.relative_to(cwd)) if log.is_relative_to(cwd) else str(log)
    if job.exit_code is None:
        job.status = UNMEASURED
    elif job.exit_code == 0:
        job.status = PASSED
    else:
        job.status = FAILED
    return job


def classify_pytest(job: Job, junit_path: Path) -> Job:
    """pytest exit 0 → PASSED, 1 → FAILED (tests failed), anything else → UNMEASURED."""
    if junit_path.exists():
        try:
            job.junit, job.test_files = parse_junit(junit_path)
        except ET.ParseError as exc:
            job.reason = f"junit unreadable: {exc}"
    if job.exit_code == 0:
        if not job.junit or job.junit["tests"] == 0:
            job.status, job.reason = UNMEASURED, "exit 0 but no junit results; nothing proven"
        else:
            job.status = PASSED
    elif job.exit_code == 1:
        job.status = FAILED
        job.extra["failing_tests"] = _failing_ids(junit_path)
    else:
        job.status = UNMEASURED
        job.reason = job.reason or f"pytest exit {job.exit_code} (interrupted/internal/usage/no tests)"
        if junit_path.exists():
            job.extra["failing_tests"] = _failing_ids(junit_path)
    return job


def _failing_ids(junit_path: Path) -> list[str]:
    if not junit_path.exists():
        return []
    out = []
    try:
        for case in ET.parse(junit_path).getroot().iter("testcase"):  # noqa: S314  # nosec B314
            for child in case:
                if child.tag in ("failure", "error"):
                    msg = (child.get("message") or "").splitlines()[0:1]
                    out.append(f"{case.get('classname')}::{case.get('name')} [{child.tag}] {''.join(msg)[:200]}")
    except ET.ParseError as exc:
        # The job's status stays FAILED (exit code 1); only the list of failing ids is incomplete.
        _log.warning("could not parse junit report %s (%s); failing test ids may be incomplete", junit_path, exc)
    return out


def postgres_url() -> str:
    return next((os.environ[v] for v in POSTGRES_URL_ENVS if os.environ.get(v)), "")


def postgres_env() -> dict[str, str]:
    """Environment that makes the Postgres-marked tests require a server (no silent skip)."""
    url = postgres_url()
    return {"HOPEFX_REQUIRE_POSTGRES": "1", "TEST_POSTGRES_URL": url, "HOPEFX_TEST_PG_URL": url}


def plan_postgres_job(version: str | None, py: str | None) -> Job:
    if not postgres_url():
        job = Job("postgres-tests", version, [])
        job.reason = f"{POSTGRES_URL_ENV} (or TEST_POSTGRES_URL / HOPEFX_TEST_PG_URL) is not set: Postgres-marked tests were not run against a server"
        return job
    return Job(
        "postgres-tests",
        version,
        [py or "python3", "-m", "pytest", *POSTGRES_TESTS, "--timeout=300", "-q", "-p", "no:cacheprovider", "-rs"],
    )


def classify_postgres(job: Job, junit_path: Path) -> Job:
    """A Postgres test that skipped proved nothing: PASSED needs every test to have run."""
    classify_pytest(job, junit_path)
    if job.status == PASSED and job.junit and job.junit.get("skipped", 0):
        job.status = UNMEASURED
        job.reason = f"{job.junit['skipped']} Postgres test(s) skipped: no server was exercised"
    return job


def mutmut_bin(py: str | None) -> str | None:
    beside = Path(py).parent / "mutmut" if py else None
    return str(beside) if beside and beside.exists() else shutil.which("mutmut")


def mutmut_counts(workdir: Path, mutmut: str, env: dict | None = None) -> dict[str, int]:
    return {status: len(mutmut_ids(workdir, mutmut, status, env)) for status in MUTANT_STATUSES}


def mutmut_ids(workdir: Path, mutmut: str, status: str, env: dict | None = None) -> list[int]:
    out = subprocess.run(  # nosec B603 - fixed argv
        [mutmut, "result-ids", status], cwd=workdir, capture_output=True, text=True, check=False, env=env
    )
    return [int(tok) for tok in out.stdout.split() if tok.isdigit()]


def classify_mutation(job: Job, exit_code: int | None, counts: dict[str, int], ids: list[int]) -> Job:
    """mutmut exit bits: 1 fatal, 2 survivors, 4 timeouts, 8 slow. Fatal or empty is UNMEASURED."""
    job.exit_code = exit_code
    total = sum(counts.values())
    job.extra["mutants"] = dict(counts)
    job.extra["survivor_ids"] = list(ids)
    if exit_code is None or exit_code & 1:
        job.status, job.reason = UNMEASURED, job.reason or f"mutmut fatal error (exit {exit_code})"
    elif total == 0:
        job.status, job.reason = UNMEASURED, "mutmut produced no mutants; nothing proven"
    else:
        job.extra["score"] = round(counts.get("killed", 0) / total, 3)
        not_killed = total - counts.get("killed", 0)
        if not_killed:
            job.status, job.reason = (
                FAILED,
                f"{not_killed} of {total} mutant(s) not killed (survivors listed, not hidden)",
            )
        else:
            job.status = PASSED
    return job


def plan_mutation_jobs(interps: list[Interp]) -> list[Job]:
    usable = [i for i in interps if i.has_deps]
    if not usable:
        return [Job("mutation", None, [])]
    primary = usable[-1]
    py = primary.path or "python3"
    mutmut = mutmut_bin(primary.path)
    jobs = []
    for module, tests in MUTATION_TARGETS.items():
        runner = f"{py} -m pytest -x -q -p no:cacheprovider --no-header -o addopts= --timeout=60 {' '.join(tests)}"
        argv = [mutmut or "mutmut", "run", "--no-progress", "--paths-to-mutate", module, "--runner", runner]
        job = Job(f"mutation:{module}", primary.version, argv)
        job.extra["mutation_module"], job.extra["mutation_tests"] = module, list(tests)
        if mutmut is None:
            job.argv = []
            job.reason = "mutmut is not installed in the interpreter (requirements-dev.txt)"
        jobs.append(job)
    return jobs


def run_mutation_job(job: Job, repo: Path, run_dir: Path, env: dict, timeout: int, py: str | None) -> Job:
    """Mutate a throw-away export of HEAD, never the working tree."""
    commit = _git(repo, "rev-parse", "HEAD")
    workdir = repo / WORK_DIR / "mutation" / f"{commit[:12]}-{int(time.time())}"
    workdir.mkdir(parents=True)
    archive = subprocess.run(  # nosec B603 B607 - fixed git argv
        ["git", "archive", "HEAD"], cwd=repo, capture_output=True, check=False, env=scrubbed_env()
    )
    untar = subprocess.run(["tar", "-x", "-C", str(workdir)], input=archive.stdout, check=False)  # nosec B603 B607
    if archive.returncode or untar.returncode:
        job.reason = "could not export HEAD for mutation"
        return job
    try:
        run_job(job, workdir, run_dir, env, timeout)
        mutmut = job.argv[0]
        counts = mutmut_counts(workdir, mutmut, env)
        ids = mutmut_ids(workdir, mutmut, "survived", env)
        classify_mutation(job, job.exit_code, counts, ids)
        if ids:
            shown = subprocess.run(  # nosec B603
                [mutmut, "show", "all"], cwd=workdir, capture_output=True, text=True, check=False, env=env
            )
            (run_dir / f"mutation-survivors-{job.python}.txt").write_text(shown.stdout, encoding="utf-8")
            job.extra["survivor_diffs_sha256"] = sha256_bytes(shown.stdout.encode("utf-8"))
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    return job


def plan_jobs(
    profile: str,
    interps: list[Interp],
    repo: Path,
    frontend: bool,
    pytest_args: list[str],
    pytest_paths: list[str] | None = None,
) -> list[Job]:
    if profile == "mutation":
        return plan_mutation_jobs(interps)
    jobs: list[Job] = []
    usable = [i for i in interps if i.has_deps]
    primary = usable[-1] if usable else None
    ruff = shutil.which("ruff")
    jobs.append(Job("ruff-check", None, [ruff, "check", "."] if ruff else ["ruff", "check", "."]))
    jobs.append(Job("ruff-format-check", None, [ruff or "ruff", "format", "--check", "."]))
    for it in interps:
        compile_code = (
            "import subprocess,sys\n"
            "files=subprocess.run(['git','ls-files','*.py'],capture_output=True,text=True).stdout.split()\n"
            "bad=0\n"
            "for f in files:\n"
            "    try: compile(open(f,'rb').read(),f,'exec',dont_inherit=True)\n"
            "    except Exception as e: bad+=1; print(e)\n"
            "print(len(files),'files',bad,'failed'); sys.exit(1 if bad else 0)\n"
        )
        jobs.append(Job("compile", it.version, [it.path or f"python{it.version}", "-c", compile_code]))
    if primary:
        py = primary.path or "python3"
        for name, argv in CHECKS:
            jobs.append(Job(name, primary.version, [py, *argv]))
        jobs.append(
            Job("model-verify", primary.version, [py, "scripts/ci/gate_d_model_accuracy.py", "--ci-quarantine"])
        )
        jobs.append(Job("supply-chain-scan", primary.version, [py, "-c", SUPPLY_CHAIN_SCAN_CODE]))
    else:
        jobs.append(Job("register-checks", None, []))
        jobs.append(Job("supply-chain-scan", None, []))
    if profile == "full":
        for it in interps:
            argv = [
                it.path or f"python{it.version}",
                "-m",
                "pytest",
                *(pytest_paths or ["tests/"]),
                "-m",
                "not slow and not e2e",
                "--asyncio-mode=auto",
                "--timeout=120",
                "-q",
                "-p",
                "no:cacheprovider",
                *pytest_args,
            ]
            jobs.append(Job("pytest-fast", it.version, argv))
    if profile == "full":
        jobs.append(plan_postgres_job(primary.version if primary else None, primary.path if primary else None))
    if frontend:
        jobs.append(Job("frontend-typecheck", None, ["npm", "run", "typecheck"]))
        jobs.append(Job("frontend-test", None, ["npm", "run", "test", "--", "--run"]))
    return jobs


def execute(jobs: list[Job], interps: list[Interp], repo: Path, run_dir: Path, timeout: int) -> None:
    by_version = {i.version: i for i in interps}
    env = {**scrubbed_env(), **CI_ENV}
    node_modules = (repo / "frontend" / "node_modules").is_dir()
    for job in jobs:
        it = by_version.get(job.python or "")
        if not job.argv and job.name in ("postgres-tests", "mutation"):
            # Planned as UNMEASURED with its reason already set: nothing to run.
            job.reason = job.reason or "no interpreter with test dependencies; mutation not run"
            continue
        if job.name.startswith("mutation:"):
            print(f"[local-ci] {job.name}", flush=True)
            run_mutation_job(job, repo, run_dir, env, timeout, it.path if it else None)
            print(f"[local-ci]   -> {job.status} ({job.duration_s:.0f}s) {job.extra.get('mutants', '')}", flush=True)
            continue
        if job.name == "postgres-tests":
            print(f"[local-ci] {job.name} {job.python or ''}", flush=True)
            junit = run_dir / f"junit-postgres-{job.python}.xml"
            job.argv = [*job.argv, f"--junitxml={junit}", f"--basetemp={run_dir / 'tmp-postgres'}"]
            run_job(job, repo, run_dir, {**env, **postgres_env()}, timeout)
            classify_postgres(job, junit)
            shutil.rmtree(run_dir / "tmp-postgres", ignore_errors=True)
            print(f"[local-ci]   -> {job.status} ({job.duration_s:.0f}s) {job.reason}", flush=True)
            continue
        if job.name == "register-checks":
            job.reason = "no interpreter with test dependencies; register checks not run"
            continue
        if job.name == "supply-chain-scan" and not job.argv:
            job.reason = "no interpreter with test dependencies; supply-chain scan not run"
            continue
        if it is not None and (it.path is None or (job.name != "compile" and not it.has_deps)):
            job.reason = it.reason
            continue
        if job.name.startswith("ruff") and not shutil.which("ruff"):
            job.reason = "ruff not on PATH"
            continue
        if job.name.startswith("frontend"):
            if not node_modules:
                job.reason = "frontend/node_modules absent; run `npm ci` in frontend/"
                continue
            print(f"[local-ci] {job.name}", flush=True)
            run_job(job, repo / "frontend", run_dir, env, timeout)
            continue
        print(f"[local-ci] {job.name} {job.python or ''}", flush=True)
        if job.name == "pytest-fast":
            junit = run_dir / f"junit-{job.python}.xml"
            # The suite's tmp_path trees reached ~4 GB per interpreter and filled
            # the shared /tmp on the first full run; keep them in the run dir and
            # remove them once the job's result is read.
            basetemp = run_dir / f"tmp-{job.python}"
            job.argv = [*job.argv, f"--junitxml={junit}", f"--basetemp={basetemp}"]
            run_job(job, repo, run_dir, env, timeout)
            classify_pytest(job, junit)
            shutil.rmtree(basetemp, ignore_errors=True)
            job.extra["junit_path"] = str(junit.relative_to(repo))
        elif job.name == "supply-chain-scan":
            run_job(job, repo, run_dir, env, timeout)
            # exit 2 means the scanner itself could not even be imported/run --
            # that is "could not run", never a pass (CLAUDE.md, LOCAL_CI section).
            if job.exit_code == 2:
                job.status = UNMEASURED
                job.reason = job.reason or (job.log_tail.strip().splitlines() or [""])[-1]
        else:
            run_job(job, repo, run_dir, env, timeout)
        print(f"[local-ci]   -> {job.status} ({job.duration_s:.0f}s)", flush=True)


def build_record(repo: Path, profile: str, interps: list[Interp], jobs: list[Job], dirty_after: list[str]) -> dict:
    statuses = [j.status for j in jobs]
    verdict = (
        PASSED if statuses and all(s == PASSED for s in statuses) else (FAILED if FAILED in statuses else UNMEASURED)
    )
    summary = {s: statuses.count(s) for s in (PASSED, FAILED, UNMEASURED)}
    node = shutil.which("node")
    return {
        "schema": SCHEMA,
        "commit": _git(repo, "rev-parse", "HEAD"),
        "tree": _git(repo, "rev-parse", "HEAD^{tree}"),
        "branch": _git(repo, "rev-parse", "--abbrev-ref", "HEAD"),
        "dirty": False,
        "dirty_after_run": dirty_after,
        "profile": profile,
        "started_by": os.environ.get("USER") or os.environ.get("LOGNAME") or "unknown",
        "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "host": {"platform": platform.platform(), "machine": platform.machine()},
        "interpreters": [
            {
                "version": i.version,
                "full_version": i.full_version,
                "path": i.path,
                "has_deps": i.has_deps,
                "reason": i.reason,
            }
            for i in interps
        ],
        "tools": {
            "ruff": _tool_version(["ruff", "--version"]),
            "node": _tool_version([node, "--version"]) if node else None,
        },
        "verdict": verdict,
        "summary": summary,
        "jobs": [j.as_dict() for j in jobs],
        "not_reproduced": list(NOT_REPRODUCED),
    }


def _tool_version(argv: list[str]) -> str | None:
    try:
        return subprocess.run(argv, capture_output=True, text=True, check=False).stdout.strip() or None  # nosec B603
    except OSError:
        return None


# ── setup and hook ──────────────────────────────────────────────────────────


def setup_venvs(repo: Path) -> int:
    rc = 0
    for v in ("3.11", "3.12"):
        base = shutil.which(f"python{v}")
        if not base:
            print(f"python{v}: not installed; skipped")
            continue
        venv = repo / WORK_DIR / "venvs" / f"py{v}"
        if not (venv / "bin" / "python").exists():
            subprocess.run([base, "-m", "venv", str(venv)], check=True)  # nosec B603
        py = str(venv / "bin" / "python")
        cmd = [
            py,
            "-m",
            "pip",
            "install",
            "--no-cache-dir",
            "--retries",
            "5",
            "--timeout",
            "60",
            "--require-hashes",
            "-r",
            "requirements-ci.lock.txt",
        ]
        print("+", " ".join(cmd), flush=True)
        rc |= subprocess.run(cmd, cwd=repo, check=False).returncode  # nosec B603
    return rc


HOOK = """#!/bin/sh
# installed by scripts/local_ci.py --install-hook (fast profile; writes no evidence)
exec python3 scripts/local_ci.py --profile fast --no-record
"""


def install_hook(repo: Path) -> Path:
    hooks = Path(_git(repo, "rev-parse", "--git-path", "hooks"))
    hooks = hooks if hooks.is_absolute() else repo / hooks
    hooks.mkdir(parents=True, exist_ok=True)
    target = hooks / "pre-push"
    if target.exists() and "local_ci.py" not in target.read_text(encoding="utf-8", errors="replace"):
        raise EvidenceBroken(f"{target} exists and is not ours; refusing to overwrite")
    target.write_text(HOOK, encoding="utf-8")
    target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return target


# ── main ────────────────────────────────────────────────────────────────────


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--profile", choices=("full", "fast", "mutation"), default="full")
    p.add_argument("--no-record", action="store_true", help="run without writing evidence")
    p.add_argument("--setup", action="store_true", help="create 3.11/3.12 venvs under .local_ci/venvs")
    p.add_argument("--verify", action="store_true", help="verify the evidence hash chain and exit")
    p.add_argument("--install-hook", action="store_true", help="install the opt-in pre-push hook")
    p.add_argument("--python", action="append", help="restrict to these versions (e.g. 3.12)")
    p.add_argument("--timeout", type=int, default=5400, help="per-job timeout in seconds")
    p.add_argument("--pytest-arg", action="append", default=[], help="extra pytest argument")
    p.add_argument(
        "--pytest-path",
        action="append",
        default=[],
        help="run only these pytest paths instead of tests/ (recorded in the job argv; a SUBSET, not the full suite)",
    )
    args = p.parse_args(argv)
    repo = REPO
    key = os.environ.get("LOCAL_CI_SIGNING_KEY") or None

    if args.setup:
        return setup_venvs(repo)
    if args.install_hook:
        print(f"installed {install_hook(repo)}")
        return 0
    if args.verify:
        try:
            entries = verify_chain(repo, key)
        except EvidenceBroken as exc:
            print(f"BROKEN: {exc}", file=sys.stderr)
            return 1
        print(f"{len(entries)} local-ci record(s); hash chain verifies" + (" (signatures checked)" if key else ""))
        return 0

    record = args.profile in ("full", "mutation") and not args.no_record
    if record:
        dirty = dirty_paths(repo)
        if dirty:
            print("REFUSED: working tree is dirty; evidence must describe a commit exactly:", file=sys.stderr)
            for path in dirty[:20]:
                print(f"  {path}", file=sys.stderr)
            return 3
        try:
            verify_chain(repo)
        except EvidenceBroken as exc:
            print(f"REFUSED: existing evidence chain is broken: {exc}", file=sys.stderr)
            return 3

    interps = [i for i in find_interpreters(repo) if not args.python or i.version in args.python]
    commit = _git(repo, "rev-parse", "HEAD")
    run_dir = repo / WORK_DIR / "runs" / f"{commit[:12]}-{int(time.time())}"
    frontend = args.profile == "full"
    jobs = plan_jobs(args.profile, interps, repo, frontend, args.pytest_arg, args.pytest_path)
    execute(jobs, interps, repo, run_dir, args.timeout)
    dirty_after = dirty_paths(repo)
    body = build_record(repo, args.profile, interps, jobs, dirty_after)
    for j in jobs:
        print(f"  {j.status:<10} {j.name:<30} {j.python or '':<5} {j.reason}")
    print(f"verdict: {body['verdict']}  {body['summary']}")
    if dirty_after:
        print(f"WARNING: jobs modified the tree: {dirty_after[:10]}")
    if record:
        path = append_record(repo, body, key)
        print(f"evidence: {path.relative_to(repo)} ({body['commit'][:12]}, {'signed' if key else 'unsigned'})")
    return 0 if body["verdict"] == PASSED else 1


if __name__ == "__main__":
    raise SystemExit(main())
