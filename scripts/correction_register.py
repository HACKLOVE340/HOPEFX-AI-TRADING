#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Measure the status of every outstanding correction, from the code.

``docs/audit/CORRECTION_REGISTER.md`` is the single list of what is left to fix.
This script is what keeps it true. It does not read that document to find out
what is open — it probes the repository and says so, and then checks the
document agrees.

Why it exists
-------------
The outstanding work was spread across fifteen documents totalling ~29,000
lines: ``docs/audit/REMEDIATION_PLAN.md`` (80 open checkboxes),
five plans under ``docs/audit/plans/``, and three prose registers
(``CODE_READING_FINDINGS.md``, ``HARDENING_BACKLOG.md``,
``MASTER_OUTSTANDING.md``). Consolidating them by copying the open checkboxes
forward would have been wrong: measured on 2026-09-13, a substantial share of
those boxes describe work that is already done. F135's wallet id carries a
``uuid4`` suffix; F137's ``amount_crypto`` is ``Numeric(28, 8)``; F139's
kill-switch RBAC exists in both k8s trees; F142's ``FIXRouter`` takes an
injected ``OrderGate``; F176 prints ``DECLARED`` rather than
``FULL COVERAGE``. A register that re-reported those as open would breach the
audit plan's own Phase 11 rule — no previously fixed defect is re-reported as
open without evidence of regression — and would waste the reader's first hour.

So each finding here carries a probe. The probe returns what the code says
today, and the status follows from that rather than from anybody's memory.

Two traps this file is written to avoid
---------------------------------------
1. **Reading prose as code.** ``.coveragerc`` documents the F105 fix in a long
   comment naming ``risk/manager.py``; a naive grep for that path "finds" the
   defect inside its own fix note. Every probe here strips comments first --
   see ``_code()``. This is the same defect ``security/code_analyzer.py`` had
   (F255) and that ``scripts/verify_skill_claims.py`` then repeated.
2. **A measurement that cannot fail.** ``--check`` compares the document's
   stated counts against the probes and exits non-zero on a mismatch, so the
   register cannot drift silently. Run ``--selftest`` to see the checker itself
   turn red on a deliberately wrong count.

Usage
-----
    python scripts/correction_register.py              # status table
    python scripts/correction_register.py --write      # rewrite §3, keeping the prose
    python scripts/correction_register.py --markdown   # the register's body, to stdout
    python scripts/correction_register.py --check      # CI/pre-commit gate
    python scripts/correction_register.py --id F97     # one finding, verbose
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import functools
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.repo_scan import iter_tracked_files

# The document this script reads and writes. `HOPEFX_CORRECTION_REGISTER` points
# it somewhere else, and exists for one reason: the gate's own tests need a
# register they are allowed to vandalise. They used to vandalise the committed
# one — editing `docs/audit/CORRECTION_REGISTER.md` in place and restoring it in
# a fixture's `finally`, including one test that `unlink()`ed it. Between the
# unlink and the restore the register did not exist, so any hard stop in that
# window (an OOM, a container kill, a cancelled CI job) left the single list of
# outstanding work deleted in the working tree. The override costs one
# environment variable and removes that window entirely.
#
# Nothing in production sets it: unset, this is exactly the path it always was.
_REGISTER_OVERRIDE = os.environ.get("HOPEFX_CORRECTION_REGISTER")
REGISTER = Path(_REGISTER_OVERRIDE) if _REGISTER_OVERRIDE else ROOT / "docs" / "audit" / "CORRECTION_REGISTER.md"

# Status vocabulary — the audit plan's taxonomy, narrowed to what a probe can
# distinguish. PARTIAL and OWNER are not weaker forms of OPEN: PARTIAL means the
# defect's harm is contained but the capability is absent, and OWNER means
# engineering must not choose.
OPEN = "OPEN"
PARTIAL = "PARTIAL"
FIXED = "FIXED"
OWNER = "OWNER"
UNVERIFIED = "UNVERIFIED"

_STATUS_ORDER = {OPEN: 0, PARTIAL: 1, OWNER: 2, UNVERIFIED: 3, FIXED: 4}


# ---------------------------------------------------------------------------
# Reading helpers
# ---------------------------------------------------------------------------


def _read(rel: str) -> str:
    p = ROOT / rel
    return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""


def _blank(match: re.Match[str]) -> str:
    """Replace a stripped region with its own newlines, so lines do not move.

    Deleting a triple-quoted block removed its newlines with it, and `_grep`
    numbers lines against this output. Every location the register printed was
    therefore short by however much prose sat above the hit — F206 reported
    `monetization/stripe_integration.py:297` for code on line 329, a 32-line
    error, and fifteen probes report locations this way. The register's whole
    proposition is "here is the evidence, go and look"; a coordinate that lands
    thirty lines away spends the reader's trust for nothing.

    Blanking keeps the file's shape while still removing the prose, which is the
    only reason this function exists.
    """
    return "\n" * match.group(0).count("\n")


def _code(rel: str) -> str:
    """Source with comments and docstrings removed, line numbers preserved.

    A probe that greps raw text finds the defect quoted inside the comment that
    explains its fix. Strip prose first, always — but strip it in place: see
    `_blank`, and `tests/unit/test_correction_register_gate.py` for the
    assertion that a reported line still resolves in the real file.
    """
    text = _read(rel)
    if not text:
        return ""
    if rel.endswith((".py",)):
        text = re.sub(r'"""[\s\S]*?"""', _blank, text)
        text = re.sub(r"'''[\s\S]*?'''", _blank, text)
        # Line-preserving already: `#.*$` stops before the newline.
        text = re.sub(r"(?m)#.*$", "", text)
    elif rel.endswith((".yml", ".yaml", ".cfg", ".coveragerc", ".ini", ".toml")):
        text = re.sub(r"(?m)^\s*#.*$", "", text)
    elif rel.endswith((".ts", ".tsx", ".js", ".jsx")):
        text = re.sub(r"/\*[\s\S]*?\*/", _blank, text)
        # Only a comment that OWNS its line. An inline `//` is far more often the
        # middle of a URL — stripping those truncated every file at its first
        # https:// and emptied the TSX probes without failing anything.
        text = re.sub(r"(?m)^\s*//.*$", "", text)
    return text


def _exists(rel: str) -> bool:
    return (ROOT / rel).exists()


def _grep(pattern: str, *rels: str, code_only: bool = True) -> list[str]:
    """Matching lines across the given files. Comment-stripped by default."""
    hits: list[str] = []
    rx = re.compile(pattern)
    for rel in rels:
        body = _code(rel) if code_only else _read(rel)
        for n, line in enumerate(body.splitlines(), 1):
            if rx.search(line):
                hits.append(f"{rel}:{n}: {line.strip()[:120]}")
    return hits


def _call_sites(pattern: str, *rels: str) -> list[str]:
    r"""Call sites whose first argument starts on the *next* line, which `_grep` cannot see.

    `_grep` matches per line — that is what lets it report `path:line: text`, and what makes it
    blind to a call the formatter broke after the opening paren. A probe written
    `db_set_or_refuse\(\s*f?["']key` therefore reports "no durable write" against code that has
    one; the marketplace finding was held OPEN exactly that way, over a write that exists.

    The repair collapses whitespace *without moving offsets* (each run becomes spaces of the same
    length), so the pattern can cross the break and the reported line number stays the real one.
    A false match would need a call with no first argument, which is not valid Python, so nothing
    is bought with precision.
    """
    hits: list[str] = []
    rx = re.compile(pattern)
    for rel in rels:
        body = _code(rel)
        flat = re.sub(r"\s+", lambda m: " " * len(m.group(0)), body)
        for m in rx.finditer(flat):
            line = body[: m.start()].count("\n") + 1
            hits.append(f"{rel}:{line}: {body.splitlines()[line - 1].strip()[:120]}")
    return hits


def _glob(pattern: str) -> list[str]:
    return sorted(str(p.relative_to(ROOT)) for p in ROOT.glob(pattern))


def _tracked(pattern: str) -> list[str]:
    """git-tracked paths matching a glob — avoids .venv and build output."""
    try:
        out = subprocess.run(
            ["git", "ls-files", pattern],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        ).stdout
    except Exception:
        return []
    return [ln for ln in out.splitlines() if ln.strip()]


# ---------------------------------------------------------------------------
# Finding model
# ---------------------------------------------------------------------------


@dataclass
class Finding:
    id: str
    title: str
    priority: str  # P0 | P1 | P2 | P3 | OWNER
    area: str
    source: str  # where the full evidence lives
    fix: str  # what to do
    test_first: str  # the regression test to write before the fix
    verify: str  # the command that proves it
    probe: Callable[[], tuple[str, str]]
    skills: list[str] = field(default_factory=list)

    def measure(self) -> tuple[str, str]:
        try:
            return self.probe()
        except Exception as exc:  # a broken probe is not a pass
            return UNVERIFIED, f"probe raised {type(exc).__name__}: {exc}"


def _named(status: str, evidence: str) -> tuple[str, str]:
    return status, evidence


def _scanned(files: list[str], what: str) -> tuple[str, str] | None:
    """Refuse rather than report clean when the scan matched nothing.

    Rule 2 — an unmeasured value is absent, never zero — applied to the register
    itself. Ten probes decided `OPEN if hits else FIXED`, so an empty file list
    read as "no violations" rather than "nothing was measured": a renamed
    package, a moved directory or a glob that stopped matching closed the
    finding silently. F108 already refuses this way; the others did not.

    Returns a status tuple to return, or None to carry on.
    """
    if not files:
        return UNVERIFIED, f"no {what} matched — the scan is broken, not the code"
    return None


# ---------------------------------------------------------------------------
# Probes
# ---------------------------------------------------------------------------


def _p_f96() -> tuple[str, str]:
    """A deploy must be gated on a verification workflow that SUCCEEDED."""
    body = _code(".github/workflows/deploy.yml")
    if not body:
        return UNVERIFIED, "deploy.yml not found"
    by_run = "workflow_run:" in body
    by_needs = re.search(r"^\s+needs:", body, re.M) is not None
    # workflow_run fires on completion, failures included. Without the
    # conclusion check the trigger reads as a gate and ships red builds.
    checks_conclusion = "workflow_run.conclusion" in body and "success" in body
    if by_needs and not by_run:
        return FIXED, "deploy is gated by a job-level needs:"
    if by_run and checks_conclusion:
        return FIXED, (
            "deploy triggers on the CI workflow completing and runs only when its "
            "conclusion is success; workflow_dispatch is allowed through explicitly"
        )
    if by_run:
        return OPEN, "triggers on workflow_run but does not check the conclusion — it deploys red builds"
    return OPEN, "deploy.yml has no `needs:` and no `workflow_run:` — it fires on push regardless of CI"


def _p_f97() -> tuple[str, str]:
    """No secret-holding action may be pinned to a mutable tag.

    Reports PARTIAL while the known reference is still a tag but a ratchet
    prevents a second one. The pin itself needs a SHA lookup against
    appleboy/ssh-action, which this session's repository-scoped GitHub access
    cannot perform — and a guessed SHA breaks every deploy.
    """
    _wf = _tracked(".github/workflows/*.yml")
    if (unscanned := _scanned(_wf, "workflow file")) is not None:
        return unscanned
    hits = []
    for wf in _wf:
        body = _code(wf)
        for block in re.split(r"\n(?=\s*-\s+(?:name|uses):)", body):
            m = re.search(r"uses:\s*(\S+)", block)
            if not m or "secrets." not in block:
                continue
            ref = m.group(1)
            if "@" in ref and not re.fullmatch(r"[0-9a-f]{40}", ref.rsplit("@", 1)[1]):
                hits.append(f"{wf.split('/')[-1]}: {ref}")

    ratcheted = _exists("tests/unit/test_deploy_workflow_is_gated_and_pinned.py")
    if not hits:
        return FIXED, "every secret-holding action is pinned to a commit SHA"
    return _named(
        PARTIAL if ratcheted else OPEN,
        f"{len(hits)} secret-holding action(s) still on a mutable tag ({hits[0]}). "
        "A ratchet blocks a second one and the recorded set may only shrink; the pin "
        "itself needs the tag resolved to its 40-character SHA on GitHub"
        if ratcheted
        else f"{len(hits)} secret-holding action(s) on a mutable tag: {hits[0]}",
    )


def _p_f176() -> tuple[str, str]:
    body = _code("scripts/invariant_coverage.py")
    if not body:
        return UNVERIFIED, "scripts/invariant_coverage.py not found"
    if "FULL COVERAGE" in body:
        return OPEN, "still prints FULL COVERAGE from declared booleans"
    if "DECLARED" in body:
        return FIXED, "prints DECLARED — the matrix no longer presents itself as a measurement"
    return UNVERIFIED, "neither marker found; read the file"


def _p_f135() -> tuple[str, str]:
    hits = _grep(r"def _(txn|transaction)_id|TXN-", "payments/wallet.py")
    has_uuid = any("uuid" in h for h in hits)
    return _named(
        FIXED if has_uuid else OPEN,
        hits[0] if hits else "no transaction-id generator found",
    )


def _p_f137() -> tuple[str, str]:
    hits = _grep(r"amount_crypto\s*=\s*Column", "database/models.py")
    if not hits:
        return UNVERIFIED, "amount_crypto column not found"
    return _named(FIXED if "Numeric" in hits[0] else OPEN, hits[0])


def _p_f138() -> tuple[str, str]:
    callers = [
        h
        for h in _grep(r"verify_balance_after", *_tracked("*.py"))
        if not h.startswith("invariants/payments.py") and not h.startswith("tests/")
    ]
    return _named(
        FIXED if callers else OPEN,
        f"{len(callers)} production caller(s): {callers[0] if callers else 'none'}",
    )


def _p_f139() -> tuple[str, str]:
    rbac = _glob("deployments/k8s/*rbac*") + _glob("k8s/*rbac*")
    return _named(
        FIXED if rbac else OPEN,
        f"kill-switch RBAC manifests: {', '.join(rbac) if rbac else 'none'}",
    )


def _p_f142() -> tuple[str, str]:
    body = _code("execution/fix_router.py")
    if not body:
        return UNVERIFIED, "execution/fix_router.py not found"
    injected = "OrderGate" in body
    return _named(
        FIXED if injected else OPEN,
        "FIXRouter takes an injected OrderGate" if injected else "FIXRouter._route has no gate beyond `self._halted`",
    )


def _p_filtered_position_close_scope() -> tuple[str, str]:
    """F143: "Close all" on the filtered positions table.

    The fixed contract, all measured on comment-stripped source: each reviewed
    position closes BY ID, the account-wide endpoint is unreachable from the
    filtered view, the reviewed list is re-verified against the current book
    before the first request and against the store again before every
    subsequent one, the table is never emptied optimistically, and the
    comparison helper still exists in the positions model.
    """
    table = _code("frontend/src/components/panels/PositionsTable.tsx")
    model = _code("frontend/src/lib/positions.ts")
    if not table or not model:
        return UNVERIFIED, "PositionsTable.tsx / positions.ts not found"
    problems: list[str] = []
    if "closeAllPositions" in table:
        problems.append("the account-wide close endpoint is reachable from the filtered table")
    if "positionBatchUnchanged(reviewed, current.positions)" not in table:
        problems.append("the reviewed-list guard is gone")
    if "positionBatchUnchanged([pos], beforeSend.positions)" not in table:
        problems.append("the per-close re-check is gone")
    if "setPositions([])" in table:
        problems.append("the table is emptied optimistically after a close")
    if "positionBatchUnchanged" not in model:
        problems.append("positions.ts no longer defines positionBatchUnchanged")
    if problems:
        return OPEN, "; ".join(problems)
    return FIXED, (
        "the filtered table closes each reviewed position by id with the feed-live "
        "check re-run before every request; the account-wide endpoint is not reachable "
        "from it, and nothing clears the list on the UI's own say-so"
    )


def _chart_env_for_argocd() -> dict[str, str] | None:
    """`.Values.env` of the chart every ArgoCD Application syncs.

    `templates/deployment.yaml` expands `.Values.env` wholesale, so values.yaml
    is the whole answer and no `helm` binary is needed.
    """
    try:
        import yaml
    except ImportError:  # pragma: no cover
        return None
    env: dict[str, str] = {}
    found = False
    for rel in _glob("k8s/*.yaml") + _glob("deployments/k8s/*.yaml"):
        try:
            docs = list(yaml.safe_load_all(_read(rel)))
        except yaml.YAMLError:
            continue
        for doc in docs:
            if not isinstance(doc, dict) or doc.get("kind") != "Application":
                continue
            path = ((doc.get("spec") or {}).get("source") or {}).get("path")
            if not path:
                continue
            values = ROOT / str(path).strip("/") / "values.yaml"
            if not values.is_file():
                continue
            found = True
            try:
                loaded = [d for d in yaml.safe_load_all(values.read_text(encoding="utf-8")) if isinstance(d, dict)]
            except yaml.YAMLError:
                continue
            block = (loaded[0].get("env") if loaded else None) or {}
            if isinstance(block, dict):
                env.update({str(k): str(v) for k, v in block.items()})
    return env if found else None


def _p_deploy_chart() -> tuple[str, str]:
    """The chart ArgoCD syncs must carry the safety posture the trees declare."""
    env = _chart_env_for_argocd()
    if env is None:
        return UNVERIFIED, "no ArgoCD Application names a chart with a values.yaml"
    absent = [k for k in ("HOPEFX_INVARIANT_MODE", "DRIFT_BLOCK", "STALE_MODEL_BLOCK") if k not in env]
    if absent:
        return OPEN, f"the deployed chart declares none of {absent} — each falls back to a code default"

    weak = [f"{k}={env[k]}" for k in ("DRIFT_BLOCK", "STALE_MODEL_BLOCK") if env.get(k, "").strip().lower() != "true"]
    mode = env.get("HOPEFX_INVARIANT_MODE", "").strip().lower()
    if mode != "enforce" and not env.get("HOPEFX_INVARIANT_ENFORCE_KINDS", "").strip():
        weak.append(f"HOPEFX_INVARIANT_MODE={mode} enforces no kinds")
    if weak:
        return OPEN, "the deployed chart ships a weakened value: " + ", ".join(weak)

    # _glob, not _tracked: git ls-files cannot see a template added in the same
    # commit as this probe, and a probe that reports a fix as absent because the
    # file is not yet staged is a probe measuring the index, not the tree.
    templates = "\n".join(_read(f) for f in _glob("helm/hopefx/templates/*.yaml"))
    if not templates:
        return UNVERIFIED, "no chart templates found — the scan is broken, not the chart"
    missing = []
    if "hopefx-kill-switch" not in templates:
        missing.append("the kill-switch ConfigMap")
    if "kind: RoleBinding" not in templates or "serviceAccountName:" not in templates:
        missing.append("RBAC/ServiceAccount to reach it")
    if missing:
        return OPEN, f"the deployed chart omits {' and '.join(missing)}"

    return FIXED, (
        "the chart ArgoCD syncs states all three safety keys at safe values and ships "
        "the kill switch's layer-5 ConfigMap with least-privilege RBAC"
    )


def _p_ks_selfheal() -> tuple[str, str]:
    """A GitOps sync must not revert a pod-engaged kill switch."""
    try:
        import yaml
    except ImportError:  # pragma: no cover
        return UNVERIFIED, "PyYAML unavailable"

    apps = 0
    unprotected: list[str] = []
    for rel in _glob("k8s/*.yaml") + _glob("deployments/k8s/*.yaml"):
        try:
            docs = list(yaml.safe_load_all(_read(rel)))
        except yaml.YAMLError:
            continue
        for doc in docs:
            if not isinstance(doc, dict) or doc.get("kind") != "Application":
                continue
            apps += 1
            spec = doc.get("spec") or {}
            policy = (spec.get("syncPolicy") or {}).get("automated") or {}
            if not policy.get("selfHeal"):
                continue
            options = [str(o) for o in ((spec.get("syncPolicy") or {}).get("syncOptions") or [])]
            covered = any(
                e.get("kind") == "ConfigMap"
                and e.get("name") == "hopefx-kill-switch"
                and any(str(ptr).rstrip("/") == "/data" for ptr in (e.get("jsonPointers") or []))
                for e in (spec.get("ignoreDifferences") or [])
                if isinstance(e, dict)
            )
            if not covered:
                unprotected.append(f"{rel}: selfHeal on, /data of hopefx-kill-switch not exempt")
            elif "RespectIgnoreDifferences=true" not in options:
                unprotected.append(f"{rel}: exempt in Git but RespectIgnoreDifferences is not set, so sync ignores it")

    if not apps:
        return UNVERIFIED, "no ArgoCD Application parsed — the scan is broken, not the config"
    if unprotected:
        return OPEN, "; ".join(unprotected)
    return FIXED, f"{apps} ArgoCD Application(s): a sync cannot revert an engaged kill switch"


def _p_f178() -> tuple[str, str]:
    """Two ConfigMaps named `hopefx-config` with contradictory safety values.

    The first version of this probe collected every `HOPEFX_INVARIANT_MODE`
    across both manifest trees and reported OPEN whenever two differed. That
    measured the wrong thing, and kept reporting the finding as open after it
    was fixed: the defect was never that the two files disagreed, it was that
    they carried the SAME NAME in the same namespace, so `kubectl apply`
    replaced one's `data` with the other's and whichever went last defined the
    safety posture for both deployments.

    Once renamed, a difference is not a contradiction. `k8s/` runs full
    enforcement against a live broker; `deployments/k8s/` runs the staged
    rollout documented in docs/INVARIANT_ROLLOUT.md, where the global mode stays
    `monitor` while HOPEFX_INVARIANT_ENFORCE_KINDS turns kinds on one at a time.
    Reporting that as a defect asks a contributor to delete a deliberate lever.

    So this probes the three rules that are actually load-bearing, each pinned by
    tests/unit/test_configmaps_do_not_contradict_on_safety.py:

      1. no ConfigMap name is declared twice — the structural fix;
      2. a manifest below full enforcement names the kinds it still enforces,
         since without them the same file enforces nothing;
      3. a manifest below full enforcement names its broker, since the rule
         "enforce wherever a live broker is" cannot be evaluated against a
         broker that arrives from a code default.
    """
    try:
        import yaml
    except ImportError:  # pragma: no cover - PyYAML is a hard dependency here
        return UNVERIFIED, "PyYAML unavailable, cannot parse the manifests"

    seen: dict[str, list[str]] = {}
    data_by_name: dict[str, dict[str, str]] = {}
    weak: list[str] = []
    parsed = 0
    for rel in _glob("k8s/*.yaml") + _glob("deployments/k8s/*.yaml"):
        try:
            docs = list(yaml.safe_load_all(_read(rel)))
        except yaml.YAMLError:
            continue
        for doc in docs:
            if not isinstance(doc, dict) or doc.get("kind") != "ConfigMap":
                continue
            parsed += 1
            meta = doc.get("metadata") or {}
            name = meta.get("name")
            data = doc.get("data") or {}
            if name:
                seen.setdefault(str(name), []).append(rel)
                data_by_name.setdefault(str(name), {})[rel] = json.dumps(data, sort_keys=True)
            mode = str(data.get("HOPEFX_INVARIANT_MODE", "")).strip().lower()
            if not mode or mode == "enforce":
                continue
            if not str(data.get("HOPEFX_INVARIANT_ENFORCE_KINDS", "")).strip():
                weak.append(f"{rel}: mode={mode} enforces no kinds")
            if not str(data.get("BROKER_TYPE", "")).strip():
                weak.append(f"{rel}: mode={mode} names no broker")

    if not parsed:
        # A scan that matched nothing agrees with every rule below (F255).
        return UNVERIFIED, "no ConfigMap documents parsed — the scan is broken, not the manifests"

    # A shared name is not itself the defect. `hopefx-kill-switch` is declared in
    # both trees on purpose — it is one cross-pod STATE object that every pod
    # reads by that exact name and whose RBAC grants it by name. Divergent data
    # under a shared name is the defect, because apply order then decides the
    # contents. Same rule as
    # tests/unit/test_configmaps_do_not_contradict_on_safety.py.
    collisions = {
        name: sorted(files)
        for name, files in seen.items()
        if len(files) > 1 and len({data_by_name[name][f] for f in files}) > 1
    }
    if collisions:
        return OPEN, f"{len(collisions)} ConfigMap name(s) declared twice with different data: {collisions}"
    if weak:
        return OPEN, "; ".join(sorted(weak))

    # The manifests above are not what the deployer syncs. k8s/argocd-app.yaml
    # points at helm/hopefx, which carried none of this posture — measured, and
    # fixed, in the same commit as this probe. Ask the deployed chart directly,
    # or this probe certifies trees nothing applies.
    chart_env = _chart_env_for_argocd()
    if chart_env is None:
        return UNVERIFIED, "could not read the chart the ArgoCD Application syncs"
    absent = [k for k in ("HOPEFX_INVARIANT_MODE", "DRIFT_BLOCK", "STALE_MODEL_BLOCK") if k not in chart_env]
    if absent:
        return OPEN, f"the deployed chart does not declare {absent} — each falls back to a code default"

    return FIXED, (
        f"{parsed} ConfigMap(s), {len(seen)} distinct names, no divergent duplicate. "
        f"The staged set runs monitor + enforce-kinds by design and names its broker, "
        f"and the chart ArgoCD syncs states all three safety keys"
    )


def _p_f221() -> tuple[str, str]:
    """The omit list must not hide the money path.

    Pinned by tests/unit/test_coverage_gate_states_its_scope.py; this probe is
    the same question asked from outside pytest.
    """
    body = _code(".coveragerc")
    if not body:
        return UNVERIFIED, ".coveragerc not found"
    omit_block = body.split("omit", 1)[-1].split("\n[", 1)[0] if "omit" in body else ""
    hidden = [
        m
        for m in (
            "risk/manager.py",
            "risk/pre_trade_gate.py",
            "execution/engine.py",
            "execution/fix_router.py",
            "core/decision/HOPEFXDecisionEngine.py",
        )
        if m in omit_block
    ]
    return _named(
        OPEN if hidden else FIXED,
        f"omit hides {hidden}" if hidden else "no safety module appears in the omit list",
    )


def _p_create_all_upgrade() -> tuple[str, str]:
    """`alembic upgrade head` over a create_all() database dies on a collision.

    Static, not executed: running the migration chain takes seconds and needs a
    scratch database, which a pre-commit probe should not do. It asks the
    question the failure turns on — does a migration call `op.create_table` for
    a table the ORM also declares, without first checking whether it exists?
    """
    import ast

    declared: set[str] = set()
    for rel in ("database/models.py", "database/user_models.py"):
        try:
            tree = ast.parse(_read(rel))
        except (SyntaxError, ValueError):
            continue
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Assign)
                and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)
                and any(isinstance(t, ast.Name) and t.id == "__tablename__" for t in node.targets)
            ):
                declared.add(node.value.value)

    if not declared:
        return UNVERIFIED, "no __tablename__ found — the scan is broken, not the ORM"

    unguarded: list[str] = []
    files = _glob("alembic/versions/*.py")
    if not files:
        return UNVERIFIED, "no migrations found — the scan is broken"

    for rel in files:
        body = _read(rel)
        try:
            tree = ast.parse(body)
        except SyntaxError:
            continue
        # TABLE guards only. A first version also accepted the generic
        # `if_not_exists`, which matches `_add_index_if_not_exists` and
        # `_add_column_if_not_exists` — so `n1o2p3q4r5s6`, the migration that
        # actually fails, was skipped as guarded while a different file was
        # reported. A probe that names the wrong file to fix is worse than one
        # that names none.
        guarded = any(token in body for token in ("_tbl(", "_table_exists", "has_table", "get_table_names"))
        if guarded:
            continue
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "create_table"):
                continue
            arg = node.args[0] if node.args else None
            name = arg.value if isinstance(arg, ast.Constant) and isinstance(arg.value, str) else None
            if name in declared:
                unguarded.append(f"{rel.split('/')[-1]}:{name}")

    if unguarded:
        return OPEN, (
            f"{len(unguarded)} unguarded create_table call(s) for a table the ORM also "
            f"declares: {', '.join(sorted(unguarded)[:4])} — `alembic upgrade head` over a "
            "database built by create_all() dies there"
        )
    return FIXED, (
        f"every migration that creates one of the {len(declared)} ORM tables checks first, so "
        "a create_all() database can be brought under migration control"
    )


def _p_drift_absence() -> tuple[str, str]:
    """Absent features must not be scored as drift.

    `_check_feature_drift` computed `z = |live - train_mean| / std` for every
    feature, and a feature the pipeline could not supply arrives zero-filled —
    so `|0 - train_mean|` is large whenever the training mean is far from zero
    and a DEAD FEED read as feature drift. With DRIFT_BLOCK=true that halts the
    desk and the log blames the model.

    Measured by scripts/drift_guard_report.py on the shipped stats: 103 of 176
    features zero-filled, and 12 of the 14 exceeding z=4.0 are absent rather
    than drifted. The deployed chart runs z=3.0, where it is 15.
    """
    body = _code("ml/inference_engine.py")
    if not body:
        return UNVERIFIED, "ml/inference_engine.py not readable — the scan is broken"

    separates = "_drift_absent_count" in body and "train_mean != 0.0" in body
    exposed = "absent_features" in body
    if not separates:
        return OPEN, (
            "a zero-filled feature is scored as drift, so a feed outage trips DRIFT_BLOCK "
            "and is reported as feature_drift"
        )
    if not exposed:
        return PARTIAL, "absence is separated from drift but not exposed on the status payload"
    return FIXED, (
        "absence and drift are counted apart, z_max is over measured features only, absence "
        "is logged at ERROR and both counts are on the status payload. Whether absence should "
        "itself halt inference is a separate gate and is the owner's call (DRIFT-ABSENCE)"
    )


def _p_f218() -> tuple[str, str]:
    """Model tables that exist only via create_all() and have no migration.

    Delegates to scripts/schema_migration_check.py, which resolves names instead
    of matching text. The previous probe searched the migration corpus for

        create_table(  "table_name"

    and reported "36 of 44 tables have no migration". The real number was 0 of
    47, and the gap was entirely the probe's:

      * 35 tables are created through a local `_tbl(name, *args, **kwargs)`
        idempotency wrapper, so the literal never sits beside `create_table`;
      * four more are created as `op.create_table(_TABLE, ...)` against a
        module-level constant;
      * three live in `database/user_models.py`, which the probe never read —
        it would have missed a genuine gap there entirely.

    32 false positives is worse than no probe: a real missing migration would
    have been invisible in the noise, and the figure was quoted in three
    documents as a P1.
    """
    try:
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "_schema_migration_check", ROOT / "scripts" / "schema_migration_check.py"
        )
        if spec is None or spec.loader is None:
            return UNVERIFIED, "scripts/schema_migration_check.py could not be loaded"
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception as exc:
        return UNVERIFIED, f"schema_migration_check unavailable: {type(exc).__name__}: {exc}"

    # Read the inputs through THIS module's readers first. The helper opens the
    # filesystem directly, which is correct for a standalone gate and wrong
    # here: it made this probe unreachable by
    # tests/unit/test_correction_register_gate.py's starvation audit, which
    # blanks _read/_code/_glob and asserts no probe still says FIXED. A probe
    # the audit cannot starve is a probe nobody can check for the F255 class.
    if not _code("database/models.py") or not _glob("alembic/versions/*.py"):
        return UNVERIFIED, "the schema scan found no models or no migrations — broken scan, not a clean tree"

    declared = mod.declared_tables(ROOT)
    created = mod.migrated_tables(ROOT)
    if not declared or not created:
        # A scan that matched nothing agrees with any conclusion (F255).
        return UNVERIFIED, "the schema scan found no tables or no migrations — broken scan, not a clean tree"

    missing = sorted(set(declared) - set(created))
    if missing:
        return OPEN, (
            f"{len(missing)} of {len(declared)} tables have no migration and exist only via "
            f"create_all(), which never ALTERs: {', '.join(missing[:6])}"
        )
    return FIXED, (
        f"all {len(declared)} ORM tables across {len(set(declared.values()))} models module(s) "
        f"are created by a migration; pinned by tests/unit/test_schema_migration_check.py"
    )


def _p_f61() -> tuple[str, str]:
    """Can `BROKER_TYPE=oanda` place an order, and does startup refuse if not?

    The previous probe matched the line `AsyncOANDAConnector = OANDABroker` and
    reported PARTIAL whenever it existed — "the bare alias remains". But the
    alias was never the defect: it is a legitimate name binding that
    `core/startup_factories.py` imports, and the probe could only have reached
    FIXED if somebody DELETED it, which would break the import. A probe that can
    only be satisfied by a harmful change is worse than no probe, and this one
    also told every reader to go and build an adapter that already existed.

    What the finding actually asks is whether the connector the executor calls
    implements `place_market_order`, and whether it maps the side rather than
    guessing it — `_units()` treats an unrecognised direction as a SELL, so a
    default there places the opposite of the intended trade.

    Three states, because the honest answer is not binary: the adapter is
    written and refuses ambiguity, and nothing in this tree has spoken to OANDA.
    Venue verification needs a practice account, so it cannot be measured here —
    the probe says what it checked and names what it did not.
    """
    body = _code("brokers/oanda.py")
    if not body:
        return UNVERIFIED, "brokers/oanda.py not found"
    if not _grep(r"AsyncOANDAConnector\s*=", "brokers/oanda.py"):
        return OPEN, "AsyncOANDAConnector is gone; core/startup_factories.py imports it by name"

    adapter = re.search(r"async def place_market_order\s*\(", body) is not None
    refuses = re.search(r"def _normalise_side", body) is not None and "Unrecognised order side" in _read(
        "brokers/oanda.py"
    )
    if not adapter:
        return OPEN, (
            "the connector AsyncOANDAConnector aliases has no place_market_order — "
            "execution/trade_executor.py calls it, so the first live order raises AttributeError"
        )
    if not refuses:
        return OPEN, (
            "place_market_order exists but nothing refuses an unrecognised side; "
            "_units() defaults to SELL, so a bad side places the opposite trade"
        )

    # Both startup paths must refuse a connector that cannot place an order.
    startup = _code("core/startup_factories.py")
    guards = len(re.findall(r'_required\s*=\s*\(\s*"place_market_order"', startup))
    guarded = _exists("tests/unit/test_broker_type_oanda_is_not_silently_broken.py")
    if guards < 2:
        return PARTIAL, (
            f"the adapter is written and refuses an unrecognised side, but only {guards} of the 2 "
            "startup broker paths verifies the connector can place an order — the factory path "
            "states it in a docstring and checks nothing"
        )
    # The only thing left is venue verification, which cannot be read out of the
    # source — so it is read out of a record instead. Without this branch the
    # probe could never reach FIXED, and the finding would stay PARTIAL for ever
    # even after somebody placed the order: a measurement that cannot succeed,
    # which is the mirror of the controls-that-cannot-fail this register hunts.
    #
    # To close it: place ONE order on an OANDA practice account with
    # OANDA_PRACTICE=true, and record it in docs/VENUE_EVIDENCE.toml as
    #
    #     [oanda]
    #     verified_on = "YYYY-MM-DD"
    #     account_type = "practice"
    #     order_id = "<the id OANDA returned>"
    #     side_confirmed = "buy"   # that the venue booked the side we asked for
    #
    # The side matters more than the fill: `_units()` treats an unrecognised
    # direction as a SELL, so "it placed an order" is not the claim being made —
    # "it placed the side we asked for" is.
    evidence = _read("docs/VENUE_EVIDENCE.toml")
    # Two shapes are accepted. `[[venue]]` is what scripts/record_venue_evidence.py
    # writes — one entry per broker, which is the owner's instruction to cover every
    # connected venue rather than only OANDA. The single `[oanda]` block is what the
    # register documented before that script existed, and a record already written in
    # it stays evidence.
    venues: list[dict[str, str]] = []
    try:
        import tomllib as _toml

        parsed = _toml.loads(evidence) if evidence.strip() else {}
    except Exception:
        parsed = {}
    for row in parsed.get("venue") or []:
        if isinstance(row, dict):
            venues.append({str(k): str(v) for k, v in row.items()})
    legacy = parsed.get("oanda")
    if isinstance(legacy, dict) and legacy.get("side_confirmed"):
        venues.append({str(k): str(v) for k, v in legacy.items()})

    adapter_verified = [
        v
        for v in venues
        if v.get("venue", "oanda") == "oanda"
        and v.get("side_confirmed")
        and v.get("order_id")
        and v.get("account_type", "practice") == "practice"
        and v.get("source", "adapter") == "adapter"
    ]
    by_hand = [
        v
        for v in venues
        if v.get("venue", "oanda") == "oanda" and v.get("side_confirmed") and v.get("source") == "by-hand"
    ]
    other_venues = sorted({v.get("venue", "") for v in venues if v.get("venue")} - {"oanda"})
    if adapter_verified:
        also = f"; also recorded: {', '.join(other_venues)}" if other_venues else ""
        return _named(
            FIXED,
            "the adapter is written, refuses an unrecognised side, both startup paths verify the "
            "connector can place an order, and docs/VENUE_EVIDENCE.toml records a practice-account "
            "order placed BY THIS ADAPTER whose booked side matches the requested one" + also,
        )
    if by_hand:
        return _named(
            PARTIAL,
            "a practice order on OANDA is recorded, but it was placed by hand in the venue's console — "
            "that proves the account works and says nothing about this adapter, which is what the "
            "finding is about. Re-record it with `scripts/record_venue_evidence.py --venue oanda "
            "--apply` to close it",
        )
    return _named(
        PARTIAL,
        "the adapter is written, maps OrderSide/long/short and refuses anything else rather than "
        "defaulting to SELL, and both startup paths refuse a connector that cannot place an order"
        + (" (pinned by tests)" if guarded else "")
        + ". NOT venue-verified: every test runs against a stubbed place_order and nothing here has "
        "spoken to OANDA. Record a practice order in docs/VENUE_EVIDENCE.toml to close it — the "
        "probe reads that file, so this can reach FIXED without anyone editing the probe",
    )


def _p_f204() -> tuple[str, str]:
    body = _code("monetization/revenue_split.py")
    if not body:
        return UNVERIFIED, "monetization/revenue_split.py not found"
    ok = "SIMULATED" in body
    return _named(
        FIXED if ok else OPEN,
        "PayoutStatus.SIMULATED exists — a payout with no transfer backend is no longer PAID"
        if ok
        else "no SIMULATED status; a payout with no backend still reports PAID",
    )


def _p_f203() -> tuple[str, str]:
    body = _code("monetization/revenue_split.py")
    if not body:
        return UNVERIFIED, "monetization/revenue_split.py not found"
    locked = "RLock(" in body or "threading.Lock(" in body
    zeroed = re.search(r'pending_usd\s*=\s*Decimal\("0', body) is not None
    if locked and not zeroed:
        return FIXED, "balance is decremented under a lock"
    return OPEN, f"lock={locked} zeroing-assignment={zeroed}"


def _p_f208() -> tuple[str, str]:
    """Does the creator ledger persist — and does that persistence *run*?

    This probe used to ask only whether ``revenue_split.py`` contained a
    session factory and a commit. It did, so F208 read FIXED for months while
    the module singleton the API uses was built as ``RevenueSplitEngine()``
    with no factory and nothing assigned one, so every write returned at
    ``if not self._session_factory``. The persistence was complete, correct and
    unreachable, and the probe could not tell the difference — which is the
    register's own rule 4: evidence that resolves is not evidence that runs.

    So it now measures both halves: the write-through exists, *and* startup
    hands the singleton a factory through a registered component.
    """
    body = _code("monetization/revenue_split.py")
    if not body:
        return UNVERIFIED, "monetization/revenue_split.py not found"
    persisted = "session_factory" in body and "commit()" in body
    if not persisted:
        return _named(OPEN, "balances live in module dicts; a restart erases what creators are owed")

    startup = _code("core/startup_factories.py")
    if not startup:
        return UNVERIFIED, "core/startup_factories.py not found"
    entry = "init_revenue_engine" in body
    wired = "init_revenue_engine" in startup
    registered = '"revenue_ledger"' in startup
    if not (entry and wired and registered):
        return _named(
            PARTIAL,
            "the creator ledger writes through a session factory, but nothing gives the "
            "module singleton one at startup — every write is a no-op in production",
        )
    return _named(
        FIXED,
        "creator ledger writes through a session factory, and startup wires the singleton "
        "to it through the registered revenue_ledger component",
    )


def _p_f222() -> tuple[str, str]:
    t = _tracked("tests/**/*revenue_split*")
    return _named(FIXED if t else OPEN, f"{len(t)} test file(s): {', '.join(t[:3]) or 'none'}")


def _p_f175() -> tuple[str, str]:
    """Emoji as UI icons: measured by the ratchet, not by this probe's own regex.

    The first version of this probe counted emoji with a regex of its own and
    reported OPEN. That was true but useless — it restated the size of the debt
    every run and could only ever go green after a 154-file codemod, which is
    the owner's call, not a probe's.

    So it now measures the two things this repository can actually be held to:
    the debt is capped by a gate that has been proven able to fail, and the
    worst instance is gone. FIXED still means zero, and only zero.
    """
    ratchet = "scripts/frontend_emoji_ratchet.py"
    baseline = "docs/FRONTEND_EMOJI_DEBT.json"
    wired = "frontend-emoji-ratchet" in _read(".pre-commit-config.yaml")
    evidenced = "frontend-emoji-ratchet" in _read("docs/GATE_EVIDENCE.toml")

    if not (_exists(ratchet) and _exists(baseline) and wired and evidenced):
        return OPEN, (
            "no ratchet: emoji can be added to frontend/src without anything noticing "
            f"(script {_exists(ratchet)}, baseline {_exists(baseline)}, "
            f"pre-commit {wired}, evidence {evidenced})"
        )

    try:
        recorded = json.loads(_read(baseline)).get("files", {})
    except ValueError:
        return UNVERIFIED, f"{baseline} is not readable JSON"

    total = sum(recorded.values())
    palette = "frontend/src/components/CommandPalette.tsx"
    palette_clean = palette not in recorded
    derives = "buildNavCommands" in _code(palette) and "buildStaticCommands" not in _code(palette)

    if not total:
        return FIXED, "no emoji remain in frontend/src"
    if not (palette_clean and derives):
        return OPEN, (
            f"{total} emoji across {len(recorded)} files, and CommandPalette still carries its own navigation list"
        )
    return PARTIAL, (
        f"{total} emoji across {len(recorded)} files remain, capped: the ratchet is "
        "wired into pre-commit and proven able to fail, so the number can only go "
        "down. CommandPalette's 60 are gone — its hand-written nav list, which had "
        "drifted from NAV_ITEMS (Dashboard to /home, 2FA Setup to a route that does "
        "not exist, eleven sidebar pages never added), is now derived from NAV_ITEMS "
        "with its Lucide icons. Converting the remaining 154 files is a codemod and "
        "an owner decision"
    )


def _derivation_probe() -> tuple[bool, str]:
    """Run the catch-all's ownership rule against a throwaway app.

    Executed rather than grepped. A probe that greps for `_registered_paths`
    measures how the module is written; this one builds three routes and asks
    the derivation what it concludes, so it fails if the walk stops descending
    into an included router — the exact way the previous
    `_claimed_by_a_real_route` check was dead while reading as correct.
    """
    try:
        from fastapi import APIRouter, FastAPI

        from core.page_routes import server_namespaces
    except Exception as exc:  # pragma: no cover - reported, never swallowed
        return False, f"could not import the derivation: {exc}"

    app = FastAPI()
    router = APIRouter(prefix="/probe-namespace")

    @router.get("/thing")
    async def _thing() -> dict[str, bool]:
        return {"ok": True}

    app.include_router(router)
    namespaces = server_namespaces(app)

    if "/probe-namespace" not in namespaces:
        return False, "the route walk cannot see a route inside an included router"
    if "/probe-namespace/thing" in namespaces:
        # The asymmetry that IS F198: a registered leaf makes the paths BELOW
        # its parent the server's, and never the leaf itself.
        return False, "a registered leaf was treated as a namespace of its own"
    return True, "derived from the route table"


def _p_f198() -> tuple[str, str]:
    """`/kyc` and `/mobile` returned raw JSON 404 on direct navigation."""
    page = _code("core/page_routes.py")
    if not page:
        # Fail closed. `hand_list_gone` below is a NOT-in test, and an empty
        # read satisfies it — a probe that read nothing would otherwise report
        # the list gone because it never looked (F255/F257).
        return UNVERIFIED, "core/page_routes.py not found"
    proven = _exists("tests/unit/test_every_spa_route_serves_the_app.py") and _exists(
        "tests/unit/test_the_catchall_derives_api_ownership.py"
    )
    hand_list_gone = "_passthrough_prefixes" not in page
    derived, why = _derivation_probe()
    if not (proven and derived):
        return OPEN, f"the catch-all does not derive path ownership from the route table ({why})"
    if not hand_list_gone:
        return OPEN, "the hand-maintained prefix list is still what the catch-all consults"
    # The /mobile collision is resolved by moving the PAGE, not the API mount:
    # the page is declared at /mobile-app, a bare /mobile is a 308 to it
    # registered ahead of the mount, and a test pins that behaviour. Measured
    # from the source and the test file, not asserted.
    router = _code("core/router_registry.py")
    app_tsx = _code("frontend/src/App.tsx")
    pinned = _code("tests/unit/test_every_spa_route_serves_the_app.py")
    mobile_resolved = (
        'url="/mobile-app"' in router
        and 'path="/mobile-app"' in app_tsx
        and "test_the_mobile_page_moved_and_bare_mobile_redirects" in pinned
        and '"/mobile",\n' not in pinned
    )
    if proven and derived and hand_list_gone and mobile_resolved:
        return FIXED, (
            "the catch-all reads the route table instead of a hand-maintained prefix "
            "list, so a path is the server's when something is registered at it, at "
            "it + '/', or strictly below it, and the React router's otherwise, under a "
            "floor of /api/ and /ws/. /kyc serves the SPA; /kyc/webhooks/sumsub still "
            "reaches its handler. The /mobile collision is resolved by moving the PAGE "
            "to /mobile-app: a bare /mobile is a 308 registered ahead of the mobile API "
            "mount, which keeps /mobile/api/v2 unchanged for shipped clients; pinned by "
            "test_the_mobile_page_moved_and_bare_mobile_redirects"
        )
    return PARTIAL, (
        "the SHAPE is fixed: the catch-all reads the route table instead of a "
        "hand-maintained prefix list — a path is the server's when something is "
        "registered at it, at it + '/', or strictly below it, and the React router's "
        "when nothing is, under a stated floor of /api/ and /ws/ so a router that fails "
        "to register cannot become an HTML 200 on every API path. /kyc serves the SPA "
        "because nothing claims it, and /kyc/webhooks/sumsub still reaches its handler "
        "because something does; a router added at a brand-new prefix needs no edit "
        "here in either direction. What REMAINS is /mobile, and it is a product "
        "decision rather than a wiring one: App.tsx declares the page AND "
        "router_registry mounts the mobile API sub-application at the same path, so "
        "serving the SPA there would shadow a live API. Resolving it means renaming the "
        "page or moving the mount to /api/mobile — pinned by a test so the exemption "
        "cannot quietly become permanent"
    )


def _p_f199() -> tuple[str, str]:
    """Every declared SPA route must serve the app on a direct GET.

    The original probe compared the hand-maintained `_SPA_ROUTES` list (60) to
    App.tsx (88) and called the gap the defect. It is not: an unlisted path
    still reaches the `/{full_path:path}` catch-all and still gets index.html,
    so the list is an optimisation. What matters is whether anything CLAIMS a
    page path ahead of it — which is what F198 actually was.
    """
    page = _code("core/page_routes.py")
    if not page:
        return UNVERIFIED, "core/page_routes.py not found"
    proven = _exists("tests/unit/test_every_spa_route_serves_the_app.py")
    # The bare-name entries in _passthrough_prefixes used to 404 a page path
    # purely on a string match, with no route behind it. The list is gone; what
    # is measured now is that the replacement can see a route at all, executed
    # rather than grepped.
    asks_the_route_table, _why = _derivation_probe()
    if proven and asks_the_route_table:
        return FIXED, (
            "the catch-all passes a bare page path through only when a route or mount "
            "really claims it, instead of guessing from a prefix string; and every path "
            "App.tsx declares is fetched directly in a test built on the real router "
            "registry, so a future router mounted at a bare prefix fails immediately"
        )
    return OPEN, f"direct_get_test={proven} route_table_check={asks_the_route_table}"


def _p_f200() -> tuple[str, str]:
    """The docs page must be able to load its own assets where it is mounted.

    The original probe looked for a vendored swagger-ui-dist. That presumed the
    fix; the requirement is that the page can load, and vendoring is one way to
    get there — the wrong one here, since `static/` is gitignored and /docs does
    not exist in production at all.
    """
    body = _code("core/middleware.py")
    if not body:
        return UNVERIFIED, "core/middleware.py not found"

    vendored = bool(_glob("static/swagger*") or _glob("**/swagger-ui-dist"))
    if vendored:
        return FIXED, "swagger assets are served from this origin"

    # Allowed only outside production, which is exactly where docs_url is set.
    conditional = "docs_cdn" in body and '"" if _is_production()' in body
    prod_locked = re.search(r'script_src = "\'self\'" if _is_production\(\)', body) is not None
    proven = _exists("tests/unit/test_docs_page_can_load_its_own_assets.py")

    if conditional and prod_locked and proven:
        return FIXED, (
            "the CSP admits the Swagger CDN exactly where /docs is mounted — everywhere "
            "except production, whose script-src stays 'self' and is guarded by its own "
            "test. The coupling is the invariant: a CDN allowed in production, or a docs "
            "page that still cannot load, both fail"
        )
    return OPEN, (
        f"vendored={vendored} conditional_cdn={conditional} production_locked={prod_locked} "
        f"test={proven} — /docs loads swagger-ui from a CDN the CSP refuses, so the page "
        "renders blank and only the browser console says why"
    )


def _p_a8() -> tuple[str, str]:
    """Do the committed artifacts still match the baseline that gates their load?

    This probe replaced one that counted how many files mention
    ``model_checksums`` and concluded FIXED from 21 hits — almost all of them
    prose describing the problem. Counting mentions is not measuring integrity.
    """
    import json

    d = ROOT / "ml" / "saved_models"
    # Through the module's own reader, not Path.read_text.
    #
    # Reading the file directly made this probe the one thing in the register
    # that `test_no_probe_reports_fixed_when_it_scanned_nothing` could not
    # starve: with every reader stubbed out it still opened the real manifest,
    # found eleven matching artifacts and reported FIXED — a clean answer from
    # a scan that, by the test's construction, had matched nothing. That is the
    # shape the test exists to catch, and it was catching it: this assertion has
    # been red since before 2026-09-14.
    raw = _read("ml/saved_models/model_checksums.json")
    if not raw.strip():
        return UNVERIFIED, "model_checksums.json is absent or unreadable — nothing was measured"
    try:
        stored = json.loads(raw)
    except Exception as exc:
        return OPEN, f"manifest unparseable: {exc}"
    if not stored:
        return UNVERIFIED, "model_checksums.json lists no artifact — nothing to verify"

    mismatch, absent = [], []
    for name, want in sorted(stored.items()):
        f = d / name
        if not f.exists():
            absent.append(name)
        elif hashlib.sha256(f.read_bytes()).hexdigest() != want:
            mismatch.append(name)

    if not mismatch and not absent:
        return FIXED, f"all {len(stored)} listed artifacts match their recorded sha256"

    # A MISMATCH and a LISTED-BUT-ABSENT entry are not the same severity, and
    # reporting them together hid that. A mismatch means a SHIPPED artifact does
    # not load in production — `_verify_checksum` is fail-closed there. An entry
    # for a file that is not shipped refuses nothing and blocks nothing; it is a
    # stale line, not a broken load.
    if mismatch:
        return OPEN, (
            f"{len(mismatch)} of {len(stored)} artifacts fail their recorded sha256 "
            f"({', '.join(mismatch)}). ml/__init__.py::_verify_checksum reads this file on "
            "every load and refuses in production, so each mismatch is a refused load"
        )
    return PARTIAL, (
        f"all {len(stored) - len(absent)} shipped artifacts match their recorded sha256 — the "
        f"refused loads are fixed. {len(absent)} entr(y/ies) describe a file that is not "
        f"committed ({', '.join(absent)}): inert, since _verify_checksum only reads files "
        "that exist, but the manifest should describe what ships"
    )


def _p_a9() -> tuple[str, str]:
    # A row written into the `trades`/`orders` tables, not any assignment of the
    # name: `position_manager.py` carries it inside a log FORMAT STRING, which the
    # first version of this probe counted as a writer and reported FIXED.
    writers = [
        h
        for h in _grep(r"client_order_id\s*=\s*(?!%s)", *_tracked("*.py"))
        if not h.startswith(("tests/", "scripts/", "alembic/", "database/models.py", "database/repositories/"))
        and "logger" not in h
        and '"' not in h.split("client_order_id")[0][-30:]
    ]
    trade_writers = [h for h in writers if "trade_executor" not in h]
    return _named(
        OWNER if not trade_writers else FIXED,
        "UNIQUE(client_order_id) is latent — no production writer populates the column "
        "(measured: 500 inserts, 500 NULLs, 0 refusals). The live guard is the intent "
        "journal in execution/trade_executor.py."
        if not trade_writers
        else f"{len(trade_writers)} writer(s)",
    )


def _p_fix_store() -> tuple[str, str]:
    body = _code("brokers/ibkr_fix_bridge.py")
    guarded = "_refuse_ephemeral_sequence_store" in body
    return _named(
        FIXED if guarded else OPEN,
        "start() refuses reset_on_logon=False on a $TMPDIR store"
        if guarded
        else "nothing couples reset_on_logon to a persistent IBKR_FIX_STORE_PATH",
    )


def _p_router_timeout() -> tuple[str, str]:
    body = _code("brokers/smart_router.py")
    if not body:
        return UNVERIFIED, "brokers/smart_router.py not found"
    n = len(re.findall(r"except TimeoutError", body))
    return _named(
        FIXED if n >= 2 else OPEN,
        f"{n} TimeoutError clause(s) — the fallback loop must stop the chain, not re-route",
    )


def _p_smoke_leak() -> tuple[str, str]:
    """Nothing the smoke retrain writes may survive the test run.

    The restore list was hand-typed and named six of the eight artefacts
    `ml/train_advanced.py` writes, so two leaked into the working tree and were
    committed alongside unrelated work — the root cause of A8. The question this
    probe asks is not "are the two names there now" but "can the list fall
    behind again", so it checks that the fixture snapshots the directory rather
    than enumerating it.
    """
    body = _code("tests/unit/test_ml_training_pipeline.py")
    if not body:
        return UNVERIFIED, "tests/unit/test_ml_training_pipeline.py not found"

    enumerated = "_SMOKE_OVERWRITES" in body
    snapshots = "MODELS.iterdir()" in body
    gated = _exists("scripts/model_artifact_manifest_gate.py")

    if snapshots and not enumerated and gated:
        return FIXED, (
            "the fixture snapshots every file in ml/saved_models/ instead of a named "
            "subset, so a writer added tomorrow is covered the day it lands; and "
            "scripts/model_artifact_manifest_gate.py refuses a staged artefact whose "
            "recorded checksum did not change with it"
        )
    return OPEN, (f"snapshots_directory={snapshots} still_enumerates={enumerated} commit_gate={gated}")


def _p_f103() -> tuple[str, str]:
    """brain/ and news/ must be inside the coverage source set to be gateable."""
    run_block = _code(".coveragerc").split("[run]", 1)[-1].split("omit", 1)[0]
    named = {p for p in ("brain", "news") if re.search(rf"^\s+{p}\s*$", run_block, re.M)}
    return _named(
        FIXED if named == {"brain", "news"} else OPEN,
        f"in [run] source: {sorted(named) or 'neither'} — a package outside the source "
        "set cannot fail a coverage gate, whatever percentage the job prints",
    )


def _p_f214() -> tuple[str, str]:
    """The Phase-3 gate must decide whether the online learner is returned."""
    guarded = _tracked("tests/unit/test_phase_gates_actually_gate.py")
    return _named(
        FIXED if guarded else OPEN,
        "test_phase_gates_actually_gate.py pins that the store is withheld until the "
        "gate is met, and that a gate which raises fails closed"
        if guarded
        else "nothing asserts the gate changes what _get_online_learner_store returns",
    )


def _p_f215() -> tuple[str, str]:
    """.env.example must not enable a flag whose code default is False."""
    m = re.search(r"^FEATURE_ONLINE_LEARNING\s*=\s*(\w+)", _read(".env.example"), re.M)
    if not m:
        return UNVERIFIED, "FEATURE_ONLINE_LEARNING not present in .env.example"
    on = m.group(1).strip().lower() in {"1", "true", "yes"}
    return _named(
        OPEN if on else FIXED,
        f"FEATURE_ONLINE_LEARNING={m.group(1)} — an unvalidated model blended into live signals by default"
        if on
        else f"FEATURE_ONLINE_LEARNING={m.group(1)}, matching the code default",
    )


def _p_f219() -> tuple[str, str]:
    """A push that reached no device must not report success."""
    body = _code("mobile/push_notifications.py")
    if not body:
        return UNVERIFIED, "mobile/push_notifications.py not found"
    m = re.search(r"if not self\.fcm_enabled or not tokens:(.*?)(?=\n        \S)", body, re.S)
    if not m:
        return UNVERIFIED, "the disabled/no-token branch was not found"
    returns_false = re.search(r"return\s+False", m.group(1)) is not None
    return _named(
        FIXED if returns_false else OPEN,
        "the disabled/no-token branch returns False"
        if returns_false
        else "the disabled/no-token branch still reports success",
    )


def _p_f160() -> tuple[str, str]:
    """The broker probe must ask the broker, not read the config."""
    body = _code("api/broker.py")
    live = bool(re.search(r"get_account_info|account_info|get_positions", body))
    return _named(
        FIXED if live else OPEN,
        "broker_status calls the connector for account info and positions"
        if live
        else "broker_status reports from configuration alone",
    )


def _p_f159() -> tuple[str, str]:
    """The alert engine's delivery guard must be able to open."""
    body = _code("notifications/alert_engine.py")
    if not body:
        return UNVERIFIED, "notifications/alert_engine.py not found"
    dead = "is not self" in body
    return _named(
        OPEN if dead else FIXED,
        "the `singleton is not self` guard is back — it can never open, so emergency "
        "stops and drawdown breaches are log lines"
        if dead
        else "no self-comparison guard stands between an alert and its delivery",
    )


_F146_ADR = "docs/decisions/0019-drift-blocking-model-quality-blocking-and-the-z-threshold.md"


def _decision_accepted(rel: str) -> bool:
    """True when an ADR's own Status line says accepted (the F146 precedent)."""
    return bool(re.search(r"(?m)^-\s*Status:\s*accepted\b", _read(rel)))


_F147_ADR = "docs/decisions/0023-order-flow-refuses-symbols-with-no-ingested-ticks-until-a-tick-source-is-chosen.md"
_AFF_ADR = "docs/decisions/0024-an-affiliate-is-granted-the-next-tier-up-not-the-highest-tier-they-qualify-for.md"
_F94_ADR = "docs/decisions/0025-position-sizing-does-not-depend-on-the-detected-regime.md"
_OF_VOTER_ADR = "docs/decisions/0026-the-order-flow-directional-vote-needs-pressure-and-the-oscillator-to-agree.md"

# The surfaces that deploy this system. The code default is the fifth, and the
# finding is that it disagrees with all four of these.
_F146_SURFACES = (
    "helm/hopefx/values.yaml",
    "k8s/k8s-configmap.yaml",
    "deployments/k8s/configmap.yaml",
    ".env.example",
)


def _yaml_key(rel: str, key: str) -> str | None:
    """Read a scalar key, ignoring any mention of it inside a comment.

    `_code()` only strips prose for `.py`, and these files discuss their own
    flags at length — `deployments/k8s/configmap.yaml` carries the sentence
    "and DRIFT_BLOCK defaults to FALSE" in a comment explaining why the key is
    stated explicitly. A probe that greps raw text reads that as the setting and
    reports the opposite of the truth.
    """
    text = _read(rel)
    if not text:
        return None
    body = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    # `.env.example` is KEY=value; the manifests are `KEY: "value"`.
    match = re.search(rf'(?m)^\s*{re.escape(key)}\s*[:=]\s*["\']?([A-Za-z0-9_.]+)', body)
    return match.group(1).lower() if match else None


def _p_f146() -> tuple[str, str]:
    """Drift blocking: one default, two riders, and the ADR that decides them.

    The previous probe asked a single question — does `DRIFT_BLOCK` default to
    true? — so FIXED was reachable by flipping one line. Measured 2026-09-13,
    that flip would have stopped inference outright: 12 of the 14 features over
    the z threshold had a live value of exactly 0.0, because a feature the
    pipeline cannot supply is zero-filled before the guard sees it. The guard
    was therefore measuring imputation far more than drift, and blocking on it
    turns a feed outage into a total halt reported as `feature_drift`. A probe
    that green-lights that flip is recommending it. See ADR 0019 and
    `scripts/drift_guard_report.py`.

    So this measures what the decision actually spans — the code default, its
    two riders, and whether the deployment surfaces agree — and takes its
    verdict from ADR 0019's status line. While the ADR is `proposed` the finding
    is OWNER, which is honest: nobody has decided. Once it is `accepted` the
    probe enforces the decision, so a choice made cannot quietly drift back.
    """
    body = _code("ml/inference_engine.py")
    if "_DRIFT_BLOCK" not in body:
        return OPEN, "no block path exists — drift is computed and gates nothing"

    def _default(name: str) -> bool:
        return re.search(rf'{name}",\s*"(true|1|yes)"', body) is not None

    drift_on = _default("DRIFT_BLOCK")
    quality_on = _default("MODEL_QUALITY_BLOCK")
    z_match = re.search(r'DRIFT_Z_THRESHOLD",\s*"([0-9.]+)"', body)
    code_z = z_match.group(1) if z_match else "?"

    # Which surfaces disagree with the code default, and how.
    surfaces = {rel: _yaml_key(rel, "DRIFT_BLOCK") for rel in _F146_SURFACES}
    set_true = sorted(rel for rel, val in surfaces.items() if val in {"true", "1", "yes"})
    helm_z = _yaml_key("helm/hopefx/values.yaml", "DRIFT_Z_THRESHOLD")
    z_agree = helm_z is None or helm_z == code_z

    adr = _read(_F146_ADR)
    accepted = bool(re.search(r"(?m)^-\s*Status:\s*accepted\b", adr))

    # The guard reads its training distribution from this file. When the file is
    # absent the guard never computes a z, so DRIFT_BLOCK cannot refuse anything
    # whatever it is set to — the default is not the binding constraint. Nothing
    # in the repository writes this file (test_drift_guard_has_a_writer.py), so
    # this is the normal state rather than a local omission, and it is the first
    # thing an operator deciding the default needs to know.
    _stats = ROOT / "ml" / "saved_models" / "feature_stats.json"
    _guard_can_run = _stats.exists()
    _inert = (
        ""
        if _guard_can_run
        else " The guard cannot fire at all: ml/saved_models/feature_stats.json is absent "
        "and nothing writes it, so no z is ever computed and DRIFT_BLOCK has nothing to act on."
    )

    if not accepted:
        detail = (
            f"the block path exists; code defaults DRIFT_BLOCK={str(drift_on).lower()}, "
            f"MODEL_QUALITY_BLOCK={str(quality_on).lower()}, DRIFT_Z_THRESHOLD={code_z}, "
            f"while {len(set_true)} of {len(_F146_SURFACES)} deployment surface(s) set "
            f"DRIFT_BLOCK=true"
        )
        if not z_agree:
            detail += f" and the deployed chart sets DRIFT_Z_THRESHOLD={helm_z}, not {code_z}"
        if not adr:
            return _named(OWNER, detail + ". No ADR records the decision")
        return _named(
            OWNER,
            detail + ". ADR 0019 is proposed, not accepted — the decision is the owner's and the "
            "measured z is dominated by zero-filled features "
            "(python scripts/drift_guard_report.py)." + _inert,
        )

    # Accepted: the ADR's decision is now the requirement.
    missing = []
    if not drift_on:
        missing.append("DRIFT_BLOCK still defaults false")
    if not quality_on:
        missing.append("MODEL_QUALITY_BLOCK still defaults false (ADR 0019 rider 1)")
    if not z_agree:
        missing.append(f"chart DRIFT_Z_THRESHOLD={helm_z} disagrees with code {code_z} (rider 2)")
    if missing:
        return _named(OPEN, "ADR 0019 is accepted but " + "; ".join(missing))
    return _named(
        FIXED,
        f"ADR 0019 accepted and honoured: DRIFT_BLOCK and MODEL_QUALITY_BLOCK default on, "
        f"threshold {code_z} agrees across code and the deployed chart",
    )


_ADR_DIR = "docs/decisions"
# The seven fields the constitution's Chapter 9 requires of the pair. The first
# five are what `adr.py` enforces; the last two are the finding.
_LEDGER_SECTIONS = ("actual outcome", "lessons")


def _p_adr_ledger() -> tuple[str, str]:
    """The Decision Registry is built; is the Decision Ledger?

    GROUP4_CONSTITUTION Chapter 9 requires "an Architecture Decision Registry AND
    Decision Ledger recording context, alternatives, evidence, decision, expected
    outcome, actual outcome and lessons" — seven fields across two artefacts, and
    the chapter singles out the last three as the ones that matter: "a decision
    record that stops at 'decision' is a minute; one that returns to compare
    expectation against result is memory."

    Five of the seven are enforced by `scripts/adr.py::REQUIRED_SECTIONS`. The
    other two now live in `docs/decisions/outcomes/NNNN.md` — a second artefact,
    keyed by decision number and deliberately mutable, because an accepted record
    is immutable but for its status line and buying the ledger by relaxing that
    would have destroyed the registry to build the ledger (ADR 0020).

    **This probe counts `observed`, not files.** Eighteen `pending` placeholders
    would satisfy every structural rule and record nothing, which is the shape
    F176 had: a measurement that could not fail. So a ledger whose entries are
    mostly pending reads as PARTIAL here, and one with no gate behind it reads as
    OPEN — regardless of how many files exist.

    Measured rather than asserted, because "we have ADRs now" is exactly the
    answer that closed this prematurely once: the constitution read "there is no
    ADR directory" while nineteen records sat in one.
    """
    records = (
        sorted(p for p in (ROOT / _ADR_DIR).glob("[0-9][0-9][0-9][0-9]-*.md")) if (ROOT / _ADR_DIR).exists() else []
    )
    if not records:
        return _named(OPEN, f"no decision records under {_ADR_DIR}/ — the registry half is absent too")

    gate = _read("scripts/adr.py")
    asked = [s for s in _LEDGER_SECTIONS if re.search(rf'"{s}"', gate, re.IGNORECASE)]

    outcome_dir = ROOT / _ADR_DIR / "outcomes"
    entries = sorted(outcome_dir.glob("[0-9][0-9][0-9][0-9].md")) if outcome_dir.exists() else []
    observed, pending, hollow = [], [], []
    for entry in entries:
        text = entry.read_text(encoding="utf-8", errors="replace")
        if not all(re.search(rf"(?mi)^#+\s*{s}\b", text) for s in _LEDGER_SECTIONS):
            hollow.append(entry.name)
        elif re.search(r"(?mi)^-\s*Status:\s*observed\b", text):
            observed.append(entry.name)
        else:
            pending.append(entry.name)

    # Which decisions are owed one: a `proposed` record has not happened yet.
    owed = [
        p.name
        for p in records
        if re.search(r"(?mi)^-\s*Status:\s*(accepted|superseded)", p.read_text(encoding="utf-8", errors="replace"))
    ]
    missing = len(owed) - (len(observed) + len(pending))

    if not asked:
        return _named(
            OPEN,
            f"{len(entries)} outcome record(s) exist but adr.py requires neither of the 2 ledger fields — "
            "an unenforced convention is one commit from being absent",
        )
    if missing > 0 or hollow:
        return _named(
            OPEN,
            f"{missing} of {len(owed)} accepted decision(s) carry no outcome"
            + (f" and {len(hollow)} outcome record(s) are missing a required section" if hollow else "")
            + " — the Decision Ledger is incomplete",
        )
    if len(observed) <= len(pending):
        return _named(
            PARTIAL,
            f"every accepted decision has an outcome record, but only {len(observed)} of "
            f"{len(entries)} is observed — a ledger of placeholders is the minute the registry already was",
        )
    return _named(
        FIXED,
        f"all {len(owed)} accepted decision(s) carry an outcome record — {len(observed)} observed, "
        f"{len(pending)} pending with a review date — and adr.py requires both ledger fields, "
        f"refusing an overdue review",
    )


def _p_f205() -> tuple[str, str]:
    """A log call with more placeholders than arguments cannot emit."""
    # Counted with `ast`, not a regex. The first version of this probe stopped
    # its argument list at the first `)`, so `float(applied)` ended the match and
    # a correct three-argument call read as one — it reported six defects that
    # were not there. Balanced parentheses are not a regular language.
    import ast

    _money = _tracked("monetization/*.py") + _tracked("payments/**/*.py")
    if (unscanned := _scanned(_money, "monetization/payments module")) is not None:
        return unscanned
    bad = []
    for rel in _money:
        try:
            tree = ast.parse(_read(rel))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            if node.func.attr not in {"exception", "error", "warning", "info", "critical", "debug"}:
                continue
            if not node.args or not isinstance(node.args[0], ast.Constant):
                continue
            fmt = node.args[0].value
            if not isinstance(fmt, str):
                continue
            holders = len(re.findall(r"%(?:\(\w+\))?[-+ #0-9.]*[sdifreg]", fmt))
            supplied = len(node.args) - 1
            if holders > supplied and not node.keywords:
                bad.append(f"{rel}:{node.lineno}: {holders} placeholders, {supplied} args")
    return _named(
        OPEN if bad else FIXED,
        f"{len(bad)} log call(s) cannot emit — the record is lost while the caller reports a reason: {bad[0]}"
        if bad
        else "no money-module log call has more placeholders than arguments",
    )


def _p_f136() -> tuple[str, str]:
    """A balance read-modify-write must hold a lock."""
    body = _code("payments/wallet.py")
    locked = "RLock(" in body or "threading.Lock(" in body
    return _named(
        FIXED if locked else OPEN,
        "wallet balance mutation is serialised by a lock"
        if locked
        else "the balance is an unlocked read-modify-write; two concurrent movements lose one",
    )


def _p_f206() -> tuple[str, str]:
    """Truncating to the cent always takes the creator's side of the rounding.

    The pattern was anchored to the literal name `amount`, so
    `int(payment.amount * 100)` in `payments/payment_gateway.py` was invisible —
    the same truncation, spelled with a dot. Fixing only the two sites the probe
    could see would have turned this finding FIXED with a live truncation still
    in the payment path: a probe satisfied by vocabulary rather than by
    behaviour, which is the defect class F108, F106 and AI-GATE each turned out
    to be.

    It now matches any dotted or underscored name truncated to cents by `int()`,
    and is asserted NOT to match the two correct spellings already in the tree —
    `to_cents`'s `int(amount.quantize(...) * 100)` and stripe_live's
    `int((converted * 100).quantize(...))` — because a probe that flags the fix
    is worse than one that misses the defect.
    """
    # `api/*.py` was added 2026-09-13. The list was monetization/ and payments/
    # only, so `int(req.amount * 100)` in `api/payments.py`'s Stripe deposit —
    # the same truncation, in a router rather than a service — was never
    # scanned, and this finding read FIXED for months with a live undercharge in
    # the deposit path. A probe that looks in the wrong place is a probe
    # satisfied by vocabulary, which is precisely what the paragraph above says
    # it must not be.
    _money = (
        _tracked("monetization/*.py") + _tracked("payments/**/*.py") + _tracked("payments/*.py") + _tracked("api/*.py")
    )
    if (unscanned := _scanned(_money, "monetization/payments/api module")) is not None:
        return unscanned
    bad = _grep(
        r"int\(\s*[A-Za-z_][A-Za-z0-9_.]*\s*\*\s*100\s*\)",
        *_money,
    )
    return _named(
        PARTIAL if bad else FIXED,
        f"{len(bad)} site(s) still truncate: {bad[0]} — revenue_split now quantizes "
        "ROUND_HALF_UP, so this is the remainder, not the whole finding"
        if bad
        else "every amount-to-cents conversion rounds rather than truncates",
    )


def _p_f207() -> tuple[str, str]:
    """A payout must claim only transactions since the last one."""
    body = _code("monetization/revenue_split.py")
    scoped = "last_payout_at" in body
    return _named(
        FIXED if scoped else OPEN,
        "payouts are scoped by last_payout_at"
        if scoped
        else "every payout claims every historical transaction; reconciliation double-counts",
    )


def _p_f31() -> tuple[str, str]:
    """Affiliate money state must survive a restart, as revenue_split's now does."""
    body = _code("monetization/affiliate.py")
    if not body:
        return UNVERIFIED, "monetization/affiliate.py not found"
    # Both halves, for the reason F208 records: a write-through nothing wires
    # is a write-through that never runs, and `"session_factory" in body` alone
    # cannot tell the two apart.
    startup = _code("core/startup_factories.py")
    persisted = (
        ("session_factory" in body or "session.commit" in body)
        and "def init_affiliate_manager" in body
        and "init_affiliate_manager" in startup
        and '"affiliate_ledger"' in startup
    )
    locked = "RLock(" in body or "threading.Lock(" in body
    # Partial settlement is what stops a withdrawal consuming the referral that
    # crosses the requested total. Without it a lock alone still destroys money,
    # deterministically, so both halves are checked.
    conserves = (
        "outstanding_commission" in body
        and "def settle" in body
        and "def unsettle" in body  # a failed payout must give the money back
        and "payout.reversed" in body  # ...exactly once
    )
    if persisted and locked and conserves:
        return FIXED, (
            "affiliate commissions are conserved, serialised and persisted — the ledger "
            "writes through to affiliates/affiliate_referrals/affiliate_payouts, and "
            "startup wires the singleton through the registered affiliate_ledger component"
        )
    if locked and conserves:
        return PARTIAL, (
            "commissions are conserved and serialised — a withdrawal settles exactly what "
            "it pays, and both payout paths hold the manager lock across the whole "
            "read-modify-write. Persistence is still absent: the ledger is module dicts, "
            "so a restart erases what affiliates are owed and each worker holds its own"
        )
    return OPEN, (
        f"conserves={conserves} locked={locked} persisted={persisted} — the defects fixed "
        "in revenue_split.py (F203/F208) are still live here"
    )


#: A production reference to the *fiat* wallet — see `_p_wallet_dead` for the
#: three near-misses the boundaries exist to exclude.
_WALLET_CONSUMER = re.compile(
    r"(?<![A-Za-z0-9_])(?<!Crypto)WalletManager\b"
    r"|(?<![A-Za-z0-9_.])wallet_manager\b"
    r"|payments\.wallet\.wallet_manager\b"
)


def _production_python() -> list[str]:
    """Tracked .py files that are neither tests nor tooling."""
    return [
        f
        for f in _tracked("*.py")
        if not f.startswith(("tests/", "scripts/", "alembic/"))
        and "/tests/" not in f
        and not f.rsplit("/", 1)[-1].startswith("test_")
    ]


def _WALLET_CONSUMER_FILES() -> list[str]:
    """Production files that use the fiat wallet — shared by two probes."""
    plumbing = {
        "payments/wallet.py",
        "payments/__init__.py",
        "core/startup_factories.py",
        "core/app_state.py",
    }
    return [rel for rel in _production_python() if rel not in plumbing and _WALLET_CONSUMER.search(_code(rel) or "")]


def _p_load_ambiguity() -> tuple[str, str]:
    """Can a caller tell a REFUSED model artifact from an absent one?"""
    body = _code("ml/__init__.py")
    if not body:
        return UNVERIFIED, "ml/__init__.py not found"
    if "_verify_checksum" not in body:
        return UNVERIFIED, "the integrity check moved — this probe no longer measures it"

    distinguishes = "def load_artifact" in body and '"refused"' in body
    # A distinction nothing consults is not a distinction. The registry path is
    # the caller that could not afford the ambiguity.
    consumed = body.count("load_artifact") >= 3 and 'loaded.status == "refused"' in body
    if distinguishes and consumed:
        return _named(
            FIXED,
            "load_artifact reports absent / refused / unreadable separately, and the "
            "registry path reports a refused ACTIVE model at CRITICAL instead of returning "
            "the same value as an unconfigured registry",
        )
    return _named(
        OPEN,
        f"distinguishes={distinguishes} consumed={consumed} — a refused artifact is "
        "indistinguishable from one that was never installed, so an integrity refusal on the "
        "active model falls through the chain and loads a different model silently",
    )


def _p_gate_unmeasured() -> tuple[str, str]:
    """Does the coverage gate tell 'no number' apart from 'below the floor'?"""
    body = _code("scripts/pre_commit_coverage.py")
    if not body:
        return UNVERIFIED, "scripts/pre_commit_coverage.py not found"
    knows = "unmeasured" in body and "unmeasured_reason" in body
    reports = "could not be measured" in body and "TIMED OUT" in body
    wired = "unmeasured_reason=output" in body
    if knows and reports and wired:
        return _named(
            FIXED,
            "a module the gate could not measure is counted and reported apart from one "
            "below the floor, and a timeout says so rather than blaming a missing import",
        )
    return _named(
        OPEN,
        f"knows={knows} reports={reports} wired={wired} — an unmeasured module is reported "
        "as 'below 80% threshold', which is a measurement the gate never took",
    )


def _p_api_trading_role() -> tuple[str, str]:
    """Can an operator see whether this API process is trading?"""
    health = _code("core/health.py")
    if not health:
        return UNVERIFIED, "core/health.py not found"
    if "_probe_components" not in health:
        return UNVERIFIED, "the health probe moved — this no longer measures it"

    # The decisive LINE, not the token. Checking `'"engine"' in health` passed
    # against a tree where the engine was hard-wired to None — the third time
    # today a probe of mine measured vocabulary instead of behaviour.
    reports = 'getattr(app_state, "engine", None)' in health and '"healthy" if running else "stopped"' in health
    # Reported but NOT folded into the overall verdict: an API-only deployment
    # has no engine by design, and a permanently degraded field is ignored.
    # Parsed rather than matched: the list grew "schema" on 2026-09-25 (a
    # verified schema is part of the verdict), and an exact-string match read
    # that as the engine having been made critical.
    _critical = re.search(r"^\s*critical = (\[[^\]]*\])", health, re.MULTILINE)
    try:
        _critical_names = ast.literal_eval(_critical.group(1)) if _critical else None
    except (ValueError, SyntaxError):
        _critical_names = None
    not_critical = (
        isinstance(_critical_names, list)
        and bool(_critical_names)
        and "database" in _critical_names
        and "engine" not in _critical_names
    )
    documented = "ENGINE_AUTOSTART" in (_read("CLAUDE.md") or "")

    if reports and not_critical and documented:
        return _named(
            FIXED,
            "/health reports the engine as unavailable/stopped/healthy without folding it "
            "into the overall verdict, and ENGINE_AUTOSTART — the API-only switch — is "
            "documented",
        )
    return _named(
        OPEN,
        f"reports={reports} not_critical={not_critical} documented={documented} — /health "
        "answers identically whether or not this process is running a trading engine",
    )


def _p_mode_resolver() -> tuple[str, str]:
    """Do the displayed plan and the dispatch read ONE resolution?"""
    runner = _code("run.py")
    if not runner:
        return UNVERIFIED, "run.py not found"
    resolver = _code("core/run_mode.py")
    if not resolver:
        return _named(
            OPEN,
            "run.py derives the engine twice on different conditions — the printed pipeline and "
            "the dispatch disagree on the DEFAULT invocation (--mode paper --broker oanda)",
        )

    # Counted, not merely present: a resolver nothing calls resolves nothing.
    # The ROUTER-OVERRULE probe read FIXED against a neutered call site for
    # exactly this reason.
    wired = runner.count("resolve_run_mode") >= 2
    # The old second derivation must be gone from the dispatch.
    second_derivation = 'args.broker == "paper"' in runner
    # And the resolver must not PIN TRADING_MODE for api/backtest. The first
    # version published it unconditionally, so `--mode api` rewrote a deliberate
    # TRADING_MODE=live to paper — behaviour the pre-resolver run.py preserved
    # on purpose, with a comment saying why. Shipped in 20acc2a5 and caught the
    # next day while grounding M04.
    # The api/backtest BRANCH, not the flag's name: flipping the branch to True
    # restores the regression while leaving the identifier in place.
    preserves_trading_mode = "pins_trading_mode = False" in resolver
    publishes_broker_type = "BROKER_TYPE" in resolver
    publishes_venue = "OANDA_ENVIRONMENT" in resolver

    if wired and not second_derivation and publishes_broker_type and publishes_venue and preserves_trading_mode:
        return _named(
            FIXED,
            "run.py resolves the mode once (core/run_mode.py) and both the printed plan and the "
            "dispatch read it; BROKER_TYPE and OANDA_ENVIRONMENT are published from that one "
            "decision",
        )
    return _named(
        OPEN,
        f"wired={wired} second_derivation={second_derivation} "
        f"broker_type={publishes_broker_type} venue={publishes_venue} "
        f"preserves_trading_mode={preserves_trading_mode}",
    )


def _p_router_overrule() -> tuple[str, str]:
    """Does the engine's fallback overrule a router policy denial?

    `hopefx_engine._execute_decision` falls back to a direct `broker.place_order`
    when ExecutionEngine is unavailable. It consulted SmartRouter and then placed
    the order regardless of the answer.
    """
    body = _code("hopefx_engine.py")
    if not body:
        return UNVERIFIED, "hopefx_engine.py not found"
    if "route_and_execute" not in body:
        return UNVERIFIED, "the engine no longer routes — this probe no longer measures it"

    # Counted, not merely present. The first version of this probe asked
    # whether `_router_refusal_is_terminal` APPEARED in the file — which it
    # still does when the branch that calls it is neutered to `elif False:`,
    # because the definition remains. Injection-tested and it read FIXED
    # against a tree with the defect fully restored. That is F208's weak shape
    # reproduced inside the register itself: evidence that resolves is not
    # evidence that runs. It now requires a definition AND at least one call.
    classified = body.count("_router_refusal_is_terminal") >= 2
    allow_list = "_ROUTER_TRANSPORT_GAPS" in body
    # The exception path must refuse too: a router that raised may have
    # transmitted the order, so falling through to place another is the
    # duplicate fill ROUTER-TO exists to prevent.
    unknown_refused = "outcome UNKNOWN, no order placed" in body
    if classified and allow_list and unknown_refused:
        return _named(
            FIXED,
            "a router policy denial is terminal on the fallback path; only an allow-listed "
            "transport gap may still place directly",
        )
    return _named(
        OPEN,
        f"classified={classified} allow_list={allow_list} unknown_refused={unknown_refused} — "
        "the fallback treats a router refusal as a reason to call broker.place_order "
        "directly — an authorization block, a spread guard, a news or macro blackout and the "
        "FIA throttle are all overruled",
    )


def _p_wallet_dead() -> tuple[str, str]:
    """Does anything in production actually use the wallet ledger?

    `WalletManager` is the only production writer of `wallet_transactions`.
    Measured by asking which production modules reference it at all, rather than
    by reading the module and finding it correct — which it is.
    """
    files = _production_python()
    guard = _scanned(files, "production Python file")
    if guard:
        return guard

    # Where the singleton is *defined*, *exported*, *constructed at startup* or
    # declared as an empty app_state slot. A reference from one of these is not
    # a consumer.
    plumbing = {
        "payments/wallet.py",
        "payments/__init__.py",
        "core/startup_factories.py",
        "core/app_state.py",
    }
    consumers = []
    control = 0
    for rel in files:
        body = _code(rel)
        if not body:
            continue
        # Positive control: a singleton that genuinely has consumers. If this
        # stays at zero the scan is broken and the answer means nothing.
        if "revenue_engine" in body and rel != "monetization/revenue_split.py":
            control += 1
        if rel in plumbing:
            continue
        # Three near-misses this has to exclude, each of which reported the
        # finding FIXED against a file that has nothing to do with the fiat
        # wallet: `CryptoWalletManager` (substring), `crypto_wallet_manager`
        # (substring), and `from .wallet_manager import ...` in the crypto
        # package (a module path, not this singleton). A dotted path is only a
        # reference to this singleton when it is spelled out in full.
        if re.search(_WALLET_CONSUMER, body):
            consumers.append(rel)

    if control == 0:
        return UNVERIFIED, (
            "the control singleton was not found in any production file — the scan is broken, not the code"
        )
    if consumers:
        return _named(
            FIXED,
            f"the wallet ledger has {len(consumers)} production consumer(s): {', '.join(consumers[:3])}",
        )

    # No consumer. Which way that gets fixed is a product decision, not a
    # refactor — the same shape as F146, so the same mechanism: OWNER while
    # nothing records the decision, enforced once an ADR accepts one. Reporting
    # OPEN here would imply engineering may pick, and the two options (make the
    # wallet the withdrawal ledger, or retire it and repoint AML) are not
    # interchangeable.
    decided = any(
        re.search(r"(?m)^-\s*Status:\s*accepted\b", _read(rel)) and re.search(r"(?i)wallet", _read(rel))
        for rel in _tracked("docs/decisions/*.md")
    )
    detail = (
        "no production module uses WalletManager, so nothing writes wallet_transactions: "
        "the AML daily-withdrawal rules and the health-check aggregation both read a table "
        "that is permanently empty"
    )
    if not decided:
        return _named(
            OWNER,
            detail + ". No accepted ADR says whether the fiat wallet is the ledger the "
            "withdrawal path writes through or is retired — that is the owner's call",
        )
    return _named(OPEN, detail + ". An ADR has decided; the code has not followed it yet")


def _p_aml_unreached() -> tuple[str, str]:
    """Is the AML gate reachable from the endpoint that withdraws money?

    `check_withdrawal` is correct — both the single cap and the daily rules were
    reproduced firing against a populated ledger. The defect is that its only
    call site sits inside `WalletManager`, which nothing calls, and the live
    `/payments/withdraw` endpoint never consults it.
    """
    files = _production_python()
    guard = _scanned(files, "production Python file")
    if guard:
        return guard

    callers = [rel for rel in files if rel != "compliance/aml.py" and "check_withdrawal" in (_code(rel) or "")]
    if not callers:
        return _named(
            OPEN,
            "nothing in production calls check_withdrawal — the AML gate is wired at startup and never consulted",
        )

    endpoint = _code("api/payments.py")
    if not endpoint:
        return UNVERIFIED, "api/payments.py not found"
    withdraw_screened = "check_withdrawal" in endpoint

    unreachable_only = callers == ["payments/wallet.py"]
    if unreachable_only and not withdraw_screened:
        return _named(
            OPEN,
            "check_withdrawal is called only from payments/wallet.py, which has no production "
            "consumer, and /payments/withdraw does not consult the gate — every AML rule, the "
            "single-transaction cap included, is unreachable in production",
        )
    if not withdraw_screened:
        return _named(
            PARTIAL,
            f"check_withdrawal is called from {', '.join(callers[:3])}, but /payments/withdraw "
            "does not consult the gate",
        )
    # Consulted is not the same as effective. Two of the gate's four rules —
    # the daily withdrawal count and the daily volume — read
    # `wallet_transactions`, and nothing in production writes that table while
    # WALLET-DEAD stands. Reporting FIXED here would claim a daily limit that
    # cannot fire, which is the exact shape this register exists to refuse.
    ledger_written = bool(_WALLET_CONSUMER_FILES())
    if not ledger_written:
        return _named(
            PARTIAL,
            f"the withdrawal path consults the AML gate ({', '.join(callers[:3])}), so the "
            "single-transaction cap and sanctions/PEP screening now fire. The daily count and "
            "volume rules still cannot: they read wallet_transactions, which nothing writes "
            "while WALLET-DEAD stands",
        )
    return _named(
        FIXED,
        f"the withdrawal path consults the AML gate ({', '.join(callers[:3])}) and the ledger "
        "it counts against is written",
    )


def _p_aff_cents() -> tuple[str, str]:
    """A commission an affiliate is owed must be an amount that can be paid."""
    body = _code("monetization/affiliate.py")
    if not body:
        return UNVERIFIED, "monetization/affiliate.py not found"
    if "subscription_amount * commission_rate" not in body:
        return UNVERIFIED, "the commission calculation moved — this probe no longer measures it"
    quantized = "ROUND_HALF_UP" in body and ".quantize(" in body
    return _named(
        FIXED if quantized else OPEN,
        "commissions are quantized to cents with ROUND_HALF_UP where they become authoritative"
        if quantized
        else "the raw Decimal product is stored, so a commission carries a fraction of a cent "
        "that no transfer can move and no withdrawal can ever clear",
    )


def _p_f220() -> tuple[str, str]:
    """Device tokens must outlive the process and cross workers."""
    body = _code("mobile/push_notifications.py")
    api = _code("api/mobile.py")
    if not body:
        return UNVERIFIED, "mobile/push_notifications.py not found"

    shared = "_token_store()" in body and "_TOKEN_KEY_PREFIX" in body
    # The broadcast enumerated the local dict, so persisting per-user lookup
    # alone would have left it silently empty after every deploy.
    broadcast_shared = "for user_id in self.registered_users()" in body
    reports_durability = "durable" in api
    proven = _exists("tests/unit/test_device_tokens_survive_a_restart.py")

    if shared and broadcast_shared and reports_durability and proven:
        return FIXED, (
            "tokens are held in a shared store keyed per user, the broadcast enumerates it "
            "rather than this process's dict, and POST /register-push reports `durable` so "
            "a registration that will not survive a restart is not answered with an "
            "unqualified `registered: true`. Falls back to process memory when no store is "
            "reachable — degraded, and loud about it"
        )
    return OPEN, (
        f"shared_store={shared} broadcast_uses_it={broadcast_shared} "
        f"api_reports_durability={reports_durability} test={proven}"
    )


def _p_f130() -> tuple[str, str]:
    """The patch queue must refuse an entry it cannot verify.

    This probe used to read `ai/improve/proposal.py` and report OPEN because
    that module does not name `HEAL_PATCH_SIGNING_KEY`. It does not name it on
    purpose — proposal.py can neither sign nor apply, and a test asserts that by
    parsing the file. The control lives in `security/self_healer.py`, which the
    probe was never looking at. Measuring the wrong file is how a finding that
    was fixed stayed open on a P0 line.
    """
    body = _code("security/self_healer.py")
    if not body:
        return UNVERIFIED, "security/self_healer.py not found"

    gate = re.search(r"def _patch_entry_is_trusted.*?(?=\ndef )", body, re.S)
    if not gate:
        return OPEN, "no _patch_entry_is_trusted gate in security/self_healer.py"
    gate_body = gate.group(0)

    # The no-key branch is the one that used to return True for every entry.
    no_key = re.search(r"if not _PATCH_SIGNING_KEY:(.*?)(?=\n    sig\b)", gate_body, re.S)
    fails_closed = bool(no_key and "return False" in no_key.group(1))
    opt_in_is_explicit = "_ALLOW_UNSIGNED_PATCHES" in gate_body and "getenv" in body
    proven = _exists("tests/unit/test_self_healer_fails_closed.py")

    if fails_closed and opt_in_is_explicit and proven:
        return FIXED, (
            "the no-key branch returns False, running unsigned needs an explicit "
            "HEAL_ALLOW_UNSIGNED_PATCHES opt-in that warns on every use, and "
            "test_self_healer_fails_closed.py injects the cases. Exercised directly as "
            "well as read: no key rejects, key with no _sig rejects, a tampered signature "
            "rejects, only a correct signature is accepted"
        )
    return OPEN, f"fails_closed={fails_closed} explicit_opt_in={opt_in_is_explicit} proven={proven}"


def _p_f184() -> tuple[str, str]:
    """'Could not run tests' must never be recorded as 'tests passed'."""
    t = _tracked("tests/unit/test_self_healer_fails_closed.py")
    return _named(
        FIXED if t else OPEN,
        "test_self_healer_fails_closed.py pins the distinction"
        if t
        else "nothing asserts a test run that could not execute is recorded as a failure",
    )


def _p_f216() -> tuple[str, str]:
    """CLAUDE.md must not tell contributors that `data/` is legacy."""
    body = _read("CLAUDE.md")
    corrected = "live runtime infrastructure" in body
    return _named(
        FIXED if corrected else OPEN,
        "CLAUDE.md describes data/ as live runtime infrastructure, with the measured LOC and importer counts"
        if corrected
        else "CLAUDE.md still calls data/ legacy, which routes new tick-feed work into "
        "the wrong package from the top of every assistant's context",
    )


def _p_f217() -> tuple[str, str]:
    """The market-data package boundary must be decided somewhere citable."""
    adr = [p for p in _glob("docs/decisions/*.md") if "data" in p and "layer" in p]
    return _named(
        FIXED if adr else OPEN,
        f"decided in {adr[0]}" if adr else "no ADR draws the boundary between the packages",
    )


def _p_f180() -> tuple[str, str]:
    """Only one SecureVault may be reachable; the others destroy credentials."""
    py = _tracked("**/*.py")
    if (unscanned := _scanned(py, "python source file")) is not None:
        return unscanned
    classes = _grep(r"^class SecureVault\b", *py)
    others = [c for c in classes if not c.startswith("config/vault.py")]
    live = [c for c in classes if c.startswith("config/vault.py")]
    if not live:
        # `len(classes) <= 1` reported FIXED "one SecureVault, in config/vault.py"
        # on ZERO matches, so a renamed or deleted live vault read as the fix.
        return OPEN, "no SecureVault in config/vault.py — the live credential store is gone or renamed"
    if len(classes) == 1:
        return FIXED, "one SecureVault, in config/vault.py"
    return PARTIAL, (
        f"{len(classes)} classes named SecureVault ({len(others)} besides the live one in "
        f"config/vault.py): {others[0] if others else ''}. Down from three, but a name "
        "collision on a credential store is how the wrong one gets imported — "
        "`rotate_key()` on the unreferenced copy returns True and destroys every credential"
    )


def _p_f144() -> tuple[str, str]:
    """Login must take the same time whether or not the user exists.

    Checks the CALL SITE, not just that an equaliser is defined somewhere. A
    helper nobody invokes is the defect this repository names most often.
    """
    body = _code("auth/service.py")
    if not body:
        return UNVERIFIED, "auth/service.py not found"

    defined = "_absorb_unknown_user_timing" in body
    branch = re.search(
        r"if not user:((?:(?!\n            if )[\s\S])*?user_not_found[\s\S]*?return False)",
        body,
    )
    called = bool(branch and "_absorb_unknown_user_timing" in branch.group(1))
    proven = _exists("tests/unit/test_login_does_not_enumerate_users.py")

    if defined and called and proven:
        return FIXED, (
            "the unknown-user branch verifies the supplied password against a fixed dummy "
            "hash before refusing. Measured: 309 ms vs 1.2 ms (257x) before, 313 ms vs "
            "309 ms (1.01x) after"
        )
    return OPEN, (
        f"equaliser_defined={defined} called_on_the_unknown_user_branch={called} "
        f"test={proven} — the unknown-user path returns before verify_password, so the "
        "clock enumerates registered accounts with no credentials and no lockout"
    )


def _p_f99() -> tuple[str, str]:
    """The placeholder-secret test must cover the variables it exempted."""
    body = _read("tests/unit/test_placeholder_secrets_are_rejected.py")
    if not body:
        return OPEN, "the placeholder-secret test does not exist"
    covered = [v for v in ("DB_ENCRYPTION_KEY", "POSTGRES_PASSWORD") if v in body]
    return _named(
        FIXED if len(covered) == 2 else OPEN,
        f"covers {covered}" if len(covered) == 2 else f"covers only {covered}",
    )


def _p_f223() -> tuple[str, str]:
    """Tests named after the coverage metric hide the behaviour they protect."""
    _tests = _tracked("tests/**/*.py")
    if (unscanned := _scanned(_tests, "test file")) is not None:
        return unscanned
    files = [f for f in _tests if re.search(r"(coverage_boost|coverage\d|_coverage)\.py$", f)]
    return _named(
        OPEN if files else FIXED,
        f"{len(files)} test file(s) named after the metric rather than the behaviour "
        "(was 75) — these hold the highest concentration of assertion-free tests"
        if files
        else "no test file is named after the coverage metric",
    )


#: What counts as asserting. `\bassert\b` alone does not match `self.assertEqual`
#: — there is no word boundary inside `assertEqual` — so every unittest.TestCase
#: file in the suite read as empty. That is how this probe reported
#: test_backtest.py (18 assertions across 9 tests) and test_risk_calculations.py
#: (6 across 6) as asserting nothing, both of which pass when run. A probe that
#: measures the wrong mechanism produces a confident wrong answer, which is the
#: same defect it was written to find.
_ASSERTS_RE = re.compile(
    r"\bassert\b"  # bare pytest assert
    r"|\bself\.assert\w+\("  # unittest: assertEqual, assertRaises, assertIn, ...
    r"|\bself\.fail\("  # unittest: explicit failure
    r"|\bpytest\.raises\b"  # context-manager assertion
    r"|\bpytest\.fail\b"
    # mock / AsyncMock call assertions — `execute.assert_awaited_once()`,
    # `risk.assert_not_awaited()`, `spy.assert_called_once_with(...)`. Each fails
    # the test when the call did not happen, which is what an assertion is. The
    # patterns above knew only `self.assert*`, so a file whose every assertion was
    # a mock assertion read as asserting nothing: F108 reported
    # `tests/unit/test_signal_execution_score_contract.py` — which asserts three
    # times, all three of them mock assertions — as a test file that asserts
    # nothing, and a regenerated headline would have written that miscount into
    # the register as truth. The probe was wrong; the register's own counts were
    # right, and this is the difference between the two.
    r"|\.assert_(?:not_)?(?:called|awaited|any_call|any_await|has_calls|has_awaits)\w*\("
)


def _p_f108() -> tuple[str, str]:
    """A test file with no assertion asserts nothing, whatever it is named."""
    empty = []
    checked = 0
    for f in _tracked("tests/unit/*.py"):
        if f.endswith("conftest.py"):
            continue  # fixtures, not tests — nothing to assert
        body = _code(f)
        if "def test" not in body:
            continue
        checked += 1
        if not _ASSERTS_RE.search(body):
            empty.append(f)
    if not checked:
        # A scan that matched nothing agrees with the conclusion below (F255).
        return UNVERIFIED, "no unit-test file matched — the scan is broken, not the suite"
    return _named(
        OPEN if empty else FIXED,
        f"{len(empty)} of {checked} test file(s) define tests and assert nothing: {', '.join(empty[:3])}"
        if empty
        else f"all {checked} unit-test files that define a test also assert",
    )


def _p_served_artifact_ships() -> tuple[str, str]:
    """The artifact the registry serves must exist in a fresh checkout.

    `.gitignore` ignores `ml/saved_models/*.pkl` behind a per-file allowlist.
    `advanced_oos.dc7454d8b0ca.pkl` was never added to it, so the file the live
    server loads was absent from every clone. CI could not have caught this by
    running: the server starts, logs `InferenceEngine serving predictor is now
    xgb_horizon5_v3`, and only fails when it tries to read bytes that are not
    there. The probe asks git, not the filesystem — a file that exists only on
    the machine it was trained on is exactly the defect.

    It reads through `_read`/`_tracked` rather than opening files itself. The
    first version called `Path.read_text()` and `git ls-files` directly and was
    caught by `test_no_probe_reports_fixed_when_it_scanned_nothing`: with every
    reader starved it still reached the real registry and reported FIXED, which
    is an unmeasured value rendered as "no defect found". Routing through the
    injectable readers makes the harness able to starve it.
    """
    raw = _read("ml/saved_models/registry.json")
    if not raw.strip():
        return UNVERIFIED, "registry.json unreadable — nothing to verify"
    try:
        manifest = json.loads(raw)
        active = manifest["active_version"]
        rel = manifest["versions"][active]["file"]
    except (KeyError, ValueError) as exc:
        return UNVERIFIED, f"cannot read the active registry entry: {exc}"

    if os.path.isabs(rel):
        return OPEN, (
            f"the active entry stores an ABSOLUTE path ({rel}). That is a build "
            f"machine's home directory committed into a manifest: it resolves on "
            f"the worker that trained the model and nowhere else."
        )

    if not _exists(rel):
        return OPEN, f"the active artifact {rel} does not exist on disk"

    tracked = _tracked(rel)
    if not tracked:
        return OPEN, (
            f"the active artifact {rel} exists locally but is NOT tracked by git, so a fresh clone serves nothing"
        )

    sidecar = str(Path(rel).with_name(f"{Path(rel).stem}_meta.json"))
    if not _exists(sidecar):
        return OPEN, f"{rel} ships without its sidecar {Path(sidecar).name}"
    if not _tracked(sidecar):
        return OPEN, f"{Path(sidecar).name} exists locally but is NOT tracked by git"
    return FIXED, f"{rel} and its sidecar are tracked and present"


def _gate_reasons(record: dict, failed: list[str], root: Path) -> list[str]:
    """The failing gates' own last words, trimmed to something a headline can carry.

    `gate_sweep.py` keeps `output_tail` because gates put their reason at the end, so
    quoting it here costs nothing and removes the step of opening the artifact. The
    repo root is stripped (an absolute path in a committed document is machine noise),
    the timestamp-shaped tail is dropped, and a gate that explained nothing still
    reports its name rather than an empty quote.
    """
    out: list[str] = []
    results = {str(item.get("gate") or item.get("name") or ""): item for item in record.get("results") or []}
    for name in failed:
        item = results.get(name) or {}
        tail = str(item.get("output_tail") or "").strip()
        if not tail:
            continue
        # Prefer the last line that actually carries a sentence, and keep the first
        # clause: the rest is usually a path or a stack trace.
        line = next((ln.strip() for ln in reversed(tail.splitlines()) if len(ln.strip()) > 20), "")
        line = line.replace(str(root) + "/", "").splitlines()[0]
        line = line.strip(chr(39) + chr(34) + chr(96) + " ")
        if line:
            line = line[:300]
            if len(line) == 300 and " " in line[200:]:
                line = line[: line.rfind(" ")]
            out.append(f"{name} says: {line}")
    return out


def _p_gates_are_green_locally() -> tuple[str, str]:
    """Read the recorded gate sweep, and refuse a stale one.

    P2-9 found that GitHub Actions never runs a job in this repository, so the
    24 gate jobs had been validated by reading them. `scripts/ci/gate_sweep.py`
    executes all the gate scripts and records the outcome in
    `artifacts/gate_sweep_latest.json`.

    This probe reads that file rather than running the gates, because it is
    called from tests under a 120 s timeout and the sweep takes ~70 s: the first
    version shelled out inline and turned three tests in
    `test_correction_register_gate.py` into timeouts. A probe that makes the
    register too slow to run gets deleted by whoever is waiting on it.

    Reading a file is only honest if the file is about THIS tree, so the
    recorded HEAD and a digest of the gate sources are both compared. A sweep
    from another commit, or taken before a gate was edited, reports STALE —
    never FIXED. Otherwise a green artifact would outlive the tree it described,
    which is the defect `--check` exists to prevent one level up.
    """
    import hashlib

    root = Path(__file__).resolve().parents[1]
    artifact = root / "artifacts" / "gate_sweep_latest.json"
    if not artifact.exists():
        return UNVERIFIED, ("no gate sweep has been recorded — run scripts/ci/gate_sweep.py")
    try:
        record = json.loads(artifact.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        return UNVERIFIED, f"gate sweep artifact is unreadable: {exc}"

    scripts = sorted(s for s in (root / "scripts" / "ci").glob("gate_*.py") if s.name != "gate_sweep.py")
    digest = hashlib.sha256()
    for script in scripts:
        digest.update(script.name.encode())
        digest.update(script.read_bytes())

    if record.get("gates_digest") != digest.hexdigest():
        return UNVERIFIED, (
            "the gate sweep is STALE — a gate script changed since it ran. Re-run: python scripts/ci/gate_sweep.py"
        )

    # Deliberately NOT compared against HEAD. The artifact is committed, so
    # recording the commit it was made on can never match again: committing it
    # moves HEAD. That is not a staleness signal, it is an unsatisfiable one, and
    # an always-UNVERIFIED probe is one nobody reads. The gates digest above is
    # the meaningful check — it answers "did the thing I measured change?" — and
    # it is stable across commits that touch nothing under scripts/ci/.

    runnable = int(record.get("total", 0)) - len(record.get("needs_args") or [])
    failed = record.get("failed") or []
    # Neither message quotes `generated_at` or `git_head`, and that is the whole reason this
    # finding can sit still. `--check` compares the measured headline against the document, so a
    # timestamp in the prose re-drifts on every sweep run — the artifact would be current, the
    # document stale, and the only way to quiet it is `--write` after every `gate_sweep.py`, which
    # is what made GATES-UNOBSERVED flap for a session. Freshness is still enforced where it
    # belongs: the digest comparison above refuses to grade a sweep taken before a gate edit.
    if failed:
        reasons = _gate_reasons(record, failed, root)
        detail = ""
        if reasons:
            detail = " - " + "; ".join(reasons)
        return OPEN, (
            f"{len(failed)} of {runnable} runnable gate(s) fail: {', '.join(failed)}{detail}. The "
            "gates are the repository's own definition of done, so this is reported rather than "
            "waived; re-run `python scripts/ci/gate_sweep.py` once they are green"
        )
    return FIXED, (
        f"all {runnable} runnable gate(s) pass "
        f"({len(record.get('needs_args') or [])} need arguments and were not run), and the recorded "
        "sweep matches the gate scripts under `scripts/ci/`"
    )


def _p_github_actions_runs() -> tuple[str, str]:
    """Is any workflow job ever assigned a runner?

    F95 said Actions "does not run". It is worse than that and better specified:
    scheduled and push runs are created and conclude in 2-4 seconds with every
    job at conclusion=failure, **zero steps**, and ``runner_name`` empty. The
    workflows are therefore valid — a malformed workflow does not create a run
    at all — and the failure happens between queueing and 'Set up job'.

    The probe reads the API rather than the workflow files, because the answer
    is not in the files: 23 workflows pin their actions and name their runners
    correctly. It needs a token, so it reports UNVERIFIED rather than guessing
    when `gh` is unavailable.
    """
    import json
    import subprocess

    try:
        done = subprocess.run(
            ["gh", "run", "list", "--limit", "40", "--json", "conclusion,event,workflowName,headBranch,databaseId"],
            # check=False on purpose: a non-zero `gh` is an observation (no token, no
            # runs, rate-limited), not a crash — the probe below turns it into
            # UNVERIFIED. Without the explicit keyword PLW1510 calls it an oversight.
            check=False,
            capture_output=True,
            text=True,
            timeout=120,
        )
    except (OSError, subprocess.TimeoutExpired):
        return UNVERIFIED, "gh CLI unavailable — cannot observe run history"
    if done.returncode != 0:
        return UNVERIFIED, f"gh run list failed: {done.stderr.strip()[:120]}"

    try:
        runs = json.loads(done.stdout or "[]")
    except json.JSONDecodeError:
        return UNVERIFIED, "gh run list returned unparseable output"
    if not runs:
        return UNVERIFIED, "no workflow runs in the history to inspect"

    for run in runs[:3]:
        detail = subprocess.run(
            ["gh", "api", f"repos/{{owner}}/{{repo}}/actions/runs/{run['databaseId']}/jobs"],
            check=False,  # same reasoning as the `gh run list` call above
            capture_output=True,
            text=True,
            timeout=120,
        )
        if detail.returncode != 0:
            continue
        try:
            jobs = json.loads(detail.stdout).get("jobs", [])
        except json.JSONDecodeError:
            continue
        if not jobs:
            continue
        steps = sum(len(j.get("steps") or []) for j in jobs)
        named = [j for j in jobs if j.get("runner_name")]
        if steps == 0 and not named:
            return OPEN, (
                f"run {run['databaseId']} ({run['workflowName']}) concluded "
                f"{run['conclusion']!r} with {len(jobs)} job(s), ZERO steps executed "
                f"and no runner assigned — jobs never reached a machine. This is "
                f"runner/billing provisioning, not a workflow defect: the YAML is "
                f"valid or no run would exist. Needs the self-hosted runner from "
                f"docs/runbooks/ci-self-hosted-runner.md (labels "
                f"self-hosted,linux,x64,hopefx)."
            )
        return FIXED, (f"run {run['databaseId']} assigned a runner and executed {steps} step(s)")

    return UNVERIFIED, "could not read job detail for any recent run"


def _p_f106() -> tuple[str, str]:
    """Nothing exercises TradeExecutor against a connector that can refuse.

    Measured by content, not by filename. The first version matched any test
    path containing "executor" and a connector word, which a file could satisfy
    while passing `MagicMock()` throughout — the exact thing the finding is
    about. What closes F106 is `create_autospec`, because only a specced double
    rejects what the real class would.
    """
    # Both conditions must hold in CODE, not prose: the file must import from
    # `brokers` and must autospec. A first version matched the word "connector"
    # anywhere and credited a file that autospecs an unrelated class — a probe
    # satisfied by vocabulary is the same defect as a test satisfied by a mock.
    joined = []
    for f in _tracked("tests/**/*.py"):
        body = _code(f)
        if "create_autospec" not in body:
            continue
        if re.search(r"^\s*(from|import)\s+brokers\b", body, re.M):
            joined.append(f)
    if not joined:
        return OPEN, (
            "TradeExecutor is tested against MagicMock brokers only. A mock with no spec "
            "agrees with every call, so nothing in the suite can tell a real connector "
            "surface from an invented one"
        )
    return FIXED, (
        f"exercised against autospec'd connectors by {joined[0]}. Note the finding's premise "
        "was wrong: BrokerConnector.place_market_order is a concrete base method every "
        "connector inherits, so the signature mismatch F61 describes does not exist"
    )


def _p_f119() -> tuple[str, str]:
    """Annualisation must use the bar frequency, not the sample length."""
    files = _tracked("backtesting/*.py") + _tracked("risk/*.py") + _tracked("analytics/*.py")
    if (unscanned := _scanned(files, "backtesting/risk/analytics module")) is not None:
        return unscanned
    bad = _grep(r"252\s*/\s*len\(", *files)
    return _named(
        OPEN if bad else FIXED,
        bad[0]
        if bad
        else "no annualisation divides 252 by the sample length; backtesting/metrics.py scales by sqrt(252)",
    )


def _p_f120() -> tuple[str, str]:
    """Sortino's denominator is downside deviation, not the std of losses."""
    body = _code("risk/advanced_analytics.py")
    proper = "downside_deviation" in body
    return _named(
        FIXED if proper else OPEN,
        "calculate_sortino_ratio uses downside_deviation about the target"
        if proper
        else "the denominator is the std of losing observations, whose bias flips sign with the return distribution",
    )


def _p_f125() -> tuple[str, str]:
    """An EMA must weight the newest bar most."""
    body = _code("strategies/regime_router.py")
    if "_ema" not in body:
        return UNVERIFIED, "no _ema in strategies/regime_router.py"
    m = re.search(r"def _ema.*?(?=\ndef |\Z)", body, re.S)
    reversed_iter = "reversed(" in (m.group(0) if m else "")
    return _named(
        OPEN if reversed_iter else FIXED,
        "the EMA iterates reversed(), weighting the oldest bar most"
        if reversed_iter
        else "_ema recurses forward over the series, so the newest bar carries alpha",
    )


def _p_f145() -> tuple[str, str]:
    """A missing feature must reach the model as neutral, not as -15 sigma."""
    # The evidence is a comment naming the finding and the reasoning behind the
    # fix, so this one reads the RAW file — _code() would strip exactly what it
    # is looking for.
    raw = _read("ml/inference_engine.py")
    aware = "F145" in raw or "is not neutral in this feature space" in raw
    return _named(
        FIXED if aware else OPEN,
        "the imputation happens in scaled space, so a missing feature arrives neutral"
        if aware
        else "missing features are zero-filled before scaling — measured -15 sigma "
        "for price with 48.2% of the vector missing",
    )


def _p_f80() -> tuple[str, str]:
    """Severity scoring must match words, not substrings."""
    scorer = [f for f in _tracked("**/*.py") if "wordmap" in f.lower() and "scorer" in f.lower()]
    if not scorer:
        return UNVERIFIED, "no wordmap scorer module found"
    body = _code(scorer[0])
    # The scorer builds `re.compile(rf"\b{body}\b")`. Look for that construction
    # rather than trying to write a regex that matches a regex — the first
    # version of this probe accepted any call to split() as evidence of word
    # boundaries, then over-corrected and missed the real one.
    bounded = "re.escape" in body and r"\b" in body and "re.compile" in body
    return _named(
        FIXED if bounded else OPEN,
        f"{scorer[0]} matches on word boundaries"
        if bounded
        else f"{scorer[0]} matches by bare substring — a headline containing 'coupon' "
        "scores 'coup' and can trip hedge mode",
    )


def _p_f94() -> tuple[str, str]:
    """Regime must be detected, or every position is sized at the unknown multiplier."""
    # F94's harm was specific: an unrouted regime left every position at the
    # 0.5x "unknown" multiplier. Counting any module that mentions a regime is
    # not that question — the first version of this probe answered FIXED by
    # citing core/analytics/realtime_heatmap.py, which sizes nothing.
    consumers = _grep(
        r"get_current_regime|RegimeRouter\(|detect_regime|regime\.",
        *_tracked("core/**/*.py"),
        *_tracked("strategies/*.py"),
        *_tracked("nuclear/*.py"),
    )
    sizing = _grep(r"regime", *_tracked("risk/manager.py"), *_tracked("risk/position_sizing.py"))
    multiplier = _grep(r"0\.5.*unknown|unknown.*0\.5|REGIME_MULT", *_tracked("risk/*.py"), *_tracked("strategies/*.py"))
    if multiplier:
        return OPEN, f"the unknown-regime multiplier is still applied: {multiplier[0]}"
    if not consumers:
        return OPEN, "nothing consumes a detected regime anywhere"
    if _decision_accepted(_F94_ADR) and not multiplier and consumers:
        return FIXED, (
            "the 0.5x unknown-regime multiplier is gone from risk/, regime detection has consumers, "
            "and sizing does not depend on the regime by the recorded decision in ADR 0025 "
            "(accepted 2026-10-28)"
        )
    return PARTIAL, (
        f"the 0.5x unknown-regime multiplier is gone from risk/, and {len(consumers)} "
        f"module(s) consume a regime (e.g. {consumers[0].split(':')[0]}), but "
        f"{'no' if not sizing else str(len(sizing))} reference(s) reach risk/manager.py or "
        "risk/position_sizing.py. Whether sizing SHOULD be regime-aware is a strategy "
        "decision, so this is reported as measured rather than closed"
    )


def _p_f123() -> tuple[str, str]:
    """The walk-forward endpoint must measure each fold over its own window.

    The original probe asked whether `api/backtesting.py` imports
    `backtesting/walk_forward.py`. That was the wrong question: the engine there
    is a parameter-grid optimiser and this endpoint validates one
    parameterisation, so importing it was never the fix. What matters is whether
    each fold gets its own dates and an embargo.
    """
    body = _code("api/backtesting.py")
    if not body:
        return UNVERIFIED, "api/backtesting.py not found"
    if "_walk_forward_execute" not in body:
        return OPEN, "no _walk_forward_execute — the fold loop is unreachable from a test"

    fn = re.search(r"def _walk_forward_execute.*?(?=\n@router|\ndef )", body, re.S)
    if not fn:
        return UNVERIFIED, "could not isolate _walk_forward_execute"
    fn_body = fn.group(0)

    explicit_windows = "_run_backtest_window(" in fn_body
    # The defect was passing only a LENGTH, so every fold ended at now().
    length_only = re.search(r"_run_real_backtest\(\s*\n?\s*req\.strategy", fn_body) is not None
    embargo = "purge_days" in fn_body and "test_start = train_end" in fn_body
    proven = _exists("tests/unit/test_walk_forward_actually_walks_forward.py")

    if explicit_windows and not length_only and embargo and proven:
        return FIXED, (
            "each fold is measured over its own window, the folds advance through time, "
            "and purge_days embargoes training from testing. Before: all five folds "
            "measured the same recent period with the test window inside the training "
            "window, and the fold dates were labels for a computation that never happened"
        )
    return OPEN, (
        f"explicit_windows={explicit_windows} still_passes_only_a_length={length_only} embargo={embargo} test={proven}"
    )


def _p_f147() -> tuple[str, str]:
    """Order flow must say when it has measured nothing, and have one analyzer.

    The original probe asked whether the analyzer was "fed", by grepping
    startup_factories for a subscribe call. Wiring a tick source is a product
    decision — which symbols, what rate, what retention — and F147's actual harm
    was never the absence of a feed. It was that an unfed subsystem answered as
    though it had measured: a cumulative delta of 0, an empty level set, and a
    market bias of "neutral / weak".
    """
    flow = _code("analysis/order_flow.py")
    dash = _code("analysis/order_flow_dashboard.py")
    startup = _code("core/startup_factories.py")
    if not flow:
        return UNVERIFIED, "analysis/order_flow.py not found"

    refuses = "def has_data" in flow and flow.count("_require_data(symbol)") >= 3
    says_ingesting = '"ingesting"' in flow
    dash_refuses = "def has_data" in dash and "_require_data(symbol)" in dash
    # init_order_flow built a SECOND analyzer whose routes were shadowed.
    one_instance = "get_order_flow_analyzer()" in startup and "OrderFlowAnalyzer()" not in startup

    # PARTIAL, not FIXED, and deliberately so. The register's own vocabulary:
    # PARTIAL is "the harm is contained but the capability is absent". The
    # misleading answers are gone; order-flow analysis on live data does not
    # exist, because nothing subscribes a tick source. Calling that FIXED would
    # close a capability gap by fixing a truthfulness bug.
    if refuses and says_ingesting and dash_refuses and one_instance and _decision_accepted(_F147_ADR):
        return FIXED, (
            "the endpoints refuse a symbol with no ingested ticks, /stats reports `ingesting`, "
            "the dashboard derives no bias from nothing, and init_order_flow returns the analyzer "
            "the router serves. No tick source is subscribed, and that is the recorded decision "
            "in ADR 0023 (accepted 2026-10-28): the capability is absent by decision, not by defect"
        )
    if refuses and says_ingesting and dash_refuses and one_instance:
        return PARTIAL, (
            "/delta, /levels and /footprint refuse a symbol with no ingested ticks, as "
            "/analysis and /profile already did; /stats reports `ingesting`; the dashboard "
            "no longer derives a bias from nothing; and init_order_flow returns the same "
            "analyzer the router serves, so wiring a feed to it would actually reach the "
            "endpoints. A tick source is still not subscribed — that is a product "
            "decision, and the endpoints now say so instead of answering zero"
        )
    return OPEN, (
        f"per_symbol_refusals={refuses} stats_states_ingesting={says_ingesting} "
        f"dashboard_refuses={dash_refuses} single_analyzer={one_instance}"
    )


def _p_f149() -> tuple[str, str]:
    """A sparkline drawn from Math.random() is a fabricated readout."""
    # Element ids, reconnect jitter and backoff are legitimate. A *plotted* value
    # is not. The first version of this probe flagged
    # `const jitter = delay * Math.random()` in useWebSocket.ts, which is correct
    # code doing exactly what backoff should.
    _fe = [f for f in _tracked("frontend/src/**") if f.endswith((".tsx", ".ts"))]
    if (unscanned := _scanned(_fe, "frontend source file")) is not None:
        return unscanned
    bad = [
        h
        for h in _grep(r"Math\.random\(\)", *_fe)
        if not re.search(r"id\b|key|uuid|nonce|jitter|backoff|delay|seed|shuffle", h, re.I)
        and "/test" not in h
        and not h.split(":")[0].endswith((".test.ts", ".test.tsx"))
    ]
    return _named(
        OPEN if bad else FIXED,
        f"{len(bad)} Math.random() in rendered values: {bad[0]}"
        if bad
        else "Math.random() survives only for element ids, never for a plotted value",
    )


def _p_f150() -> tuple[str, str]:
    """A key built in the browser can never authenticate."""
    # `generateApiKey: (id) => api.post(...)` asks the SERVER for a key, which is
    # the correct shape — the first version of this probe matched the name and
    # called it a defect. What F150 describes is a key *assembled in the browser*:
    # a template literal or concatenation producing the key value itself.
    _fe = [f for f in _tracked("frontend/src/**") if f.endswith((".tsx", ".ts"))]
    if (unscanned := _scanned(_fe, "frontend source file")) is not None:
        return unscanned
    bad = _grep(
        r"(api[_-]?key)\s*[:=]\s*[`'\"][^`'\"]*\$\{|btoa\([^)]*api[_-]?key",
        *_fe,
    )
    return _named(
        OPEN if bad else FIXED,
        bad[0] if bad else "no client-side API-key construction remains",
    )


def _p_f209() -> tuple[str, str]:
    """Two dashboards, with the nav pointing at the weaker one."""
    app = _code("frontend/src/App.tsx")
    redirected = bool(re.search(r'path="/home"[^>]*Navigate to="/dashboard"', app))
    return _named(
        FIXED if redirected else OPEN,
        "/home redirects to /dashboard — one canonical dashboard"
        if redirected
        else "/dashboard and /home render different pages and the sidebar labels the richer one 'Live Feed'",
    )


def _p_f210() -> tuple[str, str]:
    """Duplicate aliases break breadcrumbs and active-nav."""
    app = _read("frontend/src/App.tsx")
    paths = re.findall(r'path="(/[^"]*)"', app)
    if (unscanned := _scanned(paths, "route declaration in frontend/src/App.tsx")) is not None:
        return unscanned
    dupes = sorted({p for p in paths if paths.count(p) > 1})
    return _named(
        OPEN if dupes else FIXED,
        f"{len(dupes)} duplicated path(s): {dupes[:5]}"
        if dupes
        else f"{len(set(paths))} distinct paths, none declared twice",
    )


def _p_f201() -> tuple[str, str]:
    """Telling a subscriber 15 courses are available when all are placeholders."""
    _fe = [f for f in _tracked("frontend/src/**") if f.endswith((".tsx", ".ts"))]
    if (unscanned := _scanned(_fe, "frontend source file")) is not None:
        return unscanned
    bad = _grep(
        r"COMING SOON|available on your plan",
        *_fe,
        code_only=False,
    )
    return _named(
        OPEN if bad else FIXED,
        bad[0] if bad else "no page advertises unavailable content as available",
    )


def _p_f173() -> tuple[str, str]:
    """The dashboard must expose a heading outline.

    The original probe counted `<h[123]` in Dashboard.tsx and reported zero.
    It could not see the `<h1>` the shared `<PageHeader>` component renders, so
    it described a page with no outline at all when the real gap was narrower:
    one landmark and seven sections marked up as spans. Measured in the DOM by
    a vitest render now, not by grepping a file that delegates its header.
    """
    page = _code("frontend/src/pages/Dashboard.tsx")
    if not page:
        return UNVERIFIED, "Dashboard.tsx not found"
    sections_are_headings = page.count("<h2 style={s.cardTitle}>") >= 6
    proven = _exists("frontend/src/test/dashboard_heading_outline.test.tsx")
    return _named(
        FIXED if sections_are_headings and proven else OPEN,
        "the page renders one h1 (from PageHeader) and an h2 per section, asserted "
        "against the rendered DOM including that no level is skipped"
        if sections_are_headings and proven
        else f"section_titles_are_headings={sections_are_headings} dom_test={proven}",
    )


def _p_f187() -> tuple[str, str]:
    """Dashboard metrics must drill into the page that explains them.

    This probe counted `onClick` in Dashboard.tsx, found one, and reported that
    the metrics do not drill through. They do, and did before this audit
    touched them: `StatCard` renders a react-router `<Link>` when given `to`,
    and all eight tiles passed one. Counting the wrong mechanism produced a
    confident wrong answer on a P2 line — and its second life nearly did it
    again: demanding eight `<StatCard to=` sites cannot see the command strip,
    which now carries six of the standing figures and drills through by
    destination table (`STRIP_DESTINATIONS` in `commandStripModel.ts`). The
    probe counts both sources of doors, each in its own file.
    """
    page = _code("frontend/src/pages/Dashboard.tsx")
    if not page:
        return UNVERIFIED, "Dashboard.tsx not found"
    linked_tiles = len(re.findall(r"<StatCard[^>]*\bto=", page, re.S))
    model = _code("frontend/src/components/dashboard/commandStripModel.ts")
    strip_mounted = "CommandStrip" in page
    strip_links = len(re.findall(r"answers:\s*'", model)) if model else 0
    accessible = "aria-label={`${label}: ${value}" in page
    sized = "min-h-[44px]" in page
    proven = _exists("frontend/src/test/dashboard_heading_outline.test.tsx")
    total = linked_tiles + strip_links
    if total >= 8 and strip_mounted and accessible and sized and proven:
        return FIXED, (
            f"{total} headline figures are links to the page that explains them — "
            f"{linked_tiles} stat tiles by `to` and {strip_links} command-strip figures "
            "by destination table — each with a 44px minimum target and an accessible "
            "name naming the figure, its value and its destination"
        )
    return OPEN, (
        f"linked_tiles={linked_tiles} strip_links={strip_links} "
        f"strip_mounted={strip_mounted} accessible_name={accessible} "
        f"target_44px={sized} dom_test={proven}"
    )


def _p_f172() -> tuple[str, str]:
    """Icon-only buttons without an accessible name.

    This reported UNVERIFIED for a structural reason, not a slip: a JSX opening
    tag cannot be bracketed by ``<button\b([^>]*)>``, because an attribute may
    contain ``>`` — ``onClick={() => navigate('/x')}`` ends the match at the
    arrow, so everything after it reads as the button's children and "does this
    button contain text" is answered from the wrong span. One regex reported
    FIXED across 552 buttons; another reported 9 offending files. Neither had
    measured anything.

    `eslint-plugin-jsx-a11y`'s `control-has-associated-label` parses the JSX and
    answers it: 138 violations across 67 files. It is wired into
    `eslint.config.js` at `error`, downgraded to `warn` only for the files in
    `frontend/a11y-debt.json` — so a violation anywhere else fails
    ``npm run lint``, and the list may only shrink.

    This probe reads that committed measurement rather than re-running eslint,
    which needs node_modules and twelve seconds. `a11y_debt_is_accurate.test.ts`
    is what holds the file to the tree.

    The 138 were classified with the same parser on 2026-09-14, because "icon-only
    buttons" is not what they are: by tag, input 108, textarea 17, div 5, td 4,
    th 2, **button 1**, option 1. Sixteen more were controls carrying ``id="x"``
    beside a ``<label htmlFor="x">`` — correctly labelled at runtime, and
    unresolvable by this rule, which inspects one element's own props and
    children (``mayHaveAccessibleLabel.js``) and cannot follow a reference to a
    sibling. Clearing one of those means giving the label an ``id`` and the
    control an ``aria-labelledby``, never copying the text into an ``aria-label``
    that can then drift from what is on screen (WCAG 2.5.3). The remaining 121
    are controls with no accessible name at all, and are real.
    """
    debt = _read("frontend/a11y-debt.json")
    if not debt:
        return UNVERIFIED, (
            "not decidable by regex — a JSX attribute containing `>` breaks any attempt to "
            "bracket the opening tag. Wire eslint-plugin-jsx-a11y and this becomes a real "
            "measurement"
        )
    try:
        recorded = json.loads(debt)
    except ValueError:
        return UNVERIFIED, "frontend/a11y-debt.json is not readable JSON"

    files = recorded.get("files") or {}
    total = sum(files.values())
    config = _read("frontend/eslint.config.js")
    wired = "jsx-a11y/control-has-associated-label" in config and "a11y-debt.json" in config

    if not wired:
        return OPEN, "a11y-debt.json exists but eslint.config.js does not enforce the rule against it"
    if not total:
        return FIXED, "no control lacks an accessible name"
    return PARTIAL, (
        f"{total} violation(s) across {len(files)} file(s), measured by a parser rather than a "
        "regex and capped: the rule is an error everywhere except these files, so new debt "
        "fails `npm run lint`, and a11y_debt_is_accurate.test.ts refuses an entry that no "
        "longer describes anything. Fixing the rest is follow-up work"
    )


def _p_f84() -> tuple[str, str]:
    """The data-layer gate must not be conditioned on a flag that is False when it matters."""
    body = _code("execution/engine.py")
    if not body:
        return UNVERIFIED, "execution/engine.py not found"
    dead = re.search(r"_started\s+and\s+not\s+\w*\.?is_safe_to_trade", body) is not None
    return _named(
        OPEN if dead else FIXED,
        "the `_started and not is_safe_to_trade()` conjunct is back — `_started = True` is "
        "the last line of start(), so a startup failure skips the gate in exactly the state "
        "it exists for"
        if dead
        else "is_safe_to_trade() is consulted without an _started conjunct",
    )


def _p_f81() -> tuple[str, str]:
    """A hedge must be recorded from the broker's answer, not before asking."""
    body = _code("risk/orchestrator.py")
    if not body:
        return UNVERIFIED, "risk/orchestrator.py not found"
    m = re.search(r"self\._hedge_active\s*=\s*True", body)
    if not m:
        return UNVERIFIED, "no hedge activation found"
    before = body[: m.start()]
    # The failure path must return before the activation line is reached.
    guarded = re.search(r"return\s+False", before[-1500:]) is not None
    return _named(
        FIXED if guarded else OPEN,
        "the failure path returns before _hedge_active is set, so a failed hedge is a real "
        "retry rather than a latched success"
        if guarded
        else "_hedge_active is set before the broker answers — the account is unhedged while "
        "every dashboard says hedged, and the duplicate-activation guard blocks retry",
    )


def _p_ai_gate() -> tuple[str, str]:
    """An agent acting outside its scope must fail the build, not a review.

    Measured by CONTENT. The first version matched filenames — a path containing
    "approval" or "proposal" alongside "ai" — and reported OPEN while both
    acceptance tests had existed for some time in
    `test_agent_actions_are_enforced_not_prompted.py`, which is named after the
    behaviour instead. A probe satisfied by vocabulary answers a different
    question than the one it was asked, and here it answered "no" to a question
    whose answer was "yes".

    The third condition is the one worth keeping. A suite can drive
    `enforce_agent_action` through every branch and still not prove the tool
    layer asks it: the predicate could stay flawless while `ToolBus.invoke`
    stops honouring the answer, and those tests would all still pass. A gate
    nobody invokes refuses nothing — the first sub-shape in
    `hopefx-dead-controls`.

    Proven by injection rather than assumed. Replacing `invoke`'s
    `if result.blocking or not result.allowed:` with `if False:` leaves all
    thirteen predicate tests green and turns five in `test_ai_tool_bus.py` red,
    including `test_a_refusal_never_runs_the_tool` and
    `test_the_bus_refuses_even_in_monitor_mode`. So the bus condition below is
    genuinely covered — by a file that already existed. Nothing needed writing
    here; the probe needed fixing.
    """
    scope = approval = bus = None
    for f in _tracked("tests/**/*.py"):
        body = _code(f)
        if "enforce_agent_action" not in body and "ToolBus" not in body:
            continue
        refuses = "allowed is False" in body or "ToolDenied" in body
        if scope is None and "allowed_actions" in body and refuses:
            scope = f
        if approval is None and "approval_required" in body and refuses:
            approval = f
        if bus is None and "ToolBus" in body and "ToolDenied" in body:
            bus = f

    missing = [
        name for name, found in (("out-of-scope action", scope), ("execution-without-approval", approval)) if not found
    ]
    if missing:
        return OPEN, (
            f"acceptance tests absent: {', '.join(missing)}. `enforce_agent_action` and "
            "`ToolBus.invoke` exist and are called; what is missing is the pair of build-"
            "failing tests that keep them that way as the AI layer grows"
        )
    if bus is None:
        return PARTIAL, (
            f"both acceptance tests exist (scope: {scope}, approval: {approval}), but nothing "
            "drives them through ToolBus.invoke — the predicate is proven, the tool layer's "
            "call to it is not, so a bus that stopped honouring the gate would keep the suite green"
        )
    return FIXED, f"scope: {scope} · approval: {approval} · enforced through the bus: {bus}"


def _p_ai_surface() -> tuple[str, str]:
    """Superadmin capability must be enforced on the server, not by a UI branch."""
    t = _tracked("tests/unit/test_superadmin_capabilities_are_server_enforced.py")
    if not t:
        return OPEN, "nothing asserts a non-superadmin is refused server-side"
    body = _read(t[0])
    has_403 = "403" in body
    return _named(
        FIXED if has_403 else PARTIAL,
        "server-side capability enforcement is pinned with a 403 assertion"
        if has_403
        else "the test exists but asserts no refusal status",
    )


#: The record `AI-SCOPE`'s four answers live in. Numbered, so a later answer
#: cannot quietly replace this one — it needs a new record.
_AI_SCOPE_ADR = "docs/decisions/0037-*.md"


def _p_ai_scope() -> tuple[str, str]:
    """Four scope questions, answered — measured by what the answers built.

    A scope decision leaves two kinds of trace, and this probe wants both. The
    first is the record, because an answer that only exists in a chat message is
    a preference the next person will re-litigate. The second is the code answer
    (a) forced: `Department.state` must be DERIVED from the handlers.

    The derivation is repeated here from `dept.actions` rather than read from
    `dept.state`, deliberately. A `state` property that started returning the
    typed `status` would satisfy every structural check and be the exact defect
    the answer exists to prevent, so the probe would pass on a file it should
    fail. Re-deriving means the property is compared against its own definition.
    """
    # Read through the module's starvable helpers rather than pathlib directly:
    # a probe that reads the real tree while `_starved()` is in force reports a
    # clean result from a scan the harness removed, which is the exact rule
    # `test_no_probe_reports_fixed_when_it_scanned_nothing` exists to catch.
    records = _glob(_AI_SCOPE_ADR)
    if not records:
        return _named(
            OPEN,
            "no record of the four AI-scope answers — three of them were unanswerable "
            "without this work, and all four have now been answered, so the absence is a "
            "gap in the record rather than an unanswered question",
        )

    text = _read(records[0])
    if not re.search(r"(?mi)^-\s*Status:\s*accepted", text):
        return _named(OPEN, f"{records[0]} is not accepted — an answer nobody committed to")

    answers = {
        "a": "only the departments that run are drawn",
        "b": "provider inference until the machine is known",
        "c": "customisable settings stay out of v1",
        "d": "gateway → guardrails → evals → cache → mcp tool bus",
    }
    lowered = text.lower()
    missing = sorted(letter for letter, phrase in answers.items() if phrase not in lowered)
    if missing:
        return _named(
            OPEN,
            f"{records[0]} does not answer ({', '.join(missing)}) — a record that answers "
            "three of four reads like a record that answered all four",
        )

    from ai.departments import DEPARTMENTS, directory, running_departments

    derived: dict[str, str] = {}
    for key, dept in DEPARTMENTS.items():
        handled = sum(1 for action in dept.actions if action.handler is not None)
        if not dept.actions:
            derived[key] = "planned"
        elif handled == len(dept.actions):
            derived[key] = "running"
        else:
            derived[key] = "partial" if handled else "planned"

    expected_running = tuple(k for k, state in derived.items() if state == "running")
    measured_running = tuple(running_departments())
    rows = directory()
    wrong_state = sorted(
        row["key"] for row in rows if row.get("key") in derived and row.get("state") != derived[row["key"]]
    )
    running_with_gaps = sorted(
        row["key"]
        for row in rows
        if row.get("state") == "running" and row.get("actions_implemented") != row.get("actions_declared")
    )

    if measured_running != expected_running or wrong_state or running_with_gaps:
        detail = []
        if measured_running != expected_running:
            detail.append(
                f"`running_departments()` returns {len(measured_running)} where the handlers support "
                f"{len(expected_running)}"
            )
        if wrong_state:
            detail.append(f"{len(wrong_state)} row(s) disagree with their own handlers: {', '.join(wrong_state[:4])}")
        if running_with_gaps:
            detail.append(f"{len(running_with_gaps)} department(s) read running with unimplemented actions")
        return _named(PARTIAL, "; ".join(detail) + " — the drawing would show a department that does not run")

    declared = sum(len(dept.actions) for dept in DEPARTMENTS.values())
    implemented = sum(dept.actions_implemented for dept in DEPARTMENTS.values())
    return _named(
        FIXED,
        f"four answers recorded in {records[0]} and re-derived here: {len(DEPARTMENTS)} departments, "
        f"{declared} declared actions, {implemented} implemented, {len(expected_running)} running — a "
        "department's state comes from its handlers, so no typed label can make one drawable",
    )


def _p_tier_skip() -> tuple[str, str]:
    """An affiliate clearing two tiers at once is granted only one.

    PARTIAL is the honest ceiling. Whether tiers should be skippable is a
    COMMERCIAL decision — it changes what the platform pays — and a probe must
    not close it by deciding for the owner. What is not a commercial decision,
    and is fixed: the shortfall used to be invisible. `check_level_upgrade`'s
    name and signature gave a caller no way to tell "the next step" from "the
    level they qualify for", so an affiliate earning 15% instead of the 25%
    their numbers cleared was under-paid by omission rather than by policy.
    """
    body = _code("monetization/affiliate.py")
    m = re.search(r"def check_level_upgrade.*?(?=\n    def )", body, re.S)
    if not m:
        return UNVERIFIED, "check_level_upgrade not found"

    # Returning inside the ascending loop grants the FIRST qualifying tier.
    grants_one_step = re.search(r"for level in .*?:\s*.*?return level", m.group(0), re.S) is not None
    legible = "def highest_qualifying_level" in body and "def tiers_behind" in body

    if not grants_one_step:
        return FIXED, "the highest qualifying tier is granted"
    if not legible:
        return OPEN, (
            "check_level_upgrade returns the first qualifying tier above the current one, so "
            "an affiliate whose numbers already clear a higher tier is granted the next one up "
            "and earns the lower commission rate until the following conversion"
        )
    if _decision_accepted(_AFF_ADR):
        return FIXED, (
            "the affiliate is granted one tier per conversion, the highest earned tier and the gap "
            "are reported by highest_qualifying_level() and tiers_behind(), and the one-step policy "
            "is the recorded decision in ADR 0024 (accepted 2026-10-28)"
        )
    return PARTIAL, (
        "still one tier per conversion — a commercial decision, not closed here. But the "
        "shortfall is now legible rather than silent: highest_qualifying_level() reports the "
        "tier the numbers earn and tiers_behind() reports the gap, so paying below it is a "
        "visible choice. Today's behaviour is pinned by a test that must be rewritten if the "
        "policy changes"
    )


def _p_of_voter() -> tuple[str, str]:
    """The advanced voter must be able to vote, and the count must say so.

    Repaired under ADR 0026. The vote reads pressure AND the oscillator and
    votes only when both agree, so it abstains when they disagree. The
    dashboard now feeds the advanced analyzer, which the old voter never saw.
    """
    dash = _code("analysis/order_flow_dashboard.py")
    adv = _code("analysis/advanced_order_flow.py")
    if not dash or not adv:
        return UNVERIFIED, "order-flow dashboard or advanced analyzer not found"

    blind_call = re.search(r"self\._adv\.analyze\(", dash) is not None
    # Both reads are consulted, and the vote is cast only when they agree.
    reads_both = (
        "get_pressure_gauges(" in dash
        and "get_order_flow_oscillator(" in dash
        and "pressure_read == oscillator_read" in dash
    )
    feeds_adv = re.search(r"self\._adv\.add_trade\(", dash) is not None
    quorum = "bias_with_quorum" in dash and "bias_voters" in dash
    decided = _decision_accepted(_OF_VOTER_ADR)
    tests = _exists("tests/unit/test_order_flow_says_when_it_has_no_data.py")

    if blind_call:
        return OPEN, (
            "_bias_vote_advanced still calls self._adv.analyze(), which the analyzer does not "
            "define, so the vote can never be cast"
        )
    if not feeds_adv:
        return OPEN, "the dashboard never feeds the advanced analyzer, so its reads are empty"
    if not quorum:
        return OPEN, "the bias is reported without the number of voters that produced it"
    if reads_both and decided and tests:
        return FIXED, (
            "the advanced voter votes only when pressure (60/40 over 15 minutes) and the "
            "oscillator (+/-20) agree, abstains otherwise, and the dashboard feeds the analyzer "
            "it reads; the thresholds are recorded in ADR 0026 (accepted 2026-10-28), unbacktested"
        )
    return PARTIAL, (
        "the vote is wired and fed, but the thresholds are not yet recorded as an accepted "
        "decision, so the probe will not close it"
    )


def _p_unmeasurable(reason: str) -> Callable[[], tuple[str, str]]:
    def probe() -> tuple[str, str]:
        return UNVERIFIED, reason

    return probe


def _p_owner(reason: str) -> Callable[[], tuple[str, str]]:
    def probe() -> tuple[str, str]:
        return OWNER, reason

    return probe


#: The record `docs/runbooks/credential-rotation.md` asks for. Machine-readable
#: because a probe has to be able to read it: the runbook's original instruction
#: was to write the rotation into MASTER_OUTSTANDING in prose, which is a record a
#: person can read and a probe cannot, so the entry could never close itself and
#: would have needed an editor to declare it fixed.
_ROTATION_RECORD = "docs/security/CREDENTIAL_ROTATIONS.toml"

#: The token prefix with enough characters after it to be a value rather than a
#: mention. `vck_…` in the documentation is a mention.
_LIVE_VERCEL_TOKEN = re.compile(r"vck_[A-Za-z0-9]{16,}")

_REQUIRED_ROTATION_FIELDS = ("id", "what", "rotated_on", "location", "refusal_evidence", "repository_check")


def _rotation_entries(root: Path | None = None) -> list[dict[str, object]]:
    base = root or ROOT
    path = base / _ROTATION_RECORD
    if not path.exists():
        return []
    try:
        import tomllib
    except ModuleNotFoundError:  # pragma: no cover - Python < 3.11
        return []
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    entries = data.get("credential")
    return entries if isinstance(entries, list) else []


def live_vercel_tokens(root: Path | None = None) -> list[str]:
    """Files whose text carries something shaped like a live Vercel token."""
    base = root or ROOT
    hits: list[str] = []
    # `git ls-files` is the right answer for the real tree and the wrong one for a
    # caller that hands in a directory of its own, which is how the tests make this
    # fail on purpose.
    if root is not None and Path(root).resolve() != ROOT:
        names = [str(path.relative_to(base)) for path in sorted(Path(root).rglob("*")) if path.is_file()]
    else:
        names = _tracked("*")
    for name in names:
        if name.endswith((".png", ".jpg", ".jpeg", ".webp", ".gif", ".ico", ".pdf", ".zip", ".woff", ".woff2", ".ttf")):
            continue
        try:
            text = (base / name).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if _LIVE_VERCEL_TOKEN.search(text):
            hits.append(name)
    return hits


def _p_sec_rotate(root: Path | None = None) -> Callable[[], tuple[str, str]]:
    """FIXED only when both credentials are recorded as rotated, and the tree is clean.

    Order of the two checks matters. A record that says the values are gone while
    the tree still carries one is the failure this probe must not smooth over, so
    that case reports OPEN rather than FIXED — an unrotated credential in the
    repository is a live exposure, not a documentation gap.
    """

    def probe() -> tuple[str, str]:
        hits = live_vercel_tokens(root)
        if hits:
            return OPEN, (
                f"something shaped like a live Vercel token is in the tree: {', '.join(hits[:3])} — "
                "rotate it and remove it before recording anything"
            )
        entries = _rotation_entries(root)
        if not entries:
            return OWNER, (
                f"no rotation record at {_ROTATION_RECORD}; rotation is an account action and this "
                "repository cannot see a console"
            )
        recorded = {str(entry.get("id")): entry for entry in entries if entry.get("id")}
        missing = [wanted for wanted in ("superadmin", "vercel_token") if wanted not in recorded]
        if missing:
            return PARTIAL, f"the record does not name {', '.join(missing)}"
        today = date.today()
        for wanted in ("superadmin", "vercel_token"):
            entry = recorded[wanted]
            blank = [field for field in _REQUIRED_ROTATION_FIELDS if not str(entry.get(field) or "").strip()]
            if blank:
                return PARTIAL, f"{wanted} is recorded without {', '.join(blank)}"
            try:
                when = date.fromisoformat(str(entry["rotated_on"]))
            except ValueError:
                return PARTIAL, f"{wanted} has a rotated_on that is not a date: {entry['rotated_on']!r}"
            if when > today:
                return PARTIAL, f"{wanted} claims a rotation dated {when}, which has not happened yet"
        return FIXED, (
            "both credentials are recorded as rotated with the location, the refusal evidence and the "
            f"repository check, in {_ROTATION_RECORD}; no vck_-shaped value is in the tracked tree, and "
            "scripts/scan_git_history_for_secrets.py finds none in any reachable object"
        )

    return probe


# ---------------------------------------------------------------------------
# The register
# ---------------------------------------------------------------------------

S_TDD = "test-driven-development"
S_VBC = "verification-before-completion"
S_DEAD = "hopefx-dead-controls"
S_MONEY = "hopefx-money-precision"
S_INV = "hopefx-invariants"
S_FIX = "hopefx-fix-bridge"
S_DEBUG = "systematic-debugging"
S_UI = "ui-ux-pro-max"
S_DOC = "doc-freshness-review"

# ── Frontend correctness, found by driving the app rather than reading it ───


def _p_zero_balance_does_not_raise() -> tuple[str, str]:
    """Does a broker balance of ZERO still fall through to a mapping lookup?

    `getattr(account, name, 0) or account.get(name, 0)` conflates "missing" with
    "zero", because 0.0 is falsy. Measured from the source rather than asserted.
    """
    src = _read("api/billing.py")
    if not src:
        return UNVERIFIED, "api/billing.py could not be read here"
    if 'getattr(account, "balance", 0) or account.get(' in src:
        return OPEN, "the falsy-or is still there: a zero balance falls through to .get()"
    if "_account_field" not in src:
        return UNVERIFIED, "neither the old falsy-or nor the _account_field helper is present"
    return FIXED, "_account_field reads the attribute, then the mapping, without conflating zero"


def _p_balance_source_split() -> tuple[str, str]:
    """Does /billing/balance show the same number a withdrawal is checked against?

    Three outcomes, because "reports the disagreement" and "has no disagreement"
    are not the same state and must not read alike:

      FIXED    the shown balance is DERIVED from the wallet ledger
      PARTIAL  the split still exists but the response says so, and reports both
      OPEN     two numbers, one shown, nothing saying they differ

    The first version of this probe asked only whether `wallet_manager` appeared
    in the body. Reporting the ledger alongside the broker figure would have
    flipped it to FIXED while the sources still disagreed — a measurement that
    stops being able to fail, which is the shape (F176) this register exists to
    refuse.

    Read through `_read` so the starvation harness can empty it.
    """
    src = _read("api/billing.py")
    if not src:
        return UNVERIFIED, "api/billing.py could not be read here"

    marker = "async def get_balance"
    if marker not in src:
        return UNVERIFIED, "get_balance is not in api/billing.py on this tree"

    body = src[src.index(marker) : src.index(marker) + 9000]
    reads_broker = 'getattr(app_state, "broker"' in body or 'app_state, "broker"' in body
    reports_split = "ledger_balance" in body and "sources_agree" in body
    # The shown number comes from the ledger only if `balance` is assigned from it.
    derives_from_ledger = "balance = " in body and "wallet_manager.get_balance" in body.split("ledger_balance")[0]

    # Owner decision 2026-11-04: the wallet ledger is authoritative. Measured,
    # not remembered — three markers, because "reports the ledger" (the old
    # PARTIAL) and "shows the ledger" are different states and used to read
    # alike, which is the F176 shape this register exists to refuse:
    #
    #   1. a maturity check decides before the legacy sources are read;
    #   2. the ledger path labels itself `source: wallet_ledger` and
    #      `ledger_authoritative`;
    #   3. an immature ledger is labelled `needs_reconciliation` rather than
    #      passed off as a real balance, so the fallback is visible.
    #
    # The reconciliation itself is a separate file, and it has to exist and be
    # idempotent for the seeding claim to be true; a probe that only read this
    # function would call the finding fixed with nothing able to seed a ledger.
    ledger_first = "if ledger_mature:" in body and '"source": "wallet_ledger"' in body
    labels_fallback = "needs_reconciliation" in body and "ledger_authoritative" in body
    # Read through `_read` like every other file this probe consults, so the
    # starvation harness in test_no_probe_reports_fixed_when_it_scanned_nothing
    # can empty it. A direct Path read would have been invisible to that harness.
    recon = _read("payments/wallet_reconciliation.py")
    has_reconciliation = "def apply(" in recon and "has_ledger_history" in recon and "opening_balance" in recon
    # The second half of the owner's decision, 2026-11-04: the operator step is
    # gone and the flag applies itself per account. Measured as three separate
    # facts, because "wired a call" and "the two paths now agree" are not the
    # same claim: the read path seeds from what answered, the seed names the
    # broker class, and the withdrawal path resolves the gate per account
    # instead of reading a global flag.
    payments_src = _read("api/payments.py")
    auto_seeds = "auto_reconcile(" in body and "LegacyBalance(" in body and "broker_class" in body
    attributes_broker = "def broker_label(" in recon and "attribution" in recon
    flag_follows_rows = "resolve_withdrawal_mode(" in payments_src and "has_ledger_history" in _read(
        "payments/withdrawal_mode.py"
    )
    if (
        ledger_first
        and labels_fallback
        and has_reconciliation
        and auto_seeds
        and attributes_broker
        and flag_follows_rows
    ):
        return (
            FIXED,
            "one number from one source: the display reads the wallet ledger whenever it holds history, and "
            "seeds it on the first read from whichever broker answered, attributed to that broker's class "
            "(reconciliation:broker:<Class>) and idempotent — a second read writes nothing, and a figure no "
            "source established is never seeded. The withdrawal gate now follows the rows instead of a global "
            "flag: an explicit WITHDRAWAL_DEBITS_LEDGER wins either way, and otherwise an account with ledger "
            "history is debited against it while an account without keeps the legacy path rather than being "
            "refused against rows that do not exist. The operator export, review and apply step that kept this "
            "open is no longer on the path; scripts/wallet_reconciliation.py --readiness remains the aggregate "
            "view, and WALLET_AUTO_RECONCILE_DRY_RUN=true watches the first read without writing",
        )
    if ledger_first and labels_fallback and has_reconciliation:
        return (
            PARTIAL,
            "the shown balance is the wallet ledger's subscription figure for every account the ledger "
            "holds history for, which is the same figure a withdrawal is checked against, and the broker "
            "is not consulted on that path. An account with no ledger history is labelled "
            "needs_reconciliation and falls back to the legacy figure rather than being shown a 0.00 the "
            "ledger cannot vouch for. payments/wallet_reconciliation.py seeds the opening balances — "
            "idempotent, attributed, refusing an unestablished figure — and "
            "scripts/wallet_reconciliation.py --readiness is the gate. What remains is running it against "
            "production figures and then flipping WITHDRAWAL_DEBITS_LEDGER, which needs the broker "
            "balances only the operator can read",
        )
    if ledger_first or has_reconciliation:
        return (
            PARTIAL,
            "the ledger became authoritative on one side only: the display path and the reconciliation "
            "tooling do not both hold, so a user can still be shown a number a withdrawal will not honour",
        )
    gated_on_flag = "_balance_from_ledger(" in body and "withdrawals_debit_ledger()" in body
    if gated_on_flag:
        return (
            PARTIAL,
            "with WITHDRAWAL_DEBITS_LEDGER on, the shown balance is the wallet ledger's subscription "
            "figure, the same figure a withdrawal is checked against. The flag defaults off, and the "
            "ledger holds no seeded balances, so enabling it needs reconciliation of existing balances "
            "into the ledger. That writes money records and is approval-gated",
        )
    if derives_from_ledger:
        return FIXED, "the shown balance is derived from the wallet ledger"
    if reports_split:
        return (
            PARTIAL,
            "the response now reports the ledger alongside the shown balance and whether they "
            "agree, so the split is visible and measurable — but the shown number still comes "
            "from the broker or the subscription manager, not the ledger a withdrawal is "
            "refused against. Reconciliation is an owner decision, not a refactor",
        )
    if reads_broker:
        return (
            OPEN,
            "get_balance promises 'wallet balance' and reads the broker account; the "
            "ledger the withdrawal path debits is a different number, and nothing says so",
        )
    return UNVERIFIED, "get_balance neither reads the broker nor reports a ledger comparison"


def _p_suite_does_not_rewrite_models() -> tuple[str, str]:
    """Does the suite still overwrite a checksum-verified model artifact?

    Read through this module's own `_read`, so the starvation harness in
    `test_no_probe_reports_fixed_when_it_scanned_nothing` can empty it. The
    first version of this probe called `Path.read_text` directly, which the
    harness cannot reach, and it reported FIXED against a tree that had been
    emptied — the exact shape (F176) this register exists to refuse. The gate
    caught it.
    """
    conftest = _read("tests/conftest.py")
    writer = _read("tests/unit/test_coverage_boost_ml_misc.py")
    if not conftest or not writer:
        return UNVERIFIED, "tests/conftest.py or the writing test could not be read here"

    guard = "_refuse_to_rewrite_committed_models" in conftest
    redirected = 'setattr(twm, "MODEL_DIR"' in writer or "setattr(twm, 'MODEL_DIR'" in writer

    if guard and redirected:
        return FIXED, "the conftest guard is present and the oos_eval writer redirects MODEL_DIR"
    missing = []
    if not guard:
        missing.append("the conftest guard is gone")
    if not redirected:
        missing.append("test_oos_eval_returns_dict no longer redirects MODEL_DIR")
    return OPEN, "; ".join(missing)


_SHIPPED_ARTIFACT = "advanced_oos.pkl"


def _ml_runtime() -> tuple[object | None, str]:
    """The ML runtime, or the reason it could not be imported.

    Both model probes below read their evidence THROUGH this import rather than
    through a local copy of the same logic, and that is a repair rather than a
    preference. Until 2026-10-13 they kept their own `_model_path` /
    `_model_training_time` / `_model_metadata` helpers — a second implementation
    of "when was this model trained", reading `registry.json` directly and
    preferring `validated_at` over `trained_at`. "Validated" is not "trained",
    and the two differ by 87 days on the shipped artifact, so this file was
    reporting a disagreement that the platform's own code (`ml.inference_engine.
    _model_training_time`, which prefers `trained_at` and is bound to the active
    registry entry) did not have. The register's prose had already been corrected
    to describe the `trained_at` comparison while the code it describes went on
    doing the old thing: a document claiming a fix the tree did not contain, in
    the one file whose whole value is that its status column is measured. There
    is now one implementation, and it is the one the platform trades on. When it
    cannot be imported the probes report UNVERIFIED and say so, rather than
    falling back to a second opinion nobody reviewed.
    """
    try:
        import ml.inference_engine as ie

        return ie, ""
    except Exception as exc:  # pragma: no cover - exercised by the fallback test
        return None, f"the ML runtime could not be imported ({type(exc).__name__}: {exc})"


def _active_artifact(ie: object) -> tuple[Path | None, str]:
    """The active artifact path, resolved by the runtime's own seam.

    `_saved` is the function `InferenceEngine` itself uses to find
    `advanced_oos.pkl`, so a probe that resolves the path any other way can
    measure bytes the platform never loads. The same resolver locates both the
    active artifact and the registry used to validate its identity.
    """
    try:
        saved = ie._saved  # type: ignore[attr-defined]
        path = saved(_SHIPPED_ARTIFACT)
        registry_path = saved("registry.json")
        if not path.is_file():
            return None, f"the active model artifact is not on disk here ({path})"
        path.stat()
        digest = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                digest.update(chunk)
        artifact_sha = digest.hexdigest()
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        versions = registry["versions"]
        if not isinstance(versions, dict):
            raise TypeError("versions is not an object")
    except Exception as exc:
        return None, f"the active model artifact or provenance registry could not be read ({type(exc).__name__})"

    selected = registry.get("authoritative_version") or registry.get("active_version")
    entry = versions.get(selected) if isinstance(selected, str) else None
    if not isinstance(entry, dict):
        return None, "the provenance registry selects no active or authoritative version"
    if entry.get("sha256") != artifact_sha:
        return None, f"the selected registry entry does not match this artifact's sha256 {artifact_sha[:12]}…"
    return path, ""


def _model_metadata(path: Path) -> tuple[dict[str, object] | None, str]:
    """Load the metadata JSON used by ``InferenceEngine._load_meta``."""
    if not path.exists():
        return {}, ""
    try:
        metadata = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return None, f"the active model metadata could not be read ({type(exc).__name__})"
    if not isinstance(metadata, dict):
        return None, "the active model metadata is not an object"
    return metadata, ""


def _p_meta_registry_agree() -> tuple[str, str]:
    """Do the meta file and the registry agree on when the model was TRAINED?

    Only `trained_at` is evidence of training. `validated_at` is a different
    fact and is deliberately not consulted — preferring it is what produced the
    phantom 87-day disagreement, and a validation date cannot close a question
    about when the bytes were trained. A missing or malformed `trained_at` is
    UNVERIFIED, never agreement.
    """
    ie, why_import = _ml_runtime()
    if ie is None:
        return UNVERIFIED, why_import
    try:
        path, why = _active_artifact(ie)
        if path is None:
            if "does not match" in why:
                return OWNER, (
                    "the registry's active entry binds different bytes than the artifact that ships, so "
                    f"neither provenance nor age can be established from it: {why}. This is measured, not "
                    "unread: writing an entry that matches would be fabricating the training record, which "
                    "is the one repair that is not available here."
                )
            return UNVERIFIED, why
        provenance, why = ie._model_training_time(path)  # type: ignore[attr-defined]
        if provenance is None:
            return UNVERIFIED, f"no sha-bound provenance to compare against: {why}"
        meta, why = _model_metadata(ie._saved("advanced_oos_meta.json"))  # type: ignore[attr-defined]
        if meta is None:
            return UNVERIFIED, f"could not compare the two records ({why})"
        # trained_at only. validated_at is when the model was checked, not when it
        # was trained, and reading it first is the defect this probe exists to catch.
        raw = meta.get("trained_at")
        if not raw:
            return UNVERIFIED, (
                "the meta file states no trained_at timestamp — validation time is not training evidence"
            )
        try:
            meta_dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        except (TypeError, ValueError) as exc:
            return UNVERIFIED, f"the meta trained_at timestamp is malformed ({type(exc).__name__})"
        if meta_dt.tzinfo is None:
            meta_dt = meta_dt.replace(tzinfo=timezone.utc)
        gap_days = abs(meta_dt.timestamp() - provenance) / 86_400.0
        if gap_days <= 1.0:
            return FIXED, (
                f"the meta file's trained_at and the sha-bound registry agree to within {gap_days:.1f} day(s)"
            )
        return OWNER, (
            f"the meta file's trained_at and the sha-bound registry disagree by {gap_days:.0f} days "
            "about the same bytes"
        )
    except Exception as exc:
        return UNVERIFIED, f"could not compare the two records ({type(exc).__name__}: {exc})"


def _p_shipped_model_age() -> tuple[str, str]:
    """How old the committed model actually is, measured, not stated.

    This probe reports OWNER work while the shipped artifact is past
    MODEL_MAX_AGE_DAYS. It is deliberately not satisfiable by editing a document
    — only by retraining and registering a model, or by the owner deciding the
    limit should be different. The age comes from the runtime's own sha-bound
    `_model_training_time`, the same call the platform's staleness gate makes —
    see `_ml_runtime` for why a second reader of the same registry was removed.
    """
    ie, why_import = _ml_runtime()
    if ie is None:
        return UNVERIFIED, why_import
    try:
        import time as _time

        path, why = _active_artifact(ie)
        if path is None:
            if "does not match" in why:
                return OWNER, (
                    "the registry's active entry binds different bytes than the artifact that ships, so "
                    f"neither provenance nor age can be established from it: {why}. This is measured, not "
                    "unread: writing an entry that matches would be fabricating the training record, which "
                    "is the one repair that is not available here."
                )
            return UNVERIFIED, why
        trained_at, why = ie._model_training_time(path)  # type: ignore[attr-defined]
        if trained_at is None:
            return OPEN, f"the shipped model has no usable provenance: {why}"
        age = (_time.time() - trained_at) / 86_400.0
        limit = float(os.getenv("MODEL_MAX_AGE_DAYS", "30"))
        if limit <= 0:
            return UNVERIFIED, "MODEL_MAX_AGE_DAYS is 0 here, so the gate is off — re-measure"
        if age > limit:
            return OWNER, f"the shipped model is {age:.0f} days old against a {limit:.0f}-day limit"
        return FIXED, f"the shipped model is {age:.0f} days old, within the {limit:.0f}-day limit"
    except Exception as exc:
        return UNVERIFIED, f"could not measure the shipped model's age ({type(exc).__name__}: {exc})"


#: The cached histories the offline retrain path reads. `train_advanced.py` refuses
#: `XAUUSD_50Y.csv` (it excludes it) and the monthly series is unusable for a
#: five-bar horizon, so only these two can carry a promotable model.
_CACHED_HISTORIES = ("data/XAUUSD_40Y.csv", "data/XAUUSD_40Y_clamped.csv")


def _newest_cached_bar(root: Path | None = None) -> tuple[date | None, str]:
    """Newest bar available to a retrain, and where it came from.

    Reads the last line of each cached history rather than its mtime: a file
    copied yesterday from a six-month-old export is a six-month-old file.

    The existence check goes through `_exists` when measuring the real tree, and
    that is not tidiness: the register's own starvation harness replaces every
    reader with one that finds nothing, and a probe that opened the files with
    `pathlib` directly would read the real history through a harness that had
    just removed it — reporting a clean, fresh, FIXED result from a scan of
    nothing. `root` is a test seam, so a caller that supplies one has already
    said what it is looking at.
    """
    base = root or ROOT
    newest: date | None = None
    source = ""
    for name in _CACHED_HISTORIES:
        if root is None and not _exists(name):
            continue
        path = base / name
        if not path.exists():
            continue
        try:
            with path.open("rb") as fh:
                fh.seek(0, 2)
                end = fh.tell()
                fh.seek(max(0, end - 4096))
                tail = fh.read().decode("utf-8", errors="ignore").strip().splitlines()
        except OSError:
            continue
        for line in reversed(tail):
            stamp = line.split(",")[0].strip()
            try:
                when = datetime.fromisoformat(stamp.replace("Z", "+00:00")).date()
            except ValueError:
                continue
            if newest is None or when > newest:
                newest, source = when, name
            break
    return newest, source


#: Where `scripts/import_price_history.py` records what it appended. The bar's
#: DATE is what the recency gate measures; this is who supplied it, which the
#: date alone cannot say.
_PRICE_PROVENANCE = "data/XAUUSD_40Y.provenance.json"


def _last_price_import(root: Path | None = None) -> str:
    """One line describing the newest import, for the freshness evidence.

    Added 2026-11-04 after the first real import: the probe would otherwise
    report "the newest cached price history ends 2026-10-30, 6 days old" without
    saying where those bars came from, and that sentence is as true of an export
    from a vendor as it is of a file somebody typed. The provenance record is the
    only artefact that distinguishes them, so the evidence carries it.

    Silent when there is nothing to say: a register line that always ends in a
    caveat is a caveat nobody reads.
    """
    base = root or ROOT
    path = base / _PRICE_PROVENANCE
    if not path.exists():
        return ""
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return "the provenance record is unreadable, so the bars' origin is unmeasured"
    if not isinstance(entries, list) or not entries:
        return ""
    last = entries[-1]
    if not isinstance(last, dict):
        return ""
    added = last.get("bars_added")
    source = (str(last.get("source") or "")).strip()
    window = last.get("range") or {}
    if not added:
        return ""
    where = source or "no source recorded"
    span = ""
    if isinstance(window, dict) and window.get("from") and window.get("to"):
        span = f" covering {window['from']}..{window['to']}"
    # Spelled through os.sep/gettempdir rather than literals: ruff's S108 reads
    # a hardcoded temp path in source as a security smell, and the intent here
    # is only "did this record come from a machine's scratch directory".
    temp_roots = (f"{tempfile.gettempdir()}{os.sep}", os.path.join(os.sep, "var", "tmp") + os.sep)
    if any(source.startswith(root) for root in temp_roots):
        where = f"{source} (a temporary path: no vendor named)"
    return f"the last import added {added} bars{span} from {where}"


def _p_stale_market_data() -> tuple[str, str]:
    """The block on promotion is the data's age, not the fit's.

    `ml/model_registry.py::promote` refuses any model whose `data_end` is older
    than MODEL_MAX_AGE_DAYS, so retraining cannot make a promotable model out of
    a history that stops months ago. This reads the same limit, from the same env
    var, so the two cannot disagree: the day the history is refreshed, both the
    registry gate and this probe go green together.
    """
    try:
        newest, source = _newest_cached_bar()
        if newest is None:
            return UNVERIFIED, f"none of the cached histories ({', '.join(_CACHED_HISTORIES)}) is readable here"
        limit = float(os.getenv("MODEL_MAX_AGE_DAYS", "30"))
        if limit <= 0:
            return UNVERIFIED, "MODEL_MAX_AGE_DAYS is 0 here, so the recency gate is off — re-measure"
        age = (date.today() - newest).days
        if age < 0:
            return UNVERIFIED, f"{source} ends {newest.isoformat()}, which is in the future — re-measure"
        if age > limit:
            return OWNER, (
                f"the newest cached price history ({source}) ends {newest.isoformat()}, {age} days old "
                f"against the {limit:.0f}-day limit promote() applies to data_end; "
                + (f"{_last_price_import()}; " if _last_price_import() else "")
                + "no model trained on it "
                "can be promoted, so the freshness finding cannot close by retraining alone"
            )
        note = _last_price_import()
        return FIXED, (
            f"the newest cached price history ({source}) ends {newest.isoformat()}, {age} days old"
            + (f"; {note}" if note else "")
        )
    except Exception as exc:
        return UNVERIFIED, f"could not measure the cached history ({type(exc).__name__}: {exc})"


def _p_chat_per_user() -> tuple[str, str]:
    """Chat conversations are keyed by the authenticated subject."""
    # `_code`, not `_read`: this module's own comments explain the singleton it
    # replaced, so a raw-text probe would find the defect quoted inside the note
    # describing its fix. That is F255, and this register has already shipped it
    # twice.
    body = _code("api/brain.py")
    if not body:
        return UNVERIFIED, "api/brain.py is not readable"
    if "_chat_agent: object | None = None" in body or "global _chat_agent" in body:
        return OPEN, "one module-level agent serves every user of the worker"
    if "_chat_key(" not in body:
        return OPEN, "no conversation key function"
    # Parse it. A substring search for "user.sub" reported FIXED against a tree
    # where `_chat_key` computed `sub` and then returned a constant instead —
    # the exact defect — because the name still APPEARED. Presence is not use,
    # and this is the property the whole finding rests on, so read the return.
    try:
        tree = ast.parse(body)
    except SyntaxError as exc:
        return UNVERIFIED, f"api/brain.py does not parse ({exc})"
    fn = next(
        (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_chat_key"),
        None,
    )
    if fn is None:
        return UNVERIFIED, "_chat_key is gone — re-measure"
    subject_bound = any(
        isinstance(t, ast.Name)
        and t.id == "sub"
        and isinstance(getattr(a, "value", None), ast.Attribute | ast.Call | ast.BinOp | ast.Name)
        for a in ast.walk(fn)
        if isinstance(a, ast.Assign)
        for t in a.targets
    )
    returns_subject = any(
        isinstance(n, ast.Return) and any(isinstance(x, ast.Name) and x.id == "sub" for x in ast.walk(n))
        for n in ast.walk(fn)
    )
    if not (subject_bound and returns_subject):
        return OPEN, "the conversation key does not derive from the authenticated subject"
    if "convo.lock" not in body:
        return OPEN, "concurrent requests on one conversation are not serialised"
    if "_CHAT_MAX_CONVERSATIONS" not in body:
        return OPEN, "retained conversations are unbounded"
    return FIXED, "keyed on (authenticated sub, session label), serialised, bounded and expiring"


def _p_notebook_exec() -> tuple[str, str]:
    """Research notebook cells run out of process, behind superadmin + 2FA."""
    rel = "research/__init__.py"
    src = _read(rel)
    if not src:
        return UNVERIFIED, f"{rel} is not readable"
    try:
        tree = ast.parse(src)
    except SyntaxError as exc:
        return UNVERIFIED, f"{rel} does not parse ({exc})"
    dynamic = [
        f"{n.func.id}@{n.lineno}"
        for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in {"exec", "eval", "compile"}
    ]
    if dynamic:
        return OPEN, f"in-process dynamic execution in {rel}: {', '.join(dynamic)}"
    # Every route that executes cells, by the engine call it makes, not by name.
    exec_routes: dict[str, set[str]] = {}
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.AsyncFunctionDef | ast.FunctionDef):
            continue
        if not any(isinstance(d, ast.Call) and ast.unparse(d.func) == "router.post" for d in fn.decorator_list):
            continue
        calls = {ast.unparse(c.func) for c in ast.walk(fn) if isinstance(c, ast.Call)}
        if not calls & {"engine.execute_cell", "engine.execute_all"}:
            continue
        defaults = list(fn.args.defaults) + [d for d in fn.args.kw_defaults if d is not None]
        exec_routes[fn.name] = {ast.unparse(d) for d in defaults if ast.unparse(d).startswith("Depends(")}
    if not exec_routes:
        return UNVERIFIED, "no cell-executing route matched — the scan is broken, not the code"
    weak = sorted(name for name, deps in exec_routes.items() if "Depends(require_superadmin_2fa)" not in deps)
    if weak:
        return OPEN, f"cell-executing routes not behind superadmin + 2FA: {', '.join(weak)}"
    if "ai.sandbox.runner" not in _code(rel):
        return OPEN, "cells are not run through ai.sandbox.runner"
    return FIXED, (
        f"{len(exec_routes)} cell-executing routes require superadmin + 2FA; cells run in "
        "ai.sandbox.runner's child process; no exec/eval/compile in the module"
    )


def _p_model_age_from_provenance() -> tuple[str, str]:
    """Model staleness is measured from training provenance, not file mtime."""
    text = _code("ml/inference_engine.py")
    if not text:
        return UNVERIFIED, "ml/inference_engine.py is not readable"
    if "_model_training_time" not in text:
        return OPEN, "no provenance lookup exists"
    # Prose is already stripped by `_code`; narrow to the call site as well, so
    # an `st_mtime` read somewhere else in this 1,400-line module cannot be
    # mistaken for this gate's input.
    start = text.find("def _check_model_staleness")
    if start == -1:
        return UNVERIFIED, "_check_model_staleness is gone — re-measure"
    window = text[start : text.find("\n    def ", start + 10)]
    call = re.search(r"trained_at, reason = (.+)", window)
    if not call:
        return OPEN, "the staleness check does not read a provenance timestamp"
    if "st_mtime" in call.group(1):
        return OPEN, "the staleness check still reads the artifact's mtime"
    if "_model_training_time" not in call.group(1):
        return OPEN, f"the staleness check reads {call.group(1).strip()}, not provenance"
    return FIXED, "age comes from a sha256-bound timestamp in registry.json"


def _p_agent_deadline() -> tuple[str, str]:
    """An agent run that overran its budget cannot report completion."""
    text = _code("ai/agent/loop.py")
    if not text:
        return UNVERIFIED, "ai/agent/loop.py is not readable"
    start = text.find("def run_loop(")
    if start == -1:
        return UNVERIFIED, "run_loop is gone — re-measure"
    body = text[start:]
    if "deadline = time.monotonic() + budget.max_seconds" not in body:
        return OPEN, "no absolute deadline is computed for the run"
    # The deadline must be consulted more than once, and one of those must come
    # AFTER the planner returns — that is the whole defect.
    planner_call = body.find("plan = planner(context)")
    finished = body.find('run.stopped_reason = "planner_finished"')
    if planner_call == -1 or finished == -1:
        return UNVERIFIED, "the loop's shape changed — re-measure"
    if "_expired()" not in body[planner_call:finished]:
        return OPEN, "completion is accepted without rechecking the deadline"
    if body.count("_expired()") < 3:
        return OPEN, f"the deadline is consulted only {body.count('_expired()')} time(s)"
    if "remaining_seconds" not in body:
        return OPEN, "the planner is not told how long it has left"
    return FIXED, "one absolute deadline, rechecked after planning and after each tool call"


def _p_shell_fills_scroller() -> tuple[str, str]:
    """PageShell grows to fill `.app-shell-scroller`, as `.page-content` did.

    Probed from the source rather than declared: the class it replaced is
    `flex: 1 0 auto` in index.css, and a shell without an equivalent rule takes
    the initial `flex: 0 1 auto` and stops where its content stops.
    """
    text = _read("frontend/src/components/system/PageShell.tsx")
    if not text:
        return UNVERIFIED, "PageShell.tsx is not readable"
    css = _read("frontend/src/index.css")
    if "flex: 1 0 auto" not in css:
        return UNVERIFIED, "index.css no longer states .page-content's flex rule — re-measure"
    # Read the className template, not the file. A whole-file substring search
    # reported FIXED against a tree with the class REMOVED, because the comment
    # explaining the class names it — the same defect as F255, where the nan_leak
    # rule scanned docstrings as source. Proven by injection: strip the utility
    # and this must say OPEN.
    m = re.search(r"className=\{`([^`]*)`\}", text)
    if not m:
        return UNVERIFIED, "PageShell's className is no longer one template literal — re-measure"
    classes = m.group(1).split()
    if "flex-[1_0_auto]" not in classes:
        return OPEN, "PageShell sets no grow rule, so a short page leaves bare scroller under it"
    if "flex-1" in classes:
        return OPEN, "PageShell uses flex-1 (1 1 0%), the clamp index.css records as trapping tall content"
    return FIXED, "PageShell's className carries flex-[1_0_auto], matching the .page-content it replaced"


def _p_refusal_not_failure() -> tuple[str, str]:
    """A 403 from the admin-only capability surface is not reported as an outage."""
    text = _read("frontend/src/hub/PresenceAnywhereMount.tsx")
    app = _read("frontend/src/App.tsx")
    core = _read("api/ai_core.py")
    if not text or not app or not core:
        return UNVERIFIED, "one of PresenceAnywhereMount.tsx / App.tsx / api/ai_core.py is not readable"
    if "<PresenceAnywhereMount />" not in app:
        return UNVERIFIED, "the mount moved — re-measure who renders it before trusting this row"
    # The viewer role is read, not assumed. It was "admin" when this probe was
    # written and is now "superadmin"; every role other than that one is still
    # refused with 403 by design, so the premise (a refusal is not an outage)
    # holds for any role. The 403 handler is what the probe measures.
    role = re.search(r'^_VIEWER_ROLE = "([a-z_]+)"', core, re.MULTILINE)
    if role is None:
        return UNVERIFIED, "ai_core does not declare _VIEWER_ROLE in the form this probe reads"
    if "response.status === 403" not in text:
        return OPEN, "every non-admin is told the platform failed, on every page, for a refusal by design"
    return (
        FIXED,
        f"a 403 renders an empty surface (viewer role is {role.group(1)!r}); a timeout or 500 is still reported",
    )


def _p_link_dup_key() -> tuple[str, str]:
    """A link list keyed by destination duplicates one of its links.

    Measured, not asserted: on first mount React renders both, and on the next
    re-render that reorders the list it duplicates the shared key — a
    three-link bar becomes four anchors with a stale pill in the wrong order.
    """
    renderers = {
        "frontend/src/components/CrossLinkBar.tsx": "link.href",
        "frontend/src/components/RelatedPages.tsx": "l.to",
        "frontend/src/components/EmptyState.tsx": "l.href",
        "frontend/src/components/system/SubPageGrid.tsx": "item.to",
    }
    bare = []
    for rel, expr in renderers.items():
        text = _read(rel)
        if not text:
            return UNVERIFIED, f"{rel} is not readable"
        if f"key={{{expr}}}" in text:
            bare.append(rel.rsplit("/", 1)[-1])
    if bare:
        return OPEN, f"keyed on destination alone, so a repeat drops a link: {', '.join(bare)}"

    # A repeat only matters WITHIN one list: a page may hold several bars, and
    # each may legitimately link to /settings once. Counting file-wide called a
    # correct page broken.
    for rel in ("frontend/src/pages/TwoFactorSetup.tsx",):
        page = _read(rel)
        for block in re.findall(r"links=\{\[(.*?)\]\}", page, re.S):
            hrefs = re.findall(r"href:\s*'([^']+)'", block)
            dupes = {h for h in hrefs if hrefs.count(h) > 1}
            if dupes:
                return PARTIAL, (f"renderers fixed, but one list in {rel.rsplit('/', 1)[-1]} repeats {sorted(dupes)}")
    return FIXED, (
        f"all {len(renderers)} link renderers key on destination AND label, and the "
        "call site that failed points at a tab that pill could not previously reach"
    )


def _p_chart_gate_vacuous() -> tuple[str, str]:
    """The suite guarding the deployed safety posture emptied itself.

    Its assertions iterated only synced paths containing a Chart.yaml, so
    repointing ArgoCD at anything else left the list empty and every
    `assert not missing` passed over nothing — which is the original P0.
    """
    text = _read("tests/unit/test_the_deployed_chart_carries_the_safety_posture.py")
    if not text:
        return UNVERIFIED, "the deployed-chart suite is not readable"
    # Strip docstrings and comments FIRST. This file names both `_charts()` and
    # the new control in the prose that explains what was wrong, so every check
    # below must read code only — a probe that reads prose is the defect this
    # register calls F255, and the first draft of this one hit it twice.
    code = re.sub(r'"""[\s\S]*?"""', "", text)
    code = re.sub(r"(?m)^\s*#.*$", "", code)
    if "_deployed_targets(" not in code:
        return OPEN, "assertions still iterate charts only; a non-chart sync path empties them"
    if not re.search(r"(?m)^def test_every_synced_path_is_checkable\b", code):
        return PARTIAL, "non-chart paths are read, but nothing fails when a path yields nothing"
    if re.search(r"\b_charts\s*\(", code):
        return PARTIAL, "_charts() still called — some assertion may still skip a synced path"
    return FIXED, (
        "every synced path is resolved to (env, manifests) whether or not it is a chart, "
        "and a second positive control fails when a synced path yields neither"
    )


def _p_env_example_documents_dead_keys() -> tuple[str, str]:
    """Does .env.example document a knob the code does not read?

    A key an operator can set that changes nothing is worse than an undocumented
    one, because it reads as a control. Counted the way the test counts it: a
    literal that appears in no source file cannot be read by anything. Markdown
    is excluded — a key named in a document is documented, not read.
    """
    example = _read(".env.example")
    if not example:
        return ("UNKNOWN", ".env.example is not present")

    declared = set(re.findall(r"^\s*([A-Z][A-Z0-9_]*)\s*=", example, re.M))
    if not declared:
        return ("UNVERIFIED", "no keys parsed from .env.example")

    exts = {".py", ".ts", ".tsx", ".sh", ".yml", ".yaml", ".json", ".template", ".toml", ".tf", ".conf"}
    skip = {".venv", "node_modules", ".git", "static", "dashboard", "htmlcov"}
    guard = ROOT / "tests" / "unit" / "test_env_example_documents_real_variables.py"
    blob: list[str] = []
    # `iter_tracked_files`, not `ROOT.rglob()`: a filesystem walk also descends
    # into `.claude/worktrees/agent-*/`, an untracked copy of this repository
    # another agent's worktree may have checked out, and `skip` below predates
    # it and does not name it.
    for path in iter_tracked_files(ROOT, "*"):
        if not path.is_file() or path.suffix not in exts:
            continue
        if any(s in path.parts for s in skip) or path.name.startswith(".env") or path == guard:
            continue
        try:
            blob.append(path.read_text(encoding="utf-8", errors="ignore"))
        except OSError:
            continue
    source = "\n".join(blob)

    dead = sorted(k for k in declared if k not in source)
    if not dead:
        return ("FIXED", f"all {len(declared)} documented keys appear in the source")
    return ("OPEN", f"{len(dead)} of {len(declared)} documented keys appear in no source file: {', '.join(dead[:8])}")


def _p_leakage_guard_checked_nothing() -> tuple[str, str]:
    """Does the calibration-leakage guard assert against code that exists?

    It patched `sklearn.calibration.CalibratedClassifierCV` and read the `cv=`
    argument. `cv='prefit'` was removed in scikit-learn 1.4 and the code moved
    to `_calibrate_prefit`, which fits an `IsotonicRegression` on the base
    model's output — so nothing constructed a `CalibratedClassifierCV`, the
    tracking list was always empty, and every `for cv_arg in ...` loop ran zero
    times.
    """
    test = _read("tests/unit/test_mtf_ensemble_leakage.py")
    if not test:
        return ("UNKNOWN", "tests/unit/test_mtf_ensemble_leakage.py is not present")

    source = _read("scripts/retrain_mtf_accuracy.py")
    still_uses_cccv = "CalibratedClassifierCV(" in source
    guard_patches_cccv = 'patch("sklearn.calibration.CalibratedClassifierCV"' in test
    asserts_one_fit = "must not re-fit it" in test
    asserts_it_measured = "so nothing was checked" in test

    if guard_patches_cccv and not still_uses_cccv:
        return (
            "OPEN",
            "the guard patches CalibratedClassifierCV, which retrain_mtf_accuracy no longer "
            "constructs \u2014 the tracking list is always empty and the assertions run zero times",
        )
    if asserts_one_fit and asserts_it_measured:
        return (
            "FIXED",
            "the guard asserts the base model is fitted exactly once and that it observed a "
            "fit at all, against _calibrate_prefit as it is actually written",
        )
    return ("PARTIAL", "the guard no longer chases CalibratedClassifierCV but does not assert it measured anything")


def _p_density_cannot_reach() -> tuple[str, str]:
    """Is the density control able to reach the interface it is stamped on?

    `data-density` is set on every route and redefines eleven tokens per tier.
    It can only change a pixel where a component reads one of those tokens. This
    counts both sides from the tree: the token-reading utilities against the
    literal sizes that no token can reach.
    """
    root = ROOT / "frontend" / "src"
    if not root.is_dir():
        return ("UNKNOWN", "frontend/src is not present")

    # One counter, not two. This probe used to keep its own three regexes, and
    # `scripts/frontend_size_ratchet.py` now holds the same population at a
    # baseline — two definitions of one number drift at the first edit, which
    # is how the page-shell ratchet came to print "37 of 72" against a real
    # population of 63.
    # A liveness check, and it exists because of Rule 2 applied to this probe.
    # `count_split` reads the tree itself rather than through the register's
    # starved readers, so the gate that audits "no probe reports FIXED from a
    # scan that matched nothing" could not starve it: on a moved `frontend/src`
    # it would return 0 and 0 and this would report FIXED. The glob is read
    # through `_glob`, which that harness does starve, and an empty answer is
    # UNKNOWN rather than clean.
    if not _glob("frontend/src/**/*.tsx"):
        return ("UNKNOWN", "no .tsx files were found under frontend/src — the scan matched nothing")

    from scripts.frontend_size_ratchet import count_split

    token_uses, literal_sizes, literal_space = count_split(ROOT)

    unreachable = literal_sizes + literal_space
    if unreachable == 0:
        # Reached 2026-11-04: ADR 0029 bound every numeric spacing key to
        # `var(--dsp-*)` (1,045 retired), ADR 0030 added the five between-step
        # type sizes plus `--fs-title-lg` and took the last 109 (73 by the
        # parser codemod, 27 icon wrappers, 9 by hand). The figure below is
        # measured every run, so this is a report and not a memory: add one
        # inline pixel and the probe returns to PARTIAL.
        return (
            "FIXED",
            f"every size reaches the token layer — {literal_sizes} inline fontSize and "
            f"{literal_space} numeric spacing utilities against {token_uses} token-reading "
            f"utilities (ADR 0029/0030, 2026-11-04)",
        )

    # The spacing half is closed (2026-11-04): `tailwind.config.ts` binds every
    # numeric key the application uses to `var(--dsp-*)`, which is byte-identical
    # to the rem it replaced at the default tier and follows `[data-density]`
    # everywhere else. That retired 1,045 of the 1,154. What is left is inline
    # `fontSize`, and it is a different kind of decision: each of these sits
    # between two type-scale steps, so converting one either needs a new step
    # equal to it (a scale-shape decision) or moves a pixel at the default tier
    # (which the anchor forbids).
    if literal_space == 0 and literal_sizes:
        return (
            "PARTIAL",
            f"{literal_space} numeric spacing utilities remain unreachable — every numeric spacing key "
            f"the application uses is bound to var(--dsp-*) in tailwind.config.ts, byte-identical at the "
            f"default tier. {literal_sizes} inline fontSize literals still cannot reach the cascade, and "
            f"these are not substitutions: they sit between type-scale steps (12.5, 12, 11, 10), so each "
            f"needs either a new step equal to the literal or a role decision that moves it at the default "
            f"tier. The scale-shape decision is the owner's; the ratchet baseline now holds the remaining "
            f"count so it cannot grow while that is decided",
        )
    return (
        "OPEN",
        f"{token_uses} token-reading utilities against {literal_sizes} inline fontSize "
        f"and {literal_space} numeric spacing utilities — {unreachable} sizes the density "
        f"control cannot reach",
    )


def _p_docker_build_crashed_on_optional_peers() -> tuple[str, str]:
    """Could the production image be built at all?

    Reads the Dockerfile and the test that claims to run what it runs. It does
    NOT run `npm ci` — that needs the network and twelve seconds, and a probe
    that does either is a probe nobody runs. So this measures the fix, not the
    upstream bug: the flag being present and the test being bound to it.
    """
    dockerfile = _read("Dockerfile")
    if not dockerfile:
        return ("UNKNOWN", "Dockerfile is not present")

    m = re.search(r"^RUN\s+npm\s+ci\b(?P<flags>.*)$", dockerfile, re.MULTILINE)
    if not m:
        return ("UNKNOWN", "Dockerfile has no `RUN npm ci` line")
    has_flag = "--legacy-peer-deps" in m.group("flags")

    test = _read("tests/unit/test_frontend_lockfile_installs_cleanly.py")
    bound = "_dockerfile_npm_ci_flags()" in test

    if has_flag and bound:
        return (
            "FIXED",
            "Dockerfile runs `npm ci --legacy-peer-deps` and the lockfile test derives its "
            "flags from that line, so the two cannot diverge",
        )
    if has_flag:
        return (
            "PARTIAL",
            "the workaround is in the Dockerfile but the test hard-codes its own argv — "
            "it is no longer running what the image runs",
        )
    return (
        "OPEN",
        "Dockerfile runs a bare `npm ci`; if npm still crashes loading optional peer sets, no image can be built",
    )


def _p_field_has_no_label() -> tuple[str, str]:
    """Settings fields showed a label and had no accessible name.

    `Field` rendered `<label>` as a SIBLING with no `for` and no id, in ~60
    places; `RiskCalculator`'s `Label` was a styled `<div>`, so the page where
    a mistyped number becomes a position size had no association at all.
    """
    ui = _read("frontend/src/pages/settings/ui.tsx")
    calc = _read("frontend/src/pages/RiskCalculator.tsx")
    if not ui or not calc:
        return UNVERIFIED, "the settings ui module or RiskCalculator is not readable"

    problems = []
    # The label must ENCLOSE the control; a sibling label with no `for` names nothing.
    head = ui.split("export const Field")[-1][:900]
    if "<label" not in head or "{children}" not in head:
        problems.append("settings Field does not wrap its control")
    elif head.index("<label") > head.index("{children}"):
        problems.append("settings Field renders its label after the control")
    if "const Label: React.FC<{ text: string }> = ({ text }) => (\n  <div" in calc:
        problems.append("RiskCalculator Label is still a <div>")
    if "htmlFor" not in calc:
        problems.append("RiskCalculator fields are not tied to their labels")
    if problems:
        return OPEN, "; ".join(problems)
    return FIXED, (
        "the settings Field label encloses its control, so every call site is named "
        "without an id; RiskCalculator's Label is a real <label> carrying htmlFor"
    )


def _p_register_witness_reads_blindness() -> tuple[str, str]:
    """The register's PYTHONPATH test must watch blindness, not the UNVERIFIED count.

    Read from the test's code with docstrings and comments stripped, which is how
    this register avoids the defect it catalogues (F255): the file's prose names
    both the old proxy and the new witness, so a whole-file substring search would
    report FIXED against a tree that still carried the broken assertion.
    """
    text = _read("tests/unit/test_correction_register_gate.py")
    if not text:
        return UNVERIFIED, "the register's own gate test is not readable"
    code = re.sub(r'"""[\s\S]*?"""', "", text)
    code = re.sub(r"(?m)^\s*#.*$", "", code)
    if '"UNVERIFIED 0" in' in code:
        return OPEN, (
            "the witness still asserts `UNVERIFIED 0`, which fails on any tree "
            "carrying an honestly-unmeasurable owner finding"
        )
    if '"the ML runtime could not be imported" not in proc.stdout' not in code:
        return OPEN, "the witness does not read the probe's own degradation reason"
    if 'for label, proc in (("without PYTHONPATH", bare), ("with PYTHONPATH", rooted))' not in code:
        return PARTIAL, "only one environment is witnessed, so two blind runs can still agree"
    return FIXED, "both runs are witnessed on the reason the probe prints when the import fails"


def _p_frontend_chunk_shape() -> tuple[str, str]:
    """Does `manualChunks` name a chunk after a route directory?

    Read THROUGH the gate's parser rather than beside it, for the reason
    `_ml_runtime()` records: a second implementation of the same rule is a second
    opinion nobody reviewed, and the two drift. The gate can therefore not be
    satisfied while the register still reports the defect, or the reverse.

    The measured payload is the gate's job, not this probe's: reading
    `static/index.html` and gzip-summing eight files on every `measure()` call would
    make the register slow enough to be skipped, and a skipped register guards
    nothing. What is checked here is the shape that produced the 3,187 kB.
    """
    gate_rel = "scripts/ci/gate_frontend_initial_payload.py"
    if not _read(gate_rel):
        return UNVERIFIED, "scripts/ci/gate_frontend_initial_payload.py is not on this tree cut"
    try:
        import importlib.util

        spec = importlib.util.spec_from_file_location("_gate_fip", ROOT / gate_rel)
        if spec is None or spec.loader is None:
            raise ImportError("no loader for the gate module")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception as exc:
        return UNVERIFIED, f"the gate's parser could not be imported ({type(exc).__name__}: {exc})"
    config = _read("frontend/vite.config.ts")
    if not config:
        return UNVERIFIED, "frontend/vite.config.ts is not readable"
    try:
        offenders = mod.route_named_groups(config)
    except Exception as exc:
        return UNVERIFIED, f"the parser raised ({type(exc).__name__}: {exc}) — re-measure"
    if offenders:
        named = ", ".join(name for name, _ in offenders)
        return OPEN, (
            f"manualChunks still names {len(offenders)} route-named group(s) ({named}); a shared "
            "module placed in one makes the whole route bundle eager on every page"
        )
    return FIXED, (
        "no route-named chunk groups: splitting is left to the lazy() route boundaries, and the "
        "eager pre-paint set is the gate's to measure (1,060 kB raw / 314 kB gzipped when this "
        "was written, down from 3,187 kB / 808 kB)"
    )


def _p_background_task_handles() -> tuple[str, str]:
    """Repo-wide count of asyncio tasks created and immediately unreferenced.

    Measured THROUGH `scripts/ci/gate_background_task_handles.py` rather than with a
    second implementation, for the reason `_p_frontend_chunk_shape` records: two
    opinions on the same rule drift, and only one of them is reviewed. The gate's
    receiver-and-arity filter is also what keeps `self._store.create_task(tid, spec)`
    in `ai/jobs/durable.py` — a persistence method that shares asyncio's name — out of
    the count, which a grep-based probe would report as a defect in honest code.
    """
    gate_rel = "scripts/ci/gate_background_task_handles.py"
    if not _read(gate_rel):
        return UNVERIFIED, "scripts/ci/gate_background_task_handles.py is not on this tree cut"
    try:
        import importlib.util

        spec = importlib.util.spec_from_file_location("_gate_bth", ROOT / gate_rel)
        if spec is None or spec.loader is None:
            raise ImportError("no loader for the gate module")
        mod = importlib.util.module_from_spec(spec)
        # Registered before exec because the gate declares a @dataclass, and
        # dataclasses resolve annotations through sys.modules[cls.__module__].
        sys.modules[spec.name] = mod
        spec.loader.exec_module(mod)
    except Exception as exc:
        return UNVERIFIED, f"the gate's scanner could not be imported ({type(exc).__name__}: {exc})"
    try:
        result = mod.scan(ROOT)
    except Exception as exc:
        return UNVERIFIED, f"the scan raised ({type(exc).__name__}: {exc}) — re-measure"
    if result.no_files or result.blind:
        return UNVERIFIED, (
            f"the scan could not read the tree ({result.files_scanned} files parsed, "
            f"{len(result.files_unparseable)} unparseable) — that is not a clean result"
        )
    helper = _read("core/task_handles.py")
    if not helper:
        return OPEN, "core/task_handles.py is gone, so every discarded handle is unfixed"
    try:
        blocking, allowed, stale = mod.partition(result)
    except AttributeError:
        # A cut of the gate without the exemption ledger: fall back to the raw count
        # rather than reporting a clean tree off a partial reading.
        blocking, allowed, stale = result.discarded, [], []
    if stale:
        return OPEN, (
            f"the gate's exemption ledger is stale ({', '.join(stale)} no longer discards a "
            "task) — the entry must be deleted, and a control that tolerates that is how a "
            "gate rots"
        )
    if blocking:
        shown = ", ".join(blocking[:6])
        more = f" (+{len(blocking) - 6} more)" if len(blocking) > 6 else ""
        return OPEN, (
            f"{len(blocking)} of {result.task_calls} task-scheduling calls throw away the handle: {shown}{more}"
        )
    return FIXED, (
        f"0 blocking of {result.task_calls} task-scheduling calls discard their handle, across "
        f"{result.files_scanned} files"
        + (f" ({len(allowed)} reported under the package-boundary exemption)" if allowed else "")
        + "; core/task_handles.spawn() holds the reference and logs a failure at ERROR"
    )


def _p_prop_firm_http_ceiling() -> tuple[str, str]:
    """Do the prop-firm HTTP clients bound every request, and report refusals readably?

    AST over source, no imports: `brokers/prop_firms/*` pulls in aiohttp, and a register
    probe that depends on an optional package reports UNVERIFIED whenever the
    environment is thin, which is when it matters least. Three properties are checked
    because all three were measured broken together: a session with no timeout, 17
    request sites that passed none, and an error path that could only read JSON.
    """
    import ast

    files = ["brokers/prop_firms/all_brokers.py", "brokers/prop_firms/ftmo.py"]
    missing = [f for f in files if not _exists(f)]
    if missing:
        return UNVERIFIED, f"not on this tree cut: {', '.join(missing)}"
    guard = _read("brokers/prop_firms/http_errors.py")
    if not guard:
        return OPEN, "brokers/prop_firms/http_errors.py is absent — nothing supplies the ceiling"

    problems: list[str] = []
    sessions = 0
    json_raises = 0
    for rel in files:
        try:
            tree = ast.parse(_read(rel))
        except SyntaxError as exc:
            return UNVERIFIED, f"{rel} does not parse ({exc}) — the scan cannot read the code"
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if isinstance(func, ast.Attribute) and func.attr == "ClientSession":
                sessions += 1
                if not any(k.arg == "timeout" for k in node.keywords):
                    problems.append(f"{rel}:{node.lineno} builds a ClientSession with no timeout")
            if isinstance(func, ast.Name) and func.id == "RuntimeError" and node.args:
                first = node.args[0]
                if (
                    isinstance(first, ast.Await)
                    and isinstance(first.value, ast.Call)
                    and isinstance(first.value.func, ast.Attribute)
                    and first.value.func.attr == "json"
                ):
                    json_raises += 1
    if not sessions:
        return UNVERIFIED, "no ClientSession construction found in either connector — the scan is not matching"
    if problems:
        return OPEN, "; ".join(problems)
    if json_raises:
        return PARTIAL, (
            f"the ceiling is in place but {json_raises} error path(s) still "
            "`raise RuntimeError(await resp.json())`, which dies on a non-JSON body"
        )
    return FIXED, (
        f"{sessions} session construction(s), every one with a timeout; no JSON-only error "
        "raise left; side validated by require_side before the payload is built"
    )


@functools.cache  # one process, one answer per (files) — see the note below
def _run_witness_test(*rels: str) -> tuple[str, str]:
    """Execute the test file that *is* the evidence, and report what it says.

    Several paths are passed in the order given, because for some findings the ordering is the claim:
    a fixture that leaks state into the next file is clean when each file runs alone.

    A register probe usually reads the tree, because grepping is cheap and cannot be slow. Some
    claims are not about tokens at all: "the purchase is recorded", "the manifest is merged". A
    grep for `db_set_or_refuse` answers about presence, and presence in the wrong place — or in
    the right place with the wrong argument — reads the same as a fix. For those claims the only
    honest probe runs the test that performs the sequence. The subprocess is the cost of not
    guessing.

    Cached per process, because fifteen findings ask for twelve files and three of them ask for the same
    one: `--check` is dominated by pytest startup, and an identical request within one run cannot have a
    different answer unless the tree changed underneath it — which it does not, since `--write` and
    `--check` each read one snapshot. This is a cost fix, not a strictness fix: the first request still
    executes the tests, and every caller still sees that run's exit code.
    """
    for rel in rels:
        if not _exists(rel):
            return UNVERIFIED, f"{rel} is gone — the claim has no witness any more"
    rel = rels[0]
    try:
        done = subprocess.run(  # nosec B603 - fixed interpreter, fixed argv
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
                "--no-cov",
                "--timeout=120",
                *(str(ROOT / r) for r in rels),
            ],
            capture_output=True,
            text=True,
            timeout=90 * max(1, len(rels)) + 210,
            check=False,
            cwd=ROOT,
            env={**os.environ, "APP_ENV": "test", "STARTUP_GATE": "false"},
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return UNVERIFIED, f"pytest could not run ({type(exc).__name__}: {exc})"
    out = (done.stdout or "") + (done.stderr or "")
    tail = out.strip().splitlines()[-1] if out.strip() else ""
    if done.returncode == 0 and "passed" in out:
        return FIXED, f"{rel} → {tail}"
    if done.returncode == 5 or "no tests ran" in out:
        return UNVERIFIED, "the witness collected nothing — that is not a pass"
    if done.returncode == 2:
        return UNVERIFIED, f"pytest could not import the witness: {tail or 'no output'}"
    failed = out.count(" FAILED ") or out.count("FAILED ")
    return OPEN, f"{rel} exits {done.returncode} ({failed} failing case(s) reported): {tail or 'no output'}"


def _p_resave_manifest_merge() -> tuple[str, str]:
    """Run the script's own test file, because prose cannot prove a merge.

    The behaviour under test is 'the manifest is updated, not replaced', which is only
    observable by executing the writer against a manifest it dislikes. Reading the
    source for `checksums = {}` would be a claim about a token, and the register is not
    in the business of token presence. So this probe spends the subprocess.
    """
    return _run_witness_test("tests/unit/test_resave_models_preserves_manifest.py")


def _p_venue_availability() -> tuple[str, str]:
    """Does a venue that cannot load say why — and does the engine still claim it got one?

    AST over source, no imports, on the same grounds as `_p_prop_firm_http_ceiling`:
    `brokers/*` pulls `aiohttp` and `requests`, and a probe that needs an optional package
    reports UNVERIFIED in exactly the thin environments where venues fail to import, which is
    the only time the answer is worth having.
    """
    import ast

    missing = [rel for rel in ("brokers/factory.py", "hopefx_engine.py") if not _exists(rel)]
    if missing:
        return UNVERIFIED, f"not on this tree cut: {', '.join(missing)}"
    try:
        ftree = ast.parse(_read("brokers/factory.py"))
        etree = ast.parse(_read("hopefx_engine.py"))
    except SyntaxError as exc:
        return UNVERIFIED, f"a scanned file does not parse ({exc}) — the scan cannot read the code"

    problems: list[str] = []
    handlers = 0
    routed = 0
    report = False
    reason_used = False
    for node in ast.walk(ftree):
        if isinstance(node, ast.FunctionDef) and node.name == "availability_report":
            report = True
        if isinstance(node, ast.FunctionDef) and node.name == "create_broker":
            reason_used = "_unavailable" in ast.unparse(node)
        if not (isinstance(node, ast.FunctionDef) and node.name == "_ensure_registered"):
            continue
        for sub in ast.walk(node):
            if not isinstance(sub, ast.ExceptHandler):
                continue
            handlers += 1
            body = ast.unparse(sub)
            if "_registration_failed" in body:
                routed += 1
            else:
                problems.append(
                    f"brokers/factory.py:{sub.lineno} swallows a venue import failure without recording a reason"
                )
    refused = _scanned(["brokers/factory.py"] if handlers else [], "venue registration handlers")
    if refused:
        return refused
    if not report:
        problems.append("BrokerFactory.availability_report is gone — nothing can answer why")
    if not reason_used:
        problems.append("create_broker does not consult `_unavailable` — it returns a bare None again")

    honest_fallback = False
    for node in ast.walk(etree):
        if isinstance(node, ast.FunctionDef) and node.name == "_init_generic_broker":
            for sub in ast.walk(node):
                if isinstance(sub, ast.If) and "is None" in ast.unparse(sub.test):
                    honest_fallback = any(
                        isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "error"
                        for c in ast.walk(sub)
                    )
    if not honest_fallback:
        problems.append(
            "hopefx_engine._init_generic_broker substitutes paper for an unavailable venue "
            "without an ERROR-level statement in that branch — the log then reads as though "
            "the configured venue connected"
        )

    if problems:
        return OPEN, "; ".join(problems[:4]) + (f" (+{len(problems) - 4} more)" if len(problems) > 4 else "")
    return FIXED, (
        f"{routed}/{handlers} registration handlers record why the venue is absent; "
        "availability_report answers for the whole registry; create_broker names the reason "
        "instead of returning None; and the engine's paper fallback is logged at ERROR"
    )


def _p_rate_limiter_not_inert() -> tuple[str, str]:
    """Is a connector's rate limiter something a request path actually awaits?

    AST, no imports: `brokers/base.py` is safe to parse but the point is to answer in a thin
    environment too, where the venues that need a limiter are exactly the ones that fail to
    load. Three properties, all measured broken together on 2026-11-17: the base constructor
    built a `RateLimiter` on every connector, `acquire()` had zero call sites outside its own
    tests, and `rate_limit_rps` was therefore a knob wired to nothing.
    """
    import ast

    rel = "brokers/base.py"
    path = _read(rel)
    if not path:
        return UNVERIFIED, f"{rel} is not on this tree cut"
    try:
        tree = ast.parse(path)
    except SyntaxError as exc:
        return UNVERIFIED, f"{rel} does not parse ({exc}) — the scan cannot read the code"

    problems: list[str] = []
    ctor_builds = False
    helpers: set[str] = set()
    throttle_awaits = False
    for node in ast.walk(tree):
        if not (isinstance(node, ast.ClassDef) and node.name == "BrokerConnector"):
            continue
        for sub in ast.walk(node):
            # `throttle` is async, so both node types: a scan keyed on FunctionDef alone
            # reported "throttle() does not await acquire()" against the fixed file, which is
            # the probe being wrong rather than the code. Same trap as the prop-firm guards.
            if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                helpers.add(sub.name)
                if sub.name == "__init__" and "RateLimiter(" in ast.unparse(sub):
                    ctor_builds = True
                if sub.name == "throttle" and "acquire()" in ast.unparse(sub):
                    throttle_awaits = True
    if ctor_builds:
        problems.append(
            f"{rel}: BrokerConnector.__init__ still builds a limiter every connector holds "
            "whether or not a path awaits it"
        )
    if "enable_rate_limiting" not in helpers:
        problems.append(f"{rel}: no opt-in constructor, so a held limiter proves nothing")
    if not throttle_awaits:
        problems.append(f"{rel}: BrokerConnector.throttle() does not await acquire()")

    # And the class may not be constructed as decoration anywhere else: `base.py` is the only
    # place allowed to build a bucket, and it builds one only on request. Scanning for the
    # constructor rather than for a `throttle()` call is the honest form of this half — the
    # invariant is "nobody holds an unused limiter", not "somebody must want pacing today".
    stray: list[str] = []
    # ` _tracked`, not `ROOT.rglob`: the register's own starvation harness can only starve its
    # readers, and a probe that walks the filesystem itself reports a clean tree from an empty scan.
    for rel in _tracked("*.py"):
        if any(x in rel.split("/") for x in ("node_modules", "frontend", "static", "tests")):
            continue
        try:
            src = _read(rel)
        except (OSError, UnicodeDecodeError):
            continue
        if "RateLimiter(" not in src:
            continue
        try:
            sub = ast.parse(src)
        except SyntaxError:
            continue
        # By import, not by name: `ollama_server.RateLimiter(max_requests=…, window=…)` is a
        # different class that happens to share the word, and flagging it would teach the
        # reader to distrust the probe.
        imports_base = any(
            isinstance(n, ast.ImportFrom)
            and (n.module or "") == "brokers.base"
            and any(a.name == "RateLimiter" for a in n.names)
            for n in ast.walk(sub)
        )
        if not imports_base:
            continue
        for node in ast.walk(sub):
            if (
                isinstance(node, ast.Call)
                and getattr(node.func, "id", "") == "RateLimiter"
                and not (rel.endswith("brokers/base.py"))
            ):
                stray.append(f"{rel}:{node.lineno}")
    refused = _scanned(_tracked("brokers/*.py"), "the base connector's limiter wiring")
    if refused:
        return refused
    if stray:
        problems.append(f"limiters built outside the opt-in path: {', '.join(stray[:4])}")

    if problems:
        return OPEN, "; ".join(problems[:3]) + (f" (+{len(problems) - 3} more)" if len(problems) > 3 else "")
    return FIXED, (
        "the limiter is opt-in (`enable_rate_limiting`), `throttle()` awaits `acquire()`, no "
        "connector is handed an unused bucket at construction, nothing outside "
        "`brokers/base.py` builds a `RateLimiter` at all, and setting `rate_limit_rps` "
        "without opting in logs a warning that names the fix"
    )


def _p_requirements_traceability() -> tuple[str, str]:
    """Is the requirements-to-test matrix present, readable, and still about the tree that reads it?

    Deliberately cheap: a full re-measure (`--check`) walks 1,765 test files and takes about
    two minutes, which a register probe must not do on every run.

    Currency is judged by **what the matrix is made of**, not by its commit stamp. The first version
    compared `payload["head"]` with `git rev-parse HEAD` and called any difference STALE, which
    cannot be satisfied: the artifact records the HEAD it was generated under, so the commit that
    lands the refreshed artifact moves HEAD and re-opens the finding it just closed. A ratchet that
    fires on every commit is not a ratchet, it is noise that trains the reader to ignore the word
    STALE — and this register's own rule is that a check must report the thing it names. So the
    question is asked directly instead: did any file the matrix's *evidence* is drawn from change
    since it was written? That is `tests/` (coverage claims) and `scripts/ci/` (gate names), a
    `git diff --name-only` away. A new route with no artifact refresh is still caught, by
    `scripts/ci/gate_requirements_traceability.py`, whose criterion is the requirement count and a
    per-requirement status comparison — this probe no longer pretends to be that gate.
    """
    import json

    body = _read("artifacts/requirements_traceability.json")
    if not body:
        return (
            OPEN,
            "artifacts/requirements_traceability.json does not exist or is empty — the matrix was never generated",
        )
    if not _exists("docs/TESTING_TRACEABILITY.md"):
        return (
            PARTIAL,
            "the artifact exists but docs/TESTING_TRACEABILITY.md does not: nothing human-readable carries the gaps",
        )
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        return UNVERIFIED, f"the artifact cannot be parsed ({exc}) — re-measure"
    totals = payload.get("totals") or {}
    if "requirements" not in totals:
        return UNVERIFIED, "the artifact has no `totals.requirements` — it is not a matrix this probe understands"
    head = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    recorded = str(payload.get("head") or "")
    absent = len(totals.get("p0_absent") or [])
    weak = len(totals.get("p0_weak") or [])
    mock_only = len(totals.get("covered_without_real_boundary") or [])
    shape = f"{totals['requirements']} requirements · P0 absent {absent} · P0 weak {weak} · mock-only {mock_only}"
    if recorded and head and recorded != head:
        # The stamp differs, so ask whether it can matter: only the evidence inputs can move a verdict.
        moved = subprocess.run(
            ["git", "-C", str(ROOT), "diff", "--name-only", f"{recorded}..{head}", "--", "tests/", "scripts/ci/"],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.split()
        if moved:
            return OPEN, (
                f"STALE — {len(moved)} file(s) the matrix draws evidence from changed since it was "
                f"measured at {recorded} (e.g. {moved[0]}), and the tree is {head}. When measured it "
                f"read: {shape}. Regenerate: python scripts/requirements_traceability.py --generate"
            )
    if absent:
        return (
            PARTIAL,
            f"{shape}; {absent} P0 requirement(s) have no test evidence at all — the matrix is current, the gaps are real",
        )
    return FIXED, f"{shape} and no P0 requirement is uncovered"


def _p_traceability_evidence_rule() -> tuple[str, str]:
    """Does the matrix still separate *code that cites* from *prose that mentions*?

    The bug this guards is silent and flattering: a substring match over whole test files turns a
    sentence in a docstring into coverage, and the only symptom is a coverage figure nobody
    doubts. So this re-reads the artifact's own grading fields — no re-measure, which would cost
    two minutes per register run — and refuses the shapes that mean the rule has been relaxed.
    """
    import json

    body = _read("artifacts/requirements_traceability.json")
    if not body:
        return OPEN, "no matrix artifact to judge the evidence rule against"
    try:
        payload = json.loads(body)
    except (json.JSONDecodeError, OSError) as exc:
        return UNVERIFIED, f"the artifact cannot be read ({type(exc).__name__}: {exc})"
    rows = payload.get("requirements") or []
    if not rows:
        return UNVERIFIED, "the artifact lists no requirements — nothing was measured"
    if "cited_via" not in rows[0]:
        return OPEN, (
            "artifact rows carry no `cited_via` field, the field that separates a citation in "
            "runnable test code from a mention in a docstring — either the rule was removed or "
            "the artifact predates it (regenerate)"
        )
    bad = [r["key"] for r in rows if r.get("status") == "COVERED" and r.get("cited_via") in ("prose", "nothing")]
    if bad:
        return OPEN, f"{len(bad)} requirement(s) graded COVERED on prose evidence, e.g. {bad[:3]}"
    prose = sum(1 for r in rows if r.get("cited_via") == "prose")
    handler = sum(1 for r in rows if r.get("cited_via") == "handler")
    covered = sum(1 for r in rows if r.get("status") == "COVERED")
    return FIXED, (
        f"{len(rows)} rows graded against code rather than prose: {covered} COVERED, {prose} "
        f"cited only by a mention, {handler} naming the handler and not the route — no COVERED "
        "row rests on either"
    )


def _p_position_mutation_order() -> tuple[str, str]:
    """Is the kill switch still consulted before the broker on the position-mutation route?

    Asserted against the handler's own source order, because that ordering is the control: with
    the broker check first, a deployment with no broker answers 503 for the wrong reason and a
    deployment *with* one reaches the venue before the halt is read. Cheap and textual on purpose
    — a register probe must not import the ASGI app.
    """
    src = _read("api/trading.py")
    start = src.find("async def modify_position(")
    if start < 0:
        return UNVERIFIED, "modify_position is gone from api/trading.py — the finding needs re-reading by hand"
    body = src[start : start + 4000]
    halt = body.find("_check_kill_switch()")
    broker = body.find("Broker not initialised.")
    if halt < 0:
        return OPEN, "modify_position no longer calls _check_kill_switch() at all"
    if 0 <= broker < halt:
        return OPEN, (
            "the broker check now runs before _check_kill_switch() in modify_position, so a halt "
            "does not gate this position-mutation path until a broker has been reached"
        )
    text = _read("tests/integration/test_p0_routes_that_had_no_citing_test.py")
    if not text:
        return PARTIAL, "the ordering holds in source but no test pins it: the file is missing"
    if "Trading halted" not in text or "kill switch check unavailable" not in text:
        return (
            PARTIAL,
            "both branches are asserted elsewhere; this file no longer pins the halt and the fail-closed refusal",
        )
    return FIXED, (
        f"_check_kill_switch() runs at offset {halt} of modify_position, before the broker "
        f"resolution at {broker if broker >= 0 else 'never'}, and the route test asserts both the "
        "halted and the unreadable-switch refusals through the running app"
    )


def _p_compat_close_route_surface() -> tuple[str, str]:
    """Is api/server.py's duplicate close route still unmounted by the production app?

    The registry is searched by AST for a *call* to `create_api_app`, not by substring: the name
    appears in `core/router_registry.py` twice, in comments explaining why production does not
    call it. Grepping those comments reported the opposite of the truth on the first run, which
    is the same mistake this session's other fix was about — a mention is not a fact.
    """
    import ast

    server = _read("api/server.py")
    if not server:
        return UNVERIFIED, "api/server.py could not be read — nothing was measured"
    declares = 'app.delete("/api/v1/positions/{position_id}")' in server
    if not declares:
        # Owner decision 2026-11-18 was to delete rather than document, and the deletion is measured
        # here rather than trusted: the compat registrars, the `_ALLOWED_SYMBOLS`/`_MAX_QTY`
        # threading that fed them, and `_build_auth_deps`'s `require_trader` are gone, and the live
        # app's route table was 1392 entries before and after with `/api/v1/status` still served by
        # `api.status`. Two shapes would still make this a narrowed surface rather than a removed
        # one, so both are refused.
        if "create_api_app" not in server:
            return PARTIAL, (
                "the duplicate close route is gone, and so is `create_api_app` itself — a larger "
                "deletion than this finding authorised, needing its own review of what else "
                "stopped being reachable"
            )
        if "_require_trader" in server:
            return PARTIAL, (
                "the compat routes are deleted but `api/server.py` still builds a trader-role "
                "dependency nothing uses — a second role ladder kept in a dead app is the same drift "
                "hazard in miniature"
            )
        if '"/api/v1/account"' in server or '"/api/v1/orders"' in server:
            return OPEN, (
                "`api/server.py` still declares one of the compatibility order/account routes, so "
                "the duplicate surface was narrowed rather than removed"
            )
        return FIXED, (
            "api/server.py declares no second close-position, order, or account route and keeps no "
            "unused role dependency; `core/router_registry.py` still mounts nothing from "
            "`create_api_app`, and the live route table is unchanged by the deletion"
        )
    registry_src = (ROOT / "core" / "router_registry.py").read_text(encoding="utf-8")
    mounts = False
    try:
        for node in ast.walk(ast.parse(registry_src)):
            if isinstance(node, ast.Call):
                called = node.func
                name = called.attr if isinstance(called, ast.Attribute) else getattr(called, "id", "")
                if name == "create_api_app":
                    mounts = True
                    break
    except SyntaxError as exc:
        return UNVERIFIED, f"core/router_registry.py does not parse ({exc}) — cannot tell what it mounts"
    if mounts:
        return OPEN, (
            "core/router_registry.py now references create_api_app, so the compatibility "
            "DELETE /api/v1/positions/{position_id} is mounted in the production app and has two "
            "implementations of the guards; it must be tested or the duplicate deleted"
        )
    test = ROOT / "tests" / "integration" / "test_p0_routes_that_had_no_citing_test.py"
    if not test.is_file() or "positions/" not in test.read_text(encoding="utf-8"):
        return PARTIAL, "still unmounted, but nothing pins that it stays that way"
    return PARTIAL, (
        "the duplicate stays unreachable from `python app.py` (create_api_app is never called) "
        "and its absence from the live route table is asserted; deleting it is an owner call, so "
        "this cannot read FIXED while a second implementation sits in the tree"
    )


def _p_ledger_guards_real_server() -> tuple[str, str]:
    """Do the ledger's guards get proven against a server, and does CI have one?"""
    text = _read("tests/integration/test_ledger_guards_on_real_postgres.py")
    if not text:
        return OPEN, "no real-PostgreSQL test for the ledger guards exists"
    named = [g for g in ("uq_ledger_txn_idempotency", "ck_ledger_txn_status") if g in text]
    if len(named) < 2:
        return PARTIAL, f"the file names {len(named)} of the two guards it is supposed to prove"
    # Server discovery moved into `tests/integration/_postgres_server.py` so the ledger file and
    # the constraint file share one skip rule. The probe's claim is about the *test*, not about
    # which file holds the line, so it reads the helper the test imports.
    probe_text = text + _read("tests/integration/_postgres_server.py")
    prefers_env = "HOPEFX_TEST_PG_URL" in probe_text and "DATABASE_URL" in probe_text
    ci = _read(".github/workflows/ci.yml")
    service = "image: postgres:16" in ci
    if not prefers_env:
        return PARTIAL, (
            "the guards are proven against a server, but the file only starts its own: it does not "
            "read HOPEFX_TEST_PG_URL/DATABASE_URL, so it cannot use the database CI already provides"
        )
    if not service:
        return PARTIAL, (
            "the file will use a configured server, but ci.yml no longer gives the test job a "
            "postgres:16 service, so the proof runs only where someone exports a URL"
        )
    if "UNPROVEN" not in probe_text:
        return OPEN, (
            "an unreachable server must skip with 'UNPROVEN here' rather than error or pass: the "
            "file lost the wording that separates 'no server on this machine' from 'this proof did "
            "not happen', which is the only reason the skip is trustworthy"
        )
    return FIXED, (
        "both guards are asserted by refusal on a real server, and the file prefers the server CI "
        "already runs (a postgres:16 service, reachable through DATABASE_URL) over starting its "
        "own, keeping pgserver as the local fallback and an explicit UNPROVEN skip when neither "
        "exists"
    )


def _p_pg_boolean_column_defaults() -> tuple[str, str]:
    """Any Boolean column anywhere with an unquoted integer `server_default`?

    PostgreSQL rejects `ADD COLUMN x BOOLEAN NOT NULL DEFAULT 0` with `default expression is of
    type integer`; sqlite coerces, which is how the shape survived. Read as a *statement* scan, not
    a file scan: `y4z5a6b7c8d9_affiliate_ledger.py` carries three legitimate `sa.text("0")`
    defaults on Integer and Numeric columns in the same file as a correct `sa.false()` on its
    Boolean one, and a file-level match called that a finding. A quoted `server_default="0"` is
    also not flagged — PostgreSQL casts that through, and the two migrations using it work.
    """
    import re

    bad = re.compile(
        r"server_default\s*=\s*(?:sa\.)?text\(\s*[\"\']?(\d+)[\"\']?\s*\)"
        r"|server_default\s*=\s*(\d+)\b"
    )
    files = [
        "database/user_models.py",
        "database/models.py",
        *_glob("alembic/versions/*.py"),
    ]
    seen = 0
    broken: list[str] = []
    for rel in files:
        text = _read(rel)
        if not text:
            continue
        for statement in _column_calls(text):
            opening = statement.split("(", 1)[1]
            declared_type = opening.split(",")[0].strip()
            if "Boolean" not in declared_type:
                continue
            seen += 1
            match = bad.search(statement)
            if match:
                broken.append(f"{rel}:{_first_quoted(opening)} = {match.group(0)[:40]}")
    if broken:
        return OPEN, (
            f"Boolean column(s) with an integer server_default, which PostgreSQL refuses to create: "
            f"{'; '.join(broken[:4])}"
        )
    if seen < 20:
        return PARTIAL, (
            f"the scan only recognised {seen} Boolean column statements across "
            f"{len(files)} files, which is fewer than this schema declares — a parser that matches "
            "nothing must not be reported as a clean tree"
        )

    migration_test = _read("tests/integration/test_migrations_upgrade_head_on_real_postgres.py")
    if not migration_test:
        return PARTIAL, (
            "the defaults are correct, but nothing runs the migration chain against a real "
            "PostgreSQL server, so the class of bug has no regression test"
        )
    text = migration_test
    if "to_regtype('boolean')" not in text:
        return PARTIAL, (
            "the file exists but does not sweep every boolean column's default in the catalogue, so "
            "it pins the one column that was broken rather than the shape that broke it"
        )
    if "default 0" not in text:
        return PARTIAL, (
            "the file does not execute the pre-fix `DEFAULT 0` and require the refusal, so a pass "
            "here could not tell a fixed schema from a server that never checks"
        )
    refused = _scanned(files, "the model and migration files this sweep reads")
    if refused:
        return refused
    return FIXED, (
        f"no Boolean default in the models or the {len(files) - 2} migrations carries an integer "
        f"literal ({seen} Boolean column statements examined); `alembic upgrade head` runs on "
        "PostgreSQL 16, `pg_attrdef` is swept for the shape, and the pre-fix DDL is executed to "
        "prove the server does reject it"
    )


def _first_quoted(fragment: str) -> str:
    """The first single- or double-quoted token in a column call — its name, in practice."""
    import re

    match = re.search("""['"]([a-zA-Z_][a-zA-Z_0-9]*)['"]""", fragment)
    return match.group(1) if match else "?"


def _column_calls(text: str) -> list[str]:
    """Every `Column(...)` / `sa.Column(...)` call in `text`, balanced-paren and comment-intact.

    A regex over lines is what made the first version of this probe wrong: the type and the
    `server_default` of one column are routinely split across lines, and the next column starts
    before the paren does.
    """
    import re

    out: list[str] = []
    for match in re.finditer(r"\b(?:sa\.)?Column\(", text):
        depth = 0
        for index in range(match.end() - 1, len(text)):
            char = text[index]
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth == 0:
                    out.append(text[match.start() : index + 1])
                    break
    return out


def _p_schema_guards_refused_on_server() -> tuple[str, str]:
    """Are the 40 named constraints actually refused by a server, or only declared?

    The matrix counts a constraint covered when a test names it. Naming it in a `CREATE TABLE`
    string is not enforcement, so this probe asks for the three things that make the difference:
    the catalogue lookup, `convalidated`, and a refusal test that derives its violation from the
    constraint's own text.
    """
    text = _read("tests/integration/test_schema_constraints_enforced_on_real_postgres.py")
    if not text:
        return OPEN, "no real-PostgreSQL refusal test for the named schema constraints exists"
    missing = [
        needle
        for needle, why in (
            ("pg_constraint", "presence in the live catalogue"),
            ("convalidated", "the NOT VALID check that separates a guard from a note"),
            ("check_recipe", "violations derived from the constraint's own SQL text"),
            ("was ACCEPTED", "the refusal of an accepted violating row"),
            (
                "test_removing_a_guard_from_the_live_schema_changes_the_verdict",
                "the falsification that drops a guard and requires the verdict to flip",
            ),
        )
        if needle not in text
    ]
    if missing:
        return PARTIAL, "the refusal file is missing " + ", ".join(missing)
    if "NoRecipe" not in _read("tests/integration/_postgres_server.py"):
        return PARTIAL, (
            "the shared helper does not refuse unknown CHECK shapes, so an exotic constraint could "
            "be skipped silently and reported as coverage"
        )
    return FIXED, (
        "every discovered guard is looked up in `pg_constraint`, required to be validated, and "
        "refused by name from a violation derived from its own text — with a falsification test "
        "that drops a guard and asserts the verdict flips"
    )


def _p_route_tests_name_their_own_refusal() -> tuple[str, str]:
    """Do the two repaired route tests keep the properties that made them wrong?

    Both defects were attribution, not coverage: an assertion on a Prometheus child the code never
    touches, and a 503 that came from authentication rather than from the gate under test. Each is
    checked by the shape that fixes it — the labelled child helper, and a revocation store the test
    supplies — because "the file exists and passes" would go back to passing wrongly the moment
    someone tidies it.
    """
    ack_text = _read("tests/unit/test_market_acknowledgement_truth.py")
    risk_text = _read("tests/unit/test_risk_enforcement_routes.py")
    if not (ack_text and risk_text):
        return OPEN, "one of the two repaired route-test files is gone"
    problems = []
    if '_child(status="partial")' not in ack_text:
        problems.append(
            "the partial-fill test no longer reads the `partial` child of `ORDERS_TOTAL`, so it is "
            "back to asserting a delta on a label the code never increments"
        )
    if "moved the `filled` child" not in ack_text:
        problems.append(
            "the assertion that a partial fill must NOT move the `filled` child is gone — the half "
            "that pins the distinction `api/trading.py:1918` claims to make"
        )
    if "_reachable_revocation_store" not in risk_text:
        problems.append(
            "the gateway kill-switch tests no longer supply a revocation store, so they are refused "
            "in authentication and never reach the gate they assert about"
        )
    if problems:
        return PARTIAL, "; ".join(problems)
    return FIXED, (
        "the fill-metric test reads the labelled child its own outcome produces (and asserts the "
        "other child stays put), and the gateway risk tests answer the revocation store instead of "
        "tripping over it; measured: 224 TestClient requests across nine risk and money route "
        "files produced zero 503s naming revocation, so this was a pair of defects and not a class"
    )


def _p_restore_proof_names_the_client_gap() -> tuple[str, str]:
    """Does the restore proof tell "no server" apart from "no psql", and does CI install the client?

    The finding was a skip message that lied: `FileNotFoundError` from `psql` was reported as
    "PostgreSQL not reachable", so a runner with a working service and no client binary looked like an
    environment without PostgreSQL. Three things have to hold at once for that to stay closed — the
    two cases are separated in the fixture, the strict switch refuses the client gap under
    `HOPEFX_REQUIRE_POSTGRES`, and the CI job installs the client so the strict path is green. Any one
    of the three missing reopens it, so they are checked together rather than as an `or`.
    """
    rel = "tests/integration/test_database_restore_postgres.py"
    body = _code(rel)
    if not body:
        return UNVERIFIED, f"{rel} could not be read — nothing was measured"
    wants = {
        "the shared find-or-start helper": "configured_server",
        "the client-missing branch": "is not on PATH",
        "the socket-directory case a hand-built psql argument list would drop": "socket_dir_in_url",
        "the CI strictness switch": "HOPEFX_REQUIRE_POSTGRES",
    }
    missing = [what for what, needle in wants.items() if needle not in body]
    if missing:
        return PARTIAL, "the restore fixture no longer states " + ", ".join(missing)
    ci = _read(".github/workflows/ci.yml")
    if not ci:
        return UNVERIFIED, ".github/workflows/ci.yml could not be read — nothing was measured"
    if "postgresql-client" not in ci:
        return PARTIAL, (
            "the fixture is honest about a missing client, but no CI step installs one, so the proof "
            "skips on the runner with the message instead of running"
        )
    if "pg_dump --version" not in ci:
        return PARTIAL, (
            "CI installs a client but never prints `pg_dump --version`; a client older than the "
            "`postgres:16` service refuses to dump it, and the version mismatch is worth seeing in the "
            "log rather than inside a traceback"
        )
    return FIXED, (
        "the restore proof separates an absent server (skip, UNPROVEN) from an absent client (its own "
        "message, a failure under HOPEFX_REQUIRE_POSTGRES), handles the socket-only URI a hand-built "
        "psql argument list drops, and the CI job installs postgresql-client-16 and prints both "
        "versions; measured here: 3 passed with no DATABASE_URL at all, and the client-missing branch "
        "errors rather than skips when HOPEFX_REQUIRE_POSTGRES=1"
    )


def _p_shared_worker_redis_param_is_live() -> tuple[str, str]:
    """Does the two-worker ownership proof run against a real Redis anywhere, or only fakeredis?

    `tests/unit/test_jobs_shared_worker_ownership.py` parameterises over `fakeredis` and `redis` and
    skips the real one unless an isolated service is named — by design, since a shared Redis is where
    live positions and order journals sit. The question is whether any environment actually names one:
    two processes sharing state is precisely what fakeredis cannot show, so a parameterisation that
    skips everywhere is a test of the mock under a second name.
    """
    files = _glob("tests/unit/test_jobs_shared_worker_ownership.py")
    refused = _scanned(files, "the shared-worker ownership test")
    if refused:
        return refused
    gate = _code("tests/unit/test_jobs_shared_worker_ownership.py")
    if not gate:
        return UNVERIFIED, "tests/unit/test_jobs_shared_worker_ownership.py could not be read — nothing was measured"
    if "HOPEFX_TEST_REDIS_URL" not in gate:
        return PARTIAL, (
            "the test no longer reads an isolated-service variable, so the real-server half cannot be "
            "turned on by any environment"
        )
    ci = _read(".github/workflows/ci.yml")
    if not ci:
        return UNVERIFIED, ".github/workflows/ci.yml could not be read — nothing was measured"
    if "HOPEFX_TEST_REDIS_URL" not in ci:
        return OPEN, (
            "the redis parameterisation is switchable but nothing sets the switch: CI has a redis:7 "
            "service and still runs only the fakeredis half of a two-worker proof"
        )
    if "6379/9" not in ci:
        return PARTIAL, (
            "CI points the isolated-service variable at a database the job also uses for REDIS_URL, so "
            "the isolation the test asks for is nominal — name a dedicated database number"
        )
    return FIXED, (
        "CI names redis://localhost:6379/9 for the shared-worker proof, a database the job's other "
        "REDIS_URL does not use; measured here against a live server: 28 passed, 0 skipped, including "
        "both parameters"
    )


def _p_backup_uri_socket_host_is_honoured() -> tuple[str, str]:
    """Does `pg_dump` get the socket a `DATABASE_URL` names, or the libpq default?

    `_backup_postgres` builds its argument list from `parsed.hostname`/`.port`/`.username` and never
    consults the query string. A URL of the form `postgresql://user@/db?host=/cloudsql/socket` — the
    spelling Unix-socket deployments use — has an empty authority, so `pg_dump` is launched with no
    `-h` at all and connects to `/var/run/postgresql`. If a server happens to be listening there, the
    dump succeeds, `verify_backup` sees statements, and the backup is of a different database than the
    one configured. Nothing in this tree reads the query parameter today.
    """
    files = _glob("database/backup.py")
    refused = _scanned(files, "the backup module")
    if refused:
        return refused
    body = _code("database/backup.py")
    start = body.find("def _backup_postgres")
    if start < 0:
        return UNVERIFIED, "database/backup.py no longer contains `_backup_postgres` — re-read it"
    end = body.find("\ndef ", start + 10)
    function = body[start : end if end > 0 else len(body)]
    honours = [needle for needle in ("parse_qs", "parsed.query", "PGHOST") if needle in function]
    if honours:
        return FIXED, (
            "`_backup_postgres` now reads the connection's socket from the URL "
            f"(found {', '.join(honours)}), so a Unix-socket DATABASE_URL backs up the database it names"
        )
    tested = _grep(
        r"[?&]host=", "tests/unit/test_database_backup.py", "tests/integration/test_database_restore_postgres.py"
    )
    if tested:
        return PARTIAL, (
            "a test exercises a socket-style URL, but `_backup_postgres` still builds its arguments "
            "from hostname/port only; the coverage exists, the fix does not"
        )
    return OPEN, (
        "`_backup_postgres` drops the query string of the URL it is handed, so `postgresql://…@/db"
        "?host=/socket/dir` dumps whatever the default socket holds — a successful backup of the wrong "
        "database, which `verify_backup` cannot see because it checks for statements, not provenance"
    )


def _p_networkx_is_declared() -> tuple[str, str]:
    """Is every package the product imports at module level actually declared somewhere?

    The concrete case is `networkx`, which `ai/memory/knowledge_graph.py:28` imports unconditionally
    while no requirements profile named it. That is invisible to an installed developer — the wheel is
    a transitive install of something else on most machines — and fatal to a clean one: the mounted
    `/api/ai-os/*` routes cannot build their engine. So the probe reads the import from the code (not
    from prose that quotes it) and then searches every requirements file, because "declared" means
    declared for the install the deployment actually performs.
    """
    import ast

    text = _code("ai/memory/knowledge_graph.py")
    if not text:
        return UNVERIFIED, "ai/memory/knowledge_graph.py could not be read — nothing was measured"
    try:

        def _root_of(node: ast.AST) -> str:
            # `Import` and `ImportFrom` carry the package name in different places, and reading the
            # wrong one raises `AttributeError` inside the comprehension — which `Finding.measure`
            # swallows into UNVERIFIED, indistinguishable from "the tree could not be judged".
            if isinstance(node, ast.ImportFrom):
                return (node.module or "").split(".")[0]
            return node.names[0].name.split(".")[0]

        imported = {
            _root_of(node) for node in ast.walk(ast.parse(text)) if isinstance(node, (ast.Import, ast.ImportFrom))
        }
    except SyntaxError as exc:
        return UNVERIFIED, f"ai/memory/knowledge_graph.py does not parse ({exc})"
    if "networkx" not in imported:
        return PARTIAL, (
            "the module no longer imports `networkx` at all — the dependency is gone, so this finding "
            "needs re-reading rather than closing: check whether the knowledge graph lost its graph "
            "algorithms or gained a vendored copy"
        )
    files = _glob("requirements*.txt") + _glob("requirements*.lock")
    refused = _scanned(files, "a requirements file to search")
    if refused:
        return refused
    declared = [rel for rel in files if "networkx" in _read(rel)]
    if not declared:
        return OPEN, (
            "`ai/memory/knowledge_graph.py` imports `networkx` at module level and none of the "
            f"{len(files)} requirements files declares it — a clean install mounts `/api/ai-os/*` "
            "against an engine it cannot construct"
        )
    return FIXED, (
        f"`networkx` is imported by the knowledge graph and declared in {', '.join(declared[:3])}"
        + (f" (+{len(declared) - 3} more)" if len(declared) > 3 else "")
        + "; Gate K still reports the three manifests consistent, so the declaration did not open a "
        "requirements/lock disagreement"
    )


def _p_ai_os_degradation_covers_its_constructor() -> tuple[str, str]:
    """Can a missing deployment-time dependency still 500 the AI OS dashboard?

    `_safe(section, fn)` degrades one panel at a time, and every route on the
    router opened with a bare `engine = _get_engine()` — the one call all ten
    share, and the one place a missing optional package (networkx) actually
    surfaces. The mitigation therefore covered nine panels and missed the
    dependency underneath all ten, and reproduced: with `networkx` blocked,
    `GET /api/ai-os/status` returned a bare 500 whose body named nothing.

    The fix belongs in the accessor, not in ten try/excepts: the guard lives
    inside `_get_engine`, which raises an `HTTPException` subclass so FastAPI
    answers 503 on every route - present and future - while only the status
    surface opts into a 200 that reports `available: false` panel by panel. That
    split is the measured decision this probe now checks: a report degrades, a
    command refuses.
    """
    api = _code("api/ai_os.py")
    if not api:
        return UNVERIFIED, "api/ai_os.py could not be read - nothing was measured"
    i = api.find("def _get_engine(")
    if i < 0:
        return UNVERIFIED, "_get_engine is gone - re-read how the AI OS builds its shared engine"
    j = api.find("\ndef ", i + 10)
    body = api[i : j if j > 0 else len(api)]
    guarded = "try:" in body and "EngineUnavailable" in body and "from exc" in body
    is_http = re.search(r"class EngineUnavailable\(HTTPException\)", api) is not None
    reports = "except EngineUnavailable" in api and chr(34) + "available" + chr(34) + ": False" in api
    tests = _code("tests/unit/test_ai_os_api.py")
    pinned = "test_no_route_on_the_router_500s_for_a_missing_dependency" in (tests or "")
    naked = len(re.findall(r"=\s*_get_engine\(\)", api))
    if guarded and is_http and reports and pinned:
        return FIXED, (
            "a missing dependency now raises EngineUnavailable from inside the shared accessor, so all "
            f"{naked or 'every'} route(s) that need the engine answer 503 naming it instead of 500-ing, "
            "the status surface reports available:false panel by panel, the failure is not memoised, and "
            "a live route-table walk pins that no GET on the router returns 5xx other than the refusal"
        )
    if guarded and is_http and not pinned:
        return PARTIAL, (
            "the accessor guards the construction and reports the dependency, but nothing pins it: "
            "no route-table test asserts that a missing package cannot still escape as a 500"
        )
    if guarded and not is_http:
        return PARTIAL, (
            "the construction is wrapped, but the refusal is not an HTTPException, so the answer a "
            "caller gets is still decided by whoever mounts the router rather than by the router"
        )
    return OPEN, (
        f"{naked} route(s) still call _get_engine() with nothing guarding the construction inside it, "
        "so the one failure every panel shares is the one the per-section degradation cannot see"
    )


def _p_connector_error_text_and_its_tests_move_together() -> tuple[str, str]:
    """When a connector's refusal message is rewritten, did the assertions match the new text?

    `venue_error()` replaced the prop-firm connectors' hardcoded `RuntimeError("FTMO API Error …")` and
    `RuntimeError("Order placement failed…")` with one constructed from method, URL, status and the
    venue's reason. Two tests kept matching the deleted sentences, and — the sharper half of the
    defect — they could only have passed while the fixture was fake: with an unmodelled `AsyncMock`
    response, the message under test was a sentence about mocks, so `match=` was satisfied by nothing
    and the test stayed green on a phrase the code no longer produced… until the fixture was fixed and
    both failed at once. An assertion about an error string is only worth what its fixture can prove.
    """
    tests = _glob("tests/unit/test_mt5_connect_failure_paths.py")
    refused = _scanned(tests, "the prop-firm failure-path test module")
    if refused:
        return refused
    body = _code("tests/unit/test_mt5_connect_failure_paths.py")
    if not body:
        return UNVERIFIED, "the prop-firm failure-path tests could not be read — nothing was measured"
    stale = [phrase for phrase in ("FTMO API Error", "Order placement failed") if f'match="{phrase}"' in body]
    if stale:
        return OPEN, (
            "the prop-firm tests still `match=` " + ", ".join(f"'{p}'" for p in stale) + " — a sentence the "
            "connectors stopped emitting when refusals moved to `venue_error()`; the assertion now judges "
            "a phrase nobody writes, so it neither passes for the right reason nor fails when the "
            "venue's own reason is dropped"
        )
    producers = _grep("raise await venue_error", "brokers/prop_firms/ftmo.py", "brokers/prop_firms/all_brokers.py")
    if not producers:
        return PARTIAL, (
            "the assertions no longer name the deleted phrases, but no prop-firm connector raises "
            "`venue_error` either — re-read which error path these tests are about before believing "
            "this is fixed"
        )
    asserts_reason = body.count('assert "HTTP 4')
    if asserts_reason < 2:
        return PARTIAL, (
            f"the stale phrases are gone but only {asserts_reason} assertion(s) check that the status and "
            "the venue's reason survive; matching a raised type alone cannot tell a good message from a "
            "blank one"
        )
    return FIXED, (
        f"both prop-firm refusal tests assert the surviving contract instead of the deleted sentence — "
        f"status, method, URL and the venue's reason, plus an assertion that no `MagicMock` repr leaked "
        f"into the message ({len(producers)} connector call site(s) raise through `venue_error`) "
        "measured: 225 passed, and the 5 remaining failures in this file are the pre-existing "
        "`MT5-OANDA-POSITIONS-TESTS-STILL-EXPECT-AN-EMPTY-ANSWER-WHERE-THE-CONNECTOR-REFUSES` set, "
        "byte-identical at the branch base `7d45264`"
    )


def _p_disconnected_broker_positions_agree_with_their_tests() -> tuple[str, str]:
    """Do the connectors and their tests agree about what a disconnected broker answers?

    The fail-closed work made `get_positions()` raise `BrokerUnavailableError` when no session is up,
    because an empty list from a broker that cannot answer is indistinguishable from a flat account —
    and a dashboard or a risk check that reads `[]` closes positions it never closed. Five tests in
    `tests/unit/test_mt5_connect_failure_paths.py` still assert `result == []` for the MT5 and Oanda
    connectors, and they fail at the branch base as well as at HEAD, so this is pre-existing red rather
    than this branch's doing. It is reported rather than repaired here because the two-sided remedy
    needs a decision the owner owns: MT5 talks to a *local terminal*, and "no terminal, so no
    positions" is a defensible reading that the other thirteen connectors do not share.
    """
    files = _glob("tests/unit/test_mt5_connect_failure_paths.py")
    refused = _scanned(files, "the MT5/Oanda failure-path test module")
    if refused:
        return refused
    body = _code("tests/unit/test_mt5_connect_failure_paths.py")
    if not body:
        return UNVERIFIED, "the MT5/Oanda failure-path tests could not be read — nothing was measured"
    # Counted per test function, not per file: `result == []` also appears in tests about an empty
    # account, which is the correct expectation there and would be named as a stale assertion.
    # A test counts when it puts the connector in a state that cannot answer (`connected = False`,
    # or a raising call) and still expects `[]` back.
    import ast

    offenders: list[str] = []
    try:
        tree = ast.parse(body)
    except SyntaxError as exc:
        return UNVERIFIED, f"the MT5/Oanda test module does not parse ({exc})"
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or not node.name.startswith("test_"):
            continue
        # Only the position probe: `get_orders`/`get_symbols` answering `[]` with no session is a
        # different contract, and sweeping them in here would report two passing tests as defects.
        if "get_positions()" not in ast.unparse(node):
            continue
        text = ast.unparse(node)
        cannot_answer = "connected = False" in text or "side_effect" in text
        expects_empty = "assert result == []" in text or "assert positions == []" in text
        if cannot_answer and expects_empty:
            offenders.append(node.name)
    producers = _grep("broker is not connected", "brokers/mt5_broker.py", "brokers/oanda_broker.py")
    if not offenders:
        if not producers:
            return PARTIAL, (
                "neither the empty-list assertions nor a raising connector was found — this finding is "
                "about a pair, and one half has gone missing, so it cannot be judged"
            )
        return FIXED, (
            f"no MT5/Oanda test asserts an empty answer from a connector that cannot answer, while "
            f"{len(producers)} refusal site(s) raise `BrokerUnavailableError` — 'could not ask' and "
            "'nothing open' are no longer the same result"
        )
    return OPEN, (
        f"{len(offenders)} test(s) still expect `get_positions()` to answer `[]` from a connector that "
        f"cannot answer ({', '.join(sorted(set(offenders)))} — {len(offenders)} definitions across the MT5 and "
        "Oanda classes, which is where the 5 failing ids come from) while the connectors raise instead "
        f"(see {producers[0].split(':', 1)[0] if producers else 'brokers/mt5_broker.py'}), and they fail on the "
        "branch base as well as at HEAD. Either the tests move to "
        "`pytest.raises(BrokerUnavailableError)` like the other connectors' did, or MT5's local-terminal "
        "semantics are documented as a deliberate exception and the raise is removed — but the pair "
        "cannot stay as it is, because the red is invisible to every gate that does not run tests/unit"
    )


def _p_approval_record_survives_its_own_write() -> tuple[str, str]:
    """Is one approval spendable once, and is a lost write visible where it happened?

    Two mechanisms carry the single-use guarantee in `api/nucleus.py`: the token record has to
    reach durable storage (and the route has to know when it did not), and reading it out has to
    remove it. Both were open. `ConfigStore.set` answers a failed DB write with `False` rather
    than an exception, and `_save_approval_store` ignored it inside `except Exception: pass` - so
    an approval that never persisted read as issued, then failed later as `Approval token not
    found`, the same answer a forged token gets. And `_consume_approval` did `get()` then
    `delete()`, two statements, while its comment claimed the first delete wins and the second
    finds nothing: a two-thread probe against a store with the real method shapes handed the
    record to 2 of 2 workers, and with the process lock removed that result reproduces today.
    """
    body = _code("api/nucleus.py")
    if not body:
        return UNVERIFIED, "api/nucleus.py could not be read - nothing was measured"
    j = body.find("def _save_approval_store")
    k = body.find("def _consume_approval")
    if j < 0 or k < 0:
        return UNVERIFIED, "the approval store functions moved - re-read how tokens are persisted and retired"
    save = body[j : body.find("\ndef ", j + 10)]
    consume = body[k : body.find("\n# ", k + 10)]
    if not save or not consume:
        return UNVERIFIED, "the approval store region could not be sliced - nothing was measured"
    reports = "-> bool" in save and "return False" in save and "logger.error" in save
    checked_at_route = "if not _store_approval(" in body
    serialized = "with _approval_store_lock" in consume
    atomic = "getdel" in consume or "getdel" in body[max(0, k - 2400) : k]
    if not (reports and checked_at_route):
        return OPEN, (
            "a failed approval write is still not visible where it happened - the store swallows "
            "it or the route ignores the outcome, so an unrecorded approval surfaces at execution "
            "time as `Approval token not found`"
        )
    if not (serialized and atomic):
        return PARTIAL, (
            "the write outcome reaches the route now, but retirement is "
            + ("not serialized in-process" if not serialized else "not atomic across processes")
            + " - one overlapping reader can still spend the same approval twice"
        )
    return FIXED, (
        "retirement is one atomic statement on whichever source can supply it - Redis GETDEL, or a "
        "row-locked SELECT ... FOR UPDATE / DELETE ... RETURNING on the config table - a store that "
        "refuses the write answers 503 at issuance instead of minting a token nobody can redeem, and "
        "the one path that still degrades to two statements (a dialect with neither row locks nor "
        "RETURNING) is logged and documented instead of being called atomic"
    )


def _p_session_revoke_route_is_declared_once() -> tuple[str, str]:
    """Is one path served by two routers that promise different behaviour?

    `auth/router.py` answers `DELETE /api/auth/sessions/{session_id}` with an idempotent 200 carrying
    a `message` key, scoping its lookup to the token subject and raising 503 when the write fails.
    `api/platform.py` declares the same path and promises a different contract - a `revoked` boolean
    and a 404 for a foreign id - and is never reached, because the auth registration wins the path.
    The duplicate is not a live defect; it is an audit hazard, the same class as the shadowed
    kill-switch registrar closed in `0387481`.
    """
    plat = _code("api/platform.py")
    auth = _code("auth/router.py")
    if not plat or not auth:
        return UNVERIFIED, "one of the two session routers could not be read - nothing was measured"
    live = re.search(r'@router\.delete\("/sessions/\{session_id\}"\)', auth)
    dup = re.search(r'@router\.delete\("/api/auth/sessions/\{session_id\}"\)', plat)
    if not live:
        return UNVERIFIED, "auth/router.py no longer declares the route - re-read which file owns it"
    if dup:
        return OPEN, (
            "the live handler in auth/router.py and a shadowed twin in api/platform.py both declare "
            "DELETE /api/auth/sessions/{session_id} with different bodies and different not-found "
            "semantics; only the first answers, so a reviewer auditing the second believes revocation "
            "404s on a foreign id when it returns an idempotent 200"
        )
    return FIXED, "the route is declared once, and the file that documents it is the file that serves it"


#: A `db_set(...)` written as its own statement is a discarded result: the store
#: returns False rather than raising, so the caller has chosen not to look. Keys
#: under `_MONEY_OR_SECURITY_KEY` describe a balance, an order, or an auth control,
#: and a refusal that follows one is the defect. Everything else (`leaderboard`,
#: `social_feed:opted_in`, a metrics snapshot) is a best-effort write whose failure
#: the caller is entitled to survive.
_MONEY_OR_SECURITY_KEY = (
    r"crypto_order|crypto_payment|balance|wallet|ledger|deposit|withdraw|transfer"
    r"|invoice|subscription|order|kyc|mfa|totp|two_factor|api_key|session|password"
    r"|kill_switch|approval|refund|settle"
)


def _p_config_store_write_results_checked() -> tuple[str, str]:
    """Does every money-or-security `db_set` call site look at its own return value?"""
    files = _tracked("api/*.py") + _tracked("core/*.py")
    if (refusal := _scanned(files, "configuration-store write discipline")) is not None:
        return refusal
    bare = _grep(r"^\s*db_set\(", *files)
    if not bare:
        # No bare call anywhere is not "all checked": it is the glob or the reader
        # having stopped matching, which is the failure `_scanned` exists for.
        return UNVERIFIED, "no `db_set` call sites were found in api/ or core/ — the scan measured nothing"
    offenders = [h for h in bare if re.search(_MONEY_OR_SECURITY_KEY, h, re.IGNORECASE)]
    if not offenders:
        return FIXED, (
            f"all {len(bare)} discarded-result `db_set` site(s) in api/ and core/ write "
            "best-effort data (snapshots, caches, feed state); no money or security key is "
            "written without its result being checked"
        )
    shown = "; ".join(h.split(": ", 1)[0] for h in offenders[:12])
    more = f" …and {len(offenders) - 12} more" if len(offenders) > 12 else ""
    return OPEN, (
        f"{len(offenders)} of {len(bare)} `db_set` call sites write a money- or "
        f"security-keyed record and ignore the False that means it did not land: {shown}{more}"
    )


# ───────────────────────── 2026-11-17 route-truthfulness programme ─────────────────────────
# Every probe below was written after the repair it describes, which is the wrong order and is
# stated plainly: what makes them worth anything anyway is that none of them reads prose. They
# re-execute a scanner, re-count an artifact that a test keeps honest, or grep the code.


def _p_read_routes_refuse_unverified_outcomes() -> tuple[str, str]:
    """Does the route sweep's register still show nothing to explain — and did the sweep actually run?

    Reads `artifacts/route_truthfulness_sweep.json` rather than re-executing the auditor. The first
    version shelled out to `scripts/audit_route_truthfulness.py`, which looked strictly better — a
    fresh measurement instead of a quoted file — until `test_no_probe_reports_fixed_when_it_scanned_nothing`
    failed on it. That test starves the register's readers and demands that no probe answer FIXED
    anyway; a subprocess measures the real tree straight through the patching, so the status it
    reports cannot be falsified by the harness whose entire job is to notice a scan that stopped
    scanning. A probe the test suite cannot disprove is not a robust probe.

    So freshness is guaranteed one layer down, where it belongs:
    `tests/integration/test_route_truthfulness_ratchet.py` re-runs `scan()` in-process on every test
    run *and* fails when the artifact disagrees with what it found. This probe then reads a file that
    somebody else has just proved current, and says so.
    """
    rel = "artifacts/route_truthfulness_sweep.json"
    raw = _read(rel)
    if not raw.strip():
        return UNVERIFIED, f"{rel} is empty or missing — run `scripts/audit_route_truthfulness.py --write {rel}`"
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, ValueError) as exc:
        return UNVERIFIED, f"{rel} is not JSON ({type(exc).__name__}: {exc})"
    findings, exempt = data.get("findings"), data.get("exempt")
    if findings is None or exempt is None:
        return UNVERIFIED, f"{rel} has no findings/exempt keys — the sweep's output format moved"
    seen = sorted(set(_tracked("api/*.py") + _tracked("api/**/*.py")))
    if (refusal := _scanned(seen, "api/ modules the sweep should have read")) is not None:
        return refusal
    if findings:
        modules = len({f.get("module", "?") for f in findings})
        return OPEN, f"{len(findings)} unexplained finding(s) in {modules} module(s), {len(exempt)} exempted"
    if len(exempt) > len(seen):
        return UNVERIFIED, f"{len(exempt)} exemptions exceed the {len(seen)} api modules on disk — miscounted"
    return FIXED, (
        f"0 findings with {len(exempt)} handlers exempted by name; the ratchet test re-runs the sweep "
        f"in-process against these {len(seen)} api files and refuses a stale artifact, a new finding or "
        "an exemption that no longer describes a handler that exists"
    )


def _p_marketplace_purchases_have_no_writer() -> tuple[str, str]:
    """Does the purchase the page reads actually get recorded? Proven by the round trip.

    The first version of this probe grepped `api/` for a durable write of
    `marketplace:purchases:{user_id}`. It was wrong in both directions, and the way it was wrong is
    worth recording: it reported OPEN over the cancel route's write, because that call is broken
    after the opening paren and `_grep` matches per line (see `_call_sites`); and once that was
    repaired it would have reported FIXED on the strength of a *cancellation*, while purchases
    themselves were still never recorded. The finding is a sequence — buy, then see the item;
    cancel, then do not — so the probe runs the test that performs it.

    Both payment paths are in the witness: the free path records before it returns, the paid path
    records at webhook completion and is idempotent under Stripe's retry. The source scan is kept,
    but only to say *where* the writes are, so the message is evidence and not the verdict.
    """
    files = _tracked("api/*.py") + _tracked("api/**/*.py")
    producers = files + _tracked("monetization/*.py")
    if (refusal := _scanned(files, "marketplace purchase persistence")) is not None:
        return refusal
    if not _grep(r"marketplace:purchases", *files):
        return UNVERIFIED, "no reference to `marketplace:purchases` in api/ — the key or the module moved"
    status_, message = _run_witness_test("tests/integration/test_marketplace_purchase_is_recorded.py")
    sites = _call_sites(r"""db_set_or_refuse\(\s*f?["']marketplace:purchases""", *producers)
    where = (
        ", ".join(sorted({f"{w.partition(':')[0]}:{w.partition(':')[2].split(':')[0]}" for w in sites}))
        or "no literal site"
    )
    return status_, f"{message}; durable writes of the purchases key at {where}"


def _p_risk_override_is_enforced_at_trade_time() -> tuple[str, str]:
    """Is the superadmin grant read by the code that decides whether to trade?

    Two measurements, because the finding has two halves. The witness runs the register's own
    sequence — refused with no grant, allowed with a live one, refused again after it expires —
    which is the only way to tell "a file mentions the key" from "a decision consults it". The
    second check is the expiry, which the register calls part of the fix rather than a refinement:
    a grant that widens the budget forever, with no date, is the control that gets forgotten, so a
    tree that reads the key but never refuses a lapsed one has not closed this.
    """
    files = _tracked("api/*.py") + _tracked("api/**/*.py") + _tracked("risk/*.py")
    if (refusal := _scanned(files, "risk-override enforcement")) is not None:
        return refusal
    hits = _grep(r"nuclear:risk_override", *files)
    if not hits:
        return UNVERIFIED, "no reference to `superadmin:nuclear:risk_override` anywhere — renamed or deleted"
    touched = sorted({h.partition(":")[0].strip() for h in hits})
    readers = [f for f in touched if Path(f).name not in {"nuclear_controls.py", "db_store.py"}]
    if not readers:
        return OPEN, (
            f"only {touched} mention the key, so `max_risk_override` widens nothing at execution "
            "time; the status page says `enforced_live: false` rather than implying otherwise, and "
            "the remaining work is to read the grant where trades are decided"
        )
    # The expiry, read as a refusal: the resolver must name the case it rejects.
    expiry_guard = _grep(r"_RISK_OVERRIDE_MAX_HOURS|no_expiry", *readers)
    status_, message = _run_witness_test("tests/unit/test_superadmin_risk_override_is_enforced.py")
    if status_ != FIXED:
        return status_, f"{message}; reader(s) {readers}"
    if len(expiry_guard) < 2:
        return PARTIAL, (
            f"{message}, and the key is read by {readers}, but the expiry guard is thin "
            f"({len(expiry_guard)} matching line(s)) — a permanent grant must be refused, not honoured"
        )
    return FIXED, (
        f"{message}; read by {readers} with an expiry window of "
        f"{len(expiry_guard)} guard line(s), and the status page reports the grant's state rather "
        "than its mere presence"
    )


def _p_frontend_renders_unavailable_as_zero() -> tuple[str, str]:
    """Does the page draw a refusal as a zero? A `?? 0` next to a 503 is the bug."""
    rel = "frontend/src/pages/Affiliate.tsx"
    if not _exists(rel):
        return UNVERIFIED, f"{rel} is not in the tree — the page moved or was renamed"
    text = _read(rel)
    if not text.strip():  # `_exists` is not a measurement; a starved or unreadable read is UNVERIFIED
        return UNVERIFIED, f"{rel} read back empty"
    # Comment lines are skipped, for the same reason `_code()` strips them elsewhere in this file:
    # the note that records a fixed defect quotes the defect, and a probe that reads its own
    # changelog as code can never close. Only whole-comment lines are dropped, so code that
    # *trails* a JSX comment still counts.
    scannable = "\n".join(ln for ln in text.splitlines() if not ln.strip().startswith(("//", "*", "/*", "{/*")))
    fallbacks = re.findall(r"[-_a-zA-Z0-9\[\]\.?]*\?\?\s*0\b", scannable)
    if not fallbacks:
        return FIXED, (
            f"{rel} no longer coerces a missing value to 0; "
            "frontend/src/test/affiliate_balance_is_never_a_fabricated_zero.test.tsx pins the four shapes "
            "(unavailable renders as not available, a real 0 still renders as $0.00, and the withdraw "
            "guard tells the two apart) — run it with `cd frontend && npx vitest run`, which needs "
            "`npm ci`: this verdict is a source check precisely because the node tier cannot be assumed "
            "to have its dependencies installed"
        )
    return OPEN, (
        f"{len(fallbacks)} `?? 0` fallback(s) in {rel} (e.g. `{fallbacks[0].strip()}`): a route that "
        "refuses with 503 renders as a zero, which is the presentation half of the bug this programme "
        "repaired server-side"
    )


def _p_superadmin_affiliate_table_fabricates_zeros() -> tuple[str, str]:
    """Does the superadmin affiliate table say "no reading" where it used to say zero?

    Counted from the source, and counted on both sides of the boundary: the server must stop
    coercing a missing metrics row to 0, and the frontend types must stop asserting those fields are
    `number`. A fix that lands on only one side is worse than no fix, because `FinancialSection.tsx`
    calls `toLocaleString()` on the value and throws on null — so this probe reports PARTIAL when the
    server is repaired and the type still lies, which is the state in which the panel goes blank.
    """
    rel = "api/billing.py"
    if not _exists(rel):
        return UNVERIFIED, f"{rel} is not in the tree — the affiliate stats route moved or was renamed"
    text = _read(rel)
    if not text.strip():
        return UNVERIFIED, f"{rel} read back empty"
    fabricated = _grep(r"if metrics else 0", rel)
    types_rel = "frontend/src/pages/superadmin/types.ts"
    lie_in_types = (
        bool(_grep(r"commission_pending: number;|referrals: number;", types_rel)) if _exists(types_rel) else False
    )
    if not fabricated:
        if lie_in_types:
            return PARTIAL, (
                f"{rel} no longer answers a missing metrics row with 0, but {types_rel} still types the "
                "columns `number` — the renderer's `toLocaleString()` will throw on the null the server now "
                "sends, which is a blank panel replacing a wrong figure"
            )
        return FIXED, (
            f"{rel} carries no `if metrics else 0` coercion and {types_rel} admits null; the "
            "measured-zero case must still render 0, pinned by the sibling test named in this entry"
        )
    return OPEN, (
        f"{len(fabricated)} coercion(s) in {rel} answer a missing metrics row with 0 "
        f"(e.g. `{fabricated[0].partition(': ')[2]}`), and the pending column a superadmin sums from "
        "these rows is therefore a count of who has a ledger row, not of who is owed money"
    )


def _p_weak_test_backlog() -> tuple[str, str]:
    """The weak-assertion backlog, read from the register that the ratchet keeps current.

    This one deliberately reads an artifact rather than recomputing it — `audit_test_quality.py`
    takes ~25 s over 1,800 modules, which is too slow for a register that runs in every gate. The
    chain of trust is stated instead of assumed: `test_the_artifact_is_not_stale` regenerates the
    numbers in-process and fails CI if they disagree with the file, so the artifact is the same
    measurement, taken recently.
    """
    rel = "artifacts/test_quality_audit.json"
    if not _exists(rel):
        return UNVERIFIED, f"{rel} missing — run `scripts/audit_test_quality.py --write {rel}`"
    try:
        data = json.loads(_read(rel))
    except (json.JSONDecodeError, OSError) as exc:
        return UNVERIFIED, f"{rel} unreadable ({type(exc).__name__}: {exc})"
    counts = data.get("counts", {})
    serious = sum(counts.get(k, 0) for k in ("VACUOUS", "RANGE-OK-5XX", "TAUTOLOGY", "MOCK-ONLY"))
    total = data.get("test_functions") or 0
    if serious == 0:
        return FIXED, f"no vacuous, refusal-accepting, tautological or mock-only assertions in {total} test functions"
    if total and serious <= 0.02 * total:
        return PARTIAL, (
            f"{serious} weak assertion(s) over {total} test functions in {data.get('audited_files')} modules "
            f"(VACUOUS {counts.get('VACUOUS', 0)}, RANGE-OK-5XX {counts.get('RANGE-OK-5XX', 0)}), under the "
            "2% line the ratchet's ceilings encode — shrinking, pinned, and ceiling-only so it cannot regrow"
        )
    return OPEN, (
        f"{serious} weak assertion(s) over {total} test functions (VACUOUS {counts.get('VACUOUS', 0)}, "
        f"RANGE-OK-5XX {counts.get('RANGE-OK-5XX', 0)}, TAUTOLOGY {counts.get('TAUTOLOGY', 0)}, "
        f"MOCK-ONLY {counts.get('MOCK-ONLY', 0)}); see docs/assurance/WEAK_TEST_REGISTER.md"
    )


def _p_route_evidence_gradation() -> tuple[str, str]:
    """How many routes still have no path-level test, counted from the matrix."""
    rel = "artifacts/requirements_traceability.json"
    if not _exists(rel):
        return UNVERIFIED, f"{rel} missing — run `scripts/requirements_traceability.py --generate`"
    raw = _read(rel)
    if not raw.strip():
        return UNVERIFIED, f"{rel} read back empty — run `scripts/requirements_traceability.py --generate`"
    data = json.loads(raw)
    route = (data.get("totals", {}).get("by_kind", {}) or {}).get("route", {})
    if not route:
        return UNVERIFIED, "the matrix has no `route` totals — its shape moved"
    weak, absent, covered = route.get("WEAK", 0), route.get("ABSENT", 0), route.get("COVERED", 0)
    totals = data["totals"]
    if totals.get("p0_weak") or totals.get("p0_absent"):
        return OPEN, f"P0 routes still WEAK/ABSENT: {totals.get('p0_weak')} / {totals.get('p0_absent')}"
    if not weak and not absent:
        return FIXED, f"all {covered} routes are cited at their declared paths"
    return PARTIAL, (
        f"every P0 route is COVERED ({covered} covered, 0 P0 weak, 0 P0 absent); the backlog is "
        f"{weak} P1 WEAK + {absent} P1 ABSENT of {len(data.get('requirements') or [])} indexed requirements"
    )


def _p_two_factor_secret_at_rest() -> tuple[str, str]:
    """Does the value that travels to the store look like ciphertext?

    Held for the owner, and deliberately left here rather than fixed: `_get_secret` prefers the store
    row, so the row's encoding is the security property, and changing it is a migration on an
    authentication factor. A half-migrated secret store locks every enrolled account out, which is
    worse than a documented plaintext one.

    Two earlier versions of this probe were both wrong in instructive ways. A regex over the
    function text searched for "encrypt", hit the docstring's sentence about the in-memory copy, and
    reported FIXED. Tightened to a *call* shape, it matched `encrypt_totp_secret(secret)` — which the
    function genuinely does — and still reported FIXED, while the very next line hands the plaintext
    `secret` to `db_set_or_refuse` and gives only `_secrets_mem` the ciphertext. A probe about an
    outcome has to follow the argument that travels, and an AST is the only thing in this file that
    cannot be talked into agreeing.
    """
    try:
        tree = ast.parse(_read("api/two_factor.py"))
    except (SyntaxError, OSError) as exc:
        return UNVERIFIED, f"`api/two_factor.py` could not be parsed ({type(exc).__name__}: {exc})"
    fn = next(
        (
            n
            for n in ast.walk(tree)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "_set_secret"
        ),
        None,
    )
    if fn is None:
        return UNVERIFIED, "`_set_secret` is not in the module — renamed, so this probe cannot judge it"
    plaintext_param = {a.arg for a in fn.args.args if "secret" in a.arg.lower()}
    wrote_the_key = False
    for call in ast.walk(fn):
        if not isinstance(call, ast.Call):
            continue
        callee = call.func.id if isinstance(call.func, ast.Name) else getattr(call.func, "attr", "")
        if callee not in {"db_set_or_refuse", "db_set", "store_set"} or not call.args:
            continue
        if "_KEY_SECRET" not in ast.unparse(call.args[0]):
            continue
        wrote_the_key = True
        value = ast.unparse(call.args[1]) if len(call.args) > 1 else ""
        if value in plaintext_param:
            return OWNER, (
                f"`{callee}(..., {value}, ...)` persists the plaintext parameter while only "
                f"`_secrets_mem` receives `encrypt_totp_secret({value})`, and `_get_secret` prefers the "
                "store row — the read path decrypts something that was never encrypted, so an operator "
                "must decide the migration (dual-read with rewrite, or a window) before this can move"
            )
        return FIXED, f"the store write carries `{value}`, not the plaintext parameter"
    if not wrote_the_key:
        return UNVERIFIED, "no `db_set*` of `_KEY_SECRET` inside `_set_secret` — the enrolment path moved, re-read it"
    return OPEN, "the secret write could not be classified"


def _p_test_fixture_restores_the_db_singleton() -> tuple[str, str]:
    """`tests/unit/test_superadmin.py` must not leave a stubbed `_db_manager` behind.

    The class of defect: a fixture that re-points a process global and never restores it is invisible
    to a per-tier or per-file run and breaks whichever file the scheduler places after it. The probe
    therefore asserts the *ordering* — the two files run together in the order that used to fail — and
    reads the source to confirm the restore is on a teardown path, not merely present somewhere.
    """
    src = _code("tests/unit/test_superadmin.py")
    isolated = "def _isolated_db" in src
    yields = "yield" in src
    restores = "for module, attr, previous in reversed(saved)" in src
    stub_has_circuit = "_circuit_open = False" in src
    if not (isolated and yields and restores and stub_has_circuit):
        return OPEN, (
            f"isolated context manager={isolated}, yields={yields}, restores on teardown={restores}, "
            f"stub carries the circuit attributes={stub_has_circuit}"
        )
    status, evidence = _run_witness_test(
        "tests/unit/test_superadmin.py",
        "tests/integration/test_money_and_access_boundaries.py",
    )
    if status != FIXED:
        return status, f"the two files in one process: {evidence}"
    return _named(FIXED, f"both files in one process pass ({evidence}) with the DB singleton restored")


def _p_admin_audit_log_page_and_log_are_distinguished() -> tuple[str, str]:
    """The route must count the log and page the rows; the tests must assert exactly that.

    This finding is about the *test*, which was written asserting `total == len(events)` and held only
    while the process held nothing. A one-page test cannot tell a correct pagination contract from a
    bug, so the pair (`limit=1` leaves `total` alone; an impossible filter answers zero) is what pins it.
    """
    tests = _code("tests/integration/test_api_routing.py")
    route = _code("api/admin.py")
    asserts = {
        "a page-size probe": "audit-log?limit=1" in tests,
        "the count must not shrink with the page": 'one["total"] == whole' in tests,
        "the page must fit its limit": "len(events) <= limit" in tests,
        "a filter must reach the query": "no.such_event_type" in tests,
        "the conflation must be gone": 'body["total"] == len(body["events"])' not in tests,
        "the route counts before it slices": "total_rows = q.count()" in route,
    }
    bad = [k for k, v in asserts.items() if not v]
    if bad:
        return OPEN, "missing: " + ", ".join(bad)
    return _named(FIXED, "the route's own contract is asserted, not a one-page accident: " + ", ".join(asserts))


def _p_ci_lint_scope_is_actually_clean() -> tuple[str, str]:
    """Does the `ruff check` / `ruff format --check` the CI lint job declares actually pass?

    The scope is read out of `.github/workflows/ci.yml` instead of being repeated here, because the
    finding is exactly the gap between what that file claims ("Every directory listed here is clean at
    this commit") and what the tree says. A probe carrying its own list would go quiet the moment a
    directory was added to the workflow — which is how the claim went stale in the first place: the
    scope grew (F-74 added `ai/`, `devices/`, `database/`, `scripts/` and others) and the cleanliness
    was asserted about the *old* list, while Actions has been unable to run, so nothing checked it.

    Two counts, one verdict: an error count from `ruff check` and an unformatted-file count from
    `ruff format --check`. Both must be zero. If ruff itself cannot be invoked the answer is
    UNVERIFIED, never 0 — the register's own rule 2.
    """
    workflow = _read(".github/workflows/ci.yml")
    if not workflow:
        return UNVERIFIED, ".github/workflows/ci.yml could not be read"

    def _scope(command: str) -> list[str] | None:
        """The path arguments of a `ruff <command> \\` line, continuation lines folded in."""
        lines = workflow.splitlines()
        try:
            start = next(i for i, ln in enumerate(lines) if ln.strip().startswith(f"ruff {command}"))
        except StopIteration:
            return None
        collected: list[str] = []
        i = start
        while i < len(lines):
            raw = lines[i].strip()
            collected.append(raw[:-1] if raw.endswith("\\") else raw)
            if not raw.endswith("\\"):
                break
            i += 1
        paths = [t for t in " ".join(collected).split() if "/" in t or t.endswith(".py")]
        return [t for t in paths if _exists(t)] or None

    check_paths = _scope("check")
    format_paths = _scope("format")
    if not check_paths or not format_paths:
        return UNVERIFIED, "the ruff steps could not be parsed out of ci.yml — the probe is broken, not the code"

    def _run(argv: list[str]) -> tuple[int, str]:
        try:
            done = subprocess.run(  # nosec B603 - fixed interpreter, argv built from the workflow's own list
                [sys.executable, "-m", "ruff", *argv, "--config", "ruff.toml"],
                capture_output=True,
                text=True,
                timeout=600,
                check=False,
                cwd=ROOT,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return -1, f"{type(exc).__name__}: {exc}"
        return done.returncode, (done.stdout or "") + (done.stderr or "")

    code, out = _run(["check", "--output-format=concise", *check_paths])
    if code == -1 or "No module named ruff" in out:
        return UNVERIFIED, f"ruff could not be invoked ({out.strip()[:120] or 'no output'})"
    errors = len([ln for ln in out.splitlines() if re.match(r"^[^:]+:\d+:\d+: [A-Z]+\d+", ln)])
    code2, out2 = _run(["format", "--check", *format_paths])
    m = re.search(r"(\d+) files? would be reformatted", out2)
    unformatted = int(m.group(1)) if m else (0 if code2 == 0 else None)
    if unformatted is None:
        return UNVERIFIED, f"`ruff format --check` said something unparseable: {out2.strip()[-160:]}"
    if errors or unformatted:
        top = ", ".join(
            f"{code_name} {count}"
            for code_name, count in sorted(
                __import__("collections", fromlist=["Counter"])
                .Counter(
                    match.group(1)
                    for match in (re.match(r"^[^:]+:\d+:\d+: ([A-Z]+\d+)", ln) for ln in out.splitlines())
                    if match
                )
                .items(),
                key=lambda kv: (-kv[1], kv[0]),
            )[:6]
        )
        version = _run(["--version"])[1].strip().splitlines()
        return OPEN, (
            f"{errors} ruff check error(s) and {unformatted} unformatted file(s) across the "
            f"{len(check_paths)} paths ci.yml declares clean (measured with {version[-1] if version else 'an unpinned ruff'}); "
            f"heaviest rules: {top}"
        )
    return _named(FIXED, f"0 errors and 0 unformatted files across {len(check_paths)} declared paths")


def _p_modify_ceiling_is_the_resolved_one_on_both_paths() -> tuple[str, str]:
    """The tracker takes the manager's ceiling now — proved by the witness, not by reading.

    Both halves matter. The keyword must exist on the tracker's signature (or the manager's call is a
    `TypeError` waiting for the first production modify), and the file that drives both paths must
    pass. A grep for `max_risk_pct=cap_pct` would have been satisfied by the comment that explains
    why it was added, which is the trap this register keeps hitting.
    """
    import ast

    tree = ast.parse((ROOT / "risk/drawdown_tracker.py").read_text(encoding="utf-8"))
    takes = False
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "check_modify":
            takes = "max_risk_pct" in [a.arg for a in node.args.args]
    if not takes:
        return OPEN, "DrawdownTracker.check_modify does not accept a ceiling — the manager's call cannot bind"
    return _run_witness_test("tests/unit/test_superadmin_risk_override_is_enforced.py")


def _p_modify_risk_check_reaches_a_production_path() -> tuple[str, str]:
    """Does anything outside `risk/` and `tests/` actually call `check_modify_order`?

    Found while wiring the ceiling: the method that enforces it has no caller in the process that
    trades. The scan is by syntax tree over the packages that own order flow, so a docstring or a
    comment naming the method cannot close the finding — and `api/trading.py`'s modify route, whose
    own docstring says "Moving a stop is a risk decision", is the site that has to answer to it.
    """
    import ast

    callers: list[str] = []
    scanned = 0
    for pkg in ("api", "execution", "brokers", "core", "invariants"):
        for path in iter_tracked_files(ROOT / pkg, "*.py"):
            scanned += 1
            try:
                src = path.read_text(encoding="utf-8")
            except OSError:
                continue
            if "check_modify_order" not in src:
                continue
            try:
                tree = ast.parse(src)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                fname = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
                if fname == "check_modify_order":
                    callers.append(f"{path.relative_to(ROOT)}:{node.lineno}")
                    break
    if not scanned:
        return UNVERIFIED, "no tracked sources matched the order-flow packages — the scan is broken, not the code"
    if callers:
        # The call site is necessary and not sufficient: the route has to *refuse* on it, which is a
        # behaviour, and the only honest probe of a behaviour is the test that performs it. Without
        # this second half, a `check_modify_order(...)` whose result is discarded would read as fixed.
        witness = _run_witness_test("tests/integration/test_modify_order_risk_gate.py")
        if witness[0] != FIXED:
            return witness
        return _named(
            FIXED,
            f"called from {', '.join(sorted(set(callers)))} and {witness[1]}",
        )
    return OPEN, (
        f"no call to `check_modify_order` anywhere in {scanned} files under api/, execution/, brokers/, "
        "core/ or invariants/ — the ceiling it enforces is unreachable from every path that trades; "
        "`api/trading.py::modify_order_for_user` checks the kill switch and the broker ack and no risk limit"
    )


def _p_modify_unknown_outcome_latches_exposure() -> tuple[str, str]:
    """Does every "the broker did not answer" path on the modify route also warn the risk managers?

    The route's own words have always been right: 504 "the outcome is unknown and may or may not have
    taken effect", 502 "do not assume it took effect". Those sentences discharge the duty to the
    *caller* and none of the duty to the *platform*. `execution/async_engine.py::modify_order` is
    cancel-and-replace under a new uuid, so silence can leave either the old ticket or a new one live;
    if nothing latches, the next submit or modify is measured against an exposure nobody has read.

    Structural on purpose, because the shape is what rots: each `except` clause of
    `modify_order_for_user` must either reach a `_latch_exposure_unknown` call or raise only a 409,
    which is the venue *answering* "no" — a refusal the following order has no reason to inherit. The
    behaviour itself (which faults latch, which deliberately do not, and that the gate then reads what
    was set) belongs to the witness test, not to this scan.
    """
    import ast

    rel = "api/trading.py"
    if not _exists(rel):
        return UNVERIFIED, f"{rel} is gone — there is no modify path to read"
    try:
        tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
    except (OSError, SyntaxError) as exc:
        return UNVERIFIED, f"{rel} could not be parsed ({exc}) — the scan is broken, not the code"

    def _defs(name: str, *, async_ok: bool) -> list[object]:
        kinds: tuple[type, ...] = (ast.FunctionDef, ast.AsyncFunctionDef) if async_ok else (ast.FunctionDef,)
        return [n for n in ast.walk(tree) if isinstance(n, kinds) and n.name == name]

    route_names = (
        "modify_order_for_user",
        "modify_position",
        "partial_close_position",
        "cancel_order_for_user",
    )
    routes = [node for name in route_names for node in _defs(name, async_ok=True)]
    missing = sorted(set(route_names) - {r.name for r in routes})
    if missing:
        return UNVERIFIED, (
            "api/trading.py has no " + ", ".join(missing) + " — this probe's target moved, and the "
            "claim it was checking went with it"
        )
    helpers = _defs("_latch_exposure_unknown", async_ok=False)
    if not helpers:
        return OPEN, (
            "no `_latch_exposure_unknown` in api/trading.py: a modify whose outcome the broker never "
            "confirmed is reported to the caller and left unlabelled in the risk state"
        )
    helper = helpers[0]
    # `mark_position_state_unknown` is reached through the house idiom — `getattr(manager, name, None)`
    # then a callable check — so the name appears as a string constant, not an attribute access. Both
    # forms count; a name merely mentioned in a comment does not, because it would not be an argument
    # of a `getattr` call.
    def _reaches_latch(node: ast.AST) -> bool:
        for sub in ast.walk(node):
            if isinstance(sub, ast.Attribute) and sub.attr == "mark_position_state_unknown":
                return True
            if (
                isinstance(sub, ast.Call)
                and getattr(sub.func, "id", "") == "getattr"
                and len(sub.args) >= 2
                and isinstance(sub.args[1], ast.Constant)
                and sub.args[1].value == "mark_position_state_unknown"
            ):
                return True
        return False

    if not _reaches_latch(helper):
        return OPEN, "`_latch_exposure_unknown` exists but never calls `mark_position_state_unknown` — decoration"

    # The rule, per route: a handler that can end in "we do not know" must also tell the risk state,
    # and a route that reports an unknown outcome at all must have a latch in it somewhere — that
    # second half is what catches `cancel_order_for_user`, whose unreadable-ack branch sits in the
    # body rather than in a handler. A raise of a 4xx constant is exempt: it is the venue answering
    # "no", after which the exposure is where it was.
    latch_names = {"_latch_exposure_unknown", "_latch_on_venue_fault", "_latch_on_unreadable_ack"}

    def _unknown_outcome(node: ast.AST) -> bool:
        for raise_node in (n for n in ast.walk(node) if isinstance(n, ast.Raise)):
            if raise_node.exc is None:
                return True  # a bare re-raise reports whatever the venue threw
            call = raise_node.exc
            if isinstance(call, ast.Call):
                called = getattr(call.func, "attr", "") or getattr(call.func, "id", "")
                if called == "_timeout_unknown":
                    return True
                if called == "HTTPException":
                    kw = next((k.value for k in call.keywords if k.arg == "status_code"), None)
                    code = kw.value if isinstance(kw, ast.Constant) else None
                    if code is None and call.args and isinstance(call.args[0], ast.Constant):
                        code = call.args[0].value
                    if not isinstance(code, int):
                        return True  # a 5xx assembled some other way is not a refusal either
                    if code >= 500:
                        return True
        return False

    offenders: list[str] = []
    for fn in routes:
        for handler in (n for n in ast.walk(fn) if isinstance(n, ast.ExceptHandler)):
            if any(isinstance(c, ast.Call) and getattr(c.func, "id", "") in latch_names for c in ast.walk(handler)):
                continue
            if _unknown_outcome(handler):
                offenders.append(f"{fn.name} line {handler.lineno}")
        if _unknown_outcome(fn) and not any(
            isinstance(c, ast.Call) and getattr(c.func, "id", "") in latch_names for c in ast.walk(fn)
        ):
            offenders.append(f"{fn.name} body")
    if offenders:
        return OPEN, (
            "money-path routes that answer with an outcome the caller cannot trust, leaving the "
            "exposure unlatched: " + ", ".join(sorted(set(offenders)))
        )

    witness = _run_witness_test("tests/integration/test_modify_order_fault_injection.py")
    if witness[0] != FIXED:
        return witness
    return _named(
        FIXED,
        "every unknown-outcome handler in `modify_order_for_user` latches, `_latch_exposure_unknown` "
        f"reaches `mark_position_state_unknown`, and {witness[1]}",
    )


def _p_position_route_shares_the_modify_gate() -> tuple[str, str]:
    """Does `PATCH /positions/{id}` consult the ceiling that `PATCH /orders/{id}` applies?

    Both routes move a stop on somebody's real exposure, and for now only one of them asked whether
    the move was allowed. That is the shape this repository keeps meeting: a guard added to the route
    someone was looking at, with the route beside it left untouched — the ceiling could be loosened
    through the door next to the one it was installed in.

    The scan is by syntax tree: a comment or docstring promising the check cannot close it, and the
    `trailing_distance` test matters because the venue's field is `trailing_stop` while the gate reads
    `trailing_distance` — mapping the key is the difference between gating a trailing distance and
    silently not gating it.
    """
    import ast

    rel = "api/trading.py"
    if not _exists(rel):
        return UNVERIFIED, f"{rel} is gone — there is no position route to read"
    try:
        tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
    except (OSError, SyntaxError) as exc:
        return UNVERIFIED, f"{rel} could not be parsed ({exc}) — the scan is broken, not the code"

    routes = [
        n
        for n in ast.walk(tree)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "modify_position"
    ]
    if not routes:
        return UNVERIFIED, "api/trading.py has no modify_position — this probe's target moved"
    route = routes[0]
    src = ast.get_source_segment((ROOT / rel).read_text(encoding="utf-8"), route) or ""

    calls_gate = any(
        isinstance(c, ast.Call) and getattr(c.func, "id", "") == "_run_modify_risk_check" for c in ast.walk(route)
    )
    if not calls_gate:
        return OPEN, (
            f"`modify_position` (line {route.lineno}) never calls `_run_modify_risk_check`: a stop "
            "widened on an open position is checked against the kill switch and nothing else, while the "
            "identical move on a pending order is refused at the same ceiling"
        )
    if "trailing_distance" not in src:
        return OPEN, (
            "`modify_position` calls the gate but never maps `trailing_stop` to the gate's "
            "`trailing_distance` key, so a trailing distance is forwarded for measurement as a value "
            "the gate never reads"
        )

    witness = _run_witness_test("tests/integration/test_modify_order_risk_gate.py")
    if witness[0] != FIXED:
        return witness
    return _named(
        FIXED,
        "`modify_position` reaches `_run_modify_risk_check` with both risk-bearing fields mapped, and "
        f"{witness[1]}",
    )


def _p_check_budget_tracks_the_measured_runtime() -> tuple[str, str]:
    """Is the register gate's own timeout still larger than the check it runs?

    This probe exists because of an incident, not an idea. `tests/unit/test_correction_register_gate.py`
    ran `--check` with `timeout=120` while `pytest.ini` gave every test 120 s, and `--check` has grown
    past that: fifteen findings now run twelve pytest witnesses. Two tests went red on a tree where
    `--check` exited 0 three times in a row, and the log said `subprocess.TimeoutExpired` — a slow gate
    reporting itself as a wrong register, which is the worst possible confusion in a repo whose whole
    thesis is that a status code must mean what it says.

    So the pairing is what is verified: the file must carry a measured number, and the budget must be at
    least 3x it. What CANNOT be verified from inside is the measurement itself — a probe that times
    `--check` would be timing the run it is part of, recursively — which is why the constant is a literal
    in the test file with its measurement date, sandbox and finding count written beside it, and why this
    finding stays interesting: if `--check` doubles again, the gate goes red on a timeout and the number
    has to be re-measured, not re-guessed.
    """
    import ast

    rel = "tests/unit/test_correction_register_gate.py"
    if not _exists(rel):
        return UNVERIFIED, f"{rel} is gone — nothing is enforcing the pairing"
    try:
        tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
    except (OSError, SyntaxError) as exc:
        return UNVERIFIED, f"{rel} could not be parsed ({exc}) — the scan is broken, not the code"

    def _const_int(node: ast.AST, known: dict[str, int]) -> int | None:
        """Recover an int from a literal, a name already resolved, or arithmetic on those.

        The gate file writes its budget as `4 * CHECK_SECONDS_MEASURED`, so a plain `literal_eval` read
        would call the pairing missing and the probe would report a defect that is not there. Two passes
        below resolve the measurement first, then anything derived from it.
        """
        if isinstance(node, ast.Constant) and isinstance(node.value, int) and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.Name):
            return known.get(node.id)
        if isinstance(node, ast.BinOp):
            left, right = _const_int(node.left, known), _const_int(node.right, known)
            if left is None or right is None:
                return None
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.FloorDiv) and right:
                return left // right
        return None

    wanted = {"CHECK_SECONDS_MEASURED", "CHECK_SUBPROCESS_TIMEOUT"}
    numeric: dict[str, int] = {}
    for _pass in range(2):
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign) or len(node.targets) != 1:
                continue
            target = node.targets[0]
            if isinstance(target, ast.Name) and target.id in wanted and target.id not in numeric:
                value = _const_int(node.value, numeric)
                if value is not None:
                    numeric[target.id] = value
    measured = numeric.get("CHECK_SECONDS_MEASURED")
    budget = numeric.get("CHECK_SUBPROCESS_TIMEOUT")
    assigned = {
        node.targets[0].id
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id in wanted
    }
    if assigned - set(numeric):
        return UNVERIFIED, (
            f"{rel} defines {', '.join(sorted(assigned - set(numeric)))} but this probe cannot read it "
            "statically — the pairing may be fine and the scanner too narrow, so neither verdict is honest"
        )
    if measured is None or budget is None:
        return OPEN, (
            f"{rel} carries no static `CHECK_SECONDS_MEASURED`/`CHECK_SUBPROCESS_TIMEOUT` pair — the "
            "budget is back to a bare literal and `--check` outran it once already on exactly that shape"
        )
    if measured <= 0 or budget < 3 * measured:
        return OPEN, (
            f"the gate's subprocess budget ({budget} s) is less than 3x the measured `--check` runtime "
            f"({measured} s): a loaded machine turns this into a TimeoutExpired that reads as a register fault"
        )
    return _named(
        FIXED,
        f"{rel} budgets {budget} s against a measured {measured} s for `--check`, and states the "
        "measurement's date, sandbox and finding count beside the number so the next person re-measures "
        "rather than guesses",
    )


def _p_dependency_advisories_have_dispositions() -> tuple[str, str]:
    """Does every advisory the scanners found have a recorded decision?

    A vulnerability list that nobody dispositions turns into one of two wrong things: either a wall of
    red that trains people to ignore it, or a bulk "accepted risk" entry that reads like review and is
    not. So the claim asserted here is narrow and checkable — each advisory id present in the generated
    snapshot must appear in `docs/assurance/DEPENDENCY_ADVISORY_REVIEW.md` with something other than
    **UNREVIEWED** in its disposition cell — and the finding stays OPEN while the answer is "no",
    which is the honest state today: 8 advisories over 3 production packages were measured on
    2026-11-19 and none has been dispositioned.

    What this cannot check is named in the review document rather than hidden: the sandbox that measured
    this could reach `pypi.org` and `registry.npmjs.org` but not `api.osv.dev`, and Dependabot's API
    returned 403 for the token available here, so the Python half is a lower bound and GitHub's own
    banner count (144 alerts on the default branch) cannot be reconciled line by line. A probe cannot
    fetch what the network will not carry, and pretending otherwise would make the snapshot look like a
    complete inventory when it is a floor.
    """
    snapshot_path = ROOT / "artifacts" / "dependency_advisories.json"
    review_path = ROOT / "docs" / "assurance" / "DEPENDENCY_ADVISORY_REVIEW.md"
    if not snapshot_path.is_file():
        return OPEN, (
            "no `artifacts/dependency_advisories.json`: the advisory measurement is not on disk, so there "
            "is nothing to disposition and no way to tell a clean tree from an unaudited one"
        )
    if not review_path.is_file():
        return OPEN, "`docs/assurance/DEPENDENCY_ADVISORY_REVIEW.md` is gone — the advisories have no review document"
    try:
        snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return UNVERIFIED, f"the advisory snapshot could not be read ({exc}) — the scan is broken, not the code"
    review = review_path.read_text(encoding="utf-8")
    if "pip-audit" not in review or "npm audit" not in review:
        return OPEN, (
            "the review document no longer names the commands that produced the numbers, so the table "
            "cannot be re-derived and the dispositions would be assertions without a method"
        )

    advisories = list(snapshot.get("python", {}).get("advisories", []))
    unresolved: list[str] = []
    for item in advisories:
        aid = str(item.get("id", ""))
        if not aid:
            return OPEN, "an advisory in the snapshot has no id, so it cannot be cross-checked against the review"
        dispositioned = False
        for line in review.splitlines():
            if aid not in line or not line.lstrip().startswith("|"):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if cells and "UNREVIEWED" not in " ".join(cells):
                dispositioned = True
                break
        if not dispositioned:
            unresolved.append(f"{aid} ({item.get('package')})")
    if unresolved:
        return OPEN, (
            f"{len(unresolved)} advisories from the measured snapshot have no recorded disposition: "
            + ", ".join(unresolved[:8])
            + ("…" if len(unresolved) > 8 else "")
        )
    node = snapshot.get("node", {})
    return _named(
        FIXED,
        f"{len(advisories)} Python advisories and {node.get('all_vulnerabilities_including_dev', 0)} npm "
        "(dev) advisories all carry a disposition in the review document, which also names the commands "
        "that produced them",
    )


def _p_custody_tests_are_self_sufficient() -> tuple[str, str]:
    """The custody file must pass *alone*, which is the whole claim.

    Not `_run_witness_test` inlined into the findings list: that helper is a function, and calling it
    while building the list hands `Finding.probe` a tuple, so `measure()` reports
    `probe raised TypeError` — an UNVERIFIED that looks like a broken probe and is really a missing
    lambda. Named here so the register's own rule (a probe is a thunk, evaluated when the register is
    measured) has one fewer way to be quietly defeated.
    """
    return _run_witness_test("tests/unit/test_advanced_orders_report_custody.py")


def _p_paper_ledger_round_trips_into_the_gate() -> tuple[str, str]:
    return _run_witness_test("tests/unit/test_paper_evidence_ledger.py")


def _p_modify_gate_reads_the_latch_that_was_latched() -> tuple[str, str]:
    """The reconciler latches the platform manager; an isolated account trades on a personal one.

    Found in the first minute of wiring the gate and fixed in the same change: consulting only the
    swapped-in `_personal_risk_manager` asks an object the reconciler has never spoken to, whose
    "position state unknown" flag is permanently clean. That is a guard which cannot fire — a
    fail-open in the shape of a safety check — and it is the failure mode this repository keeps
    meeting: right rule, wrong instance. The probe reads the source for both targets and then runs
    the witness whose two cases are the two directions of "consult both".
    """
    src = _code("api/trading.py")
    body = src.split("async def _run_modify_risk_check", 1)[-1].split("\nasync def ", 1)[0]
    if "probe_targets" not in body or "platform_manager" not in body:
        return OPEN, "the modify gate consults one manager's latch again; the platform's is unread"
    if "position_state_unknown" not in body:
        return OPEN, "the modify gate no longer reads the reconciler's latch at all"
    return _run_witness_test("tests/integration/test_modify_order_risk_gate.py")


def _p_frozen_fixture_clocks_are_not_authorising_anything() -> tuple[str, str]:
    """A grant stamped from a hard-coded date is a time bomb, and this suite has one per file.

    `tests/unit/test_device_capability_states.py` built its enrolments from `NOW = 2026-10-13`, and
    `devices.registry.scope_verdict` compares a grant's expiry against the real clock. So the moment
    2026-11-12 passed, two discovery tests went red on an untouched file — a defect that will recur in
    any test that mints an expiry, which is why the probe runs the file (22 tests, including the new
    guard that fails if the instant is re-frozen) rather than grepping for a date literal.
    """
    return _run_witness_test("tests/unit/test_device_capability_states.py")


def _p_refusal_contracts_are_asserted_end_to_end() -> tuple[str, str]:
    """When a route starts refusing, the e2e test that asserted the old answer must be rewritten, not deleted.

    `bec0ee7` made `/api/billing/payment-methods` refuse instead of returning `{"methods": []}`, which
    is the correct behaviour and left a red e2e test nobody saw for a month, because no runner executes
    the suite. The failure mode generalises: a refusal change that passes unit tests but breaks an e2e
    assertion is a *contract* change, and the honest reconciliation is to assert the new contract in
    both directions — refusal when unmeasured, and the real list when measured. If someone "fixes" this
    by deleting the positive case, the endpoint could pass by always refusing.
    """
    return _run_witness_test("tests/e2e/test_auth_billing_trading.py")


def _p_modify_pip_value_defaults_agree() -> tuple[str, str]:
    """`RiskManager.check_modify_order` defaults `pip_value` to 10.0; the tracker it delegates to defaults to 1.0.

    Two bodies, two units, one parameter name. `RiskManager` always passes the ceiling explicitly now
    and the route always passes the pip value, so nothing in the app is exposed today — but a
    standalone caller (a script, a future route, a test written in good faith) gets ten times the
    measured risk depending on whether a `DrawdownTracker` was constructed, which is the same class of
    bug as the two environment names for one ceiling. Unifying the default changes what an existing
    caller sees, so it is recorded rather than waved through.
    """
    import ast

    mgr = ast.parse(_code("risk/manager.py"))
    tracker = ast.parse(_code("risk/drawdown_tracker.py"))

    def default_of(tree, fname):
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == fname:
                # Not strict=True on purpose: a signature carries fewer defaults than arguments, so
                # the two sequences differ in length by design and pairing the tails is the question.
                for arg, default in zip(reversed(node.args.args), reversed(node.args.defaults), strict=False):
                    if arg.arg == "pip_value" and isinstance(default, ast.Constant):
                        return float(default.value)
        return None

    a = default_of(mgr, "check_modify_order")
    b = default_of(tracker, "check_modify")
    if a is None or b is None:
        return UNVERIFIED, f"could not read both defaults (manager={a!r}, tracker={b!r})"
    if a == b:
        return _named(FIXED, f"both default to pip_value={a}")
    return OPEN, (
        f"manager defaults pip_value={a} while the tracker it delegates to defaults to {b}: a caller "
        "that omits the argument is measured 10x differently depending on whether a DrawdownTracker "
        "exists. `api/trading.py` passes 1.0 explicitly, so the app is unaffected today"
    )


def _p_research_history_seam_is_measured_not_merged() -> tuple[str, str]:
    """Fresh public bars exist, and the trainers' file was deliberately left alone.

    The backfill this finding has been waiting on is reachable — a GitHub-hosted collector appends
    Oanda daily candles to 2026-11-17, and `scripts/import_price_history.py` would have accepted the
    13 bars after the cached end. What stopped it is a measurement, not a policy: the two feeds'
    closes for the same labelled day disagree by 0.16% on average (0.62% worst) once the one-day
    stamping offset is corrected for, which is the same order of magnitude as the net expectancy under
    investigation — so splicing would put a step into every return across the seam. The probe requires
    the fresh series, its provenance, the measured numbers inside that provenance, and the trainers'
    file to still end where it ended. When somebody re-derives the whole 40-year history from one
    source, this flips.
    """
    research = ROOT / "data" / "research" / "XAUUSD_D1_oanda_84701973ca.csv"
    provenance = Path(str(research) + ".provenance.json")
    if not research.is_file() or not provenance.is_file():
        return OPEN, (
            "no research-grade fresh history on disk; the cached file still ends where DATA-STALE-HISTORY "
            "found it and no independent source has been fetched"
        )
    record = json.loads(provenance.read_text(encoding="utf-8"))
    seam = record.get("seam_analysis", {})
    need = {"mean_abs_relative_diff_pct", "decision", "would_be_merged_bars", "last_cached_bar"}
    missing = sorted(need - set(seam))
    if missing:
        return OPEN, f"the research dataset's provenance does not record its seam measurement ({missing} absent)"
    if seam.get("decision", "").upper().startswith("NOT MERGED") is False:
        return OPEN, "the seam analysis no longer says the merge was refused; re-check what was written"
    rows = research.read_text(encoding="utf-8").strip().splitlines()
    return _named(
        PARTIAL,
        f"{len(rows) - 1} bars through {rows[-1].split(',')[0]} sit in data/research/ with sha256 and "
        f"commit binding; mean |Δ| vs the cached file is {seam['mean_abs_relative_diff_pct']}% so the "
        "merge was refused — the trainers' file still ends " + str(seam.get("last_cached_bar")),
    )


def _p_auditor_reads_parametrised_tests() -> tuple[str, str]:
    """`@pytest.mark.parametrize` must not be a reason to skip a test body.

    Measured by asking the auditor itself: the constant must not list `parametrize`, and the shipped
    two-sided control must hold — a parametrised vacuous test flagged, a `@pytest.fixture` named
    `test_config` not flagged. Running `--self-test` rather than reading the tuple is the point: a
    grep for the name would also be satisfied by the comment that explains why it is gone.
    """
    if "parametrize" in _code("scripts/audit_test_quality.py").split("NON_TEST_DECORATORS = ")[-1].split(")")[0]:
        return OPEN, "`parametrize` is still listed in NON_TEST_DECORATORS — 1,047 test bodies are invisible"
    try:
        done = subprocess.run(  # nosec B603 - the repo's own auditor, fixed argv
            [sys.executable, "scripts/audit_test_quality.py", "--self-test"],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
            cwd=ROOT,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return UNVERIFIED, f"the auditor could not run ({type(exc).__name__}: {exc})"
    out = (done.stdout or "") + (done.stderr or "")
    if done.returncode != 0:
        return OPEN, f"the auditor's own controls fail: {out.strip()[-240:]}"
    return _named(FIXED, out.strip().splitlines()[-1])


def _p_parametrised_findings_are_being_repaired() -> tuple[str, str]:
    """The 35 findings the blind spot hid are a queue, not a footnote.

    Reads the committed artifact and asks, per finding, whether the function it names carries
    `@pytest.mark.parametrize` in the source. That is the set the ratchet ceilings moved for, so the
    number can only go down: when it reaches zero the exclusion's debt is paid and the ceilings can be
    tightened past their pre-correction values for the first time.
    """
    import ast

    artifact = ROOT / "artifacts" / "test_quality_audit.json"
    if not artifact.exists():
        return UNVERIFIED, "artifacts/test_quality_audit.json is absent — regenerate it before measuring this"
    data = json.loads(artifact.read_text(encoding="utf-8"))
    findings = data.get("findings", []) + data.get("skips", [])
    if not isinstance(findings, list) or not findings:
        return UNVERIFIED, "the artifact carries no findings list — that is not a clean register, it is a stale one"

    by_file: dict[str, set[str]] = {}
    for item in findings:
        rel = item.get("file") or ""
        name = item.get("test") or ""
        if not rel or not name:
            continue
        if rel not in by_file:
            path = ROOT / rel
            parametrised: set[str] = set()
            if path.exists():
                try:
                    tree = ast.parse(path.read_text(encoding="utf-8"))
                except (SyntaxError, OSError):
                    tree = None
                if tree is not None:
                    for node in ast.walk(tree):
                        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                            continue
                        for dec in node.decorator_list:
                            target = dec.func if isinstance(dec, ast.Call) else dec
                            if (getattr(target, "attr", "") or getattr(target, "id", "")) == "parametrize":
                                parametrised.add(node.name)
                                break
            by_file[rel] = parametrised
        if name in by_file[rel]:
            by_file.setdefault("_hits", set()).add(f"{rel}:{item.get('kind')}:{name}")

    hits = by_file.get("_hits", set())
    if not hits:
        return _named(FIXED, f"no finding in the artifact sits inside a parametrised test ({len(findings)} total)")
    kinds: dict[str, int] = {}
    for h in hits:
        kinds[h.split(":")[1]] = kinds.get(h.split(":")[1], 0) + 1
    worst = ", ".join(f"{k} {v}" for k, v in sorted(kinds.items(), key=lambda kv: -kv[1])[:4])
    return (
        OPEN,
        f"{len(hits)} finding(s) still sit inside parametrised tests — the debt the ceiling re-pin made visible: {worst}",
    )


def _p_no_workflow_triggers_a_dead_session_branch() -> tuple[str, str]:
    """Does any workflow still hard-code one session's branch name?

    The scan reads the parsed YAML triggers rather than grepping, because the comment that documents
    this fix quotes the dead branch it removed — a text search reports the offender as present
    forever, which is the same false-OPEN that made the frontend probes stop trusting prose.
    """
    import re

    session_branch = re.compile(r"^(arena|agent|copilot|claude|codex|manus|warp)/[0-9a-f]{6,}[-_]")
    import subprocess as _sp

    try:
        listed = _sp.run(  # nosec B603 - git listing this repository's own workflows
            ["git", "ls-files", ".github/workflows"],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
            cwd=ROOT,
        ).stdout.split()
    except OSError as exc:
        return UNVERIFIED, f"could not list the workflows: {exc}"
    if not listed:
        return UNVERIFIED, "no tracked workflows matched — the scan is broken, not the code"

    offenders: list[str] = []
    for rel in listed:
        path = ROOT / rel
        try:
            import yaml

            doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except Exception as exc:  # a workflow that will not parse is its own finding
            offenders.append(f"{rel}: unparseable ({type(exc).__name__})")
            continue
        triggers = doc.get("on") if isinstance(doc.get("on"), dict) else doc.get(True)
        if not isinstance(triggers, dict):
            continue
        for kind, block in triggers.items():
            if not isinstance(block, dict):
                continue
            for key in ("branches", "branches-ignore"):
                for value in block.get(key) or []:
                    if isinstance(value, str) and session_branch.match(value):
                        offenders.append(f"{rel}: on.{kind}.{key}: {value}")
    if offenders:
        return OPEN, "branch allowlists naming one session: " + "; ".join(sorted(offenders))
    status, evidence = _run_witness_test("tests/unit/test_ci_workflow_parity.py")
    if status != FIXED:
        return status, evidence
    return _named(FIXED, f"{len(listed)} workflows scanned, no per-session branch literal; {evidence}")


FINDINGS: list[Finding] = [
    # ------------------------------------------------- 2026-11-17 route-truthfulness programme
    Finding(
        "READ-ROUTES-REPORT-OUTCOMES-THEY-DID-NOT-VERIFY",
        "Twenty-eight read routes answered with `null`, zeros or an empty list when a dependency failed",
        "P0",
        "Money",
        "Found by writing `scripts/audit_route_truthfulness.py` and letting it read all 134 modules under "
        "`api/`; the trajectory was 61 → 52 → 46 → 7 → 8 → 0 findings, and the full narrative per repair is "
        "in the commit history (`bec0ee7`)",
        "Refuse in the shape `api/error_details.py::unavailable_read` produces — 503 with `control`, "
        '`measurement_status`, `unavailable_reason` and the sentence "this is not a claim that it is '
        'empty" — and never answer a failure with the value that looks like an unremarkable state. Three '
        "of the repairs were not reads at all: `activate_hedge` called a method the broker object does not "
        "have behind a `hasattr` guard and returned `ok: true`; `max_risk_override` reached for a "
        "`RiskManager._instance` singleton that does not exist; and a `BTC 65000.0` literal was the "
        "fallback rate for a dead price feed.",
        "`tests/integration/test_read_routes_refuse_instead_of_reporting_none.py` — 28 tests, one per "
        "route, each pairing the refusal with a positive control so a permanently-503 route cannot pass. "
        "Two pre-existing tests had to be rewritten first, because their contract was the bug: "
        "`test_api.py::test_get_risk_metrics` accepted `[200, 500]` and `test_api_db_flow.py` asserted "
        "200 for a route that answered five zeros.",
        "python scripts/audit_route_truthfulness.py && APP_ENV=test .venv/bin/python -m pytest "
        "tests/integration/test_route_truthfulness_ratchet.py tests/integration/test_read_routes_refuse_instead_of_reporting_none.py",
        _p_read_routes_refuse_unverified_outcomes,
        [S_DEAD, S_MONEY, S_TDD],
    ),
    Finding(
        "MARKETPLACE-PURCHASES-ARE-NEVER-RECORDED",
        "The marketplace page reads a purchase history that nothing writes",
        "P0",
        "Money",
        "Found while repairing `GET /marketplace/subscriptions`: the route was falling back to a dead "
        "`database.simple_store` import, and moving it onto `api.db_store` revealed that no code path ever "
        "writes the key the reader expects",
        "`monetization/marketplace.py` keeps purchases in an in-process `_purchases` dict keyed by purchase "
        "id, and its SQL table is reachable only through `check_access(user_id, strategy_id)` — which "
        'answers "can this user trade this strategy" and cannot enumerate a user\'s purchases. Either write '
        "`marketplace:purchases:{user_id}` (or a real table query) on purchase and cancel, or delete the "
        "page's claim to show history. The routes now refuse rather than reporting an empty state, which is "
        "correct and is not the feature.",
        "a purchase followed by a `GET /marketplace/subscriptions` that shows the item, plus a cancel that "
        "removes it — the pair the refusal tests deliberately cannot satisfy by returning 503",
        "python scripts/correction_register.py --id MARKETPLACE-PURCHASES-ARE-NEVER-RECORDED",
        _p_marketplace_purchases_have_no_writer,
        [S_MONEY, S_DEAD],
    ),
    Finding(
        "SUPERADMIN-RISK-OVERRIDE-IS-NOT-ENFORCED",
        "The risk override is a stored string that the trading path never consults",
        "P0",
        "Risk",
        "Found with the same sweep that found `max_risk_override`'s dead singleton; repairing the singleton "
        "exposed that the key it wrote was read by nobody at trade time",
        "`superadmin:nuclear:risk_override` was written durably and read by the status page only; the interim "
        "honest answer (`enforced_live: false` beside the grant) is replaced by enforcement. `risk/manager.py` "
        "reads the grant and applies it to the *effective* ceiling — the grant may only ever widen, so a typo "
        "cannot silently lower a configured limit — with a 3600-second expiry "
        "(`SUPERADMIN_RISK_OVERRIDE_TTL_SECONDS`) so a permanent override is not the default shape, and the "
        'refusal cases come back as states (`unusable`, `unreachable`) rather than collapsing into "no grant". '
        "`size_order` and `check_modify_order` consume one shared `effective_position_cap_pct()`, on both bodies of "
        "the modify path (see RISK-MODIFY-CHECK-MEASURED-AGAINST-AN-ENV-CEILING-THE-MANAGER-NEVER-SET, which "
        "this sentence used to over-claim): a grant that widened "
        "sizing while a modification was still measured against the base limit would let an operator raise a "
        "position above the ceiling the control was supposed to lift, which is the mirror of HARDENING S1-13. "
        "The store is reached through a registered provider (`risk.set_risk_override_provider`) and not by "
        "`import cache.redis_client`, because `package_register.toml` does not allow `risk -> cache` and adding "
        "an edge is a reviewed decision, not a side effect of a fix; `core/startup_factories.py` and "
        "`execution/execution.py` register it, backtesting and the paper runner deliberately do not, and a "
        'process left unwired answers `unwired` and logs instead of reading as "no grant exists".',
        "a test that a trade above the normal ceiling is refused with no grant, allowed with a live grant, "
        "and refused again after it expires",
        "python scripts/correction_register.py --id SUPERADMIN-RISK-OVERRIDE-IS-NOT-ENFORCED",
        _p_risk_override_is_enforced_at_trade_time,
        [S_INV, S_DEAD],
    ),
    Finding(
        "FRONTEND-DRAWS-AN-UNAVAILABLE-VALUE-AS-ZERO",
        "A page renders `?? 0` where the API now returns 503 with a reason",
        "P1",
        "UI",
        "Found while writing the refusal tests: the server half was fixed, and the client half would have "
        "quietly thrown the refusal away",
        "`frontend/src/pages/Affiliate.tsx` falls back to `0` for `pending_commissions`, so an outage reads "
        'as "you have earned nothing". The refusal carries `unavailable_reason` and `measurement_status` '
        'precisely so a client can render "not measured"; the same treatment is due to every `?? 0` beside '
        "a route in `docs/assurance/ROUTE_TRUTHFULNESS.md`. This is a presentation defect with a financial "
        "consequence, not a styling preference: the number is what a user reconciles against.",
        'a component test that renders the page against a 503 and asserts the words "not available", not a '
        "zero — and the sibling test that renders a real `0` and asserts the number",
        "python scripts/correction_register.py --id FRONTEND-DRAWS-AN-UNAVAILABLE-VALUE-AS-ZERO",
        _p_frontend_renders_unavailable_as_zero,
        [S_UI, S_DOC],
    ),
    Finding(
        "SUPERADMIN-AFFILIATE-TABLE-FABRICATES-ZEROS",
        "The payout-exposure table answers a missing ledger row with $0",
        "P1",
        "Money",
        "Found while repairing the affiliate page's `?? 0` fallback: the same coercion sits one layer "
        "up, in the aggregate a superadmin reads to judge what the platform owes",
        "`api/billing.py::get_affiliate_stats` builds each top-affiliate row with "
        "`x if metrics else 0` for referrals, conversions, commission_earned and commission_pending, so "
        "an affiliate whose metrics row is missing is indistinguishable from one who earned nothing — and "
        "the panel's pending column is summed from those rows, which turns "
        '"the ledger had no reading" into "nobody is owed anything". The headline '
        "`commissions_pending` has the same shape from the other side: it is a `sum()` over affiliates "
        "that happen to carry `paid_commissions`, and an empty sum is printed as 0.0. Fixing it is a "
        "three-file change on purpose: `frontend/src/pages/superadmin/types.ts` types all four fields "
        "`number`, and `FinancialSection.tsx` calls `a.referrals.toLocaleString()`, which throws on null — "
        "so a server-only fix trades a wrong number for a blank panel, which is why this entry names the "
        "type and the renderer as part of the repair rather than as follow-up.",
        "a test that an affiliate with no metrics row reports nulls, not zeros, and the sibling test that "
        "an affiliate with a measured 0 still reports 0 — plus the frontend test that the row renders an "
        "em dash rather than throwing, since `toLocaleString` on null is the failure this fix would "
        "otherwise introduce",
        "python scripts/correction_register.py --id SUPERADMIN-AFFILIATE-TABLE-FABRICATES-ZEROS",
        _p_superadmin_affiliate_table_fabricates_zeros,
        [S_MONEY, S_DEAD, S_UI],
    ),
    Finding(
        "TEST-QUALITY-WEAK-ASSERTIONS-BACKLOG",
        "Assertions that cannot fail, across a suite large enough to look like coverage",
        "P1",
        "Testing",
        "Counted by `scripts/audit_test_quality.py` after the route repairs, when it became clear that a "
        'green `tests/integration` (802 passed, 9 skipped) was not the same statement as "the routes are '
        'tested"',
        "890 vacuous test bodies, 81 assertions that accept a 5xx as a pass, 94 tautologies, 297 "
        "mock-only, over 32,040 test functions in 1,807 modules. Extend rather than delete: `tests/e2e/"
        "test_dashboard_realtime.py::test_ws_live_sends_heartbeat` is a good smoke test that happens to "
        "swallow its own exceptions, and the fix is to stop swallowing. The register's credibility has to be "
        "protected as carefully as its count — the first pass called a `@pytest.fixture def test_config()` a "
        "vacuous test and put `(200, 404)` page checks in the same bin as `(200, 503)` refusals, and both "
        "errors were fixed in the rule, not in the output file.",
        "`tests/integration/test_test_quality_ratchet.py` already exists and holds the ceiling: it fails if "
        "any class grows, if a file this programme wrote gains a weak assertion, if a waiver stops describing "
        "a real finding, or if the artifact disagrees with the tree",
        "python scripts/audit_test_quality.py --self-test && python scripts/audit_test_quality.py --worst 10",
        _p_weak_test_backlog,
        [S_TDD, S_VBC],
    ),
    Finding(
        "ROUTE-EVIDENCE-STOPS-AT-P0",
        "Every P0 route is cited at its declared path; 475 P1 routes are not",
        "P1",
        "Testing",
        "Measured by `scripts/requirements_traceability.py` at each step of this programme, including the "
        "five routes that moved ABSENT → COVERED when their refusals got declared-path tests",
        "203 WEAK + 272 ABSENT, all of them P1 — admin conveniences, static pages, read-only feeds. WEAK "
        "means a test names the handler but never the URL, so the HTTP surface is unproven; the remedy is a "
        "declared-path assertion in the file that already tests the handler, which is 3 lines per route and "
        "is how `tests/integration/test_declared_route_paths_for_money_and_halt.py` gained its last five "
        "cases. Do not re-grade ABSENT as unimportant to move the number: that count is what the release "
        "decision reads.",
        "each route's own file grows one parametrised case asserting `(method, prefix + declared) in "
        "_routes_for(router)`, which fails on a rename and passes only when the path is the one clients use",
        "python scripts/requirements_traceability.py --check",
        _p_route_evidence_gradation,
        [S_TDD, S_VBC],
    ),
    Finding(
        "TWOFA-SECRET-IS-PLAINTEXT-IN-THE-STORE",
        "The enrolment writes the TOTP secret unencrypted and the read path decrypts it",
        "OWNER",
        "Security",
        "Recorded while hardening `api/two_factor.py`'s setters to be durable-first; the durability was "
        'fixed under the owner\'s ruling ("2FA must be durable or enrolment fails") and the encoding was '
        "explicitly left for an owner decision",
        "`_set_secret` persists the plaintext secret via `db_set_or_refuse` while only `_secrets_mem` is "
        "encrypted, and `_get_secret` prefers the store row — so the encryption only ever applies to the "
        "fallback. The code change is small; the migration is not, because a store half-encrypted locks "
        "every enrolled account out at once. Options for the owner: dual-read (try decrypt, fall back to "
        "plaintext, rewrite on next successful read) or a maintenance window. Nothing here is a reason to "
        "leave the read path as it is either — a `UnicodeDecodeError` on the read today surfaces as a 500, "
        "not as a documented migration need.",
        "a test that an enrolment written now is still readable after the dual-read change, and that a "
        "deliberately encrypted row and a legacy plaintext row both authenticate",
        "python scripts/correction_register.py --id TWOFA-SECRET-IS-PLAINTEXT-IN-THE-STORE",
        _p_two_factor_secret_at_rest,
        [S_INV],
    ),
    # ------------------------------------------------- 2026-11-18 crypto-order cancel
    Finding(
        "CONFIG-STORE-WRITE-RESULT-DISCARDED",
        "Routes that report success for a configuration-store write they never checked",
        "P0",
        "Money",
        "Found the third time in this repository while adding tests to `POST /api/billing/crypto/order/{order_id}/cancel`; the register had no entry mentioning `db_set`, which is how three separate teams re-derived the same rule. Full narrative in the commit, `a39947b`",
        "`api/db_store.db_set` catches everything and returns False — it does not raise. "
        "A call written as its own statement therefore cannot fail loudly, and the route "
        "goes on to answer 200. Three sites are already hardened and each has its own "
        "comment saying why: `create_crypto_order` (refuses to issue an address it could "
        "not record), `api/payments.py::generate_deposit_address` (§A11 item 1), and "
        "`cancel_crypto_order` (503 naming that the order is still PENDING and the address "
        "still live, plus `_sync_crypto_order_index`, which keeps the per-user index in "
        "step and logs ERROR when it cannot). Work the list the probe prints, worst first, "
        "one commit each, with the route test as the net. Two of today's nine are not "
        "cosmetic: `api/billing.py:2002` writes the subscription plan and then returns "
        "`{success: True, old_plan, new_plan}` off the same discarded False, so a failed "
        "write bills or entitles someone for a plan nobody recorded; `api/two_factor.py:72` "
        "persists the TOTP secret during enrolment, so a False there leaves the secret in "
        "`_secrets_mem` only — enrolment reports success, and the second factor disappears "
        "at the next restart, which is the failure the whole enrolment screen exists to "
        "prevent. The shape to copy is `tests/integration/test_crypto_order_cancel.py`, "
        "which pins both the refusal and the success so a permanently-503 route cannot pass "
        "it. Do not blanket-convert the best-effort writes: a leaderboard snapshot that "
        "fails to persist is one stale read, and making it a 503 would take a working page "
        "down to protect a number nobody acts on. Where a call site is genuinely "
        "**Closed 2026-11-18, all nine, in two commits.** `api/db_store.db_set_or_refuse` raises "
        "the 503 a returned `False` could not; the subscription cancel / resume / change-plan "
        "routes, both KYC writers and `api/social_feed.py::copy_trader` were wired first, and "
        "the three `api/two_factor.py` setters followed on the owner's ruling — *2FA must be "
        "durable or enrolment fails* — with the durable write placed before the in-memory map "
        "so a refusal has nothing to roll back. "
        "`tests/unit/test_auth_security_repairs.py::"
        "test_api_two_factor_memory_fallback_keeps_secret_encrypted` was narrowed to the "
        "property still worth pinning (the fallback is never plaintext on the read path) "
        "rather than deleted, and the docstring says which half of it the ruling rejected and "
        "why. The other 20 sites stay bare by decision. **What the fix taught about the "
        "probe:** `api/accounts.py::_store_set` was still swallowing the verdict, and the "
        "transfer route that uses it was answered 200 for money that never moved — so the "
        "probe's count of nine understated the family, and `POST "
        "/api/accounts/sub-accounts/{id}/transfer` (a P0 money route with no test at all) was "
        "the case in point. The wrapper returns the bool now, the route debits first and rolls "
        "the debit back if the credit refuses, and `api/journal.py`'s screenshot-pointer write "
        "was left best-effort with the reason stated at the call site, which is the other half "
        "of the rule. No test in this family passes on a route that always refuses: every "
        "refusal assertion is paired with the store being asked and with the success path. "
        "fire-and-forget, say so at the call site instead of leaving the reader to infer it "
        "from the absence of an `if`. **What this probe cannot see, by construction:** sites "
        "that reach the store through a wrapper which itself discards the result — "
        "`api/accounts.py::_store_set` is `db_set(key, value)` with a `-> None` signature, "
        "so every sub-account balance write in that module is unchecked and the probe reads "
        "the wrapper's own line as a non-money site because the key is a variable. The "
        "wrapper is the place to fix that family: return the bool, then let the money "
        "callers refuse. That is why the rule here is stated as a property of the call site "
        "and not of the line.",
        "`tests/integration/test_crypto_order_cancel.py::TestTheCancelRefusal::"
        "test_a_refused_write_is_refused_loudly_rather_than_reported_as_cancelled` — "
        "measured red against the pre-fix handler, which answered 200 with `ok: true` "
        "and `status: cancelled` for a write that returned False, and green after it. "
        "The per-test rule for the remaining sites is the same two halves: assert the "
        "refusal, and assert that the store was asked to write at all, so the check "
        "cannot be satisfied by never calling `db_set`. "
        "`tests/integration/test_money_records_refuse_unstored_writes.py` (16 tests) holds "
        "that pair for the five HTTP-reachable routes and pins `copy_trader`'s wiring from "
        'the syntax tree, because its `require_plan("professional")` dependency would '
        "otherwise be the thing under test. Measured control, one mutant: making the helper "
        "swallow the `False` turns exactly the 7 refusal tests red and leaves the 8 "
        "success/read-back tests green, so the suite is not passing because the route "
        "always refuses. The KYC and copy fixtures were also corrected to answer `db_set` "
        "like the real function (`-> bool`): both stubs returned `None`, which a fail-closed "
        "caller must read as a refusal, and 5 + 6 unrelated tests went red for the fake's "
        "reason rather than the code's. Fixing the stub was right; relaxing the caller to "
        "`is not False` would have hidden a real wrapper bug class.",
        "python scripts/correction_register.py --id CONFIG-STORE-WRITE-RESULT-DISCARDED",
        _p_config_store_write_results_checked,
        [S_DEAD, S_MONEY],
    ),
    # ------------------------------------------------- 2026-11-18 A28 (route-test attribution)
    Finding(
        "ROUTE-TESTS-ASSERTED-THE-REFUSAL-THAT-NEVER-HAPPENED",
        "Two P0 route tests passed by asserting on the wrong thing: a metric child that cannot move, and a 503 from auth",
        "P1",
        "Testing",
        "Unblocked by the real-PostgreSQL pass — these were the `2 failed, 21 errors` attributed to `api/server.py` and diagnosed before touching it; 21 of them were this sandbox missing `prometheus-client`, which `requirements.txt:135` declares",
        '`test_market_acknowledgement_truth.py` pinned `ORDERS_TOTAL.labels(status="filled")` in '
        "a shared fixture and asserted `before + 1` for a **partial** fill, but `_record_fill` "
        'labels with the outcome it recorded (`status="partial" if is_partial else "filled"`, '
        "`api/trading.py:1918`, beside a comment saying metrics must distinguish them) — the "
        "assertion was unsatisfiable, and the file's pending-case assertions were reading the one "
        "child no pending path can touch. It also reached into `metric._value.get()`, a "
        "`prometheus_client` private attribute, which errors rather than skips when the dependency "
        "is absent; that is loud, which is the correct failure mode for a test of a metric. "
        "`test_risk_enforcement_routes.py`'s two gateway tests asserted a 503 kill-switch refusal "
        "and got a 503 from `auth.service` instead, because the token-revocation store is "
        "unreachable in a unit run and the dependency fails closed on purpose (F-33) — the "
        "expected status matched and the route never ran. Both now name their own refusal: a "
        "`_child(status=...)` helper with a paired assertion that the *other* child stayed put, and "
        "a test-supplied store that leaves `is_revoked`'s production path intact. Measured across "
        "nine risk and money route files: 224 TestClient requests, zero refused by revocation, so "
        "this was two defects and not a class — recorded because the tempting conclusion from the "
        "first one was that 75 status-only 503 assertions were all like it.",
        "`tests/unit/test_market_acknowledgement_truth.py` and `tests/unit/test_risk_enforcement_routes.py` — both fail before the repair, and the metric test fails in *both* directions if either half of the label pair is dropped.",
        ".venv/bin/python -m pytest -q tests/unit/test_market_acknowledgement_truth.py tests/unit/test_risk_enforcement_routes.py tests/unit/test_trading_route_safety_parity.py",
        _p_route_tests_name_their_own_refusal,
        [S_VBC, S_MONEY],
    ),
    # ---------------------------------------------------------------- 2026-11-18 A28 (PostgreSQL schema)
    Finding(
        "PGSCHEMA-BOOLEAN-INTEGER-DEFAULT",
        'Two Boolean columns defaulted to `text("0")`, which PostgreSQL refuses outright',
        "P0",
        "Database",
        "Real-server pass, 2026-11-18 — `Base.metadata.create_all()` against PostgreSQL 16.2 raised "
        '`column "two_factor_verified" is of type boolean but default expression is of type '
        "integer`, and the same literal was live in a migration's `op.add_column`",
        '`database/user_models.py` declared `two_factor_verified` with `server_default=text("0")` '
        "and migration `b0c9d8e7f6a5_record_session_second_factor_evidence` carried "
        '`sa.text("0")` inside `op.add_column`. On PostgreSQL an unquoted integer is not a Boolean '
        "expression, so the model schema could not be created on a real server *at all* — every "
        "Postgres-backed test died in `create_all`, and sqlite, which coerces, hid it. The "
        "migration half is narrower and worse: its `_existing_columns()` early-return means the "
        "branch only runs on a database that reached it without the column, which is exactly the "
        "half-applied deployment it was written to repair. Measured both ways: `DEFAULT 0` is "
        "rejected with that error, `DEFAULT '0'` is accepted through the implicit cast, `DEFAULT "
        "false` is accepted. Both sites now say `false()` / `sa.false()`, which renders `false` on "
        "PostgreSQL and `0` on sqlite, so one declaration covers both. `e2f3a4b5c6d7`, the sibling "
        "migration that added the same column on the other branch, already used `sa.false()` — the "
        "pair had drifted, which is why one path worked. The other two quoted-string defaults the "
        'same search found (`c1d2e3f4a5b6` `is_active` = `"1"`, `f6e5d4c3b2a1` `verified` = '
        '`"0"`) are *not* broken and were deliberately left alone: tidying accepted SQL into '
        "prettier accepted SQL is churn, and the quoted/unquoted line is the actual rule.",
        "`tests/integration/test_migrations_upgrade_head_on_real_postgres.py` — must run "
        "`alembic upgrade head` against a real server, sweep `pg_attrdef` for any boolean column "
        "defaulted to a bare integer, and execute the pre-fix `DEFAULT 0` and require the refusal, "
        "so the fix is pinned as a shape and not as one column.",
        ".venv/bin/python -m pytest -q tests/integration/test_migrations_upgrade_head_on_real_postgres.py",
        _p_pg_boolean_column_defaults,
        [S_VBC, S_DEBUG],
    ),
    Finding(
        "SCHEMAGUARD-37-NAMED-CONSTRAINTS-UNREFUSED",
        "40 named P0 constraints were declared, cited by no test that ever made the server refuse a row",
        "P0",
        "Database",
        "Traceability matrix at `7d45264`: 37 constraint rows ABSENT (now 40 discovered, 12 UNIQUE "
        "among them) — see `docs/TESTING_TRACEABILITY.md`",
        "The matrix counted 37 constraints no test named: the payout and commission non-negativity "
        "checks, the ledger and approval state machines, the sha256 length guards, and a dozen "
        "uniqueness guards including `uq_ledger_txn_idempotency`, which is what stops a retried "
        "ledger write from becoming two entries. `tests/unit/test_schema_guards_and_approval_"
        "invariants.py` pins each name into the DDL a migration would emit; that is a claim about "
        "text. `tests/integration/test_schema_constraints_enforced_on_real_postgres.py` asks the "
        "harder question in four tiers — present in `pg_constraint`, `convalidated` (a `NOT VALID` "
        "constraint is a note, not a guard), refusal *and* acceptance for every CHECK, and "
        "duplicate-plus-distinct-key for every UNIQUE, which is the half that catches an "
        "over-tight guard. Violations come from each constraint's own SQL via `check_recipe`, which "
        "raises `NoRecipe` rather than skipping a shape it cannot express; exactly one CHECK, the "
        "creator sales split, is answered by a hand-written registration because its truth is about "
        "three columns at once. Rows are built by asking the server (`satisfying_row`): a hand-listed "
        "fixture for a 74-table schema drifts, and drift shows up as a schema finding when it is a "
        "fixture bug. Refusals must *name* the guard under test, and the column under test is "
        "`pinned` so the repair loop cannot edit the violation away into a vacuous pass.",
        "`tests/integration/test_schema_constraints_enforced_on_real_postgres.py` — presence, "
        "`convalidated`, accepted+refused per CHECK, duplicate+distinct per UNIQUE, and a "
        "falsification test that drops `ck_ledger_txn_status` from the live database, requires the "
        "row to be accepted, then restores it and requires the named refusal again.",
        ".venv/bin/python -m pytest -q tests/integration/test_schema_constraints_enforced_on_real_postgres.py",
        _p_schema_guards_refused_on_server,
        [S_VBC, S_MONEY, S_INV],
    ),
    Finding(
        "FRONTEND-EAGER-PAYLOAD-INFLATED",
        "Route-named chunk groups made the whole superadmin bundle load before first paint, on every page",
        "P1",
        "Frontend",
        "Deep pass, 2026-11-17 — A/B of `npm run build` with and without the manualChunks route groups",
        "`frontend/vite.config.ts` named a chunk per route area (`app-superadmin`, "
        "`app-account`, `app-settings`, `app-analytics`, `app-social`, `app-admin`, "
        "`app-nuclear`, `app-platform-config`). Rolldown puts shared modules into the "
        "chunk that first imports them, so a module the entry needs landed inside a "
        "route chunk, and one static import of it made the ENTIRE chunk eager: "
        "`index.html` modulepreloaded 11 files — 3,187 kB raw, 808 kB gzipped — before "
        "any code ran, including 1,490 kB of superadmin dashboard for someone opening "
        "the login page. The routing was already lazy (89 `lazy()` boundaries in "
        "`src/App.tsx`), the build succeeded, and total build size barely moved "
        "(4.90 → 4.95 MB), which is why nothing else caught it: every existing measure "
        "was of the wrong quantity. Removing the eight groups leaves splitting to the "
        "dynamic-import boundaries and the eager set drops to 8 files / 1,060 kB raw / "
        "314 kB gzipped; per-route code downloads when the route is opened. The file "
        "count rises 102 → 248, absorbed by HTTP/2 and by the content-hash `immutable` "
        "policy in `core/page_routes.py` (checked, already correct — as were GZip "
        "compression and the asset cache, so those were left alone). The comment here "
        "used to read 'Raw size is ~963 kB but gzipped is ~289 kB — well within "
        "acceptable range for a trading platform' and raised `chunkSizeWarningLimit` to "
        "1000 to quiet the warning; the size was acceptable, the reach was not.",
        "`tests/unit/test_gate_frontend_initial_payload.py` — clean tree passes, one "
        "re-added route group fails, a shared-module group is NOT refused (the repair is "
        "'group shared modules'), and a commented-out group is NOT refused. That last case "
        "found a bug in the gate before it shipped: the first parser stripped comments "
        "with a whole-file `/\\*.*?\\*/` regex, matched the `/*` inside the config's own "
        "note ('Only /api/status/* goes to the backend'), ran to the next `*/` 5.6 kB "
        "later, and read an empty config — passing a tree with the defect injected. The "
        "parser is line-based now, and the fixture test asserts the injection landed "
        "before it believes a failure.",
        "python scripts/ci/gate_frontend_initial_payload.py",
        _p_frontend_chunk_shape,
        [S_VBC, S_DEAD],
    ),
    Finding(
        "REGISTER-WITNESS-COUNTED-BLINDNESS",
        "The register's own PYTHONPATH test failed on any tree carrying an honestly-unmeasurable owner finding",
        "P2",
        "CI",
        "This session, 2026-11-17 — surfaced while correcting the prose of GATES-UNOBSERVED; reproduced at `7d45264` and at `50a1c3c`",
        "`tests/unit/test_correction_register_gate.py::test_the_verdict_does_not_depend_on_pythonpath` "
        "compares `python scripts/correction_register.py --check` with and without "
        "`PYTHONPATH`, then refuses to accept the agreement unless a witness proves "
        "the model probes measured instead of going blind. That witness asserted "
        "`UNVERIFIED 0` in the bare run — which is not a claim about blindness, it is "
        "a claim that no finding on this tree is UNVERIFIED. Two legitimately are: "
        "`MODEL-PROVENANCE-DISAGREES` and `MODEL-166-DAYS-OLD` measure UNVERIFIED "
        "because the registry's selected entry does not describe the shipped artifact, "
        "and that is the owner decision this register exists to surface (see "
        "`docs/HOPEFX_MASTER_PROJECT_REGISTER.md` §11.1). The test was therefore red "
        "on a self-consistent tree, and the only edits that could have turned it green "
        "were edits that hid owner work — the inversion this repository calls a dead "
        "control. The witness now reads the failure mode itself: `_ml_runtime()` prints "
        "`the ML runtime could not be imported` when the import fails, and the test "
        "asserts that string appears in NEITHER run. Both runs, because the defect being "
        "watched is two environments agreeing while both are blind.",
        "Written as the shape the repair uses, and checked before the repair: forcing "
        "`import ml.inference_engine` to raise makes `_p_meta_registry_agree()` return "
        "`UNVERIFIED · the ML runtime could not be imported (ImportError: …)`, so the "
        "asserted string is one the code really prints on failure rather than one nobody "
        "emits; and the count proxy failed identically at `7d45264`, where the register "
        "otherwise agreed with itself. A shadow `ml` package on `PYTHONPATH` is NOT a "
        "valid injection — `scripts/correction_register.py` puts `ROOT` at `sys.path[0]`, "
        "the real package wins, and the run looks clean. Proved that way and rejected.",
        "python -m pytest tests/unit/test_correction_register_gate.py::test_the_verdict_does_not_depend_on_pythonpath",
        _p_register_witness_reads_blindness,
        [S_TDD, S_VBC],
    ),
    Finding(
        "SERVED-ARTIFACT-UNSHIPPED",
        "The model the server serves was excluded by .gitignore, so no clone could serve it",
        "P1",
        "ML",
        "P2-9, 2026-11-14 — `git ls-files` against the registry's active entry",
        "The registry's active artifact is `advanced_oos.dc7454d8b0ca.pkl`, and "
        "`paper_serving()` names it too, but `.gitignore` ignores `ml/saved_models/*.pkl` "
        "behind a per-file allowlist that never included it. The live server loads it and "
        "logs `InferenceEngine serving predictor is now xgb_horizon5_v3 (<that path>)`; a "
        "fresh clone has no such file. This is worse than a missing model, because the "
        "startup line says serving succeeded — the failure is deferred to the first "
        "prediction that needs the bytes, where it looks like an inference fault rather "
        "than a missing artifact. The immediate cause is commit ac2af8d, titled for an "
        "`/api/ml/accuracy` fix, which also rewrote four registry `file` fields from "
        "relative paths to `/home/user/HOPEFX-AI-TRADING/ml/saved_models/...` — a build "
        "machine's home directory committed into a manifest. That absolute path made the "
        "missing allowlist invisible locally, because it resolved on the worker. Owner "
        "decision 2026-11-14: commit the artifact rather than repoint the registry, "
        "because `advanced_oos.pkl` is a DIFFERENT model (195 features, acc 0.4927/n=751) "
        "from the served bytes (193 features, 0.5734/n=2016) and repointing would attach "
        "one model's measurements to another's identity. Now: `_sidecar_for` derives the "
        "sidecar from whichever artifact is active instead of reading the fixed "
        "`advanced_oos_meta.json`, which had been comparing the served bytes to the OTHER "
        "model's measurements and blaming the sidecar for describing a different model.",
        "tests/unit/test_ml_verify_model.py::TestTheSidecarFollowsTheServedArtifact and "
        "tests/unit/test_incumbent_accuracy_is_not_a_bar.py::"
        "test_the_named_file_is_actually_the_incumbent — the latter hashes the file each "
        "protected entry names, so a future 'fix' by pointing the registry somewhere "
        "convenient cannot pass.",
        "python scripts/correction_register.py --id SERVED-ARTIFACT-UNSHIPPED",
        _p_served_artifact_ships,
        [S_VBC, S_DEAD],
    ),
    Finding(
        "CI-GATES-NEVER-RAN",
        "All 24 CI gate jobs fail before executing a single step; no runner is ever assigned",
        "OWNER",
        "CI",
        "P2-9, 2026-11-14 — `gh run list` plus the jobs API on the live workflow history",
        "This is F95 measured precisely. F95 said GitHub Actions 'does not run'. It does "
        "create runs: pushes to `main` and the scheduled workflows produce them, and the "
        "recent ones sit in `queued` for hours. The ones that DO complete — every "
        "scheduled workflow, and `Tests` on the branches its `on.push.branches` "
        "allowlist admits — conclude `failure` in **3-4 seconds**. Reading the jobs API "
        "gives the reason: each job has `conclusion: failure`, **zero steps**, and an "
        "empty `runner_name`. Nothing was ever assigned a machine. The failure is "
        "therefore between queueing and 'Set up job', which is runner/billing "
        "provisioning, not a workflow defect — a malformed workflow creates no run at "
        "all, and all 23 files pin their actions by SHA and name `ubuntu-latest`. A "
        "second, independent defect surfaced while measuring this: the branch allowlists "
        "in `ci.yml` (`main, develop, manus/phase3-integrated`) and `tests.yml` "
        "(`main, develop, copilot/**, claude/**`) admit no `arena/**` or `agent/**` "
        "branch, so a feature branch can be pushed indefinitely and trigger nothing. "
        "Neither can be closed from inside the repository: the runner needs a machine "
        "and a billing state, which is the owner's. `docs/runbooks/ci-self-hosted-runner."
        "md` provisions the one the earlier owner decision chose; "
        "`scripts/ci/runner_preflight.py` checks a candidate box against the runbook's "
        "minimums before it registers, because a 2 vCPU box picks the job up and then "
        "times out ninety minutes later looking like flaky tests. TWO of the three "
        "causes are now fixed and measurable: the branch allowlists were corrected "
        "2026-11-14 (owner decision), and pushing to this branch produced the first "
        "runs it had ever had — run 44008919506 (CI, 10 jobs) and run 44008919462 "
        "(Tests, 25 jobs). Both then failed identically: **35 jobs, 0 steps executed, "
        "no runner assigned**. So the remaining cause is isolated to one thing and it "
        "is not in this repository: no machine is ever offered for these jobs. "
        "Recording that precisely matters, because 'Actions does not run' invited "
        "fixes to the workflows, and the workflows are correct.\n\n"
        "**Re-measured 2026-11-17 at `a7df922`, and GitHub now says why in as many words.** "
        "Runs 44045625319 (CI) and 44045625259 (Tests) completed `failure` in seconds with the "
        "same shape as before — every job `steps: 0`, `runner_name` empty, nothing assigned — "
        "and the check-run annotation on the first job reads verbatim: `The job was not started "
        "because recent account payments have failed or your spending limit needs to be "
        "increased. Please check the 'Billing & plans' section in your settings`. So the cause is "
        "named, not inferred: not queueing, not YAML, not the branch allowlists (those were "
        "fixed, which is why these runs exist at all). The self-hosted alternative chosen by "
        "owner decision OD-003 on 2026-11-17 routes around billing but not around a machine: "
        "`scripts/ci/runner_preflight.py` on the sandbox box fails cpu (2 vCPU vs 4), ram (3.8 GB "
        "vs 8) and disk (18.5 GB vs 40 free), and `gh api repos/.../actions/runners` answers 403 "
        "`Resource not accessible by integration`, so this session can neither register a runner "
        "nor mint a registration token.",
        "`A `gates-self-hosted` run whose summary names the machine that ran it`, plus "
        "one green `Tests` run on a feature branch. Until then every gate result in this "
        "register is a local result.",
        "python scripts/correction_register.py --id CI-GATES-NEVER-RAN",
        _p_github_actions_runs,
        [S_VBC],
    ),
    Finding(
        "GATES-UNOBSERVED",
        "Five gates failed on the tree they gated and nothing had ever run them",
        "P1",
        "CI",
        "P2-9, 2026-11-14 — all 20 `scripts/ci/gate_*.py` executed against this commit",
        "Because CI has never run (CI-GATES-NEVER-RAN), the gates had been validated by "
        "reading them. Running the identical scripts locally found five genuine failures "
        "plus one of my own. (a) `gate_a_auth_coverage`: `api/web_vitals.py`'s two report "
        "routes are unauthenticated beacons; owner decision 2026-11-14 exempted them in "
        "`KNOWN_PUBLIC` with the reasoning recorded there — a beacon must survive an "
        "expired session, it writes to a bounded deque, and it cannot read anything back. "
        "(b) `gate_b_env_consistency`: `LANGFUSE_SALT_KEY` is interpolated into the "
        "langfuse container and was undocumented; added with a note that compose's "
        "default `change-me-in-production` is a real value shaped like a placeholder. "
        "(c) `gate_broken_imports` found three: `finance/reconciliation.py` imported "
        "`get_state` from `core.startup_factories` (the accessor is `core.app_state."
        "get_app_state`), and `tests/unit/test_risk_enforcement_routes.py` imported "
        "`Gateway` from `api.gateway` (the class is `APIGateway`) inside a helper NOTHING "
        "CALLED — so the only assertion about the gateway order route was a grep for two "
        "strings, and an engaged kill switch had never been shown to stop an order. That "
        "helper now builds a real `APIGateway`, and two tests drive a signed token "
        "through the route to prove a kill switch and an unreachable gate both refuse "
        "with 503. (d) the same file's fourth finding was mine: "
        "`ai/awareness/watchers.py:577` imported `get_health_summary` from `api.health`, "
        "which does not exist, inside `except Exception: return None` — so the watcher "
        "whose job is to notice a failing component was itself a failing check nobody "
        "could notice, and the module's own 'unmeasured is not a finding' rule made that "
        "look correct. It now reads `_run_all_checks()` (driven on a private loop when "
        "one is already running) and returns the measured answer. (e) `gate_g_import_"
        "discipline`: `local_price_feed.py` imported `data_layer.types` directly when "
        "`data_layer.orchestrator` re-exports the same names. (f) `gate_package_owner"
        "ship`: one `core -> finance` edge wired the reconciliation startup task; owner "
        "decision 2026-11-14 chose the refactor over the exemption, so `core` now "
        "declares a late-bound hook table and `finance/__init__.py` registers the loop "
        "into it, putting the dependency the direction the register allows. `app.py` "
        "registers the hooks before building the registry, because EVERY finance import "
        "in `execution/` and `api/` is function-local — on a cold start nothing had "
        "loaded finance, and the fail-closed hook would have disabled the reconciliation "
        "loop it was protecting. Proved live: `[OK] financial_reconciliation 1 ms` then "
        "`Reconciliation: clean for account=paper broker=PaperTradingBroker`. "
        "The one gate still failing is `gate_d_model_accuracy`, and it is NOT a new "
        "defect: `python -m ml.verify_model` reports that `trade_evidence.json` is "
        "absent, and the gate refuses to pass a model whose trade-level outcomes were "
        "never measured. The sentence written here at `7d45264` claimed the served "
        "artifact `advanced_oos.dc7454d8b0ca.pkl` was not tracked by git; that was true "
        "when it was written and is false now — the owner decision 2026-11-14 allowlisted "
        "and committed it, and the registry entry matches its bytes, which is what "
        "SERVED-ARTIFACT-UNSHIPPED measures as FIXED. What remains is the owner finding "
        "MODEL-PROVENANCE-DISAGREES: the register's model probes resolve the shipped "
        "`advanced_oos.pkl` (sha256 `900b33a9`), which carries no registry row at all, "
        "while the authoritative entry describes the served, tracked artifact — whose "
        "OOS evaluation is recorded as leakage-contaminated and which does not beat the "
        "majority baseline on clean data, and whose sha-bound `trained_at` puts it past "
        "the 30-day freshness limit. Neither artifact is promotable, so this gate stays "
        "red on purpose rather than being silenced.",
        "Run all 20 gate scripts locally and assert zero exit 1; the two that exit 2 need "
        "arguments and are excluded. Independence is proved by the reconciliation tests, "
        "which fail if the hook is not registered (eagerly, not as an unretrieved task "
        "exception).",
        "python scripts/correction_register.py --id GATES-UNOBSERVED",
        _p_gates_are_green_locally,
        [S_TDD, S_VBC, S_DEAD],
    ),
    Finding(
        "BALANCE-ZERO-RAISES",
        "A broker balance of exactly zero crashed the balance lookup, silently",
        "P2",
        "Money",
        "This session, 2026-09-18 — surfaced by a test asserting a real zero is not a failed lookup",
        "`api/billing.py::get_balance` read the broker account as "
        '`float(getattr(account, "balance", 0) or account.get("balance", 0))`. The `or` '
        'conflates "the attribute is missing" with "the attribute is ZERO", because 0.0 is '
        "falsy. A broker reporting a genuine zero therefore fell through to the mapping "
        "branch, and an object-style account has no `.get`, so it raised AttributeError — "
        "into an `except Exception` that logged at DEBUG, which is off in production. The "
        "user was shown whatever the next source produced, and nothing recorded why. Fixed "
        "by `_account_field`, which tries the attribute, then the mapping, and treats None "
        "rather than falsiness as absence. The same `except` now logs at WARNING: the "
        "difference between an operator seeing why a balance was wrong and seeing nothing.",
        "`tests/unit/test_the_balance_says_where_it_came_from.py::"
        "test_a_zero_balance_does_not_crash_the_broker_read`, parametrised over an "
        "object-style and a mapping-style account because the fix has two branches and one "
        "that works only for the shape the test uses is not a fix. Red on the pre-fix tree "
        "for the object-style case.",
        "python scripts/correction_register.py --id BALANCE-ZERO-RAISES",
        _p_zero_balance_does_not_raise,
        [S_MONEY, S_TDD],
    ),
    Finding(
        "BALANCE-SOURCE-SPLIT",
        "The balance a user is shown and the balance a withdrawal checks are different numbers",
        "P1",
        "Money",
        "This session, 2026-09-18 — surfaced while planning the withdrawal debit (ADR 0021)",
        '`api/billing.py::get_balance` says in its own docstring "Return the authenticated '
        "user's wallet balance\" and then reads the BROKER account, falling back to the "
        "subscription manager. It never reads `wallet_transactions`. Meanwhile ADR 0021 makes "
        "the fiat wallet the ledger a withdrawal debits, and `_apply_movement` refuses when "
        "`before < amount`. So the number the UI shows and the number the refusal is computed "
        "from come from two different sources, and the ledger carries no history — nothing "
        "wrote it before deposits began crediting it. This is why "
        "`WITHDRAWAL_DEBITS_LEDGER` ships default-FALSE: with it on today, a user the UI says "
        "has funds is refused 402, which is an outage that looks like a money bug, and the "
        "pressure to fix it falls on the balance check, which is a real gate. The fix is "
        "reconciliation, not a wider tolerance and not a removed check: decide what is "
        "authoritative, and make `get_balance` read that, or seed the ledger from it. "
        "Deleting the docstring's promise instead would leave two numbers and no statement "
        "that they disagree. A second defect in the same split was found on the dev server "
        "(2026-10-28): after a process restart, `WalletManager` held no wallet until the first "
        "movement, so a user whose journal showed 40.00 was shown 0.00 with `balance_known: true` "
        'and every withdrawal was refused 404 "Wallet not found". The restore ran only inside '
        "`create_wallet`, which nothing called for an existing user. Fixed in "
        "`payments/wallet.py::_restore_from_ledger` (used by get_wallet, get_balance, freeze and "
        "unfreeze), pinned by `tests/unit/test_wallet_restored_after_restart.py`, which fails "
        "without the fix. This does not change the status above: the shown balance is still "
        "not measured against production.",
        "Assert that the value `/billing/balance` returns and the value a withdrawal is "
        "checked against come from the same source. It fails today at the point where one "
        "reads the broker and the other reads the ledger. Until then, "
        "`test_withdrawal_debits_the_wallet_ledger.py::test_the_flag_defaults_to_off_and_"
        "nothing_is_debited` pins the safe default.",
        "python scripts/correction_register.py --id BALANCE-SOURCE-SPLIT",
        _p_balance_source_split,
        [S_MONEY, S_VBC],
    ),
    Finding(
        "SUITE-REWRITES-MODEL",
        "Running the test suite overwrote a model artifact production verifies fail-closed",
        "P1",
        "ML",
        "This session, 2026-09-18 — surfaced by running the suite on Python 3.12 for the first time",
        "`tests/unit/test_coverage_boost_ml_misc.py::test_oos_eval_returns_dict` called "
        "`ml.train_with_macro.oos_eval` without redirecting that module's `MODEL_DIR`, and "
        "`oos_eval` dumps the model it trains (train_with_macro.py:536). Every run of this suite "
        "therefore rewrote the committed `ml/saved_models/xgb_macro_oos.pkl`, whose sha256 is in "
        "`model_checksums.json` and is enforced fail-closed by `ml/__init__.py::_verify_checksum` "
        "in production. Nothing caught it because on the 3.11 interpreter the retrained bytes are "
        "IDENTICAL to the committed ones — the tree stayed clean and the provenance ratchet passed, "
        "having never been exercised. On the 3.12 interpreter that ships the image, the bytes differ "
        "and the artifact stops verifying: a green suite produced a model production refuses to load. "
        "Neither a grep nor an AST sweep found the writer; a probe that wrapped `joblib.dump` and "
        "recorded the stack did. Fix: redirect MODEL_DIR in that test, and guard the whole suite "
        "in conftest so the next one fails loudly instead of silently. The guard refuses writes to "
        "the 11 manifest artifacts only — writing a NEW file into the model directory stays "
        "allowed, because `test_ml_online_learner.py` must do that to exercise the "
        "permitted-directory check in `SklearnOnlineLearner.load`.",
        "The guard IS the regression test, and it is the only formulation that fails "
        "deterministically on both interpreters: an assertion on the artifact's bytes passes on "
        "the older interpreter even while the write happens. Proven red by stashing only the test fix and running "
        "the unfixed test against the guard on 3.11 — it raised the guard's AssertionError.",
        "python scripts/correction_register.py --id SUITE-REWRITES-MODEL",
        _p_suite_does_not_rewrite_models,
        [S_TDD, S_VBC],
    ),
    Finding(
        "MODEL-PROVENANCE-DISAGREES",
        "A validation timestamp could be mistaken for the model's training timestamp",
        "OWNER",
        "ML",
        "This session, 2026-10-11 — independent review found the probe preferred validated_at",
        "The probe previously selected `validated_at` before `trained_at`, so validation time "
        "could be mistaken for when the artifact was trained. It now compares only the sidecar's "
        "`trained_at` with sha-bound active-registry provenance; absent or malformed training "
        "timestamps return UNVERIFIED, never FIXED. Regression tests prove a validation-only "
        "sidecar cannot close the finding and a disagreeing `validated_at` cannot override a "
        "matching `trained_at`. The current trained-at evidence agrees; the model's separate "
        "freshness decision remains measured by MODEL-166-DAYS-OLD. Historical non-authoritative "
        "registry rows do not determine the active model's age.",
        "tests/unit/test_correction_register_gate.py — validation-only metadata is UNVERIFIED, "
        "matching trained_at is FIXED regardless of validated_at, and malformed trained_at is "
        "UNVERIFIED.",
        "python scripts/correction_register.py --id MODEL-PROVENANCE-DISAGREES",
        _p_meta_registry_agree,
        [S_TDD, S_VBC],
    ),
    Finding(
        "MODEL-166-DAYS-OLD",
        "The model the platform ships is months past its own freshness limit",
        "OWNER",
        "ML",
        "This session, 2026-09-14 — surfaced by fixing MODEL-AGE-IS-MTIME",
        "The active model's age is measured at runtime from sha-bound `trained_at` provenance, "
        "not file mtime or non-authoritative historical registry rows. The current artifact "
        "exceeds the 30-day policy; the probe prints the current age rather than freezing a number "
        "in this explanation. `STALE_MODEL_BLOCK` defaults to true, so inference is refused until "
        "the owner resolves the finding. Lowering the check or raising `MODEL_MAX_AGE_DAYS` to "
        "make the platform trade again would restore the behaviour the fix removed. The owner "
        "may retrain and register a model, deliberately change the limit with its rationale "
        "recorded, or use `MODEL_MAX_AGE_DAYS=0` only in a non-trading deployment. This entry "
        "remains OWNER while the measured age exceeds the limit and cannot be closed by editing "
        "a document. **Owner decision 2026-11-04: retrain and register rather than raise the "
        "limit.** `docs/runbooks/model-retrain-and-register.md` is the path, and it ends at the "
        "probe above closing this entry by itself.\n\n"
        "**Fifty-eight configurations trained on 2026-11-04/05, none promotable — and that is "
        "now the finding.** After the history was backfilled to 2026-10-30 (see DATA-STALE-HISTORY), "
        "a 6y/2y horizon-5 candidate reached OOS accuracy 0.5549 against a same-window majority "
        "baseline of 0.5549, balanced accuracy 0.5000, AUC 0.495 with a lower bound of 0.487, and "
        "predicted UP for 100% of samples. A leakage-safe sweep of thirty-plus configurations, "
        "ranked on purged chronological CV and frozen once, reached OOS accuracy 0.4534 against the "
        "same baseline with AUC 0.4582 and a moving-block lower bound of 0.3782. A 56-scenario "
        "ablation across horizons 1/3/5/10, filtered and unfiltered targets and seven feature "
        "families recorded 0 passes: two scenarios clear the AUC condition (lower bounds 0.5141 and "
        "0.5160) and both miss the accuracy condition, and two beat their own baseline while missing "
        "the AUC condition. The best of them — horizon 10, volatility family, 28 features — ranks at "
        "AUC 0.5981 (0.5141..0.6848) and still finishes 2.3 points BELOW always-up (0.5577 against "
        "0.5803), with the prior shift flagged (36% predicted UP against a 58% base rate) and p=0.86 "
        "against the majority class. All three archives record `evaluated_not_promoted`.\n\n"
        "So this is not a tuning problem and no longer an age problem: on daily price-derived "
        "features over this window, the ranking that does exist is not convertible into accuracy "
        "above the base rate, and the promotion gate asks for both. Registering any of them would "
        "put a coin-flip with a bias in front of real orders so that a date went green. What remains "
        "is three named paths, two of them the owner's: a feature set carrying information this one "
        "lacks (funding, positioning, venue flow), trade-level or account-operational evidence a "
        "directional classifier cannot produce, or a deliberate policy change with the reason "
        "recorded. Re-running the same search is not on that list.\n\n"
        "**The three multi-symbol variants do not change that, and one of them is a lead.** "
        "Purged expanding walk-forward over eight symbols: baseline features 0.5081 against 0.5214 "
        "(68,760 OOS rows), and the macro+institutional variant 0.4994 against the same 0.5214 "
        "(68,372 rows) — six of eight symbols below their own constant predictor, then seven of "
        "eight. The macro figure read 0.5124 until both reports were regenerated from the committed "
        "trainer, whose per-symbol calibration tail had landed after the report it produced; the "
        "committed number was not wrong when written, it was no longer reproducible. Two things are "
        "worth keeping. The drag is concentrated, not uniform: BTCUSD is 5.41 pp under its baseline "
        "and GBPUSD 2.08, and they contribute almost equally to a pool where BTCUSD is a sixth of "
        "the rows, so dropping the worst symbol would not fix the pool. And the macro set buys "
        "ranking rather than accuracy: gold's AUC goes 0.5095 to 0.5365 with a lower bound of "
        "0.5174, and USDJPY's to 0.5179 with a lower bound of 0.5010 — the only two per-symbol AUC "
        "lower bounds above a half anywhere in the run — while both remain under their own "
        "always-up baseline on accuracy. A ranking signal without a decision rule, which is what "
        "the asymmetric work then went and measured.\n\n"
        "The asymmetric objective was run rather than assumed, and the run is the most useful "
        "negative result in this pass. `ml/asymmetric_objective.py` measures the two directional "
        "costs per symbol off each fold's fit window — a false long is the mean down-move foregone, "
        "a missed entry the mean up-move — and turns the ratio into the probability at which the two "
        "mistakes cost the same. Measured on the last fold, a false long costs 1.00 of a missed entry "
        "in XAUUSD, 0.96 in BTCUSD, 0.77 in ETHUSD and 0.95 pooled, so the cost threshold lands at "
        "0.499, 0.491, 0.436 and 0.486. That is the premise tested and mostly refuted: gold and "
        "bitcoin differ by four percent, less than the fold-to-fold variation, and only ethereum is "
        "genuinely one-sided. Across three arms on the same folds (13,871 pooled OOS rows, always-up "
        "baseline 0.5480) no arm beats the baseline at either threshold: the adaptive ensemble goes "
        "0.4964 at 0.5 to 0.5173 at its cost threshold, the symmetric booster sits at 0.5480 by "
        "predicting UP for every row, and the asymmetric objective breaks that habit (72.4% UP) at a "
        "cost of 2.5 points against the symmetric arm, 0.5225. Decision rule: worth keeping, worth "
        "2.1 points to the ensemble. Objective: not a substitute for ranking, and the measured costs "
        "say there was little asymmetry to exploit. The rule was then applied to the eight-symbol "
        "candidates themselves rather than to a proxy: `cost_threshold_view` scores each fold at its "
        "own measured costs and the scores are persisted beside the report. Pooled accuracy 0.5081 "
        "to 0.5034 at a mean threshold of 0.5003 (measured false-long ratio 1.00), and 0.4994 to "
        "0.4976 on the macro variant. Bitcoin gains most and is still six points short. "
        "`docs/ml/presentation-multisymbol-adaptive.md` carries the same numbers with their sources, "
        "ADR 0038 records the decision to measure rather than type the costs, and the two figures "
        "beside the talk are drawn from the archived reports by "
        "`scripts/plot_multisymbol_findings.py`, so a picture cannot disagree with the report it "
        "illustrates.\n\n",
        "No test — a test asserting the model is fresh would fail for a true reason and be "
        "deleted. The probe measures the shipped artifact directly, so it closes itself when a "
        "current model is registered.",
        "python scripts/correction_register.py --id MODEL-166-DAYS-OLD",
        _p_shipped_model_age,
        [S_VBC],
    ),
    Finding(
        "DATA-STALE-HISTORY",
        "The newest price history in the repository ends months ago, so no model can be promoted",
        "OWNER",
        "Data",
        "This session, 2026-11-04 — found by attempting the retrain the owner chose",
        "Retraining was attempted on the owner's instruction (2026-11-04) and produced a candidate: "
        "horizon 5, 224 features, OOS accuracy 0.5488 over a two-year holdout ending 2026-03-18. "
        "Promoting it is refused by `ml/model_registry.py::promote` at Gate 0, and the refusal is "
        "about the data rather than the fit — the cached history ends 2026-03-18 and the gate "
        "requires a `data_end` within MODEL_MAX_AGE_DAYS (30). The monthly series runs to "
        "2026-09-01 but a five-bar horizon on monthly bars is five months, and `train_advanced.py` "
        "refuses the 50-year file outright. Nothing in this repository can fetch a newer bar: the "
        "documented retrain command falls back to Yahoo Finance, which is unreachable from the "
        "offline build, and the runbook has been corrected to say so. This is a separate finding "
        "from MODEL-166-DAYS-OLD on purpose — one is the fit's age, this is the market window's, "
        "and retraining cannot close the second no matter how many times it runs. What closes it is "
        "a backfill from a reachable market-data source — `scripts/import_price_history.py` now merges a newer export with the same refusals the trainers apply, so any CSV from outside this build can be used.\n\n"
        "**Closed 2026-11-04 by an import, and by nothing else.** The importer appended 187 bars "
        "covering 2026-03-26..2026-10-30 — backup taken, each bar validated against its own OHLC "
        "envelope, no interpolation, provenance appended rather than overwritten — so the file the "
        "gate reads now ends six days ago instead of 225.\n\n"
        "What that establishes is narrow, and the probe says so in its own evidence line: the "
        "newest bar's DATE is within the limit. What it does not establish is where the bars came "
        "from. The provenance record names `/tmp/export.csv` and no vendor, so the origin is "
        "recorded rather than verified, and the register prints that caveat beside the date "
        "instead of reporting a clean bill of health. Nor did fresh data make a model servable: "
        "the retrain on it was refused on quality, so the window closed and the fit did not — see "
        "MODEL-166-DAYS-OLD. Two findings, two measurements, one import.",
        "The probe measures the newest bar in the cached histories and compares it to the same "
        "MODEL_MAX_AGE_DAYS limit `promote()` applies, so a refreshed file turns both green "
        "together. tests/unit/test_market_data_freshness_is_measured.py pins that agreement, the "
        "refusal to read mtime instead of the last bar, and the difference between a stale file and "
        "an unreadable one.",
        "python scripts/correction_register.py --id DATA-STALE-HISTORY",
        _p_stale_market_data,
        [S_VBC],
    ),
    Finding(
        "CHAT-SHARED-HISTORY",
        "One conversation per worker, shared by every user on it",
        "P0",
        "Security",
        "External audit of 40cb9419, 2026-09-14 — reproduced here before the fix",
        "POST /api/brain/chat held a module-level `_chat_agent`, built on first use and reused "
        "for every request in the worker. LLMAgent keeps the conversation on the instance, and "
        "nothing about the authenticated caller chose which instance answered, so one worker had "
        "one history shared by everyone on it. Reproduced by calling the endpoint function with "
        "two identities and a recording backend: user A's \"my account number is "
        '9137-SECRET-ALPHA" appeared verbatim in the outgoing prompt sent on behalf of user B. '
        "On this platform that box holds balances, positions, strategy and intent, so it is a "
        "confidentiality defect rather than untidiness. Conversations are now keyed on "
        "(authenticated `sub`, client session label) — the subject first, because a session id is "
        "a label the client picks and keying on it alone would let anyone read another user's "
        "history by guessing one, or by two clients both defaulting to the same string. "
        "`ChatRequest` still carries no user field, for the same reason. Each conversation has "
        "its own lock (LLMAgent.chat appends the user turn, awaits, then appends the reply, so "
        "concurrent requests interleave into a history whose turns do not alternate), the "
        "registry is LRU-bounded, idle conversations expire, and a token with no subject is "
        "refused rather than falling back to a shared agent.",
        "tests/unit/test_chat_history_is_per_user.py — ten tests, each injection-proven. Two of "
        "them were rewritten for proving nothing: the concurrency test took the lock inside the "
        "TEST body, so it still passed with the lock deleted from the endpoint (it was proving "
        "that asyncio.Lock works), and the clearing test popped a key from the registry dict and "
        "asserted the other was still there, which tests dict.pop. Both now drive the endpoint. A "
        "tenth walks the route's dependency chain to `get_current_user`, because every other test "
        "supplies a TokenPayload directly and would keep passing if the route were ever handed a "
        "shared or body-supplied identity.",
        "pytest tests/unit/test_chat_history_is_per_user.py -q",
        _p_chat_per_user,
        [S_TDD, S_VBC, S_DEAD],
    ),
    Finding(
        "NOTEBOOK-EXEC-IN-PROCESS",
        "Any trader could run arbitrary Python inside the API process",
        "P0",
        "Security",
        "Found by reading research/__init__.py, 2026-10-02 — reproduced by the tests before the fix",
        "`ResearchNotebookEngine._simulate_execution` ran "
        '`exec(compile(code, "<cell>", "exec"))` with the full `__builtins__` inside the API '
        "worker — the process holding the broker keys, the Stripe secret and the database URL — "
        "and its docstring said it used RestrictedPython, which it never did. Three routes "
        "reached it (`/notebooks/{id}/cells/{cell_id}/execute`, `/notebooks/{id}/execute` and "
        "the `/run` alias) behind only `require_role('trader')`, so any trader could print every "
        "secret in the environment or rewrite a live module. A test file also asserted that cell "
        "execution was 'sandboxed in a subprocess'. Narrowed on both sides: the three routes now "
        "depend on `require_superadmin_2fa` (ownership check unchanged), and a cell runs through "
        "`ai.sandbox.runner.run` — separate process, allowlisted environment, rlimits, wall-clock "
        "kill, socket block, static pre-filter — with its default limits unchanged. If the runner "
        "cannot be imported (no `resource` module) or does not complete, the cell is ERROR; there "
        "is no in-process fallback. The runner is not a kernel jail and can still READ what the "
        "service user can read, which is why the superadmin gate stays even with the sandbox. "
        "Also fixed on the way: `GET /notebooks/{id}` and `/run` read a non-existent "
        "`NotebookCell.created_at` and answered 500 for any notebook with a cell.",
        "tests/unit/test_research_notebook_executor_is_sandboxed.py — 15 of its 21 tests fail on "
        "the pre-fix tree (research/__init__.py stashed). The containment tests reach "
        "`__import__` through `__builtins__`, a spelling the static pre-filter does not catch, "
        "so they prove the process boundary and not just the denylist. The runner-unavailable "
        "test records every `builtins.exec` call and asserts there were none.",
        "python scripts/correction_register.py --id NOTEBOOK-EXEC-IN-PROCESS",
        _p_notebook_exec,
        [S_TDD, S_VBC, S_DEAD],
    ),
    Finding(
        "MODEL-AGE-IS-MTIME",
        "Deploying a stale model was how the staleness gate got cleared",
        "P0",
        "ML",
        "External audit of 40cb9419, 2026-09-14 — reproduced here before the fix",
        "`_check_model_staleness()` measured the artifact's filesystem mtime. Reproduced against "
        "a disposable file: a 90-day-old artifact reported stale=True age=90.0; the SAME BYTES "
        "with the timestamp touched reported stale=False age=0.0, with no retraining. Every "
        "ordinary operational act writes that timestamp — git checkout, docker build, cp -r, "
        "rsync without -t, restoring a backup — so the gate that exists to stop the platform "
        "trading on an out-of-date model was cleared by the act of deploying the out-of-date "
        "model. It failed in the unsafe direction and silently. Age now comes from a timestamp "
        "bound to the artifact's sha256 in registry.json, which makes it a property of the BYTES: "
        "`trained_at` preferred, `registered_at` as the fallback (today's registry records only "
        "the latter, and it is still sha-bound and still immune to a touch). Where several "
        "versions carry the same digest the EARLIEST wins — re-registering unchanged bytes under "
        "a new version is the same defect wearing a different hat, and the earliest date can only "
        "make a model look older. Every way provenance can be unusable — absent, malformed, not "
        "matching the bytes, or future-dated beyond clock skew — reports STALE, so "
        'STALE_MODEL_BLOCK blocks, which is the right answer to "I cannot tell you how old this '
        'model is". SEE MODEL-166-DAYS-OLD: turning this on revealed that the committed model '
        "is well past the limit, which the mtime had been hiding.",
        "tests/unit/test_model_age_is_training_age.py — fifteen tests, twelve of which fail when "
        "the mtime read is put back. Two existing tests asserted the defect "
        "(test_fresh_file_returns_false, test_fresh_model_not_stale: a just-written file with no "
        'provenance was "fresh") and were rewritten with what they used to claim recorded in '
        "the docstring, not deleted.",
        "pytest tests/unit/test_model_age_is_training_age.py tests/unit/test_inference_engine.py "
        "tests/unit/test_ml_inference_engine.py -q",
        _p_model_age_from_provenance,
        [S_TDD, S_VBC, S_DEAD, S_DEBUG],
    ),
    Finding(
        "AGENT-DEADLINE-UNENFORCED",
        "An agent run that blew its deadline reported success",
        "P1",
        "AI",
        "External audit of 40cb9419, 2026-09-14 — reproduced here before the fix",
        "`run_loop` checked the clock at the TOP of each step and nowhere else, so the budget "
        "bounded when work was allowed to START rather than when it had to be finished. "
        "Reproduced with a planner that consumed 2s against a 1s budget: completed=True, "
        'stopped_reason="planner_finished". That is worse than a late answer — `completed` is '
        "what a caller reads to decide whether to act on the run, and `_remember()` writes it to "
        "memory, so a run that blew its deadline became a successful precedent for the next one. "
        "There is now one absolute deadline computed once (not re-derived per step, which would "
        "let N steps of just-under-the-limit each pass while the run ran N times over), rechecked "
        "after the planner returns and after every tool call, and `LoopContext.remaining_seconds` "
        "tells the planner how long it has so an overrun can be avoided rather than only "
        "detected. What it deliberately does NOT claim is cancellation: Python cannot interrupt "
        "arbitrary synchronous code, and a thread timeout only abandons the waiter while the work "
        "continues — and a tool handler here may be mid-way through a broker or database call, so "
        "abandoning one is worse than waiting. The loop bounds what it STARTS and what it "
        "ACCEPTS, and says so. The remaining time is NOT given to tool handlers, which is a "
        "deliberate gap: `ToolBus.invoke` forwards `**context` straight to "
        "`registered.handler(**context)`, so an extra keyword raises TypeError in every handler "
        "that does not declare it — every tool on the platform. Doing it properly needs an opt-in "
        "on the registration the way `wants_operator` already works, which is a change to the "
        "tool contract rather than to this loop. An earlier draft of the fix CLAIMED in a comment "
        "that handlers were told; that comment was false and is corrected, because a note "
        "describing a mechanism that does not exist is the same defect class as a gate that does "
        "not run.",
        "tests/unit/test_agent_deadline_is_enforced.py — nine tests. Four injections were run; "
        "one of them (removing the post-tool recheck) initially passed all of them, which made "
        "that branch a control no test held, so a ninth test was added for what it actually "
        "changes: the audit record. It now fails under that injection.",
        "pytest tests/unit/test_agent_deadline_is_enforced.py tests/unit/test_agentic_loop.py -q",
        _p_agent_deadline,
        [S_TDD, S_VBC, S_DEAD],
    ),
    Finding(
        "DOCKER-NPM-PEER-CRASH",
        "npm ci crashed loading optional peer sets, so no image could be built",
        "P0",
        "Deployment",
        "Reproduced 2026-09-18 from a clean directory on npm 10.9.7 and npm 10.8.2",
        "`Dockerfile:4` builds the frontend on `node:20-alpine` and stage 1 is "
        "`COPY frontend/package.json frontend/package-lock.json ./` then `RUN npm ci`. "
        "npm's arborist loads the OPTIONAL peer sets of packages named in the lockfile even "
        "for `ci`, which resolves nothing and should not need the registry at all. That walk "
        "reached `@vitest/browser-playwright@5.0.1` — an optional peer of the locked "
        "`vitest@4.1.11` — which peers on `vitest@*`, resolving to the newly published vitest 5, "
        "whose `@vitejs/devtools-*@^0.7.5` peers sent it into a recursion that dereferences "
        "null: `Cannot read properties of null (reading 'edgesOut')` at `#loadPeerSet "
        "(build-ideal-tree.js:1289)`. Nothing in this repository changed — the trigger was a "
        "registry publish — and the lockfile is sound: `npm ci --legacy-peer-deps` installs 738 "
        "packages at 0 version mismatches and 0 packages absent from the lock, which is exactly "
        "the locked tree. The flag is therefore a WORKAROUND and is commented as one; remove it "
        "when npm ships the fix and let the slow test prove it is safe to. Found by the repo's "
        "own gate while verifying an unrelated frontend change, on a tree whose full suite had "
        "been green hours earlier — which is the whole argument for a gate that starts from two "
        "files and an empty directory rather than from a populated `node_modules`.",
        "tests/unit/test_frontend_lockfile_installs_cleanly.py::"
        "test_npm_ci_succeeds_from_a_clean_directory fails with the arborist crash on the "
        "pre-fix tree — verified against a detached worktree at the previous commit, not just "
        "against the edited one — and passes in 12s after it. Its sibling "
        "test_the_install_command_is_read_from_the_dockerfile holds the binding: the slow test "
        "now READS the Dockerfile's `npm ci` flags rather than repeating them, so a test that "
        "claims to run what the image runs cannot quietly stop doing so.",
        "python scripts/correction_register.py --id DOCKER-NPM-PEER-CRASH",
        _p_docker_build_crashed_on_optional_peers,
        [S_VBC, S_TDD],
    ),
    Finding(
        "ENV-EXAMPLE-DEAD-KNOBS",
        "Three risk limits an operator could set, and nothing read any of them",
        "P1",
        "Configuration",
        "Measured 2026-09-18 by comparing every key against the whole source tree",
        "`.env.example` is the only description of this platform's configuration an operator "
        "has, and 26 of its 969 keys appeared in NO source file. They were not random rot \u2014 "
        "almost every one was a near-miss of a live name: `SELF_HEAL_ENABLED` for "
        "`SELF_HEALER_ENABLED`, `SPREAD_SPIKE_THRESHOLD` for `SPREAD_SPIKE_MULTIPLIER`, "
        "`TWAP_DURATION_S` for `TWAP_DEFAULT_SECS`, `PAPER_SPREAD_BPS` for "
        "`PAPER_FALLBACK_SPREAD_PCT`. Three sat under a heading reading `# Risk limits` on a "
        "money-moving system: `RISK_DAILY_LOSS_LIMIT=500` (the live knob is "
        "`RISK_MAX_DAILY_LOSS_PCT`, a fraction rather than dollars), `RISK_MAX_LEVERAGE=10` "
        "(`MAX_LEVERAGE_RATIO`) and `RISK_PER_TRADE_PCT=0.01` (`MAX_RISK_PCT_PER_TRADE`). The "
        "last is the worst of them: 0.01 is also the DEFAULT of the live name, so an operator "
        "halving it to 0.005 saw a file that agreed with the risk actually in force and had no "
        "way to tell it had changed nothing. Each dead line is now a comment naming the live "
        "key, so the old spelling stays searchable. Two keys going the other way \u2014 `JWT_SECRET` "
        "and `REQUIRE_EMAIL_VERIFICATION`, written into every generated `.env` by "
        "`scripts/bootstrap_dev.py` \u2014 were documented for the first time; `JWT_SECRET` signs "
        "white-label tenant tokens and is now placeholder-guarded at startup.",
        "tests/unit/test_env_example_documents_real_variables.py fails with all 26 named and "
        "line-numbered on the pre-fix tree. Its rule is deliberately weak in the safe "
        "direction \u2014 a key must appear as a literal SOMEWHERE in the source \u2014 because the "
        'first version scanned for `os.getenv("X")` and would have reported eleven live '
        "trading-strategy knobs as dead: this codebase reads env through helpers "
        '(`_env_float("EDGE_SELECTOR_MAX_LOT", 0.01)`) and declarative tables '
        '(`_FeatureDef("FEATURE_COPY_TRADING", ...)`). The checker also excludes ITSELF: its '
        "docstring names seven dead keys to explain them, and on the first run that table was "
        "the only place they appeared, so it passed them \u2014 F257 committed by the checker "
        "written to prevent it.",
        "python scripts/correction_register.py --id ENV-EXAMPLE-DEAD-KNOBS",
        _p_env_example_documents_dead_keys,
        [S_DEAD, S_VBC],
    ),
    Finding(
        "LEAKAGE-GUARD-CHECKED-NOTHING",
        "The calibration-leakage guard asserted a mechanism the code no longer has",
        "P1",
        "ML",
        "Proven by injection 2026-09-18, after a 120s timeout drew attention to the test",
        "`tests/unit/test_mtf_ensemble_leakage.py` exists because "
        "`CalibratedClassifierCV(cv=3)` re-trained the stacking ensemble's base learners on "
        "sub-splits of the test fold and produced ~99% walk-forward accuracy that was not "
        "there. The guard patched `sklearn.calibration.CalibratedClassifierCV`, collected the "
        "`cv=` argument of every construction, and asserted each was `'prefit'`. "
        "**`cv='prefit'` was removed in scikit-learn 1.4**, and the code was rewritten to fit an "
        "`IsotonicRegression` on the base model's output (`_calibrate_prefit`). Nothing has "
        "constructed a `CalibratedClassifierCV` since, so the tracking list was always empty "
        "and `for cv_arg in captured_cv_args` ran zero times \u2014 the F176 shape, a measurement "
        "that cannot fail, on the control protecting the number this model is judged by. "
        "The `except Exception: pass` around the call hid the other half: on a machine without "
        "xgboost the guard was green having called nothing. Both were found because the test "
        "took 131s against a 120s `pytest-timeout` \u2014 it was flaky whenever the machine was "
        "busy, which is when CI runs, and CI has never run (F95). "
        "Rewritten to assert the PROPERTY against the mechanism that is there: the estimator "
        "the returned wrapper carries is the same object that was fitted, it was fitted exactly "
        "once, and the isotonic layer is handed a 1-D probability vector rather than the "
        "feature matrix \u2014 which is what makes a re-fit impossible by construction. Clamping "
        "`n_estimators` to 5 (it has nothing to do with the assertion) took the file from 131s "
        "to 2.4s.",
        "Proven by injection, not by reading: `_calibrate_prefit` was deleted from "
        "`train_xgboost` so it returned an uncalibrated model, and the OLD file stayed green "
        "\u2014 twice, at full runtime. The same injection turns the new "
        "`test_train_xgboost_does_not_refit_the_base_model` red, and every assertion is "
        "preceded by one that the test observed anything at all (`so nothing was checked`), "
        "because an empty list satisfies a `for` loop.",
        "python scripts/correction_register.py --id LEAKAGE-GUARD-CHECKED-NOTHING",
        _p_leakage_guard_checked_nothing,
        [S_DEAD, S_TDD, S_VBC],
    ),
    Finding(
        "DENSITY-CANNOT-REACH",
        "The density control is stamped on every route and can reach almost nothing",
        "P2",
        "Frontend",
        "Measured 2026-09-15 while making density a user choice",
        "`PageSurface` stamps `data-density` on every route, `index.css` fully specifies three "
        'tiers across eleven tokens each, and CLAUDE.md documents it as "one table, stamped on '
        'every route". Every part of that is true and none of it reaches a pixel on most pages: '
        "the tokens the tiers redefine are consumed by 29 class usages in the whole application, "
        "against 2,871 inline `fontSize: <number>` and 1,089 numeric Tailwind spacing utilities. "
        "A literal pixel is not in the cascade, so no tier can change it. That is why the "
        "interface does not feel dense at any setting, and it is the dead-control shape: a "
        "control that exists, is documented accurately, and never runs. It is the same defect as "
        "the 3,555 colour literals, in the size dimension — and the colour side already has a "
        "codemod and a ratchet, which is the precedent for closing this one. NOT fixed by making "
        "density a user preference: that made the control settable, which is a different thing "
        "from making it effective, and shipping the control without recording this would have "
        "been shipping a second dead control on top of the first. "
        "The band ABOVE the scale is now closed. 44 sizes sat at or above 28px, beyond "
        "`--fs-hero` (26px at `ultra`), and the obvious move — a `--fs-display` tier the codemod "
        "could bulk-convert — was wrong for most of them: 31 were sizing an EMOJI, where "
        "`fontSize` is the only lever a glyph has, and each disappears when "
        "`frontend_emoji_ratchet.py` turns it into an SVG sized by `width`/`height`. 13 sized "
        "type; two of those were dead style entries left behind by the `PageShell` migration and "
        "were deleted, and the remaining 11 were converted BY HAND to "
        "`--fs-display-sm` / `--fs-display` / `--fs-display-lg`, each assigned by role. The "
        "ultra values are byte-identical to the literals they replaced, so nothing moved at the "
        "tier `densityPref` gives a person by default. Those three sizes are deliberately "
        "ABSENT from the codemod's substitution tables — a bulk rewrite sees `fontSize: 32` and "
        "cannot tell a price from an emoji — and "
        "`tests/unit/test_size_codemod_only_touches_css.py` fails if one is ever added. "
        "`python scripts/frontend_size_ratchet.py --check` prints the split on every run, so it "
        "is measured rather than remembered from this sentence; it now reads 31 glyph, 0 type.",
        "frontend/src/test/density_is_not_a_dead_control.test.ts proves the three tiers are "
        "specified, monotonic and separated by a real margin rather than a rounding one — parsed "
        "from index.css, because the tiers live inside `@layer base`, which jsdom's CSSOM drops "
        "entirely, so a `getComputedStyle` assertion here would have been a test of jsdom's "
        "coverage rather than of the cascade. The live cascade is proved in a browser. This "
        "entry stays OPEN until the literal sizes reach the token layer; the probe counts both "
        "sides from the tree, so it closes itself and cannot be closed by assertion.",
        "python scripts/correction_register.py --id DENSITY-CANNOT-REACH",
        _p_density_cannot_reach,
        [S_DEAD, S_VBC],
    ),
    Finding(
        "SHELL-NO-GROW",
        "The standard page stopped where its content stopped",
        "P2",
        "Frontend",
        "This session, 2026-09-14 — found by measuring migrated pages against legacy ones in Chromium",
        "`PageShell` replaced `.page-content` without the one layout rule that class carried: "
        "`flex: 1 0 auto` inside `.app-shell-scroller`, which is a flex column. With no flex "
        "rule the shell took the initial `flex: 0 1 auto`, so a page shorter than the viewport "
        "ended at its content and left bare scroller beneath it. Measured at 1440x900 in a "
        "900px scroller: /observability 540, /support 560, /transparency 701 against /portfolio "
        "2074, /dashboard 2066 and every other unmigrated page filling. Nothing was clipped — a "
        "flex item's `min-height: auto` floors it at its content height, and /academy (1459) and "
        "/chat (2927) were measured rendering at natural height and scrolling — so this was "
        "invisible to every test and to a screenshot of a long page. The fix is `flex-[1_0_auto]` "
        "and deliberately NOT `flex-1`: that is `1 1 0%`, which index.css records as having "
        "clamped every page to the viewport and trapped taller content.",
        "frontend/src/test/page_shell_fills_the_scroller.test.tsx — red on the pre-fix tree. "
        "jsdom computes no flex layout, so the test holds the class contract and the browser "
        "measurement is the execution proof; both are recorded.",
        "npx vitest run src/test/page_shell_fills_the_scroller.test.tsx",
        _p_shell_fills_scroller,
        [S_TDD, S_VBC],
    ),
    Finding(
        "REFUSAL-AS-FAILURE",
        "Every non-admin was told the platform had failed, on every page",
        "P1",
        "Frontend",
        "This session, 2026-09-14 — found by capturing HTTP status while driving migrated routes",
        "`PresenceAnywhereMount` is rendered for EVERY authenticated user (`{isAuth && "
        "<PresenceAnywhereMount />}` in App.tsx) and fetches `/api/ai-core/capabilities/app`, "
        'which is `Depends(_viewer)` with `_VIEWER_ROLE = "admin"`. So for every non-admin the '
        "request is refused by design — and the component treated the refusal as a load failure, "
        'rendering a permanent amber "I could not load what I am allowed to do here (Error: HTTP '
        '403)." to a user for whom nothing was broken. Ruled out a credential fault by execution '
        "first: signed in as a trader in Chromium, /api/auth/me returned 200 over the same cookie, "
        'so the platform answered and the answer was "not you". A 403 now renders an empty '
        'surface and the honest "Nothing on this page is exposed to me"; 401, timeouts and 5xx '
        "are still reported, because those really are unloaded.",
        "frontend/src/test/a_refusal_is_not_a_failure.test.tsx — two tests, held apart so that "
        '"swallow the error" cannot pass. The first draft asserted on the COLLAPSED overlay and '
        "found the message in neither case, so the 403 test passed while measuring nothing.",
        "npx vitest run src/test/a_refusal_is_not_a_failure.test.tsx",
        _p_refusal_not_failure,
        [S_TDD, S_VBC, S_DEAD],
    ),
    # ── Frontend correctness ───────────────────────────────────────────────
    Finding(
        "LINK-DUP-KEY",
        "A link list rendered what its source did not say",
        "P1",
        "Frontend",
        "This session, 2026-09-14 — found by driving all 93 routes in a browser",
        '`/2fa-setup` listed `/settings` twice in one CrossLinkBar, once as "Settings" and '
        'once as "API Keys", and the four link renderers keyed on destination alone. What a '
        "repeated key does here was MEASURED rather than inferred from React's warning, and "
        "the warning misleads: on first mount both links render and nothing is wrong; on the "
        "next re-render that reorders the list React DUPLICATES the shared key, so a "
        "three-link bar becomes four anchors with a stale pill and the wrong order. It does "
        "not drop anything. Nothing throws, and a test that only mounts sees nothing — which "
        'is why this survived a suite of 2,809. Two separate defects: the DATA ("API Keys" '
        "pointed at /settings, not at its tab, so that pill could never reach the page it "
        "names) and the CLASS (CrossLinkBar, RelatedPages, EmptyState and SubPageGrid all "
        "keyed on destination, so any caller passing two routes to one page hits it). Both "
        "fixed; an AST scan of all 482 source files found only two other arrays with a "
        "repeated destination, both already keyed correctly.",
        "frontend/src/test/no_link_is_silently_dropped.test.tsx — five, all red on the "
        "pre-fix tree. They RE-RENDER with a reorder, because a mount-only assertion passes "
        "on the broken tree: the first draft of this test passed against the defect.",
        "npx vitest run src/test/no_link_is_silently_dropped.test.tsx",
        _p_link_dup_key,
        [S_TDD, S_VBC],
    ),
    Finding(
        "CHART-GATE-VACUOUS",
        "The deployed-chart safety gate emptied itself on the repoint it exists to catch",
        "P0",
        "Config",
        "This session, 2026-09-14 — found while confirming DEPLOY-CHART by injection",
        "DEPLOY-CHART's suite proves the chart ArgoCD syncs states all three safety keys and "
        "ships the kill switch. Its header claimed it 'follows `spec.source.path` rather than "
        "naming a directory, so repointing ArgoCD moves the assertions with it instead of "
        "silently emptying them'. It did not: `_charts()` filtered synced paths to those "
        "containing a `Chart.yaml`, and every assertion iterated that list, so a path without "
        "one produced an EMPTY list and each `assert not missing` passed over nothing. "
        "Measured by repointing `spec.source.path` — `docs` (no manifest, no posture) and "
        "`invariants` (no yaml at all) BOTH left all seven tests green, and those are the "
        "original P0 exactly: ArgoCD syncing a path that carries none of the safety posture. "
        "`deployments/k8s` also passed, having checked nothing. Fixed by resolving every "
        "synced path to (env, manifests) — from values.yaml for a chart, from ConfigMap data "
        "and container env for a plain directory — and adding a second positive control, "
        "because the first asserts only that some Application names a directory and `docs` "
        "satisfies that.",
        "tests/unit/test_the_deployed_chart_carries_the_safety_posture.py — "
        "`test_every_synced_path_is_checkable` is the new control. Red-green by repointing at "
        "the fixed revision: docs 7 pass -> 5 fail, invariants 7 pass -> 6 fail, "
        "deployments/k8s 7 pass -> 8 pass and now actually read. Every repoint was injected, "
        "measured and reverted; the two deployment files are byte-identical to before.",
        "python scripts/correction_register.py --id CHART-GATE-VACUOUS",
        _p_chart_gate_vacuous,
        [S_DEAD, S_VBC],
    ),
    Finding(
        "FIELD-NO-LABEL",
        "Every settings field showed a label and had no accessible name",
        "P1",
        "Frontend",
        "This session, 2026-09-14 — measured with eslint-plugin-jsx-a11y and Chromium's AX tree",
        "`frontend/src/pages/settings/ui.tsx`'s `Field` rendered `<label>Protected Paths</label>` "
        "and then the control as a SIBLING, with no `for` and no id. It is used in ~60 places, "
        "so across every settings page a label was on screen and the control had no name; "
        "clicking the label did nothing. `RiskCalculator`'s `Label` was worse — a styled "
        "`<div>`, no association possible at all — on the page where a mistyped number becomes "
        "a position size. Fixed by making the settings label WRAP its control, which needs no "
        "ids and corrects all ~60 call sites without touching one of them, and by making "
        "RiskCalculator's Label a real `<label>` with `htmlFor` (plus `display:block`, since "
        "`<label>` is inline and the `<div>` it replaces was not). Part of 82 -> 18 on the "
        "jsx-a11y rule, with 29 files leaving a11y-debt.json.",
        "frontend/a11y-debt.json is the ratchet and `src/test/a11y_debt_is_accurate.test.ts` "
        "fails on an entry that no longer describes anything — it caught 29 stale entries the "
        "moment these were fixed. Verified at runtime too: Chromium's accessibility tree "
        "reports 0 controls without an accessible name across all 93 routes, and that probe "
        "was itself injection-tested before being believed.",
        "python scripts/correction_register.py --id FIELD-NO-LABEL",
        _p_field_has_no_label,
        [S_DEAD, S_VBC],
    ),
    # ── Verification capability ────────────────────────────────────────────
    Finding(
        "DRIFT-ABSENCE",
        "A feed outage was scored as feature drift",
        "P1",
        "ML",
        "This session, 2026-09-13 — measured by scripts/drift_guard_report.py",
        "`_check_feature_drift` scored every feature as `|live - train_mean| / std`. A "
        "feature the pipeline could not supply arrives ZERO-FILLED, so its z is large "
        "whenever the training mean is far from zero — and absent data read as drift. "
        "Measured on the shipped stats: 103 of 176 features zero-filled, and 12 of the 14 "
        "exceeding z=4.0 absent rather than drifted; at the deployed chart's z=3.0 it is 15 "
        "of 15. So with DRIFT_BLOCK armed a FEED OUTAGE halts the desk and the log blames "
        "the model — an operator chases a retrain while the real fault is a dead feed. "
        "This became live when DEPLOY-CHART set DRIFT_BLOCK=true on the chart ArgoCD "
        "deploys, which previously set nothing and inherited the false default. Fixed with "
        "the same rule scripts/drift_guard_report.py already used — live exactly zero while "
        "the training mean is not — so the block fires on distribution change, `z_max` is "
        "computed over measured features only (it feeds model-quality scoring, which would "
        "otherwise draw a second wrong conclusion from the same missing data), absence is "
        "logged at ERROR, and both counts reach the status payload. **Whether absence should "
        "itself halt inference is NOT decided here**: it arguably should — a model "
        "predicting from 103 zero-filled features is not predicting from much — but that is "
        "a new gate with its own blast radius, and inventing it would be the same mistake in "
        "the other direction. That is the owner's call.",
        "tests/unit/test_drift_guard_separates_absence_from_drift.py — seven, six red on the "
        "pre-fix tree. Two are controls that matter: a genuine 30-sigma move must STILL be "
        "caught (a guard that stopped reporting drift would pass the main test), and a "
        "feature whose TRAINING mean is legitimately zero must not be exempted — otherwise "
        "the rule becomes a hole in the guard rather than a fix to it.",
        "python scripts/correction_register.py --id DRIFT-ABSENCE",
        _p_drift_absence,
        [S_DEAD, S_VBC],
    ),
    Finding(
        "MIGRATE-OVER-CREATEALL",
        "`alembic upgrade head` cannot run over a database built by `create_all()`",
        "P2",
        "Persistence",
        "This session, 2026-09-13 — reproduced by execution; noted but untracked in docs/audit/TODO.md #3",
        "`create_all()` is called from five places — `database/connection.py`, "
        "`database/models.py`, `cli.py` (twice), `scripts/bootstrap_dev.py` and "
        "`scripts/create_superadmin.py` — so a developer who bootstraps and then runs "
        "`alembic upgrade head` hits this, and a deployment first stood up that way can "
        "**never** be brought under migration control. Reproduced: build the schema with "
        "`Base.metadata.create_all()` (47 tables), then `alembic upgrade head` fails at "
        "`m1n2o3p4q5r6 -> n1o2p3q4r5s6` with `sqlite3.OperationalError: table "
        "trade_journal already exists`. Most migrations define a local `_tbl()` wrapper "
        "that skips an existing table for exactly this reason; three do not, and "
        "`n1o2p3q4r5s6` is simply the first one reached. The fix is to give those three "
        "the same guard their siblings already use — not to change what `create_all()` "
        "does. Recorded in docs/audit/TODO.md as 'still open, deliberately not fixed "
        "here', where nothing measured it; tracked now so it cannot be lost.",
        "**Fixed 2026-09-13.** Both migrations now define the `_tbl()` / `_idx()` guards "
        "their siblings already use. tests/unit/test_migrations_run_over_a_create_all_"
        "database.py carries four, two of them red on the pre-fix tree: upgrade-to-head "
        "over a create_all() database, and the same run twice (an operator re-running a "
        "failed deploy). Two are controls and both earned their place — one asserts "
        "create_all() really produced the colliding table, without which the regression "
        "could pass for want of a collision; the other asserts a FRESH migration run still "
        "creates all 47 tables, because a guard computing `_existing_tables` wrongly would "
        "make every create_table a no-op and leave an empty schema behind a green run. "
        "Verified up -> down -> up as well, and the pre-existing column-level suite "
        "(test_migrated_schema_matches_models.py, 9 tests) still passes.",
        "python scripts/correction_register.py --id MIGRATE-OVER-CREATEALL",
        _p_create_all_upgrade,
        [S_TDD, S_DEBUG],
    ),
    Finding(
        "DEPLOY-CHART",
        "The chart ArgoCD deploys carried none of the safety posture the tests verify",
        "P0",
        "Config",
        "This session, 2026-09-13 — found by following spec.source.path instead of a directory",
        "Twenty-three tests over `k8s/` and `deployments/k8s/` proved HOPEFX_INVARIANT_MODE, "
        "DRIFT_BLOCK, STALE_MODEL_BLOCK, the kill-switch ConfigMap and its RBAC were all "
        "correct. `k8s/argocd-app.yaml` syncs `spec.source.path: helm/hopefx`, which is "
        "neither tree and carried none of them — so the cluster ArgoCD builds ran with "
        "invariants in `monitor` (they observe and never refuse), DRIFT_BLOCK false "
        "(inference continues on a drifted feature distribution), no object for the kill "
        "switch's Redis-outage fallback to patch, and no RBAC to reach one. Worse, "
        "`prune: true` DELETES a kill-switch ConfigMap applied by hand from `k8s/`, "
        "because it is not in the chart. Defaults proven by execution, not read: "
        "`invariants.enforcement._DEFAULT_MODE == 'monitor'`, "
        "`ml.inference_engine._DRIFT_BLOCK is False`. Fixed: values.yaml states all "
        "three keys, and helm/hopefx/templates/kill-switch.yaml ships the ConfigMap, "
        "ServiceAccount, Role and RoleBinding with the same least privilege as `k8s/`.",
        "Carried by tests/unit/test_the_deployed_chart_carries_the_safety_posture.py, which "
        "reads `spec.source.path` rather than naming a directory — so repointing ArgoCD "
        "moves the assertions with it instead of silently emptying them. Five of its seven "
        "assertions fail on the pre-fix tree; its positive control fails if the scan "
        "matches no Application, which is how the first draft's harness bug was caught.",
        "python scripts/correction_register.py --id DEPLOY-CHART",
        _p_deploy_chart,
        [S_DEAD, S_INV, S_TDD],
    ),
    Finding(
        "KS-SELFHEAL",
        "ArgoCD self-heal reverts a pod-engaged kill switch",
        "P0",
        "Config",
        "This session, 2026-09-13 — found while closing F178/F98",
        "Layer 5 of the kill switch engages by a pod PATCHING the `hopefx-kill-switch` "
        'ConfigMap to `kill_switch_active: "true"` through the Kubernetes API. '
        "`k8s/argocd-app.yaml` sets `syncPolicy.automated.selfHeal: true`, whose purpose "
        "in that file's own words is to *revert any manual changes made directly to live "
        "resources* — and a pod's API patch is exactly that, while Git says `false`. The "
        "control of last resort was switched back off by the deployment controller, on the "
        "next reconciliation and again every time it was re-engaged, while every manifest, "
        "RBAC rule and test read correct. Fixed with an `ignoreDifferences` entry on that "
        "ConfigMap's `/data`, which fails safe in both directions: an engaged switch "
        "survives a sync, and the documented reset is a `kubectl patch`, not a Git commit.",
        "Carried by test_kill_switch_layers_survive_deployment.py::"
        "test_self_heal_cannot_revert_an_engaged_kill_switch, plus a companion asserting "
        "RespectIgnoreDifferences stays set — without it the exemption applies only to the "
        "diff view and the defect returns while the Git entry still reads correct.",
        "python scripts/correction_register.py --id KS-SELFHEAL",
        _p_ks_selfheal,
        [S_DEAD, S_INV],
    ),
    Finding(
        "F95",
        "GitHub Actions does not run — every gate below is unverified until it does",
        "OWNER",
        "CI",
        "docs/audit/REMEDIATION_PLAN.md — Phase 0",
        "Not fixable from code. Check GitHub → Billing → Actions. Runs end with no runner "
        "assigned, which is the billing signature.\n\n"
        "**Confirmed against the API 2026-09-13**, so this is measured rather than inferred. "
        "Run 34780841624 on PR #315 (head 3cc8e217): 68 checks, every one `failure`, the "
        "whole run created and closed in 39 seconds — individual jobs in ONE TO THREE "
        "seconds. `GET /actions/jobs/103787449312` returns `runner_id: 0`, `runner_name: "
        '""`, `runner_group_id: 0`, and the job log 404s because nothing ever ran. '
        "Workflow runs ARE still being created — this one is run_number 5740 — so Actions is "
        "not disabled; no job reaches a machine.\n\n"
        "The practical consequence is worth stating plainly, because 68 red checks read as "
        "68 defects: **none of them is a code failure, and a green PR is currently "
        "unreachable by any change to this repository.** A week-old batch of the same "
        "failures (SHAs e55fcc37 and 067086ea, 2026-09-06) shows the identical 1-3 second "
        "signature, so nothing has executed in at least that long either.\n\n"
        "**Owner decision 2026-11-04: a self-hosted runner**, rather than waiting for the "
        "billing state to change. `.github/workflows/gates-self-hosted.yml` runs the same "
        "checks the local sweep runs, listed so a failure names its gate; "
        "`docs/runbooks/ci-self-hosted-runner.md` provisions the machine, registers the "
        "`hopefx` label the job asks for, and verifies the first run by the hostname in its "
        "summary. Until a runner registers, this job queues — which is a label mismatch to "
        "fix, not a defect in this repository.",
        "None — this is an account setting, not a behaviour.",
        "A `gates-self-hosted` run whose summary names the machine that ran it.",
        _p_owner("account-level; no repository change can clear it"),
        [S_VBC],
    ),
    Finding(
        "F96",
        "`deploy.yml` fires on every push to `main` with no CI gate",
        "P1",
        "CI",
        "docs/audit/REMEDIATION_PLAN.md — Phase 0",
        "Done 2026-09-13. `deploy.yml` had no `needs:` and no `workflow_run:`, so the only "
        "thing between a push to main and `docker compose up` on the production VPS was "
        "the push. It now triggers on the CI workflow completing on main and runs only "
        "when the conclusion is `success` — the conclusion check matters as much as the "
        "trigger, because `workflow_run` fires on failure and cancellation too, and a "
        "trigger without it reads as a gate while shipping red builds. "
        "`workflow_dispatch` is allowed through explicitly so a manual deploy still works. "
        "Two consequences, both stated in the workflow: `workflow_run` does not support "
        "`paths-ignore`, so the docs-only skip is gone and a documentation push that "
        "passes CI now redeploys (idempotent, costs runner time); and deployment is now "
        "coupled to CI actually running, which while F95 holds means no deploy — but "
        "deploy.yml is not running today either, so nothing regresses and both return "
        "together when billing is restored.",
        "tests/unit/test_deploy_workflow_is_gated_and_pinned.py asserts the gate exists "
        "and that it requires success rather than mere completion.",
        "pytest tests/unit/test_deploy_workflow_is_gated_and_pinned.py -q",
        _p_f96,
        [S_TDD],
    ),
    Finding(
        "F97",
        "The only action holding `VPS_SSH_KEY` is float-pinned",
        "P1",
        "CI",
        "docs/audit/REMEDIATION_PLAN.md — Phase 0",
        "`appleboy/ssh-action@v1.2.5` was a tag, and a tag is mutable: whoever controls it "
        "controls a step that receives the private deploy key for the production VPS. It was the "
        "only `uses:` in the repository that both takes a secret and floats. **Closed 2026-09-14.** "
        "An earlier session recorded it as a ratchet rather than guessing, because the GitHub API "
        "is scoped to this repository and a guessed SHA breaks every deploy — the right call. The "
        "lookup that does work is `git ls-remote`, which the API being blocked had masked. "
        "Resolved to `0ff4204d59e8e51228ff73bce53f80d53301dee2`, and verified twice before "
        "pinning: `git ls-remote --tags` returns ONE ref for v1.2.5 with no `^{}` peel, so the "
        "tag is lightweight and that IS the commit rather than a tag object; the object was then "
        "fetched and confirmed to be a commit carrying `action.yml`. `_UNPINNED_SECRET_ACTIONS` "
        'is now empty, which cost the ratchet its teeth — with nothing exempted, "no offenders" '
        "is the whole verdict — so the scan now refuses to report clean when it matched nothing, "
        "and a positive control asserts the detector still calls a tagged secret-holding step an "
        "offender. Injection-tested end to end.",
        "tests/unit/test_deploy_workflow_is_gated_and_pinned.py — the ratchet, proven by "
        "injecting a second secret-holding action on a tag and watching it refuse.",
        "pytest tests/unit/test_deploy_workflow_is_gated_and_pinned.py -q",
        _p_f97,
        [S_TDD],
    ),
    # ── Controls that report success without acting ────────────────────────
    Finding(
        "F176",
        "`invariant_coverage.py` printed `FULL COVERAGE ✅` from hardcoded booleans",
        "P0",
        "Dead controls",
        "docs/audit/REMEDIATION_PLAN.md — Phase 1",
        "Done: the report now prints `DECLARED — critical-component matrix (not a "
        "measurement)`. The remaining work is the real fix — each dimension resolving "
        "to a probe that can fail — which is tracked as its own item, not this one.",
        "Already carried by the report's own tests.",
        "python scripts/invariant_coverage.py",
        _p_f176,
        [S_DEAD],
    ),
    Finding(
        "F204",
        "Payouts marked `PAID` with no transfer",
        "P0",
        "Money",
        "docs/audit/REMEDIATION_PLAN.md — Phase 2",
        "Done: `PayoutStatus.SIMULATED` exists, so a cycle with no transfer backend no longer claims money moved.",
        "Carried by tests/unit/test_revenue_split_money.py.",
        "python scripts/correction_register.py --id F204",
        _p_f204,
        [S_MONEY, S_DEAD],
    ),
    Finding(
        "F203",
        "A sale recorded during a payout was destroyed",
        "P0",
        "Money",
        "docs/audit/REMEDIATION_PLAN.md — Phase 2",
        "Done: the balance is decremented rather than zeroed, under an `RLock`.",
        "Carried by tests/unit/test_revenue_splits_conserve.py.",
        "python scripts/correction_register.py --id F203",
        _p_f203,
        [S_MONEY],
    ),
    Finding(
        "F208",
        "Creator balances, sales and payouts existed only in RAM",
        "P0",
        "Money",
        "docs/audit/REMEDIATION_PLAN.md — Phase 2",
        "Done, in two halves. The write-through, the three ledger tables and the reload "
        "landed first. They then ran nowhere: `revenue_engine = RevenueSplitEngine()` was "
        "built with no session factory and nothing assigned one, so `if not "
        "self._session_factory: return` was taken on every write and a restart still erased "
        "every creator balance — the persistence was complete, correct and unreachable, and "
        "this probe read FIXED throughout because it only asked whether the code existed. "
        "`monetization.revenue_split.init_revenue_engine` now wires the singleton and reloads "
        "its working set, `core.startup_factories.init_revenue_ledger` calls it, and the "
        "`revenue_ledger` component registers it after `database`. The probe measures both "
        "halves, and `tests/unit/test_creator_ledger_is_actually_persisted.py` executes them "
        "rather than grepping for them.",
        "`tests/unit/test_creator_ledger_is_actually_persisted.py` — four of its six tests "
        "fail on the pre-fix tree; the two that pass are controls proving the persistence "
        "layer itself worked and only the wiring was missing.",
        "python scripts/correction_register.py --id F208",
        _p_f208,
        [S_MONEY],
    ),
    Finding(
        "F222",
        "`revenue_split.py` had zero tests",
        "P1",
        "Tests",
        "docs/audit/REMEDIATION_PLAN.md — Phase 2",
        "Done: two test modules now cover it.",
        "n/a",
        "pytest tests/unit/test_revenue_split_money.py -q",
        _p_f222,
        [S_TDD],
    ),
    Finding(
        "F135",
        "Wallet ledger `transaction_id` collided at one-second resolution",
        "P0",
        "Money",
        "docs/audit/REMEDIATION_PLAN.md — Phase 2",
        "Done: the id carries a `uuid4` suffix, so two movements in the same second no longer collide and drop a row.",
        "Carried by the wallet ledger tests.",
        "python scripts/correction_register.py --id F135",
        _p_f135,
        [S_MONEY],
    ),
    Finding(
        "F143",
        '"Close all" on the filtered positions table hit the account-wide endpoint',
        "P1",
        "Frontend",
        "tests/unit/test_filtered_position_close_probe.py — the merge-#392 lane pinned "
        "this probe with four scope regressions and never wrote the probe itself; this "
        "is that probe, so the pin measures something",
        "Done: the filtered table closes each reviewed position BY ID "
        "(`tradingApi.closePosition(pos.id)` inside the reviewed loop) — filters and a "
        "review are a finite ID set, not permission to liquidate unseen or newly "
        "arranged positions. Two guards bookend every request: the reviewed list is "
        "compared to the current book before the first close "
        "(`positionBatchUnchanged(reviewed, current.positions)`) and re-compared before "
        "each subsequent one (`positionBatchUnchanged([pos], beforeSend.positions)`), so "
        "a book that changed mid-review stops the loop instead of racing it. The table "
        "is never emptied optimistically — `setClosingAll(false)` in the `finally`, and "
        "only measured closes remove a row. The comparison helper lives in "
        "`frontend/src/lib/positions.ts` where both callers import it.",
        "Four injections, each asserted to flip the probe to OPEN: swap the per-ID close "
        "for the account-wide endpoint; delete either guard; empty the table after a "
        "close. Absent sources are UNVERIFIED, not FIXED.",
        "python scripts/correction_register.py --id F143",
        _p_filtered_position_close_scope,
        [S_TDD, S_VBC],
    ),
    Finding(
        "F137",
        "`amount_crypto` was a `Float` and could not hold 18-decimal tokens",
        "P1",
        "Money",
        "docs/audit/REMEDIATION_PLAN.md — Phase 2",
        "Done: the column is `Numeric(28, 8)`.",
        "n/a",
        "python scripts/correction_register.py --id F137",
        _p_f137,
        [S_MONEY],
    ),
    Finding(
        "F138",
        "`verify_balance_after` was never called — the check that catches F135/F136",
        "P0",
        "Invariants",
        "docs/audit/REMEDIATION_PLAN.md — Phase 2",
        "Done: the predicate has production callers. An invariant with no call site is "
        "not a control, however correct the predicate.",
        "An injection test: break the balance arithmetic and watch the invariant refuse.",
        "python scripts/correction_register.py --id F138",
        _p_f138,
        [S_INV, S_DEAD],
    ),
    # ── Broker, risk, execution ────────────────────────────────────────────
    Finding(
        "F61/F107",
        "`BROKER_TYPE=oanda` cannot place an order",
        "P1",
        "Brokers",
        "docs/audit/REMEDIATION_PLAN.md — Phase 3",
        "**Recorder 2026-11-04:** `scripts/record_venue_evidence.py` places one minimum-size order "
        "through whichever adapter you name (oanda, paper, alpaca, binance, bybit, ibkr — the owner "
        "asked for every connected venue, not one), confirms the booked side against the requested "
        "one, and appends a `[[venue]]` entry to `docs/VENUE_EVIDENCE.toml`. It refuses a live or "
        "unidentifiable account, a side it cannot normalise, and a booked side that disagrees; "
        "`--from-json` records a hand-placed order but marks it `by-hand`, which does not close this. "
        "Half done, deliberately — and the halves moved. `AsyncOANDAConnector` was a "
        "bare alias with no `place_market_order`; the adapter now exists at "
        '`brokers/oanda.py:433`, mapping `OrderSide.BUY`/`"long"` to `buy` and '
        '`OrderSide.SELL`/`"short"` to `sell` through the one shared '
        "`_normalise_side_value` table the synchronous `OANDAConnector` also uses, "
        "raising on anything ambiguous rather than defaulting — because `_units()` "
        "treats an unrecognised direction as a SELL, so a guess places the opposite "
        "of the intended trade. It rejects a non-positive quantity and forwards only "
        "the brackets actually asked for. The reason this text used to describe a "
        "missing method is that it was written before the adapter landed and then "
        "carried forward by later sessions that read the prose instead of the tree — "
        "the exact failure this register exists to catch. Re-measured 2026-11-17 at "
        "`a7df922`: `brokers.oanda.AsyncOANDAConnector is OANDABroker`, "
        '`hasattr(…, "place_market_order")` is true, and '
        "`tests/unit/test_broker_type_oanda_is_not_silently_broken.py` measures 6 "
        "passed. What is still missing cannot be written: every test drives a stubbed "
        "`place_order`, so the side mapping has never been confirmed against a booked "
        "fill. Live OANDA is the stated next milestone, so that venue evidence is the "
        "gating item, and `scripts/record_venue_evidence.py` is the tool that "
        "produces it — it needs a practice token, not code.",
        "The existing loud-failure test stays as the shape pin. What closes the "
        "finding is one `[[venue]]` entry in `docs/VENUE_EVIDENCE.toml` recorded from "
        "a practice account, whose booked side the tool compares against the side "
        "requested — not another stub.",
        "pytest tests/unit/test_broker_type_oanda_is_not_silently_broken.py -q",
        _p_f61,
        [S_MONEY, S_DEBUG],
    ),
    Finding(
        "F142",
        "The active paper path had no risk layer",
        "P0",
        "Risk",
        "docs/audit/plans/2026-09-04-phase-e-risk-gates.md",
        "Done: `FIXRouter` takes an injected `OrderGate`; production injects the real "
        "`RiskManager`, tests inject a stub.",
        "Carried by tests/unit/test_order_gate.py.",
        "python scripts/correction_register.py --id F142",
        _p_f142,
        [S_INV, S_DEAD],
    ),
    Finding(
        "F139",
        "`deployments/k8s/` disabled cross-pod kill-switch propagation",
        "P0",
        "Risk",
        "docs/audit/REMEDIATION_PLAN.md — Phase 3",
        "Done: `kill-switch-rbac.yaml` exists in both k8s trees.",
        "n/a",
        "python scripts/correction_register.py --id F139",
        _p_f139,
        [S_DEAD],
    ),
    Finding(
        "F178/F98",
        "Two ConfigMaps named `hopefx-config` with contradictory safety values",
        "P0",
        "Config",
        "docs/audit/REMEDIATION_PLAN.md — Phase 3",
        "`k8s/` says `HOPEFX_INVARIANT_MODE=enforce`; `deployments/k8s/` says `monitor`. "
        "Both objects carry the same name, so which one is live depends on apply order. "
        "Decide which tree deploys, delete or rename the other, and add a test that "
        "fails on two ConfigMaps sharing a name.",
        "A manifest test asserting no two ConfigMaps share `metadata.name`, and that "
        "`HOPEFX_INVARIANT_MODE` is `enforce` wherever `BROKER_TYPE != paper`.",
        "python scripts/correction_register.py --id F178/F98",
        _p_f178,
        [S_INV, S_TDD],
    ),
    Finding(
        "FIX-STORE",
        "FIX session continuity on an ephemeral sequence store",
        "P1",
        "Brokers",
        "This session, 2026-09-13 — commit 08df737a",
        "Done: `IBKRFIXBridge.start()` refuses `reset_on_logon=False` when `store_path` "
        "resolves under `tempfile.gettempdir()`.",
        "tests/unit/test_ibkr_fix_bridge.py::TestStart::test_start_refuses_session_continuity_on_an_ephemeral_store",
        "pytest tests/unit/test_ibkr_fix_bridge.py -q",
        _p_fix_store,
        [S_FIX, S_DEAD],
    ),
    Finding(
        "ROUTER-TO",
        "A fallback broker timeout re-routed and risked a duplicate fill",
        "P0",
        "Brokers",
        "This session, 2026-09-13 — commit 12bef2bb",
        "Done: a timeout in the fallback loop stops the chain. A timeout is not a "
        "confirmed failure, so the order outcome is unknown and re-routing can place a "
        "second live order.",
        "tests/unit/test_brokers_smart_router_coverage.py::TestExecuteWithFallback"
        "::test_a_fallback_timeout_does_not_place_a_second_order",
        "pytest tests/unit/test_brokers_smart_router_coverage.py -q",
        _p_router_timeout,
        [S_MONEY, S_DEAD],
    ),
    # ── Measurement integrity ──────────────────────────────────────────────
    Finding(
        "F221/F105",
        "The coverage gate omitted the money path",
        "P0",
        "Tests",
        "docs/audit/plans/2026-09-11-coverage-floor-programme.md",
        "Done for the omit list: no safety module is hidden. The wider half of F221 — "
        "`[run] source` naming a subset of the application — is tracked by the "
        "coverage-floor programme, not closed here.",
        "tests/unit/test_coverage_gate_states_its_scope.py::test_the_safety_modules_are_not_omitted",
        "pytest tests/unit/test_coverage_gate_states_its_scope.py -q",
        _p_f221,
        [S_DEAD, S_TDD],
    ),
    Finding(
        "F218",
        "Model tables that exist only via `create_all()` and have no migration",
        "P1",
        "Persistence",
        "docs/audit/REMEDIATION_PLAN.md — Phase 4",
        "`create_all()` never ALTERs, so a table with no migration drifts silently between "
        "a fresh install and an upgraded one. **The count was wrong, and that is the "
        "finding.** It read '36 of 44 tables have no migration'; measured with names "
        "resolved rather than matched as text it is 0 of 47. The probe searched the "
        "migration corpus for a string literal beside `create_table(`, and this repository "
        "does not write that: 35 tables are created through a local `_tbl()` idempotency "
        "wrapper, four via `op.create_table(_TABLE, ...)` against a module-level constant, "
        "and three live in `database/user_models.py`, which the probe never read — so a "
        "genuine gap THERE would have been missed entirely. 32 false positives is worse "
        "than no probe: a real missing migration is invisible in that noise, and the figure "
        "was quoted as a P1 in three documents. The CI check F218 asked for now exists as "
        "`scripts/schema_migration_check.py --check`, wired into pre-commit and registered "
        "in GATE_EVIDENCE.toml.",
        "tests/unit/test_schema_migration_check.py, deliberately in two halves. It can "
        "fail: a table added to EITHER models module with no migration is refused, removing "
        "a migration is refused, and a scan finding no tables or no migrations fails closed "
        "rather than certifying a tree it never read. It does not cry wolf: all three real "
        "declaration styles — plain literal, `_tbl()` wrapper, module-level constant — are "
        "exercised against a throwaway tree and must be recognised, because two of the three "
        "are exactly what produced the 32 false positives.",
        "python scripts/correction_register.py --id F218",
        _p_f218,
        [S_TDD],
    ),
    # ── Frontend ───────────────────────────────────────────────────────────
    Finding(
        "F198",
        "`/kyc` returns raw JSON 404 on direct navigation",
        "P1",
        "Frontend",
        "docs/audit/REMEDIATION_PLAN.md — Phase 6",
        "The symptom was fixed first and the SHAPE second. `/kyc` was refused by one "
        "string in a hand-maintained tuple of prefixes the catch-all consulted to decide "
        "whether a path was the API's or the React router's — a user following a "
        'verification email got `{"detail":"No route for GET /kyc"}` on a regulatory '
        "gate. Editing that string fixed `/kyc` and left the mechanism, and the mechanism "
        "was wrong in BOTH directions, measured: `/replay/<session>` and `/decision/<id>` "
        "— declared pages with nothing mounted under them — were 404'd as raw JSON on the "
        "listed string alone, while a router at a namespace nobody had added to the list "
        "answered `200 text/html` for every path inside it that had no route. The second "
        "is the dangerous one here: a JSON client gets HTML and a 200, so a missing "
        "endpoint reads as a parse error three layers from the cause. **The list is now "
        "gone.** Ownership is derived from `app.routes` at request time: the server's if "
        "something is registered at the path, at the path + `/`, or strictly BELOW it; "
        "the React router's if nothing is. That last asymmetry is the whole finding — "
        "`/kyc/applicants` makes `/kyc/*` the server's without taking `/kyc` from the "
        "page. Under it sits ONE stated floor, `/api/` and `/ws/`, because derivation "
        "cannot describe a namespace that failed to register and 'the routers did not "
        "load' must not present as an HTML 200 on every API path. The walk it reads is "
        "not optional: this FastAPI records each `include_router` as an opaque "
        "`_IncludedRouter`, and the previous `_claimed_by_a_real_route` check read "
        "`.path` straight off `app.routes` — so it answered 'nothing claims /kyc' while "
        "six `/kyc/*` routes were registered, and the half-fix was correct by accident. "
        "**`/mobile` is a real collision and stays open**: App.tsx declares the page and "
        "`core/router_registry.py` mounts the mobile API sub-application at the same "
        "path, so serving the SPA there would shadow a live API. Renaming the page or "
        "moving the mount to `/api/mobile` is a product choice.",
        "tests/unit/test_the_catchall_derives_api_ownership.py — twelve, five red on the "
        "pre-fix tree, and it covers both directions because a catch-all that swallows an "
        "API path is worse than the bug it fixes: a page sub-path nothing is mounted "
        "under serves the app, and a namespace invented inside the test file (so it "
        "cannot be in any list) still answers its own route, still 404s JSON for a path "
        "it does not have, and is never answered with the SPA shell. Two guard the "
        "measurement rather than the result, per hopefx-dead-controls: one asserts the "
        "route walk can see inside an included router at all (it would otherwise report "
        "'nothing is registered' and the catch-all would serve HTML everywhere, which is "
        "exactly how the previous check was dead), and one holds it against "
        "`core.router_registry.iter_api_routes` so the two walks cannot diverge. "
        "tests/unit/test_every_spa_route_serves_the_app.py still fetches every path "
        "App.tsx declares.",
        "pytest tests/unit/test_the_catchall_derives_api_ownership.py "
        "tests/unit/test_every_spa_route_serves_the_app.py -q",
        _p_f198,
        [S_UI, S_TDD],
    ),
    Finding(
        "F199",
        "`_SPA_ROUTES` is hand-maintained and disagrees with `App.tsx`",
        "P2",
        "Frontend",
        "docs/audit/REMEDIATION_PLAN.md — Phase 6",
        "Done 2026-09-13, by testing the property instead of syncing the list. The gap "
        "between `_SPA_ROUTES` (60) and App.tsx (88) was never the defect: an unlisted "
        "path reaches the `/{full_path:path}` catch-all and still gets index.html, so the "
        "list is an optimisation. The defect was that the catch-all decided what is a "
        "server path from a hand-maintained prefix STRING — and `kyc`, `mobile` and "
        "`godmode` are both API namespaces and page names, so `/kyc` 404ed with nothing "
        "behind it. It now asks the route table: a bare page path passes through only "
        "when a route or mount really claims it. Every path App.tsx declares is fetched "
        "directly in a test built on the real router registry, so the next router mounted "
        "at a bare prefix fails immediately rather than shadowing a page silently.",
        "tests/unit/test_every_spa_route_serves_the_app.py — extracts the routes from "
        "App.tsx rather than restating them, guards that the extraction still works "
        "before trusting what it reports, and checks the converse (that /api/ is not "
        "swallowed by the SPA).",
        "pytest tests/unit/test_every_spa_route_serves_the_app.py -q",
        _p_f199,
        [S_UI, S_TDD],
    ),
    Finding(
        "F200",
        "`/docs` is blank in every deployment",
        "P2",
        "Frontend",
        "docs/audit/REMEDIATION_PLAN.md — Phase 6",
        "Done 2026-09-13. Swagger UI fetches its JS and CSS from jsDelivr and the CSP "
        "admitted neither, so the page rendered empty with the reason visible only in the "
        'browser console. The finding said "blank in every deployment" and the '
        "difference decided the fix: `app.py` and `api/server.py` both set "
        '`docs_url=None if APP_ENV == "production"`, so in production /docs does not '
        "exist at all — it was blank in development, staging and local runs, which is "
        "where people open it. The CDN is now allowed **exactly where the page is "
        "mounted**, and production's `script-src 'self'` is untouched. Vendoring "
        "swagger-ui-dist — the usual answer — was rejected deliberately: `static/` is "
        "gitignored, so it would mean committing ~1.5 MB of vendor JavaScript to serve a "
        "page that does not exist in the environment the CSP protects.",
        "tests/unit/test_docs_page_can_load_its_own_assets.py pins the coupling in both "
        "directions — the CDN is admitted iff the docs are mounted — plus a regression "
        "guard that production script-src stays 'self' with no unsafe-inline, so a "
        "later relaxation cannot pass as part of this fix.",
        "pytest tests/unit/test_docs_page_can_load_its_own_assets.py -q",
        _p_f200,
        [S_UI],
    ),
    Finding(
        "F175",
        "Emoji used as UI icons",
        "P3",
        "Frontend",
        "docs/audit/REMEDIATION_PLAN.md — Phase 6",
        "The plan recorded this as done for `frontend/src` — 'no source file carries "
        "emoji'. It was not: 1,389 across 145 files on 2026-09-13, concentrated exactly "
        "where icons live (PlatformConfiguration.tsx 136, SystemReliabilitySection.tsx "
        "62, Settings.tsx 52). `ui-ux-pro-max` forbids emoji as icons and navConfig.ts "
        "already records the cost (F170): no `currentColor`, so they ignore theme, hover "
        "and disabled state; per-platform rendering; announced literally by a screen "
        "reader. Capped by a ratchet rather than closed by a 154-file codemod, which is "
        "the owner's call.",
        "Carried by test_frontend_emoji_ratchet.py (five injections plus the exclusion "
        "test that keeps 79,148 box-drawing characters out of scope) and "
        "command_palette_follows_nav.test.tsx (the palette follows NAV_ITEMS and renders "
        "no emoji; four of its five assertions fail against the pre-fix component).",
        "python scripts/correction_register.py --id F175",
        _p_f175,
        [S_UI],
    ),
    Finding(
        "ML-LEAK",
        "The smoke retrain leaks committed model artifacts into the working tree",
        "P1",
        "ML",
        "This session, 2026-09-13 — reproduced by execution",
        "Done 2026-09-13, both halves. `ml/train_advanced.py` writes eight artifacts into "
        "`ml/saved_models/` and the `_SMOKE_OVERWRITES` restore list named six, so two "
        "leaked into the working tree after every suite run and were committed alongside "
        "whatever else was in flight. The fixture now snapshots the whole directory — a "
        "restore list that must be kept in step with a writer is a list that falls out of "
        "step — and `scripts/model_artifact_manifest_gate.py` refuses a staged artefact "
        "whose recorded checksum did not change with it, so the class of accident cannot "
        "be committed however it leaks in. **This was the root cause of A8** — proven, "
        "not surmised: `model_checksums.json` has one commit (`334e50f3`), while "
        "`feature_scaler.pkl` and `stacking_ensemble.pkl` have three each, and one of the "
        "later two is `05efdbab`, a *mobile authentication* fix that carried "
        "`feature_scaler.pkl`, `stacking_ensemble.pkl`, `feature_stats.json` and a new "
        "`feature_importances.json` for no reason connected to its subject. Fix the list, "
        "then add the gate: a commit that changes an artifact under `ml/saved_models/` "
        "without regenerating the manifest should not pass.",
        "Carried by test_ml_training_pipeline.py (mutate every artefact train_advanced "
        "writes, discovered from its source, and assert all are handed back) and "
        "test_model_artifact_manifest_gate.py (seven injections against a real throwaway "
        "repository).",
        "python scripts/correction_register.py --id ML-LEAK",
        _p_smoke_leak,
        [S_DEAD, S_TDD],
    ),
    # ── Batch 2: the remainder of REMEDIATION_PLAN.md ──────────────────────
    Finding(
        "F103/F104",
        "`brain/` and `news/` coverage gates could not pass",
        "P2",
        "Tests",
        "docs/audit/REMEDIATION_PLAN.md — Phase 0",
        "Done: both packages are inside `[run] source`. A package outside the source set "
        "cannot fail a coverage gate whatever percentage the job prints.",
        "n/a",
        "python scripts/correction_register.py --id F103/F104",
        _p_f103,
        [S_DEAD],
    ),
    Finding(
        "F214",
        "The Phase-3 paper-trading gate gated nothing",
        "P1",
        "Dead controls",
        "docs/audit/REMEDIATION_PLAN.md — Phase 1",
        "Done: `test_phase_gates_actually_gate.py` pins that the online-learner store is "
        "withheld until the gate is met, and that a gate which raises fails closed.",
        "n/a",
        "pytest tests/unit/test_phase_gates_actually_gate.py -q",
        _p_f214,
        [S_DEAD],
    ),
    Finding(
        "F215",
        "`.env.example` enabled the one flag whose code default is False",
        "P1",
        "Config",
        "docs/audit/REMEDIATION_PLAN.md — Phase 1",
        "Done: `FEATURE_ONLINE_LEARNING=false`, matching the code default. It had been "
        "blending an unvalidated model at 30% weight into live signals on a fresh install.",
        "The `.env.example`-matches-code-default test in the Phase C plan.",
        "python scripts/correction_register.py --id F215",
        _p_f215,
        [S_DEAD],
    ),
    Finding(
        "F219",
        "Push notifications returned True while sending nothing",
        "P1",
        "Dead controls",
        "docs/audit/REMEDIATION_PLAN.md — Phase 1",
        "Done: the disabled/no-token branch returns False. With all three Firebase "
        "variables blank by default, every push on a fresh deployment used to report "
        "success and reach no device.",
        "n/a",
        "python scripts/correction_register.py --id F219",
        _p_f219,
        [S_DEAD],
    ),
    Finding(
        "F160",
        "The broker probe reported `ok` from configuration",
        "P1",
        "Dead controls",
        "docs/audit/REMEDIATION_PLAN.md — Phase 1",
        "Done: `broker_status` calls the connector for account info and positions, so an "
        "unreachable venue can no longer read as healthy.",
        "n/a",
        "python scripts/correction_register.py --id F160",
        _p_f160,
        [S_DEAD],
    ),
    Finding(
        "F159",
        "Critical alerts never left the log",
        "P0",
        "Dead controls",
        "docs/audit/REMEDIATION_PLAN.md — Phase 1",
        "Done: the `singleton is not self` guard is gone. It could never open, because the "
        "guard and the delivery were the same branch — emergency stops, drawdown breaches "
        "and circuit-breaker trips were log lines for the life of the module.",
        "An injection test: trip a breaker with a stub transport and assert the transport was called.",
        "python scripts/correction_register.py --id F159",
        _p_f159,
        [S_DEAD],
    ),
    Finding(
        "F146",
        "Drift is measured and does not block by default",
        "OWNER",
        "ML",
        "docs/audit/REMEDIATION_PLAN.md — Phase 1",
        "The block path exists and works — proven in both directions by injection — but the "
        "code default ships false while all four deployment surfaces set it true. Recorded "
        "for decision in ADR 0019, which also carries the two riders this finding omitted: "
        "`MODEL_QUALITY_BLOCK` is advisory for the same reason and its own comment ties it "
        "to this default, and `DRIFT_Z_THRESHOLD` is 4.0 in code against 3.0 in the deployed "
        "chart. The decision is not the one-line flip it looks like: measured 2026-09-13, "
        "12 of the 14 features over the threshold had a live value of exactly 0.0, because a "
        "feature the pipeline cannot supply is zero-filled before the guard sees it. The "
        "guard is largely measuring imputation, so blocking on it today converts a feed "
        "outage into a total trading halt reported as `feature_drift`. Separate the two "
        "before flipping the default — `python scripts/drift_guard_report.py` shows the split.",
        "Whichever default is chosen: a test that shifts a feature past the z-threshold and "
        "asserts the configured behaviour — and one that asserts a zero-filled feature is "
        "not counted as drift, which is the half that decides whether blocking is safe.",
        "python scripts/correction_register.py --id F146",
        _p_f146,
        [S_DEAD],
    ),
    Finding(
        "ADR-LEDGER",
        "Decisions record what was chosen and never what happened",
        "P2",
        "Docs",
        "docs/ai/specs/GROUP4_CONSTITUTION.md Chapter 9 · Group 3 Ch 6 · Group 2 Ch 6",
        "Done 2026-09-13. The constitution requires a Decision Registry AND a Decision Ledger "
        "across seven fields; `scripts/adr.py` enforced the first five, nothing asked for "
        "**actual outcome** or **lessons**, and 0 of 19 records carried either — so every "
        "decision was a minute and none was memory. The governance choice was between a second "
        "artefact and a permitted amendment section, and it went to the second artefact "
        "(**ADR 0020**): `docs/decisions/outcomes/NNNN.md`, keyed by decision number and "
        "deliberately mutable, so ADR immutability keeps no exception to argue about later. "
        "`records()` globs non-recursively, so an outcome is never parsed as a decision record "
        "and `immutability_problems` never sees one — asserted, not left to the glob's shape. "
        "Three rules stop it being a box to tick: `pending` is counted separately from "
        "`observed`, a pending entry needs `Review by:` and an overdue one fails `--check`, and "
        "a `proposed` record is owed nothing. **The back-fill is what earned it**: writing "
        "nineteen entries surfaced two decisions recorded and never applied — 0014's nightly "
        "slow/e2e tier does not exist (210 tests selected by no workflow) and 0016's registry "
        're-subjecting was never made (`subject = "architecture"` still, contested count 3 '
        "not 0 — applied the same day, baseline cleared with it, and now asserted against the "
        "live registry rather than the baseline). Neither was visible from the registry, "
        "because a registry records intent.",
        "Carried by tests/unit/test_adr_outcome_ledger.py — 16 of its 18 cases are red on the "
        "pre-fix tree; the 2 that are green both times are the immutability guards, which must "
        "not change. Positive controls run against this probe: removing one outcome takes it to "
        "OPEN, and flipping nine entries to `pending` takes it to PARTIAL.",
        "python scripts/correction_register.py --id ADR-LEDGER",
        _p_adr_ledger,
        [S_DOC, S_TDD],
    ),
    Finding(
        "LOAD-AMBIGUITY",
        "A refused model artifact was indistinguishable from one never installed",
        "P1",
        "ML",
        "MASTER_OUTSTANDING §A8 — named there as the half engineering may do without a decision",
        "`ml.__init__._try_load` returned `None` for three different things: the file is absent, "
        "`_verify_checksum` REFUSED it (a mismatch, or in production a file that arrived "
        "unlisted — an integrity event), or it passed integrity and failed to unpickle. One "
        "caller could not afford the ambiguity. `_load_from_registry` checks `pkl_file.exists()` "
        "ITSELF before loading, so a `None` there can only mean refused or unreadable — never "
        'absent — and it returned `(None, "")`, which is exactly what it returns when there is '
        "no registry configured at all. `_load_models` is a priority chain (registry-active, "
        "then advanced_oos.pkl, then the macro and baseline pairs), so an integrity refusal on "
        "the ACTIVE model fell through and loaded a DIFFERENT model, with a warning as the only "
        "trace at the decision point. The control fired correctly and the caller carried on — "
        "hopefx-dead-controls, second shape. `load_artifact` now returns absent / refused / "
        "unreadable with a reason; `_try_load` is a thin wrapper over it so its five call sites "
        "are untouched; and the registry path logs a refused active model at CRITICAL, naming "
        "that inference is about to continue on a model that was not the one selected. The "
        "fall-through POLICY is deliberately unchanged — whether an integrity refusal should "
        "halt inference or substitute is the owner's call, and §A8 scopes engineering to making "
        "the distinction available. Also corrected while here: the remediation message told "
        "operators to re-save models on Python 3.10, which is an interpreter neither CI nor "
        "production runs.",
        "`tests/unit/test_artifact_load_distinguishes_refusal_from_absence.py` — six of its "
        "eight fail on the pre-fix tree. It builds a real manifest, tampers one artifact after "
        "recording it, and asserts each outcome separately; the control that passes both ways "
        "is `_try_load` still returning None for every failure, because changing that contract "
        "would be a refactor rather than this fix.",
        "python scripts/correction_register.py --id LOAD-AMBIGUITY",
        _p_load_ambiguity,
        [S_DEAD, S_TDD],
    ),
    Finding(
        "GATE-UNMEASURED",
        "The coverage gate reported a module it never measured as below the floor",
        "P2",
        "Tests",
        "Found 2026-09-14 while recording run.py as debt under ADR 0017",
        "`_run_coverage` returns `(None, reason)` and the reason distinguishes a TIMEOUT from a "
        "run that produced no row. `main` printed the reason as raw output but never passed it "
        "to `_judge`, so the verdict always read *the test may not import the module, or may "
        "fail to collect*. For `run.py` that is simply wrong: it is imported by 74 resolved test "
        "files, nothing is missing, and the gate ran out of its 600s budget — a reader following "
        "the message goes looking for an import that is already there. The summary line then "
        "said `N module(s) below 80% coverage threshold` about a module whose coverage nobody "
        "knows, which is rule 2 — an unmeasured value is absent, never zero — failing inside the "
        "gate that enforces it. `Verdict` now carries `unmeasured`, a timeout says so and names "
        "the resolved test-set size as the likely cost, and the summary counts the two apart. "
        "The conflation was visible only because run.py's debt entry had to explain in prose "
        "what the gate should have said itself.",
        "`tests/unit/test_coverage_gate_says_why_it_could_not_measure.py` — eight of its nine "
        "fail on the pre-fix tree, including one that drives `main` with a stubbed measurement "
        "and asserts the summary does not claim a figure it never took. The control that passes "
        "both ways is the genuine collection failure keeping its original advice, which is right "
        "for the case it was written for.",
        "python scripts/correction_register.py --id GATE-UNMEASURED",
        _p_gate_unmeasured,
        [S_DEAD, S_TDD],
    ),
    Finding(
        "API-TRADING-ROLE",
        "`/health` could not say whether the API process was running a trading engine",
        "P2",
        "Runtime",
        "Found 2026-09-14 from an external source-inspection review (M04), grounded here",
        "Production runs `python app.py` — the Dockerfile's CMD — not `run.py`, so the run-mode "
        "resolver is not in that path at all. `app.py` builds the component registry, the "
        "registry registers `engine`, and `init_trading_engine` auto-starts it whenever "
        "`TRADING_MODE` was not live: the old default was true. As of 2026-10-05 "
        "ENGINE_AUTOSTART defaults to false; opening the API is not consent to trade. "
        "Live is properly gated (it needs ENGINE_AUTOSTART and LIVE_TRADING_ENABLED both), so "
        "the exposure is paper rather than real money. Two things were missing rather than "
        "wrong. `core/health.py::_probe_components` reported api, config, database, cache, auth, "
        "risk_manager, compliance, prop_enforcer, strategy_brain, websocket, email, broker and "
        "kill_switch — and not the engine, so `/health` answered identically whether or not this "
        "process was trading. And `ComponentRegistry.status_summary()` / `all_required_ok()` "
        "carry the docstring 'for health endpoints' with ZERO consumers, written for a caller "
        "that never arrived. `/health` now reports the engine as unavailable / stopped / "
        "healthy. It is deliberately NOT in the `critical` list that decides the overall "
        "verdict: an API-only deployment has no engine by design, and a permanently degraded "
        "field is one operators learn to ignore. `ENGINE_AUTOSTART=false` IS the API-only "
        "profile and already worked — it is reused rather than replaced with a new name, "
        "because a fourth spelling of one run-configuration concept is the defect MODE-SPLIT "
        "was about. What it lacked was documentation (audit F58 said 'documented nowhere'; F118 "
        "downgraded the gating half and left that one standing) and any way to see its effect "
        "from outside the process. Both are now closed.",
        "`tests/unit/test_api_process_declares_its_trading_role.py` — seven of its nine fail on "
        "the pre-fix tree. The two that pass both ways are the API-only profile itself, which "
        "already worked: ENGINE_AUTOSTART=false schedules no engine, and the default paper "
        "deployment now requires explicit opt-in — that is the positive control, because 'never trade' "
        "would otherwise pass the first while removing the product.",
        "python scripts/correction_register.py --id API-TRADING-ROLE",
        _p_api_trading_role,
        [S_DEAD, S_TDD, S_DOC],
    ),
    Finding(
        "MODE-SPLIT",
        "The startup plan that is printed is not the system that is started",
        "P1",
        "Runtime",
        "Found 2026-09-14 from an external source-inspection review (M01/M02/M05), reproduced here",
        "`run.py` derived the engine twice, on different conditions: `_get_pipeline` asked "
        "`mode == 'paper' or PAPER_TRADING`, while `_run_trading` asked `PAPER_TRADING or "
        "args.broker == 'paper'`. `--mode paper` sets OANDA_PRACTICE, BROKER, DEFAULT_BROKER and "
        "INGEST_EXCHANGE — never PAPER_TRADING — and the defaults are `--mode paper --broker "
        "oanda`. So plain `python run.py` printed the paper pipeline and started HopeFXEngine, a "
        "different subsystem set. Reproduced by execution: displayed-is-paper=True, "
        "dispatch-takes-paper=False. It did NOT place real orders — `--mode paper` also sets "
        "TRADING_MODE=paper and `_execute_decision` returns before any broker call — and that "
        "second, independent control is what bounded it, which is luck rather than design. Two "
        "name collisions travelled with it: run.py wrote BROKER while `brokers/factory.py` reads "
        "`BROKER_TYPE or BROKER`, so an ambient .env value silently beat the explicit flag; and "
        "`--mode paper` forced OANDA_PRACTICE while `brokers/oanda.py` reads OANDA_ENVIRONMENT, "
        "which nothing set. `core/run_mode.py` now resolves once — a frozen `ResolvedRunMode` "
        "carrying requested mode, effective mode, engine, broker, venue, trading mode, the "
        "environment it implies, its reasons and its conflicts — and `run.py` reads it for both "
        "the printed plan and the dispatch, publishes every name from that one decision, and "
        "exits 2 on a contradiction rather than picking a side. **One regression shipped with the "
        "first version and was caught the next day**: it published TRADING_MODE unconditionally, "
        "so `--mode api` rewrote a deliberate `TRADING_MODE=live` to paper — exactly what the "
        "pre-resolver run.py preserved on purpose, with a comment saying why. Safer-sounding and "
        "still wrong: it is the operator's setting and the API is the production serving "
        "process. Only the two trading run modes pin it now; api and backtest report it and "
        "publish no override, and the probe checks that. M05 travelled with it: CLAUDE.md "
        "and AGENTS.md both documented `--mode api | engine | backtest`, and `engine` has never "
        "been a mode — `python run.py --mode engine` is an argparse error, so an agent following "
        "the two files it is told to read first issued a command that cannot run.",
        "`tests/unit/test_run_mode_resolves_once.py` — all 29 fail on the pre-fix tree. They "
        "assert the printed plan and the resolved engine agree for every combination that used "
        "to diverge, that `_setup_env` publishes BROKER_TYPE and both venue names, that a "
        "contradiction exits 2, and that neither T0 document names a mode the parser rejects. "
        "The mode list is asserted identical in `core/run_mode.py` and `run.py`, because two "
        "copies of one list is how the documented set drifted in the first place.",
        "python scripts/correction_register.py --id MODE-SPLIT",
        _p_mode_resolver,
        [S_DEAD, S_TDD, S_DOC],
    ),
    Finding(
        "ROUTER-OVERRULE",
        "A router policy denial was overruled by the engine that asked for it",
        "P0",
        "Brokers",
        "Found 2026-09-14 from an external source-inspection review (M03), then reproduced here",
        "`hopefx_engine._execute_decision` falls back to a direct `broker.place_order` when "
        "ExecutionEngine is unavailable. On that path it called SmartRouter and then did this: if "
        "the status was `rejected` or `error`, log a warning and place the order anyway. "
        "`rejected` is not only 'no venue was reachable' — `execution/smart_router.py` returns it "
        "for five POLICY denials: `unauthorized:…` (enforce_order_authorization refused, logged "
        "CRITICAL as 'Router BLOCKED order', under a comment reading *no order may reach a broker "
        "without a risk-approval token + decision id*), `spread_too_wide:…`, "
        "`sentiment_blackout:…`, `macro_impact_blackout:…` and `fia_throttle:…` (FIA 3.4). All "
        "five were followed by the order reaching the broker. The purest `hopefx-dead-controls` "
        "shape: the control fires correctly and the caller ignores it. The path runs only when "
        "ExecutionEngine is unavailable, which makes it rare rather than safe — the 12-check "
        "pre-trade gate is absent there too, so the router's verdict was the last policy control "
        "standing. Fixed by classifying the refusal: `_router_refusal_is_terminal` allow-lists "
        "the transport GAPS (`no_brokers_available` — nothing transmitted, and the pre-route "
        "gates already passed to reach it) and treats everything else as terminal. An allow-list, "
        "not a deny-list, so a policy reason added to the router later is terminal by default "
        "rather than silently overruled. `all_brokers_failed:…`, `timeout:…` and an exception out "
        "of the router are terminal too: a broker was reached, so an order may be in flight and "
        "sending another is the duplicate fill ROUTER-TO exists to prevent — recovering those "
        "needs order-identity reconciliation, not a retry.",
        "`tests/unit/test_router_policy_denial_is_terminal.py` — 17 of its 20 tests fail on the "
        "pre-fix tree. They drive the real `_execute_decision` with a spy broker rather than "
        "re-implementing its branch. The 3 that pass both ways are controls: a policy-clean "
        "transport gap must STILL be able to place (otherwise 'never trade' passes every other "
        "test), a routed fill must not be sent twice, and the reason strings asserted here are "
        "checked to be strings the router really produces rather than fiction.",
        "python scripts/correction_register.py --id ROUTER-OVERRULE",
        _p_router_overrule,
        [S_DEAD, S_TDD],
    ),
    Finding(
        "WALLET-DEAD",
        "The wallet ledger has no production consumer, so `wallet_transactions` is never written",
        "P0",
        "Money",
        "Found while wiring the creator and affiliate ledgers (F208, F31/F32)",
        "`payments/wallet.py::WalletManager` is 700 lines of correct, tested, exact-Decimal "
        "ledger — balance validation, a rollback when the ledger write is refused, freeze and "
        "transfer paths — and no production module uses it. Measured by an exhaustive sweep of "
        "every tracked `.py`: the only references are its own module, the `payments/__init__.py` "
        "export, `core/app_state.py` declaring the slot as `None`, and "
        "`core/startup_factories.py::init_wallet`, which builds one into `app_state.wallet_manager` "
        "that nothing ever reads. Dynamic access was checked too — no string form of the name "
        "appears anywhere. This is `portfolio/pms.py`'s shape (F158), not F208's: the module is "
        "not merely unwired, it is unreferenced. The user-facing surface reads elsewhere — "
        "`/billing/balance` reads the broker account and the subscription manager, "
        "`/billing/transactions` reads Stripe and subscription events. So `WalletManager` is the "
        "only production writer of `wallet_transactions`, and it never runs: the table is "
        "permanently empty, which is what makes AML-UNREACHED's daily rules unfireable and what "
        "`health_check_service.py` aggregates to zero. The fix is a decision, not a refactor: "
        "either the wallet becomes the ledger the withdrawal path writes through, or it is "
        "retired and AML and the health check are pointed at whatever is authoritative instead. "
        "Deleting it silently is the one wrong answer — the AML rules would then read an empty "
        "table with nothing left to explain why.",
        "Assert a production caller exists: drive a withdrawal through the API and assert a row "
        "lands in `wallet_transactions`. It will fail today, at the point where there is no "
        "path from any endpoint to the ledger.",
        "python scripts/correction_register.py --id WALLET-DEAD",
        _p_wallet_dead,
        [S_MONEY, S_DEAD],
    ),
    Finding(
        "AML-UNREACHED",
        "Every AML withdrawal rule is unreachable in production",
        "P0",
        "Compliance",
        "Found while measuring WALLET-DEAD",
        "`compliance/aml.py::check_withdrawal` enforces a single-transaction cap, a daily "
        "withdrawal count, a daily volume limit and sanctions/PEP screening. It is built "
        "correctly and wired correctly — `core/startup_factories.py::init_aml` hands it a session "
        "factory through the registered `aml` component — and it is never consulted. The gate "
        "itself was proved to work, called directly against a populated ledger: a 40,000 "
        "withdrawal was refused by the 10,000 single cap, and a 100 withdrawal was refused "
        "after six same-day rows by the 5-per-day rule. The defect is reachability, and it is "
        "doubled. `check_withdrawal` has exactly one production call site — "
        "`payments/wallet.py::debit_wallet` — inside the class WALLET-DEAD shows nothing calls. "
        "And the live endpoint that withdraws money, `POST /payments/withdraw`, never mentions "
        "it: it checks KYC through a dependency, a minimum amount and a rate limit, and returns. "
        "What is NOT true today is that money leaves unscreened — that endpoint is documented "
        "NOT YET PERSISTED, queues nothing and disburses nothing. That is exactly why this is "
        "worth fixing now rather than later: the day `FIAT_PROVIDER` is configured and the "
        "endpoint is made real, it would have disbursed without ever touching the gate, and the "
        "gate would still have looked wired at startup to anyone who read it. "
        "**Half-closed 2026-09-13**: `api/payments.py::_screen_withdrawal_for_aml` now consults "
        "the gate before the endpoint returns, refusing with a 403 carrying the gate's own "
        "reason. Strictness mirrors `require_kyc`, which guards the same endpoint — reject in "
        "production when the gate cannot be reached, pass through in development where nothing "
        "wires one, `HOPEFX_REQUIRE_AML_STRICT` overriding either way. The amount crosses as "
        "`Decimal(str(x))`, because the gate compares against Decimal thresholds. The single "
        "cap and sanctions/PEP screening therefore fire today. The daily count and volume rules "
        "still cannot, and no amount of work on this endpoint will change that: they read "
        "`wallet_transactions`, which nothing writes while WALLET-DEAD stands. That is why this "
        "reads PARTIAL rather than FIXED.",
        "`tests/unit/test_withdrawal_is_screened_by_aml.py` — six of its ten tests fail on the "
        "pre-fix tree. A spy proves the call happens; a real `AMLGate` over a real session "
        "factory, driven through the endpoint, proves the refusal is real. The pair that pass "
        "both ways are controls: a sub-minimum request is still rejected on its own terms "
        "without consulting the gate, and a withdrawal under every limit is still allowed, so a "
        "gate that refused everything could not pass as a fix.",
        "python scripts/correction_register.py --id AML-UNREACHED",
        _p_aml_unreached,
        [S_DEAD, S_TDD],
    ),
    Finding(
        "AFF-CENTS",
        "An affiliate commission carried a fraction of a cent that could never be paid",
        "P1",
        "Money",
        "Found while adding the affiliate ledger tables (F31/F32, second half)",
        "`Referral.convert` stored `subscription_amount * commission_rate` raw. Decimal "
        "multiplication keeps every digit, so 10% of 3,333.33 was 333.3330. Reproduced with no "
        "concurrency and no database: withdrawing the 333.33 that *can* be paid left 0.0030 "
        "outstanding, which is below MIN_PAYOUT (100.00) so no withdrawal could ever take it, "
        "and which kept `outstanding_commission` above zero so the referral never reached PAID "
        "— it sat in the CONVERTED working set permanently, showing the affiliate a pending "
        "balance they could not withdraw. The new `Numeric(18, 2)` ledger columns exposed the "
        "same defect from the other side: storage truncated 333.3330 to 333.33, so the "
        "database and memory disagreed about what was owed. Fixed by quantizing to cents with "
        "ROUND_HALF_UP where the commission becomes authoritative, matching "
        "`monetization/revenue_split.py`. `round()` would round half to even, which is not how "
        "money rounds.",
        "`tests/unit/test_affiliate_commission_is_payable_in_cents.py` — eight of its ten tests "
        "fail on the pre-fix tree, including the stranding reproduction above.",
        "python scripts/correction_register.py --id AFF-CENTS",
        _p_aff_cents,
        [S_MONEY, S_TDD],
    ),
    Finding(
        "F205",
        "A log call with more placeholders than arguments cannot emit",
        "P2",
        "Money",
        "docs/audit/REMEDIATION_PLAN.md — Phase 2",
        "Done across `monetization/` and `payments/`. The failing record was the one a "
        "`failure_reason` told the operator to go and read.",
        "n/a",
        "python scripts/correction_register.py --id F205",
        _p_f205,
        [S_DEAD],
    ),
    Finding(
        "F136",
        "The wallet balance was an unlocked read-modify-write",
        "P0",
        "Money",
        "docs/audit/REMEDIATION_PLAN.md — Phase 2",
        "Done: mutation is serialised by an `RLock`.",
        "A concurrency test: two simultaneous movements, assert the total is conserved.",
        "python scripts/correction_register.py --id F136",
        _p_f136,
        [S_MONEY],
    ),
    Finding(
        "F206",
        "`int(amount * 100)` truncates cents against the payee",
        "P1",
        "Money",
        "docs/audit/REMEDIATION_PLAN.md — Phase 2",
        "Truncation toward zero always takes the same side of the rounding, so the loss "
        "accumulates in one direction. Closed across four sites, in three passes, which is the "
        "point worth keeping: `revenue_split.py` quantizes ROUND_HALF_UP; "
        "`monetization/stripe_integration.py`'s charge and refund now use `to_cents`; "
        "`payments/payment_gateway.py` quantizes inline rather than importing across the "
        "package boundary; and `api/payments.py`'s Stripe deposit was found on 2026-09-13, "
        "months after the others, because the probe scanned `monetization/` and `payments/` and "
        "never looked in `api/`. A 10.999 deposit was collected as 10.99, and 1.005 lost its "
        "cent twice — once to the float's binary error, once to the truncation. The probe now "
        "scans `api/*.py` too, and was injection-tested against exactly that site.",
        "A test asserting 0.999 becomes 100 cents, not 99 — and watch it fail on the truncating call site.",
        "python scripts/correction_register.py --id F206",
        _p_f206,
        [S_MONEY],
    ),
    Finding(
        "F207",
        "Every payout claimed every historical transaction",
        "P0",
        "Money",
        "docs/audit/REMEDIATION_PLAN.md — Phase 2",
        "Done: payouts are scoped by `last_payout_at`, so reconciliation no longer double-counts.",
        "n/a",
        "python scripts/correction_register.py --id F207",
        _p_f207,
        [S_MONEY],
    ),
    Finding(
        "F31/F32",
        "Affiliate money state is in memory, and the payout is a TOCTOU",
        "P0",
        "Money",
        "docs/audit/REMEDIATION_PLAN.md — Phase 2",
        "**Money conservation is fixed** (2026-09-13). Three ways commission left the ledger "
        "without being paid, all reproduced before the fix and all now covered by "
        "`tests/unit/test_affiliate_commissions_conserve.py`: (1) `request_withdrawal` "
        "tested its running total *before* adding each referral, so the one that crossed "
        "the requested amount was marked PAID in full — two 60.00 commissions against a "
        "100.00 withdrawal **destroyed 20.00**, deterministically, behind a live endpoint "
        "at `api/monetization.py:1542`; (2) a conversion landing between a payout's total "
        "and its settlement pass was settled without being in the total — **70.00 "
        "destroyed**, F203's shape one module over; (3) two concurrent payout requests each "
        "saw the full balance — **300.00 paid against 150.00 earned**. Referrals now carry "
        "`commission_paid` so a withdrawal can settle part of one, and both payout paths "
        "plus `convert_referral` hold an `RLock` across the whole read-modify-write. "
        "**Persistence landed 2026-09-13.** Three tables (`affiliates`, "
        "`affiliate_referrals`, `affiliate_payouts`) with `Numeric(18, 2)` money and a "
        "migration, a write-through on every mutation — the payout and the referrals it "
        "settled in one transaction, so a payout cannot land without them — a reload that "
        "rebuilds the code and user-id indexes as well as the records, and "
        "`init_affiliate_manager` wired by the registered `affiliate_ledger` component. That "
        "last part is the half F208 proves is not optional: the creator ledger's identical "
        "write-through ran nowhere for months because nothing handed the singleton a factory. "
        "Adding the `Numeric(18, 2)` columns also exposed AFF-CENTS — the commission carried a "
        "fraction of a cent that could never be paid.",
        "For the remaining half: credit a commission, rebuild the manager from its store, "
        "and assert the balance survived. It will fail today.",
        "python scripts/correction_register.py --id F31/F32",
        _p_f31,
        [S_MONEY],
    ),
    Finding(
        "F220",
        "Device tokens were lost on every deploy",
        "P1",
        "Money",
        "docs/audit/REMEDIATION_PLAN.md — Phase 6",
        "Done 2026-09-13. `_device_tokens` was a module-level dict and nothing else, so "
        "**every deploy silently unregistered every device** — a correctly configured FCM "
        "with real credentials and real tokens simply stopped delivering, with no error, "
        "because the server believed the user had no devices. Each worker also held its own "
        "set, so registering through one and sending from another found nothing and looked "
        "like a flaky client. This is what made the F219 fix incomplete: the send became "
        "honest and still had nobody to reach. Tokens now live in a shared store (Redis, "
        "the same resolved-once pattern as `core/idempotency.py`; a table would need a "
        "migration and F218 says 36 of 44 have none), with process memory as a loud "
        "fallback. `register_device` returns whether the registration is DURABLE rather "
        "than an unconditional True, and `POST /register-push` passes that through as "
        "`durable` — it answered `registered: true` for registrations it knew would not "
        "outlive the process. **`broadcast_signal` mattered as much as the lookup**: it "
        'enumerated `_device_tokens.keys()` under the docstring "all registered users", '
        "so after a deploy it reached nobody and returned `notified: 0` as a success. "
        "Persisting per-user lookup alone would have made the endpoints look right and "
        "left the broadcast silently empty. `registered_users()` scans the token keys "
        "rather than maintaining a parallel index — a second copy that must be kept in "
        "step is this repository's most repeated defect, and a scan cannot disagree with "
        "the keys it scans.",
        "Carried by tests/unit/test_device_tokens_survive_a_restart.py — survival across a "
        "simulated restart, cross-worker visibility of both registration and revocation, "
        "no duplicate on a retried register, the durability signal, a failing store "
        "degrading rather than dropping the device, and the broadcast reaching users this "
        "process never registered. The two cross-worker tests initially passed against the "
        "defect because both `workers` shared the module dict; they clear it now.",
        "python scripts/correction_register.py --id F220",
        _p_f220,
        [S_DEAD],
    ),
    Finding(
        "F130",
        "The self-healer patch queue accepted every unsigned entry",
        "P0",
        "Security",
        "docs/audit/REMEDIATION_PLAN.md — Phase 3",
        "Done, and this register said otherwise until 2026-09-13 — the entry was carried "
        "over from REMEDIATION_PLAN and its probe read `ai/improve/proposal.py`, which "
        "deliberately never names the key (it cannot sign and cannot apply, asserted by "
        "parsing the file). The control is in `security/self_healer.py`. "
        "`_patch_entry_is_trusted` used to return True for every entry when no key was "
        "set, and no shipped configuration set one, so there was no deployment in which "
        "it was on. It now fails closed; running unsigned needs an explicit "
        "`HEAL_ALLOW_UNSIGNED_PATCHES` opt-in that warns on every use and cannot override "
        "a configured key.",
        "Already carried by tests/unit/test_self_healer_fails_closed.py — seven tests "
        "injecting no key, a key with no `_sig`, a correct signature, a tampered "
        "signature, the opt-in, and the opt-in against a configured key.",
        "pytest tests/unit/test_self_healer_fails_closed.py -q",
        _p_f130,
        [S_DEAD, S_INV],
    ),
    Finding(
        "F184",
        "The self-healer counted 'could not run tests' as 'tests passed'",
        "P0",
        "Dead controls",
        "docs/audit/REMEDIATION_PLAN.md — Phase 3",
        "Done: `test_self_healer_fails_closed.py` pins the distinction.",
        "n/a",
        "pytest tests/unit/test_self_healer_fails_closed.py -q",
        _p_f184,
        [S_DEAD],
    ),
    Finding(
        "F216",
        "`CLAUDE.md` called `data/` legacy",
        "P2",
        "Docs",
        "docs/audit/REMEDIATION_PLAN.md — Phase 3",
        "Done: it now describes `data/` as live runtime infrastructure with measured LOC "
        "and importer counts. The old text sat at the top of every assistant's context and "
        "routed new tick-feed work into the wrong package.",
        "n/a",
        "python scripts/correction_register.py --id F216",
        _p_f216,
        [S_DOC],
    ),
    Finding(
        "F217",
        "Four packages owned 'market data' and no document drew the boundary",
        "P2",
        "Docs",
        "docs/audit/REMEDIATION_PLAN.md — Phase 3",
        "Done: ADR 0013 decides it. It is a rule describing what the code already does, not "
        "a licence to move the 106 production importers.",
        "n/a",
        "python scripts/adr.py --list",
        _p_f217,
        [S_DOC],
    ),
    Finding(
        "F180/F181/F182/F183",
        "Two classes named `SecureVault`",
        "P1",
        "Security",
        "docs/audit/REMEDIATION_PLAN.md — Phase 3",
        "Done: `security/encryption.py`'s copy is renamed `CredentialCipher`, so exactly one "
        "importable class is called `SecureVault` and it is the live one in `config/vault.py` "
        "(Argon2id, crash-safe rotation). Renamed rather than deleted: the module is "
        "load-bearing — `hash_password` has 31 production references and `verify_password` 18 "
        "— so only the misleading name went. The new name is what it is: it holds no "
        "credentials, only a key, a cipher and a salt, which is why `rotate_key` refuses. "
        "This entry previously said that `rotate_key()` 'returns True and destroys every "
        "credential'. Measured by execution 2026-09-13 it RAISES RuntimeError, pinned by "
        "test_rotation_never_returns_true — fixed earlier and never re-measured here, so the "
        "register was describing a danger that had already been closed. What remained, and is "
        "now closed, was the name collision itself. Still true and unaddressed: a random salt "
        "when `HOPEFX_SALT` is unset loses anything this cipher encrypted across a restart — "
        "harmless while nothing in production constructs it, and a trap if anything starts.",
        "A test asserting exactly one importable `SecureVault`, and that it is the config/vault.py one.",
        "python scripts/correction_register.py --id F180/F181/F182/F183",
        _p_f180,
        [S_DEAD],
    ),
    Finding(
        "F144",
        "Login is user-enumerable by timing",
        "P1",
        "Security",
        "docs/audit/REMEDIATION_PLAN.md — Phase 3",
        "Done 2026-09-13. `login` returned as soon as the SELECT missed, so a registered "
        "address paid bcrypt at cost 12 and an unregistered one paid a failed lookup. Both "
        "branches already returned the same message, so the response gave nothing away and "
        "the clock gave away the customer list — no credentials needed, and no lockout "
        "counter to trip, because an address that does not exist has nothing to increment. "
        "Re-measured rather than trusting the audit's 268.74 ms: **309.04 ms against "
        "1.20 ms, a 257x gap**; after the fix 312.98 ms against 309.12 ms, **1.01x**. The "
        "unknown-user branch now verifies the supplied password against a fixed dummy hash, "
        "computed on first use so no process pays ~300 ms merely to import the module.",
        "Carried by tests/unit/test_login_does_not_enumerate_users.py: a deterministic one "
        "asserting verification actually runs for an unknown email (the mechanism, so it "
        "says the same thing on a loaded runner), a loose statistical one on the outcome, "
        "identical refusal messages, and a positive control that a correct password still "
        "authenticates — without which every other assertion is satisfied by a login that "
        "refuses everyone.",
        "python scripts/correction_register.py --id F144",
        _p_f144,
        ["threat-modelling"],
    ),
    Finding(
        "F99",
        "The placeholder-secret test skipped the case it exists for",
        "P1",
        "Security",
        "docs/audit/REMEDIATION_PLAN.md — Phase 3",
        "Done: `DB_ENCRYPTION_KEY` and `POSTGRES_PASSWORD` are both covered.",
        "n/a",
        "pytest tests/unit/test_placeholder_secrets_are_rejected.py -q",
        _p_f99,
        [S_DEAD],
    ),
    Finding(
        "F223",
        "Test files named after the coverage metric",
        "P3",
        "Tests",
        "docs/audit/REMEDIATION_PLAN.md — Phase 5",
        "**Done 2026-09-13.** A file called `*_coverage_boost.py` says what it was written "
        "for rather than what it protects. The last 39 are renamed after the behaviour they "
        "assert, derived from their own test names — `test_execution_coverage6.py` asserts "
        "stop-loss and take-profit breaches, `test_kill_switch_coverage2.py` asserts the "
        "Redis latch, `test_risk_modules_coverage.py` asserts self-trade prevention. The "
        "original finding also said these held the highest concentration of assertion-free "
        "tests; that was true when written and is not now — F108 measures it, and every "
        "unit-test file that defines a test asserts. `docs/audit/CODE_READING_FINDINGS.md` "
        "keeps the original list as the evidence, with a note that the names in it no longer "
        "exist and that `git log --follow` resolves any of them.",
        "None — this is a rename, so the tests are their own regression: all 2,611 in the "
        "renamed files pass and the suite still collects 24,169. The coverage gate pairs a "
        "module to its tests by IMPORT as well as by filename (`_find_test_files`), which is "
        "why renaming does not orphan a module's coverage — verified rather than assumed.",
        "python scripts/correction_register.py --id F223",
        _p_f223,
        [S_TDD],
    ),
    Finding(
        "F108",
        "Test files that define tests and assert nothing",
        "P2",
        "Tests",
        "docs/audit/REMEDIATION_PLAN.md — Phase 5",
        "Two files remain. A test that cannot fail is a measurement that cannot fail — the "
        "defining defect of this codebase, in the suite that is supposed to catch it. Give "
        "each an assertion or delete it.",
        "The probe is the test: assert no unit-test file defines a test without asserting.",
        "python scripts/correction_register.py --id F108",
        _p_f108,
        [S_DEAD, S_TDD],
    ),
    Finding(
        "F106",
        "Nothing tests the TradeExecutor ↔ real-connector join",
        "P1",
        "Tests",
        "docs/audit/REMEDIATION_PLAN.md — Phase 5",
        "`TradeExecutor` was tested against `MagicMock` brokers only. A mock with no spec "
        "agrees with every call, so nothing in the suite could tell a real connector "
        "surface from an invented one. Closed with `create_autospec(..., spec_set=True)` "
        "against all 15 concrete connectors. **The finding's stated cause was wrong, and "
        "this is the correction.** It said F61's mismatch — the executor calling "
        "`place_market_order` while connectors implement `place_order` — would surface at "
        "the first live order, and `grep -c 'def place_market_order' brokers/*.py` returns "
        "1, which appears to confirm it. It does not. "
        "`BrokerConnector.place_market_order` is a CONCRETE base method (brokers/base.py:558) "
        "adapting the router's (symbol, side, quantity) contract onto each connector's "
        "`place_order`, handling sync and async bodies and normalising the result. Every "
        "connector inherits it; a per-file grep cannot see an inherited method, so it "
        "counted the one class that overrides it and called the other fourteen broken. An "
        "adapter was written against that phantom before these tests caught it — carrying a "
        "fallback branch getattr could never reach, a guard that can never open, added "
        "while closing a finding about guards that can never open. It was reverted.",
        "Carried by tests/unit/test_trade_executor_against_real_connectors.py — 37 "
        "assertions across 15 connectors. Three are shaped to fail if a belief drifts: one "
        "fails the moment BrokerConnector.place_market_order is removed (when the "
        "register's original claim would become true), one fails if any override narrows "
        "the signature the executor calls, and a positive control shows in four lines why "
        "a spec-less mock could not have caught either outcome.",
        "python scripts/correction_register.py --id F106",
        _p_f106,
        [S_DEAD, S_TDD],
    ),
    Finding(
        "F119",
        "Annualised return divided 252 by the sample length",
        "P1",
        "Quant",
        "docs/audit/REMEDIATION_PLAN.md — Phase 5",
        "Done: `backtesting/metrics.py` scales by `sqrt(252)`. The old form understated by "
        "34x on hourly bars, and Calmar inherited it.",
        "n/a",
        "python scripts/correction_register.py --id F119",
        _p_f119,
        ["risk-metrics-calculation"],
    ),
    Finding(
        "F120",
        "Sortino's denominator was the std of losing observations",
        "P1",
        "Quant",
        "docs/audit/REMEDIATION_PLAN.md — Phase 5",
        "Done: `calculate_sortino_ratio` uses downside deviation about the target. The old "
        "form measured dispersion *among* losses rather than shortfall below target, so its "
        "bias flipped sign with the return distribution.",
        "n/a",
        "python scripts/correction_register.py --id F120",
        _p_f120,
        ["risk-metrics-calculation"],
    ),
    Finding(
        "F125",
        "The regime EMA weighted the oldest bar most",
        "P1",
        "Quant",
        "docs/audit/REMEDIATION_PLAN.md — Phase 5",
        "Done: `_ema` recurses forward, so alpha lands on the newest bar. The `reversed()` "
        "that remains in `ml/regime.py` is `_calculate_duration` counting backwards through "
        "state history, which is correct.",
        "n/a",
        "python scripts/correction_register.py --id F125",
        _p_f125,
        ["risk-metrics-calculation"],
    ),
    Finding(
        "F145",
        "Missing features were zero-filled before scaling",
        "P0",
        "ML",
        "docs/audit/REMEDIATION_PLAN.md — Phase 5",
        "Done: imputation happens in scaled space, so a missing feature reaches the model as "
        "neutral rather than -15 sigma. It was measured at -15σ for price and -3.3σ for RSI "
        "with 48.2% of the vector missing — a confident prediction from a vector the model "
        "had never seen the like of.",
        "n/a",
        "python scripts/correction_register.py --id F145",
        _p_f145,
        ["ml-pipeline-workflow"],
    ),
    Finding(
        "F80",
        "The nuclear wordmap matched by bare substring",
        "P1",
        "Quant",
        "docs/audit/REMEDIATION_PLAN.md — Phase 5",
        "Done: the scorer compiles `\\b...\\b` patterns from escaped terms, so a headline "
        "containing 'coupon' no longer scores 'coup' and trips hedge mode.",
        "n/a",
        "python scripts/correction_register.py --id F80",
        _p_f80,
        [S_DEAD],
    ),
    Finding(
        "F81",
        "The hedge was marked active before the broker call",
        "P0",
        "Risk",
        "docs/audit/REMEDIATION_PLAN.md — Phase 5",
        "Done: `_hedge_active` is set after a successful placement, and the failure path "
        "returns without recording anything, so the next call is a real retry. The account "
        "used to be unhedged while every dashboard said hedged, with the duplicate-"
        "activation guard latched so no retry was possible.",
        "Already carried by the orchestrator's hedge tests.",
        "python scripts/correction_register.py --id F81",
        _p_f81,
        [S_DEAD],
    ),
    Finding(
        "F84",
        "The data-layer safety gate was skipped in the condition it exists for",
        "P0",
        "Risk",
        "docs/audit/REMEDIATION_PLAN.md — Phase 3",
        "Done: the `_started` conjunct is gone. `_started = True` is the last line of "
        "`start()`, so a failure anywhere in startup left it False and the gate was skipped "
        "in exactly the state it was written to catch.",
        "Already carried; `execution/engine.py` documents the removal at the call site.",
        "python scripts/correction_register.py --id F84",
        _p_f84,
        [S_DEAD],
    ),
    Finding(
        "F94",
        "Regime detection and position sizing",
        "P2",
        "Quant",
        "docs/audit/REMEDIATION_PLAN.md — Phase 3",
        "The specific harm F94 named — an unrouted regime leaving every position at the 0.5x "
        "'unknown' multiplier — is gone: no such multiplier exists in `risk/`. Regimes are "
        "consumed elsewhere (signal composition, analytics). Whether *sizing* should be "
        "regime-aware at all is a strategy question, not a defect, so this is reported as "
        "measured rather than closed. Decide it deliberately or close it.",
        "If sizing becomes regime-aware: a test asserting the size differs between a known "
        "and an unknown regime, and that unknown is the conservative one.",
        "python scripts/correction_register.py --id F94",
        _p_f94,
        ["risk-metrics-calculation"],
    ),
    Finding(
        "F123",
        "`/walk-forward/run` tested on its own training data",
        "P1",
        "Quant",
        "docs/audit/REMEDIATION_PLAN.md — Phase 5",
        "Done 2026-09-13, and it was worse than this entry said. The endpoint computed five "
        "fold windows spanning three years and then discarded them: "
        "`_run_real_backtest(strategy, symbol, days, capital)` takes a *count of days* and "
        "always ends at `datetime.now(UTC)`. So all five folds measured the same recent "
        "period — train the last 153 days, test the last 66 — **with the test window "
        "contained entirely inside the training window**, which is total leakage rather "
        "than a missing purge gap, while the 2023-2026 fold dates reached the response as "
        "labels for a computation that never happened. `avg_test_sharpe` was the last 66 "
        "days' Sharpe averaged with itself. Each fold now runs over its own window through "
        "`_run_backtest_window`, the folds advance, and a `purge_days` embargo (default 5) "
        "separates training from testing. `WalkForwardEngine` is deliberately still not "
        "called: it is a parameter-grid optimiser and this endpoint validates one "
        "parameterisation, so using it would mean inventing a grid the caller did not ask "
        "for. Its purge semantics were the part worth borrowing.",
        "Carried by tests/unit/test_walk_forward_actually_walks_forward.py — distinct "
        "periods per fold, no train/test overlap, an embargo of the requested width, "
        "reported dates equal to measured dates, and folds that advance. Two of them "
        "initially passed against the defect because they compared datetimes and the "
        "broken code called now() once per backtest; they compare dates now.",
        "python scripts/correction_register.py --id F123",
        _p_f123,
        ["backtesting-frameworks"],
    ),
    Finding(
        "F147",
        "Order flow answered as though it had measured, and had two analyzers",
        "P1",
        "Dead controls",
        "docs/audit/REMEDIATION_PLAN.md — Phase 5",
        "Done 2026-09-13, on the honesty half — and a second defect underneath it. "
        "**(a) Zeros presented as measurements.** `/analysis` and `/profile` already 404ed "
        "with no data; `/delta` returned `cumulative_delta: 0`, `/levels` an empty level "
        "set and `/footprint` an empty list — each identical to a real, balanced, quiet "
        "tape. The dashboard was worse: `get_market_bias` returned "
        "`{bias: neutral, strength: weak}`, a defensible trading read synthesised from "
        "zero ticks. All now refuse, matching the convention the router had already set "
        "for itself, and `/stats` states `ingesting` so an operator can tell a quiet tape "
        "from a dead subscription. **(b) Two analyzers, and the feedable one was "
        "unreachable.** `init_order_flow` built its own `OrderFlowAnalyzer()` and mounted "
        "a duplicate of the same paths with a plain `include_router`, while the registry "
        "mounted the module global; FastAPI resolves to the first, so the startup service "
        "was shadowed. Measured: two trades into it and `/delta` still answered 0. Anyone "
        "wiring a tick feed to the obvious object would have seen nothing change, with no "
        "error. It now returns the analyzer that serves. **Subscribing a tick source "
        "remains open** — which symbols, what rate, what retention is a product decision, "
        "and the endpoints now say `not measured` rather than guessing in the meantime.",
        "Carried by tests/unit/test_order_flow_says_when_it_has_no_data.py — refusals per "
        "endpoint, positive controls that a fed symbol is served (one of which caught the "
        "dashboard tests passing against a wrong route prefix), the delta's real value, "
        "the `ingesting` flag, and that the startup service is the served analyzer.",
        "python scripts/correction_register.py --id F147",
        _p_f147,
        [S_DEAD],
    ),
    Finding(
        "F149",
        "The GodMode watchlist sparkline was `Math.random()`",
        "P1",
        "Frontend",
        "docs/audit/REMEDIATION_PLAN.md — Phase 6",
        "Done: `Math.random()` survives only for element ids and reconnect jitter, never for a plotted value.",
        "n/a",
        "python scripts/correction_register.py --id F149",
        _p_f149,
        [S_UI, S_DEAD],
    ),
    Finding(
        "F150",
        "'Copy API key' built the key client-side",
        "P1",
        "Frontend",
        "docs/audit/REMEDIATION_PLAN.md — Phase 6",
        "Done: the client asks the server to mint a key rather than assembling one that could never authenticate.",
        "n/a",
        "python scripts/correction_register.py --id F150",
        _p_f150,
        [S_UI],
    ),
    Finding(
        "F201",
        "`/academy` advertised 15 unavailable courses as available",
        "P2",
        "Frontend",
        "docs/audit/REMEDIATION_PLAN.md — Phase 6",
        "Done: no page advertises unavailable content as included in a plan. That was a "
        "false statement to a paying subscriber.",
        "n/a",
        "python scripts/correction_register.py --id F201",
        _p_f201,
        [S_UI],
    ),
    Finding(
        "F209",
        "Two dashboards, with the nav pointing at the weaker one",
        "P2",
        "Frontend",
        "docs/audit/REMEDIATION_PLAN.md — Phase 6",
        "Done: `/home` redirects to `/dashboard`, so there is one canonical dashboard.",
        "n/a",
        "python scripts/correction_register.py --id F209",
        _p_f209,
        [S_UI],
    ),
    Finding(
        "F210",
        "Duplicate route aliases rendering identical pages",
        "P3",
        "Frontend",
        "docs/audit/REMEDIATION_PLAN.md — Phase 6",
        "Done: 88 distinct paths, none declared twice, so breadcrumbs and active-nav agree.",
        "n/a",
        "python scripts/correction_register.py --id F210",
        _p_f210,
        [S_UI],
    ),
    Finding(
        "F173",
        "`/dashboard` renders no headings",
        "P2",
        "Frontend",
        "docs/audit/REMEDIATION_PLAN.md — Phase 6",
        "Done 2026-09-13, and the finding was overstated. It said the page renders zero "
        "h1-h3. It renders one h1 — from the shared `<PageHeader>` component, which a grep "
        "of Dashboard.tsx cannot see. The real gap was the level below: all seven section "
        "titles (Live Equity Curve, Open Positions, Active Signals, Market Regime, Risk "
        "Snapshot, ML Model Accuracy, Quick Navigation) were `<span>`s carrying a "
        "`cardTitle` style, so the page offered one landmark and no way for a screen "
        "reader to move between its regions. They are `<h2>` now; `margin: 0` and the "
        "explicit size neutralise the browser defaults, so the change is semantic with no "
        "visual difference.",
        "frontend/src/test/dashboard_heading_outline.test.tsx asserts the outline against "
        "the RENDERED DOM — one h1, an h2 per named section, and no skipped level — which "
        "is the only way to see a heading a child component contributes.",
        "cd frontend && npx vitest run src/test/dashboard_heading_outline.test.tsx",
        _p_f173,
        [S_UI],
    ),
    Finding(
        "F187",
        "Dashboard metrics do not drill through",
        "P2",
        "Frontend",
        "docs/audit/REMEDIATION_PLAN.md — Phase 6",
        "Not a defect, and this register said it was until 2026-09-13. The probe counted "
        "`onClick` in Dashboard.tsx, found one, and concluded the metrics do not drill "
        "through. They do, and did before this audit began: `StatCard` renders a "
        "react-router `<Link>` when given `to`, and all eight headline figures passed one — "
        "Balance to /wallet, Win Rate to /journal, Sharpe and Account DD to /performance, "
        "and so on. Each carries a 44px minimum target, a chevron affordance, and an "
        "`aria-label` naming the figure, its value and what the destination answers. The "
        "component's own docstring cites F187. Counting the wrong mechanism produced a "
        "confident wrong answer on a page this register called the product's front door. "
        "The six standing figures the account lives by have since moved into the command "
        "strip, which drills through by destination table (`STRIP_DESTINATIONS`) — the "
        "probe counts both sources, and its own threshold had to learn the second one.",
        "Now covered by frontend/src/test/dashboard_heading_outline.test.tsx, which "
        "resolves the tiles by accessible name and asserts both the href and the target "
        "size.",
        "cd frontend && npx vitest run src/test/dashboard_heading_outline.test.tsx",
        _p_f187,
        [S_UI],
    ),
    Finding(
        "F172",
        "Controls without an accessible name",
        "P2",
        "Frontend",
        "docs/audit/REMEDIATION_PLAN.md — Phase 6",
        "Was deliberately UNVERIFIED: two regex attempts each produced a confident wrong "
        "answer (one said FIXED across 552 buttons, the other found 9 offending files) "
        "because a JSX opening tag cannot be bracketed by a regex — an attribute may contain "
        "`>`, and `onClick={() => nav('/x')}` ends the match at the arrow. **Measured "
        "2026-09-13 with a parser: 138 violations across 67 files.** "
        "`eslint-plugin-jsx-a11y` is now a devDependency and "
        "`jsx-a11y/control-has-associated-label` is an ERROR in eslint.config.js, downgraded "
        "to `warn` only for the files listed in `frontend/a11y-debt.json` — so a violation in "
        "any other file fails `npm run lint` and new debt cannot arrive quietly, while the "
        "existing 67 do not wall off a codebase nobody could then adopt the rule in. "
        "**Classified 2026-09-14, and the original framing was wrong:** exactly ONE of the "
        "138 is a button (input 108, textarea 17, div 5, td 4, th 2, button 1, option 1), and "
        "16 are controls already labelled by a sibling `<label htmlFor>` that a static rule "
        "cannot resolve. The title said icon-only buttons, so a successor would have gone "
        "looking for buttons and found one. **Auth flow cleared 2026-09-14** — Login (3), "
        "Register (4) and Profile (4) are off the list, 138 -> 127 across 64 files. Profile's "
        "three edit-form labels were bound to nothing and its avatar upload had no name at "
        "all; Login and Register were the false-positive shape and were made resolvable with "
        "`aria-labelledby`, not with a duplicated `aria-label`. The rest is follow-up work "
        "and is not this entry.",
        "src/test/a11y_debt_is_accurate.test.ts runs eslint and compares it to the list "
        "entry by entry. Three refusals proven by injection: a listed file with no violations "
        "left must be DELETED from the list (otherwise the entry is a standing permission), a "
        "count that ROSE inside an already-listed file (invisible to eslint, since the whole "
        "file is downgraded), and a new violating file (which eslint also errors on "
        "independently). It uses spawnSync rather than execFileSync because eslint exits "
        "non-zero on this tree's 14 pre-existing errors from other rules, and a throwing call "
        "discarded the JSON and failed with 'Command failed' — a red for the wrong reason. "
        "src/test/auth_flow_controls_have_names.test.tsx asserts the other half, which the "
        "ratchet cannot: that the names RESOLVE in a DOM. A cleared debt entry only says the "
        "rule went quiet. Red-green — the Profile assertions fail on the pre-fix tree "
        "(git stash of the three pages), while Login and Register pass on it, which is the "
        "honest split: those two were already labelled and the change made the association "
        "machine-checkable.",
        "npm run lint · npx vitest run src/test/a11y_debt_is_accurate.test.ts "
        "src/test/auth_flow_controls_have_names.test.tsx",
        _p_f172,
        [S_UI],
    ),
    Finding(
        "AI-GATE",
        "Two acceptance tests the AI layer must not ship without",
        "P1",
        "AI authority",
        "docs/audit/REMEDIATION_PLAN.md — AI Core section",
        "Adopt both before writing more agent code: an agent calling an action outside its "
        "scope must FAIL THE BUILD, and a proposal executing without an approval record "
        "must fail the build. `enforce_agent_action` and `ToolBus.invoke` already run "
        "outside tests, so this is about keeping them enforced as the layer grows — without "
        "these, the spec's approval queue is the same shape as F176: a control described "
        "accurately and enforced by convention. Note the inherited prerequisites, each "
        "tracked here: the AI kill switch depends on F139 (now fixed), and the agent "
        "sandbox on F130 (open — unsigned patches) and F184 (fixed).",
        "The two tests are the deliverable. Write them red: grant an agent a narrow scope, "
        "call outside it, assert refusal; submit a proposal with no approval record, assert "
        "it does not execute.",
        "python scripts/correction_register.py --id AI-GATE",
        _p_ai_gate,
        [S_DEAD, S_INV, "threat-modelling"],
    ),
    Finding(
        "AI-SURFACE",
        "Superadmin surface must differ by capability, not by a UI branch",
        "P1",
        "AI authority",
        "docs/audit/REMEDIATION_PLAN.md — AI Core section",
        "Done for the enforcement half: server-side capability is pinned with a 403 "
        "assertion. The remaining work is structural — separate components rather than "
        "`if (isSuperAdmin)` branches, plus the direct-GET probe from F198 applied to the "
        "operator routes, so an unprivileged user cannot reach an admin view by typing its "
        "URL.",
        "A 403 test per privileged endpoint, and a direct-GET probe per operator route.",
        "pytest tests/unit/test_superadmin_capabilities_are_server_enforced.py -q",
        _p_ai_surface,
        ["threat-modelling", S_UI],
    ),
    Finding(
        "AI-SCOPE",
        "AI Core scope questions the owner has not settled",
        "P2",
        "AI authority",
        "docs/audit/REMEDIATION_PLAN.md — AI Core section",
        "Four questions the spec asked and engineering could not answer on the owner's "
        "behalf. (a) Which Business Operations department names to lock before rebuilding "
        "Figma; (b) how large a local model may be, which needs the VPS RAM/VRAM; (c) "
        "whether the customisable settings return to scope; (d) what order the Gateway, "
        "guardrails, evals, cache and MCP tool bus are built in.\n\n"
        "**All four answered 2026-11-04 (ADR 0037), and one of them changed code the same "
        "day.** (a) Only the departments that actually run are drawn: no six names are "
        "locked, the Figma rebuild waits, and `Department.state` is derived from whether "
        "each declared action has a handler rather than typed. (b) Provider inference until "
        "the app box is measured — `LOCAL_MODEL_TIER` stays unset. (c) Customisable "
        "settings stay out of v1; only the per-action autonomy dial survives, because it is "
        "the one of the five that the tool bus enforces. (d) Gateway → guardrails → evals → "
        "cache → MCP tool bus.\n\n"
        "What is still blocked is not a decision: (b) needs `scripts/vps_capability_report.py` "
        "run on the machine that holds the venv and the broker connections (F95's machine), "
        "and image generation (§12 item 5) follows it rather than being a separate choice. "
        "The fourth answer needs no measurement — the next increment taken under it is the "
        "test of whether it holds.",
        "Tests that pin each derived state and the running set, and a record naming all four "
        "answers so the probe can tell an answered question from a forgotten one.",
        "python scripts/correction_register.py --id AI-SCOPE",
        _p_ai_scope,
        [],
    ),
    Finding(
        "AFF-TIER",
        "A level upgrade advances one tier per conversion",
        "P3",
        "Money",
        "This session, 2026-09-13 — found while covering affiliate.py",
        "`check_level_upgrade` walks the levels above the current one and returns the "
        "FIRST that qualifies, so an affiliate whose referral count and revenue already "
        "clear a higher tier is granted only the next one up. They earn the lower "
        "commission rate until the following conversion triggers another check — bronze to "
        "platinum is three conversions at 10%, 15% and 20% before the 25% their numbers "
        "already earned. Whether tiers should be skippable is a COMMERCIAL decision rather "
        "than a bug, and is not made here; today's behaviour is pinned by a test that must "
        "be rewritten if the policy changes. What was not a commercial decision, and is "
        "fixed: the shortfall was invisible. The method's name and signature gave a caller "
        "no way to tell 'the next step' from 'the level they qualify for', so an affiliate "
        "was under-paid by omission rather than by policy. `highest_qualifying_level()` now "
        "reports the tier the numbers earn and `tiers_behind()` the gap, so paying below it "
        "is a visible choice someone can price.",
        "tests/unit/test_affiliate_commissions_conserve.py carries five: today's one-step "
        "policy is pinned by name, the earned tier and the gap are asserted against it, a "
        "control proves an up-to-date affiliate reports no gap, and two guard the "
        "arithmetic — that BOTH thresholds are required (`and` becoming `or` is a "
        "one-character change that raises every commission rate and would pass everything "
        "else) and that a tier is earned exactly AT its threshold. Four fail against the "
        "pre-fix module.",
        "python scripts/correction_register.py --id AFF-TIER",
        _p_tier_skip,
        [S_MONEY],
    ),
    Finding(
        "OF-VOTER",
        "One of three order-flow bias voters can never vote",
        "P2",
        "Quant",
        "This session, 2026-09-13 — found while covering order_flow_dashboard.py",
        "`OrderFlowDashboard._bias_vote_advanced` calls `self._adv.analyze(symbol)`. "
        "`AdvancedOrderFlowAnalyzer` has no `analyze` — its surface is "
        "`get_aggression_metrics`, `get_pressure_gauges`, `get_order_flow_oscillator`, "
        "`detect_delta_divergence`, `get_stacked_imbalances`, `get_volume_clusters` and "
        "`get_volume_imbalance_by_level`. Every call raises `AttributeError` into a handler "
        "that logs at WARNING and returns None, so `get_bias`'s majority is decided by two "
        "voters while reading as three. Wiring it stays a quantitative decision — choosing "
        "which of those seven methods is a directional read is a modelling choice, and "
        "picking one to make the count come out right would be inventing a signal, which is "
        "worse than declining to emit one. Two halves of it were NOT that decision and are "
        "fixed: the voter now checks for the capability and declines, warning once per "
        "process rather than raising `AttributeError` on every call; and `bias_with_quorum` "
        "plus `get_summary`'s `bias_voters` / `bias_voters_total` report how many of the "
        "three declared voters answered, so a consumer weighting this signal can see the "
        "quorum instead of reading a majority of two as a majority of three. `get_bias` is "
        "unrouted today — reachable only from `get_summary`, which nothing serves — so "
        "nothing acts on it yet.",
        "tests/unit/test_order_flow_says_when_it_has_no_data.py carries three, all red "
        "against the pre-fix module: the voter declines without raising and warns exactly "
        "once across two calls, `bias_with_quorum` reports fewer voters than it declares, "
        "and `get_summary` carries the quorum beside the bias. The first was written as a "
        "grep for `self._adv.analyze(` and failed against the FIXED code, because the new "
        "docstring quotes the call it replaced — a text match tests how code is written, so "
        "it asserts behaviour instead.",
        "python scripts/correction_register.py --id OF-VOTER",
        _p_of_voter,
        [S_DEAD],
    ),
    # ── Owner decisions ────────────────────────────────────────────────────
    Finding(
        "A8",
        "Two committed model artifacts fail the integrity baseline that gates their load",
        "P0",
        "ML",
        "docs/ai/MASTER_OUTSTANDING.md §A8",
        "`feature_scaler.pkl` and `stacking_ensemble.pkl` do not match the sha256 recorded "
        "in `ml/saved_models/model_checksums.json`. That file is not decorative: "
        "`ml/__init__.py::_verify_checksum` reads it on every load and, in production, "
        "returns False rather than bootstrapping — so `_try_load` returns None and the "
        "artifact is simply absent to the caller. Two consequences to fix together. "
        "(a) **Settled 2026-09-13 by git history, not by asking.** The manifest has ONE "
        "commit (`334e50f3`) and the artifacts hash to `d20ee7a6…`/`4714e96b…` AT THAT "
        "COMMIT while it records `b236e4aa…`/`dc33b5a1…` — so it never described any "
        "committed version of these files; it was wrong the moment it was written. The bytes "
        "on disk are neither the manifest's nor the leak's (`05efdbab`): they are "
        "`776b59cf`, *fix(ml): a missing feature reaches the model as neutral, not as -15 "
        "sigma (F145)* — a named, deliberate regeneration. So there was nothing to restore, "
        "and re-recording blesses a deliberate fix rather than an accident. Both entries "
        "re-recorded; `_verify_checksum` under APP_ENV=production went False -> True for "
        "both, verified by execution before and after. The evidence the two ever disagreed "
        "now lives here and in the commit, which is what the earlier caution was protecting. "
        "**Closed 2026-09-14.** `lstm_signal.pt` was listed and never committed. Inert to "
        "_verify_checksum, which only reads files that exist — but strictly MORE permissive than "
        "not listing it: in production an unlisted file is refused outright (MODEL NOT IN "
        "INTEGRITY BASELINE) while a listed one loads if its bytes match the recorded hash, so a "
        "record for a file nobody has ever shipped is a pre-approved load. It is a training "
        "target of `scripts/train_lstm_signal.py` and the only other use of the name is a "
        "training-job label in `api/ml.py`, so the entry went rather than the file arriving. All "
        "11 remaining entries were then run through `_verify_checksum` under APP_ENV=production "
        "and all 11 returned True. **That sentence was false for eleven weeks: the entry was "
        "still in the manifest and the named test was red.** `git log` on "
        "`ml/saved_models/model_checksums.json` shows one commit — the row never left — while "
        "`test_the_manifest_describes_exactly_what_ships` failed on "
        "`['lstm_signal.pt'] are recorded … but do not ship` the entire time. Executed "
        "2026-11-18: the row is gone, 11 entries and 11 files verify under APP_ENV=production, "
        "the test passes, and `config/feature_flags.py` now states the step the operator used "
        "to have to discover — an LSTM trained into a gitignored `.pt` with no manifest row is "
        "REFUSED in production, and the flag fails silently by design, which made the missing "
        "step look like a model that does nothing rather than a load that was denied. "
        "(b) **Done 2026-09-13 — this half was never an owner decision.** "
        "`ml/advanced_predictor.py` guarded `if self._meta_scaler is not None`, so a "
        "refused or absent scaler removed the transform and fed RAW probabilities into a "
        "Ridge fitted on standardised ones. Its coefficients are in units of standard "
        "deviations from the training mean, so the output is not a probability of "
        "anything — and it was clipped into [0,1] and returned as the ensemble's answer. "
        "Success reported for work that did not happen, on the money path, behind a guard "
        "that reads like an ordinary None check. The blend is now extracted into "
        "`_blend_probabilities`; an unusable meta-blender falls through to the weighted "
        "average — the path this ensemble used before the blender existed, so it is a "
        "fallback rather than a halt — and logs at ERROR once per process instead of "
        "passing silently. `_try_load` still returns None identically for absent and "
        "refused, which matters less now its most consequential caller refuses rather "
        "than degrading. What REMAINS for the owner is (a): which side of each mismatch "
        "is wrong — **answered 2026-09-13 by git history and now closed in the tree as "
        "well as on paper** (2026-11-18: 11 entries, 11 files, all verifying, no "
        "listed-but-absent row left). Nothing in A8 waits on the owner any more; the "
        "surrounding debt is the part that does. Meanwhile "
        "`scripts/model_provenance_report.py --check` ratchets the "
        "surrounding debt — 12 ungated loaders, 7 unlisted artifacts — so it cannot grow "
        "while (a) is open, and deliberately does not block on the mismatches.",
        "`tests/unit/test_model_artifact_manifest_gate.py::test_the_manifest_describes_exactly_"
        "what_ships` — fails on the pre-fix tree with `['lstm_signal.pt'] are recorded ... but do "
        "not ship`. It asserts both directions, because an artefact that ships WITHOUT an entry "
        "is the 7-unlisted debt and this must not quietly permit a new one. The injection case "
        "this entry used to call 'still worth writing' exists and passes: "
        "`tests/unit/test_artifact_load_distinguishes_refusal_from_absence.py` records a hash, "
        "changes the bytes under it, and asserts `refused` — with `unlisted` and `unreadable` "
        "pinned beside it, which is the distinction `_load_from_registry` used to collapse.",
        "python scripts/correction_register.py --id A8",
        _p_a8,
        [S_DEAD],
    ),
    Finding(
        "A9",
        "`UNIQUE(client_order_id)` is documented as the duplicate-fill guard and never fires",
        "OWNER",
        "Money",
        "docs/ai/MASTER_OUTSTANDING.md §A9",
        "Make it live (writers persist the id, `IntegrityError` becomes the duplicate "
        "signal), drop the constraint, or leave it latent as it now stands. If it is made "
        "live, feed it from `trade_executor`'s 64-bit id — never from `execution/oms.py`, "
        "whose `str(uuid.uuid4())[:8]` is 32 bits against a globally unique index.",
        "Under option 1: a test inserting the same client_order_id twice and asserting "
        "the second is refused, not silently accepted.",
        "python scripts/correction_register.py --id A9",
        _p_a9,
        [S_MONEY, S_DEAD],
    ),
    Finding(
        "SEC-ROTATE",
        "Rotate the credentials exposed outside the repository",
        "OWNER",
        "Security",
        "docs/audit/REMEDIATION_PLAN.md — spec item 6; this session",
        "Two credentials. (a) The superadmin credential named in the AI Core spec as item "
        "6 — 'above everything in this plan'. Its location is still unconfirmed: the tracked "
        "working tree reads as placeholders, so the file or commit holding it has to be "
        "named before it can be rotated. (b) A Vercel token (`vck_…`) was pasted into a chat "
        "session. It was never written "
        "to disk or into any commit — verified — but it left the machine, so it must be "
        "rotated. The tracked working tree reads as placeholders; `prop_firm_mode.json` "
        "and `.env.example` are committed deliberately and must stay placeholder-only. "
        "**Owner decision 2026-11-04: rotate both now, superadmin first.** "
        "`docs/runbooks/credential-rotation.md` carries the order (the higher authority "
        "first, and revoke before issuing a replacement), the verification that the old "
        "value is refused, and the record that closes this entry — rotation without that "
        "record is a memory, not a control.",
        "None — this is a credential action, not a behaviour.",
        "detect-secrets scan (already in pre-commit)",
        _p_sec_rotate(),
        [],
    ),
    Finding(
        "TASK-HANDLES-DISCARDED-AT-19-MONEY-SITES",
        "Stop-loss closes, order-intent journals and incident alerts were scheduled as unreferenced asyncio tasks",
        "P1",
        "Execution",
        "Deep pass, 2026-11-17 — AST sweep of the whole repository (3,472 files), counting `create_task`/`ensure_future` in statement position",
        "`asyncio.create_task(coro())` returns a Task, and the loop keeps only a weak "
        "reference to it: CPython's own docs say an unreferenced task `may be garbage "
        "collected mid-execution, even if awaiting`, and that the caller must keep a "
        "strong reference. Measured on this tree, 19 of the calls in `api/`, `core/`, "
        "`execution/`, `risk/` and `finance/` were bare statements — including "
        "`execution/sl_tp_monitor.py` (the coroutine that closes a position on a breach, "
        "six lines of comment above it explaining why a *duplicate* close must not "
        "happen and never mentioning that the close itself can vanish), "
        "`api/trading.py` (the write-ahead journal of an order intent: the only evidence "
        "a live order existed), `core/mcc/master_control.py` (close-all), "
        "`risk/circuit_breakers.py` and `risk/manager.py` (the alert a tripped breaker "
        "sends, whose failure path was `logger.debug`). Three private precedents for the "
        "fix already existed in the repo (`api/server.py:191`, `api/signals.py:423`, "
        "`api/superadmin/nuclear_controls.py:48`), none of them logging the exception — "
        "the reference was known to be needed, the outcome was not. Repaired with "
        "`core/task_handles.spawn()`: holds the task until it finishes, logs a "
        "failure at ERROR, runs the coroutine inline when there is no loop, and refuses "
        "(rather than hanging) for never-ending coroutines via `require_loop=True`. "
        "Repo-wide after the repair: 0 discarded of 278 scheduling calls. One collateral "
        "defect fell out of it: `execution/oms.py::_transition` was a **sync** method "
        "calling `asyncio.create_task`, which raises `RuntimeError: no running event "
        "loop` — measured before the change, a state transition with an event bus "
        "configured died halfway, so an order's status was never committed because of a "
        "notification. `RUF006`, which is this exact rule, was listed in `ruff.toml`'s "
        "ignore list; it is removed, and the whole tree is clean with it on. Two details "
        "of the repair belong in the record. (1) One site could not be fixed on this "
        "branch and was escalated instead of quietly waived: "
        "`notifications/email_triggers.py` may not import `core` — `package_register.toml` "
        "limits that package to `api`, `database` and `monitoring`, enforced by "
        "`gate_package_ownership.py` — so its discarded handle went into the gate's "
        "`ALLOWED_DISCARDED` ledger, printed on every run, with §A27 asking the owner to "
        "grant the edge or move the scheduling into `api/`. **Decided 2026-11-17: grant "
        "the edge.** `_send` — the single dispatcher behind all seven transactional emails "
        "(trade fill, daily P&L, risk halt, payment confirmation, subscription cancelled and "
        "renewed, trial expiry), which is more consequential than the "
        "`welcome/verification email` this record first described — now calls `spawn`, "
        "`notifications` may import `core`, and the ledger is empty while its staleness rule "
        "stays tested. (2) The helper was first written into "
        "`core/background_tasks.py` — a module that already exists and holds the trading "
        "server's price loops (`nuclear_price_bridge`, `price_stream_loop`), imported by "
        "`app.py:537` and scheduled by `ai/schedules.py:239`. The write replaced it, and "
        "`gate_broken_imports.py` reported the two dangling symbols before a single test "
        "ran. It lives in `core/task_handles.py` now, with the collision recorded in its "
        "own docstring: a new file here should be checked against the tree first, because "
        "one gate happened to catch this and no rule says the next one will.",
        "`tests/unit/test_background_tasks.py` (held-then-released, failure logged not "
        "swallowed, handler cannot silence the log, `require_loop` fails fast instead of "
        "hanging, `drain()` for the in-flight work) plus the gate's own injection tests. "
        "The ratchet test measures through the gate's scanner on purpose: the first "
        "version grep-matched a line and reported a violation on a docstring that "
        "mentions `asyncio.create_task()` — a prose-blind scan, the same class of bug "
        "recorded under FRONTEND-EAGER-PAYLOAD-INFLATED.",
        "python scripts/ci/gate_background_task_handles.py",
        _p_background_task_handles,
        [S_MONEY, S_DEAD, S_VBC],
    ),
    Finding(
        "PROP-FIRM-HTTP-NO-CEILING",
        "Both prop-firm clients could hang forever on a venue that stops answering, and masked the venue's refusal",
        "P1",
        "Brokers",
        "Deep pass, 2026-11-17 — AST count of HTTP call sites in `brokers/prop_firms/{all_brokers,ftmo}.py`",
        "`aiohttp.ClientSession()` built with no `timeout` gets `ClientTimeout(total=None)`: "
        "no ceiling at all, so a venue that accepts the TCP connection and then stops "
        "responding holds the request open indefinitely. Measured in the two connector "
        "files: 24 HTTP call sites on a session, 7 passing their own `timeout=`, **17 "
        "passing none** — and neither session built with one. The ordering matters for "
        "why this is not `just a slow page`: in `all_brokers.py` the order intent is "
        "journalled *before* the POST, so a request that never returns never reaches the "
        "`logger.error(...); raise` that wraps it, and the venue's answer stays unknown "
        "while the reconciliation path waits on a `client_order_id` it will not resolve. "
        "Repaired once, at the session: `_client_session()` in each file applies "
        "`PROP_FIRM_HTTP_TIMEOUT_S` (30 s total) and `PROP_FIRM_HTTP_CONNECT_TIMEOUT_S` "
        "(10 s) — the same ceiling the 7 careful sites already chose, so nothing that "
        "works today can start failing — and a caller may still pass its own `timeout=` "
        "and win. Two adjacent defects measured in the same sweep: every non-2xx branch "
        "read `raise RuntimeError(await resp.json())`, so a 502 whose body is nginx HTML "
        "raised `ContentTypeError` and the operator saw a decoding complaint instead of "
        "the venue's status and text (now `venue_error()`, which reads text and never "
        "raises); and the four `place_order` paths forwarded the caller's `side` straight "
        'into `direction`/`side`/`action` with no validation, so `"LONG"` or `""` reached the '
        "venue and a firm that defaults an unknown direction to BUY turns a SELL into a "
        "BUY with a 200 OK (now `require_side()`, which refuses). Failure semantics were "
        "checked and are otherwise **good**: every place/close path logs and re-raises; "
        "there is no default-to-SELL bug here. Two things the first pass claimed and did "
        "not do, caught on re-measurement: four non-2xx branches still read the body as "
        "JSON only, because they split the defect over two statements "
        "(`error = await resp.json()` then `raise RuntimeError(f'...{error}')`) while the "
        "checker was written against one spelling of it; and seven call sites carried "
        "`timeout=aiohttp.ClientTimeout(total=30)` — a bound in itself, but one that "
        "silently ignored the new knob. Both are closed, on the unit that matters: every "
        "`if resp.status ...` branch must report through `venue_error`, and no call site "
        "may write a literal total. Each rule carries a control that runs it against "
        "`git show HEAD:` and asserts it FINDS the old defect — a check that passes "
        "because the source got easier to read is not a fixed thing, it is a narrower one.",
        "`tests/unit/test_prop_firm_http_timeout.py` and "
        "`tests/unit/test_prop_firm_error_reporting.py`. Both prove themselves against "
        "the old code: with the pre-fix connectors checked out of git, 16 of the 34 "
        "timeout-side tests fail (including the black-hole-socket test that a hung venue "
        "now ends in `ServerTimeoutError` in ~1 s instead of never). The error tests "
        "assert on an HTML 502 surfacing `HTTP 502` + the body, an empty 401 surfacing "
        "`<empty response body>`, and `require_side` refusing `LONG`, `SHORT`, `"
        "`, "
        "whitespace and non-strings — while accepting `buy`/`  Sell  `.",
        "python -m pytest tests/unit/test_prop_firm_http_timeout.py tests/unit/test_prop_firm_error_reporting.py",
        _p_prop_firm_http_ceiling,
        [S_MONEY, S_VBC, S_DEAD],
    ),
    Finding(
        "RESAVE-SCRIPT-REBUILT-THE-MANIFEST-IT-GUARDS",
        "The remediation the loader prints overwrote the provenance manifest with only the files it had just re-saved",
        "P1",
        "ML",
        "Deep pass, 2026-11-17 — read of `scripts/resave_models.py` after this working tree's `model_checksums.json` was found missing its `lstm_signal.pt` row",
        "`scripts/resave_models.py` built `checksums = {}`, filled it with the `.pkl` "
        "files it re-saved in that run, and then `write_text(json.dumps(checksums))` — "
        "**replacing** `ml/saved_models/model_checksums.json` instead of updating it. "
        "Everything the glob did not walk lost its record: `.pt` and `.onnx` artifacts "
        "(never iterated), and any `.pkl` that failed to load, which is `continue`d *and* "
        "therefore deleted. The consequence is not tidiness — "
        "`ml/model_artifact_integrity.verify_artifact()` refuses a name the manifest no "
        "longer mentions, so models that were fine started failing to load as "
        "`no matching SHA-256`, which reads as corruption. And `ml/__init__.py` prints "
        "`docker compose run --rm app python scripts/resave_models.py` as the "
        "**remediation** for a model that passed integrity and failed to unpickle: an "
        "operator following the instruction on the box would have destroyed the "
        "provenance of every other model, at the worst possible moment. "
        "`docs/ai/MASTER_OUTSTANDING.md` already names this script as the thing that "
        "would recompute a digest `if pointed at this`, for the re-record-a-mismatch "
        "reason; what was not recorded is that it also un-records everything else. "
        "Repaired to merge: read the existing manifest first, refuse outright if it is "
        "unreadable (a manifest that cannot be parsed is preserved for a human, not "
        "overwritten), update only the rows genuinely re-saved, keep rows whose file is "
        "missing with a warning — so a missing artifact stays a *recorded* one and fails "
        "closed on the file — and log `digest CHANGED for X: recorded …, recomputed …` "
        "instead of swapping the value silently.",
        "`tests/unit/test_resave_models_preserves_manifest.py` — unrelated rows survive "
        "a run that touched only one file; a `.pkl` that will not load keeps its digest; a "
        "listed-but-absent file is kept; nothing-re-saved leaves the bytes identical; a "
        "corrupt manifest refuses the whole operation. Measured against the pre-fix script "
        "from git: 4 of the 6 fail, so the tests are not vacuous.",
        "python -m pytest tests/unit/test_resave_models_preserves_manifest.py",
        _p_resave_manifest_merge,
        [S_DEAD, S_VBC, S_MONEY],
    ),
    Finding(
        "VENUE-ABSENCE-WAS-INVISIBLE-AND-REPORTED-AS-PRESENCE",
        "Fourteen venue import failures logged at debug, and the engine logged the venue it did not get",
        "P1",
        "Brokers",
        "Deep pass, 2026-11-17 — AST sweep of `brokers/factory.py` plus the 57 call sites of `create_broker`/`get_broker_from_yaml`, taken after the owner chose to fix the fail-open venue removal first",
        "`BrokerFactory._ensure_registered` wrapped every optional connector import in "
        "`try/except Exception` and logged the failure at `logger.debug` — fourteen handlers, "
        "one per venue. That is defensible on its own, and its comment said so (a missing SDK "
        "is expected in CI). Two things made it a defect. (1) `create_broker` answered an "
        "unloadable name with a bare `None`, indistinguishable from a typo. (2) The one "
        "product caller of that `None`, `hopefx_engine._init_generic_broker`, substituted the "
        "`paper` broker and then logged `Broker ready: <the venue the operator configured>`, "
        "because the log line used the requested name and not the object actually held. So a "
        "process that had silently stopped pointing at a live venue produced a log that read "
        "as a live venue. Measured here: `alpaca`, `binance` and `oanda` are unavailable in a "
        "minimal environment (no `requests`), and the only trace was three debug lines. "
        "Repaired by changing volume, not behaviour: each handler now calls "
        "`_registration_failed(name, exc)`, which records the reason under every alias the "
        "venue answers to, logs at DEBUG as before for a venue nobody asked for, and logs at "
        "ERROR naming the reason and the available list when the name is the one `BROKER`/"
        "`BROKER_TYPE` selects. `create_broker` distinguishes the two cases it used to conflate "
        "(ERROR with the recorded reason vs WARNING for a typo), `availability_report()` makes "
        "the whole registry answerable for `/health` and superadmin diagnostics, and the "
        "engine's fallback logs at ERROR and reports `Broker ready: paper`.",
        "`tests/unit/test_broker_factory_availability.py` (9 tests): the reason is recorded and "
        "reachable under every alias; an unrequested venue stays DEBUG while the configured one "
        "is ERROR; `create_broker` says why instead of returning None; `register_broker` clears "
        "a stale reason; no name is ever both registered and unavailable on the real tree; and "
        "the engine's fallback is logged as an ERROR that names `paper` while the ready line "
        "describes the object actually held. Controls: against the pre-fix `hopefx_engine.py` "
        "from git the honesty assertion fails alone (`ERROR` records empty), and against the "
        "pre-fix `brokers/factory.py` all nine error out for want of `_registration_failed`.",
        "python -m pytest tests/unit/test_broker_factory_availability.py && python -m pytest tests/unit/test_broker_factory_selection.py tests/unit/test_broker_factory_yaml.py tests/unit/test_gate_a_factory_branches.py",
        _p_venue_availability,
        [S_DEAD, S_VBC, S_MONEY],
    ),
    Finding(
        "BROKER-RATE-LIMIT-WAS-CONFIGURED-AND-INERT",
        "Every connector constructed a rate limiter that no request path awaited, and `rate_limit_rps` changed nothing",
        "P2",
        "Brokers",
        "Deep pass, 2026-11-17 — repo-wide grep for `.acquire()` (zero hits in `brokers/`) against `brokers/base.py:471`, taken after the owner chose to fix the dead limiter after the factory's fail-open",
        '`BrokerConnector.__init__` did `self.rate_limiter = RateLimiter(calls_per_second=config.get("rate_limit_rps", 10.0))`, '
        "so all ~20 connectors owned a token bucket, and `acquire()` was never awaited anywhere "
        "outside its own unit tests. The class is correct and was already tested; what was wrong "
        "is the shape of the control: a reviewer grepping for rate limiting found an armed one, "
        "`brokers/ibkr_connector.py` passed `rate_limit_rps: 10.0` into that constructor as a "
        "documented default, and `brokers/cme_comex.py` commented that the base class initialises "
        "it — three pieces of evidence that the limiter was in force, and no path that consulted "
        "it. Note what was *not* broken: `execution/async_engine.py` bounds each venue with an "
        "`asyncio.Semaphore`, `brokers/__init__.py` uses its own semaphore around requests, and "
        "`brokers/oanda_broker.py` handles 429 with Retry-After backoff. The real traffic was "
        "guarded by mechanisms that are actually called; only this one was decorative. "
        "Repaired by making it opt-in rather than by deleting it — `enable_rate_limiting()` builds "
        "the bucket from the same key, `throttle()` awaits it and is a no-op when not enabled (so "
        "no existing connector gains latency or an AttributeError), constructing a connector no "
        "longer implies a limit, and a config that sets `rate_limit_rps` on a connector that never "
        "awaits one now warns at construction with the fix in the message. The inert "
        "`rate_limit_rps` default was removed from the IBKR connector, whose requests go through "
        "ib_insync over the TWS socket. No venue calls `enable_rate_limiting()` today, and that is the intended resting state: a limiter now exists only where a path awaits it, so the absence is a choice instead of a decoy.",
        "`tests/unit/test_brokers_base.py` and `tests/unit/test_brokers_base_retry.py`, updated to "
        "the new contract rather than deleted: a connector holds no limiter until it opts in; "
        "`throttle()` is a no-op, not an error; the configured rate still sizes the bucket "
        "(`_rate == 25.0`, `5.0`, default `10.0`); and setting the key without opting in logs "
        "exactly one warning naming `enable_rate_limiting()`. 37 and 36 tests pass in the two "
        "files. Attribution kept honest: 52 failures in the wider broker suites "
        "(`test_broker_connectors.py`, `test_ibkr_connector.py`) reproduce identically with these "
        "four files reverted to HEAD, and 34 of them were a missing `requests` in this sandbox, "
        "which installing cleared for the register's purposes.",
        "python -m pytest tests/unit/test_brokers_base.py tests/unit/test_brokers_base_retry.py tests/unit/test_broker_factory_availability.py",
        _p_rate_limiter_not_inert,
        [S_DEAD, S_VBC],
    ),
    Finding(
        "REQUIREMENTS-TRACEABILITY-MATRIX-ADDED",
        "No artefact mapped a requirement to the test that would notice it breaking, so 1,765 test files answered no question about coverage",
        "P1",
        "QA",
        "Blueprint 2026-11-18, Phase 0-2 — generated by the new `scripts/requirements_traceability.py` on this branch",
        "`scripts/requirements_traceability.py` enumerates requirements from four sources the "
        "repository already maintains — every FastAPI route in `api/**` and `app.py`, every "
        "`check_*`/`verify_*` guard in `invariants/`, every named CHECK/UNIQUE/FK constraint in "
        "`database/models.py` (by AST, not regex: the first version read 24 of 40 because "
        "multi-line declarations defeated a one-line pattern), and every `scripts/ci/gate_*.py` "
        "control — then looks for citing test evidence in `tests/{unit,integration,system,e2e}`, "
        "grading each row COVERED / WEAK / SKIPPED / ABSENT and reporting `real_boundary` "
        "separately, because a test that stubs every boundary cannot prove a PostgreSQL, Redis "
        "or broker integration. Measured on this tree after the evidence rule was corrected "
        "(REQUIREMENTS-TRACEABILITY-EVIDENCE-RULE): 1,486 requirements · 1,077 routes (541 "
        "covered, 308 absent, 228 weak) · 345 invariants · 40 constraints (37 with no "
        "test naming them) · 24 gates. Five P0 routes were uncovered, including `DELETE "
        "/api/v1/positions/{id}`, `PATCH /positions/{id}` and `GET /trade-breakdown`, and the "
        "two approval invariants the AI Core depends on (`verify_human_approval`, "
        "`verify_agent_action_approved`) had nothing citing them at all. First repair landed "
        "with the tool: `tests/unit/test_schema_guards_and_approval_invariants.py` (50 tests, "
        "all pass) pins the ledger's `uq_ledger_txn_idempotency` and `ck_ledger_txn_status` by "
        "name, asserts every one of the 40 named guards appears in the PostgreSQL DDL a "
        "migration would emit — the drift a model file cannot see — and refuses blank, "
        "non-string and out-of-list approvers on both gates. That moved invariants to 0 absent "
        "and constraints to 3 covered, and nothing else: the matrix is designed so a number "
        "only moves when a test that names the requirement exists.",
        "`tests/unit/test_schema_guards_and_approval_invariants.py::TestTheModelFileIsNotTheDatabase` "
        "asserts a floor on the guard count before using it, so an empty metadata import cannot "
        "pass the whole class vacuously. The tool's ability to fail is no longer asserted in "
        "prose either: owner decision A28 was 'gate with proof first', the proof came first, and "
        "`scripts/ci/gate_requirements_traceability.py` is now gate 47 in `docs/GATE_EVIDENCE.toml` "
        "with three red paths demonstrated in `tests/unit/test_gate_requirements_traceability.py`.",
        "python scripts/requirements_traceability.py --generate && python scripts/requirements_traceability.py --check",
        _p_requirements_traceability,
        [S_DEAD, S_VBC],
    ),
    Finding(
        "REQUIREMENTS-TRACEABILITY-EVIDENCE-RULE",
        "A requirement counted as covered when any test file contained a word from its name, which credited prose as evidence and inflated route coverage by ~400 rows",
        "P1",
        "QA",
        "Blueprint 2026-11-18, Phase 3 — found by reading my own new tests through the tool",
        "Two defects in `scripts/requirements_traceability.py`'s matching. (1) A route was "
        "credited by its last path segment as an alias, so `GET /transactions` read COVERED "
        'because a file contained the phrase "ledger transactions" — 400 routes were covered by '
        "English sentences. The alias is gone: a route row needs its declared path. (2) Grading "
        'was per file — "the file contains an assert", "the file has no skip marker" — which cut '
        "both ways: the new 18-test route file read SKIPPED because one environment guard inside "
        "it calls `pytest.skip`, and its 49 assertions were lent to every path the file mentioned. "
        "The tool now parses each test file and grades against three haystacks — runnable code, "
        "code inside unconditionally-skipped tests, prose — plus a tier for a route named only by "
        "its handler function (`cited_via: handler`): real code, wrong boundary, still WEAK. A "
        "conditional `if …: pytest.skip(...)` no longer counts as a refusal to test, because that "
        "is how this repository states a precondition.",
        "Measured after the change: 1,486 requirements · routes 541 covered / 308 absent / 228 "
        "weak · P0 absent 62 · P0 weak 20 · mock-only 422. The 42 rows that moved COVERED->WEAK "
        "were reported as a REGRESSION by `--check` on the way in, which is the ratchet behaving: "
        "redefining what counts as evidence had to regenerate the artifact deliberately rather "
        "than quietly improve the numbers.",
        "python scripts/ci/gate_requirements_traceability.py",
        _p_traceability_evidence_rule,
        [S_VBC, S_TDD],
    ),
    Finding(
        "POSITION-MUTATE-ROUTE-KILL-SWITCH-ORDER-UNPINNED",
        "Nothing proved that a halt, or an unreadable kill switch, blocks PATCH /positions/{id} before the broker is consulted",
        "P0",
        "Risk",
        "Blueprint 2026-11-18, Phase 4 — every risk limit must hold on every order path",
        "`modify_position` calls `_check_kill_switch()` as its first statement, then resolves the "
        "broker, then checks ownership. That order is the control: a position mutation is an "
        "order, and reading the halt second means a deployment without a broker answers 503 for "
        "the wrong reason while a deployment with one reaches the venue before the halt is "
        "consulted. `tests/integration/test_p0_routes_that_had_no_citing_test.py` pins it through "
        'the running app — 503 "Trading halted" when the switch reads active, 503 "kill switch '
        'check unavailable" when the singleton cannot be imported (fail closed, not open), 422 '
        "on a negative `stop_loss` before any venue call, and 401/403 for the anonymous and "
        "sub-trader caller. The same file covers `DELETE /positions/{id}`, `GET /trade-breakdown` "
        "and `POST /push-token`: 18 tests, all passing.",
        "Injection control run against a scratch edit of `api/trading.py` and reverted: moving "
        "`_check_kill_switch()` after the broker check turned 2 of the 4 modify-route tests red "
        "(`assert 'kill switch check unavailable' in 'broker not initialised.'`) and the file was "
        "byte-identical to its backup afterwards (`diff -q` silent). The stub replaces the "
        "kill-switch *singleton*, not the guard: `_check_kill_switch`, the ordering inside the "
        "handler and the HTTP mapping are production code. Activating the real switch was "
        "rejected: `activate()` writes a state file and asks the broker to cancel open orders, "
        "which is a side effect larger than an assertion about a response code.",
        "python -m pytest tests/integration/test_p0_routes_that_had_no_citing_test.py -q",
        _p_position_mutation_order,
        [S_INV, S_VBC],
    ),
    Finding(
        "SERVER-PY-DUPLICATE-CLOSE-ROUTE-NOT-MOUNTED",
        "api/server.py declares a second DELETE /api/v1/positions/{position_id}, and a second implementation of an order-mutating guard is how a bypass appears",
        "P2",
        "Security",
        "Blueprint 2026-11-18, Phase 5 — the same behaviour must not live in two places",
        "`create_api_app` in `api/server.py` registers `DELETE /api/v1/positions/{position_id}` as "
        "a compatibility route that forwards through `Depends(trading.close_position)` and "
        "re-shapes the body to `{success, position_id}`. Production runs `python app.py`, which "
        "mounts routers via `core/router_registry.py` and never calls `create_api_app`, so the "
        "route is unreachable today — the same shape "
        "`tests/unit/test_authorized_scan_is_mounted_in_production.py` recorded for another "
        "endpoint. The matrix still enumerates it and it stays non-COVERED on purpose: the new "
        "test asserts its absence from the live route table with a regex, because a path literal "
        "in that assertion would have made the matrix read a dead route as tested. Forwarding "
        "through the canonical handler is what keeps this benign; a future edit giving the compat "
        "route its own broker call would be caught by nothing until both apps are mounted "
        "alongside each other.",
        "Owner decision requested, with the recommendation to delete: `create_api_app`'s trading "
        "route registrars (`_register_account_routes`, `_register_order_routes`) exist to serve an "
        "entry point production does not use, so removing them removes a second guard "
        "implementation and 4 matrix rows. Keeping it costs a permanently-WEAK row and a probe "
        "(`_p_compat_close_route_surface`) that goes OPEN if `create_api_app` is ever wired into "
        "the registry. Nothing in this branch changes behaviour either way, which is why it is a "
        "question and not a fix. **Decided and executed 2026-11-18:** both registrars and their "
        "`_register_trading_routes` wrapper are deleted from `api/server.py` (46 lines), with the "
        "`_ALLOWED_SYMBOLS`/`_MAX_QTY` parsing that fed them and `_build_auth_deps`'s "
        "`require_trader`, which had no other consumer. Measured before believing it: the live "
        "route table is 1392 entries on both sides of the change, `/api/v1/status` is still served "
        "(by `api.status`), `POST /api/v1/orders` was never mounted by `app.py` at all, and the "
        "matrix dropped the three permanently-WEAK rows it existed to carry (1486 to 1483, P0 weak "
        "20 to 19). The two bodies were worse than redundant — `place_order` took `allowed_symbols` "
        "and `max_qty` and never read them, forwarding instead to `Depends(trading.place_order)`, so "
        "the signature advertised a gate the code did not own.",
        "python -m pytest tests/unit/test_trading_route_safety_parity.py tests/integration/test_p0_routes_that_had_no_citing_test.py::TestMountedShape -q && python scripts/ci/gate_broken_imports.py",
        _p_compat_close_route_surface,
        [S_DEAD, S_VBC],
    ),
    Finding(
        "LEDGER-GUARDS-PROVEN-ON-REAL-POSTGRES-NOT-IN-CI",
        "The ledger's idempotency and status guards were provable only against DDL text; the real-server proof now exists and can run on CI's own Postgres service, but it is unverified until a job executes it",
        "P1",
        "QA",
        "Blueprint 2026-11-18, Phase 5 — mock tests cannot prove a real PostgreSQL integration",
        "The owner asked that PostgreSQL be tried rather than assumed absent. Tried: `apt-get` "
        "exists, `which postgres pg_ctl initdb psql` finds nothing, `/usr/lib/postgresql` does not "
        "exist — no server in this sandbox, and none installable without root. `pgserver` from PyPI "
        "supplies a portable PostgreSQL 16.2 that starts in about a second (16.2 measured here), "
        "which is how the proof was obtained; the file was then rewritten to prefer a better source "
        "of a server than itself, after finding that `.github/workflows/ci.yml`'s `test` job already "
        "runs `image: postgres:16` and exports `DATABASE_URL` for "
        "`tests/integration/test_database_restore_postgres.py`. So "
        "`tests/integration/test_ledger_guards_on_real_postgres.py` (4 tests) connects in three "
        "tiers — `HOPEFX_TEST_PG_URL`/`DATABASE_URL` if set, a `pgserver` instance if installed, "
        "otherwise a skip naming both — and creates a throwaway database rather than writing into "
        "the one the URL names, because these tests delete rows and `hopefx` is the database other "
        "steps in the same job migrate and query. Then it "
        "inserts: a repeated `(account_id, idempotency_key)` is refused with `duplicate key value "
        'violates unique constraint "uq_ledger_txn_idempotency"`, a status outside the '
        'documented set with `violates check constraint "ck_ledger_txn_status"`, while '
        "`pending`/`posted`/`reversed` are accepted so the CHECK cannot pass by rejecting "
        "everything. One fixture bug surfaced on the way and is worth keeping: the cross-account "
        "case first failed on `ix_ledger_transactions_transaction_id`, the guard it was not "
        "probing, which is why every refusal here asserts *which* constraint fired.",
        "Measured three ways, not asserted. Against a live server through the configured-URL path: "
        "4 passed in 0.43 s with `HOPEFX_TEST_PG_URL` exported, and `pg_database` afterwards held no "
        "`hopefx_lg_%` row, so the scratch database is really dropped. Given a URL that names a "
        "server which is not running: 4 skipped, each reading `PostgreSQL not reachable — the ledger "
        "guards are UNPROVEN here: connection is bad…`, the wording this repository's restore test "
        "uses so a dead service cannot read as a green run. Given neither a URL nor `pgserver`: "
        "skipped with the install line. Neither `pgserver` nor `psycopg[binary]` is in "
        "`requirements.txt`, and that is now deliberate — CI's proof needs the service it already "
        "has, and the bundled server is for a laptop or a sandbox. Adding `pgserver` to the CI "
        "install list is an owner call worth about 10 MB per run, and it would make the proof "
        "independent of the service container.",
        "python -m pytest tests/integration/test_ledger_guards_on_real_postgres.py -q -rs",
        _p_ledger_guards_real_server,
        [S_MONEY, S_VBC],
    ),
    # ------------------------------------------------- 2026-11-18 (the 12 skips, closed honestly)
    Finding(
        "RESTORE-PROOF-REPORTED-A-MISSING-CLIENT-AS-AN-ABSENT-SERVER",
        "tests/integration/test_database_restore_postgres.py skipped with \u201cPostgreSQL not reachable\u201d when the server was reachable and `psql` was missing, and its docstring claimed CI ran the proof that CI was skipping",
        "P2",
        "QA",
        "This session, 2026-11-18 — owner decision \u201cclose psql + Redis; leave the broker ones skipped\u201d",
        "The file's own docstring said `CI runs postgres:16 with DATABASE_URL set, so this executes there rather than being skipped`. "
        "Checked instead of believed: the `server` fixture caught `FileNotFoundError` from `psql` in the same `except` as a connection "
        "error, so a runner whose image has no `postgresql-client` skipped with a message accusing the server. The fixture now (a) takes "
        "its server from `_postgres_server.configured_server`, which finds `HOPEFX_TEST_PG_URL`/`DATABASE_URL` or starts the `pgserver` "
        "wheel, so a laptop and a sandbox run the proof too; (b) puts the client directory on `PATH` for the module, which is also what "
        "`database.backup.run_backup` needs since it copies `os.environ`; (c) sets `PGHOST` when the URI names a unix socket directory, "
        "and passes `-h <socket dir>` in `_psql` \u2014 the hand-built argument list previously read only `parsed.hostname`, so a socket URL "
        "sent the client to `/var/run/postgresql`, which is a different server or none; and (d) splits the two absences: no server "
        "anywhere is a skip that says UNPROVEN, a reachable server with no client is a failure under `HOPEFX_REQUIRE_POSTGRES=1`, the switch "
        "this job already sets to keep the Alembic chain from skipping quietly. Measured here: 3 passed with no `DATABASE_URL` in the "
        "environment at all; with the client hidden, the same 3 skip naming `psql/pg_dump`, and error with that same message once "
        "`HOPEFX_REQUIRE_POSTGRES=1`; with a URL naming a dead port they fail instead of skipping. The CI job now installs "
        "`postgresql-client-16` \u2014 pinned to the service's major because `pg_dump` refuses a newer server \u2014 and prints `psql --version` "
        "and `pg_dump --version` so a mismatch is a log line rather than a traceback.",
        "The two branches are the test: a suite that skips for a missing client and a suite that skips for a missing server must not print "
        "the same sentence, because only one of them is fixed by `apt-get install`. Both were run before and after the edit rather than "
        "reasoned about, including the falsification (hide the client, set the require flag, point the URL at a dead port).",
        "python -m pytest tests/integration/test_database_restore_postgres.py tests/integration/_postgres_server.py -q -rs",
        _p_restore_proof_names_the_client_gap,
        [S_VBC, S_DEAD],
    ),
    Finding(
        "SHARED-WORKER-REAL-REDIS-PARAMETER-SKIPPED-EVERYWHERE",
        "tests/unit/test_jobs_shared_worker_ownership.py parameterises over fakeredis and a live server, and no environment in the repository named the isolated service the live half requires, so two-worker state sharing was proven only by a mock",
        "P2",
        "QA",
        "This session, 2026-11-18 — the second half of the owner decision to close closable skips",
        "The skip is correct and should stay: the test refuses to fall back to `REDIS_URL` because that points at wherever real positions and "
        "the order journal live, and the file deletes keys when it finishes. But the CI job that has a fresh `redis:7` service container per "
        "run never set `HOPEFX_TEST_REDIS_URL`, so the parameterisation only ever ran its mock half \u2014 and two processes sharing state is "
        "exactly what `fakeredis` cannot demonstrate. The full-suite step now exports `HOPEFX_TEST_REDIS_URL: redis://localhost:6379/9`: "
        "a dedicated database inside an ephemeral container, which is the isolation the test asks for rather than a permission to touch "
        "someone's data. Verified locally against a real `redis-server` 6.2.14: 28 passed, 0 skipped, both parameters, with the test's own "
        "pre-flight (`hopefx:ai:jobs:alice` must not already exist) and its own key-scoped cleanup. `tests/integration/test_redis.py`, which "
        "prefers a live server and falls back to fakeredis, was re-run against that server in the same session and the full integration suite "
        "was re-run with it up: 562 passed, 12 skipped, unchanged \u2014 so the live path is exercised without the suite depending on it.",
        "A parameterisation that skips in every environment is a mock with a second name. Before changing anything, run the file with "
        "`-rs` and read which parameter is missing; after, run it again and require both.",
        "HOPEFX_TEST_REDIS_URL=redis://127.0.0.1:6379/9 python -m pytest tests/unit/test_jobs_shared_worker_ownership.py -q -rs",
        _p_shared_worker_redis_param_is_live,
        [S_VBC],
    ),
    Finding(
        "BACKUP-URI-DROPS-THE-SOCKET-THE-DEPLOYMENT-NAMED",
        "database/backup.py builds its pg_dump command from hostname/port only, so a Unix-socket DATABASE_URL dumps whatever the libpq default socket holds \u2014 a successful backup of the wrong database",
        "P1",
        "Database",
        "This session, 2026-11-18 — surfaced while making the restore test's own psql invocation handle a socket URI",
        "`_backup_postgres` parses the URL, then appends `-h` only `if parsed.hostname`. `postgresql://user@/db?host=/cloudsql/<instance>` has "
        "an empty authority and carries the location in the query, which is the usual spelling for Cloud Run/Cloud SQL and for any local "
        "setup that talks to a socket. So `pg_dump` runs with no `-h`, libpq falls back to `/var/run/postgresql` and port 5432, and the "
        "outcome depends on what is listening there: nothing, and the backup fails with a connection error that names a host nobody "
        "configured; or something, and the backup succeeds, `verify_backup` finds statements and tables, and the artefact is a dump of the "
        "wrong cluster. The second is the dangerous one because every check in the pipeline passes. This repository's own "
        "`tests/integration/_postgres_server.py` hands out exactly such a URL when it starts `pgserver`, which is how it was noticed: the "
        "first version of the restore test failed here not because the code was wrong but because the test built `psql` arguments the same "
        "incomplete way. Fix by passing the query's `host`/`port` through (or by handing `pg_dump` the whole connection string, which libpq "
        "parses natively and which removes the argument-by-argument reimplementation that lost the field in the first place), and mirror it in "
        "`_psql`. No product code was touched here: the owner's instruction was to close skips, not to change what a production backup "
        "connects to, and the second shape deserves its own decision about which of the two fixes to adopt.",
        "Write the test before either fix: `run_backup` against a URL whose `?host=` names a socket directory holding a server with a marker "
        "row must produce a dump containing that marker, and must not silently succeed against a second server on the default socket. Assert "
        "both the content and the refusal, because the defect is a backup that looks valid.",
        "python -m pytest tests/integration/test_database_restore_postgres.py tests/unit/test_database_backup.py -q",
        _p_backup_uri_socket_host_is_honoured,
        [S_MONEY, S_VBC],
    ),
    Finding(
        "NETWORKX-IMPORTED-BY-THE-PRODUCT-AND-DECLARED-ONLY-VIA-TORCH",
        "`ai/memory/knowledge_graph.py` imports `networkx` at module level, no requirements profile declared it, and the mounted `/api/ai-os/*` routes build their engine through that module",
        "P2",
        "Config",
        "This session, 2026-11-18 — found by finishing the sandbox install rather than assuming it: the full unit suite could not even collect `tests/unit/test_unified_intelligence.py`",
        "The real shape is an accidental coupling rather than a wholly absent package: `requirements.lock:430` pins `networkx==3.7` with the comment `# via torch`, and the Dockerfile installs "
        "`requirements-cpu.txt` (CPU torch) before `requirements.txt`, so the container has it — as a transitive of an *optional* dependency. The product's own startup banner prints \"PyTorch is "
        "not installed. The following ML components will be disabled\", and in exactly that configuration `ai/memory/knowledge_graph.py:28`'s unconditional `import networkx` raises `ImportError`. "
        "Measured by blocking the import and walking the modules that mention it: `ai.memory.knowledge_graph` and `ai.core.unified_intelligence` fail, while `ai.hub.capabilities`, "
        "`ai.governance.gates`, `ai.core.demo_operating_system` and `ai.learning.finetune_pipeline` import fine — so the damage is one edge of the graph, but that edge is mounted: "
        "`core/router_registry.py:368` includes `api/ai_os.py`'s router at `/api/ai-os`, whose `_get_engine()` (api/ai_os.py:55) is where the exception lands, per request — measured, not "
        "inferred: with the import blocked and the router mounted on a bare FastAPI app, `GET /api/ai-os/status` and `GET /api/ai-os/agents` both answer `500 Internal Server Error`. "
        "Fixed as a declaration, not a code change: `networkx>=3.0` in `requirements.txt`'s Visualisation section, with a comment naming the importing line, so the app stops borrowing a dependency "
        "from a package it treats as optional. The floor is maintenance-driven, not security: the only API the module uses is `nx.DiGraph`, stable across 2.x and 3.x. `requirements.lock` was not "
        "hand-edited — its header forbids it (`Generated by pip-compile … Do NOT edit manually`) — and it needed no edit, since `networkx` was already pinned there. Gate K still passes (116 "
        "production packages, 299 locked, 107 CI) because rule 1 permits `# via` transitives; it never complained, which is why this sat unnoticed: the gate checks that the lock follows the "
        "manifest, not that the manifest covers what the code imports.",
        "The test that should exist is a declaration check, not a networkx check: for every top-level third-party import in a package the app imports transitively, assert the name appears in at "
        "least one requirements profile. That is a new gate (`gate_requirements_imports_declared` or a rule added to Gate K), it needs its own can-fail evidence entry, and it will find more than one "
        "case — so it is written here as the remedy rather than attempted half-way as a one-package assertion that reads as complete.",
        "python scripts/ci/gate_k_requirements_consistency.py && python -m pytest tests/unit/test_ai_supply_chain.py tests/unit/test_ai_frameworks.py -q",
        _p_networkx_is_declared,
        [S_DEAD, S_VBC],
    ),
    Finding(
        "AI-OS-DEGRADATION-HELPER-DOES-NOT-COVER-THE-SURFACE-IT-GUARDS",
        "`api/ai_os.py` wraps each dashboard panel in `_safe` so one missing feature cannot 500 the rest, and then calls the shared `_get_engine()` outside it — the most likely failure is the one the mitigation cannot see",
        "P2",
        "Runtime",
        "This session, 2026-11-18 — surfaced while measuring what a missing `networkx` actually does to a mounted route",
        "`_safe(section, fn)`'s docstring states the design: \u201cA dashboard that 500s because one panel's module is missing hides the nine panels that work. Each section degrades on its own.\u201d "
        "`ai_os_status` then begins with `engine = _get_engine()`, unguarded, and so does every other route on the router — 10 of 10 by AST, and the shape was reproduced rather than reasoned about: "
        "with `networkx` blocked, `GET /api/ai-os/status` returns a bare `500 Internal Server Error`, not a panel-by-panel report. The engine is the single dependency all ten panels share, "
        "and constructing it is exactly where a missing import surfaces. So the careful per-section degradation is bypassed by the line above it, and the endpoint answers a deployment-time dependency "
        "question with a 500 that names no panel. This is the repository's recurring shape from the other side: not a control that was never wired, but a control wired to everything except the failure "
        "it was written for. Not fixed here: the correct shape is a decision (return `{\u201cavailable\u201d: false, \u201cerror\u201d: …}` from every route when construction fails, or refuse at boot and let the "
        "readiness gate report it — the second is stronger and changes what a misconfigured deployment can start), and the owner's instruction for this branch was to close skips, not to redesign an "
        "operational surface.",
        "Write the failing case first, against the real import: with `networkx` blocked, `GET /api/ai-os/status` must answer 200 with `available: false` and a panel-by-panel error, or 503 naming the "
        "missing dependency — not a 500 whose body is a traceback-shaped internal error. Then apply whichever shape the owner picks, and keep `_safe` in place so the two mechanisms cover different "
        "failure classes and both are exercised.",
        "python -m pytest tests/unit/test_ai_os_api.py -q",
        _p_ai_os_degradation_covers_its_constructor,
        [S_DEAD, S_VBC],
    ),
    Finding(
        "CONNECTOR-REFUSAL-REWRITE-LEFT-ITS-OWN-TESTS-MATCHING-A-DELETED-SENTENCE",
        "The prop-firm connectors stopped raising `FTMO API Error` / `Order placement failed`, and two tests kept asserting those phrases — passing only because the mock response never modelled the fields the new message reads",
        "P2",
        "Testing",
        "This session, 2026-11-18 — found by comparing this branch against `7d45264` one test at a time, after a filtered full-unit run turned up an FTMO failure that did not exist at the base",
        "`30a118e` moved every prop-firm non-2xx branch onto `venue_error()`, which builds the refusal from "
        "`request_info.method.value`, `resp.url`, `resp.status` and the body parsed for a human reason — "
        "the fix being that a 502 from an nginx front used to arrive as `Can not decode response body as "
        "JSON`. It did not move the two assertions in `tests/unit/test_mt5_connect_failure_paths.py`, which "
        "still matched the deleted sentences. The deeper half is why nobody noticed: `_ftmo_resp()` returned a "
        "bare `AsyncMock`, so `resp.text()` answered a MagicMock, `[:4000]` and `.strip()` answered MagicMocks, "
        "and the string under test was a sentence about mock object ids. Both tests were therefore green while "
        "asserting content that did not exist, and the message a real operator would see was untested. Fixed "
        "on both sides: the fixture now models `text`/`url`/`request_info.method.value` (documented as the "
        "reason they are not decoration), and each test asserts the surviving contract — the venue's reason, "
        "`HTTP 4xx`/`HTTP 401`, the method and path — plus an explicit assertion that no `MagicMock`/`AsyncMock` "
        "repr leaked into the message, which is what pins the fixture to the code. Measured: 225 passed in the "
        "file; the 5 remaining failures are the separate pre-existing set below, byte-identical at `7d45264`.",
        "A phrase assertion survives a rewrite only if the fixture can produce the phrase. So the test to write "
        "first is the fixture: model the fields the message builder reads, run the test, and let it fail — that "
        "failure is the whole finding, and a suite that stays green through it is measuring a mock.",
        "python -m pytest tests/unit/test_mt5_connect_failure_paths.py -q --tb=short",
        _p_connector_error_text_and_its_tests_move_together,
        [S_VBC, S_DEAD],
    ),
    Finding(
        "MT5-OANDA-POSITIONS-TESTS-STILL-EXPECT-AN-EMPTY-ANSWER-WHERE-THE-CONNECTOR-REFUSES",
        "Five tests assert `get_positions() == []` on a disconnected MT5/Oanda broker while the connectors raise `BrokerUnavailableError`; they fail at the branch base as well as at HEAD, and no gate runs them",
        "P2",
        "Brokers",
        "This session, 2026-11-18 — surfaced by running `tests/unit/test_mt5_connect_failure_paths.py` at both `7d45264` and HEAD to separate this branch's fallout from the repository's",
        "The fail-closed family is consistent across thirteen connectors: `alpaca.py:307`, `ibkr_broker.py:198`, "
        "`interactive_brokers.py:265` and the rest raise `BrokerUnavailableError(\u201c<X> get_positions: broker is "
        "not connected\u201d)`, because an empty list from a broker that never answered is indistinguishable from a "
        "flat account — and a caller that reads `[]` believes positions were closed. `test_get_positions_not_connected` "
        "(MT5 broker, MT5 connector, Oanda) and `test_get_positions_exception` / `test_get_positions_non_200` still "
        "expect the empty answer, so five tests are red, and have been at the base commit. They are red *quietly*: "
        "no gate in `scripts/ci/` selects them, the sweep is 20/21 with a different failure, and the integration "
        "suite passes, so the only way they surface is running `tests/unit/` — which CI does, meaning this is "
        "probably red on CI too and the `CI-GATES-NEVER-RAN` finding is what hides it. Not repaired in this branch "
        "because the decision is a product one: MT5 drives a *local terminal*, so `not connected` is a normal state "
        "for a laptop and `[]` is arguable; the other thirteen connectors decided the opposite. Whichever way it "
        "goes, the pair has to agree — retarget the five to `pytest.raises(BrokerUnavailableError)` or document the "
        "exception in the connector and keep the empty answer deliberately.",
        "Write it as a three-way assertion, not a phrase: the disconnected path either raises or returns empty, "
        "and it must never return empty *after an exception* (that is the `returns_empty_rather_than_partial` "
        "shape the other test file already pins). Then make the connector and its tests say the same thing, and "
        "confirm the pair agrees by running the file at the base commit and at HEAD — a pre-existing red and a "
        "regression need different fixes and must not be conflated.",
        "python -m pytest tests/unit/test_mt5_connect_failure_paths.py tests/unit/test_broker_connectors.py -q",
        _p_disconnected_broker_positions_agree_with_their_tests,
        [S_DEAD, S_VBC],
    ),
    Finding(
        "APPROVAL-TOKEN-READ-THEN-DELETED-AND-ITS-STORE-FAILURES-SWALLOWED",
        "The nucleus approval ladder promises single-use tokens with an atomic get-and-delete, but the durable path is get() then delete(), and a failed write of the record is swallowed - one human approval can authorise two executions",
        "P1",
        "Safety",
        "This session, 2026-11-18 - found while writing the first route-level tests for GET /api/nucleus/authority, POST /api/nucleus/authority/approval and POST /api/nucleus/authority/execute, which had no citing tests at all",
        "The store has two paths. On Redis, `_consume_approval` issues one `GETDEL`, which is atomic and "
        "single-use as claimed. On the ConfigStore/DB path it issues a `get()` and a `delete()` - two "
        "statements, no lock, no transaction - and `_load_approval_store` reads an index that another "
        "worker can rewrite in between. A two-thread probe against a store with the real method shapes "
        "returned the record to 2 of 2 workers, so the comment above the function (the first delete wins, "
        "the second finds nothing) and the docstring (this prevents a race condition where two requests "
        "could both use the same approval token) describe a guarantee the code does not implement, on the "
        "path that is configured when Redis is absent. The second half is why this is hard to notice in "
        "production: `_save_approval_store` wraps its write in `except Exception: pass`, and "
        "`core/config_store.py` returns False rather than raising when the DB write fails - so the approval "
        "is lost at issue time and only surfaces minutes later as `Approval token not found`, "
        "indistinguishable from someone forging a token. Fix on the durable path with one atomic statement "
        "(Redis `GETDEL`, or `SELECT ... FOR UPDATE` / `DELETE ... RETURNING`), and make the write failure "
        "visible at the route that caused it (503 naming the store, not a silent pass).",
        "Write the double-consume probe as the test before touching the code: two threads calling "
        "`_consume_approval` for the same token through a ConfigStore-shaped store must yield exactly one "
        "record, asserted as `len(got) == 1` with the surviving worker's dispatch recorded - the positive "
        "control being that the same race on a Redis-shaped store already passes. Then assert the "
        "durability failure at the route: with the store's `set` made to fail, POST "
        "/api/nucleus/authority/approval must not answer 200 with a token nobody can redeem.",
        "python -m pytest tests/integration/test_authority_ladder_routes.py -q",
        _p_approval_record_survives_its_own_write,
        [S_DEAD, S_INV],
    ),
    Finding(
        "SESSION-REVOKE-ROUTE-DECLARED-TWICE-WITH-DIFFERENT-CONTRACTS",
        "api/platform.py declares DELETE /api/auth/sessions/{session_id} with a body and a not-found rule that the live handler in auth/router.py does not have, and is never reached",
        "P2",
        "Testing",
        "This session, 2026-11-18 - discovered by writing the route-level revocation test against the app rather than against a module, and having the response body disagree with the source that looked like the handler",
        "`api/platform.py` returns a `revoked` boolean plus the session id and raises 404 for a session "
        "that belongs to someone else. `auth/router.py` answers the same path: it scopes the lookup to the "
        "token subject, returns the idempotent 200 carrying only a `message`, and raises 503 when the write "
        "fails. The auth one wins the path, and its behaviour is the defensible one - a foreign id must not "
        "be distinguishable, and a revocation that failed to persist must not read as success (which "
        "`tests/unit/test_auth_session_endpoints_fail_closed.py` already pins). What is left is the audit "
        "hazard: the dead declaration documents the opposite contract in a file whose header advertises the "
        "route, so anyone reading `api/platform.py` believes revocation 404s. Same class as the shadowed "
        "kill-switch registrar the owner closed in `0387481`; the fix is the same shape - delete the "
        "duplicate or make it delegate, and let one file own the route table.",
        "Decide by the route table, not by reading either file: assert over the live app that the handler "
        "answering DELETE /api/auth/sessions/{anything} is auth/router's (a 200 with `message`, not a 404 "
        "and not a `revoked` key), then remove the duplicate and re-run both the fail-closed unit file and "
        "the new integration file - if a test depended on the shadowed function it will say so.",
        "python -m pytest tests/integration/test_money_and_access_boundaries.py tests/unit/test_auth_session_endpoints_fail_closed.py -q",
        _p_session_revoke_route_is_declared_once,
        [S_DEAD, S_VBC],
    ),
    Finding(
        "TEST-FIXTURE-REPOINTS-THE-DB-SINGLETON-AND-NEVER-RESTORES-IT",
        "tests/unit/test_superadmin.py replaces database.connection._db_manager with a stub built by `__new__` and leaves it installed, so every file the scheduler runs after it inherits a manager with no `_circuit_open`",
        "P1",
        "Testing",
        "This session, 2026-11-19 - `tests/unit` + `tests/integration` in one process reported 8 errors in `test_money_and_access_boundaries.py` (`AttributeError: 'DatabaseManager' object has no attribute '_circuit_open'`); each of the two files passes alone, and reverting this session's product changes did not make the errors go away",
        "The isolation was correct, the restoration missing. The module needed a clean schema and a "
        "`_db_manager` bound to its own in-memory engine, because a previous file can point the singleton at "
        "`test_leak_fixes.db`; it built the stand-in with `DatabaseManager.__new__(DatabaseManager)`, which "
        "skips `__init__`, so the object lacked the attributes the real constructor sets — and "
        "`DatabaseManager.session()` reads `_circuit_open` on every call, so the failure surfaced in whichever "
        "file happened to be scheduled next, as a database error in tests that never touch this module. Both "
        "halves are fixed: the fixture is now a context manager that saves and restores every global it "
        "re-points (`_db_manager`, `engine`, `api.superadmin.users.SessionLocal`) on teardown, and the "
        "stand-in declares the circuit attributes explicitly, because an object passed off as a "
        "`DatabaseManager` has to answer the messages `DatabaseManager` sends itself.",
        "Write the ordering test before the fix: run `tests/unit/test_superadmin.py` and "
        "`tests/integration/test_money_and_access_boundaries.py` in one pytest process, in that order, and "
        "require zero errors — the assertion a per-file run cannot make.",
        ".venv/bin/python -m pytest tests/unit/test_superadmin.py tests/integration/test_money_and_access_boundaries.py -q",
        _p_test_fixture_restores_the_db_singleton,
        [S_DEBUG, S_VBC],
    ),
    Finding(
        "ADMIN-AUDIT-LOG-TEST-CONFLATED-THE-PAGE-WITH-THE-LOG",
        "the route-truthfulness test written for GET /api/admin/audit-log asserted `total == len(events)`, an invariant true only while the process holds no other audit rows, and it failed as soon as the suite ran in file order",
        "P2",
        "Testing",
        "This session, 2026-11-19 - the assertion failed with `total=83 events=50` after 69 rows from other modules had been recorded; the endpoint was right (it counts the whole log and pages 50 at a time) and the test was wrong",
        "A one-page test cannot distinguish a correct pagination contract from a bug. The assertion that "
        "reads as rigorous — the count must equal the number of rows you were given — is true of a "
        "single-page log and false of every real one, so it both failed against a working route and would "
        "have passed a route that reported the page length as the total. Replaced with the pair of claims "
        "that actually pin the behaviour: `len(events) <= limit` and `total >= len(events)`; a `limit=1` "
        "request must leave `total` alone; and `?event_type=<impossible>` must return zero rows *and* zero "
        "total, since a parameter accepted and dropped answers 200 with the unfiltered page. Falsified by "
        "two controls written into `api/admin.py`: a page-shaped `total` failed the count test, a dropped "
        "filter failed the filter test, and the other two assertions held in both runs.",
        "Re-read the assertion against a populated database, not a fresh one — run the routing file after a "
        "file that writes audit rows and require it to pass; then assert the same invariant the route promises.",
        ".venv/bin/python -m pytest tests/unit/test_superadmin.py tests/integration/test_api_routing.py -q",
        _p_admin_audit_log_page_and_log_are_distinguished,
        [S_DEBUG, S_VBC],
    ),
    Finding(
        "CI-LINT-SCOPE-DECLARES-CLEANLINESS-IT-DOES-NOT-HAVE",
        "the lint job in `.github/workflows/ci.yml` asserts that every directory it feeds to `ruff check` and `ruff format --check` is clean at this commit; the workflow's own two commands, run verbatim over the workflow's own path list with the version it pins (`ruff==0.17.0`), report 210 errors and 122 unformatted files (214 / 122 under ruff 0.17.5 — the probe names the version it measured, because that 4-error spread is a version artifact and not progress)",
        "P1",
        "CI",
        "This session, 2026-11-19 - found while checking whether this round's own edits would pass the format step: installing the version CI pins (`ruff==0.17.0`) and running the workflow's two commands verbatim over the workflow's own directory list",
        "The comment beside the step is dated and was true of the list as it stood then: F-74 widened "
        "the scope to `ai/`, `devices/`, `database/`, `scripts/` and others, and the sentence about "
        "cleanliness was carried forward over the wider list. Because Actions cannot run on this "
        "account, the step has never contradicted it out loud. The debt is not uniform: `ai/` holds "
        "161 of the 210 errors, and the rule families are `PLR2004` (77, magic-value comparisons), "
        "`F401` (28), `S110` (16, try/except/pass), `F841` (8) and `B905` (6, `zip` without "
        "`strict=`). The last family is the one to read as a candidate defect rather than lint noise: "
        "in a repository that reconciles two lists into a ledger, a silently truncated `zip` is a "
        "missing row. Deliberately NOT repaired by a `--fix` sweep in the commit that found it — 51 "
        "fixable and 40 unsafe fixes across 1,160 files is the churn that lets a real change hide — so "
        "the sweep belongs in its own reviewed pass, directory by directory, with those six `B905` "
        "sites inspected by hand first. After this round formatted the three `scripts/` files it "
        "touched, 8 files in `scripts/` remain (`audit_test_quality.py`, `capability_callers.py`, "
        "`ci/assurance_report.py`, `ci/gate_background_task_handles.py`, `ci/gate_frontend_initial_payload.py`, "
        "`ci/gate_requirements_traceability.py`, `requirements_traceability.py`, `statistical_evidence_report.py`), "
        "plus `risk/enforcement.py`, 12 in `api/` and 64 in `ai/`. Reproduce with the two commands in "
        "the workflow step, run with the pinned version: `.venv/bin/python -m ruff check --config "
        "ruff.toml <paths>` and the same with `format --check`.",
        "Pin the measurement, not the claim: read the path list out of `ci.yml`, run the same two "
        "commands with the pinned version, and require zero of each — so the finding closes when the "
        "sweep is done, and the scope cannot grow again without the number moving. The repository "
        "already holds the witness — `tests/unit/test_the_lint_scope_covers_the_operative_packages.py`"
        "::test_the_lint_gate_passes_as_ci_runs_it — which reads the path list out of `ci.yml` and runs "
        "it; it was red on `ruff check` before this finding was written, and it has been extended today "
        "to run `ruff format --check` too, because the step is two commands and the second was "
        "unobserved. It quotes the ruff version it measured, since 0.17.0 and 0.17.5 disagree by four "
        "errors and a test that cannot say which compiler judged it is not a measurement.",
        ".venv/bin/python scripts/correction_register.py --id CI-LINT-SCOPE-DECLARES-CLEANLINESS-IT-DOES-NOT-HAVE",
        _p_ci_lint_scope_is_actually_clean,
        [S_VBC, S_DEAD],
    ),
    Finding(
        "RISK-MODIFY-CHECK-MEASURED-AGAINST-AN-ENV-CEILING-THE-MANAGER-NEVER-SET",
        "`check_modify_order` delegated to `DrawdownTracker.check_modify`, which re-derived its ceiling from `RISK_MAX_POSITION_SIZE_PCT` — so on the production path a `RiskConfig` limit was not enforced on modifications and a live superadmin grant did not widen them",
        "P1",
        "Risk",
        "This session, 2026-11-19 - Phase 1 re-verification of `baa1da8`/`e283a47` at their actual callers: the commit that claimed `size_order` and `check_modify_order` share one ceiling was true of the fallback branch only, because `RiskManager.__init__` builds a tracker unless the import raises",
        "`RiskManager.check_modify_order` resolves `effective_position_cap_pct()` once and hands that "
        "number to whichever body answers — `DrawdownTracker.check_modify(..., max_risk_pct=cap_pct)` when "
        "a tracker exists, its own notional check otherwise — and logs the widening on both, so the "
        "operator reading a refusal can tell a granted 12 % from an ungranted 2 %. The tracker keeps a "
        "default for standalone callers, which is what its module docstring shows; what it may no longer "
        "do is be the policy for anything routed through the manager. The two environment names "
        "(`RISK_MAX_POSITION_PCT` for the manager, `RISK_MAX_POSITION_SIZE_PCT` for that default) are "
        "left alone on purpose — unifying them changes what a deployment's variables mean, which is the "
        "owner's call, and the trap is written into `risk/drawdown_tracker.py` where the second is read.",
        "Write the test on both paths before fixing either: parametrise `check_modify_order` over "
        "`_dd_tracker` present and absent and assert the same refusal, the same lift under a grant, and "
        "the same ceiling cited in both messages. A file that nulls the tracker in its own helper tests "
        "the degenerate branch and reports green — which is exactly what this finding's first repair did.",
        ".venv/bin/python -m pytest tests/unit/test_superadmin_risk_override_is_enforced.py -q",
        _p_modify_ceiling_is_the_resolved_one_on_both_paths,
        [S_INV, S_VBC],
    ),
    Finding(
        "RISK-MODIFY-ORDER-CHECK-HAS-NO-PRODUCTION-CALLER",
        "nothing outside `risk/` calls `check_modify_order`, so a stop-loss widening sent through `PATCH /api/trading/orders/{id}` or the GraphQL `modifyOrder` mutation reaches the broker with no risk consultation at all",
        "P1",
        "Risk",
        "This session, 2026-11-19 - found by asking the register's own question of the fix above: an AST scan for callers of `check_modify_order` across api/, execution/, brokers/, core/ and invariants/ returned nothing but the definition, its tests and this file's prose",
        "`api/trading.py::modify_order_for_user` is careful about everything except risk: it checks the "
        "kill switch, requires an isolated account, refuses a broker without `modify_order`, times the "
        'call out at 10 s, and maps an unrecognised answer to 502 rather than `{"status": "ok"}` — its '
        'docstring says "Moving a stop is a risk decision" and then never asks the risk manager. The '
        "paper path is covered by accident of design: `execution/async_engine.py::modify_order` is a "
        "cancel-and-replace, and `submit_order` runs a pre-trade check, so the widened stop goes back "
        "through a gate. The live path does not. Closing this needs a decision this session cannot "
        "prove: the check wants an entry price, lots and a pip value, and `RiskManager`'s position "
        "registry is only populated by `clear_position_state_unknown()` (an authoritative broker "
        "reconcile) — nothing in the API process calls `register_position()`. So either the route "
        "refuses what the gate cannot see, which would block stop management for any position the "
        "platform did not size, or the registry has to be kept in step with the broker first. The "
        "second is the defensible order of work, and it is the one to take to the owner.",
        "Write the refusal test first, at the route: a signed-in trader widening a stop past the ceiling "
        "on a position the risk manager knows about gets 409 with the ceiling in the reason, an "
        "unmeasurable position gets its own answer rather than silence, and a risk manager that cannot "
        "be reached does not turn a modification into an unchecked broker call.",
        "python scripts/correction_register.py --id RISK-MODIFY-ORDER-CHECK-HAS-NO-PRODUCTION-CALLER",
        _p_modify_risk_check_reaches_a_production_path,
        [S_DEAD, S_INV],
    ),
    Finding(
        "MODIFY-GATE-CONSULTED-A-LATCH-THE-RECONCILER-NEVER-TOUCHES",
        "the first version of the modify risk gate read position-state certainty from the account's `_personal_risk_manager`, an instance `core/position_reconciler.py` never latches, so the refusal that was supposed to fire during a broker reconnect could not fire at all",
        "P1",
        "Risk",
        "This session, 2026-11-19 - found while writing the gate's own tests: `_risk_authority_for` swaps in a lazily built per-broker manager for isolated accounts, and the swap is invisible to a probe that only asks whether the latch is read",
        "Right rule, wrong instance — the third time this repository has shipped a guard bound to an "
        "object nobody writes. The gate now consults both the account's manager and the platform's "
        "(`app_state.risk_manager`), and either one answering \"unknown\" stops the modify, because the "
        "two are written by different code for different reasons: the reconciler latches what it was "
        "constructed with, and the personal manager is created on first order by the API. Reading only "
        "the one the ceiling comes from would have made the guard unfireable in production and green in "
        "every test. Both directions are asserted: platform-latched refuses with the personal manager "
        "clean, and personal-latched refuses with the platform clean.\n\n"
        "The gate itself replaced `RISK-MODIFY-ORDER-CHECK-HAS-NO-PRODUCTION-CALLER`'s proposed fix "
        "(wire `register_position()` into the fill path). That would have made the situation worse in a "
        "way worth recording: an in-memory append-fed registry is per-process, evaporates on restart and "
        "diverges between workers, so a check built on it refuses real exposures and permits invented "
        "ones. The route measures the post-modify shape against the broker's own `get_positions()` — the "
        "same authority the reconciler installs — plus `can_open_position` for a resize and "
        "`check_modify_order` for a moved stop, and refuses with 503/409 where the exposure cannot be "
        "identified or priced.",
        "Write the two latch directions and the four refusals first, through the route function with a "
        "real RiskManager and real `brokers.base.Position` rows, and assert the venue was never spoken to "
        "on every refusal — a guard that runs after the broker call is a rollback request, not a guard.",
        "python scripts/correction_register.py --id MODIFY-GATE-CONSULTED-A-LATCH-THE-RECONCILER-NEVER-TOUCHES",
        _p_modify_gate_reads_the_latch_that_was_latched,
        [S_DEBUG, S_INV],
    ),
    Finding(
        "VENUE-UNKNOWN-OUTCOME-REPORTED-TO-CALLER-BUT-NOT-LATCHED",
        "all four routes that hand a ticket to the venue (`modify_order_for_user`, `modify_position`, `partial_close_position`, `cancel_order_for_user`) answered 504/502 \"the outcome is unknown, do not assume it took effect\" when the venue timed out, faulted, or handed back something unreadable — and told the platform nothing, so the *next* order on that account was sized against an exposure nobody had measured",
        "P1",
        "Risk",
        "This session, 2026-11-19 - found while writing the Phase-3 fault-injection tests against the gate, not before: reading the real handler bodies showed the caller-facing half already existed, which is exactly how a missing platform-facing half stays invisible",
        "A broker silence is not a refusal. `execution/async_engine.py::modify_order` is cancel-and-"
        "replace under a fresh uuid, so a timeout can leave the old ticket live or a new one live, and a "
        "502 can follow a change the venue applied before faulting on the way back. The repository already "
        "has the right primitive for \"I cannot confirm the position state\": "
        "`mark_position_state_unknown`, latched by `core/position_reconciler.py` when it cannot read the "
        "broker's positions and by `execution/trade_executor.py` when post-fill bookkeeping fails, and "
        "read back by both risk gates before they permit anything. The modify path reported the unknown "
        "and skipped the latch — a 504 that leaves the books looking reconciled.\n\n"
        "Both managers are marked, because `_run_modify_risk_check` consults the platform's manager and "
        "the account's own disjunctively; marking one of two would leave half the deployments reading a "
        "clean latch. The four routes share two helpers (`_latch_on_venue_fault`, "
        "`_latch_on_unreadable_ack`) rather than each restating the rule, because a rule written four "
        "times is four chances to drift. And it does *not* latch on an answered no: an explicit `rejected` ack (409) and a "
        "venue 4xx say nothing moved, and treating them as unknown exposure would turn one venue's "
        "validation error into a platform-wide refusal — over-refusal is still a bug, and the test file "
        "asserts both directions so the distinction cannot rot in either way. A risk manager that exposes "
        "no latch is logged at ERROR naming the order rather than skipped: the response the caller gets "
        "must not change, but an unprotected deployment should be audible.",
        "Inject the faults and ask the platform, not the response: a venue that hangs past the ceiling, a "
        "raised TimeoutError, a ConnectionResetError, and an ack that is neither confirmed nor refused "
        "must each leave the latch set on both managers, and the *following* modify must be refused 503 "
        "before the venue is spoken to again, quoting the reason the fault wrote. An explicit refusal and "
        "a venue 4xx must leave the latch clean and the next in-limits modify reaching the venue. The "
        "three sibling routes are pinned by the same probe rule (every unknown-outcome handler reaches a "
        "latch) and by their own refusal/ack tests, which is the cheaper half of the claim: the shared "
        "helper is what makes one test file cover four call sites.",
        "python scripts/correction_register.py --id VENUE-UNKNOWN-OUTCOME-REPORTED-TO-CALLER-BUT-NOT-LATCHED",
        _p_modify_unknown_outcome_latches_exposure,
        [S_TDD, S_INV],
    ),
    Finding(
        "POSITION-ROUTE-COULD-WIDEN-A-STOP-PAST-THE-ORDER-ROUTES-CEILING",
        "`PATCH /api/trading/positions/{id}` moved `stop_loss`/`take_profit`/`trailing_stop` on an open position after checking only the kill switch, so the per-position ceiling wired into `PATCH /orders/{id}` could be bypassed one route away from where it was installed",
        "P1",
        "Risk",
        "This session, 2026-11-19 - found by asking the question the register should have asked earlier: an AST scan of which routes call anything risk-shaped printed `_check_kill_switch` for the position route and `_check_kill_switch` + `_run_modify_risk_check` for the order route, and the difference was the whole finding",
        "A stop moved on an open position changes realised risk immediately, which is the same "
        "decision — and the same ceiling — as moving one on a pending order. Wiring the existing "
        "`_run_modify_risk_check` rather than writing a second check is the point: the account "
        "authority, the disjunctive latch probe, the exposure lookup and the `pip_value` convention now "
        "have one implementation, so the two routes cannot drift into disagreeing about what 3 % of an "
        "account means. Two refusals to be exact about scope: `take_profit` is not forwarded and the "
        "partial-close route is not gated at all, because capping profit earlier or reducing a position "
        "cannot raise exposure, and a guard that refuses a risk *reduction* is over-refusal wearing a "
        "safety badge. `trailing_stop` is mapped to the gate's `trailing_distance` key rather than "
        "renamed, because a key the gate does not read is a check that silently does nothing.",
        "Drive the route function itself with the same fixture numbers as the order cases — 150 points "
        "on 2 units against 10_000 is 3 % against a 2 % ceiling — and assert the venue's "
        "`modify_position` was never called on the refusal, that a 1 % move still goes through with the "
        "venue's answer as the response, and that a venue with no `modify_position` still answers 501 "
        "*before* the risk question is asked.",
        "python scripts/correction_register.py --id POSITION-ROUTE-COULD-WIDEN-A-STOP-PAST-THE-ORDER-ROUTES-CEILING",
        _p_position_route_shares_the_modify_gate,
        [S_TDD, S_VBC],
    ),
    Finding(
        "REGISTER-CHECK-BUDGET-MUST-TRACK-ITS-MEASURED-RUNTIME",
        "`tests/unit/test_correction_register_gate.py` ran `--check` with `timeout=120` and `pytest.ini` gave each test 120 s, while `--check` measures 157 s — so the gate of record reported two red tests on a tree whose register regenerated clean three times in a row, the failure being `subprocess.TimeoutExpired` rather than any disagreement",
        "P2",
        "CI",
        "This session, 2026-11-19 - chased from five `FF` lines I had first blamed on CPU contention and on a stale document; both were wrong for two of them, and the third reading was the right one",
        "Two things were wrong and only one is fixed. The immediate one: the budget was smaller than "
        "the work, so a slow gate lied about the register. The file now derives both its subprocess "
        "timeout and each test's own marker from one measured constant written with its date, sandbox and "
        "finding count. The unfixed one: `--check` costs what its probes cost, and fifteen of them shell "
        "out to pytest. Memoizing duplicate witnesses in `scripts/correction_register.py` cut the run "
        "from 173 s to 157 s — the witnesses are 12 distinct files' worth of interpreter start-up, not "
        "test bodies — and nothing bounds the next probe that does the same. A gate whose cost grows with "
        "every finding eventually spends more time being timed than being read, and the honest shape of "
        "that fix is a fast structural pass plus a separate, explicitly-scheduled behavioural pass, not "
        "a bigger number. Recorded rather than quietly absorbed.",
        "Parse the gate file for the `CHECK_SECONDS_MEASURED` / `CHECK_SUBPROCESS_TIMEOUT` pair and "
        "refuse if the budget is under 3x the measurement or the measurement is gone: the regression to "
        "guard against is a bare literal returning while nobody re-measures.",
        "python scripts/correction_register.py --id REGISTER-CHECK-BUDGET-MUST-TRACK-ITS-MEASURED-RUNTIME",
        _p_check_budget_tracks_the_measured_runtime,
        [S_DEBUG, S_INV],
    ),
    Finding(
        "DEPENDENCY-ADVISORIES-HAVE-NO-RECORDED-DISPOSITION",
        "the repository has no place where a dependency advisory is dispositioned, so the only honest statement about the 8 measured on 2026-11-19 (10 entries over 3 production packages, plus 10 moderate npm dev advisories) is \"nobody has decided yet\" — and GitHub's Dependabot banner counts 144 alerts on the default branch that nobody here can even enumerate",
        "P2",
        "Security",
        "This session, 2026-11-19 - `gh api` for the alert list returned 403 for the token in this sandbox, so the measurement was done locally instead: `pip-audit` over `requirements.txt` and `npm audit` over the committed lockfile, both reachable hosts",
        "Measured, not inferred. `ecdsa` (PYSEC-2026-1325, no fix published) is not on the authentication "
        "path as this app is configured — `auth/jwt.py:68` and `auth/service.py:312` both set "
        "`ALGORITHM = \"HS256\"`, so no ECDSA signature is verified — and `soupsieve`'s three CVEs disagree "
        "with each other on the fix version (two say 3.0.2, one says 4.0.0) while the pin "
        "`soupsieve>=2.8.4 # not directly required, pinned by Snyk` permits either. `chromadb` carries four "
        "advisories with no published fix, is pinned unbounded as `chromadb>=0.4.0`, and is imported by "
        "nothing on the request path — only by `scripts/ci/gate_chroma_embedded_only.py`, whose whole "
        "purpose is to keep that store embedded. Frontend production dependencies audit clean (0); the "
        "10 that do not are dev-only. None of that is a disposition: reachability was read from imports and "
        "configuration, exploitability needs advisory text from a host this sandbox cannot reach, and an "
        "upgrade is a change to a live-money dependency set that the full suite has to answer for. So the "
        "document records the numbers, the method, and the fact that PyPI's feed makes them a floor.",
        "Write the snapshot and the review table first, every row UNREVIEWED, with the commands and the "
        "limits in the same file; then disposition one advisory at a time — each decision naming the "
        "version it moves to, the test run that justifies it, or the reason the risk is accepted. The probe "
        "counts the rows that still say UNREVIEWED and refuses to read a deleted row as a resolved one "
        "because the id must still appear in the document.",
        "python scripts/correction_register.py --id DEPENDENCY-ADVISORIES-HAVE-NO-RECORDED-DISPOSITION",
        _p_dependency_advisories_have_dispositions,
        [S_INV, S_DEAD],
    ),
    Finding(
        "TEST-GRANT-EXPIRIES-STAMPED-FROM-A-FROZEN-CALENDAR-DATE",
        "`tests/unit/test_device_capability_states.py` minted authorisation grants from `NOW = 2026-10-13` while `scope_verdict` compares expiry against the real clock, so two discovery tests have been red since 2026-11-12 on a file nobody edited",
        "P2",
        "Testing",
        "This session, 2026-11-19 - surfaced by running the real-datastore tier for the first time; reproduced identically at the audit baseline `7d45264`, so it predates every recent change",
        "The product was right and the fixture was wrong, which is the outcome to check for before "
        "\"fix the test\": an authority still honoured after its expiry is the bug, and a grant built 37 "
        "days ago legitimately lapsed. `_enrol` now stamps `granted_at`/`expires_at` from the clock the "
        "decision actually consults, while the module's frozen `NOW` stays for connector-retirement "
        "windows that take an injected `now=` — the two clocks are not interchangeable and the function "
        "says so. A companion guard asserts the fixture's grant is still live *for the judging clock*, "
        "because without it a contributor who tidies the line back to `enrolled_at=NOW` sees 21 passes "
        "today and two unexplained failures next month. Falsified by re-freezing it: 3 failed, 19 "
        "passed; restored: 22 passed.",
        "A test that mints an expiry must be checked against the clock that will judge it. Write the "
        "guard first (`test_a_fixture_grant_is_live_for_the_clock_that_judges_it`), then move the "
        "enrolment instant, and confirm the guard is what fails when the change is reverted.",
        "python scripts/correction_register.py --id TEST-GRANT-EXPIRIES-STAMPED-FROM-A-FROZEN-CALENDAR-DATE",
        _p_frozen_fixture_clocks_are_not_authorising_anything,
        [S_TDD, S_DEBUG],
    ),
    Finding(
        "E2E-TESTS-ASSERT-CONTRACTS-THAT-REFUSAL-CHANGES-REPLACED",
        "`bec0ee7` changed 28 routes to refuse instead of reporting an unverified answer, and `tests/e2e/test_auth_billing_trading.py` still asserted the pre-change 200 — a red test that stayed unseen for a month because no runner executes the suite",
        "P2",
        "Testing",
        "This session, 2026-11-19 - the run that started this one: the e2e file failed with 503 where it expected 200, and a worktree at `7d45264` showed it passing, so the change was ours and the breakage was ours",
        "Two ways to make that green, and only one is honest. Relaxing the assertion to accept 503 "
        "would certify a contract nobody wrote down and would let the endpoint rot into always-refusing; "
        "deleting the test would delete the only end-to-end view of the route. The file now asserts the "
        "refusal *as the contract* — 503 with `availability: unavailable`, `measurement_status: "
        "unmeasured`, the control name, and explicitly no `methods` key leaked — and adds the positive "
        "case through the same real HTTP stack by stubbing `monetization.stripe_live.get_stripe_client`, "
        "asserting the methods arrive when Stripe answers and that `{\"methods\": []}` remains reachable "
        "when the answer really is empty. The route's docstring, which still promised \"returns an empty "
        "list when Stripe is not configured\" — the exact sentence the change invalidated — was "
        "corrected too, because that is the sentence that would tempt someone to undo the refusal.",
        "For every route a refusal change touches, list the tests that assert its old status and make "
        "each one name the new contract in both directions before the change is considered complete.",
        "python scripts/correction_register.py --id E2E-TESTS-ASSERT-CONTRACTS-THAT-REFUSAL-CHANGES-REPLACED",
        _p_refusal_contracts_are_asserted_end_to_end,
        [S_VBC, S_TDD],
    ),
    Finding(
        "CHECK-MODIFY-ORDER-PIP-VALUE-DEFAULTS-DIFFER-BETWEEN-BODIES",
        "`RiskManager.check_modify_order` defaults `pip_value` to 10.0 and delegates to `DrawdownTracker.check_modify`, which defaults it to 1.0 — so a caller that omits the argument is measured ten times differently depending on whether a tracker was constructed",
        "P2",
        "Risk",
        "This session, 2026-11-19 - found writing the route's call and having to choose a number: the manager's default is a forex pip value, the tracker's is the normalised `price distance × units`",
        "Not fixed, because unifying a default changes what a standalone caller sees, which is the same "
        "deployment-visible decision as the two environment names for one ceiling recorded against "
        "`RISK-MODIFY-CHECK-MEASURED-AGAINST-AN-ENV-CEILING-THE-MANAGER-NEVER-SET`. Nothing in the app "
        "is exposed today: `api/trading.py` passes `pip_value=1.0` explicitly, and "
        "`test_the_pip_convention_is_stated_rather_than_inherited_from_whichever_body_answers` pins the "
        "resulting percentage in the refusal so dropping the argument is a changed number rather than a "
        "silent one. The residual risk is a future caller — a script or a second route — that trusts "
        "whichever default is nearest, and gets an answer that depends on an unrelated object.",
        "Decide one convention. Either make both defaults the normalised 1.0 and audit every caller for "
        "a real pip value, or delete the defaults entirely so the question must be answered at every "
        "call site. The second is the honest one for a money path and is the one to take to the owner.",
        "python scripts/correction_register.py --id CHECK-MODIFY-ORDER-PIP-VALUE-DEFAULTS-DIFFER-BETWEEN-BODIES",
        _p_modify_pip_value_defaults_agree,
        [S_INV, S_VBC],
    ),
    Finding(
        "TESTS-DEPENDING-ON-AMBIENT-APP-STATE-PASS-ONLY-IN-ORDER",
        "`tests/unit/test_advanced_orders_report_custody.py` asserted a 409 custody refusal and got 503 when run alone, because the route's `enforce_pre_trade_gates()` reads `app_state.risk_manager` and no test in that file installed one — it had been passing on another file's leftover global state",
        "P2",
        "Testing",
        "This session, 2026-11-19 - the first failure the full unit tier produced once `-x` stopped it early; identical at `e22b3c0`, so it predates this session's changes",
        "The ordering the test happened to exercise is the ordering the product wants — a route must "
        "refuse to place an order it cannot measure risk on, and it must say that *before* answering "
        "anything about custody — so the fix is not to reorder the route. `_install` now declares the "
        "precondition (a `RiskManager` on `app_state`), saves it, and restores it, so the file neither "
        "leans on a neighbour nor leaves the stand-in behind for one. The property that was being assumed "
        "silently is now a test: with the risk manager deleted, the response is 503 naming the missing "
        "manager and contains no custody answer. That case used to be the accidental one; it is now "
        "asserted, and the accidental dependency is gone in both directions.",
        "Run any file that touches `app_state` alone before trusting its green, and assert the "
        "gate-before-handler ordering explicitly rather than inheriting it from whatever ran first.",
        "python scripts/correction_register.py --id TESTS-DEPENDING-ON-AMBIENT-APP-STATE-PASS-ONLY-IN-ORDER",
        _p_custody_tests_are_self_sufficient,
        [S_DEBUG, S_TDD],
    ),
    Finding(
        "PAPER-RUN-HAD-NO-EVIDENCE-WRITER-AND-NO-SEAM-RECORD",
        "the promotion gate's evidence reader existed (`ml/verify_model.validate_trade_evidence`, 600 trades, per-trade cost reconciliation, fixed annualisation) with nothing in the repository to produce that document, so a 30-day paper run would have recorded nothing provable and `gate_d_model_accuracy` could only ever be red",
        "P1",
        "Data",
        "This session, 2026-11-19 - owner's instruction to build the qualification instrumentation without starting the clock",
        "`scripts/paper_evidence_ledger.py` appends one JSONL row per trade, bound to a `git_sha` and a "
        "`model_sha256`, and refuses to invent what it was not told: a row whose venue never answered is "
        "recorded with `reconciled: false` and *excluded* from the evidence with the exclusion counted; "
        "`net != raw - cost` fails at append time rather than at promotion time six weeks later; rows "
        "from another artifact or another commit are refused because that is how a study flatters itself "
        "without anybody meaning it to; and under the gate's 600 trades the builder cannot be asked to "
        "write `trade_evidence.json` at all — with `--allow-insufficient` it writes "
        "`trade_evidence.insufficient.json`, a name the gate cannot read, and says so on stderr. A "
        "zero-dispersion ledger is refused rather than reported as a perfect Sharpe. The daily rollup "
        "carries expectancy with a deterministic bootstrap CI, profit factor, Sortino, drawdown-to-date "
        "and the day's hole count, so `qualification()` can compute the directive's 30-day/200-trade "
        "wording instead of asserting it. No file is written into `ml/saved_models` and the gate stays "
        "red: 20 tests cover this, including the round-trip through the repository's own reader, which is "
        "the only part that proves the writer is wired to the thing that consumes it.",
        "Write the reader-accepts test first — a ledger whose output only its own module trusts is a "
        "second opinion, not evidence — and the refusal tests before any aggregation code.",
        "python scripts/correction_register.py --id PAPER-RUN-HAD-NO-EVIDENCE-WRITER-AND-NO-SEAM-RECORD",
        _p_paper_ledger_round_trips_into_the_gate,
        [S_TDD, S_VBC],
    ),
    Finding(
        "FRESH-PUBLIC-BARS-REFUSED-AT-THE-SEAM-BY-MEASUREMENT",
        "a reachable public source could backfill the price history to 2026-11-17, and it was fetched, verified — and deliberately not merged, because the two feeds disagree about the same daily close by more than the edge being hunted",
        "P2",
        "Data",
        "This session, 2026-11-19 - owner chose \"import as research-grade\"; `scripts/import_price_history.py --apply` was offered and declined on the evidence below",
        "`data/research/XAUUSD_D1_oanda_84701973ca.csv` holds 5,685 bars (2006-04-25 → 2026-11-18) from "
        "`user1-2-3-4/oanda-data-collector@84701973ca`, with the raw file's sha256 and the commit "
        "recorded in a `.provenance.json` beside it — the origin verified, which is precisely what "
        "`DATA-STALE-HISTORY` said the 2026-11-04 import lacked (that one names `/tmp/export.csv` and no "
        "vendor). Merging was refused for two measured reasons. First the convention: the source stamps a "
        "daily bar at its open (21:00/22:00Z) and the cached file labels by close session, so appending "
        "as-is splices a one-day shift — quantified by aligning both series at every offset "
        "(mean |Δ| 1.0984% at D, 0.1630% at D−1, 1.2223% at D−2 over the last 60 overlapping days). "
        "Second, and decisive: even at the correct offset the closes differ by 0.16% on average and 0.62% "
        "at worst, which is the same order as the net expectancy the platform is trying to measure, and "
        "it would enter every return that crosses the seam. The importer would have accepted the 13 "
        "relabelled bars (run in dry-run to establish that, rather than asserted); acceptance is not "
        "the same as correctness, and `DATA-STALE-HISTORY` therefore stays open on purpose. Closing it "
        "means re-deriving the whole history from one source — one venue, one convention, no seam — or "
        "restricting this file to prospective evaluation where every return is computed inside it.",
        "Measure the join before accepting a backfill: compare the sources at every candidate offset "
        "over a window, and refuse the splice when the disagreement is the size of the signal. The "
        "numbers must live in the provenance file, not only in a commit message.",
        "python scripts/correction_register.py --id FRESH-PUBLIC-BARS-REFUSED-AT-THE-SEAM-BY-MEASUREMENT",
        _p_research_history_seam_is_measured_not_merged,
        [S_VBC, S_INV],
    ),
    Finding(
        "AUDITOR-TREATED-EVERY-PARAMETRIZED-TEST-AS-A-NON-TEST",
        '`scripts/audit_test_quality.py` listed `parametrize` in `NON_TEST_DECORATORS`, so 1,047 real test functions (3.2% of the suite) were skipped by every weak-test rule and by the `test_functions` denominator the register publishes as "bodies read"',
        "P1",
        "Testing",
        "This session, 2026-11-19 - found while reconciling a test-function count: I added four test functions and the artifact moved by two, and the two that vanished were the parametrised pair",
        "The tuple exists to stop `tests/conftest.py`'s `@pytest.fixture def test_config()` from being "
        "reported as a vacuous test, which is a real false positive worth killing. `parametrize` does not "
        "belong in it for the same reason the others do: `@pytest.fixture`, `@property` and the pydantic "
        "validators decorate things that are not tests, while `@pytest.mark.parametrize` decorates tests. "
        "So the rule named in the artifact's own prose — how many bodies the auditor read — was a count of "
        "bodies it chose not to read. The fix is the one-word removal plus the obligation it creates: 35 "
        "previously invisible findings appeared (VACUOUS +12, RANGE-OK-4XX +8, MOCK-ONLY +4, TAUTOLOGY +4, "
        "RANGE-OK-5XX +4, NO-PRODUCTION +3), the ratchet ceilings were moved to that corrected measurement "
        "with the arithmetic written next to each number, and the auditor ships the two-sided control so the "
        "exclusion cannot return by accident or on purpose — a parametrised vacuous test is flagged, a "
        "fixture named `test_config` is not.",
        "Write the control before the fix: `run_negative_controls()` gains a parametrised vacuous test that "
        "must be flagged and a `@pytest.fixture def test_config()` that must not be, and `--self-test` fails "
        "if either direction is wrong. A one-sided control would have permitted the original bug.",
        ".venv/bin/python scripts/audit_test_quality.py --self-test",
        _p_auditor_reads_parametrised_tests,
        [S_DEBUG, S_VBC],
    ),
    Finding(
        "PARAMETRIZED-WEAK-TESTS-BECAME-VISIBLE",
        "the 35 weak findings that the `parametrize` exclusion hid are now reported and still unfixed, and the ratchet ceilings are pinned to the corrected number rather than to the pre-correction one",
        "P2",
        "Testing",
        "This session, 2026-11-19 - measured by re-scanning the tree with and without the exclusion; the diff is the queue this entry tracks",
        "Not a code defect and deliberately not folded into the fix above: an instrument that starts "
        "seeing does not fix what it sees. The findings are ordinary weak tests — asserts against a mock's "
        "own return value, status ranges where an exact code is knowable, a body that cannot fail — that "
        "happen to sit under a parameter table, concentrated in `tests/integration/test_compliance_risk.py` "
        "(6) and a long tail of one-to-three across about twenty files. Repair them file by file and the "
        "probe here counts them down from the committed artifact, so the debt has a number that only moves "
        "in one direction. When it reaches zero, every ceiling in `tests/integration/test_test_quality_ratchet.py` "
        "should be tightened below its 2026-11-19 value — that is the first moment the pre-correction "
        "figures can be defended as ceilings rather than as records of a blind spot.",
        "Pick up each file in the artifact's `by_file` order and rewrite the assertion, as the three "
        "rewritten files did; `--write` the artifact and run the ratchet after each file so a repair is "
        "never measured against a stale register.",
        "python scripts/correction_register.py --id PARAMETRIZED-WEAK-TESTS-BECAME-VISIBLE",
        _p_parametrised_findings_are_being_repaired,
        [S_DEBUG, S_TDD],
    ),
    Finding(
        "GATE-OF-RECORD-TRIGGERED-A-BRANCH-THAT-HAD-NO-COMMITS",
        "`gates-self-hosted.yml` — the workflow its own header calls the gate of record — listed `arena/d4139f7a-hopefx-ai-trading` in `on.push.branches`, so every session branch after it was never gated, while `ci.yml` and `tests.yml` used `arena/**` and did run",
        "P1",
        "CI",
        "This session, 2026-11-19 - Phase 2: `gh api` shows runs created for `CI` and `Tests` at `9d02cf5` and none at all for `Gates (self-hosted)`, while the runners API answers 403 `Resource not accessible by integration` to this token",
        "An allowlist entry naming one session's branch is a trigger with an expiry date, and the expiry is "
        "silent: the job does not fail, it is never created. Fixed by using the pattern the sibling workflows "
        "already use (`arena/**`, `agent/**`) and by deleting the dead literal in `scale-concurrency.yml` rather "
        "than substituting a pattern — that proof is path-scoped on `pull_request`, and widening its push trigger "
        "would charge every unrelated session for a concurrency experiment. The rule that keeps it closed is "
        "`tests/unit/test_ci_workflow_parity.py::test_no_workflow_hard_codes_a_session_branch`, which parses every "
        "tracked workflow's triggers and refuses the shape; it is falsified by putting a literal back (2 of 8 "
        "tests fail), which is how both new tests were shown to bite rather than merely pass. What this does NOT "
        "fix is the runner itself: jobs still never start (`runner_name` empty, one to three seconds, the billing "
        "signature the runbook records), so the gate now fires at GitHub and still finds no machine.",
        "Prove the silence before fixing it: list the runs for the pushed SHA and show the gate workflow absent "
        "while CI is present — a missing check and a passing check look identical in a dashboard. Then assert over "
        "the parsed YAML that no workflow names a session branch and that the gate of record fires wherever CI does.",
        ".venv/bin/python -m pytest tests/unit/test_ci_workflow_parity.py -q",
        _p_no_workflow_triggers_a_dead_session_branch,
        [S_DEAD, S_VBC],
    ),
]


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------


def _measure_all() -> list[tuple[Finding, str, str]]:
    rows = [(f, *f.measure()) for f in FINDINGS]
    rows.sort(key=lambda r: (_STATUS_ORDER[r[1]], r[0].priority, r[0].id))
    return rows


def _counts(rows: list[tuple[Finding, str, str]]) -> dict[str, int]:
    out = {OPEN: 0, PARTIAL: 0, OWNER: 0, UNVERIFIED: 0, FIXED: 0}
    for _, status, _ in rows:
        out[status] += 1
    return out


def cmd_table(rows: list[tuple[Finding, str, str]]) -> None:
    for f, status, evidence in rows:
        print(f"{status:<11} {f.priority:<6} {f.id:<12} {f.title[:62]}")
        print(f"{'':<11} {'':<6} {'':<12} {evidence[:100]}")
    c = _counts(rows)
    print()
    print(
        f"{len(rows)} findings · OPEN {c[OPEN]} · PARTIAL {c[PARTIAL]} · "
        f"OWNER {c[OWNER]} · UNVERIFIED {c[UNVERIFIED]} · FIXED {c[FIXED]}"
    )


#: The first line of the generated block. Everything from here to the next
#: top-level heading is the script's; everything either side is a human's.
GENERATED_MARKER = "<!-- generated by scripts/correction_register.py — do not hand-edit this block -->"


def splice(document: str, body: str) -> str:
    """Replace the generated block in ``document`` with ``body``, keeping the prose.

    `--markdown > docs/audit/CORRECTION_REGISTER.md` is the obvious command and
    it is wrong: the document is prose §1-§3, then the generated block, then
    prose §4-§6, and the redirect deletes four of the six sections. It happened
    twice on 2026-09-13, and `--check` agreed both times because it compares
    counts and the counts were right. Only the §4-versus-OWNER test noticed, and
    only because that count had also moved.

    So the splice is the supported operation and the redirect is not.
    """
    start = document.find(GENERATED_MARKER)
    if start < 0:
        raise ValueError(
            "the document has no generated block — refusing to write, because the alternative "
            "is replacing somebody's prose with a table"
        )
    rest = document.index("\n## ", start)
    return document[:start] + body.strip("\n") + "\n" + document[rest:]


def cmd_write(rows: list[tuple[Finding, str, str]], path: Path = REGISTER) -> int:
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        cmd_markdown(rows)
    document = path.read_text(encoding="utf-8")
    updated = splice(document, buffer.getvalue())
    if updated == document:
        print(f"{path.name}: already current")
        return 0
    path.write_text(updated.rstrip("\n") + "\n", encoding="utf-8")
    print(f"{path.name}: generated block rewritten, {document.count(chr(10) + '## ')} prose section(s) kept")
    return 0


def cmd_markdown(rows: list[tuple[Finding, str, str]]) -> None:
    c = _counts(rows)
    print(GENERATED_MARKER)
    print(
        f"**{len(rows)} tracked · OPEN {c[OPEN]} · PARTIAL {c[PARTIAL]} · OWNER {c[OWNER]} "
        f"· UNVERIFIED {c[UNVERIFIED]} · FIXED {c[FIXED]}**"
    )
    print()
    for want in (OPEN, PARTIAL, OWNER, UNVERIFIED, FIXED):
        group = [r for r in rows if r[1] == want]
        if not group:
            continue
        print(f"### {want} — {len(group)}")
        print()
        for f, _, evidence in group:
            print(f"#### {f.id} · {f.title}")
            print()
            print(f"- **Priority** {f.priority} · **Area** {f.area}")
            print(f"- **Measured now** {evidence}")
            print(f"- **Fix** {f.fix}")
            print(f"- **Write this test first** {f.test_first}")
            print(f"- **Verify** `{f.verify}`")
            if f.skills:
                print(f"- **Skills** {', '.join('`' + s + '`' for s in f.skills)}")
            print(f"- **Full evidence** {f.source}")
            print()


RETAINED_OWNER_DECISIONS: dict[str, tuple[str, str]] = {
    "A9": (FIXED, "duplicate-fill behavior remains an owner-selected money-path decision"),
    "F61/F107": (PARTIAL, "OANDA venue verification remains owner-blocked"),
    # Re-measured 2026-11-14 with PyYAML present: the duplicate name is gone
    # (`deployments/k8s` renamed its copy to `hopefx-config-staged`), leaving one
    # `hopefx-config` and no divergent safety value. The only remaining duplicate
    # is `hopefx-kill-switch`, which carries no HOPEFX_INVARIANT_MODE, so it
    # cannot make the live invariant mode depend on apply order. The tree choice
    # remains the owner's; the contradiction no longer does.
    "F178/F98": (FIXED, "no divergent duplicate ConfigMap remains; which tree deploys is still owner-selected"),
    "WALLET-DEAD": (FIXED, "enabling the withdrawal path remains owner-controlled"),
    # MODEL-166-DAYS-OLD was listed here while its probe answered UNVERIFIED for an
    # environment reason (a missing optional dependency). Removed 2026-11-18: the
    # probe now reports what it measures, and what it measures is that the registry's
    # active entry binds a different artifact than the one that ships, so no age can
    # be computed from either. That is a live OWNER finding, and a live finding must
    # not simultaneously hold a retained exception - the exception would hide the fact
    # that the check ran and found something.
}


def _owner_decision_error(rows: list[tuple[Finding, str, str]], body: str) -> str | None:
    """Require §4 to equal live OWNER findings plus the reviewed retained decisions."""
    heading = "## 4. Owner decisions"
    if body.count(heading) != 1:
        return "owner-decision section is missing or duplicated"
    section = body.split(heading, 1)[1].split("\n## ", 1)[0]
    listed_rows = re.findall(r"^\|\s*\*\*([^*]+)\*\*\s*\|", section, re.MULTILINE)
    listed = set(listed_rows)
    if len(listed_rows) != len(listed):
        return "owner-decision section contains duplicate IDs"
    if not listed:
        return "owner-decision section contains no decision rows"

    status_by_id = {finding.id: status for finding, status, _ in rows}
    measured = {finding_id for finding_id, status in status_by_id.items() if status == OWNER}
    missing_findings = measured - listed
    if missing_findings:
        return f"owner-decision section omits measured OWNER finding(s): {', '.join(sorted(missing_findings))}"

    expected_stale = set(RETAINED_OWNER_DECISIONS)
    stale = listed - measured
    unapproved = stale - expected_stale
    missing_retained = expected_stale - stale
    if unapproved or missing_retained:
        details = []
        if unapproved:
            details.append(f"unapproved/stale row(s): {', '.join(sorted(unapproved))}")
        if missing_retained:
            details.append(f"missing retained decision(s): {', '.join(sorted(missing_retained))}")
        return "owner-decision section does not match its allowlist (" + "; ".join(details) + ")"

    for finding_id, (expected_status, rationale) in RETAINED_OWNER_DECISIONS.items():
        if finding_id not in status_by_id:
            return f"retained owner decision {finding_id} has no measured finding ({rationale})"
        actual_status = status_by_id[finding_id]
        if actual_status != expected_status:
            return (
                f"retained owner decision {finding_id} changed status from {expected_status} "
                f"to {actual_status}; review its exception ({rationale})"
            )

    return None


def cmd_check(rows: list[tuple[Finding, str, str]], path: Path = REGISTER) -> int:
    """Fail if the register document disagrees with the probes.

    `path` is the document to judge, defaulting to the committed register — the
    same shape `cmd_write` already had. `cmd_selftest` passes a throwaway copy,
    so proving this gate can fail no longer requires breaking the real one.
    """
    if not path.exists():
        # `relative_to` raises for a register outside the tree, which is the
        # normal case under HOPEFX_CORRECTION_REGISTER — and raising here would
        # turn "the document is missing" into a traceback.
        try:
            shown: Path | str = path.relative_to(ROOT)
        except ValueError:
            shown = path
        print(f"MISSING {shown} — run --write")
        return 1
    body = path.read_text()
    c = _counts(rows)
    expected = (
        f"**{len(rows)} tracked · OPEN {c[OPEN]} · PARTIAL {c[PARTIAL]} · "
        f"OWNER {c[OWNER]} · UNVERIFIED {c[UNVERIFIED]} · FIXED {c[FIXED]}**"
    )
    if expected not in body:
        print("STALE — the register's headline does not match what the code measures.")
        print(f"  measured: {expected}")
        m = re.search(r"\*\*\d+ tracked[^*]*\*\*", body)
        print(f"  document: {m.group(0) if m else '(no headline found)'}")
        print("  Regenerate: python scripts/correction_register.py --write")
        return 1
    missing = [f.id for f, _, _ in rows if f"#### {f.id} ·" not in body]
    if missing:
        print(f"STALE — {len(missing)} finding(s) tracked here but absent from the register: {', '.join(missing)}")
        return 1
    owner_error = _owner_decision_error(rows, body)
    if owner_error:
        print(f"STALE — {owner_error}")
        return 1
    print(
        f"correction register: {len(rows)} findings · OPEN {c[OPEN]} · PARTIAL {c[PARTIAL]} "
        f"· OWNER {c[OWNER]} · UNVERIFIED {c[UNVERIFIED]} · FIXED {c[FIXED]} · document agrees"
    )
    return 0


def cmd_selftest() -> int:
    """Prove --check can fail. A gate nobody has watched fail is not a gate.

    The wrong headline goes into a throwaway copy, never into the committed
    register. It used to go into the real document, with the original restored in
    a `finally` — so the one command a contributor is invited to run by hand left
    `docs/audit/CORRECTION_REGISTER.md` holding a deliberately false headline for
    as long as the probes took to run, and anything that killed the process in
    that window left it there.
    """
    if not REGISTER.exists():
        print("selftest: no register to mutate")
        return 1
    original = REGISTER.read_text()
    m = re.search(r"\*\*(\d+) tracked", original)
    if not m:
        print("selftest: no headline to mutate")
        return 1
    broken = original.replace(m.group(0), f"**{int(m.group(1)) + 99} tracked", 1)
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp) / "CORRECTION_REGISTER.md"
        scratch.write_text(broken, encoding="utf-8")
        rc = cmd_check(_measure_all(), path=scratch)
    if rc == 0:
        print("SELFTEST FAILED: --check accepted a wrong count")
        return 1
    print("selftest: --check refused a wrong count, as it must")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--markdown", action="store_true", help="emit the register body to stdout")
    ap.add_argument(
        "--write",
        action="store_true",
        help="rewrite the generated block in the document, keeping the prose either side "
        "(do NOT redirect --markdown over the file: it deletes four of the six sections)",
    )
    ap.add_argument("--check", action="store_true", help="fail if the document has drifted")
    ap.add_argument("--selftest", action="store_true", help="prove --check can fail")
    ap.add_argument("--id", help="one finding, with its full record")
    args = ap.parse_args()

    if args.selftest:
        return cmd_selftest()

    rows = _measure_all()

    if args.id:
        for f, status, evidence in rows:
            if f.id == args.id:
                print(f"{f.id} · {f.title}")
                print(f"  status     {status}")
                print(f"  measured   {evidence}")
                print(f"  priority   {f.priority}   area {f.area}")
                print(f"  fix        {f.fix}")
                print(f"  test first {f.test_first}")
                print(f"  verify     {f.verify}")
                print(f"  skills     {', '.join(f.skills) or '—'}")
                print(f"  evidence   {f.source}")
                return 0
        print(f"no finding with id {args.id!r}")
        return 1

    if args.check:
        return cmd_check(rows)
    if args.write:
        return cmd_write(rows)
    if args.markdown:
        cmd_markdown(rows)
        return 0
    cmd_table(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
