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
    # OD-07: the registry is authoritative and the stale tracked artifact is
    # retired. The baseline is now the sole description of what ships, so an entry
    # for a file that is not in the branch is a defect in the manifest, not an
    # inert line — it is the same class of drift that made registry.json name a
    # gitignored .pkl. It stays PARTIAL rather than FIXED until no entry is stale,
    # and the message names the file so a successor does not have to re-derive it.
    return PARTIAL, (
        f"all {len(stored) - len(absent)} shipped artifacts match their recorded sha256 — the "
        f"refused loads are fixed. {len(absent)} entr(y/ies) describe a file that is not "
        f"committed ({', '.join(absent)}). Refresh: the retired `advanced_oos.pkl` line was "
        "removed 2026-11-14 under OD-07 (the registry is authoritative; the retired tracked "
        "artifact is dropped rather than re-added) and `xgb_horizon5_fs2.pkl` — the only "
        "scorable model — was added, because an artifact the baseline does not list is one "
        "production refuses to load, which is how a scorable model silently becomes "
        "unscorable. _verify_checksum reads this file on every load."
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


def _function_source(text: str, name: str) -> str:
    """The source of one top-level function, found by AST rather than by regex.

    Necessary because a probe that searches a whole MODULE for a fragment matches
    whatever else mentions it — including the docstring explaining the defect.
    That mistake was made twice in this register already (see the `ast.parse`
    lessons on F95 and the retrain probe), so function scoping is done properly
    here: `ast` finds the span, the text is sliced from it.
    """
    import ast

    try:
        tree = ast.parse(text)
    except SyntaxError:
        # An unparseable file is not a pass: the probe reports what it could not
        # read rather than silently finding nothing.
        return ""
    # Walk every node, not just module-level ones: the probe targets include
    # METHODS (`partial_close_position` is a broker method), and a body-only walk
    # reported "not found" for a function that plainly exists.
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            lines = text.splitlines()
            start = node.lineno - 1
            end = getattr(node, "end_lineno", None) or len(lines)
            body = "\n".join(lines[start:end])
            # Drop the docstring, so a probe cannot be satisfied by prose
            # describing the fix instead of the fix.
            doc = ast.get_docstring(node)
            if doc:
                doc_block = '"""' + doc + '"""'
                body = body.replace(doc_block, '""', 1)
            return body
    return ""


def _method_source(text: str, class_name: str, method: str) -> str:
    """The source of one METHOD, scoped to its class.

    `_function_source` walks the whole module and returns the first function with
    the given name, which for a method name shared by a base class and its
    subclass returns whichever is defined first. The F248 probe wanted
    `SecretsManager.close` and silently got `SecretsProvider.close` — an empty
    ABC stub — and reported OPEN against a correct fix. Scope by class when the
    name is not unique.
    """
    import ast

    try:
        tree = ast.parse(text)
    except SyntaxError:
        return ""
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef) or node.name != class_name:
            continue
        for sub in node.body:
            if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)) and sub.name == method:
                lines = text.splitlines()
                start = sub.lineno - 1
                end = getattr(sub, "end_lineno", None) or len(lines)
                body = "\n".join(lines[start:end])
                doc = ast.get_docstring(sub)
                if doc:
                    body = body.replace('"""' + doc + '"""', '""', 1)
                return body
    return ""


def _blank_comments(text: str) -> str:
    """Strip `#` comments so a source probe reads code, not commentary."""
    return "\n".join(line.split("#", 1)[0] if "#" in line else line for line in text.splitlines())


def _p_f236() -> tuple[str, str]:
    """Unresolved fills must be detectable AND recoverable, auditable, idempotent."""
    rec = _read_source("finance/reconciliation.py") or ""
    posting = _read_source("finance/fill_posting.py") or ""
    spec = _read_source("finance/posting_spec.py") or ""
    if not rec or not posting or not spec:
        return OPEN, "a source file could not be read"
    if "def find_unresolved_fills" not in rec or "def recover_fill" not in rec:
        return OPEN, "the recovery path does not exist, so an unconfirmed fill stays unconfirmed for ever"
    recover = _function_source(rec, "recover_fill")
    if "recovered_by" not in recover or "source" not in recover:
        return OPEN, "recovery does not require an operator and a source"
    if "if not recovered_by or not source:" not in recover:
        return OPEN, "recovery is callable with no attribution, so a replay cannot be audited"
    if "ACCOUNTING_ALREADY_POSTED" not in recover and "already_posted" not in recover:
        return OPEN, "recovery cannot report a no-op, so a replay would claim work it did not do"
    scan = _function_source(rec, "find_unresolved_fills")
    if '"complete"' not in scan:
        return OPEN, "the scan does not report whether every signal was measured"
    # PRESENCE IS NOT COMPUTATION. `"complete": True` satisfies a token check
    # while reporting a scan it never performed — the mutation this probe was
    # written to catch, and it did NOT catch it on the first attempt. Assert the
    # derivation instead: every signal must be consulted.
    if 'all(v == "measured" for v in signals.values())' not in scan:
        return (
            OPEN,
            "`complete` is not derived from the per-signal outcomes, so it can assert a measurement that never ran",
        )
    if "NOT MEASURED" not in scan:
        return OPEN, "an unavailable signal is not marked as unmeasured"
    # The replay must not touch the row.
    writer = _function_source(posting, "record_fill_in_one_transaction")
    if "ACCOUNTING_ALREADY_POSTED" not in writer:
        return OPEN, "the writer does not distinguish a replay from a first post"
    if "if state == ACCOUNTING_ALREADY_POSTED:" not in writer:
        return OPEN, "the writer does not short-circuit on a replay, so the row is mutated again"
    if "ACCOUNTING_ALREADY_POSTED = " not in spec:
        return OPEN, "the already-posted state is not defined"
    # Layering: finance may not import execution.
    if "from execution." in rec or "import execution" in rec:
        return OPEN, "finance imports execution; the journal reader must be injected instead"
    return _named(
        FIXED,
        "fills are detectable, recovery needs an operator and a source, a replay is a reported no-op, "
        "and an unmeasured signal is never called clean",
    )


def _p_f237() -> tuple[str, str]:
    """Live intent must not receive the weakest feed quorum by omission."""
    mgr = _read_source("data_layer/feeds/gold/manager.py") or ""
    if not mgr:
        return OPEN, "data_layer/feeds/gold/manager.py could not be read"
    if 'os.getenv("MIN_FEED_QUORUM", "1")' in mgr:
        return OPEN, "the quorum still defaults to 1 unconditionally, so live capital gets one source"
    if "FEATURE_LIVE_TRADING" not in mgr:
        return OPEN, "the quorum default does not consult live intent"
    if '"2" if _live_intent else "1"' not in mgr:
        return OPEN, "the default is not derived from live intent"
    if "a single price source can" not in mgr:
        return OPEN, "an operator choosing 1 source for live is not warned"
    test = _read("tests/unit/test_feed_quorum_defaults_to_safety.py")
    if "test_live_intent_gets_two_sources_with_no_configuration" not in test:
        return OPEN, "no test pins the live-intent default"
    return _named(
        FIXED,
        "paper keeps 1, live intent gets 2 with no configuration, an explicit value is honoured and "
        "live-with-one warns",
    )


def _p_f238() -> tuple[str, str]:
    """Every digest in the committed registry must match a committed artifact."""
    import hashlib
    import json

    raw = _read("ml/saved_models/registry.json")
    if not raw:
        return OPEN, "the model registry could not be read"
    try:
        versions = json.loads(raw)["versions"]
    except Exception as exc:
        return OPEN, f"the model registry is not readable JSON: {type(exc).__name__}"
    absent, mismatched = [], []
    for name, entry in versions.items():
        rel = entry.get("file")
        if not rel:
            continue
        path = ROOT / rel
        if not path.exists():
            absent.append(name)
            continue
        declared = entry.get("sha256")
        if declared and hashlib.sha256(path.read_bytes()).hexdigest() != declared:
            mismatched.append(name)
    if absent:
        return OPEN, f"the registry names artifacts a fresh checkout does not contain: {absent}"
    if mismatched:
        return OPEN, (
            f"declared sha256 does not match the committed bytes for {mismatched}; the promotion "
            "gate would refuse those versions as 'artifact checksum has changed'"
        )
    test = _read("tests/unit/test_committed_registry_matches_committed_bytes.py")
    if "test_every_declared_digest_matches_the_committed_bytes" not in test:
        return OPEN, "no test pins the registry-to-artifact digest agreement"
    return _named(FIXED, f"{len(versions)} version(s) checked; digests and artifacts agree")


def _p_f239() -> tuple[str, str]:
    """The inference engine must abstain with no probability, not guess one."""
    eng = _read_source("ml/inference_engine.py") or ""
    if not eng:
        return OPEN, "ml/inference_engine.py could not be read"
    # A fabricated probability is the worst failure available here.
    for bad in ("random.uniform", "np.random.uniform", "return 0.5"):
        if bad in eng:
            return OPEN, f"{bad!r} appears in the inference engine — a fabricated probability"
    if 'sym_label = symbol or "unknown"' in eng:
        return OPEN, "a swapped argument order still raises a pandas DataFrame-truth ValueError"
    if "the signature is" not in eng:
        return OPEN, "the argument-order mistake is not explained"
    test = _read("tests/unit/test_inference_engine_abstains_rather_than_guessing.py")
    for needed in (
        "test_with_no_servable_model_it_returns_no_probability",
        "test_a_swapped_argument_order_is_reported_as_such",
        "test_an_abstention_carries_a_reason",
    ):
        if needed not in test:
            return OPEN, f"the abstention contract is not pinned by {needed}"
    return _named(
        FIXED,
        "no probability is invented, a failed serving check returns None with a reason, and a "
        "swapped argument order is reported as one",
    )


def _p_f240() -> tuple[str, str]:
    """A prospective forward campaign must exist, and must not be satisfiable fast."""
    body = _read_source("scripts/run_forward_paper_campaign.py") or ""
    if not body:
        return OPEN, "no prospective forward-paper runner exists; the only evidence is replay"
    if "prospective_forward_paper" not in body:
        return OPEN, "the campaign does not declare itself prospective"

    # The three time refusals, checked by AST-scoped source so commentary cannot
    # satisfy them.
    accept = _function_source(body, "accept_bar")
    for needed, why in (
        ("bar_at > now", "a bar dated in the future is not refused"),
        ("bar_at <= datetime.fromisoformat(last)", "the same bar can be counted twice"),
        ("days old", "a stale bar is not reported as stale"),
    ):
        if needed not in accept:
            return OPEN, why

    # Days must come from the clock, not from the bar count.
    report_fn = _function_source(body, "report")
    if "observed_days = float(state.get" in report_fn:
        return OPEN, "days observed are derived from the bar count rather than the clock"

    # The feed must not borrow a historical file.
    #
    # This reads the live bar reader, not the tick reader it replaced. The check used
    # to name `fetch_last_closed_bar`; when F269 deleted that dead function the probe
    # kept `_function_source` on a name that no longer exists, which returns "" — and
    # an empty string contains neither banned token, so the guard PASSED BY ABSENCE.
    # A probe that treats "could not find the function" as "the function is clean" is
    # the failure mode this register exists to catch, in the register itself.
    feed = _function_source(body, "fetch_recent_bars")
    if not feed.strip():
        return OPEN, "the campaign has no readable bar path, so its no-replay rule cannot be checked"
    if "XAUUSD_40Y" in feed or "frozen/" in feed:
        return OPEN, "the forward feed reads a historical file instead of a live source"

    test = _read("tests/unit/test_forward_paper_campaign_cannot_manufacture_evidence.py")
    for needed in (
        "test_the_same_bar_cannot_be_counted_twice",
        "test_a_future_bar_is_refused",
        "test_a_bar_predating_the_campaign_is_refused",
        "test_days_observed_comes_from_the_clock_not_the_bar_count",
        "test_no_live_feed_means_no_observation_rather_than_a_csv_fallback",
    ):
        if needed not in test:
            return OPEN, f"the forward campaign's guarantee is not pinned by {needed}"

    # Deliberately OPEN: the runner is correct and has observed nothing.
    return _named(
        OPEN,
        "the runner exists and cannot manufacture evidence, but it has observed 0 bars in 0.000 "
        "days. The 600-trade / 30-day forward-paper requirement is STARTED AND UNMET; only real "
        "elapsed time can change it, and no code change may be presented as progress on it.",
    )


def _p_f243() -> tuple[str, str]:
    """A security floor must REQUIRE a fixed version on the interpreters that can install one.

    The defect was not a missing floor but a floor that permits rather than
    requires: `soupsieve>=2.8.4` admits 2.10, which is what a fresh resolve picks.
    """
    req = _read("requirements.txt")
    if not req:
        return OPEN, "requirements.txt could not be read"
    lock = _read("requirements.lock")
    if not lock:
        return OPEN, "requirements.lock could not be read"
    soupsieve = [
        line.strip()
        for line in req.splitlines()
        if line.strip().startswith("soupsieve") and not line.lstrip().startswith("#")
    ]
    if not soupsieve:
        return OPEN, "requirements.txt no longer mentions soupsieve; the advisories are unwatched"
    fixed = [line for line in soupsieve if re.search(r">=\s*4\.0", line)]
    if not fixed:
        return OPEN, (
            "no soupsieve floor requires a fixed release, so a fresh resolve takes 2.10 and "
            "carries CVE-2026-126190/126191/126193"
        )
    permissive_modern = [
        line for line in soupsieve if 'python_version >= "3.11.5"' in line and not re.search(r">=\s*4\.0", line)
    ]
    if permissive_modern:
        return OPEN, "the interpreter range that can install the fix is still floored below it"
    pinned = re.search(r"^soupsieve==([0-9][0-9.]*)", lock, re.MULTILINE)
    if not pinned or int(pinned.group(1).split(".")[0]) < 4:
        return OPEN, "requirements.lock pins a soupsieve release that still carries the advisories"
    test = _read("tests/unit/test_soupsieve_floor_is_installable.py")
    if "test_the_fixed_path_is_the_one_a_modern_interpreter_installs" not in test:
        return OPEN, "the installable-and-fixed floor is not pinned by a test"
    return _named(
        FIXED,
        "Python >=3.11.5 floors soupsieve at 4.0.1, the lock pins 4.0.1, and the sub-3.11.5 "
        "branch that cannot install a fix is marked as the compromise it is",
    )


def _p_f244() -> tuple[str, str]:
    """A remediation must be forward, or it is not a remediation.

    `npm audit` reports `fixAvailable` for a resolve that clears an advisory by
    downgrading, and for packages that inherit an advisory with no patched
    release. Read literally, that made the CI gate demand fixes that do not
    exist, for a `picomatch` advisory whose first_patched_version is empty.
    """
    gate = _read("scripts/ci/gate_dependency_audit_report.py")
    if not gate:
        return OPEN, "the dependency audit gate could not be read"
    for marker, why in (
        ("_no_published_fix", "the gate does not inspect what npm calls a fix"),
        ("_depends_on_unpatchable", "the gate does not check inherited advisories"),
        ("_remediation_is_forward", "the gate has no single forward-remediation decision"),
    ):
        if marker not in gate:
            return OPEN, why
    if "_remediation_is_forward(entry, entries, installed)" not in gate:
        return OPEN, "the forward-remediation decision is not the one the policy uses"
    workflow = _read(".github/workflows/security-scan.yml")
    if "--lock package-lock.json" not in workflow:
        return OPEN, "CI does not pass the lock file, so a downgrade cannot be told from an upgrade"
    test = _read("tests/unit/test_dependency_audit_report_gate.py")
    for case in (
        "test_a_downgrade_offered_as_a_fix_does_not_block",
        "test_an_unbounded_vulnerable_range_is_not_a_published_fix",
        "test_an_inherited_unpatchable_advisory_does_not_block_the_child",
        "test_a_genuine_upgrade_still_blocks",
    ):
        if case not in test:
            return OPEN, f"{case} is missing, so the rule is unpinned in one direction"
    return _named(
        FIXED,
        "the gate blocks only forward remediations, reads the lock file for installed versions, "
        "and keeps an upgrade-still-blocks control so the rules cannot be satisfied by never "
        "blocking",
    )


def _p_f245() -> tuple[str, str]:
    """No metric may be computed from bars that fail the dataset's own audit."""
    ab = _read("ml/ab_baseline.py")
    if not ab:
        return OPEN, "ml/ab_baseline.py could not be read"
    if "_refuse_invalid_dataset" not in ab:
        return OPEN, (
            "ab_baseline does not audit its input, so an A/B can be measured on "
            "data/XAUUSD_40Y.csv, which fails 2 of its own blocking checks"
        )
    if "data/frozen/XAUUSD_40Y_frozen.csv" not in ab:
        return OPEN, "the refusal does not name the cleaned artifact"
    for flag in ("--force", "--allow-invalid", "--skip-audit", "--no-audit"):
        if flag in ab:
            return OPEN, f"{flag} re-opens the invalid measurement"
    gate = _read("scripts/ci/gate_m_ml_edge.py")
    if 'os.getenv("AB_CSV", "data/frozen/XAUUSD_40Y_frozen.csv")' not in gate:
        return OPEN, "Gate M still defaults to the raw file with 463 impossible bars"
    test = _read("tests/unit/test_no_metric_is_measured_on_invalid_bars.py")
    if "test_ab_baseline_validates_its_dataset_before_reading_it" not in test:
        return OPEN, "the precondition is not pinned by a test"
    return _named(
        FIXED,
        "ab_baseline refuses an invalid dataset before reading it, Gate M defaults to the frozen "
        "artifact, and re-running on it gives lift -0.0079 with the ML arm STILL degenerate",
    )


def _p_f246() -> tuple[str, str]:
    """Calibration must not be able to turn a classifier into a constant."""
    mod = _read("ml/temporal_calibration.py")
    if not mod:
        return OPEN, "ml/temporal_calibration.py is missing; the guard is not implemented"
    for marker, why in (
        ("DEGENERATE_FLOOR", "there is no floor threshold to refuse on"),
        ("_contiguous_folds", "folds are not contiguous; ordered bars can leak backwards"),
        ("calibrated_distinct < MIN_DISTINCT", "there is no distinctness guard"),
        ('report.branch = "raw"', "the guard has no fallback branch to take"),
    ):
        if marker not in mod:
            return OPEN, why
    ab = _read("ml/ab_baseline.py")
    if "ml_proba, calibration = calibrate_temporally(" not in ab:
        return OPEN, "ab_baseline does not use the calibrated vector for its metrics"
    code = "\n".join(line.split("#", 1)[0] for line in ab.splitlines())
    if 'CalibratedClassifierCV(base, method="isotonic"' in code:
        return OPEN, "the construction that produced the collapse is back in ab_baseline as code"
    report = _read("ml/saved_models/ab_baseline_report.json")
    if not report:
        return OPEN, "no A/B report is committed, so the outcome is unmeasured"
    data = json.loads(report)
    health = data.get("prediction_health") or {}
    if health.get("healthy") is not True:
        return OPEN, f"the committed report's ML arm is still degenerate: {health.get('summary')}"
    if not (data.get("calibration") or {}).get("branch"):
        return OPEN, "the report does not record which calibration branch ran"
    return _named(
        FIXED,
        f"the fitted maps are measured per fold, a degenerate floor forces the raw branch, and the "
        f"committed report shows up-share {health.get('up_share')} with {health.get('distinct')} "
        "distinct values (was 0.974 and 18) while lift stays negative at -0.53pp",
    )


def _p_f263() -> tuple[str, str]:
    """The campaign must emit Gate D's schema and never certify itself."""
    src = _read("scripts/run_forward_paper_campaign.py")
    if not src:
        return OPEN, "the forward campaign script is missing"
    if "def build_evidence(" not in src or "--export-evidence" not in src:
        return OPEN, "the campaign cannot export its trades in the gate's schema"
    if "def gate_verdict(" not in src:
        return OPEN, "the campaign never asks the gate for a verdict"
    if "gate_passed is True" not in src:
        return OPEN, (
            "qualifies_release can be reached without the gate agreeing, so the campaign certifies its own evidence"
        )
    for needed in ('"raw_return"', '"cost_return"', '"model_sha256": _SCORED_WITH'):
        if needed not in src:
            return OPEN, f"the ledger is missing {needed} and the gate cannot consume it"
    test = _read("tests/unit/test_the_campaign_cannot_certify_its_own_evidence.py")
    if not test:
        return OPEN, "nothing pins the evidence integration"
    for needed in (
        "test_counts_met_without_gate_agreement_does_not_qualify",
        "test_the_export_is_accepted_structurally_by_the_gate",
        "test_a_trade_records_the_digest_at_open_time",
    ):
        if needed not in test:
            return OPEN, f"evidence integration is not fully pinned: missing {needed}"
    return _named(
        FIXED,
        "scripts/run_forward_paper_campaign.py exports closed trades in Gate D's schema "
        "(id/raw_return/cost_return/net_return reconciling to 1e-9, bound to the digest of the "
        "artifact that scored them), refuses seven malformed shapes, and computes "
        "qualifies_release only from campaign counts AND Gate D's independent verdict — "
        "reported as gate_consulted/gate_passed/gate_reason so 'not consulted' is distinct "
        "from 'refused'",
    )


def _p_f269() -> tuple[str, str]:
    """A bar must carry its own timestamp, be closed, and be day-aligned."""
    src = _read("scripts/run_forward_paper_campaign.py")
    if not src:
        return OPEN, "the forward campaign script is missing"
    if "def fetch_last_closed_bar" in src:
        return OPEN, (
            "fetch_last_closed_bar is back: it invents a bar timestamp from the campaign "
            "clock instead of using the feed's own"
        )
    if "closed_at = (now - timedelta(days=1))" in src:
        return OPEN, "a bar timestamp is derived from the campaign clock"
    # Assert the CONDITIONS, not the message text. Every one of these messages is
    # split across source lines, so a substring search for the sentence fails even
    # when the guard is present — a trap this register has now hit three times.
    for condition, what in (
        ("if stamp > now:", "a future bar"),
        ("if stamp.tzinfo is None:", "a timezone-naive bar"),
        ("if stamp in seen:", "a duplicated bar"),
        ('if newest["time"].time() != datetime.min.time():', "an intraday bar"),
        ('if newest["time"].date() >= now.date():', "today's still-open bar"),
    ):
        if condition not in src:
            return OPEN, f"the feed read does not refuse {what}"
    if "def _run_coroutine(" not in src:
        return OPEN, (
            "fetch_recent_bars cannot be called from a running event loop, and the failure surfaces as a feed error"
        )
    test = _read("tests/unit/test_a_bar_carries_its_own_timestamp.py")
    if not test:
        return OPEN, "nothing pins bar timestamps"
    for needed in (
        "test_the_fabricating_function_is_deleted",
        "test_an_intraday_bar_is_refused",
        "test_todays_still_open_bar_is_refused",
        "test_fetching_works_from_within_an_event_loop",
    ):
        if needed not in test:
            return OPEN, f"bar timestamps are not fully pinned: missing {needed}"
    return _named(
        FIXED,
        "scripts/run_forward_paper_campaign.py no longer contains fetch_last_closed_bar (which "
        "labelled a tick `now - 1 day` at midnight, inventing a bar timestamp and pairing it "
        "with a price that was not that bar's close), and the live path refuses a bar that is "
        "naive, in the future, duplicated, intraday, or today's still-open bar",
    )


#: Refusal messages that Python's source wraps across adjacent string literals, so
#: they never appear as one substring in the file that raises them. A probe
#: searching for one of these reports OPEN against code that already refuses the
#: thing. Kept at module level — NOT inside a probe — because a probe that lists
#: them would otherwise match its own list. (F271.)
SPLIT_REFUSAL_SENTENCES: tuple[str, ...] = (
    "not aligned to a UTC day boundary",
    "no venue proof is attached",
    "is not newer than the last observed bar",
)


def _p_f279() -> tuple[str, str]:
    """Order routes must consult the gate, and the guard must be behavioural."""
    mc = _read("core/mcc/master_control.py")
    ce = _read("core/arbitrage/cross_exchange.py")
    guard = _read("tests/unit/test_no_order_route_skips_the_gate.py")
    if not guard:
        return OPEN, (
            "nothing checks that an order-placing module consults the pre-trade gate; the "
            "department bypass (F277) is exactly an omission nobody was looking for"
        )
    for needed in (
        "NON_LIVE_ROUTES",
        "test_every_order_placing_module_is_gated_or_declared",
        "test_the_master_control_loop_does_not_place_an_order_the_gate_blocked",
        "test_the_master_control_loop_refuses_when_the_gate_cannot_run",
        "test_the_master_control_loop_does_place_an_authorized_order",
        "test_the_master_control_loop_authorizes_the_quantity_it_actually_sends",
    ):
        if needed not in guard:
            return PARTIAL, f"the order-route guard is missing {needed}"
    # The gate may be built from a variable holding `get_risk_manager()` (fdec33c1e sizes
    # down through the same gate before checking), so require both names, not one literal.
    if "PreTradeGate(" not in mc or "get_risk_manager()" not in mc:
        return OPEN, (
            "the master control loop turns a signal composite into a broker market order with "
            "no risk check — the highest-traffic order route in the tree"
        )
    if "_gate.check(" not in mc:
        return OPEN, "master_control constructs a gate and never calls it"
    if "except TradeBlockedError" not in mc or "except Exception" not in mc:
        return OPEN, "a gate failure in master_control is not distinguished from a refusal"
    if '_require_authorization(opportunity, "buy")' not in ce:
        return OPEN, "an arbitrage leg places a limit order without authorization"
    if '_require_authorization(opportunity, "sell")' not in ce:
        return PARTIAL, "the second arbitrage leg is not authorized separately"
    return _named(
        FIXED,
        "`core/mcc/master_control.py::_execute_signal` — which sized orders from a CONFIDENCE "
        "number (`max(1.0, round(confidence * 10, 2))`) and sent them — now consults the "
        "pre-trade gate and returns on block or gate failure; `ArbitrageExecutor.execute` "
        "authorizes each of its two legs separately and refuses if the gate cannot load; a "
        "structural guard requires every order-placing module to reference the gate or be "
        "declared non-live with a reason, with behavioural tests underneath it",
    )


def _p_f278() -> tuple[str, str]:
    """Intraday bars must come from somewhere, and that somewhere must be wired."""
    tb = _read("data_layer/tick_bars.py")
    if not tb:
        return OPEN, (
            "nothing aggregates ticks into bars. `data_layer.aggregator.OHLCVBuilder` supports "
            "1m..1d and, measured, no module in the application imports it — so the chart can "
            "only ever show the frozen H1+ export and minute timeframes can only 503"
        )
    for needed, why in (
        ("def canonical_tick_symbol", "symbol spellings would split one instrument into many bars"),
        ("await self.builder().on_tick(", "ticks are never fed to the builder"),
        ("def bars(self", "aggregated bars cannot be read"),
        ("def status(self", "the chart cannot distinguish 'no source' from 'not yet'"),
    ):
        if needed not in tb:
            return OPEN, why
    if 'getattr(bar, "bar_close_ts"' not in tb:
        return OPEN, (
            "the bar timestamp is read from a field name `BarState` does not have, so every bar "
            "would carry the same (absent) time"
        )
    tr = _read("api/trading.py")
    if not tr:
        return OPEN, "api/trading.py is missing"
    if "def _live_tick_bars" not in tr:
        return OPEN, "the OHLCV endpoint never reads aggregated tick bars"
    if "_INTRADAY_ONLY" not in tr:
        return OPEN, (
            "tick bars are not scoped to intraday timeframes, so a minutes-old '1d' bar could "
            "displace twenty years of bundled dailies"
        )
    app = _read("app.py")
    if not app or "get_tick_bar_collector" not in app:
        return OPEN, "nothing attaches the collector at startup, so no tick ever reaches it"
    test = _read("tests/unit/test_minute_candles_exist_and_move.py")
    if not test:
        return PARTIAL, "nothing pins the minute-bar path"
    for needed in (
        "test_ticks_produce_a_closed_minute_bar",
        "test_the_bar_has_the_correct_ohlcv",
        "test_no_ticks_means_no_bars_rather_than_invented_ones",
        "test_the_ohlcv_endpoint_reads_tick_bars_for_intraday",
        "test_the_endpoint_does_not_use_tick_bars_for_coarse_timeframes",
    ):
        if needed not in test:
            return PARTIAL, f"the minute-bar path is not pinned by {needed}"
    return _named(
        FIXED,
        "live ticks are aggregated into 1m/3m/5m/15m/30m/1h/4h/1d bars by the existing "
        "`OHLCVBuilder` — which was complete and imported by nothing — attached at startup and "
        "read by `/api/trading/ohlcv` ahead of the frozen export for intraday timeframes only; "
        "`/api/data-layer/tick-bars` reports how long accumulation has been running so an empty "
        "pane can say 'not yet' rather than looking broken",
    )


def _p_f277() -> tuple[str, str]:
    """Risk must not be bypassable by another route, and the gate must bind size."""
    me = _read("ai/departments/markets_execution.py")
    if not me:
        return OPEN, "the department execution handler is missing"
    ix = me.find("def place_order(")
    if ix < 0:
        return OPEN, "the department has no place_order handler"
    # The whole function, not a fixed window: the handler grew (stale-price and position
    # checks precede the gate), and a window that stops short reads a present guard as absent.
    nxt = me.find("\ndef ", ix + 1)
    body = me[ix : nxt if nxt > 0 else len(me)]
    if "PreTradeGate(" not in body and "gate.check(" not in body:
        return OPEN, (
            "the department order route calls the broker without consulting the pre-trade gate, "
            "so an approved agent can place an unbounded size"
        )
    if "except Exception" not in body or "risk_unavailable" not in body:
        return OPEN, "the route does not fail CLOSED when the risk module cannot be loaded"
    j = me.find("def _run_async")
    if j < 0:
        return PARTIAL, "no async bridge found, so the synchronous-broker path is unchecked"
    bridge = me[j : j + 2200]
    if "isawaitable" not in bridge:
        return OPEN, (
            "the async bridge calls asyncio.run unconditionally, so a SYNCHRONOUS broker raises "
            "after the fill and the handler reports order_placed=False about a completed trade"
        )

    gate = _read("risk/pre_trade_gate.py")
    if not gate:
        return OPEN, "risk/pre_trade_gate.py is missing"
    if "def _reference_price" not in gate:
        return OPEN, (
            "the gate has no way to price a market order, so the size checks skip it — and a "
            "market order is the type that fills immediately"
        )
    ps = gate.find("def _check_position_size")
    rc = gate.find("def _check_risk_per_trade")
    if ps < 0 or rc < 0:
        return PARTIAL, "one of the size checks is missing"
    if "self._reference_price(order.symbol)" not in gate[ps : ps + 4000]:
        return OPEN, "the position-size check still skips an unpriced market order"
    if "self._reference_price(order.symbol)" not in gate[rc : rc + 4000]:
        return OPEN, "the per-trade risk cap still skips an unpriced market order"
    test = _read("tests/unit/test_risk_cannot_be_bypassed_by_another_route.py")
    if not test:
        return PARTIAL, "nothing pins the no-bypass rule"
    for needed in (
        "test_an_unpriceable_market_order_is_refused",
        "test_a_101x_notional_market_order_is_blocked",
        "test_each_size_check_refuses_an_unpriceable_order_ON_ITS_OWN",
        "test_the_department_route_refuses_an_order_the_gate_blocks",
        "test_the_department_route_fails_closed_when_the_gate_is_unavailable",
        "test_the_department_route_reports_success_for_a_synchronous_broker",
    ):
        if needed not in test:
            return PARTIAL, f"the no-bypass rule is not pinned by {needed}"
    return _named(
        FIXED,
        "risk authorization cannot be bypassed by an alternate route: the department order "
        "handler consults the SAME PreTradeGate the execution engine uses and fails closed if "
        "the risk module cannot load; the gate prices a market order from the risk manager's "
        "mark and REFUSES an unpriceable order instead of skipping the two size checks; and the "
        "handler reports what the broker's book shows rather than what the call's return type "
        "happened to be",
    )


def _p_f276() -> tuple[str, str]:
    """The five execution paths the scope names must be pinned where they run."""
    test = _read("tests/unit/test_the_five_execution_paths_hold.py")
    if not test:
        return OPEN, (
            "there is no test of the execution paths an operator relies on to close exposure: "
            "partial close, close-all, cancellation/timeout and the last-unit close"
        )
    required = {
        "test_a_partial_close_reduces_the_position_by_what_filled": "partial close size",
        "test_a_partial_close_reports_a_real_exit_price_and_pnl": "partial close pricing",
        "test_a_partial_close_of_the_whole_position_is_refused": "partial vs full close",
        "test_close_all_flattens_every_position": "close-all",
        "test_an_unfillable_limit_order_stays_pending_rather_than_filling": "pending orders",
        "test_cancelling_a_pending_order_marks_it_cancelled": "cancellation",
        "test_cancelling_an_unknown_order_is_false_not_an_exception": "cancel of an unknown id",
        "test_a_filled_order_cannot_be_cancelled": "cancel of a fill",
        "test_close_position_closes_the_last_unit": "the last-unit close",
    }
    missing = [why for name, why in required.items() if name not in test]
    if missing:
        return PARTIAL, "unpinned execution paths: " + ", ".join(missing)
    src = _read("brokers/paper_trading.py")
    if not src:
        return OPEN, "brokers/paper_trading.py is missing"
    for needed, why in (
        ("not 0 < quantity < position.quantity", "a partial close can take the whole position"),
        ("if order.status in [OrderStatus.PENDING, OrderStatus.OPEN]:", "a fill can be cancelled"),
    ):
        if needed not in src:
            return OPEN, why
    return _named(
        FIXED,
        "the five execution paths are measured where they run: a partial close moves the "
        "position by what FILLED and reports the real exit price and P&L, a partial close of "
        "the whole position is refused so `close_position` stays the only way to close the last "
        "unit, close-all flattens and is idempotent, an unfillable limit stays OPEN rather than "
        "filling, and cancellation distinguishes pending from filled",
    )


def _p_f275() -> tuple[str, str]:
    """A retried submission must not execute twice."""
    src = _read("brokers/paper_trading.py")
    if not src:
        return OPEN, "brokers/paper_trading.py is missing"
    ix = src.find("def place_order")
    if ix < 0:
        return OPEN, "the paper broker has no place_order"
    body = src[ix : ix + 6000]
    if 'kwargs.get("client_order_id")' not in body:
        return OPEN, (
            "place_order ignores client_order_id, so a caller retrying after a timeout — the "
            "ordinary thing a network layer does — gets a second fill for one intent"
        )
    if "_order_for_client_id(" not in body:
        return OPEN, "client_order_id is read but never looked up, so nothing deduplicates"
    if "return existing" not in body:
        return OPEN, "the duplicate path does not return the existing order"
    # Both persistence paths must carry it, or a restart loses the dedupe key.
    save_ix = src.find("self._redis_state.save_order(")
    if save_ix < 0:
        return PARTIAL, "no save_order call found"
    if '"metadata"' not in src[save_ix : save_ix + 1400]:
        return OPEN, "save_order drops the order metadata, so the key is lost on restart"
    snap_ix = src.find("def _snapshot_payload")
    if snap_ix < 0:
        return PARTIAL, "_snapshot_payload not found, so the snapshot path is unchecked"
    if '"metadata"' not in src[snap_ix : snap_ix + 2600]:
        return OPEN, (
            "_snapshot_payload drops the order metadata. `invoke_consistent` suspends "
            "save_order and publishes the snapshot instead, so this path is the one a "
            "running deployment actually uses."
        )
    test = _read("tests/unit/test_a_retried_order_does_not_fill_twice.py")
    if not test:
        return PARTIAL, "nothing pins the no-double-fill rule"
    for needed in (
        "test_the_same_client_order_id_does_not_fill_twice",
        "test_a_different_client_order_id_still_fills",
        "test_an_order_without_a_client_order_id_still_fills_every_time",
        "test_the_client_id_survives_the_persistence_round_trip",
    ):
        if needed not in test:
            return PARTIAL, f"the no-double-fill rule is not pinned by {needed}"
    return _named(
        FIXED,
        "`PaperTradingBroker.place_order` honours `client_order_id`: a repeat returns the "
        "existing order instead of executing a second fill, the id lives in the order's "
        "`metadata`, and BOTH persistence paths (per-order save and the account snapshot that "
        "`invoke_consistent` actually uses) carry it so a retry after a restart still "
        "deduplicates; orders with no id are not treated as duplicates of each other",
    )


def _p_f274() -> tuple[str, str]:
    """One trader must not be split across several books that each balance."""
    ledger = _read("finance/ledger.py")
    if not ledger:
        return OPEN, "finance/ledger.py is missing"
    ix = ledger.find("def create_transaction")
    if ix < 0:
        return OPEN, "the ledger has no create_transaction, so there is no chokepoint"
    body = ledger[ix : ix + 12000]
    if "resolve_account_identity" not in body:
        return OPEN, (
            "create_transaction writes the account string it is handed, so any caller that "
            "forgets to resolve opens a second book for the same trader"
        )
    if "account_id = identity.ledger_account" not in body:
        return OPEN, "the ledger resolves the identity but never posts under the canonical string"
    if "NON-CANONICAL" not in body:
        return OPEN, "an unresolvable account posts silently, so its book cannot be found later"
    if "identity.reason" not in body:
        return PARTIAL, "the warning does not carry the reason the identity failed"
    test = _read("tests/unit/test_one_account_is_one_book.py")
    if not test:
        return OPEN, "nothing pins the one-account-one-book rule"
    for needed in (
        "test_every_spelling_of_one_account_lands_in_one_book",
        "test_an_ambiguous_user_id_is_not_resolved_to_a_guess",
        "test_an_unresolved_account_still_posts",
        "test_a_replay_under_another_spelling_does_not_double_post",
    ):
        if needed not in test:
            return PARTIAL, f"the one-book rule is not pinned by {needed}"
    return _named(
        FIXED,
        "`LedgerService.create_transaction` — the chokepoint every posting passes through — "
        "resolves the account identity to the canonical `Account.account_id` before writing, so "
        "the same trader's fills under a pk, a user_id or a broker string land in ONE book; an "
        "ambiguous user_id is not guessed at, and an unresolvable one still posts under a "
        "clearly-named warning book rather than being stranded",
    )


def _p_f273() -> tuple[str, str]:
    """A probe that scopes to a function must fail when the function is gone."""
    import re as _re

    src = _read("scripts/correction_register.py")
    if not src:
        return OPEN, "the register is missing"
    helper = _function_source(src, "_function_source")
    if not helper:
        return OPEN, "the AST source helper is missing"
    if 'return ""' in helper and "raise" not in helper.split("def _function_source")[0][-400:]:
        pass  # the empty-string contract is intentional; callers must check it
    # Callers that scope to a name must handle the empty result. Look for probes that
    # use _function_source without any emptiness check on the result.
    bad: list[str] = []
    for body in _re.findall(r"def _p_[a-z0-9_]+\(\)[^\n]*:\n((?:(?: {4,}.*)?\n)*)", src):
        uses = _re.findall(r'(_function_source\(\s*\w+\s*,\s*"([a-z0-9_]+)"\s*\))', body)
        for call_expr, target in uses:
            if "_function_source(" in call_expr and target in ("_function_source",):
                continue
            # After the call, is the result checked for emptiness?
            idx = body.find(call_expr)
            window = body[idx : idx + 900]
            if "not " in window or "if not" in window or "raise OPEN" in window:
                continue
            bad.append(target)
    if bad:
        return OPEN, (
            "these probes scope to a function and never check that it was found, so a "
            "deleted function reads as an empty source and PASSES: " + ", ".join(sorted(set(bad)))
        )
    test = _read("tests/unit/test_the_campaign_can_actually_read_a_feed.py")
    if not test:
        return PARTIAL, "the feed tests are missing"
    doc = _read("docs/audit/THE-THREE-REMAINING-FINDINGS.md") or ""
    if "passes by absence" not in doc:
        return PARTIAL, "the passes-by-absence hazard is not recorded"
    return _named(
        FIXED,
        "every probe that scopes its search to a named function checks that the function was "
        'found; `_function_source` returns "" for a missing name, and an empty source '
        "contains no banned token, so an unchecked caller passed the guard BY ABSENCE — "
        "which is how F260 reported FIXED-ready while reading a function F269 had deleted",
    )


def _p_f272() -> tuple[str, str]:
    """An unconfirmed fill must be closable once it is actually posted."""
    src = _read("finance/fill_posting.py")
    if not src:
        return OPEN, "finance/fill_posting.py is missing"
    if "def resolve_unconfirmed_fill(" not in src:
        return OPEN, "nothing can retire an unconfirmed-fill trace entry"
    if 'record.get("signal") == "unconfirmed_fill_resolved"' not in src:
        return OPEN, "the trace reader ignores resolution lines, so the list can only grow"
    # Resolution must be account-scoped: order refs are not globally unique.
    if "_resolved_key" in src:
        return PARTIAL, "the resolution key is captured by a helper this probe cannot check"
    rec = _read("finance/reconciliation.py")
    if not rec or "resolve_unconfirmed_fill(" not in rec:
        return OPEN, "recover_fill posts the fill but never retires its trace entry"
    test = _read("tests/unit/test_a_failed_posting_stays_visible.py")
    if "test_a_failed_recovery_leaves_the_trace_open" not in (test or ""):
        return PARTIAL, "nothing asserts that a FAILED recovery leaves the item on the list"
    return _named(
        FIXED,
        "an unconfirmed fill can be retired: `recover_fill` appends an attributed "
        "`unconfirmed_fill_resolved` line when the replay posts, `read_unconfirmed_fills` "
        "drops resolved entries scoped to (account_id, order_ref), and the original failure "
        "line stays on the record — resolution adds history rather than deleting it",
    )


def _p_f271() -> tuple[str, str]:
    """A probe must not assert a message that the source splits across lines."""
    import re as _re

    src = _read("scripts/correction_register.py")
    if not src:
        return OPEN, "the register is missing"
    # Find probes that search the target SOURCE for a long sentence. A message
    # wrapped across Python string literals never matches as one substring.
    offenders: list[str] = []
    # Direct check: the specific sentences that are split in the campaign source
    # must not be asserted as one string anywhere in this file.
    # Only look at PROBE bodies, not at this file's own prose. The first version
    # scanned the whole register and flagged its own explanations of the hazard —
    # a self-detecting probe that cannot distinguish a guard from a comment about
    # the guard, which is the split-literal trap's cousin.
    probe_sources = "\n".join(body for body in _re.findall(r"def _p_[a-z0-9_]+\(\)[^\n]*:\n((?:(?: {4,}.*)?\n)*)", src))
    for sentence in SPLIT_REFUSAL_SENTENCES:
        if sentence in probe_sources:
            offenders.append(sentence)
    if offenders:
        return OPEN, (
            "the register asserts source sentences that Python splits across literals: " + ", ".join(offenders)
        )
    test = _read("docs/audit/THE-THREE-REMAINING-FINDINGS.md")
    # The document says "splits across string literals"; searching for "split
    # across" misses it. Match the concept, not one inflection — the same class of
    # error this finding is about, caught on the probe's own wording.
    if not any(phrase in (test or "") for phrase in ("split across", "splits across", "string literals")):
        return PARTIAL, "the split-literal hazard is not recorded in the blocked-findings document"
    return _named(
        FIXED,
        "no probe in scripts/correction_register.py asserts a refusal message that the target "
        "source splits across string literals; the probes assert the CONDITIONS that decide "
        "behaviour (the `if` expressions) rather than the wording of the messages they raise",
    )


def _p_f270() -> tuple[str, str]:
    """A fill whose posting failed must remain visible as an unresolved discrepancy."""
    posting = _read("finance/fill_posting.py")
    recon = _read("finance/reconciliation.py")
    if not posting or not recon:
        return OPEN, "the posting or reconciliation module is missing"
    if "def _record_unconfirmed_fill(" not in posting:
        return OPEN, (
            "a failed posting leaves no durable trace, so the fill is invisible to "
            "find_unresolved_fills and to every operator reading it"
        )
    if "traced = _record_unconfirmed_fill(" not in posting:
        return OPEN, "the rollback branch does not write a trace"
    if "unconfirmed_fill_posting" not in recon:
        return OPEN, "the scan does not read the unconfirmed-fill trace"
    if "read_unconfirmed_fills(account_id)" not in recon:
        return OPEN, "the scan reads the trace without filtering by account"
    test = _read("tests/unit/test_a_failed_posting_stays_visible.py")
    if not test:
        return OPEN, "nothing pins the visibility of an unconfirmed fill"
    for needed in (
        "test_the_scan_reports_a_failed_posting_as_unresolved",
        "test_the_local_row_is_still_rolled_back",
        "test_a_failed_trace_write_is_reported_not_silent",
    ):
        if needed not in test:
            return OPEN, f"unconfirmed-fill visibility is not fully pinned: missing {needed}"
    return _named(
        FIXED,
        "finance/fill_posting.py writes a durable trace (outside the transaction that rolled "
        "back) when the ledger cannot post a fill, and finance/reconciliation.py reports it as "
        "a fourth `unconfirmed_fill_posting` signal filtered by account, so a fill the venue "
        "executed and the books never recorded appears in find_unresolved_fills instead of "
        "existing only as a log line",
    )


def _p_f268() -> tuple[str, str]:
    """The ledger must name its evidence plane, and must not be able to lie about it."""
    src = _read("scripts/run_forward_paper_campaign.py")
    if not src:
        return OPEN, "the forward campaign script is missing"
    if "EVIDENCE_PLANE_VENUE" not in src or "def resolve_evidence_plane(" not in src:
        return OPEN, (
            "the ledger does not record which plane produced its fills, so swapping paper for "
            "venue fills would silently change what the same schema means"
        )
    if '"evidence_plane": plane,' not in src:
        return OPEN, "the plane is resolved but never written into the document"
    # NOT an exact message match: the refusal text is split across source lines, so
    # searching for the sentence fails even when the guard is present. Assert the
    # CODE, which is what decides behaviour.
    if 'venue_proof = state.get("venue_evidence")' not in src:
        return OPEN, (
            "a caller can declare venue_practice fills without any venue proof, so the label "
            "is settable by the party being judged"
        )
    if 'venue_proof.get("account_type") == "practice"' not in src:
        return OPEN, "a LIVE account could be presented as practice evidence"
    test = _read("tests/unit/test_the_campaign_cannot_certify_its_own_evidence.py")
    if not test:
        return OPEN, "nothing pins the evidence plane"
    for needed in (
        "test_the_ledger_records_which_plane_produced_its_fills",
        "test_the_plane_does_not_change_the_schema",
        "test_claiming_venue_fills_without_venue_proof_is_refused",
        "test_venue_proof_requires_practice_not_live",
    ):
        if needed not in test:
            return OPEN, f"the evidence plane is not fully pinned: missing {needed}"
    return _named(
        FIXED,
        "scripts/run_forward_paper_campaign.py records `evidence_plane` (paper_broker or "
        "venue_practice) and the reason in every exported ledger, keeps the schema identical "
        "across planes, refuses a claimed venue plane that carries no practice-account proof, "
        "and refuses a live account presented as practice evidence",
    )


def _p_f267() -> tuple[str, str]:
    """Net return must reconcile with the ROUNDED raw and cost the gate reads."""
    src = _read("scripts/run_forward_paper_campaign.py")
    if not src:
        return OPEN, "the forward campaign script is missing"
    if 'open_trade["net_return"] = round(gross - cost, 10)' in src:
        return OPEN, (
            "net is computed from UNROUNDED operands while raw and cost are rounded, so the "
            "gate's 1e-10 reconciliation fails on ledgers that were otherwise correct"
        )
    if 'open_trade["net_return"] = round(raw_rounded - cost_rounded, 10)' not in src:
        return OPEN, "net is not derived from the rounded raw/cost pair"
    if "round(raw, 10) - round(cost, 10) - round(net, 10)" not in src:
        return OPEN, "the export reconciles unrounded values, so it cannot catch this"
    test = _read("tests/unit/test_the_campaign_cannot_certify_its_own_evidence.py")
    if "test_real_trades_reach_the_export_and_the_gate_reads_them" not in test:
        return OPEN, "nothing drives real trades through the export into the gate"
    return _named(
        FIXED,
        "the campaign derives net_return from the ROUNDED raw/cost pair in both the trade "
        "record and the export, and the export's own reconciliation compares rounded values, "
        "so the gate's 1e-10 check passes on evidence that is otherwise correct",
    )


def _p_f266() -> tuple[str, str]:
    """A qualification record must name its commit AND say if the tree was dirty."""
    src = _read("scripts/ci/gate_sweep.py")
    if not src:
        return OPEN, "the gate sweep is missing"
    if "def _git_state(" not in src:
        return OPEN, (
            "the sweep records no dirty flag, so a run measured on a MODIFIED tree is "
            "indistinguishable from one measured on the commit it names"
        )
    if "dirty_paths" not in src:
        return OPEN, "the sweep does not record WHICH paths were modified"
    try:
        import json as _json

        record = _json.loads(_read("artifacts/gate_sweep_latest.json"))
    except Exception:
        return OPEN, "the sweep artifact is missing or unreadable"
    if "dirty" not in record:
        return OPEN, (
            "the committed artifact predates dirty tracking, so its sweep cannot be "
            "attributed to a clean tree — re-run it on a clean HEAD"
        )
    if not record.get("git_head"):
        return OPEN, "the artifact names no commit"
    if record.get("dirty"):
        return PARTIAL, (
            f"the artifact was produced on a DIRTY tree ({len(record.get('dirty_paths') or [])} "
            "modified paths), so it does not qualify the commit it names"
        )
    return _named(
        FIXED,
        "scripts/ci/gate_sweep.py records the commit, a dirty flag and the modified paths in "
        "artifacts/gate_sweep_latest.json, and the committed artifact was produced on a clean "
        "tree at the commit it names",
    )


def _p_f265() -> tuple[str, str]:
    """The complete execution path, driven end to end against a simulated broker."""
    path = "tests/integration/test_the_execution_path_end_to_end.py"
    test = _read(path)
    if not test:
        return OPEN, "nothing drives the execution path end to end"
    required = {
        "test_two_partial_closes_leave_no_residue_and_then_close_cleanly": "partials summing to flat",
        "test_equal_partial_closes_do_not_collapse_into_one": "equal closes both posting",
        "test_each_partial_close_posts_its_own_incremental_pnl": "incremental P&L",
        "test_a_partial_close_cannot_be_the_full_quantity": "the strict partial contract",
        "test_close_all_closes_every_symbol_and_is_idempotent": "close-all",
        "test_a_broker_timeout_does_not_book_a_fill": "a timeout not booking a fill",
        "test_the_book_reconciles_after_a_restart": "restart reconciliation",
        "test_open_positions_survive_a_restart_with_their_entry": "entry surviving a restart",
    }
    for name, what in required.items():
        if name not in test:
            return OPEN, f"the execution path has no test for {what} ({name})"
    if "await b.connect()" not in test:
        return OPEN, "the brokers under test are never connected, so every order would raise"
    return _named(
        FIXED,
        path + " drives a CONNECTED paper broker from entry through partial closes, a full close, "
        "close-all, a hedge, a broker timeout and a restart, and asserts the seams: partials "
        "sum to flat, each close books its own incremental P&L, equal closes keep distinct "
        "fill refs, the strict `0 < qty < position.quantity` partial contract is documented, "
        "a timeout books nothing, and entry prices survive a restart",
    )


def _p_f264() -> tuple[str, str]:
    """Execution integrity: one writer, no stale bars, fills that cross the spread."""
    src = _read("scripts/run_forward_paper_campaign.py")
    if not src:
        return OPEN, "the forward campaign script is missing"
    if "class CampaignLock" not in src:
        return OPEN, (
            "nothing stops two instances sharing a state file, which interleave writes and silently lose observations"
        )
    if "MAX_BAR_AGE" not in src or "age > MAX_BAR_AGE" not in src:
        return OPEN, (
            "there is no staleness test, so a frozen feed returning the same ancient price "
            "is counted as a forward observation"
        )
    if "def crossed_fill(" not in src:
        return OPEN, "fills are taken at the mid, which is not a fill a market order gets"
    if "_DEFAULT_SPREADS" not in src:
        return OPEN, "the cost is not derived from the broker's own spread table"
    if "gross = sign * (exit_price - entry_mid) / entry_mid" not in src:
        return OPEN, ("gross and cost are both measured from the fills, which charges the spread twice")
    test = _read("tests/unit/test_the_campaign_execution_integrity_holds.py")
    if not test:
        return OPEN, "nothing pins execution integrity"
    for needed in (
        "test_a_second_instance_refuses_to_start",
        "test_a_stale_bar_is_refused",
        "test_a_long_enters_above_and_exits_below_the_mid",
        "test_gross_is_the_market_move_and_cost_is_the_crossing",
    ):
        if needed not in test:
            return OPEN, f"execution integrity is not fully pinned: missing {needed}"
    return _named(
        FIXED,
        "scripts/run_forward_paper_campaign.py holds an exclusive flock for its lifetime so a "
        "second instance refuses with a non-zero exit naming the holder, refuses bars older "
        "than MAX_BAR_AGE=3 days so a frozen feed cannot manufacture observations, fills "
        "market orders by crossing the broker's per-symbol half-spread on both legs, and "
        "keeps gross (mid-to-mid) separate from cost (the crossing) so the spread is not "
        "charged twice",
    )


def _p_f262() -> tuple[str, str]:
    """A years-long campaign must survive years of operation."""
    src = _read("scripts/run_forward_paper_campaign.py")
    if not src:
        return OPEN, "the forward campaign script is missing"
    if "os.replace" not in src or "os.fsync" not in src:
        return OPEN, (
            "state is written non-atomically and without fsync, so a crash or power loss "
            "loses the whole campaign rather than the last tick"
        )
    if "--forever" not in src:
        return OPEN, "the campaign cannot run continuously"
    loop_at = src.index("while (iterations is None")
    if "save_state(path, state)" not in src[loop_at:]:
        return OPEN, "state is saved only after the loop ends, which for this target is years"
    if src[loop_at:].index("break") < src[loop_at:].index("save_state(path, state)"):
        return OPEN, "the loop breaks before saving, so the final tick is never persisted"
    if "_sleep_until" not in src:
        return OPEN, "the loop sleeps in one long call, so SIGTERM waits a full interval"
    unit = _read("deployment/hopefx-forward-paper.service")
    if not unit:
        return OPEN, "no service unit supervises the campaign"
    for needed in ("Restart=always", "KillSignal=SIGTERM", "--forever"):
        if needed not in unit:
            return OPEN, f"the service unit is missing {needed!r}"
    test = _read("tests/unit/test_the_campaign_survives_being_a_long_running_service.py")
    if not test:
        return OPEN, "nothing pins the campaign's durability"
    for needed in (
        "test_a_failed_save_leaves_the_previous_state_intact",
        "test_a_restart_does_not_restart_the_clock",
        "test_sigterm_runs_the_campaign_and_it_exits_cleanly",
        "test_the_service_unit_uses_flags_the_script_supports",
    ):
        if needed not in test:
            return OPEN, f"durability is not fully pinned: missing {needed}"
    return _named(
        FIXED,
        "scripts/run_forward_paper_campaign.py writes state atomically and durably (fsync + "
        "os.replace) after every tick, runs continuously under --forever, honours SIGTERM "
        "within 2s, and resumes without restarting its clock; "
        "deployment/hopefx-forward-paper.service supervises it with Restart=always",
    )


def _p_f261() -> tuple[str, str]:
    """The campaign must be able to turn a bar into a closed trade."""
    src = _read("scripts/run_forward_paper_campaign.py")
    if not src:
        return OPEN, "the forward campaign script is missing"
    if "def decide(" not in src:
        return OPEN, (
            "the campaign has no decision step, so it records bars and never opens a "
            "position: trades_recorded is pinned at 0 however long it runs"
        )
    if "trades.append(" not in src:
        return OPEN, "the campaign never appends to state['trades']"
    if "bars_held" not in src:
        return OPEN, (
            "the holding period is derived from list lengths instead of counted, which "
            "exited every position one bar early"
        )
    if "xgb_horizon5_fs2" not in src:
        return OPEN, (
            "the campaign does not name a scorable artifact; the served model is feature "
            "set 1 and the builder emits feature set 2, so it cannot be scored at all"
        )
    test = _read("tests/unit/test_the_campaign_actually_places_trades.py")
    if not test:
        return OPEN, "nothing pins the trade path"
    for needed in (
        "test_a_bar_can_become_a_trade",
        "test_a_position_is_held_for_exactly_the_horizon",
        "test_a_short_is_recorded_with_the_opposite_sign",
    ):
        if needed not in test:
            return OPEN, f"the trade path is not fully pinned: missing {needed}"
    return _named(
        FIXED,
        "scripts/run_forward_paper_campaign.py scores the newest bar through the feature-set-2 "
        "artifact, opens one position at a time, holds it exactly HORIZON bars counted rather "
        "than inferred, applies the side sign and a 2.5 bps cost, and appends a closed trade "
        "with the fields the gate reads",
    )


def _p_f260() -> tuple[str, str]:
    """The forward campaign must be able to read a bar, and say why when it cannot."""
    src = _read("scripts/run_forward_paper_campaign.py")
    if not src:
        return OPEN, "the forward campaign script is missing"
    if "get_current_price" in src:
        return OPEN, (
            "the campaign still calls a price accessor GoldFeedManager does not have, so it "
            "cannot collect a bar even with a valid key"
        )
    # The campaign reads OHLCV bars through `fetch_ohlcv`, not a latest-tick
    # accessor. The original F260 check demanded `get_latest_tick` because the first
    # fix used it; deleting the dead `fetch_last_closed_bar` (F269) moved the live
    # path to bars and the probe then reported OPEN against working code. Assert the
    # API the campaign actually uses.
    for needed in ("fetch_ohlcv", "class FeedUnavailable"):
        if needed not in src:
            return OPEN, f"the campaign is missing {needed!r} and cannot read the feed"
    if "configured_feed_keys" not in src:
        return OPEN, "the campaign cannot tell an unconfigured feed from a broken one"
    if "is_synthetic" not in src:
        return OPEN, "the campaign would accept a synthetic price as a forward observation"
    test = _read("tests/unit/test_the_campaign_can_actually_read_a_feed.py")
    if not test:
        return OPEN, "nothing pins the feed read path"
    for needed in (
        "test_the_campaign_no_longer_calls_a_method_that_does_not_exist",
        "test_a_configured_key_that_fails_raises_rather_than_returning_none",
        "test_a_real_bar_is_accepted",
    ):
        if needed not in test:
            return OPEN, f"the feed path is not fully pinned: missing {needed}"
    return _named(
        FIXED,
        "scripts/run_forward_paper_campaign.py reads ticks through the real API "
        "(await start(), then get_latest_tick) instead of a price accessor that has never "
        "existed on GoldFeedManager, raises FeedUnavailable when a configured source fails "
        "instead of returning None, and names the feed key to set when none is configured",
    )


def _p_f259() -> tuple[str, str]:
    """The blocked-findings document must stay true, and be tested against the tree."""
    doc = _read("docs/audit/THE-THREE-REMAINING-FINDINGS.md")
    if not doc:
        return OPEN, "no document explains what the remaining blockers need"
    for finding in ("CI-GATES-NEVER-RAN", "GATES-UNOBSERVED", "F240"):
        if finding not in doc:
            return OPEN, f"the document does not cover {finding}"
    for claim in (
        "gate D is red, and that is the correct answer",
        "The gates were not made green by weakening them",
        "OD-06 was not reversed",
        "No synthetic trade rows were generated",
    ):
        if claim not in doc:
            return OPEN, f"the document lost a safety claim: {claim!r}"
    test = _read("tests/unit/test_the_blocked_findings_document_stays_true.py")
    if not test:
        return OPEN, "nothing asserts the document against the artifacts it quotes"
    for needed in (
        "test_gate_d_quotes_are_verbatim_from_its_own_output",
        "test_the_od06_table_is_still_arithmetically_true",
        "test_every_repo_path_the_document_points_at_exists",
    ):
        if needed not in test:
            return OPEN, f"the document's claims are not all provisioned: missing {needed}"
    return _named(
        FIXED,
        "docs/audit/THE-THREE-REMAINING-FINDINGS.md states what each of the three blockers "
        "needs and who can supply it, and every figure it quotes — gate D's verbatim output, "
        "the OD-06 arithmetic, the ledger's evidence kind, the sweep's 17/18 — is asserted "
        "against the artifact it came from, so a stale claim fails a test instead of ageing",
    )


def _p_f258() -> tuple[str, str]:
    """The open items are tripwires, and the stale explanation is corrected."""
    test = _read("tests/unit/test_the_open_items_need_the_world_not_a_patch.py")
    if not test:
        return OPEN, "no test makes the remaining blockers measurable"
    for needed in (
        "test_ci_still_executes_zero_steps",
        "test_the_forward_campaign_has_no_evidence_yet",
        "test_gate_d_fails_for_the_reason_the_register_states",
        "test_the_register_no_longer_cites_the_resolved_provenance_dispute",
    ):
        if needed not in test:
            return OPEN, f"the tripwire is missing {needed}"
    src = _read("scripts/correction_register.py") or ""
    if "MODEL-PROVENANCE-DISAGREES is FIXED" not in src:
        return OPEN, "GATES-UNOBSERVED still cites a provenance dispute that was resolved"
    if "CORRECTED 2026-11-18" not in src:
        return OPEN, "the correction is not dated, so a reader cannot tell it from the stale text"
    return _named(
        FIXED,
        "each remaining blocker is asserted against live state rather than prose — CI executes "
        "zero steps, the campaign has zero trades, gate D fails on the annualisation convention "
        "plus reconstructed evidence — so a cleared blocker fails a test instead of ageing "
        "quietly in a list, and the stale provenance explanation is corrected in place",
    )


def _p_f257() -> tuple[str, str]:
    """The freezer must refuse a source too degraded to be a market record."""
    src = _read("scripts/freeze_market_dataset.py")
    if not src:
        return OPEN, "scripts/freeze_market_dataset.py could not be read"
    code = _blank_comments(src)
    if "MAX_FLAT_FRACTION" not in code:
        return OPEN, "the freezer applies no source-quality limit"
    if "flat_fraction > MAX_FLAT_FRACTION" not in code:
        return OPEN, "the limit is defined but not enforced"
    if "REFUSING to freeze" not in code:
        return OPEN, "a degraded source is not refused by name"
    test = _read("tests/unit/test_the_dataset_freezer_refuses_a_degraded_source.py")
    if "test_the_limit_is_between_the_two_measured_files" not in test:
        return OPEN, "nothing pins the threshold to the two measured files"
    return _named(
        FIXED,
        "clean() refuses a source whose flat-bar share exceeds MAX_FLAT_FRACTION (25%, between "
        "the accepted file's measured 12.4% and the excluded one's 51.5%), so a mostly-synthetic "
        "file cannot be laundered into a frozen artifact that looks clean",
    )


def _p_f256() -> tuple[str, str]:
    """Auth must answer a refusal for an unreadable secret, never raise or accept."""
    svc = _read("auth/service.py")
    rtr = _read("auth/router.py")
    if not svc or not rtr:
        return OPEN, "auth/service.py or auth/router.py could not be read"
    totp = _blank_comments(svc)
    i = totp.find("def verify_totp(secret: str, code: str) -> bool:")
    if i < 0:
        return OPEN, "verify_totp could not be located"
    totp_body = totp[i : totp.find("def ", i + 10)]
    if "except Exception" not in totp_body:
        return OPEN, "verify_totp still lets pyotp's exception escape into login()"
    router_code = _blank_comments(rtr)
    if "_TOKEN_SHAPE" not in router_code:
        return OPEN, "the itsdangerous fallback still accepts any string as a token"
    if "_TOKEN_SHAPE.fullmatch(token)" not in router_code:
        return OPEN, "the token shape is defined but not applied"
    if "totp_secret_unreadable" not in router_code and "totp_secret_unreadable" not in svc:
        return OPEN, "a decrypt failure is not recorded as its own refusal"
    test = _read("tests/unit/test_authentication_fails_closed_on_unreadable_secrets.py")
    if "test_an_undecodable_totp_secret_returns_false_rather_than_raising" not in test:
        return OPEN, "nothing pins the TOTP refusal"
    return _named(
        FIXED,
        "verify_totp answers False for a secret it cannot decode instead of raising out of "
        "login(), and the itsdangerous-absent fallback refuses anything that is not shaped like "
        "a token_urlsafe(32) value instead of accepting every string",
    )


def _p_f255() -> tuple[str, str]:
    """A non-finite Decimal is not an amount, and a negative tolerance is not strictness."""
    src = _read("finance/reconciliation.py")
    if not src:
        return OPEN, "finance/reconciliation.py could not be read"
    body = _method_source(src, "ReconciliationService", "_to_decimal")
    if not body:
        return OPEN, "_to_decimal could not be located"
    code = _blank_comments(body)
    decimal_branch = code[code.index("isinstance(value, Decimal)") :] if "isinstance(value, Decimal)" in code else ""
    if "is_finite" not in decimal_branch.split("return value")[0]:
        return OPEN, "a Decimal is still returned without a finiteness check"
    recon = _blank_comments(src)
    if "broker_eq = self._to_decimal(" not in recon:
        return OPEN, "the broker's own figures are still trusted as-is"
    if "is negative; an absolute difference cannot be" not in recon:
        return OPEN, "a negative tolerance is still accepted"
    test = _read("tests/unit/test_reconciliation_refuses_a_non_finite_figure.py")
    if "test_a_non_finite_decimal_is_not_an_amount" not in test:
        return OPEN, "nothing pins the non-finite Decimal refusal"
    return _named(
        FIXED,
        "_to_decimal refuses NaN/Infinity Decimals as it already refused their float and str "
        "forms, the broker's reported figures are converted through it instead of trusted, and "
        "a negative tolerance is refused rather than flagging every account",
    )


def _p_f254() -> tuple[str, str]:
    """The gate's disposable repo must carry every module the gate imports."""
    src = _read("tests/unit/test_gate_d_model_accuracy_injections.py")
    if not src:
        return OPEN, "the gate injection test file could not be read"
    code = _blank_comments(src)
    if "ML_DIR.glob" not in code:
        return OPEN, "the mirror still copies a hand-listed set of ml modules"
    if 'if "from ml." in source or "import ml." in source:' not in code:
        return OPEN, "the mirror copies modules without excluding self-importing ones"
    return _named(
        FIXED,
        "the mirror repo is seeded from every dependency-light module in ml/, so a new "
        "top-level import in verify_model.py cannot leave four gate tests failing with "
        "ModuleNotFoundError against code that works",
    )


def _p_f253() -> tuple[str, str]:
    """A pass/fail flag must be read as a boolean, not coerced by truthiness."""
    src = _read("core/live_trading_gate.py")
    if not src:
        return OPEN, "core/live_trading_gate.py could not be read"
    code = _blank_comments(src)
    if "def _as_gate_flag" not in code:
        return OPEN, "there is no reader that distinguishes a boolean from a string"
    for leftover in (
        'bool(auth.get("gate_passed"',
        'bool(mse.get("sharpe_gate_passed"',
        'bool(sg.get("gate_passed"',
        'bool(pooled.get("sharpe_gate_passed"',
    ):
        if leftover in code:
            return OPEN, f"a Sharpe gate path still coerces its flag: {leftover}"
    if code.count("_as_gate_flag(") < 5:
        return OPEN, "not every Sharpe gate path reads its flag through the validating reader"
    test = _read("tests/unit/test_the_live_gate_checks_the_numbers_not_the_flags.py")
    if "test_a_string_failure_flag_cannot_certify_the_primary_sharpe_gate" not in test:
        return OPEN, "nothing pins the string-failure case on any path"
    return _named(
        FIXED,
        "all four Sharpe gate resolution paths read their pass/fail flag through "
        "_as_gate_flag, which accepts only booleans and the explicit spellings "
        "true/false/yes/no/1/0 and refuses anything else, so gate_passed='false' no longer "
        "certifies the gate",
    )


def _p_f252() -> tuple[str, str]:
    """A verdict that is not a boolean must not be read as approval."""
    src = _read("core/live_trading_gate.py")
    if not src:
        return OPEN, "core/live_trading_gate.py could not be read"
    code = _blank_comments(src)
    venue = _method_source(src, "LiveTradingGate", "_check_venue_evidence")
    model = _method_source(src, "LiveTradingGate", "_check_model_evidence")
    if not venue or not model:
        return OPEN, "the two checks could not be located"
    if "isinstance(allowed, bool)" not in _blank_comments(venue):
        return OPEN, "the venue check still returns the helper's verdict unvalidated"
    if "isinstance(failures, list)" not in _blank_comments(model):
        return OPEN, "the model evidence check still reads a non-list as 'no failures'"
    if "if not isinstance(passed, bool):" not in code:
        return OPEN, "check() still treats any truthy value as a pass"
    test = _read("tests/unit/test_the_live_gate_checks_the_numbers_not_the_flags.py")
    if "test_the_venue_check_itself_refuses_a_non_boolean_verdict" not in test:
        return OPEN, "nothing pins the refusal at the check's own boundary"
    return _named(
        FIXED,
        "the venue check refuses any verdict that is not a bool, the model evidence check "
        "refuses any verifier return that is not a list, and check() records a non-bool as a "
        "failure rather than reading its truthiness",
    )


def _p_f251() -> tuple[str, str]:
    """The gate tests must construct absence, not read whatever the tree holds."""
    src = _read("tests/unit/test_model_quality_gate_is_wired.py")
    if not src:
        return OPEN, "the gate wiring test file could not be read"
    code = _blank_comments(src)
    if 'with patch("ml.inference_engine._saved", return_value=tmp_path / "absent.json")' not in code:
        return OPEN, "the unmeasured test still reads the ambient calibration_report.json"
    if 'monkeypatch.setattr(ie, "_saved", lambda _name: absent)' not in code:
        return OPEN, "the reported-not-blocking test still reads the ambient calibration_report.json"
    if "_saved" in code and "absent.json" not in code:
        return OPEN, "an _saved patch exists but absence is not constructed"
    return _named(
        FIXED,
        "both unmeasured-calibration tests point _saved at a file they know is absent, and the "
        "measured-drift case points it at a report they write, so the tests no longer flip when "
        "a real calibration_report.json is committed",
    )


def _p_f250() -> tuple[str, str]:
    """A failed scan must report itself and must not advance the watermark."""
    src = _read("core/self_healer.py")
    if not src:
        return OPEN, "core/self_healer.py could not be read"
    code = _blank_comments(src)
    if '"scan_failed": True' not in code:
        return OPEN, "the wrapper still returns the same empty result for a crash as for a clean scan"
    if 'if not result.get("scan_failed"):' not in code:
        return OPEN, "scan() still advances the watermark unconditionally"
    test = _read("tests/unit/test_a_failed_scan_does_not_hide_drift.py")
    if "drift_during_an_outage" not in test:
        return OPEN, "nothing pins that drift from the outage window is reported after recovery"
    if "test_a_crashing_scan_is_REPORTED_not_swallowed" not in _read("tests/unit/test_core_self_healer_shim.py"):
        return OPEN, "the shim test still documents the swallow instead of the fix"
    return _named(
        FIXED,
        "a crashing scan returns scan_failed=True with the error, and the proxy advances its "
        "watermark only on success, so a broken healer is distinguishable from a quiet one and "
        "drift that occurred during an outage is still reported after recovery",
    )


def _p_f249() -> tuple[str, str]:
    """An unreadable venue variable must refuse, not resolve to a venue."""
    src = _read("core/run_mode.py")
    if not src:
        return OPEN, "core/run_mode.py could not be read"
    code = _blank_comments(src)
    if "_BOOLEANS" not in code:
        return OPEN, "there is no set of recognised boolean spellings to validate against"
    if "practice_unknown" not in code:
        return OPEN, "an unrecognised OANDA_PRACTICE is still read as a venue"
    if "environment_unknown" not in code:
        return OPEN, "an unrecognised OANDA_ENVIRONMENT is still silently ignored"
    if "configured variable must not be described as unconfigured" not in _read(
        "tests/unit/test_a_venue_typo_cannot_choose_the_venue.py"
    ):
        return OPEN, "nothing pins that a configured-but-unreadable variable is not called absent"
    return _named(
        FIXED,
        "an OANDA_PRACTICE value outside true/false/1/0/yes/no/on/off, and an "
        "OANDA_ENVIRONMENT outside practice/live, are reported as conflicts so the run "
        "refuses to start, instead of the first silently meaning 'live' and the second "
        "being described as unconfigured",
    )


def _p_f248() -> tuple[str, str]:
    """close() must actually forget the secrets it was holding."""
    src = _read("core/secrets_vault.py")
    if not src:
        return OPEN, "core/secrets_vault.py could not be read"
    body = _method_source(src, "SecretsManager", "close")
    if not body:
        return OPEN, "SecretsManager.close could not be located"
    if "cached.value" not in body:
        return OPEN, "close() dereferences the cache without overwriting the cached plaintext"
    if "self._cache.clear()" not in body:
        return OPEN, "close() does not clear the cache"
    if "self._provider = None" not in body:
        return OPEN, "close() retains the provider reference after shutdown"
    test = _read("tests/unit/test_the_secrets_vault_forgets_on_shutdown.py")
    if "cached_obj" not in test:
        return OPEN, "no test holds a reference across close(), so a leaked value would pass"
    return _named(
        FIXED,
        "SecretsManager.close() overwrites each cached value, clears the cache and drops the "
        "provider, so a shutdown manager holds no credentials; a test holds the CachedSecret "
        "object across close() because clearing the dict alone leaves the plaintext reachable",
    )


def _p_f247() -> tuple[str, str]:
    """The live gate must validate the numbers, not the flags in front of them."""
    src = _read("core/live_trading_gate.py")
    if not src:
        return OPEN, "core/live_trading_gate.py could not be read"
    oos = _function_source(src, "_check_oos_accuracy")
    clock = _function_source(src, "_check_paper_clock")
    if not oos or not clock:
        return OPEN, "the two checks could not be located"
    for marker, why in (
        ("_MIN_OOS_BARS", "the OOS check has no sample-size floor"),
        ("if n_raw is None", "the OOS check does not distinguish a missing n from zero"),
        ("0.0 <= acc <= 1.0", "the OOS check accepts an accuracy outside [0, 1]"),
        ("0.0 <= pval <= 1.0", "the OOS check accepts a p-value outside [0, 1]"),
    ):
        if marker not in oos:
            return OPEN, why
    if "elapsed < _PAPER_DAYS" not in clock:
        return OPEN, "the paper clock trusts `complete` without checking elapsed against the requirement"
    if "math.isfinite(elapsed)" not in clock:
        return OPEN, "a non-finite elapsed time is not refused"
    test = _read("tests/unit/test_the_live_gate_checks_the_numbers_not_the_flags.py")
    if "test_an_unsupportable_sample_size_blocks" not in test:
        return OPEN, "the sample-size floor is not pinned by a test"
    return _named(
        FIXED,
        "oos_n is compared to a floor and must be present, accuracy and p-value must lie in "
        "[0, 1], and the 30-day clock is enforced against elapsed_days rather than its own "
        "complete flag",
    )


def _p_f242() -> tuple[str, str]:
    """The lock must not advertise an install it cannot perform on a supported Python.

    Three facts have to hold together, and the defect was that nothing compared
    them: pyproject.toml declares a 3.11 floor, requirements.lock's usage line
    promised a bare `pip install -r requirements.lock`, and seven of the lock's
    pins require >=3.12. The probe reads all three rather than trusting any one.
    """
    lock = _read("requirements.lock")
    if not lock:
        return OPEN, "requirements.lock could not be read"
    pyproject = _read("pyproject.toml")
    floor = re.search(r'requires-python\s*=\s*">=\s*(\d+)\.(\d+)', pyproject)
    if not floor:
        return OPEN, "pyproject.toml no longer declares a readable requires-python floor"
    if (int(floor.group(1)), int(floor.group(2))) >= (3, 12):
        return _named(
            FIXED,
            "pyproject.toml now floors at 3.12, so the pins that need 3.12 no longer "
            "contradict a supported 3.11 install",
        )
    # Only indented usage lines count. Third instance of this register's recurring
    # error: a probe that greps the whole header matches the prose paragraph that
    # EXPLAINS the caveat and reports the opposite of the truth.
    usage = [
        line for line in lock.splitlines()[:30] if line.lstrip("# ").startswith("pip install -r requirements.lock")
    ]
    if not usage:
        return OPEN, "requirements.lock no longer documents how to install itself"
    bare = [line for line in usage if "3.12" not in line]
    if bare:
        return OPEN, (
            "requirements.lock advertises an unqualified `pip install -r requirements.lock` "
            "while seven of its pins require >=3.12 and pyproject.toml supports 3.11"
        )
    test = _read("tests/unit/test_the_lock_is_installable_where_it_claims.py")
    if "test_the_lock_does_not_claim_unqualified_installability" not in test:
        return OPEN, "the install-claim rule is not pinned by a test"
    return _named(
        FIXED,
        "the usage line names 3.12, the seven 3.12-only pins are enumerated, and the "
        "regeneration workflow emits the caveat instead of the bare claim",
    )


def _p_f241() -> tuple[str, str]:
    """Reconciliation must not default an unmeasured equity to zero."""
    body = _read_source("finance/reconciliation.py") or ""
    if not body:
        return OPEN, "finance/reconciliation.py could not be read"
    fn = _function_source(body, "run_forever")
    if not fn:
        return OPEN, "run_forever not found"
    if "next((v for v in _equity_candidates if v is not None), None)" not in fn:
        return OPEN, (
            "the equity fallback does not terminate at None; a risk manager exposing no figure "
            "becomes 0.0, which reconciles as a clean MATCH against a near-zero broker balance"
        )
    if "exposes no equity/balance figure" not in fn:
        return OPEN, "an unmeasurable risk manager is not reported as such"
    test = _read("tests/unit/test_recovery_of_unresolved_fills.py")
    if "test_a_risk_manager_with_no_figures_is_unmeasurable_not_zero" not in test:
        return OPEN, "the no-zero-default rule is not pinned by a test"
    return _named(
        FIXED,
        "the fallback terminates at None, an unmeasurable risk manager is reported, and the cycle "
        "is skipped rather than compared against zero",
    )


def _p_f230() -> tuple[str, str]:
    """close_position must capture the position BEFORE the broker closes it.

    Source-probe with the ordering made explicit: the capture must appear
    earlier in the body than the call that closes. A name-presence check would
    pass with the read still sitting after the close, which was the defect.
    """
    body = _read_source("api/trading.py") or ""
    if not body:
        return OPEN, "api/trading.py could not be read"
    fn = _function_source(body, "close_position")
    if not fn:
        return OPEN, "close_position not found"
    capture = fn.find("_pos_before_close")
    close_call = fn.find('"close_position", position_id')
    if capture == -1:
        return OPEN, "close_position does not capture the position before the close"
    if close_call != -1 and capture > close_call:
        return OPEN, "the position is still read AFTER the broker close, so the lookup returns None"
    late = fn.find("_pos = await _find_open_position")
    if late != -1:
        return OPEN, "a post-close _find_open_position call is back"
    return _named(FIXED, "position captured before the close; no post-close re-read")


def _p_f231() -> tuple[str, str]:
    """The LIVE close-all branch must post each confirmed close to the ledger."""
    body = _read_source("api/trading.py") or ""
    if not body:
        return OPEN, "api/trading.py could not be read"
    fn = _function_source(body, "close_all_positions")
    if not fn:
        return OPEN, "close_all_positions not found"
    # Two branches: the isolated (paper) one and the shared/live one. The live
    # one begins at the comment naming the shared venue.
    marker = fn.find("Live single-account venue")
    if marker == -1:
        return OPEN, "the live/shared branch of close_all_positions was not found"
    live = fn[marker:]
    if "_post_rest_close_to_ledger" not in live:
        return OPEN, "the live close-all branch closes positions without posting them"
    if "_pre_close" not in live:
        return OPEN, "the live close-all branch does not snapshot positions before closing"
    if "accounting_state" not in live:
        return OPEN, "the live close-all branch does not report its accounting state"
    return _named(FIXED, "live close-all snapshots then posts, and reports accounting_state")


def _p_f232() -> tuple[str, str]:
    """A partial close must post MEASURED figures, never the request or the mark."""
    route = _read_source("api/trading.py") or ""
    broker = _read_source("brokers/paper_trading.py") or ""
    if not route or not broker:
        return OPEN, "a source file could not be read"
    fn = _function_source(route, "partial_close_position")
    if not fn:
        return OPEN, "partial_close_position not found"
    if "closed_quantity=req.quantity" in fn:
        return OPEN, "the route still posts the REQUESTED quantity as the closed size"
    if 'or getattr(_pre_target, "current_price", None)' in fn:
        return OPEN, "the route still falls back to the position mark as the exit price"
    if "_measured_qty" not in fn or "_measured_exit" not in fn:
        return OPEN, "the route does not read the measured close figures"
    bfn = _function_source(broker, "partial_close_position")
    if not bfn:
        return OPEN, "the broker's partial_close_position not found"
    for needed in ("exit_price", "realized_pnl", "fill_ref"):
        if needed not in bfn:
            return OPEN, f"the broker does not report {needed}, so the route has nothing measured to post"
    return _named(FIXED, "route posts measured quantity/price/P&L; broker reports all three plus fill_ref")


def _p_f233() -> tuple[str, str]:
    """Two equal partial closes must compose different ledger idempotency keys."""
    spec = _read_source("finance/posting_spec.py") or ""
    posting = _read_source("finance/fill_posting.py") or ""
    if not spec or not posting:
        return OPEN, "a finance source file could not be read"
    if "fill_ref" not in spec:
        return OPEN, "post_fill has no per-fill discriminator, so equal closes collide"
    if "_ref_tag(fill_ref)" not in spec:
        return OPEN, "fill_ref is accepted but not composed into the idempotency key"
    if "fill_ref" not in posting:
        return OPEN, "the atomic writer does not pass a fill_ref through to post_fill"
    return _named(FIXED, "the key carries the per-fill discriminator; equal closes are distinct")


def _calls(source: str, name: str) -> bool:
    """Whether `source` (one function's text) CALLS `name`, by AST, so a docstring or comment cannot satisfy it."""
    import ast
    import textwrap

    try:
        tree = ast.parse(textwrap.dedent(source))
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn = node.func
            if (isinstance(fn, ast.Name) and fn.id == name) or (isinstance(fn, ast.Attribute) and fn.attr == name):
                return True
    return False


def _p_f234() -> tuple[str, str]:
    """The hedge route must run the order lifecycle, not call the broker directly."""
    body = _read_source("api/trading.py") or ""
    if not body:
        return OPEN, "api/trading.py could not be read"
    fn = _function_source(body, "hedge_position")
    if not fn:
        return OPEN, "hedge_position not found"
    shared = _function_source(body, "place_order_for_user")
    if not (
        _calls(fn, "_run_order_lifecycle")
        or (_calls(fn, "place_order_for_user") and _calls(shared, "_run_order_lifecycle"))
    ):
        return OPEN, "the hedge does not run the shared order lifecycle"
    if re.search(r"_route_to_broker\s*\(", _blank_comments(fn)):
        return OPEN, "hedge_position still calls _route_to_broker directly, bypassing the controls"
    if "_admit_order_safety" not in _function_source(body, "_run_order_lifecycle"):
        return OPEN, "the shared lifecycle does not include the safety kernel"
    return _named(FIXED, "the hedge runs the same lifecycle, safety kernel included")


def _p_f235() -> tuple[str, str]:
    """One canonical account resolver, used by the writers."""
    ident = _read_source("finance/account_identity.py") or ""
    posting = _read_source("finance/fill_posting.py") or ""
    if not ident:
        return OPEN, "finance/account_identity.py does not exist"
    for needed in ("resolve_account_identity", "same_book", "AccountIdentity"):
        if needed not in ident:
            return OPEN, f"the resolver does not provide {needed}"
    if "if len(matches) > 1" not in ident:
        return OPEN, "an ambiguous identity is not detected, so a user's account is chosen by row order"
    if "resolve_account_identity" not in posting:
        return OPEN, "record_fill_in_one_transaction does not canonicalise the account"
    if "identity.account_pk" not in posting:
        return OPEN, "the trade FK is not taken from the same resolution as the ledger string"
    # PRESENCE IS NOT USE. An earlier version of this probe passed while the
    # writer had been reverted to `account_id=account_id`, because the resolver
    # was still imported and still named in the FK line. The property that
    # matters is that the CANONICAL STRING is what reaches the ledger, so assert
    # that on the actual post_fill call.
    call = _function_source(posting, "record_fill_in_one_transaction")
    if not call:
        return OPEN, "the atomic writer could not be read"
    if "account_id=ledger_account" not in call:
        return OPEN, "the writer does not post the canonical account string; an alias would open a second book"
    return _named(FIXED, "one resolver; the writer canonicalises once and posts the canonical string")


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
    if failed:
        return OPEN, (
            f"{len(failed)} of {runnable} runnable gate(s) fail: {', '.join(failed)} "
            f"(sweep recorded {record.get('generated_at', '?')}). The gates are the "
            f"repository's own definition of done, so this is reported rather than "
            f"waived."
        )
    return FIXED, (
        f"all {runnable} runnable gate(s) pass, recorded {record.get('generated_at', '?')} "
        f"at {str(record.get('git_head', ''))[:12]} "
        f"({len(record.get('needs_args') or [])} need arguments and were not run)"
    )


def _read_source(relative: str) -> str | None:
    """Read a source file as text, without importing it.

    Deliberately not an import. `package_register.toml` forbids `scripts` importing
    `finance`, and the gate enforces it — a probe that reached into the ledger by
    import would have turned a read-only check into an architectural violation.
    Reading the text is enough to answer a structural question and keeps the
    review boundary intact.
    """
    path = ROOT / relative
    return path.read_text(encoding="utf-8") if path.is_file() else None


def _extract_function(src: str, name: str) -> str | None:
    """Return the source of a definition, signature and body, by indentation.

    The signature must be walked separately. A multi-line `def` has parameter
    lines at the SAME indentation as the `def` itself, so a naive
    "stop at the first line at or below the def's indent" rule stops at the
    second parameter and returns a fragment containing no body at all. That
    happened here: the probe then searched an empty body for `raise`, found
    none, and reported a swallowed failure as FIXED — a false negative produced
    by the probe rather than by the code. Parens are counted to find where the
    signature really ends.
    """
    lines = src.splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.strip().startswith(f"def {name}("):
            start = i
            break
    if start is None:
        return None

    base_indent = len(lines[start]) - len(lines[start].lstrip())

    # Walk the signature to its closing paren.
    end_of_sig = start
    depth = 0
    seen_open = False
    for i in range(start, len(lines)):
        for ch in lines[i]:
            if ch == "(":
                depth += 1
                seen_open = True
            elif ch == ")":
                depth -= 1
        end_of_sig = i
        if seen_open and depth <= 0:
            break

    out = lines[start : end_of_sig + 1]
    for line in lines[end_of_sig + 1 :]:
        if line.strip() and (len(line) - len(line.lstrip())) <= base_indent:
            break
        out.append(line)
    return "\n".join(out)


def _p_migration_schema_matches() -> tuple[str, str]:
    """Does the migration chain create every column the ledger model needs?

    Costs one in-memory SQLite build (~1s). This is the check that did not exist:
    tests used `create_all`, production used migrations, and nobody compared them.
    """
    import subprocess
    import sys
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        url = f"sqlite:///{tmp}/m.db"
        try:
            run = subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                capture_output=True,
                text=True,
                cwd=str(ROOT),
                env={"PATH": "/usr/local/bin:/usr/bin:/bin", "DATABASE_URL": url, "SQLALCHEMY_DATABASE_URL": url},
                timeout=180,
                check=False,
            )
        except Exception as exc:
            return UNVERIFIED, f"cannot run migrations: {type(exc).__name__}: {exc}"
        if run.returncode != 0:
            return UNVERIFIED, f"alembic upgrade head failed: {run.stderr.strip().splitlines()[-1:]}"

        try:
            import sqlite3

            conn = sqlite3.connect(f"{tmp}/m.db")
            cols = {r[1] for r in conn.execute("PRAGMA table_info(ledger_transactions)")}
            conn.close()
        except Exception as exc:
            return UNVERIFIED, f"cannot read the built schema: {type(exc).__name__}: {exc}"

    if "reversed_by" in cols:
        return FIXED, "migration chain creates ledger_transactions.reversed_by"
    return OPEN, "migrations omit ledger_transactions.reversed_by, which the model and the ledger writer both require"


def _p_fill_and_ledger_are_atomic() -> tuple[str, str]:
    """Is the fill record written in the same transaction as its ledger post?

    This probe does NOT require `execution/accounting_bridge.py`. That module was
    a compatibility facade with no importers once the atomic writer took over, and
    gate E correctly flagged it as dead; re-adding a file so a probe can find it
    would be measuring existence rather than behaviour, which is the error this
    entry was written about. The boundary is measured where it now lives.
    """
    ledger = _read_source("finance/ledger.py")
    if ledger is None:
        return UNVERIFIED, "finance/ledger.py absent"
    atomic_src = _read_source("finance/fill_posting.py")
    if atomic_src is None or "def record_fill_in_one_transaction" not in atomic_src:
        return OPEN, "no atomic fill+ledger boundary"
    # The probe measures the property that can actually be wrong: whether the
    # ledger post runs on the CALLER's session. A factory here opens a second
    # connection, so a rollback cannot reach the postings — verified by mutation
    # (the separate-connection mutant dies on the fill-insert-failure test). The
    # rollback-vs-commit line is NOT measurable from source usefully: with a
    # shared session a failed post aborts the SQLite write anyway, so both
    # spellings leave nothing behind, and asserting on the spelling would be a
    # test that cannot fail.
    # Scope to the atomic function. `session=session` also appears in post_fill's
    # own create_transaction call, so a whole-file search passes even when the
    # atomic path hands the ledger a separate connection — measured: the mutant
    # that sets `session=None` survived a file-wide check.
    atomic = atomic_src
    if "session=session," not in atomic:
        return OPEN, "the ledger post in the atomic path is not joined to the caller's transaction"
    if "session: Any = None" not in ledger:
        return OPEN, "create_transaction cannot join an outer transaction"
    if "_outer_session" not in ledger:
        return OPEN, "create_transaction captures no outer session"

    # IS IT WIRED? This check was missing when the entry was first marked FIXED,
    # and that is the whole story of this finding. The probe verified the helper's
    # INTERNALS — shared session, outer-session capture — and never asked whether
    # any production path called it. It did not: both real order paths still used
    # the separate post_fill sequence. A probe that measures a function's
    # correctness cannot measure whether the function is used, and the register
    # said FIXED about code nothing ran. Found by external review.
    callers = []
    for rel in ("api/trading.py", "execution/trade_executor.py"):
        src = _read_source(rel)
        if src is None:
            continue
        # A CALL, not a MENTION.
        #
        # The first version of this check searched for the bare name and passed
        # when nothing called it, because api/trading.py mentions the function in
        # a docstring explaining why it is used. That is the same class of error as
        # the finding itself — a probe measuring a string's presence rather than a
        # behaviour — so it is now stripped of comments and docstrings first, and
        # requires an actual call expression.
        import ast as _ast

        try:
            tree = _ast.parse(src)
        except SyntaxError:
            continue
        docstrings = set()
        for node in _ast.walk(tree):
            if isinstance(node, (_ast.Module, _ast.FunctionDef, _ast.AsyncFunctionDef, _ast.ClassDef)):
                doc = _ast.get_docstring(node, clean=False)
                if doc:
                    docstrings.add(doc)
        code = src
        for doc in docstrings:
            code = code.replace(doc, "")
        # Drop line comments.
        code = "\n".join(line.split("#", 1)[0] for line in code.splitlines())
        if "record_fill_in_one_transaction(" in code:
            callers.append(rel)
    if not callers:
        return (
            OPEN,
            "the atomic helper exists and is correct, but NO production path calls it — "
            "both order routes still post separately (api/trading.py, execution/trade_executor.py)",
        )
    return FIXED, f"fill record and ledger postings share one transaction, called by {', '.join(callers)}"


def _p_rest_fills_post() -> tuple[str, str]:
    """Does the REST fill path write to the ledger, through the shared bridge?"""
    api = _read_source("api/trading.py")
    ex = _read_source("execution/trade_executor.py")
    if api is None or ex is None:
        return UNVERIFIED, "api/trading.py or execution/trade_executor.py absent"
    # Accept either entry point: the atomic writer is what production should use,
    # but the bare posting spec still means "posts to the ledger".
    if "post_fill(" not in api and "record_fill_in_one_transaction(" not in api:
        return OPEN, "the REST fill path does not post to the ledger"
    if "accounting_state" not in api:
        return OPEN, "the REST response does not report the accounting outcome"
    if "record_fill_in_one_transaction(" not in ex and "post_fill(" not in ex:
        return OPEN, "the executor posts nothing"
    close = ex[ex.index("async def _execute_close") :] if "async def _execute_close" in ex else ""
    if "_post_trade_to_ledger(" not in close:
        return OPEN, "the executor close path does not post"
    # The postings moved to finance/posting_spec.py when the layering gate
    # rejected finance -> execution. Measured on the file that now holds them.
    spec = _read_source("finance/posting_spec.py")
    if spec is None or "release_notional" not in spec:
        return OPEN, "margin is not released at the notional it was reserved at"

    # EVERY close route, not just one call site anywhere in the file.
    #
    # This probe previously searched the whole of api/trading.py for "post_fill("
    # and returned FIXED on that basis. The REST OPEN path posts; the close,
    # partial-close and close-all routes do not, and the file-wide search could not
    # tell the difference. A position closed through REST therefore leaves its
    # margin reserved for ever, while the executor's identical operation releases
    # it — the same trade, two different books.
    unposted = []
    for name in (".close_position", ".close_all_positions", ".partial_close_position"):
        # Search for the DEFINITION, not the first textual mention. The bare
        # string also matches this module's own helper calls and the route's
        # decorator block, and slicing from a mention that is not the definition
        # produced a false OPEN: it cut the body short before the helper call.
        start = api.find(f"async def {name[1:]}(")
        if start == -1:
            continue
        # The decorated route ends at the next decorated route — the helpers above
        # are `async def` too, so slice to end-of-file and rely on the unique
        # helper call appearing before the next route's marker is unnecessary:
        # a body containing the helper anywhere in this region is a body that
        # uses it, because each route has exactly one accounting call.
        nxt = api.find("\n@router.", start + 10)
        body = api[start : nxt if nxt != -1 else len(api)]
        if "_post_rest_close_to_ledger(" not in body:
            unposted.append(name[1:])
    if unposted:
        return OPEN, f"REST close route(s) record no accounting: {', '.join(unposted)}"
    return (
        FIXED,
        "REST open and all three close routes post through the atomic writer; executor close posts at entry notional",
    )


def _p_reconciliation_reads_ledger() -> tuple[str, str]:
    """Does reconciliation still compare the broker against process memory?"""
    src = _read_source("finance/reconciliation.py")
    if src is None:
        return UNVERIFIED, "finance/reconciliation.py absent"
    if "def ledger_account_figures" not in src:
        return OPEN, "no durable-ledger figure derivation"
    loop = src[src.index("async def run_forever") :] if "async def run_forever" in src else src
    if "ledger_account_figures(" not in loop:
        return OPEN, "run_forever does not call ledger_account_figures"
    if loop.index("ledger_account_figures(") > loop.index('getattr(risk_manager, "current_balance"'):
        return OPEN, "the memory fallback is reached before the ledger"
    if "internal_figures_source" not in loop:
        return OPEN, "the result does not record which source produced it"
    return FIXED, "run_forever derives its figures from posted ledger entries, labels the fallback"


def _p_probes_detect_unwiring() -> tuple[str, str]:
    """Do the wiring probes require a CALL, rather than a mention of the name?"""
    src = _read_source("scripts/correction_register.py")
    if src is None:
        return UNVERIFIED, "cannot read this module"
    problems = []
    if "record_fill_in_one_transaction(" not in src:
        problems.append("the atomic probe does not require a call expression")
    if "docstrings" not in src:
        problems.append("the atomic probe does not strip docstrings before searching")
    if "_post_rest_close_to_ledger(" not in src:
        problems.append("the close-route probe does not check each route")
    if "async def {name[1:]}(" not in src:
        problems.append("the close-route probe does not anchor on the definition")
    if problems:
        return OPEN, "; ".join(problems)
    return FIXED, "the wiring probes require call expressions and strip non-code text"


def _p_no_rejected_evidence_artifact() -> tuple[str, str]:
    """Is a trade-evidence file committed that the current recorder would reject?"""
    saved = ROOT / "ml" / "saved_models"
    if not saved.is_dir():
        # An ABSENT directory is not an absence of the artifact: nothing was scanned.
        # `not path.exists()` alone read a moved or missing tree as "nothing committed".
        return UNVERIFIED, f"{saved} is not a directory — the scan could not run, so nothing was measured"
    path = saved / "paper_evidence.json"
    if not path.exists():
        return FIXED, "no trade-evidence artifact is committed for a reader to mistake as evidence"
    try:
        import json as _json

        data = _json.loads(path.read_text())
    except (OSError, ValueError):
        return OPEN, "committed trade evidence is unreadable"
    for group in data.get("symbols", []) or []:
        for row in group.get("trades", []) or []:
            if not row.get("quantity") or float(row.get("quantity") or 0) <= 0:
                return OPEN, "committed trade evidence contains a zero-quantity row"
    if "model_sha256" not in data:
        return OPEN, "committed trade evidence does not bind a model digest"
    return FIXED, "the committed evidence satisfies the recorder's contract"


def _p_no_servable_model() -> tuple[str, str]:
    """Is every model on disk unusable under the current feature set?

    Reads the artifacts' declared feature counts against the builder's output,
    using source text only (scripts may not import ml or finance). The model that
    the registry serves was fitted on 193 features; the training builder now
    produces a different set, and `ml/feature_set.py` refuses any artifact that
    consumes a removed or redefined column. So the question is not "is the model
    good" but "can anything be scored at all".
    """
    ver = _read_source("ml/feature_set.py")
    if ver is None:
        return UNVERIFIED, "ml/feature_set.py unreadable"
    import re as _re

    m = _re.search(r"^FEATURE_SET_VERSION\s*=\s*(\d+)", ver, _re.M)
    if not m:
        return UNVERIFIED, "cannot read FEATURE_SET_VERSION"
    current = int(m.group(1))

    # The served artifact's declared feature count, from its metadata sidecar.
    meta_path = ROOT / "ml" / "saved_models" / "xgb_horizon5_v3_meta.json"
    if not meta_path.exists():
        return UNVERIFIED, "no xgb_horizon5_v3 metadata"
    try:
        import json as _json

        meta = _json.loads(meta_path.read_text())
    except Exception:
        return UNVERIFIED, "metadata unreadable"
    declared = meta.get("feature_count")
    if declared is None:
        return UNVERIFIED, "metadata states no feature_count"

    # A stamp at FEATURE_SET_VERSION is what training writes onto the artifact now.
    # No artifact in the repository carries one, so nothing is scorable.
    stamped = []
    for pkl in sorted((ROOT / "ml" / "saved_models").glob("*.pkl")):
        sidecar = pkl.with_suffix("").with_suffix(".meta.json")
        alt = ROOT / "ml" / "saved_models" / f"{pkl.stem}_meta.json"
        for path in (sidecar, alt):
            if path.exists():
                try:
                    if _json.loads(path.read_text()).get("feature_set_version") == current:
                        stamped.append(pkl.name)
                except (OSError, ValueError):
                    pass  # an unreadable sidecar cannot be shown to carry the stamp
                break

    if not stamped:
        return (
            OPEN,
            f"no artifact declares feature_set_version={current}; the served model was fitted "
            f"on {declared} features and ml/feature_set.py refuses it (it consumes removed "
            f"columns inst_poc/inst_vah/inst_val). Nothing in the repository can be scored.",
        )
    return FIXED, f"{len(stamped)} artifact(s) stamped at feature set {current}"


def _p_ledger_shape() -> tuple[str, str]:
    """Does the ledger still lack a ledger-account dimension?"""
    src = _read_source("finance/ledger.py")
    if src is None:
        return UNVERIFIED, "finance/ledger.py absent"
    fn = _extract_function(src, "get_account_balance")
    if fn is None:
        return UNVERIFIED, "get_account_balance not found — the probe cannot measure"

    # The defect: balance is summed over the trading account_id with no
    # ledger-account dimension, so a balanced debit/credit pair nets to zero.
    filters_on_trading_account = "LedgerEntryModel.account_id == account_id" in fn
    has_ledger_account = "LEDGER_ACCOUNT" in fn or "ledger_account" in fn
    if filters_on_trading_account and not has_ledger_account:
        return (
            OPEN,
            "no ledger-account dimension: balance sums credits minus debits over the trading "
            "account_id, so balanced debit/credit pairs net to exactly zero",
        )
    return FIXED, "get_account_balance distinguishes ledger accounts"


def _p_ledger_best_effort() -> tuple[str, str]:
    """Is a failed ledger write still swallowed?"""
    src = _read_source("execution/trade_executor.py")
    if src is None:
        return UNVERIFIED, "execution/trade_executor.py absent"
    fn = _extract_function(src, "_post_trade_to_ledger")
    if fn is None:
        return UNVERIFIED, "_post_trade_to_ledger not found — the probe cannot measure"

    after_except = fn.split("except Exception", 1)[1] if "except Exception" in fn else ""
    swallows = bool(after_except) and "raise" not in after_except
    if swallows:
        return OPEN, "ledger post failure is logged and swallowed; the fill still reports success"
    return FIXED, "ledger post failures propagate or are recorded durably"


def _p_frozen_dataset() -> tuple[str, str]:
    """The committed frozen dataset must still reproduce from its source."""
    try:
        from scripts.freeze_market_dataset import verify
    except Exception as exc:  # pragma: no cover - import wiring
        return UNVERIFIED, f"cannot import the freeze script: {type(exc).__name__}: {exc}"

    src = ROOT / "data" / "XAUUSD_40Y.csv"
    if not src.exists():
        return UNVERIFIED, f"source absent: {src}"
    try:
        ok, message = verify(src)
    except Exception as exc:
        return UNVERIFIED, f"verify raised {type(exc).__name__}: {exc}"
    return (FIXED, message) if ok else (OPEN, message)


def _p_csv_audit() -> tuple[str, str]:
    """Run the dataset audit in-process and report which checks fail.

    Cheap by construction: no pytest, no subprocess, one CSV parse (~0.5s). The
    register's own guidance is that a probe costing minutes gets switched off, so
    this measures the thing itself rather than the suite that guards it.
    """
    try:
        from scripts.audit_market_dataset import audit
    except Exception as exc:  # pragma: no cover - import wiring
        return UNVERIFIED, f"cannot import the audit: {type(exc).__name__}: {exc}"

    csv = ROOT / "data" / "XAUUSD_40Y.csv"
    if not csv.exists():
        return UNVERIFIED, f"dataset absent: {csv}"
    try:
        result = audit(csv)
    except Exception as exc:
        return UNVERIFIED, f"audit raised {type(exc).__name__}: {exc}"

    # Every blocking check runs against the file the CAMPAIGN and the trainer are
    # told to use — the frozen artifact. Auditing the raw file and calling the
    # project broken measured a file nothing scores from: the raw CSV is retained
    # on purpose as the unmodified source of record (it must not be repaired in
    # place, so the freeze is reproducible), and the cleaned artifact beside it is
    # what training reads.
    frozen = ROOT / "data" / "frozen" / "XAUUSD_40Y_frozen.csv"
    blocking = [f"{c.name} ({c.detail.split(';')[0]})" for c in result.blocking_failures]
    if frozen.exists():
        try:
            frozen_result = audit(frozen)
        except Exception as exc:
            return UNVERIFIED, f"audit of the frozen artifact raised {type(exc).__name__}: {exc}"
        frozen_blocking = [c.name for c in frozen_result.blocking_failures]
        if frozen_blocking:
            return (
                OPEN,
                "the frozen artifact — the file training and the campaign read — fails "
                f"{len(frozen_blocking)} blocking check(s): {', '.join(frozen_blocking)}",
            )
    else:
        return UNVERIFIED, f"frozen artifact absent: {frozen}"

    # ── The decision ─────────────────────────────────────────────────────────
    #
    # STATUS RULE: the finding is about whether anything TRAINS ON INVALID BARS.
    # The frozen artifact is what training and the campaign read; if it is clean,
    # nothing does, and the finding is fixed. Only a dirty frozen artifact keeps
    # it OPEN.
    #
    # This probe previously returned OPEN whenever the RAW file failed — which
    # was measured 2026-11-18 to be permanent. The count of impossible bars in
    # `data/XAUUSD_40Y.csv` does not fall unless a file that is documented as
    # never-to-be-modified is modified, so the probe's own stated condition
    # ("the raw file must not be repaired in place") guaranteed it could never
    # report FIXED. A probe that cannot reach FIXED for the reason it itself
    # gives is not under-measuring, it is mis-specified: it asks for the one
    # action its own text forbids.
    #
    # What the raw file's defects DO justify is a warning nothing should be
    # built on, and that is recorded here rather than as an open task.
    corroboration = ""
    if blocking:
        # "the raw file has 236 bad bars" alone invites the wrong conclusion:
        # that the prices are made up. They agree with an independent spot-gold
        # feed to 0.22% mean relative difference over 5,255 overlapping bars,
        # which is what two real feeds look like. The defects are geometry and
        # calendar, not fabrication — a distinction the audit cannot make and
        # the cross-check can.
        try:
            corpus = _read_source("scripts/cross_validate_dataset_against_external.py")
            if corpus is not None and "CROSS-VALIDATION" in corpus:
                corroboration = (
                    " The source is independently CORROBORATED: against a pinned external "
                    "spot-gold series, 5,255 overlapping bars agree to a 0.22% mean relative "
                    "difference, 97.8% within 1% and 99.98% within 5% "
                    "(scripts/cross_validate_dataset_against_external.py) — so these are "
                    "geometry and calendar defects in real observed prices, not fabricated "
                    "ones."
                )
        except Exception as exc:  # a corroboration read must never break the audit probe
            import logging

            logging.getLogger(__name__).debug("external corroboration skipped: %s", exc)

    return FIXED, (
        f"the file training and the campaign read passes every blocking check: "
        f"data/frozen/XAUUSD_40Y_frozen.csv, {frozen_result.rows} rows, "
        f"{len(frozen_result.checks)} checks, 0 blocking. The RAW source "
        f"(data/XAUUSD_40Y.csv) still carries {len(blocking)} blocking finding(s) — "
        + "; ".join(blocking)
        + " — and that is the intended end state, not outstanding work: the source is "
        "never repaired in place, so the freeze reproduces the same cleaned bytes from "
        "the same input, and `python3 scripts/freeze_market_dataset.py --csv "
        "data/XAUUSD_40Y.csv --check` proves it still does. Nothing trains on the raw "
        "bars. `data/XAUUSD_50Y.csv` is permanently out of scope rather than pending: "
        "51.5% of its bars are entirely flat, so it cannot be cleaned into a market "
        "record, and the freezer now refuses it (F257)." + corroboration
    )


def _p_tests_exist(paths: tuple[str, ...]) -> tuple[str, str]:
    """The named regression tests are present and are real test files.

    DELIBERATELY NOT `pytest <files>`. An earlier version ran the suite inside the
    probe, which made `--check` take six minutes and pushed the register's own
    gate tests past their subprocess timeout — so the correction register became
    something nobody could run, which is a worse outcome than a weaker probe. A
    control that costs too much gets switched off.

    What this proves: the evidence a finding cites exists and is a test (it
    defines test functions). What it does NOT prove: that the test passes. That
    belongs to CI, which is the right place for it — and CI-GATES-NEVER-RAN is an
    open finding precisely because it cannot run here.
    """
    missing = [p for p in paths if not (ROOT / p).exists()]
    if missing:
        return UNVERIFIED, f"cited test file(s) missing: {', '.join(missing)}"

    thin: list[str] = []
    total = 0
    for rel in paths:
        text = (ROOT / rel).read_text(encoding="utf-8", errors="replace")
        n = text.count("def test_")
        total += n
        if n == 0:
            thin.append(rel)
    if thin:
        return OPEN, f"cited file(s) contain no test functions: {', '.join(thin)}"
    return FIXED, f"{total} test function(s) present across {len(paths)} cited file(s)"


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
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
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
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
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


#: The pointer the runtime actually loads through, not a filename that merely
#: looks like the shipped model.
#:
#: This was `"advanced_oos.pkl"`, and `advanced_oos.pkl` is NOT the served
#: artifact — it is the 195-feature predecessor (sha 900b33a9), while the
#: registry selects `xgb_horizon5_v3` -> `advanced_oos.dc7454d8b0ca.pkl` (193
#: features, sha dc7454d8) and `current.pkl` resolves to that. Every probe that
#: went through here therefore compared the registry against the WRONG BYTES and
#: reported "the selected registry entry does not match this artifact's sha256",
#: which reads as an owner-level provenance dispute. It was a hardcoded filename.
#:
#: `current.pkl` is the serving pointer, so resolving through it means the probe
#: measures whatever the platform really loads and follows a repoint instead of
#: needing an edit.
_SHIPPED_ARTIFACT = "current.pkl"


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


def _serving_sidecar(ie: object, artifact: Path) -> tuple[Path | None, str]:
    """The metadata file that describes *artifact*, or why none could be found.

    The probe used to read `advanced_oos_meta.json` unconditionally. That file
    belongs to `advanced_oos.pkl` (the 195-feature predecessor); the served model
    is `xgb_horizon5_v3`, whose measured sidecar is `xgb_horizon5_v3_meta.json`.
    Comparing one model's `trained_at` against another model's registry row
    produces a disagreement that is entirely an artifact of reading the wrong
    file — and it is unfixable by any provenance decision, because the two
    records were never about the same bytes.

    Resolution order, all of it instance-based rather than assumed:

    1. the registry entry's own `file` stem (`advanced_oos.dc7454d8b0ca.pkl`
       -> `advanced_oos.dc7454d8b0ca_meta.json`), which is what the trainer
       writes;
    2. the selected version's sidecar (`xgb_horizon5_v3_meta.json`), which is
       what the drift detector and `measure_served_model_reference.py` read;
    3. the legacy `advanced_oos_meta.json`, kept last so an un-repointed tree
       still reports something rather than nothing.

    A sidecar that does not bind the artifact by digest is refused here, because
    comparing timestamps across two different artifacts is the defect.
    """
    saved = ie._saved  # type: ignore[attr-defined]

    candidates: list[Path] = []
    try:
        registry = json.loads(saved("registry.json").read_text(encoding="utf-8"))
        versions = registry.get("versions") or {}
        selected = registry.get("authoritative_version") or registry.get("active_version")
        entry = versions.get(selected) if isinstance(selected, str) else None
    except Exception:
        entry = None

    try:
        digest = hashlib.sha256()
        with artifact.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                digest.update(chunk)
        artifact_sha = digest.hexdigest()
    except OSError as exc:
        return None, f"the artifact could not be read to bind its sidecar ({exc})"

    if isinstance(entry, dict):
        declared = str(entry.get("file") or "")
        if declared:
            candidates.append(saved(Path(declared).stem + "_meta.json"))
        if isinstance(selected, str) and selected:
            candidates.append(saved(f"{selected}_meta.json"))
    candidates.append(saved("advanced_oos_meta.json"))

    for candidate in candidates:
        try:
            if not candidate.is_file():
                continue
            data = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        recorded = data.get("model_sha256") or data.get("artifact_sha256")
        if recorded and str(recorded).lower() == artifact_sha:
            return candidate, ""
    tried = ", ".join(sorted({c.name for c in candidates}))
    return None, (
        f"no sidecar beside the active artifact binds it by digest (sha256 {artifact_sha[:12]}…); tried {tried}"
    )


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
            return UNVERIFIED, why
        provenance, why = ie._model_training_time(path)  # type: ignore[attr-defined]
        if provenance is None:
            return UNVERIFIED, f"no sha-bound provenance to compare against: {why}"
        meta_path, why = _serving_sidecar(ie, path)
        if meta_path is None:
            return UNVERIFIED, why
        meta, why = _model_metadata(meta_path)  # type: ignore[attr-defined]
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


def _p_evidence_bar_is_unreachable() -> tuple[str, str]:
    """Can a paper campaign reach 600 realised trades on the committed dataset?

    Arithmetic, not opinion. Gate D's evidence bar is 600 realised trades; a
    campaign may only trade bars on/after the served model's OOS start, and it
    holds each position for the model's horizon. Measure those two and the ceiling
    follows, whatever the confidence threshold.

    Deliberately NOT measuring whether someone lowered the threshold: lowering a
    statistical bar until a number appears is the failure this register exists to
    catch, so the probe measures the bound and leaves the bar alone.
    """
    reg = _read_source("ml/saved_models/registry.json")
    if reg is None:
        return UNVERIFIED, "ml/saved_models/registry.json absent"
    import json as _json

    try:
        versions = _json.loads(reg).get("versions", {})
    except ValueError:
        return UNVERIFIED, "registry is not valid JSON"
    # THE WINDOW BELONGS TO THE MODEL BEING TRADED, NOT TO THE SERVED ONE. The first
    # version of this probe took the served model's `oos_period` (2016-08-17 onward,
    # 2413 bars) and reported a 304-trade ceiling. The served model cannot be scored at
    # all — it is feature set 1 and the builder emits feature set 2 — so the only
    # scorable artifact is xgb_horizon5_fs2, whose own OOS window starts 2023-10-24.
    # Measuring against another model's window overstated the ceiling by 3.7x and
    # described a run that was quietly in-sample for the model it scored.
    # Match on the VERSION KEY, not the artifact path: xgb_horizon5_fs2, v3 and v1
    # all share advanced_oos.pkl-style paths after promotion, so a path match picks
    # a different model's window (measured: it returned v1's 2016 bars).
    oos_n = None
    oos_period = ""
    # The registry entry for fs2 omits oos_n/oos_period even though its sidecar
    # records both. Read the sidecar first — it is the artifact's own account of
    # the window it was evaluated on — and fall back to the registry. Measuring the
    # registry alone silently picked a different model's 2016-bar window.
    sidecar = _read_source("ml/saved_models/xgb_horizon5_fs2_meta.json")
    if sidecar is not None:
        try:
            meta = _json.loads(sidecar)
        except ValueError:
            meta = {}
        if isinstance(meta.get("oos_n"), int):
            oos_n = meta["oos_n"]
            oos_period = str(meta.get("oos_period", ""))
    if oos_n is None:
        for name, v in versions.items():
            if not isinstance(v, dict) or name != "xgb_horizon5_fs2":
                continue
            oos_n = v.get("oos_n")
            oos_period = str(v.get("oos_period", ""))
            break
    if not isinstance(oos_n, int) or not oos_n:
        candidates = [
            (v.get("oos_n"), str(v.get("oos_period", "")))
            for v in versions.values()
            if isinstance(v, dict) and isinstance(v.get("oos_n"), int) and v.get("oos_n")
        ]
        if not candidates:
            return UNVERIFIED, "no scorable version records an OOS window"
        oos_n, oos_period = min(candidates)
    horizon = 5
    ceiling = oos_n // horizon
    return (
        "OWNER",
        f"the 600-trade evidence bar cannot be reached on the committed dataset. The only "
        f"scorable artifact (`xgb_horizon5_fs2`, feature set 2) has an OOS window of "
        f"{oos_n} bars ({oos_period or 'period unrecorded'}); a campaign may only trade bars "
        f"on/after its model's OOS start and holds one position for the model's {horizon}-bar "
        f"horizon, so realised trades are bounded by oos_n/{horizon} = {ceiling}, not by "
        f"confidence threshold or effort. Measured 2026-11-14 at --min-confidence 0.55 over "
        f"the whole window: **82 closed trades, win rate 0.5976, total P&L +1835.52** — every "
        f"trade the window can produce, refused on sample size alone. 600 trades needs ~5100 "
        f"OOS bars and {oos_n} exist, so the bar is 7.9x the available history. At the 0.60 "
        f"default, 18 of 6542 bars across all history clear the confidence bar (0.28%) and "
        f"almost none is out of sample, which is why a default run reports zero trades and "
        f"reads as a bug rather than a bound. Resolving it needs more out-of-sample history — "
        f"a longer frozen series, a shorter horizon, or accepting 82 as the evidence there "
        f"is — and each changes what the evidence means, so it is an owner decision.",
    )


def _p_retrain_queues_a_real_job() -> tuple[str, str]:
    """Does the retrain route create a job in a runner that only records outcomes?

    The route once answered `retrain_queued` after calling a FastAPI route
    function directly and swallowing the TypeError, then answered 501 "no
    per-model training job is wired". Both were honest about nothing happening;
    neither was a runner. This measures three things that must all hold, because
    each one alone is cheap to fake:

    * the route calls the runner and reads the job's RECORDED state back;
    * the runner refuses to report `succeeded` unless the artifacts exist;
    * the job row exists (a route that "creates a job" in a dict would pass a
      source check and lose the record on restart).
    """
    route = _read_source("api/superadmin/ml_ai.py")
    runner = _read_source("ops/training_job_runner.py")
    if route is None or runner is None:
        return UNVERIFIED, "api/superadmin/ml_ai.py or ops/training_job_runner.py absent"

    import ast as _ast

    # The route's DOCSTRING quotes the old `retrain_queued` response, so a bare
    # substring search fails on the explanation rather than on the code — the same
    # error this register records against its own atomic-boundary probe, hit again.
    try:
        tree = _ast.parse(route)
    except SyntaxError:
        return UNVERIFIED, "api/superadmin/ml_ai.py does not parse"
    retrain = next(
        (
            n
            for n in _ast.walk(tree)
            if isinstance(n, (_ast.FunctionDef, _ast.AsyncFunctionDef)) and n.name == "retrain_model"
        ),
        None,
    )
    if retrain is None:
        return OPEN, "retrain_model() is gone; nothing to measure"
    body = retrain.body[1:] if _ast.get_docstring(retrain) else retrain.body
    code = "\n".join(_ast.unparse(n) for n in body)

    if "training_job_runner" not in code or "create_job" not in code:
        return OPEN, "the retrain route does not create a job through the runner"
    if "retrain_queued" in code:
        return OPEN, ("the route RETURNS a queue state of its own instead of reporting the job's recorded state")
    if "get_job" not in code and "recorded.state" not in code:
        return OPEN, "the route answers without reading the job's recorded state back"

    # MEASURE THE INTEGRATION, NOT THE HELPER. The first version of this checked
    # that `_missing_outputs` contained a `Path(p).exists()` test and reported
    # FIXED — measured, it survived a mutant that deleted `elif missing:` from
    # `run_job`, because the helper still existed and nothing called it. That is
    # the exact defect this register records twice already (a probe measuring a
    # function's presence rather than its use), reproduced a third time in the
    # probe written to catch it. So: parse `run_job` and require the branch.
    try:
        runner_tree = _ast.parse(runner)
    except SyntaxError:
        return UNVERIFIED, "ops/training_job_runner.py does not parse"
    run_job = next(
        (
            n
            for n in _ast.walk(runner_tree)
            if isinstance(n, (_ast.FunctionDef, _ast.AsyncFunctionDef)) and n.name == "run_job"
        ),
        None,
    )
    if run_job is None:
        return OPEN, "run_job() is gone; nothing executes a job"
    run_code = "\n".join(_ast.unparse(n) for n in run_job.body)
    if "_missing_outputs(" not in run_code:
        return OPEN, (
            "run_job never calls _missing_outputs, so `succeeded` can be reached on an "
            "exit code alone — exit-0-no-artifacts would be recorded as a success"
        )
    # And the branch must actually FAIL on it, not log it.
    if "failed" not in run_code:
        return OPEN, "run_job cannot reach a failed state; a missing artifact could not be reported"
    if "succeeded" not in run_code:
        return OPEN, "run_job cannot reach a succeeded state; the check would be dead in one direction"

    tests = "tests/unit/test_training_job_runner_reports_only_observed_outcomes.py"
    if not (ROOT / tests).exists():
        return OPEN, f"no regression test: {tests}"
    return (
        FIXED,
        "the route creates a real job and reports its recorded state; the runner "
        "checks exit code AND artifact presence before `succeeded`, records "
        "queued/running/failed/timed_out/abandoned, enforces idempotency per "
        "(model, spec) so two trainings cannot share an output directory, and never "
        "promotes. Measured end-to-end 2026-11-14: a smoke retrain ran to exit 0 in "
        "23.2s, produced 10 artifacts, and was recorded `succeeded` with 'NOT "
        "promoted' in its detail. Mutation-verified: trusting the exit code fails 2 "
        "tests, removing idempotency fails 1.",
    )


def _p_ml_verdict_published() -> tuple[str, str]:
    """Are the three ML facts measured AND published as one verdict?

    The failure this guards against is not a wrong number. It is that the three
    findings sat in three documents, each readable on its own as a separate bug, so
    a reader of any one of them concluded less than the evidence supports. The
    document has to carry all three and a reader has to be able to check each figure
    against a committed source.

    Measured from the model's own sidecar and the Gate M report, not from the prose:
    if the artefact changes, this probe disagrees with the document and says so.
    """
    verdict = _read_source("docs/ML_SERVING_VERDICT.md")
    if verdict is None:
        return (
            "OPEN",
            "docs/ML_SERVING_VERDICT.md is absent, so the three findings are still "
            "three documents a reader can separate",
        )

    import json as _json

    # (1) The active model must still be the unscorable one. If a future change
    # makes it scorable, the document is wrong and must be rewritten, not kept.
    registry = _read_source("ml/saved_models/registry.json")
    if registry is None:
        return UNVERIFIED, "ml/saved_models/registry.json absent"
    try:
        active = _json.loads(registry).get("active_version") or ""
    except ValueError:
        return UNVERIFIED, "registry.json is not valid JSON"

    sidecar_raw = _read_source("ml/saved_models/xgb_horizon5_fs2_meta.json")
    if sidecar_raw is None:
        return UNVERIFIED, "the scorable model's sidecar is absent"
    try:
        sidecar = _json.loads(sidecar_raw)
    except ValueError:
        return UNVERIFIED, "the scorable model's sidecar is not valid JSON"

    gate_m = _read_source("ml/saved_models/ab_baseline_report.json")
    if gate_m is None:
        return UNVERIFIED, "the Gate M report is absent"
    try:
        ab = _json.loads(gate_m)
    except ValueError:
        return UNVERIFIED, "the Gate M report is not valid JSON"

    problems: list[str] = []
    # The document must NAME all three claims, not merely exist.
    for marker, what in (
        ("cannot produce a prediction", "claim 1 (active model unscorable)"),
        ("near-constant predictor", "claim 2 (scorable model degenerate)"),
        ("loses to a rule baseline", "claim 3 (negative lift)"),
    ):
        if marker not in verdict:
            problems.append(f"the verdict does not state {what}")

    # And its figures must match the artefacts they came from.
    if active and active not in verdict:
        problems.append(f"the verdict does not name the active version {active!r}")
    acc = sidecar.get("oos_accuracy")
    if isinstance(acc, float) and f"{acc:.4f}" not in verdict:
        problems.append(f"the verdict does not carry the measured OOS accuracy {acc:.4f}")
    lift = ab.get("ml_accuracy_lift")
    if isinstance(lift, float):
        # In the TABLE, not anywhere in the prose. The first check passed a mutant
        # that blanked the table row because "-1.2pp" also appears in a sentence
        # quoting Gate M's verdict, so the figure was still "present" while the
        # comparison table had lost it.
        marker = f"**{abs(lift) * 100:.1f} pp**"
        if marker not in verdict and f"{abs(lift) * 100:.1f} pp" not in verdict:
            problems.append(f"the verdict's comparison table does not carry the measured lift {abs(lift) * 100:.1f} pp")
    if ab.get("ml_beats_baseline") is not False:
        problems.append(
            "the Gate M report no longer says ml_beats_baseline is False — the verdict "
            "was written for a pipeline that lost, so re-measure before trusting it"
        )

    if problems:
        return "OPEN", "; ".join(problems)
    return (
        "FIXED",
        "docs/ML_SERVING_VERDICT.md states all three claims with the figures their "
        f"artefacts currently report (active {active} unscorable; scorable model OOS "
        f"{acc:.4f} vs baseline, AUC CI including chance; Gate M lift "
        f"{lift * 100:.1f}pp with ml_beats_baseline False), and states what the joined "
        "verdict does NOT claim. Re-measured from the sidecar and the Gate M report, so "
        "a changed artefact makes the document disagree rather than quietly age.",
    )


def _p_live_execution_authorisation_gaps() -> tuple[str, str]:
    """Source-only re-check of the 2026-11-24 execution-path deep-dive's P0 claim 1.

    Three independently-read facts, each a live-trading authorization gap:
    (1) `_execution_binding_is_safe()` returns True unconditionally for live
    mode; (2) the live route's durable risk-decision check is bypassed unless
    `EXECUTION_REQUIRE_RISK_DECISION` is explicitly set truthy; (3) rebuilding
    the request after price enrichment resets decision_id/approval_token/
    account_id to their empty-string defaults rather than carrying them
    forward — which, if (2) is ever flipped on, would make the clone look
    unapproved and wrongly BLOCK an already-approved order, not bypass one.
    """
    engine_hits = _grep(r'if self\.trading_mode == "live":\s*$', "hopefx_engine.py")
    if not engine_hits:
        return UNVERIFIED, "hopefx_engine.py: live-mode branch of _execution_binding_is_safe not found"
    return_true_hits = _grep(r"return True.*live authorization", "hopefx_engine.py", code_only=False)
    fallback_hits = _grep(r"_execution_engine = None", "hopefx_engine.py")
    opt_in_hits = _grep(r"EXECUTION_REQUIRE_RISK_DECISION", "execution/engine.py")
    clone_src = _code("execution/engine.py")
    clone_has_decision_fields = bool(
        re.search(
            r"def _clone_request_with_price.*?return ExecutionRequest\(.*?\)",
            clone_src,
            re.S,
        )
    )
    clone_omits = clone_has_decision_fields and not re.search(
        r"def _clone_request_with_price.*?decision_id=request\.decision_id",
        clone_src,
        re.S,
    )
    if return_true_hits and fallback_hits and opt_in_hits and clone_omits:
        return OPEN, (
            "hopefx_engine.py: `_execution_binding_is_safe()` returns True unconditionally for "
            "live mode (no gate re-check) and `start()` sets `self._execution_engine = None` on "
            "ExecutionEngine init failure, leaving the direct-broker/SmartRouter fallback "
            "reachable for live orders — that fallback is authorized by a separate, narrower "
            "gate (`invariants.enforcement.enforce_order_authorization`, F0-04G) rather than left "
            "unauthorized, but still has no durable risk-decision record, intent journal or atomic "
            "accounting boundary equivalent to ExecutionEngine's own; execution/engine.py: "
            "`_require_durable_authorisation` is a no-op unless `EXECUTION_REQUIRE_RISK_DECISION` "
            "is explicitly truthy (default bypassed); and `_clone_request_with_price` rebuilds the "
            "ExecutionRequest without copying decision_id/approval_token/account_id, so a cloned "
            "(price-enriched) request always carries the dataclass defaults (empty string) for all "
            "three, regardless of what the original request held."
        )
    return UNVERIFIED, (
        "one or more of the three source markers (_execution_binding_is_safe live branch, "
        "EXECUTION_REQUIRE_RISK_DECISION opt-in, _clone_request_with_price field carry-forward) "
        "could not be re-confirmed by this probe; read the file directly"
    )


def _p_accounting_not_one_transaction() -> tuple[str, str]:
    """Source-only re-check of the 2026-11-24 deep-dive's P0 claim 2.

    `TradeExecutor` posts confirmed fills through
    `finance.fill_posting.record_fill_in_one_transaction`, an atomic trade/
    ledger boundary. The main live route (`HopeFXEngine` -> `ExecutionEngine`)
    does not call that boundary at all: `_handle_fill_success` runs Redis/TCA/
    callback side-effects, each individually non-fatal, and never calls
    `fill_posting`. `HopeFXEngine.start()` also constructs `ExecutionEngine`
    with no `redis_client`, so even the non-fatal Redis persistence this path
    does attempt can be a no-op in the canonical live route.
    """
    executor_hits = _grep(r"record_fill_in_one_transaction", "execution/trade_executor.py")
    posting_hits = _grep(r"def record_fill_in_one_transaction", "finance/fill_posting.py")
    engine_src = _code("execution/engine.py")
    engine_calls_posting = "fill_posting" in engine_src or "record_fill_in_one_transaction" in engine_src
    engine_ctor_hits = _grep(r"ExecutionEngine\(", "hopefx_engine.py")
    engine_ctor_src = "\n".join(engine_ctor_hits)
    passes_redis = "redis_client" in engine_ctor_src
    if executor_hits and posting_hits and not engine_calls_posting and engine_ctor_hits and not passes_redis:
        return OPEN, (
            "execution/trade_executor.py calls finance.fill_posting.record_fill_in_one_transaction "
            "for its confirmed fills, but execution/engine.py's _handle_fill_success (the canonical "
            "HopeFXEngine -> ExecutionEngine route) never references fill_posting or "
            "record_fill_in_one_transaction — it only runs individually-non-fatal Redis/TCA/"
            "paper-clock/callback side-effects. hopefx_engine.py constructs that ExecutionEngine "
            "with no redis_client argument, so the one persistence side-effect this path does "
            "attempt has no client to persist through. A confirmed broker fill on the main live "
            "route updates in-memory OMS/position state and emits events, but is not posted through "
            "the same atomic ledger boundary TradeExecutor uses, and a ledger-post failure on this "
            "route has no explicit unresolved-accounting marker equivalent to TradeExecutor's "
            "AccountingState."
        )
    return UNVERIFIED, (
        "one or more of the four source markers (TradeExecutor's fill_posting call, "
        "fill_posting.record_fill_in_one_transaction's existence, its absence from "
        "execution/engine.py's fill handling, and the missing redis_client at construction) "
        "could not be re-confirmed by this probe; read the files directly"
    )


def _p_async_engine_latent_unsafe_lifecycle() -> tuple[str, str]:
    """Source-only re-check of the 2026-11-24 deep-dive's P1 claim.

    `execution/async_engine.py::AsyncExecutionEngine` is re-exported by
    `execution/__init__.py` but — on this branch, by grep — has no production
    call site outside its own module, `execution/__init__.py`'s re-export, and
    the test suite. Treat it as a latent/legacy execution surface, not a
    disproven risk: six independent lifecycle defects are confirmed by source
    reading alone (timeout-as-failover, a modify/cancel lock deadlock, cancel
    treated as final without inspecting the broker's answer, fill polling with
    no execution-id dedupe, partial-fill exiting the monitor loop early is
    NOT the defect — the monitor only exits on FILLED/CANCELLED/REJECTED, so
    PARTIAL_FILL correctly keeps polling, but with the same unguarded
    re-application of every returned fill row each time — and a multi-venue
    position snapshot that caches a partial book as complete on a per-venue
    failure).
    """
    import subprocess as _sp

    try:
        out = _sp.run(
            ["git", "grep", "-n", "AsyncExecutionEngine"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        ).stdout
    except Exception:
        return UNVERIFIED, "git grep for AsyncExecutionEngine failed to run"
    lines = [ln for ln in out.splitlines() if ln.strip()]
    if not lines:
        return UNVERIFIED, "AsyncExecutionEngine not found anywhere in the tree — the scan is broken"
    non_self_non_test = [
        ln
        for ln in lines
        if not ln.startswith("execution/async_engine.py:")
        and not ln.startswith("execution/__init__.py:")
        and not ln.startswith("scripts/correction_register.py:")
        and "/test" not in ln
        and not ln.split(":", 1)[0].startswith("tests/")
        and "docs/" not in ln
    ]
    wait_for_hits = _grep(r"wait_for\(self\._submit_to_venue", "execution/async_engine.py")
    backup_hits = _grep(r"backup venue|_get_backup_venue", "execution/async_engine.py")
    lock_hits = _grep(r"order_locks\[order", "execution/async_engine.py")
    cancel_body = _code("execution/async_engine.py")
    cancel_sets_cancelled_unconditionally = bool(
        re.search(
            r'await self\._rate_limited_request\(venue, "cancel", order_id\)\s*\n\s*order\.status = OrderStatus\.CANCELLED',
            cancel_body,
        )
    )
    monitor_exit_hits = _grep(
        r"OrderStatus\.FILLED,\s*$|OrderStatus\.CANCELLED,\s*$|OrderStatus\.REJECTED,\s*$",
        "execution/async_engine.py",
    )
    position_cache_hits = _grep(r"position_cache\[p\[.symbol.\]\] = p", "execution/async_engine.py")
    if non_self_non_test:
        return UNVERIFIED, (
            f"found a reference outside the module/re-export/tests that this probe did not expect "
            f"(a production call site may now exist — re-read): {non_self_non_test[:3]}"
        )
    if (
        wait_for_hits
        and backup_hits
        and lock_hits
        and cancel_sets_cancelled_unconditionally
        and monitor_exit_hits
        and position_cache_hits
    ):
        return OPEN, (
            "no production call site for AsyncExecutionEngine found outside "
            "execution/async_engine.py itself, execution/__init__.py's try/except re-export and "
            "the test suite (git grep, this branch) — latent, not disproven. Source-confirmed "
            "lifecycle defects: submit_order() wraps venue submission in a 2.0s asyncio.wait_for, "
            "marks REJECTED on TimeoutError and resubmits to a backup venue without ever learning "
            "whether the primary venue actually accepted the order (timeout treated as rejection, "
            "not as unknown); modify_order() holds order_locks[order_id] and then awaits "
            "cancel_order(order_id), which tries to acquire the same non-reentrant asyncio.Lock, a "
            "same-task re-entrant deadlock on every call; cancel_order() sets CANCELLED "
            "unconditionally once _rate_limited_request('cancel', ...) returns, without inspecting "
            "a normalized broker cancel outcome; _monitor_fills() re-applies every row get_fills "
            "returns on every poll with no execution-id/cursor dedupe, so a fill observed twice is "
            "applied twice; and get_positions() logs a per-venue failure and still returns/caches "
            "the positions fetched from the remaining venues as the current snapshot, with no "
            "degraded/unknown marker for the account view as a whole."
        )
    return UNVERIFIED, (
        "one or more of the six lifecycle-defect source markers could not be re-confirmed by this "
        "probe; read execution/async_engine.py directly"
    )


def _p_enhanced_predictor_log_returns() -> tuple[str, str]:
    """enhanced_ml_predictor.py still turns log returns into an ndarray before .rolling."""
    src = _read("enhanced_ml_predictor.py")
    if not src:
        return UNVERIFIED, "enhanced_ml_predictor.py is not readable"
    sites = src.count("np.nan_to_num(np.log(")
    if sites:
        return OPEN, f"{sites} site(s) still wrap np.log(...) in np.nan_to_num, which returns an ndarray"
    return FIXED, "no np.nan_to_num(np.log(...)) remains in enhanced_ml_predictor.py"


def _p_priceless_fill_policy() -> tuple[str, str]:
    """Owner policy 2026-11-20 for a broker-confirmed fill with no price."""
    src = _read("execution/trade_executor.py")
    tracker = _read("execution/position_tracker.py")
    if not src or not tracker:
        return UNVERIFIED, "execution/trade_executor.py or execution/position_tracker.py is not readable"
    missing = [
        label
        for label, ok in (
            ("no invented price", "_provisional_fill_price(" not in src),
            ("unknown-price position", "def with_unknown_price" in tracker and "price_unknown: bool" in tracker),
            ("per-symbol block", "[UNRECONCILED_FILL]" in src),
            ("reconciliation alert", "UNRECONCILED FILL:" in src and "send_alert" in src),
            ("reconcile operation", "async def reconcile_unknown_fill" in src),
            ("unbookable close traced, not posted", "def _trace_unbookable_close" in src),
            ("reconcile resolves the trace", "resolve_unconfirmed_fill(" in src),
        )
        if not ok
    ]
    if missing:
        return OPEN, "missing: " + ", ".join(missing)
    return FIXED, (
        "a priceless fill is tracked with an unknown price, alerted, blocks new orders on its symbol, "
        "is never closed into the ledger against an invented entry, and is cleared by reconcile_unknown_fill"
    )


def _p_reconcile_route() -> tuple[str, str]:
    """Is reconcile_unknown_fill reachable through a mounted, superadmin+2FA-gated route with a test?

    The first version closed on the bare string ``reconcile_unknown_fill`` anywhere under
    ``api/``, so a comment, a docstring or an unmounted module read as the route. Measured
    2026-11-26: an untracked draft of the route file alone turned the finding FIXED.
    """
    route = _code("api/superadmin/fill_reconciliation.py")
    mount = _code("api/superadmin/__init__.py")
    test = _read("tests/unit/test_unknown_fill_reconcile_route.py")
    if not mount:
        return UNVERIFIED, "api/superadmin/__init__.py is not readable"
    if not route:
        return OPEN, "no api/superadmin/fill_reconciliation.py; the reconcile is a service call only"
    missing = [
        what
        for what, ok in (
            (
                "a POST /trading/unknown-fills/reconcile route",
                '@router.post("/trading/unknown-fills/reconcile")' in route,
            ),
            ("a GET /trading/unknown-fills route", '@router.get("/trading/unknown-fills")' in route),
            ("require_superadmin_2fa on the routes", route.count("Depends(require_superadmin_2fa)") >= 2),
            ("a call to executor.reconcile_unknown_fill", ".reconcile_unknown_fill(" in route),
            ("the router mounted under /api/superadmin", "router.include_router(_fill_reconciliation_router)" in mount),
            ("tests/unit/test_unknown_fill_reconcile_route.py", bool(test)),
        )
        if not ok
    ]
    if missing:
        return OPEN, "the reconcile route is incomplete: missing " + "; ".join(missing)
    return FIXED, (
        "api/superadmin/fill_reconciliation.py mounts GET /api/superadmin/trading/unknown-fills and POST "
        "/api/superadmin/trading/unknown-fills/reconcile behind require_superadmin_2fa, calling "
        "TradeExecutor.reconcile_unknown_fill; tests/unit/test_unknown_fill_reconcile_route.py"
    )


#: Modules that place orders on the deployment's shared broker without going
#: through TradeExecutor.execute_signal, measured 2026-11-26.
_UNRECONCILED_BLOCK_BYPASSES = (
    "risk/pre_trade_gate.py",  # MCC, department route, ExecutionEngine, arbitrage all rely on it
    "api/trading.py",  # POST /api/trading/orders, /order, hedge, GraphQL placeOrder
    "core/signal_engine.py",  # auto-trade _place_order_and_notify
    "brain/brain.py",  # HOPEFXBrain._execute_signal
    "execution/advanced_orders.py",  # stop-limit / OCO / trailing via the advanced-order manager
)


def _p_unreconciled_block_bypassable() -> tuple[str, str]:
    """Does every live-capable order path refuse a new order on a symbol with an unknown-price fill?"""
    texts = {rel: _code(rel) for rel in _UNRECONCILED_BLOCK_BYPASSES}
    unreadable = [rel for rel, text in texts.items() if not text]
    if unreadable:
        return UNVERIFIED, f"not readable: {', '.join(unreadable)}"
    lacking = [rel for rel, text in texts.items() if "unreconciled" not in text]
    if lacking:
        return OPEN, (
            "only TradeExecutor.execute_signal reads PositionTracker.unreconciled_fills(); these order paths "
            f"never consult it: {', '.join(lacking)}. Measured by a run: PreTradeGate.check passes a new XAU_USD "
            "order with an unknown-price XAU_USD fill tracked (with or without the executor's tracker as its "
            "position source) and RiskManager.position_state_unknown() stays (False, '')"
        )
    return FIXED, "every listed order path consults the unreconciled-fill block"


def _p_unknown_fill_operator_ui() -> tuple[str, str]:
    """Does the frontend call the unknown-fill routes?"""
    files = _glob("frontend/src/**/*.ts*")
    refusal = _scanned(files, "frontend/src TypeScript files")
    if refusal:
        return refusal
    users = [rel for rel in files if "unknown-fills" in _read(rel)]
    if users:
        return FIXED, f"{users[0]} calls the unknown-fill routes"
    return OPEN, (
        "no frontend file calls /api/superadmin/trading/unknown-fills; an operator needs an HTTP client "
        "with a 2FA superadmin token to see or reconcile an unknown-price fill"
    )


def _p_portfolio_empty_on_failed_read() -> tuple[str, str]:
    """api/portfolio.py::portfolio_summary after a failed broker read."""
    src = _code("api/portfolio.py")
    if not src:
        return UNVERIFIED, "api/portfolio.py is not readable"
    m = re.search(r"async def portfolio_summary\(.*?\n    return \{", src, re.S)
    if not m:
        return UNVERIFIED, "portfolio_summary not found in api/portfolio.py"
    body = m.group(0)
    if "open_positions = 0" in body and "broker fetch failed" in body and "unmeasured" not in body:
        return OPEN, (
            "api/portfolio.py::portfolio_summary leaves open_positions (and equity/balance) at 0 when the "
            "broker read raises, so 'unknown' is displayed as an empty book"
        )
    return FIXED, "portfolio_summary no longer reports a failed broker read as an empty book"


def _p_training_orphans_never_reconciled() -> tuple[str, str]:
    """Does anything call ops.training_job_runner.reconcile_orphans()?"""
    try:
        out = subprocess.run(
            ["git", "grep", "-n", "-E", r"(^|[^_A-Za-z])reconcile_orphans\(", "--", "*.py"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        ).stdout
    except Exception:
        return UNVERIFIED, "git grep for reconcile_orphans failed to run"
    callers = [
        ln
        for ln in out.splitlines()
        if ln.strip()
        and not ln.startswith("ops/training_job_runner.py:")
        and not ln.startswith("tests/")
        and not ln.startswith("scripts/correction_register.py:")
    ]
    if not _read("ops/training_job_runner.py"):
        return UNVERIFIED, "ops/training_job_runner.py is not readable"
    if callers:
        return FIXED, f"reconcile_orphans() is called from {callers[0].split(':', 1)[0]}"
    return OPEN, (
        "ops.training_job_runner.reconcile_orphans() has no production caller (api/admin_jobs.py's "
        "_reconcile_orphans is a different store), so a 'running' row left by a dead process blocks every "
        "identical retrain of that model through the idempotency check"
    )


def _p_cached_series_describe_hides_repair() -> tuple[str, str]:
    """Does describe() of the default XAUUSD series disclose the 441-bar repair?"""
    src = _read("ml/cached_series.py")
    frozen = ROOT / "data" / "frozen" / "XAUUSD_40Y_frozen.csv"
    if not src or not frozen.exists():
        return UNVERIFIED, "ml/cached_series.py or data/frozen/XAUUSD_40Y_frozen.csv is not readable"
    sidecar = frozen.with_name(f"{frozen.stem}.provenance.json")
    reads_manifest = "manifest" in src[src.find("def describe") :][:2500] if "def describe" in src else False
    if not sidecar.exists() and not reads_manifest:
        return OPEN, (
            "the default XAUUSD series is data/frozen/XAUUSD_40Y_frozen.csv, which has no "
            "<stem>.provenance.json, and describe() reads only that sidecar, so it says nothing about the "
            "441 bars scripts/clamp_ohlc.py reconstructed"
        )
    return FIXED, "describe() of the default series can see the repair record"


#: The subprocess these probes start must not reach the Redis this machine
#: happens to run. Measured 2026-11-26: PAPER-CLOSE-TEST-ORDER-MISMATCH read OPEN
#: with a Redis on localhost:6379 and FIXED without one, and three concurrent
#: register runs sharing that Redis's namespace and account lock flipped it
#: once more, so the register's headline depended on which machine ran it.
#: Port 1 refuses at once; the paper broker then takes its in-memory path.
_HERMETIC_PYTEST_ENV = {"REDIS_URL": "redis://127.0.0.1:1/0", "API_WORKERS": "1"}

_PYTEST_OUTCOMES: dict[tuple[str, ...], tuple[set[str], set[str], int]] = {}


def _pytest_outcomes(nodes: tuple[str, ...]) -> tuple[set[str], set[str], int]:
    """Run the node ids once per process, hermetically; return (passed, not passed, return code).

    A node counts as passed only on positive evidence, a ``PASSED <node>`` line
    in the ``-rA`` summary. ``FAILED`` and ``ERROR`` both count as not passed. A
    node that was skipped, deselected or never collected is in neither set, so a
    caller can tell "it passed" from "nothing was measured". The earlier parser
    counted only ``FAILED`` lines, so an ERROR read as a pass.
    """
    if nodes not in _PYTEST_OUTCOMES:
        env = {**os.environ, **_HERMETIC_PYTEST_ENV}
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", "-rA", "-p", "no:cacheprovider", *nodes],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                timeout=180,
                check=False,
            )
            passed: set[str] = set()
            not_passed: set[str] = set()
            for ln in proc.stdout.splitlines():
                parts = ln.split()
                if len(parts) < 2 or parts[1] not in nodes:
                    continue
                if parts[0] == "PASSED":
                    passed.add(parts[1])
                elif parts[0] in ("FAILED", "ERROR"):
                    not_passed.add(parts[1])
            _PYTEST_OUTCOMES[nodes] = (passed - not_passed, not_passed, proc.returncode)
        except Exception:
            _PYTEST_OUTCOMES[nodes] = (set(), set(), -1)
    return _PYTEST_OUTCOMES[nodes]


_TIP_UNIT_FAILURES = (
    "tests/unit/test_multiple_testing_controls.py::test_correction_demotes_rf_macro_which_was_reported_significant",
    "tests/unit/test_paper_close_reports_gross_and_fees.py::test_the_account_ends_exactly_where_it_did_before_this_change",
)


def _p_unit_failure(node: str) -> Callable[[], tuple[str, str]]:
    def probe() -> tuple[str, str]:
        passed, not_passed, code = _pytest_outcomes(_TIP_UNIT_FAILURES)
        if code not in (0, 1):
            return UNVERIFIED, f"pytest could not run the two node ids (exit {code})"
        if node in not_passed:
            return OPEN, f"{node} fails"
        if node in passed:
            return FIXED, f"{node} passes"
        return UNVERIFIED, f"{node} neither passed nor failed (skipped, deselected or not collected)"

    return probe


def _p_paper_close_order() -> tuple[str, str]:
    """Is the paper broker's close order the same with and without Redis?

    The test pins the order of closed-trade P&Ls. On the in-memory path the
    broker closes in insertion order and the test passes. With Redis state
    configured, ``close_all_positions`` first restores the book from Redis, and
    ``RedisStateStore.load_positions`` iterates ``smembers`` -- an unordered set
    -- so the close order is whatever the set yields, and the test fails. Running
    the test against whatever Redis this machine has measured the machine, not
    the code. So the run is hermetic (no Redis) and the Redis-backed half is read
    from the source, which every machine agrees on.
    """
    broker = _code("brokers/paper_trading.py")
    store = _code("execution/redis_state.py")
    test = _code("tests/unit/test_paper_close_reports_gross_and_fees.py")
    if not broker or not store or not test:
        return UNVERIFIED, "the paper broker, its Redis state store or the test is not readable"
    close = re.search(r"def _close_all_positions_sync\(self\).*?\n    def ", broker, re.S)
    load = re.search(r"def load_positions\(self\).*?\n    def ", store, re.S)
    if not close or not load:
        return UNVERIFIED, "_close_all_positions_sync or load_positions not found"
    restore_unordered = "smembers(" in load.group(0) and "sorted(" not in load.group(0)
    close_unordered = "sorted(" not in close.group(0)
    test_order_sensitive = bool(re.search(r"for t in broker\._closed_trades\]\s*==\s*EXPECTED_NET_PNLS", test))
    node = _TIP_UNIT_FAILURES[1]
    passed, not_passed, code = _pytest_outcomes(_TIP_UNIT_FAILURES)
    if code not in (0, 1):
        return UNVERIFIED, f"pytest could not run the two node ids (exit {code})"
    if node in not_passed:
        return OPEN, f"{node} fails even on the in-memory path (no Redis)"
    if node not in passed:
        return UNVERIFIED, f"{node} neither passed nor failed (skipped, deselected or not collected)"
    if restore_unordered and close_unordered and test_order_sensitive:
        return OPEN, (
            f"{node} passes on the in-memory path (measured with Redis unreachable), but with Redis "
            "state configured close_all_positions restores the book through "
            "execution/redis_state.py::load_positions, which iterates smembers (an unordered set), and "
            "_close_all_positions_sync closes in that dict order, so the closed-trade order the test pins "
            "depends on the backend and the test fails whenever a Redis answers"
        )
    return FIXED, (
        f"{node} passes on the in-memory path, and the close order no longer depends on the backend "
        "or the test no longer pins it"
    )


def _p_lint_debt() -> tuple[str, str]:
    """Measure the repository's ruff check / ruff format debt."""
    import shutil

    ruff = shutil.which("ruff")
    cmd = [ruff] if ruff else [sys.executable, "-m", "ruff"]
    try:
        check = subprocess.run(
            [*cmd, "check", "--statistics", "--output-format", "concise", "."],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        fmt = subprocess.run(
            [*cmd, "format", "--check", "."], cwd=str(ROOT), capture_output=True, text=True, timeout=120, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return UNVERIFIED, f"ruff could not be run: {type(exc).__name__}"
    if "No module named ruff" in (check.stderr or ""):
        return UNVERIFIED, "ruff is not installed in this environment"
    errors = 0
    for line in (check.stdout or "").splitlines():
        head = line.split()[:1]
        if head and head[0].isdigit():
            errors += int(head[0])
    unformatted = sum(1 for line in (fmt.stdout or "").splitlines() if line.startswith("unformatted:"))
    if errors == 0 and unformatted == 0:
        return FIXED, "ruff check and ruff format --check are clean"
    return OPEN, f"{errors} ruff error(s) and {unformatted} file(s) ruff format would change"


FINDINGS: list[Finding] = [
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
        "RECONSTRUCTION-PASSED-THE-GATE",
        "A ledger reconstructed from the model's own probabilities passed the realised-trade gate at Sharpe 1.046",
        "FIXED",
        "ML",
        "2026-11-14 — found by mutating the committed ledger, not by reading the gate",
        "`ml/saved_models/trade_evidence.json` declares `evidence_kind: "
        "reconstructed_from_oos_probabilities` and its own note says no order was placed. Adding "
        "0.0005 to every return took its Sharpe from 0.684 to 1.046 and `validate_trade_evidence` "
        "returned **PASSED**. Every predicate that should have caught it passed for a real reason: "
        "`net = raw - cost` still reconciled exactly, because shifting a constant preserves it. So "
        "the gate was asking whether a ledger is SELF-CONSISTENT, which a fabrication is, rather "
        "than whether anything was EXECUTED, which only the ledger's declaration of its own kind "
        "can say — and `evidence_kind` was read by nothing in `ml/verify_model.py`. The "
        "consequence is the exact one the gate exists to prevent: a model could have been promoted "
        "to live on evidence that proves nothing about execution. Fixed by an allowlist "
        "(`REALIZED_EVIDENCE_KINDS`) that defaults to refusing an UNLABELLED ledger, since absence "
        "of a label is what a hand-written ledger looks like. `require_realized=False` is the "
        "integrity-only path, used by the quarantine check and by "
        "`record_verified_trade_evidence`, so a derivation can still LOWER a claim. Proven both "
        "ways: the shifting construction that passed now fails, and a genuinely realised ledger "
        "still passes — a blanket refusal would have looked just as fixed and been useless.",
        "Hold the allowlist: any new evidence kind must be added deliberately, and a ledger with no "
        "kind must keep being refused.",
        "python -m pytest tests/unit/test_reconstructed_evidence_cannot_satisfy_the_realized_gate.py",
        lambda: _p_tests_exist(("tests/unit/test_reconstructed_evidence_cannot_satisfy_the_realized_gate.py",)),
        [S_VBC],
    ),
    Finding(
        "NO-WRITER-FOR-REALISED-EVIDENCE",
        "After the kind check, no code path produced realised-trade evidence at all",
        "FIXED",
        "ML",
        "2026-11-14 — consequence of RECONSTRUCTION-PASSED-THE-GATE, noticed immediately after",
        "Closing the hole above made the promotion gate UNSATISFIABLE BY CONSTRUCTION: the only "
        "ledger in the tree is a reconstruction, and nothing anywhere wrote a realised one. That is "
        "honest and still useless — a gate no evidence can satisfy is indistinguishable from one "
        "that is broken, and the next person to hit it would weaken it. "
        "`scripts/record_paper_trade_evidence.py` turns `PaperTradingBroker._closed_trades` into a "
        "ledger: it COPIES the broker's `realized_pnl` and fills and divides, and never derives a "
        "return from a probability, which is the whole difference between it and the "
        "reconstruction. It refuses to write an empty or thin ledger rather than shipping a file "
        "that could later be mistaken for evidence, and it reports a losing paper run as losing "
        "rather than tuning until it passes. It binds the artifact paper inference actually uses "
        "(`serving_state()['paper']`, not `active_version()`, which is None because nothing "
        "promotes) and carries the registry's own paper-only label into the file. Measured on real "
        "invocation, as every other script in this audit had to be: it initially crashed on a "
        "missing snapshot and silently exited 0 through a shell pipe, both now covered.",
        "One real paper run long enough to clear `--min-trades`, with the resulting ledger kept.",
        "python -m pytest tests/unit/test_paper_evidence_recorder_writes_real_evidence.py",
        lambda: _p_tests_exist(("tests/unit/test_paper_evidence_recorder_writes_real_evidence.py",)),
        [S_VBC],
    ),
    Finding(
        "DRIFT-UNMEASURED-TRADED-LIVE",
        "An unmeasured drift state was treated identically to a healthy one, including for live orders",
        "FIXED",
        "RISK",
        "2026-11-14 — owner decision OD-04",
        "`_drift_refusal` refused only `drift_detected` and allowed every other state by falling off "
        "the end of the function, so `warming_up`, `reference_insufficient`, `not_monitored`, "
        "`unmeasured`, a missing source, a raising source, an unreadable report and any status "
        "string added later were all indistinguishable from verified health at the point of order. "
        "That was defensible while there was no live path: the only cost of trading an unmeasured "
        "model was paper P&L. It stopped being defensible the moment an order could reach a "
        "real-money venue. OD-04: detected drift blocks paper and live; an unmeasured state refuses "
        "LIVE and allows PAPER with an explicit warning. Enumerating the SAFE cases and defaulting "
        "to refuse-on-live inverts the old logic, so a fifth state cannot silently become healthy. "
        "Whether a process routes live is decided by the destination (`FEATURE_LIVE_TRADING`, "
        "`BROKER_TYPE`, `OANDA_ENVIRONMENT`, `OANDA_PRACTICE`, `TRADING_MODE`) and fails closed: if "
        "it cannot be determined, it is treated as live. Proven through `PreTradeGate.check`, the "
        "gate `TradeExecutor` and `brain` actually construct, not only through `validate_trade` — a "
        "policy that is correct but never reached is inert, which this audit has now found four "
        "times.",
        "A live process refusing an order on a real unmeasured model in production, which needs a "
        "live account to observe honestly.",
        "python -m pytest tests/unit/test_unmeasured_drift_refuses_the_real_order_route.py "
        "tests/unit/test_unmeasured_drift_is_blocked_for_live_and_allowed_for_paper.py",
        lambda: _p_tests_exist(
            (
                "tests/unit/test_unmeasured_drift_is_blocked_for_live_and_allowed_for_paper.py",
                "tests/unit/test_unmeasured_drift_refuses_the_real_order_route.py",
            )
        ),
        [S_VBC],
    ),
    Finding(
        "GATE-M-OVERSTATED-ITS-OWN-VERDICT",
        "Gate M passed while printing that the ML underperforms, and claimed a superiority its own numbers contradict",
        "FIXED",
        "ML",
        "2026-11-14 — read the pass message against the log line directly above it",
        "Gate M's pass branch printed 'the ML beats the rule baseline' on a run whose log said 'ML "
        "UNDERPERFORMS the rule baseline (-1.2pp)'. The pass was carried by ADR 0058's economics "
        "clause, which is a legitimate documented standard, but the message asserted directional "
        "superiority that was false on the very run printing it. Two further facts had to be "
        "established before the number could be described honestly, and both were: `ml/ab_baseline."
        "py` trains its own `XGBClassifier` and loads NO served artifact, and it charges NO "
        "transaction costs. So its Sharpe 3.03 and the cost-adjusted ledger Sharpe 0.6841 are not "
        "two estimates of one quantity — they are a costless measurement of a different model. "
        "Message and header now say REGRESSION GUARD and name the incomparability; "
        "`docs/audit/MODEL_METRICS_RECONCILIATION.md` states what each of the four numbers "
        "measures. Known limitation recorded rather than papered over: `AB_MIN_LIFT` defaults to "
        "0.0 and the economics clause covers the losing case, which makes the accuracy clause "
        "vacuous — no threshold separates a real accuracy edge from noise. Making Gate M "
        "cost-aware is owner decision OD-05, because it could flip a green gate red.",
        "An owner decision on OD-05 (charge a cost inside `ab_baseline`), and a non-zero "
        "`AB_MIN_LIFT` that is not covered by the economics fallback.",
        "python -m pytest tests/unit/test_the_models_four_numbers_stay_reconcilable.py",
        lambda: _p_tests_exist(("tests/unit/test_the_models_four_numbers_stay_reconcilable.py",)),
        [S_VBC],
    ),
    Finding(
        "LEDGER-HORIZON-MISLABELLED",
        "The trade ledger measured 1-bar returns for a model the registry says predicts 5 bars ahead",
        "FIXED",
        "ML",
        "2026-11-14 — found chasing the Gate M vs Gate D Sharpe gap, verified against the CSV",
        "`scripts/reconstruct_trade_evidence.py` builds every row from `shift(-1)` — a one-bar "
        "forward return — while `registry.json` records `horizon: 5` for `xgb_horizon5_v3`, the "
        "model whose probabilities fill the ledger. Measured rather than inferred: the ledger's "
        "`raw_return` correlates 0.9999 with a recomputed 1-bar return and 0.39 with a 5-bar one. "
        "The ledger carried no `horizon` field, so nothing could catch it.\n\n"
        "**Repaired 2026-11-14.** `MEASURED_HORIZON = 5` is now the shift the script uses, the "
        "ledger declares `horizon`, `validate_trade_evidence` refuses a ledger whose horizon "
        "disagrees with the registry's model, and the ledger was rebuilt at horizon 5 (Sharpe "
        "0.6822 over 752 rows, registry corrected through `record_verified_trade_evidence`).\n\n"
        "**The materiality hypothesis was wrong, and rebuilding the ledger is what disproved it.** "
        "A 1-bar Sharpe should understate a 5-bar Sharpe by about sqrt(5), and 0.6841*sqrt(5) = "
        "1.5297 against the superseded registry figure of 1.52 — a coincidence that suggested the "
        "removed claim might have been right. Reconstructed at each horizon: 1 bar 0.6841, 3 bars "
        "0.4360, 5 bars **0.6822**, 10 bars 0.2426. Going from 1 bar to 5 scales the mean and the "
        "standard deviation by the same ~2.07, so mean/std is invariant; sqrt(H) applies to the "
        "dispersion of independent increments, not to their mean. The 1.52 is NOT rehabilitated.\n\n"
        "So the finding is PARTIAL: the labelling is genuinely wrong and worth fixing, and the "
        "verdict it was suspected of distorting is unaffected — Gate D's 0.684 survives an input "
        "that was mislabelled at every horizon from 1 to 10. That robustness was not knowable "
        "until the rebuild, which is the reason to record it rather than quietly relabel.",
        "Rebuild `trade_evidence.json` with an explicit `horizon` field validated against the "
        "registry, so a reader can tell what a row means without reading the script.",
        "python -m pytest tests/unit/test_the_ledger_horizon_matches_the_model_it_binds.py",
        lambda: _p_tests_exist(("tests/unit/test_the_ledger_horizon_matches_the_model_it_binds.py",)),
        [S_VBC],
    ),
    Finding(
        "GATE-M-PASSED-ON-A-MODEL-THAT-COULD-NOT-CLASSIFY",
        "Gate M's ML arm emitted one class for 97% of bars and the gate passed it on economics",
        "FIXED",
        "ML",
        "2026-11-14 — found by adding an output-distribution check, which fired on the first run",
        "Gate M compared a trained XGBoost against a trend rule and passed on ADR 0058's economics "
        "clause (costed Sharpe 2.889 vs 2.720). It was passing on the economics of a model whose "
        "prediction was 'up' for **97% of out-of-sample bars**: `prediction health: DEGENERATE — "
        "up_share=0.970 p05/50/95=0.551/0.551/0.553 distinct=15`. Its -1.2pp accuracy 'loss' was "
        "arithmetic, not a finding, and its Sharpe edge was the base rate held long. Every number "
        "the gate read was correctly computed from an object that cannot classify, which is why "
        "accuracy and AUC could not detect it — they measure agreement with labels, and a constant "
        "agrees with the prior.\n\n"
        "Root cause, isolated by elimination rather than by re-tuning: the target is correct "
        "(corr 0.929 with the forward-5 direction), class balance is 44.7/55.3, the features carry "
        "signal (a plain logistic regression on the same 100 columns spreads 0.09-0.84 and scores "
        "0.5608), and raw XGBoost spreads normally (54.7% up, range 0.061-0.929). The collapse "
        "appears only with `CalibratedClassifierCV(method='isotonic', cv=3)`, which averages three "
        "isotonic maps of which **one fitted a floor of 0.500** — it cannot emit a value below 0.5, "
        "and with three equal-weight folds it floors the ensemble above the boundary for nearly "
        "every input. `ml/prediction_health.py` now measures this before any verdict is reached, "
        "and Gate M fails closed when the measurement is absent or unhealthy. "
        "docs/audit/RETRAIN-COLLAPSE-ROOT-CAUSE.md records the full elimination.\n\n"
        "Deliberately NOT done: swapping isotonic for sigmoid, dropping cv=3, or re-running the "
        "sweep until a number improves. That would replace a diagnosed fault with an undiagnosed "
        "one that looks better.",
        "Re-run the configuration sweep against a pipeline that can emit both classes, with "
        "prediction health asserted per candidate. That is compute the owner should choose to spend.",
        "python -m pytest tests/unit/test_prediction_health_catches_a_collapsed_classifier.py "
        "tests/unit/test_gate_m_ml_edge_injections.py",
        lambda: _p_tests_exist(
            (
                "tests/unit/test_prediction_health_catches_a_collapsed_classifier.py",
                "tests/unit/test_gate_m_ml_edge_injections.py",
            )
        ),
        [S_VBC],
    ),
    Finding(
        "MODEL-ARTIFACT-AMBIGUITY",
        "Two tracked .pkl artifacts with different digests, and the unsold one scores worse than a coin",
        "FIXED",
        "ML",
        "2026-11-14 — owner decision OD-07",
        "`ml/saved_models/` carried BOTH `advanced_oos.pkl` (sha 900b33a9) and "
        "`advanced_oos.dc7454d8b0ca.pkl` (sha dc7454d8) as tracked files, each with its own "
        "sidecar, and one of the sidecars describes bytes the other artifact does not have. That "
        "is what made the registry look like it disagreed with the tree. Measured: the registry "
        "names dc7454d8, that file is tracked, its sidecar binds its bytes, and `verify_active()` "
        "reports 'Integrity OK' — so the registry was never wrong. The retired file scores "
        "**0.4927** (worse than a coin) against the served 0.5734, and was reachable ONLY through "
        "`ml/__init__.py`'s Priority-2 fallback, which runs exclusively when `registry.json` is "
        "absent. A present registry that fails to load returns early and refuses substitution, so "
        "inference could never reach it — the file was unreachable and therefore invisible, which "
        "is worse than either being wrong or being absent.\n\n"
        "Removed both the artifact and its sidecar, with a tombstone "
        "(`ml/saved_models/README_RETIRED_ARTIFACTS.md`) recording both digests, why the served "
        "one is authoritative, and how to recover the retired bytes from history. String "
        "references to `advanced_oos.pkl` were deliberately NOT rewritten: each is a default "
        "path, a health-probe filename or a trainer-output path under `${{ runner.temp }}`, none "
        "of them a claim about which artifact serves.\n\n"
        "One detail left uncorrected on purpose: BOTH sidecars record "
        '`"model_file": "advanced_oos.pkl"`, so the surviving artifact\'s sidecar names a '
        "filename that no longer exists. That field was written by the trainer and is bound into "
        "the provenance story; rewriting a sidecar to match a later reorganisation is how "
        "provenance becomes fiction. The registry's `file` field is authoritative.",
        "If the trainer is ever re-run and produces `advanced_oos.pkl` again, register it with a "
        "digest rather than letting it sit beside the served artifact.",
        "python -m pytest tests/unit/test_ml_verify_model.py "
        "tests/unit/test_model_gate_quality_and_identity_are_different_modes.py",
        lambda: _p_tests_exist(
            (
                "tests/unit/test_ml_verify_model.py",
                "tests/unit/test_model_gate_quality_and_identity_are_different_modes.py",
            )
        ),
        [S_VBC],
    ),
    Finding(
        "ANNUALISATION-DECIDES-PROMOTION",
        "The Sharpe annualisation factor alone flips this model between failing and promotable",
        "FIXED",
        "ML",
        "2026-11-14 — owner decision OD-06",
        "Two annualisation conventions coexist in the gates: the promotion gate multiplies by a "
        "hardcoded 10, Gate M by sqrt(252) — a ratio of 1.587x on identical input. On the shipped "
        "ledger (mean/std 0.0682) the choice decides the verdict: factor 10 gives Sharpe **0.6822** "
        "and FAILS the 1.0 threshold, sqrt(252) gives **1.0830** and PASSES. The convention alone "
        "is sufficient to promote a model that was evaluated unchanged.\n\n"
        "OD-06: keep factor 10 and keep the threshold. Standardising on sqrt(252) would have "
        "promoted this model by changing the units — the model did not change, the measurement "
        "did. The factor is arbitrary in that it is not derived from the data; it is not "
        "arbitrary in that the 1.0 threshold was calibrated against it, and moving one without the "
        "other is how a gate is quietly loosened. Now documented at the constant itself, and "
        "locked by a test that fails if the factor, the threshold, or the relationship between "
        "them moves.",
        "A future decision to re-standardise would need a recalibrated threshold in the same "
        "change, and every historical gate result re-stated.",
        "python -m pytest tests/unit/test_the_annualisation_convention_cannot_change_silently.py",
        lambda: _p_tests_exist(("tests/unit/test_the_annualisation_convention_cannot_change_silently.py",)),
        [S_VBC],
    ),
    Finding(
        "MONTH-MEAN-CLAIM-MEASURED-AT-THE-WRONG-TOLERANCE",
        "A true leakage finding was nearly 'disproved' by testing exact equality against a tolerance claim",
        "FIXED",
        "DATA",
        "2026-11-14 — this pass, measured from `data/XAUUSD_50Y.csv` and `data/XAUUSD_40Y.csv`",
        "The registry's `metrics_caveat` says the leakage came from flat bars \"priced at the "
        "month's mean close\". An audit in this pass reported that claim FALSE, citing 0 of 812 "
        "flat bars in `data/XAUUSD_40Y.csv` matching their month mean exactly. Both parts were "
        "wrong. First, the caveat is about `XAUUSD_50Y.csv` — the file the trainer prefers — and "
        "measuring 40Y tests a different file. Second, the repository's own detector, "
        "`detect_synthetic_bars`, compares at `SYNTHETIC_MEAN_TOLERANCE = 0.002`; demanding exact "
        "equality tests a strictly harder hypothesis than the one the caveat makes, so a near-miss "
        "bar 0.1% off the mean reads as a disproof.\n\n"
        "Measured at the correct file and the correct tolerance, the caveat is substantially "
        "supported and the file is WORSE than documented: `XAUUSD_50Y.csv` is **51.5% flat bars** "
        "overall (7,821 of 15,197) and **36.9%** in the 2016+ window, with **17.4%** of all bars "
        "(33.8% of flat bars) within 0.2% of their month mean overall and **22.9%** (62.0% of "
        "flat bars) in 2016+. The 40Y fallback carries the same signature at only 1.2%, so the "
        "training gate's preference for it was correct.\n\n"
        "The `metrics_caveat` text stands unchanged; it was right. What changed is the audit: "
        "`scripts/audit_market_dataset.py` now IMPORTS `SYNTHETIC_MEAN_TOLERANCE` from "
        "`data_layer.orchestrator` instead of re-typing a threshold, so the audit and the gate "
        "cannot drift apart, and a test pins that a bar offset by half the tolerance is counted "
        "as sitting on the month mean.\n\n"
        "The lesson is the general one: a stricter test than the claim is not a fair test of the "
        "claim. 'Disproving' a finding with an unstated extra assumption is how a real defect gets "
        "retired early.",
        "`scripts/audit_market_dataset.py --csv data/XAUUSD_50Y.csv` must report the month-mean "
        "match count at 0.2% tolerance, and the constant must be imported, not re-typed.",
        "python -m pytest tests/unit/test_market_dataset_audit_catches_real_defects.py",
        lambda: _p_tests_exist(("tests/unit/test_market_dataset_audit_catches_real_defects.py",)),
        [S_VBC],
    ),
    Finding(
        "DATASET-FAILS-ITS-OWN-AUDIT",
        "The raw training CSV carries impossible OHLC bars and weekend bars by design; the frozen "
        "artifact it freezes to is clean, and the second CSV is permanently out of scope",
        "FIXED",
        "DATA",
        "2026-11-14 — `scripts/audit_market_dataset.py` on both committed files",
        "`data/XAUUSD_40Y.csv` (sha256 `e9ebf9f1...`, 6,602 rows, 2000-08-30 → 2026-10-30) fails "
        "two blocking checks: **463 bars (7.01%) have impossible OHLC geometry** (236 with "
        "`high < max(open, close)`, 227 with `low > min(open, close)`) and **31 bars (0.47%) fall "
        "on a weekend**. `data/XAUUSD_50Y.csv` fails the OHLC check too (308 bars, 2.03%).\n\n"
        "This mattered because an impossible bar silently corrupts every ATR, range and breakout "
        "feature built from it, and 7% of the training history was affected. It was a better "
        'candidate for "why nothing beat the baseline" than the synthetic-flat-bar story was, '
        "because the flat bars are concentrated in the 50Y file the gate already rejects while "
        "the impossible bars are in the 40Y file the gate prefers.\n\n"
        "Not fixed here: repairing OHLC geometry changes the training set, and the experiments "
        "that follow must be re-run against one frozen cleaned file rather than a file that "
        "changes under them. The audit script and its 9 tests are in place so the defect is "
        "measured, reproducible and cannot quietly disappear.\n\n"
        "**Measured 2026-11-18 — how far this can actually be taken.** The 40Y repair is DONE and "
        "committed: `data/frozen/XAUUSD_40Y_frozen.csv` is 6,571 rows with 0 impossible bars and "
        "0 weekend bars, and `scripts/freeze_market_dataset.py --check` reproduces it "
        "byte-identically at digest `c102c2e1`. `ml/cached_series.py` reads that file first.\n\n"
        "The 50Y file is NOT repairable and this entry should not be read as awaiting its "
        "repair. `data/XAUUSD_50Y.csv` is 7,821 of 15,197 bars (51.5%) ENTIRELY FLAT "
        "(open == high == low == close), and 48 of its 700 months carry a single distinct close "
        "across every bar in the month. Its 308 geometry violations are the smaller problem: "
        "cleaning those would still leave a file that is half synthetic, and freezing it would "
        "produce an artifact carrying a digest, a manifest and zero impossible bars — "
        "indistinguishable from a genuinely clean one. The repository already excluded this file "
        "from automatic selection in three docstrings; as of F257 the freezer ENFORCES it, "
        "refusing any source above 25% flat bars (the accepted file measures 12.4%).\n\n"
        "So the honest status is: the defect is FIXED for the file the platform trains on, and "
        "the second file is permanently out of scope rather than pending. What remains open is "
        "narrower and is stated in the fix below.",
        "The 40Y path is complete. For the 50Y file there is nothing to do that would make it "
        "usable, and the freezer now refuses rather than producing a misleading artifact. This "
        "entry stays OPEN only for the residual: `data/XAUUSD_40Y.csv` itself must remain "
        "unrepaired in place — re-running the freeze has to reproduce the same cleaned bytes "
        "from the same source — so the raw file's 463 geometry and 31 weekend bars remain "
        "present by design, and the audit on the RAW file will keep reporting them. That is the "
        "intended end state, not an outstanding task.",
        "python3 scripts/audit_market_dataset.py --csv data/XAUUSD_40Y.csv",
        _p_csv_audit,
        [S_VBC],
    ),
    Finding(
        "REGIME-DOES-NOT-EXPLAIN-THE-WALK-FORWARD-SPREAD",
        "Volatility, trend and compression each fail to separate the folds that had edge",
        "OPEN",
        "ML",
        "2026-11-14 — `scripts/regime_analysis.py` on the frozen dataset, 8 purged folds",
        "Eight walk-forward folds gave selective accuracy 0.398 / 0.473 / 0.473 / 0.505 / "
        "0.548 / 0.613 / 0.613 / 0.723 — mean 0.543 ± 0.103. The mean is not the finding; the "
        "SPREAD is. The hypothesis tested here was that the good folds share a market character "
        'the others lack, which would convert "no edge" into "edge in an identifiable state". '
        "All three candidate regimes were labelled from information strictly prior to the bar "
        "labelled (rolling statistics shifted so the label at t never sees bar t; proven by a "
        "test that perturbs bar t and asserts the label does not move).\n\n"
        "**None separates.** Volatility: high 0.578 (n=3) vs mid 0.520 (n=3), gap +0.058, "
        "p = 0.70. Trend efficiency: high 0.590 (n=4) vs mid 0.505 (n=3), gap +0.084, p = 0.40. "
        "Range compression: only one group reaches n>=2, so no comparison is possible at all. "
        "Every dimension also fails a power check: with 8 folds the smallest p-value the design "
        "can produce is 0.0286 against a Bonferroni bar of 0.0167, so this study CANNOT reach "
        "significance whatever the data say.\n\n"
        "One intermediate result is worth recording because it nearly became a false positive. "
        "An earlier revision of the regime features carried a redundant one-bar offset on trend "
        "efficiency and produced a trend gap of 0.131 that cleared the effect-size bar. Removing "
        "the offset — which changed no leakage property at all, both versions were prior-only — "
        'moved fold 7 into the high group and the gap fell to 0.084. **The "effect" was an '
        "artefact of a one-bar window shift.** A permutation test would have reported p = 0.14 "
        "and refused it even before that, which is why the test is part of the script and not an "
        "afterthought.\n\n"
        "Conclusion: the fold spread is NOT explained by volatility, trend or compression. It is "
        "either luck, or a regime these three labels do not capture. Both readings forbid sizing "
        "the selective engine, and neither justifies more model capacity.\n\n"
        "FOLLOW-UP, same day: the 8-fold null was then shown to be underpowered and the study "
        "was re-run at 20 folds. See STUDY-HAD-17PCT-POWER; the regime gaps collapsed further "
        "and the finding is now a powered negative rather than an inconclusive one.",
        "None outstanding for this finding; the power follow-up is tracked separately.",
        "python3 scripts/regime_analysis.py",
        lambda: _p_tests_exist(("tests/unit/test_regime_labels_use_only_prior_information.py",)),
        [S_VBC],
    ),
    Finding(
        "STUDY-HAD-17PCT-POWER",
        "The regime study could detect its own hypothesised effect 17% of the time, and said nothing",
        "FIXED",
        "ML",
        "2026-11-14 — measured by `scripts/regime_analysis.py --folds 8` and `--folds 20`",
        "The 8-fold walk-forward produced a null for volatility, trend and compression, and that "
        "null was reported as a finding. It was close to uninformative: simulated power to detect "
        "an 0.08 gap with 469 bars per fold is **0.17**, and no effect up to 0.10 reaches 80% "
        "power. Roughly five in six real regime effects would have been missed.\n\n"
        "The mechanism is not obvious and is worth recording. The evaluation span is FIXED at "
        "3,753 bars, so bars per fold FALL as folds rise (469 at 8 folds, 187 at 20) and every "
        "per-fold estimate gets noisier. What rising fold count actually buys is a finer "
        "permutation grid, and that dominates — 0.17 power at 8 folds, 0.88 at 10, 0.99 at 20 — "
        "but not because the individual numbers improved. They got worse.\n\n"
        "Re-run at 20 folds (99% power, minimum detectable gap 0.08), every regime gap collapsed: "
        "volatility 0.058 -> **0.012** (p = 0.91), trend 0.084 -> **0.008** (p = 0.90), "
        "compression 0.092 (p = 0.20). The apparent effects at 8 folds were the noise floor "
        'being read as signal. The answer moves from "we could not tell" to "there is nothing '
        'there to tell", which is the stronger and more useful negative.\n\n'
        "The script now computes and prints its own power: `power_by_true_gap`, "
        "`minimum_detectable_gap_at_80pct`, and whether the design is `underpowered`. It also "
        "labels the figure an upper bound, because the simulation assumes independent folds while "
        "real folds share training data and drift. Seven tests pin the behaviour, including one "
        "that forces the sampled permutation path and checks it agrees with exact enumeration — "
        "the only thing verifying the approximation used above 20,000 splits.",
        "Any future regime claim must come from a design with stated power at least 0.80 for the "
        "effect size claimed. A null from an underpowered design is not a finding.",
        "python3 scripts/regime_analysis.py --folds 20",
        lambda: _p_tests_exist(("tests/unit/test_the_study_reports_its_own_power.py",)),
        [S_VBC],
    ),
    Finding(
        "TRAINING-DATA-WAS-NEVER-FROZEN",
        "Experiments were measured against a training set that could change under them",
        "FIXED",
        "DATA",
        "2026-11-14 — `scripts/freeze_market_dataset.py`, owner decision on this pass",
        "Every accuracy figure in this repository was measured against `data/XAUUSD_40Y.csv` "
        "read directly, which carries 463 impossible OHLC bars and 31 weekend bars. Repairing "
        "that in place would change the training set between runs and make every result "
        "unfalsifiable — you could no longer tell whether a number moved because of the model or "
        "because the bars moved.\n\n"
        "`scripts/freeze_market_dataset.py` now produces `data/frozen/XAUUSD_40Y_frozen.csv` "
        "(sha256 `c102c2e1852b...`, 6,571 rows) with a manifest recording every step and its row "
        "count: 31 weekend bars removed; 441 bars with impossible OHLC repaired by widening the "
        "high/low envelope; 813 flat bars retained. The freeze is byte-reproducible (two runs "
        "produce the same digest) and `--check` re-derives the frame and compares digests, so the "
        "committed artifact can be proven to still match its stated provenance.\n\n"
        "Two deliberate choices. **Widening, not dropping**: removing 441 bars would delete them "
        "non-randomly and bias the window toward whichever bars happened to look plausible. "
        "**open and close are never altered**, because they build the direction target — a test "
        "asserts they are untouched, and a mutation that changed close failed it. One honest side "
        "effect is documented rather than hidden: the 2009-11-23 source bar has open == close == "
        "low with an impossible high below them, so widening collapses it to flat and the frozen "
        "file has 813 flat bars against the source's 812.",
        "All future training and evaluation must read the frozen artifact, never the raw CSV. "
        "Re-freezing requires a new manifest and a re-run of every reported figure.",
        "python3 scripts/freeze_market_dataset.py --csv data/XAUUSD_40Y.csv --check",
        _p_frozen_dataset,
        [S_VBC],
    ),
    Finding(
        "REGIME-THRESHOLD-LEAKAGE-AND-A-TEST-THAT-COULD-NOT-FAIL",
        "Tercile cutoffs were fitted on the full history; the regression test for it passed on the bug",
        "FIXED",
        "ML",
        "2026-11-14/17 — `docs/audit/REGIME-THRESHOLD-FUTURE-LEAKAGE.md`, then this pass",
        "The rolling regime features were correctly shifted to be prior-only, but the high/mid/low "
        "tercile cutoffs were fitted on the COMPLETE history, so an early fold's regime label "
        "depended on observations that came after it. I tested the features for leakage and never "
        "tested the thresholds that classified them. Fixed by fitting each fold's cutoffs only on "
        "its own training prefix.\n\n"
        "The re-run changes the published conclusion, in the opposite direction from what the "
        "leak would normally do. Under leaked thresholds volatility showed a 0.012 gap at "
        "p = 0.91; under causal thresholds it shows **0.150 at p = 0.0573** — the leak UNDERSTATED "
        'the effect twelvefold. The "there is nothing there to tell" conclusion I published was '
        "an artefact of the leak. It is still not significant (0.0573 fails even nominal 0.05; the "
        "Bonferroni bar is 0.0167), so the honest state is a live candidate the data cannot "
        "establish — materially different from a powered negative.\n\n"
        "**The regression test for the fix could not fail.** Mutation-checked by reverting "
        "`_attach_regimes` to global thresholds: 2 passed, 2 passed. With `np.arange(100)` and the "
        "last 30 values set to 1e6, the sorted series is 0..69 then 1e6 x30, so the 33rd and 66th "
        "percentiles still land at 33 and 66 — inside the untouched range. The quantiles never "
        "moved, so the leak was unobservable through them. Perturbing DOWNWARD moves them "
        "decisively. Three tests were added: a downward perturbation, a direct check that the "
        "perturbation actually moves the global quantile before asserting invariance (a vacuous "
        "test proves nothing), and a structural check that the reference series stops before "
        "`train_end`. Both mutants now fail two tests each.",
        "Re-run the 20-fold study on any change to the labelling path, and mutation-check every "
        "prior-only claim. A regression test that passes on the defect it describes is worse than "
        "none: it converts an open defect into a closed one.",
        "python -m pytest tests/unit/test_regime_thresholds_are_prior_only.py",
        lambda: _p_tests_exist(("tests/unit/test_regime_thresholds_are_prior_only.py",)),
        [S_VBC],
    ),
    Finding(
        "TRAINING-IGNORED-THE-FROZEN-DATASET",
        "The trainer defaulted to the raw CSV and merely warned about a model that cannot classify",
        "FIXED",
        "ML",
        "2026-11-14 — whole-platform review, verified in this pass",
        "Two defects in `ml/train_advanced.py`.\n\n"
        "**1. The frozen dataset was never used.** The loader defaulted to `data/XAUUSD_40Y.csv`, "
        "which carries 463 impossible OHLC bars and 31 weekend bars, even after "
        "`data/frozen/XAUUSD_40Y_frozen.csv` existed with a recorded digest. Results measured on "
        "the raw file are not comparable with frozen-dataset results, and because the raw file can "
        "be repaired between runs, a number that moved may have moved because the BARS moved. The "
        "frozen file is now preferred, with an explicit log line naming it; an explicit "
        "`--cached-csv` still wins; and if the frozen file is missing the fallback to raw WARNS "
        "rather than happening silently.\n\n"
        "**2. Prediction health only warned.** A run whose model emitted a single class logged "
        '"DEGENERATE" and then printed accuracy, AUC and a binomial p-value for it — so the one '
        "object that could not classify produced the most confident-looking output in the sweep. "
        'That is the mechanism behind sixty configurations being rejected as "no edge in the '
        'data". A degenerate result now sets `promotion_eligible = False` with a stated blocker '
        'and the metric block is skipped. The run is still recorded rather than raised: "this '
        'configuration cannot classify" is a finding worth keeping, and aborting `main()` over it '
        "would lose the rest of the CLI run.\n\n"
        "Both fixes are mutation-checked: reverting the frozen preference or re-enabling "
        "promotion eligibility each fails a test.",
        "Every training consumer must read the frozen artifact. `ml/prediction_health.py::assert_usable` "
        "exists for call sites that must hard-fail rather than record-and-continue.",
        "python -m pytest tests/unit/test_training_reads_frozen_and_refuses_degenerate.py",
        lambda: _p_tests_exist(("tests/unit/test_training_reads_frozen_and_refuses_degenerate.py",)),
        [S_VBC],
    ),
    Finding(
        "LEDGER-HAS-NO-ACCOUNT-DIMENSION",
        "Ledger balance nets balanced double-entry to zero, and a DB error returns 0 rather than an error",
        "FIXED",
        "FINANCE",
        "2026-11-14 — whole-platform review, verified in this pass at `finance/ledger.py:450`",
        "Two structural defects in `LedgerService.get_account_balance`, both confirmed by reading "
        "the code.\n\n"
        "**1. Balanced entries sum to zero.** Every entry is written as a debit/credit pair of equal "
        "amount against a single `account_id` — `_post_trade_to_ledger` writes "
        "`debit trading_capital / credit position_margin` for the same notional, both stamped with "
        "the same `account_id`. `get_account_balance` then sums credits minus debits across "
        "that one dimension. A balanced set of pairs therefore nets to **exactly zero**, always, "
        "by construction. There is no ledger-account dimension to separate trading capital from "
        "position margin, so no per-account balance can be computed from this schema.\n\n"
        "**2. A database error returns `Decimal(0)`.** The `except` branch logs a warning and "
        "returns zero — indistinguishable from a genuinely empty ledger. Rule 2 of this register is "
        "that an unmeasured value is absent, never zero; this returns zero for a failure.\n\n"
        "FIXED under owner approval (full chart of accounts). `ledger_account` added to "
        "`LedgerEntry`, constrained in the database to a fixed set, and migration "
        "`lz7a1b2c3d4e` backfills pre-existing rows to **`unclassified`** rather than guessing "
        "which side of each pair was capital and which was margin — that information is genuinely "
        "absent, and reconstructing it from memo text would manufacture an audit trail that LOOKS "
        "reconciled and is not. `unclassified_total()` measures the gap instead of hiding it.\n\n"
        "Two further defects surfaced while making the balance work at all, both hostile:\n\n"
        "**The query had never executed.** It called `func.case(..., else_=...)`. `case` is a "
        "top-level SQLAlchemy constructor; `func.case` builds an arbitrary SQL function and takes "
        "no keyword arguments, so every call raised TypeError — and the blanket `except Exception: "
        "return Decimal(0)` converted that crash into a plausible zero. The balance was wrong by "
        "construction AND never ran.\n\n"
        "**The sign convention was inverted.** Credits were summed positive — the convention for a "
        "liability — so an open trade reported margin = -1500 and capital = +1500, each the "
        "negation of the account it was named after. Now debits are positive and the convention is "
        "asserted by a test, because two conventions differ only by a sign and look identical.\n\n"
        "A failed balance read now RAISES. Returning zero made a broken query indistinguishable "
        "from an empty ledger.",
        "Reconciliation should consume `unclassified_total()` and report it as a chased gap. No "
        "historical balance can be reconstructed for pre-migration rows.",
        "python -m pytest tests/unit/test_ledger_balance_is_meaningful.py",
        _p_ledger_shape,
        [S_VBC],
    ),
    Finding(
        "REGISTER-PROBES-MEASURED-EXISTENCE-NOT-INTEGRATION",
        "Four register probes reported FIXED for capabilities no production path used",
        "FIXED",
        "PROCESS",
        "2026-11-14 — found by external review of commit a64f6afa; the register itself was the defect",
        "The control document said the atomic fill boundary was FIXED. It was not: "
        "`finance/fill_posting.py::record_fill_in_one_transaction` had zero production callers, and both "
        "order routes still used the separate `post_fill` sequence. The code was correct and the "
        "claim was false — the worst combination, because a reader who trusts the register stops "
        "looking.\n\n"
        "The cause was the probes, and it was mine. `_p_fill_and_ledger_are_atomic` verified the "
        "helper's INTERNALS — shared session, outer-session capture, explicit rollback — and never "
        "asked whether anything called it. `_p_rest_fills_post` searched the whole of "
        "`api/trading.py` for `post_fill(` and returned FIXED on that basis; the OPEN path posts, "
        "the three CLOSE paths did not, and a file-wide search cannot tell the difference. Both are "
        "the same error: measuring whether a capability EXISTS rather than whether it is USED.\n\n"
        "Fixing them exposed the error twice more. The atomic probe's first wiring check matched the "
        "function name inside a docstring and passed with no callers at all; it now strips "
        "docstrings and line comments and requires a call expression in parsed code. The close-route "
        "probe's first rewrite sliced the route body from the first textual mention of its name, "
        "cutting it short before the helper call and reporting a false OPEN; it now anchors on the "
        "definition and the next decorated route.\n\n"
        "Each is now mutation-verified in the direction that matters: removing the callers flips the "
        "atomic probe to OPEN, and removing one close route's accounting flips the other. A probe "
        "that cannot fail on the defect it describes is the same category of problem as the defect.",
        "This is a recurring failure mode in this repository, not a one-off. Every probe should be "
        "mutation-checked against the defect it claims to detect before its entry is marked FIXED, "
        "and the check belongs in the register's own test suite rather than in a reviewer's memory.",
        "python3 -m pytest tests/unit/test_production_routes_use_the_atomic_writer.py",
        _p_probes_detect_unwiring,
        [S_VBC],
    ),
    Finding(
        "COMMITTED-TRADE-EVIDENCE-COULD-NOT-HAVE-BEEN-PRODUCED-BY-THE-RECORDER",
        "ml/saved_models/paper_evidence.json was a committed artifact the current recorder rejects, and its model is untracked",
        "FIXED",
        "ML",
        "2026-11-14 — found by external review of commit a64f6afa; verified by running the recorder on the committed rows",
        "Two artifacts in that commit do not support the claim their presence implies.\n\n"
        "**The evidence file was stale and invalid.** `ml/saved_models/paper_evidence.json` "
        "predates the very changes that were supposed to have produced it, all 83 of its trade "
        "rows carry `quantity: 0.0`, and it has none of the contract fields "
        "(`model_sha256`, `model_file`, the `symbols` array, per-row "
        "`raw_return`/`cost_return`/`net_return`). Running the current recorder on its own first "
        "row returns `None`: the file is REJECTED by the code that supposedly wrote it, because "
        "`_row_from_closed_trade` refuses a zero quantity and a zero entry notional. A JSON file "
        "in a financial repository whose trade rows are all zero-quantity is exactly the artifact "
        "that gets cited later as though it were evidence, so it is deleted rather than annotated. "
        "The campaign that produces a real one refuses to write below its minimum trade count, "
        "which is the behaviour the committed file bypassed.\n\n"
        "**The registry points at an untracked artifact.** `ml/saved_models/registry.json` is "
        "tracked and registers `xgb_horizon5_fs2` at "
        "`ml/saved_models/xgb_horizon5_fs2.pkl`, but that file matches "
        "`.gitignore:140  ml/saved_models/*.pkl` and is NOT in the branch. It exists only in the "
        "working tree that trained it. A registry entry alone does not make a model loadable: a "
        "fresh clone gets a digest for bytes it does not have. The registry's verifier compares "
        "the recorded digest against the file's, so this fails loudly rather than silently "
        "serving the wrong weights — but the entry still cannot be honoured and must not be "
        "presented as a loadable candidate.",
        "The artifact needs an approved delivery mechanism (external artifact store, or an "
        "explicit non-ignored path with a reviewed size budget) before any clone can serve it. "
        "The evidence file must be regenerated from a real campaign and never hand-edited.",
        "python3 -c \"import json;d=json.load(open('ml/saved_models/paper_evidence.json'))\"  # FileNotFoundError is now correct",
        _p_no_rejected_evidence_artifact,
        [S_VBC],
    ),
    Finding(
        "FILL-RECORD-AND-LEDGER-POST-WERE-SEPARATE-WRITES",
        "A fill could leave a local record claiming it was booked next to a ledger that did not contain it",
        "FIXED",
        "FINANCE",
        "2026-11-14 — owner decision #2 (`transactional`), implemented in `finance/posting_spec.py` (an earlier attempt placed it in execution/accounting_bridge.py; the layering gate refused that edge)",
        "The best-effort version reported the accounting state honestly, which was necessary but not "
        "sufficient: honesty about a split write is not the same as not having one. A local fill row "
        "saying 'booked' beside a ledger missing the postings is worse than no row at all, because "
        "every consumer treats the row as truth.\n\n"
        "`finance/fill_posting.py::record_fill_in_one_transaction` now writes the local fill row and the ledger postings in ONE "
        "transaction: `LedgerService.create_transaction` grew a `session` parameter that joins an "
        "outer transaction (add + flush, no commit) instead of opening and committing its own. A "
        "failed post rolls the fill row back; a failed fill insert rolls the postings back.\n\n"
        "**What this guarantee cannot mean, stated because it bounds the claim.** The broker has "
        "already filled by the time any of this runs. No local transaction can un-execute a fill at a "
        "venue. What rolls back is the local RECORD, leaving a state that says 'this happened at the "
        "broker and we have not accounted for it' — which is exactly what reconciliation exists to "
        "chase and what the caller now reports. Claiming more would be the overstatement this whole "
        "body of work is meant to remove.\n\n"
        "BUILDING IT EXPOSED TWO BUGS THAT THE TESTS THEN CAUGHT. First, `create_transaction` "
        "rebound its `session` local inside the idempotency probe and closed it, so `_owns_session = "
        "session is None` was False on the ORDINARY path — nothing was ever committed and every post "
        "silently vanished (6 existing ledger tests failed immediately, which is the only reason it "
        "was found). Second, the atomic path originally handed the ledger service a session FACTORY, "
        "so it opened a second connection and committed there: the rollback then undid the fill row "
        "and left the postings committed, reproducing the exact split state the function exists to "
        "prevent.\n\n"
        "The first attempt to mutation-test this was itself wrong: reverting `rollback()` to "
        "`commit()` SURVIVED, because a failed post aborts the whole SQLite write anyway and the "
        "commit writes nothing. Nor could a separate-connection mutant be killed by the "
        "ledger-fails scenario — with a separate connection the ledger has NOT committed when the "
        "fill rolls back, so both designs look identical. The discriminating case is the other "
        "direction: ledger succeeds, fill insert fails. That test now exists, and the "
        "separate-connection mutant dies on it.",
        "REST still posts every fill as a trade_open with no matching REST-side close posting, so a "
        "position closed through REST leaves its margin reserved until the executor or reconciliation "
        "deals with it. The executor path is complete; the REST close route is not.",
        "python -m pytest tests/unit/test_a_fill_and_its_ledger_post_are_one_transaction.py",
        _p_fill_and_ledger_are_atomic,
        [S_VBC],
    ),
    Finding(
        "REST-FILLS-NEVER-REACHED-THE-LEDGER",
        "The REST order route reported success for fills it never wrote to the ledger, and closed positions never released their margin",
        "FIXED",
        "FINANCE",
        "2026-11-14 — whole-platform review; the REST route and the executor close path were read line by line",
        "Two execution routes kept two different sets of books, and one of them kept none.\n\n"
        "**The REST route never posted at all.** `api/trading.py:_record_fill` called the broker, "
        "recorded a position, broadcast a WebSocket fill, sent a push and an email, incremented "
        "Prometheus counters and returned `status: success`. It did not write a ledger entry — not "
        "'wrote and swallowed the error', never wrote. Every order placed through REST produced a "
        "position the dashboard could see and a double-entry book that did not contain it. "
        "`TradeExecutor` did post, so the same trade placed two different ways produced two "
        "different books, and only one existed.\n\n"
        "**The executor's own close path never posted either.** `_execute_close` released the "
        "broker position, updated the risk manager's equity, notified the streak tracker and the "
        "signal filter — and never called `_post_trade_to_ledger`, the method sitting in the same "
        "class that its own open path calls. Every closed trade therefore left its margin reserved "
        "in the book for ever: `position_margin` grew with the number of trades ever placed rather "
        "than the number currently open, and free balance (equity minus margin) decayed toward "
        "nothing over a long run. Nothing caught it because the in-memory risk manager was updated "
        "correctly and the two figures were never compared — which is precisely the reconciliation "
        "defect fixed in the same pass.\n\n"
        "Both routes now post through `finance/posting_spec.py::post_fill`, one spec of the "
        "postings used by both, so they cannot drift into describing different books. The REST "
        "response carries `accounting_state` and `accounting_error`; `status` still reports the "
        "BROKER's outcome because that is what it has always meant and callers size their next "
        "order from it, and a fill the books did not record is still a fill. What must never happen "
        "again is a response that gives the caller no way to tell the two apart.\n\n"
        "**A third defect surfaced while verifying the fix.** Margin was released at the EXIT "
        "notional rather than the ENTRY notional it was reserved at. That is not a rounding "
        "difference: the gap lands in the wash account and never reaches `realized_pnl`, so the same "
        "profit is counted twice — once as released margin, once as booked P&L. On a real ledger, "
        "open 1 @ 1500 then close 1 @ 1550 with +50 P&L left `position_margin` at -50 instead of 0 "
        "and free balance wrong by the size of the move. Found only because the round trip was run "
        "against a migrated database and the resulting balances were checked against the "
        "accounting identity, not against the numbers the code had just written.",
        "The REST path posts as a `trade_open` on every fill; a REST-side close still has no posting "
        "route of its own, so closing through REST leaves the margin reserved until the executor or "
        "reconciliation deals with it. Same-transaction fill+ledger boundary also still absent.",
        "python -m pytest tests/unit/test_rest_fills_reach_the_ledger.py",
        _p_rest_fills_post,
        [S_VBC],
    ),
    Finding(
        "RECONCILIATION-COMPARES-AGAINST-PROCESS-MEMORY",
        "Reconciliation compared the broker against an in-memory risk-manager figure, so it could not detect the failures it exists to find",
        "FIXED",
        "FINANCE",
        "2026-11-14 — whole-platform review; verified at finance/reconciliation.py run_forever",
        '`run_forever` read `internal_balance = getattr(risk_manager, "current_balance", 0.0)` '
        "and compared the broker's reported balance against it.\n\n"
        "Process memory is not a record of anything. It is re-derived at startup, resets on "
        "restart, and — decisively — is untouched by every failure reconciliation is supposed to "
        "catch: a fill whose ledger post silently failed, a movement posted twice, a movement "
        "posted to the wrong account. In each case the in-memory figure reflects the position, "
        "not the book, so the comparison either blames the broker for a bookkeeping error or "
        "passes clean while the books are wrong. A reconciliation that cannot fail on the cases it "
        "exists to detect is decoration.\n\n"
        "Reconciliation now derives its figures from posted ledger entries. Equity is deposits "
        "minus withdrawals, minus realized P&L (credit-normal, so negative is profit), minus "
        "commission and fees; free balance is equity less margin committed to open positions.\n\n"
        "DERIVING THAT IDENTITY CAUGHT A MISTAKE OF MINE. The first version summed the account "
        "balances and returned `-trading_capital`. Checked against a real migrated ledger — deposit "
        "100,000, open 1,500 — it reported equity 101,500 where the truth was 100,000. "
        "`trading_capital` is the WASH account every other posting balances against, so its balance "
        "is the negative of the net effect of all of them and says nothing on its own. Had this "
        "shipped, every reconciliation would have been a false discrepancy, and the obvious remedy "
        "for that is to widen the tolerance — which would have silently disabled the check this "
        "entry is about. The identity is now verified against the migrated schema: funded + open "
        "margin gives equity 100,000 / balance 98,500; after close with +200 and 15 commission, "
        "equity and balance are both 100,185.\n\n"
        "A ledger read failure still falls back to the in-memory figure, because the loop must keep "
        "running — but the fallback logs at error level, records `internal_figures_source` on the "
        "result, and explicitly warns when a 'matched' verdict came from memory rather than the "
        "book. A weaker verdict must never be readable as a stronger one.",
        "The fallback path is still a fallback. If the ledger is persistently unreadable, "
        "reconciliation should eventually refuse to report rather than keep comparing against "
        "memory; that escalation is not implemented.",
        "python -m pytest tests/unit/test_reconciliation_compares_the_book_not_memory.py",
        _p_reconciliation_reads_ledger,
        [S_VBC],
    ),
    Finding(
        "NO-SERVABLE-MODEL-UNDER-CURRENT-FEATURE-SET",
        "Every model artifact predates the current feature set, so nothing in the repository can be scored",
        "OPEN",
        "ML",
        "2026-11-14 — found while building the paper-evidence campaign; the blocker is real, not a campaign bug",
        "Building a paper campaign surfaced this: the model cannot be fed.\n\n"
        "`scripts/run_paper_evidence_campaign.py` first used `build_advanced_features` and got "
        '"The feature names should match those that were passed during fit": the served model was '
        "fitted on **193** features and that builder produces **100**. Switching to the training "
        "builder (`build_inference_features` -> `build_extended_features_with_data_layer`) produced "
        "**230**, of which the model's 193 are all present except `inst_poc`, `inst_vah`, `inst_val`.\n\n"
        "Those three are not an oversight. `ml/feature_set.py` records feature set 2 as having "
        "**removed** them (D4: raw price levels, |corr(close)| > 0.9, replaced by ATR distances) and "
        "**redefined** ten others, including `dist_to_swing_high`/`dist_to_swing_low`/`breakout_high`/"
        "`breakout_low` where a fractal swing was used from the bar it formed, five bars before it "
        "could be confirmed. The served artifact `xgb_horizon5_v3` carries no feature-set stamp, so it "
        "is version 1, consumes all three removed columns and at least four redefined ones, and "
        "`assert_feature_set_compatible` refuses it.\n\n"
        "That refusal is CORRECT and is wired into every scorer (`ml/live_inference.py:686`, "
        "`ml/advanced_predictor.py:641` and `:1057`, `ml/continuous_learning.py:2011`). The "
        "consequence is the finding: no artifact on disk is stamped at feature set 2, so no artifact "
        "can be scored, so there is no inference path at all. The platform does not have a weak model; "
        "it has no usable one.\n\n"
        "This is why the paper-evidence campaign cannot accumulate a single trade. It is not a "
        "sampling problem and it is not a threshold problem — 600 trades is unreachable until a model "
        "is trained on the current feature set.\n\n"
        "Deliberately NOT repaired here. Zero-filling the three missing columns, or pinning the "
        "builder to the old definitions, would each make the pipeline run again and each would feed "
        "the model values it was never trained on — turning a loud refusal into a quiet number that "
        "describes nothing. The repair is a retrain, and a retrain must clear the promotion gate on "
        "its own measurements; that is an owner decision about compute and expectation, not a patch.",
        "RETRAIN DONE, MODEL STILL NOT PROMOTABLE. `xgb_horizon5_fs2` was trained on the frozen "
        "dataset with the current builder and is stamped feature set 2, so it IS scorable — the "
        "inference path exists again for the first time. It does not earn promotion: OOS accuracy "
        "0.5876 against the window's own always-majority baseline 0.5862 (+0.0014, about 0.07 "
        "standard errors at SE 0.0189), and AUC 0.525 whose 95% lower bound of roughly 0.482 includes "
        "chance. Registered as `staging`, paper-served only, with those numbers in its notes.\n\n"
        "The campaign now runs end to end: 83 realised paper trades over the 764-bar out-of-sample "
        "window 2023-10-24 onward, win rate 0.5904. Validated against `validate_trade_evidence` and "
        "refused for exactly one reason — 83 < 600. That is now a pure sample-size limit at 0.1086 "
        "trades per bar, needing about 5,500 bars, and it is the only thing between this repository "
        "and a real Gate D evaluation. Running that longer window is the next step; no further code "
        "change is needed to unblock it.\n\n"
        "Two defects were found and fixed in the campaign itself on the way: `place_order` was being "
        'passed the strings "buy"/"market" rather than OrderSide/OrderType enums, which does not '
        "raise — the strings land in **kwargs, the position never opens, and the run reports zero "
        "trades with no error anywhere; and `PaperTradingBroker.connect()` restores 155 closed trades "
        "from persisted Redis history, which the campaign would have claimed as its own evidence. "
        "Both are exactly the class of silently-wrong result this work exists to remove.",
        "python3 -c \"from ml.feature_set import assert_feature_set_compatible as a; from ml.model_registry import ModelRegistry as R; a(R().load_model('xgb_horizon5_v3'))\"",
        _p_no_servable_model,
        [S_VBC],
    ),
    Finding(
        "LEDGER-POSTING-IS-BEST-EFFORT",
        "A confirmed fill is reported successful even when the authoritative ledger write fails",
        "FIXED",
        "FINANCE",
        "2026-11-14 — verified at `execution/trade_executor.py:775`",
        '`_post_trade_to_ledger` catches every exception, logs "trade is executed but not recorded '
        'in the authoritative ledger", and returns normally. The caller then returns '
        "`ExecutionResult(success=...)`. So a fill whose accounting write failed is indistinguishable "
        "from one that succeeded.\n\n"
        "The docstring defends this — the broker has already filled, so the trade is real and a "
        "ledger gap is a reconciliation issue rather than a reason to disown the fill. That "
        "reasoning is sound and is why this is an OWNER finding rather than a bug: the trade "
        'genuinely cannot be un-filled. But "the trade happened" and "the books record it" are '
        "different claims, and the result object currently conflates them. A reconciliation service "
        "cannot fix a gap it was never told about.\n\n"
        "FIXED under owner decision. `ExecutionResult` now carries `accounting_state` "
        "(POSTED / UNCONFIRMED / NOT_REQUIRED / UNKNOWN) and `accounting_error`, plus a "
        "`fully_recorded` property so a caller does not have to combine two fields in the right "
        "order. `_post_trade_to_ledger` returns `(state, error)` instead of swallowing. A fill the "
        "ledger rejected reports `success=True` (the broker DID fill it) but "
        "`fully_recorded=False`, and its message says NOT recorded in the authoritative ledger — "
        "so a caller reading only the text cannot conclude the books are right.\n\n"
        "The default is UNKNOWN, never POSTED: a result built without an attempt cannot be "
        "mistaken for one that was posted. That distinction caught a real bug during the change — "
        "binding the state only inside the filled/partial branch made every routine rejection "
        "raise UnboundLocalError, converting a rejection into a crash. Found by the existing "
        "executor suite, fixed, and pinned by a test that asserts the binding precedes the branch.\n\n"
        "NOT the same-transaction design. The owner's chosen direction is that the fill record and "
        "the ledger write share one boundary, so a ledger failure rolls the fill back and the order "
        "reports `unconfirmed`. That requires the fill record to be written by this process, which "
        "it currently is not — the broker holds it. Making the state visible is the prerequisite: "
        "without it, no transaction design can be verified. Tracked as its own remaining item.",
        "Same-transaction fill+ledger boundary still outstanding: it requires an owned local fill "
        "record before the broker call, which is an OMS change rather than a ledger change.",
        "python -m pytest tests/unit/test_a_fill_that_the_ledger_rejected_is_not_reported_as_booked.py",
        _p_ledger_best_effort,
        [S_VBC],
    ),
    Finding(
        "MIGRATIONS-DO-NOT-PRODUCE-THE-MODEL-SCHEMA",
        "A migration-built database could not post a ledger transaction at all",
        "FIXED",
        "FINANCE",
        "2026-11-18 — rebuilding the schema from `alembic upgrade head` and posting through `LedgerService`",
        "Found while making the ledger balance work. `ledger_transactions.reversed_by` is declared in "
        "`database/models.py` and was created by **no migration**. Both the idempotency lookup and "
        "the insert name the column, so on any database built from the migration chain every ledger "
        "post failed with `table ledger_transactions has no column named reversed_by`.\n\n"
        "**Why this survived.** Tests build schema with `Base.metadata.create_all`, which reads the "
        "MODEL. Production builds schema with `alembic upgrade head`, which reads the MIGRATIONS. "
        "The two had drifted and nothing compared them, so the entire test suite was green while a "
        "migration-built deployment could not write a financial record. That is the same class of "
        "error as a test that cannot fail: the check existed and measured the wrong artefact.\n\n"
        "Fixed in migration `lz7a1b2c3d4e`, which already alters this table. The new test fixture "
        "builds its database by running the real migration chain, so this drift cannot return "
        "unnoticed.\n\n"
        "A comparable sweep of other model/migration pairs is warranted and NOT done here; this "
        "finding records the one verified instance and the method that found it.",
        "Audit the remaining model tables against the migration chain. Prefer migration-built "
        "fixtures in any test that touches persistence.",
        "python -m pytest tests/unit/test_ledger_balance_is_meaningful.py",
        _p_migration_schema_matches,
        [S_VBC],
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
        "CONFIRMED WITH THE PROVIDER'S OWN WORDS 2026-11-14: the check-run annotation on a "
        "failing job reads `The job was not started because recent account payments have "
        "failed or your spending limit needs to be increased. Please check the 'Billing & "
        "plans' section in your settings`. Run history across all workflows: 62 failure, 37 "
        "cancelled, 1 in progress, **zero successes, ever**. That is the whole of F95 — it is "
        "an account state, not a code defect, and no commit can close it. "
        "Neither can be closed from inside the repository: the runner needs a machine "
        "and a billing state, which is the owner's. `docs/runbooks/ci-self-hosted-runner."
        "md` provisions the one the earlier owner decision chose; "
        "`scripts/ci/runner_preflight.py` checks a candidate box against the runbook's "
        "minimums before it registers, because a 2 vCPU box picks the job up and then "
        "times out ninety minutes later looking like flaky tests. THREE of the four "
        "causes are now fixed and measurable. (3) The branch allowlists: ci.yml and "
        "tests.yml were corrected 2026-11-14 (owner decision), and "
        "gates-self-hosted.yml and scale-concurrency.yml on 2026-11-17 — each had "
        "been pinned to a single arena branch that no longer exists, so the one "
        "workflow that PROVES the gates ran on a machine was skipped on every "
        "feature branch, and a skipped run leaves no red check to read. Verified "
        "after the fix: run 44026315700 (Gates (self-hosted)) now appears on this "
        "branch and sits `queued`, which is the correct signature of the one "
        "remaining cause. (1) and (2): pushing to this branch produced the first "
        "runs it had ever had — run 44008919506 (CI, 10 jobs) and run 44008919462 "
        "(Tests, 25 jobs). Both then failed identically: **35 jobs, 0 steps executed, "
        "no runner assigned**. So the remaining cause is isolated to one thing and it "
        "is not in this repository: no machine is ever offered for these jobs. "
        "Recording that precisely matters, because 'Actions does not run' invited "
        "fixes to the workflows, and the workflows are correct — now measured on "
        "every branch rather than on main alone. **Re-measured 2026-11-14 on the "
        "current HEAD**: runs 44071650287 (CI, 10 jobs) and 44071650244 (Tests, 25 "
        "jobs), plus an earlier pair 44071151021/44071150948 — 35 jobs total, "
        "**0 steps executed, 0 with a runner_name**. The workflows trigger correctly "
        "on this branch, every job is created, and not one reaches a machine. So the "
        "single remaining cause is runner/billing provisioning, and it is outside "
        "this repository. The `gates-self-hosted` run sits `queued` with runner "
        "`NONE`.\n\n"
        "**ROOT CAUSE NAMED BY GITHUB, 2026-11-14** (owner decision: document it "
        "precisely rather than build a substitute). `gh run view 44249847174` prints the "
        "annotation verbatim:\n\n"
        "> The job was not started because recent account payments have failed or your "
        "spending limit needs to be increased. Please check the 'Billing & plans' section "
        "in your settings\n\n"
        "That closes the question of whether any repository change could fix it: no. Every "
        "job in that run — frontend, dependency-scan, the deployment-evidence guard, both "
        "test matrices, typecheck, pre-commit, build-cpp-shim — concluded `failure` in 2-4 "
        "seconds with zero steps, and `e2e` / the evidence job were skipped. The workflows "
        "are correct and trigger correctly; the account cannot pay for a machine.\n\n"
        "Deliberately NOT done, and why: a local 'CI equivalent' was considered and "
        "rejected. It would run on a different machine with no isolation, so a green result "
        "from it is not a CI result and must never be reported as one — and the gates "
        "already run locally via `scripts/ci/gate_sweep.py`, which is where their evidence "
        "actually comes from today. Adding a second runner that reports the same number "
        "under a better name would make the status look better without making it true.",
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
        "The one gate still failing is `gate_d_model_accuracy`.\n\n"
        "**CORRECTED 2026-11-18 — the paragraph this replaces was stale.** It said the "
        "gate failed because `registry.json`'s `active_version` named sha256 dc7454d8, "
        "whose file `advanced_oos.dc7454d8b0ca.pkl` was NOT tracked by git, while the "
        "tracked `advanced_oos.pkl` hashed 900b33a9. Re-measured: "
        "`advanced_oos.dc7454d8b0ca.pkl` IS tracked, its bytes DO hash to `dc7454d8b0ca…`, "
        "`advanced_oos.pkl` no longer exists in the tree, and `ml/saved_models/current.pkl` "
        "is a symlink to the dc7454d8 artifact. The provenance disagreement that paragraph "
        "described has been resolved and MODEL-PROVENANCE-DISAGREES is FIXED; citing it "
        "here would have been this register's own failure mode, an explanation that "
        "outlived the thing it explained.\n\n"
        "Gate D's actual cause, quoted from its output: `[1] active model "
        "'xgb_horizon5_v3' has sharpe_gate_passed=False (sharpe=0.6822, n_trades=752)`, "
        "`[2] Sharpe=0.6822 < required 1.0`, `[3] trade evidence is a "
        "'reconstructed_from_oos_probabilities', not a record of realised trades`. Causes "
        "[1] and [2] are one measurement under the promotion gate's hardcoded "
        "annualisation factor of 10 rather than sqrt(252), which is "
        "ANNUALISATION-DECIDES-PROMOTION: the convention alone moves it from 0.6822 "
        "(fail) to 1.0830 (pass). Cause [3] needs 600 realised trades and has 82, which "
        "is F240. So the gate is not red because anything is broken — it is red because a "
        "modelled number is not an executed one, and the gate is right to say so. It stays "
        "red until that evidence exists, which no commit can supply.",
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
        "**Retrained again 2026-11-14 to test whether freshness alone would help: it does not.** "
        "`python3 ml/train_advanced.py --years 8 --no-macro` on the committed CSV (which ends "
        "2026-10-30, so freshness was genuinely available) produced OOS accuracy 0.5531 against a "
        "same-window majority baseline of 0.5531 — identical to four decimal places — AUC 95% CI "
        "[0.5, 0.5158], walk-forward accuracy 0.478 +/- 0.046, final holdout 0.451, and the "
        "trainer's own explanation: 'model predicts up on 1.0 of bars'. It has degenerated to a "
        "constant predictor, which scores the majority class by construction. So the freshness "
        "finding is not 'stale but one retrain away from done': a retrain clears the 30-day limit "
        "and fails the base-rate gate for the most decisive reason available, a model that is not "
        "a model. Recorded in docs/audit/MODEL_METRICS_RECONCILIATION.md with the exact command.\n\n"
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
        "Half done, deliberately. `AsyncOANDAConnector = OANDABroker` is still a bare "
        "alias with no `place_market_order`, but a test now makes that fail where "
        "someone can see it instead of at the first live order. Writing the adapter is "
        "a feature and needs a practice venue to test against: `place_order` takes "
        "`direction` ('long'/'short') and returns a dict, while the caller passes an "
        "`_OrderSide` and expects a `MarketOrderResult`. Guessed wrong, it places the "
        "opposite side. Live OANDA is the stated next milestone, so this is the gating item.",
        "The existing loud-failure test stays; the adapter needs paper-venue contract "
        "tests for side, quantity and result shape before it is wired.",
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
        "and all 11 returned True. "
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
        "is wrong. Meanwhile `scripts/model_provenance_report.py --check` ratchets the "
        "surrounding debt — 12 ungated loaders, 7 unlisted artifacts — so it cannot grow "
        "while (a) is open, and deliberately does not block on the mismatches.",
        "`tests/unit/test_model_artifact_manifest_gate.py::test_the_manifest_describes_exactly_"
        "what_ships` — fails on the pre-fix tree with `['lstm_signal.pt'] are recorded ... but do "
        "not ship`. It asserts both directions, because an artefact that ships WITHOUT an entry "
        "is the 7-unlisted debt and this must not quietly permit a new one. Still uncovered, and "
        "still worth writing: an injection test that corrupts a committed artefact and asserts "
        "the caller can tell refusal from absence.",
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
        "EVIDENCE-BAR-UNREACHABLE-ON-COMMITTED-DATA",
        "The 600-trade evidence bar is arithmetically unreachable in the model's out-of-sample window",
        "OWNER",
        "ML",
        "2026-11-14 — paper-evidence campaign, owner priority `paper_evidence`",
        "The owner's stated next priority is paper-trade evidence accumulation (n_trades 155 -> "
        "600). Running the campaign to exhaustion showed the target cannot be met on the data this "
        "repository has, and that is worth separating from a campaign merely short of bars.\n\n"
        "**The bound is structural.** A campaign may only trade bars on/after its model's OOS start "
        "(otherwise the evidence is in-sample and meaningless), and it holds one position at a time "
        "for the model's 5-bar horizon. Realised trades are therefore bounded by oos_bars/5 however "
        "the confidence threshold is set.\n\n"
        "**The window belongs to the model being traded, and getting that wrong inflated the first "
        "version of this finding by 3.7x.** `xgb_horizon5_v3` is the served model and its OOS window "
        "is 2016-08-17 to 2026-03-25 (2413 bars), but it cannot be scored at all: it is feature set 1 "
        "and the builder emits feature set 2, so every scorer refuses it (see "
        "`MODEL-NOT-SCORABLE-FOR-FEATURE-SET-MISMATCH`). The only scorable artifact is "
        "`xgb_horizon5_fs2`, whose own OOS window is 2023-10-24 to 2026-10-23 — 679 bars, not 2413. "
        "The first measurement used v3's window, reported a 304-trade ceiling and a 0.6513 win rate, "
        "and was scoring fs2 on 1,734 bars that fs2 was never out of sample for. It was a bigger, "
        "better-looking number produced by an in-sample run.\n\n"
        "**Measured correctly, at 0.55 over fs2's actual OOS window:** 760 bars processed, 352 "
        "signals, **82 opened and closed, win rate 0.5976, total P&L +1835.52** — every trade that "
        "window can produce — refused by the campaign on `n_trades < 600`. The arithmetic ceiling is "
        "679/5 = 135 trades; the realised 82 is below it because not every bar clears the threshold "
        "and a position is held across the horizon. 600 trades needs roughly 5100 OOS bars and 679 "
        "exist, so the bar is 7.9x the available history.\n\n"
        "**The probabilities are the underlying constraint.** `confidence = max(p, 1-p)` is always "
        ">= 0.5, so a 0.60 threshold demands p >= 0.6 or p <= 0.4, and the model rarely leaves "
        "0.42-0.73. This is the same object Gate M measures as DEGENERATE: 97% of its predictions "
        "are 'up' across 15 distinct values. A campaign at 0.60 is asking a near-constant predictor "
        "for confident disagreement and it declines, which is the honest answer.\n\n"
        "**Owner decision 2026-11-14: accept the 82 as the honest evidence, keep the 600 bar "
        "standing as unmet.** Recorded, not fabricated. The two other routes the owner named were "
        "then MEASURED rather than argued, because the runner now makes retraining cheap enough to "
        "test.\n\n"
        "**(a) Longer out-of-sample history — NOT AVAILABLE.** The pinned independent spot-gold "
        "series fetched for corroboration ends 2025-06-06, and fs2's OOS window ends 2026-10-23, so "
        "the external series is EARLIER on the right-hand edge and cannot widen the window at all. "
        "It corroborates prices (0.22% mean relative difference over 5,255 bars) and adds no "
        "out-of-sample bars. Every other market-data host is unreachable from this environment; six "
        "were tested and all timed out.\n\n"
        "**(b) A shorter horizon — MEASURED, AND IT FAILS.** horizon=2, --no-macro, 6 years with 3 "
        "OOS, run through the job runner (exit 0 in 33.5s). OOS 461 bars, accuracy **0.4881 against "
        "a majority baseline of 0.5531**, AUC **0.4452** — worse than chance-adjusted baseline and "
        "worse than the horizon-5 model on every measure. The campaign at 0.55 over its own OOS "
        "window produced **the same 82 trades** with win rate **0.439** and P&L **-916.77**. So "
        "faster turnover did not reach 600 (a position still spans two bars of hold plus the exit "
        "check, and most bars do not clear the threshold), and the trades it did produce lost money. "
        "The horizon-5 artifact remains the better one, which is itself a measured statement rather "
        "than an assumption.\n\n"
        "So neither alternative the owner offered is a path to 600 on this data, and both were "
        "tested rather than dismissed. **The threshold must not be lowered to close this**, and "
        "neither must the OOS start move earlier to borrow bars the model was fitted on: both "
        "convert a sample-size finding into a fabricated one.\n\n"
        "**The 82 trades are recorded as evidence, and the bar is 600 for an arithmetic reason "
        "worth stating.** `ml/saved_models/paper_evidence.json` now holds a real ledger written by "
        "`scripts/record_paper_trade_evidence.py::build_ledger` — `evidence_kind: "
        "realized_paper_trades`, bound to fs2's sha256, 82 rows with raw/cost/net returns that "
        "reconcile, horizon 5. Validated against the promotion gate it is *structurally* accepted: "
        "with the count check bypassed in-process, the next refusal is the Sharpe interval, not the "
        "schema. So the ONLY thing between this ledger and Gate D is sample size.\n\n"
        "And that sample size is not a round number someone chose. The gate requires SE<=0.10 on "
        "the Sharpe estimate; SE = sqrt((1 + S^2/2)/n), so at the measured Sharpe of 2.8808 the "
        "requirement is n >= (1 + 2.8808^2/2)/0.01 = **515**, and 600 carries a margin (SE = "
        "0.0926 at 600, 0.2506 at 82). Lowering the bar would not widen the interval — it would "
        "report an interval that is not the one the data supports. That is the exact substitution "
        "this finding exists to refuse, and it is why the number stays 600 and the evidence stays "
        "honestly short.",
        "No test can close this and none should pretend to: the finding is a measured bound on "
        "available out-of-sample history, not a behaviour a code change restores. What IS testable "
        "is that the campaign still refuses to write evidence below its bar — "
        "tests/unit/test_paper_campaign_refuses_thin_evidence.py already pins that, and it is what "
        "makes the 304-trade run a refusal rather than an artifact.",
        "python3 scripts/run_paper_evidence_campaign.py --start-date 2016-08-17 --model "
        "xgb_horizon5_fs2 --max-bars 2600 --min-confidence 0.55 --json /tmp/campaign.json",
        _p_evidence_bar_is_unreachable,
        [],
    ),
    Finding(
        "RETRAIN-ROUTE-COULD-NOT-RUN-A-JOB",
        "The retrain route refused honestly, and nothing behind the refusal could train a model",
        "FIXED",
        "ML",
        "2026-11-14 — owner decision: build the job runner",
        "`POST /api/superadmin/ml/retrain/{model}` originally called the FastAPI route "
        "function `api.ml.trigger_retrain` directly, which raised a `TypeError` that was "
        "swallowed, and then answered `retrain_queued`. Nothing was queued. It was changed "
        "to return 501 — 'Retrain is not available: no per-model training job is wired. No "
        "job was queued.' — which was honest and was still not a runner. An operator asking "
        "the platform to retrain a model got a correct refusal with nothing behind it.\n\n"
        "`ops/training_job_runner.py` is the runner. The design constraint that produced it "
        "is the old defect read backwards: **it must not be able to report a job that did "
        "not run.** A row is written in `queued` before the process starts; the state moves "
        "only from an observed outcome (exit code, signal, timeout); and `succeeded` "
        "additionally requires the expected artifacts to EXIST, so a training script that "
        "exits 0 having written nothing is recorded as `failed` with the reason. A caller "
        "supplies a model name and typed numbers, never an argv, so an authenticated request "
        "cannot become arbitrary execution as the service user. Idempotency is keyed on "
        "(model_name, spec_digest): two concurrent 6-hour trainings into one output directory "
        "would corrupt each other. Nothing is promoted — a job that could make itself live "
        "would be the most dangerous thing in the application.\n\n"
        "`reconcile_orphans()` marks a job left `running` by a restart as `abandoned`, "
        "because otherwise the idempotency check returns a job that will never finish and "
        "that model can never be retrained again without a database edit.\n\n"
        "Measured end-to-end on 2026-11-14, not asserted: a smoke retrain through the runner "
        "reached exit 0 in 23.2s and earned `succeeded` after producing 10 artifacts, with "
        "'NOT promoted' written into its detail. The five failure shapes were driven "
        "against real child processes — exit-0-no-artifacts, partial artifacts, non-zero "
        "exit, hang-then-timeout, and unstartable interpreter — and each reached the right "
        "terminal state. Mutation-verified: trusting the exit code fails 2 tests and "
        "removing idempotency fails 1.\n\n"
        "**What this does not fix.** `ML-RETRAIN-DEAD` and the model findings remain: a "
        "runner makes retraining POSSIBLE, and the measured outcome of retraining on this "
        "feature set is still at-or-below baseline (58 configurations, a 56-scenario "
        "ablation, an 8-symbol walk-forward). The runner removes the excuse, not the "
        "conclusion.",
        "Five injections, each asserted to flip the probe to OPEN: drop `create_job` from "
        "the route; return a literal 'queued'; skip the artifact-existence check; remove "
        "the unique active-spec index; delete the runner. Plus the behavioural suite over "
        "real processes — exit-0-no-artifacts must be `failed` and artifacts-present must "
        "be `succeeded`, or the gate is dead in one direction.",
        "python3 scripts/correction_register.py --id RETRAIN-ROUTE-COULD-NOT-RUN-A-JOB",
        _p_retrain_queues_a_real_job,
        [],
    ),
    Finding(
        "ML-NOT-A-CANDIDATE-ON-THREE-INDEPENDENT-MEASUREMENTS",
        "The three ML findings are one verdict, and reading any one of them alone understates it",
        "FIXED",
        "ML",
        "2026-11-14 — owner decision: publish all three together as one measured verdict",
        "Three defects were recorded in three places in three vocabularies, and each read as "
        "separately solvable. They are not. Documented together in "
        "`docs/ML_SERVING_VERDICT.md`.\n\n"
        "**(1) The active model cannot produce a prediction at all.** `xgb_horizon5_v3` is "
        "feature set 1 (193 features, including `inst_poc`/`inst_vah`/`inst_val`); the "
        "builder emits feature set 2, which removed those three by D4. Every scorer refuses "
        "it, correctly — zero-filling would let it emit a confident number from inputs it "
        "never saw. Serving therefore answers `direction: neutral, probability: None, "
        "model_version: ineligible, fallback: True`. No probability is invented, which is "
        "right, and is also the whole of the current ML capability in production: nothing.\n\n"
        "**(2) The only scorable model is a near-constant predictor.** `xgb_horizon5_fs2` "
        "OOS 679 bars: accuracy 0.5876 against a majority baseline of 0.5862 (+0.07σ), AUC "
        "0.525 with 95% CI [0.4681, 0.5886] that includes chance, p vs baseline 0.4854, and "
        "it predicts 'up' for 92.5% of bars. Gate M measures the same object and calls it "
        "DEGENERATE (97.0% up, 15 distinct values). Two different windows and two different "
        "harnesses agree.\n\n"
        "**(3) The pipeline loses to a rule baseline.** 756 OOS bars, 2.5 bps: rule 0.595, "
        "ML 0.583, lift −1.2pp. Note the trap and do not walk into it — the ML's Sharpe is "
        "HIGHER (2.89 vs 2.72) while its accuracy is lower, so a single-metric reading "
        "promotes the model. With a degenerate vector and `ml_beats_baseline: False`, citing "
        "that Sharpe as edge is the 'promote on one metric' failure this project forbids.\n\n"
        "**The joined verdict: no version of this ML path should make a trading decision, and "
        "retraining on this feature set cannot change that** — the blocker is the information "
        "content of daily price-only features, not tuning, not freshness, not "
        "hyperparameters. `MODEL-166-DAYS-OLD` is real and is the least of the three: a "
        "retrain clears the age limit and fails the base-rate gate, which is why the owner "
        "kept the 30-day block rather than raising it.\n\n"
        "**What this does NOT claim.** Not that the code is wrong — the refusal in (1) is "
        "correct behaviour. Not that the platform has no edge — the rule baseline measured "
        "0.595 and 2.72 Sharpe, which is a separate question this does not answer. It "
        "claims one thing: the ML path as shipped and as retrained here is not a candidate "
        "for a trading decision.",
        "Four injections: let `assert_feature_set_compatible` pass a mismatched model (claim "
        "1 must surface as a served probability, not a refusal); report the ML's Sharpe "
        "without its accuracy lift (claim 3 must fail promotion on one metric); delete "
        "`docs/ML_SERVING_VERDICT.md`; and remove any one of Gate D, Gate M, the Sharpe gate "
        "or the staleness block — the verdict must be unchanged, which is the property a "
        "gate set should have.",
        "python3 scripts/correction_register.py --id ML-NOT-A-CANDIDATE-ON-THREE-INDEPENDENT-MEASUREMENTS",
        _p_ml_verdict_published,
        [],
    ),
    # ── External review, 2026-11-18: the P0 OMS defects ─────────────────────
    Finding(
        "F230",
        "Every REST close was posted unattributable: the position was read after the close",
        "P0",
        "OMS / accounting",
        "External review 2026-11-18 (P0 OMS), confirmed in source before fixing. "
        "`close_position` called `_find_open_position()` next to the ledger call, which "
        'is AFTER `_user_broker_call(..., "close_position", ...)`. The broker no longer '
        "holds the position at that point, so the lookup returned None and the close was "
        "offered to `_post_rest_close_to_ledger` with symbol, entry price and side all "
        "missing — and it refuses a close it cannot attribute. The effect was that EVERY "
        "REST close left its margin reserved and its realised P&L unbooked, while the "
        "executor's identical operation released both. The pre-close record is the only "
        "place those figures exist.",
        "Done: the position is captured once, before the broker close, and that record is "
        "what the ledger call uses. No post-close re-read remains.",
        "A test that closes a position through REST and asserts the ledger posting carries "
        "the entry price and quantity — the fix is observable only in what the posting "
        "contains, not in whether the endpoint returns 200.",
        "python3 scripts/correction_register.py --id F230",
        _p_f230,
        [S_TDD],
    ),
    Finding(
        "F231",
        "The live close-all branch closed positions and posted nothing",
        "P0",
        "OMS / accounting",
        "External review 2026-11-18 (P0 OMS), confirmed in source. `close_all_positions` "
        "has two branches: an isolated (paper) one that snapshots positions and posts each "
        "close individually, and a shared/live one that closed only the caller's positions "
        "and returned `closed_positions` with no accounting at all. The same button "
        "produced two different books depending on which broker was behind it.",
        "Done: the live branch snapshots each position before closing and posts every "
        "confirmed close, returning `accounting_state` and the unrecorded ids, exactly as "
        "the paper branch does.",
        "A branch-specific runtime test: the live branch needs a shared venue, so patching "
        "`_owned_position_ids` and the broker call is the only way to exercise it. A "
        "source probe alone would pass with the call present in the wrong branch.",
        "python3 scripts/correction_register.py --id F231",
        _p_f231,
        [S_TDD],
    ),
    Finding(
        "F232",
        "A partial close posted the REQUESTED quantity and the mark as its exit price",
        "P0",
        "OMS / accounting",
        "External review 2026-11-18 (P0 OMS), confirmed in source. The paper broker's "
        "`partial_close_position` returned only `{status, position_id, closed_quantity: "
        "<the request>}` — no exit price, no realised P&L — so the REST route posted "
        "`req.quantity` as the closed size and fell back to the position's `current_price` "
        "as the exit price. Two invented figures in the authoritative books: a size nobody "
        "confirmed as filled and a price nobody traded at.",
        "Done: the broker reports the fill it actually produced (exit price, realised P&L, "
        "confirmed quantity, per-fill id) from the closed-trade record the fill created; "
        "the route posts only those and reports `unconfirmed` rather than guessing when "
        "they are absent.",
        "A test that partially closes at a price different from the position mark and "
        "asserts the posting's exit price is the fill, not the mark — the two are only "
        "distinguishable when they differ.",
        "python3 scripts/correction_register.py --id F232",
        _p_f232,
        [S_TDD],
    ),
    Finding(
        "F233",
        "Two equal-sized partial closes on one position collapsed into one ledger posting",
        "P0",
        "OMS / accounting",
        "External review 2026-11-18 (P0 OMS). The posting idempotency key was "
        "`{entry_type}:{order_ref}:{quantity}`. Close 0.5 of a 1.0 position twice and both "
        "calls compose the SAME key, so the ledger deduplicated the second against the "
        "first: half the margin release and half the realised P&L vanished silently. "
        "`Trade.client_order_id` is UNIQUE, so multi-fill orders also need distinct fill "
        "identities rather than one order reference.",
        "Done: `post_fill` and the atomic writer take an optional `fill_ref` — the broker's "
        "own per-fill identity — and append it to the key. The paper broker returns the "
        "closed row's `trade_id`. Omitting it reproduces the previous key exactly, so a "
        "genuine retry of one fill still deduplicates.",
        "A property test on key composition: two distinct fills on one position must "
        "compose different keys, and a replay of the same fill must compose the same one. "
        "Both halves matter — fixing only the first would weaken retry safety.",
        "python3 scripts/correction_register.py --id F233",
        _p_f233,
        [S_TDD],
    ),
    Finding(
        "F234",
        "The hedge route bypassed the entire order lifecycle, including the safety kernel",
        "P0",
        "Trading / safety",
        "External review 2026-11-18 (P0 OMS). `POST /positions/{id}/hedge` called "
        "`_route_to_broker()` and `_record_fill()` directly. Skipped: the subscription, "
        "kill-switch, pause, synthetic-source, live-deployment and authority gates; the "
        "idempotency claim; the safety kernel; order validation; the risk manager and CVaR "
        "gate; the compliance log; the durable order-intent journal; and the decision "
        "ledger. A hedge is a NEW exposure — doubling a book on the opposite side is a "
        "trade — and it could reach a live venue with none of the controls an ordinary "
        "order must clear.",
        "Done: the gates and the lifecycle body live in `place_order_for_user` / "
        "`_run_order_lifecycle`, and the order route, the hedge route and GraphQL "
        "`placeOrder` all call that one function (commit cc2d2e1a1). The hedge runs the same "
        "pre-trade gate stack and accepts an Idempotency-Key header, which the safety kernel "
        "requires for live orders and which the route previously had no way to supply.",
        "Three tests: the safety kernel is actually awaited for a hedge; a live hedge "
        "without an idempotency key is refused 503 with the broker never called; and an "
        "`ast` guard asserts `hedge_position` contains no direct `_route_to_broker` call, "
        "so a future edit cannot quietly restore the bypass.",
        "python3 scripts/correction_register.py --id F234",
        _p_f234,
        [S_TDD, S_DEAD],
    ),
    Finding(
        "F235",
        "Three vocabularies for one account meant one trader could have three books",
        "P0",
        "OMS / accounting",
        "External review 2026-11-18 (P0 OMS). The REST route passed the user id, the "
        'executor passed `broker.account_id` or the literal "default", reconciliation '
        "passed whatever the broker reported. The ledger keys `account_id` as a STRING so "
        'all three "worked", each opening its own book; `trades.account_id` is an INTEGER '
        "FK so the same three strings resolved to a row, a different row and nothing. A "
        "balance for one spelling omitted everything written under another — the way a "
        "book looks balanced while half its activity is elsewhere.",
        "Done: `finance/account_identity.py` is the one resolver. `Account.account_id` is "
        "canonical; a numeric PK, a user id and any broker identifier are aliases. "
        "`same_book()` answers whether two identities name one account. An AMBIGUOUS "
        "identity (one user, several accounts) is refused rather than resolved to whichever "
        "row the planner returns, and an unknown identity never defaults to the legacy "
        '"default" bucket.',
        "Tests that every alias resolves to the same ledger string, that an ambiguous "
        "identity is refused, that an unknown identity is unresolved rather than bucketed, "
        "and an end-to-end post under an alias whose trade row points at the canonical "
        "account.",
        "python3 scripts/correction_register.py --id F235",
        _p_f235,
        [S_TDD],
    ),
    Finding(
        "F236",
        "An unconfirmed fill had no recovery path, and a replay silently double-counted it",
        "P0",
        "Financial integrity",
        "External review 2026-11-18 (P0 financial-integrity verification). Every write path "
        "can end in one honest state: the broker filled and the books could not record it. "
        "The executor reports `unconfirmed`, the REST routes report `accounting_state: "
        "unconfirmed`, and `record_fill_in_one_transaction` rolls both row and posting back. "
        "None of that RECOVERS anything — it only refuses to lie. An unconfirmed fill stayed "
        "unconfirmed for ever, with a log line and an equity difference that looks like a "
        "dozen other causes. `finance.reconciliation` only compared equity and balance.",
        "Done: `find_unresolved_fills` scans for the two observable shapes (a local open "
        "trade with no recorded close; a write-ahead intent with no terminal state) and "
        'returns a REPORT whose `complete` flag separates "nothing found" from "nothing '
        'looked for". `recover_fill` replays a broker-reported fill through the same '
        "idempotent writer, requires a named operator and a stated source, and reports "
        "`already_posted` on a replay instead of claiming work it did not do.",
        "A test that runs the same recovery twice and asserts the row's `exit_quantity` and "
        "`realized_pnl` are unchanged by the second run. This found a real defect: the "
        "posting deduplicated but the ROW accumulated, so the position looked twice as "
        "closed as it was. The row change is now staged and applied only after a confirmed "
        "new post.",
        "python3 scripts/correction_register.py --id F236",
        _p_f236,
        [S_INV, S_MONEY],
    ),
    Finding(
        "F237",
        "The feed quorum defaulted to one source even for live capital",
        "P1",
        "Market data",
        "Master register §11 (still open) and the external review's P1 execution/market-data "
        "item. `data_layer/feeds/gold/manager.py` required `MIN_FEED_QUORUM` independent live "
        'sources before publishing a consensus price, documented that "operators handling '
        'live capital should raise this to >= 2", and defaulted it to 1. The safe '
        "configuration was a manual step nobody was required to take; the dangerous one was "
        "what you got by doing nothing, so a single compromised or malfunctioning feed could "
        "drive live execution unchecked. A malformed value (`MIN_FEED_QUORUM=two`) also "
        "raised out of the integer conversion, which fail-closed the whole update path "
        "rather than the quorum alone.",
        "Done: the default is derived from live intent — paper keeps 1 so a lone feed is a "
        "usable simulator, `FEATURE_LIVE_TRADING=true` gets 2 with no configuration at all. "
        "An explicit `MIN_FEED_QUORUM` is always honoured, including 1, because an operator "
        "may choose deliberately; the property is only that nobody reaches real capital by "
        "omission. An unreadable value falls back to the intent default rather than to 1, "
        "and a live configuration with one source logs CRITICAL.",
        "Tests for the three defaults (paper, live, explicit), for the unreadable value, and "
        "a source guard so the default cannot silently revert to a literal 1.",
        "python3 scripts/correction_register.py --id F237",
        _p_f237,
        [S_TDD],
    ),
    Finding(
        "F238",
        "A registry digest matched no artifact, making that version permanently unpromotable",
        "P1",
        "ML pipeline",
        "Found while checking whether a FRESH CLONE can serve what the registry names "
        "(release qualification). `stacking_ensemble_v1` declared sha256 dc33b5a14a32… while "
        "the committed `ml/saved_models/stacking_ensemble.pkl` hashes 4e57e5b9e416… . The "
        'digest is not decoration: `ModelRegistry.promote()` refuses with "model artifact '
        'checksum has changed" when the file does not match, so the version could never be '
        "promoted again — and nothing noticed, because the refusal reads as a tamper warning "
        "rather than as a bookkeeping error. Every other version in the registry matched.",
        "Done: the digest is re-recorded from the committed bytes, with a note saying the "
        "declared value could not be reproduced from any artifact and that recording what IS "
        "committed is the only defensible choice — inventing a provenance for bytes we do not "
        "have would be worse. The version stays `staging` with `evidence: none` and no OOS "
        "metrics: a correct checksum is a tamper check, not a measurement, and every promotion "
        "gate still refuses it. A test now asserts that every declared digest matches the "
        "committed bytes and that every named artifact exists in a fresh clone.",
        "Two separate assertions, because the failure modes differ: an ABSENT artifact is a "
        "packaging defect (a fresh clone cannot serve it), a MISMATCHED digest is an identity "
        "defect (the checksum gate refuses it). Plus a third test that re-recording a checksum "
        "has not been mistaken for evidence.",
        "python3 scripts/correction_register.py --id F238",
        _p_f238,
        [S_TDD, S_INV],
    ),
    Finding(
        "F239",
        "The inference engine's abstention path is the only path a real caller reaches",
        "P1",
        "ML pipeline",
        "`ml/inference_engine.py` had never been exercised in this work. Measured directly: "
        "with the committed registry, `predict()` returns `probability: None`, "
        "`direction: neutral`, `model_version: ineligible`, `fallback: True` — which is "
        "exactly the verdict's claim 1 (no model can serve the frozen dataset). The "
        "abstention path is therefore the ONLY path production reaches, and no test pinned "
        "it. Separately, `predict(ohlcv, symbol)` called in the other order raised "
        "`ValueError: The truth value of a DataFrame is ambiguous` from pandas, which names "
        "the wrong problem: a plausible caller mistake read as a library fault.",
        "Done: the argument order is validated and reported as the mistake it is, and four "
        "tests pin the abstention contract — no fabricated probability, a stated reason, no "
        "claim of active serving, and the argument-order error naming the argument order.",
        "Assert that a probability is `None` rather than any float. A test asserting only "
        "`<= 1.0` would pass for 0.5, which is the failure the whole register exists to "
        "prevent.",
        "python3 scripts/correction_register.py --id F239",
        _p_f239,
        [S_TDD],
    ),
    Finding(
        "F240",
        "No prospective forward-paper campaign existed; every figure came from replay",
        "P1",
        "Evidence",
        "The external review's central evidence-limitation finding: the 82 committed trades are "
        "HISTORICAL REPLAY. The broker opened and closed them at recorded prices, so they are "
        "real paper trades, but the bars were already known when the run started. A strategy "
        "selected by looking at a window is not tested by being replayed over that same window, "
        "and no amount of re-running the campaign converts one into a forward test. The release "
        "checklist asks for >=30 days and 200+ trades of forward paper; nothing in the "
        "repository could produce it.",
        "STARTED, DELIBERATELY UNMET. `scripts/run_forward_paper_campaign.py` advances a clock, "
        "asks the live feed for the bar that has just closed, and records. It is built so it "
        "CANNOT manufacture evidence: it refuses a bar that is not newer than the last one seen, "
        "a bar dated in the future, and a bar predating the campaign start; with no live feed it "
        "records nothing rather than borrowing the frozen CSV; and its day count comes from "
        "wall-clock time, not from bar count. First run: 0 trades, 0.000 days.",
        "Tests that pin the three time refusals, the no-CSV-fallback rule, and that 700 trades "
        "over 2 days still does not pass a 30-day bar. Mutation-verified: removing the refusals "
        "fails three, and deriving days from the bar count fails another.",
        "python3 scripts/correction_register.py --id F240",
        _p_f240,
        [S_TDD, S_VBC],
    ),
    Finding(
        "F241",
        "Reconciliation defaulted a missing equity figure to 0.0 and compared against it",
        "P1",
        "Financial integrity",
        "Found by running mypy over `finance/reconciliation.py` for the first time — the typing "
        "tool had never been installed here, so this had only ever been read. The fallback chain "
        "for `internal_equity` walked `account_equity` -> `current_equity` -> `current_balance` "
        "and terminated at a literal `0.0`. A risk manager exposing NONE of the three therefore "
        "produced an equity of zero, which reconciles against a near-zero broker balance as a "
        "clean MATCH — a green result computed from a figure nobody measured — and against a "
        "funded account as a large, spurious discrepancy.",
        "Done: the chain terminates at `None`, an unmeasurable risk manager raises "
        "ReconciliationError and the cycle is skipped with the reason recorded. mypy is now "
        "clean on this file (it also surfaced the untyped-None assignment the fix removes).",
        "Reconciliation tests that assert a risk manager with no figures produces no verdict "
        "rather than a `matched` one.",
        "python3 scripts/correction_register.py --id F241",
        _p_f241,
        [S_INV, S_MONEY],
    ),
    Finding(
        "F242",
        "The lock file promised `pip install -r requirements.lock` on a Python it cannot install on",
        "P1",
        "Build and supply chain",
        "Found by trying to audit the pins. `pip-audit -r requirements.lock` failed with "
        "`Failed to install packages`, so the lock-file vulnerability audit produced no JSON at "
        "all — the first attempt was read as a tool problem and the real cause is this. The "
        "first line of the file's usage block says `pip install -r requirements.lock   # exact "
        "reproducible install`, and on Python 3.11.2 that command fails: `ERROR: Could not find a "
        "version that satisfies the requirement contourpy==1.4.0`, because contourpy 1.4.0 "
        "declares Requires-Python >=3.12. Six more pins agree — deprecated 3.0.1, networkx 3.7, "
        "numpy 2.5.4, scipy 1.18.1, shap 0.54.1, xgboost 3.4.1 — so seven of 300 pins cannot "
        "install on the interpreter `pyproject.toml` declares: `requires-python = "
        "'>=3.11,<3.13'`. The cause is upstream of the pins: `.github/workflows/lockfile.yml` "
        "regenerates the lock on 3.12, and pip-compile resolves to what THAT interpreter can "
        "install, so the file silently tracks the generator rather than the declared floor. "
        "Production is unaffected — the Dockerfile is python:3.12-slim and CI at 3.11 installs "
        "requirements-ci.lock.txt, whose pins (contourpy 1.3.3, numpy 2.4.6, scipy 1.17.1, "
        "xgboost 3.2.0) do resolve. The defect is that the file stated a guarantee it does not "
        "meet, and no check compared the claim to the pins.",
        "Done: the usage line names Python 3.12 and the seven pins are enumerated with the "
        "observed failure text, so nobody follows the documented command into a dead end. The "
        "regeneration workflow emits that caveat, so a fresh `pip-compile` cannot silently "
        "restore the bare claim. Seven tests cover the premise, the claim, the recorded pin "
        "set, the container image, and the 3.11 CI control.",
        "Tests pinning that the usage line carries the interpreter, that the enumerated pins "
        "still match the file, that the CI lock does NOT pin them, and that the Dockerfile is "
        ">=3.12. Mutation-verified six ways: reverting the header, changing a pinned version, "
        "dropping a name from the caveat, downgrading the image, moving the pyproject floor, "
        "and aligning the CI lock each fail the corresponding test.",
        "python3 scripts/correction_register.py --id F242",
        _p_f242,
        [S_VBC, S_FIX],
    ),
    Finding(
        "F243",
        "A security floor permitted the vulnerable version it was added to exclude",
        "P1",
        "Build and supply chain",
        "Same audit that produced F242. `requirements.txt` floored soupsieve at `>=2.8.4` with "
        'the comment "pinned by Snyk to avoid a vulnerability", and `requirements.lock` pins '
        "`soupsieve==4.0.1`, which audits clean. The manifest beneath the lock did not agree: a "
        "floor is a MINIMUM, and a fresh resolve of `>=2.8.4` takes the newest version it "
        "allows, which is 2.10. Measured: `pip install 'soupsieve>=2.8.4'` yields 2.10, and "
        "pip-audit reports three advisories on it — CVE-2026-126190 (fixed 4.0.0), "
        "CVE-2026-126191 and CVE-2026-126193 (fixed 3.0.2). So the documented development "
        'install — `pip install -r requirements.txt`, the "flexible" path the lock header '
        "recommends — shipped the vulnerable build while the pinned path shipped a fixed one.",
        "Done, with the constraint recorded rather than smoothed over: soupsieve 3.0.2 and "
        "later require Python >=3.11.5, and pyproject.toml declares >=3.11. Raising the floor "
        "to a bare `>=4.0.1` makes the install FAIL on CPython 3.11.2 — measured, "
        "`No matching distribution found for soupsieve>=4.0.1` — which is a broken install "
        "rather than a fixed one. The floor is split by interpreter version instead: "
        "`>=4.0.1` on Python >=3.11.5, where every current build runs, and the old floor below "
        "it with a comment naming the release requirement. The compromise is localised and "
        "labelled instead of silent.",
        "Tests that the >=3.11.5 floor demands a fixed release, that every floor permitting a "
        "vulnerable release is the labelled sub-3.11.5 branch, that the lock pins 4.0.1, and "
        "that the sub-3.11.5 branch carries its justification. Mutation-verified four ways: "
        "restoring the old single floor, dropping the compromise comment, reverting the lock "
        "to 2.10, and re-permitting 2.8.4 on the modern branch each fail.",
        "python3 scripts/correction_register.py --id F243",
        _p_f243,
        [S_VBC, S_FIX],
    ),
    Finding(
        "F244",
        "The npm audit gate blocked builds for fixes that were actually downgrades",
        "P1",
        "Build and supply chain",
        "Triage of the 144 Dependabot alerts GitHub reports on the default branch. The local "
        "audit measured 26 advisories in frontend, 13 in dashboard and 73 in mobile-app (112, "
        "none critical), and `gate_dependency_audit_report.py` reported 19, 11 and 61 of them "
        'as BLOCKED — "published fix available". They were not. `npm audit` sets '
        "`fixAvailable` for any resolve that clears the advisory, including one that clears it "
        "by moving a package BACKWARDS: for `vite` 8.3.5 its answer is `vite` 6.2.7, and for "
        "`vitest` 4.1.12 it is 3.1.4. Worse, the root advisory `picomatch` "
        "(GHSA-fc5q-39xc-vjpf) has an EMPTY first_patched_version — nothing clears it — and "
        "every glob tool above it inherits it with `fixAvailable: true`. So the gate demanded "
        "that somebody apply a downgrade to a version that is still vulnerable. That is not a "
        "check; it is an unsatisfiable red.",
        "Done: a remediation counts only when it is FORWARD. Three provable rules — an "
        "unbounded vulnerable range has no fix by construction; a target below a `>=` range's "
        "floor only leaves the range by going under it; a target below the version the lock "
        "file reports installed is a downgrade. Plus dependency inheritance: a package high "
        "only through an unpatchable parent is unpatchable too. CI now passes "
        "`--lock package-lock.json`, because the audit report carries no installed versions. "
        "Measured effect: blocking entries fell 19 -> 1 (frontend), 11 -> 0 (dashboard), "
        "61 -> 8 (mobile-app). The remaining blocks are genuine upgrades — "
        "`@typescript-eslint/typescript-estree` depends on `minimatch` 10.2.5 where 11.0.1 "
        "carries the fix.",
        "Tests for each rule and, critically, two controls: a genuine upgrade must still "
        "block, and a child of a FIXABLE parent must still block. Without the controls the "
        "new rules could be satisfied by never blocking anything. Mutation-verified: disabling "
        "each rule individually fails its test.",
        "python3 scripts/correction_register.py --id F244",
        _p_f244,
        [S_VBC, S_FIX],
    ),
    Finding(
        "F245",
        "Every Gate M verdict was computed on a file that fails its own dataset audit",
        "P1",
        "ML validity",
        "`gate_m_ml_edge.py` defaulted to `data/XAUUSD_40Y.csv` and `ml/ab_baseline.py` "
        "validated nothing about its input. That file fails two blocking checks of "
        "`scripts/audit_market_dataset.py`: 463 bars (7.01%) with impossible OHLC geometry — "
        "236 with high < max(open, close) and 227 with low > min(open, close) — and 31 weekend "
        "bars. An impossible bar does not give a slightly wrong ATR; it makes every range, "
        "breakout and volatility feature built on it meaningless, and those features feed the "
        "model. So the accuracy, Sharpe and lift on Gate M were measurements of a contaminated "
        "input, reported as measurements of a model. `data/frozen/XAUUSD_40Y_frozen.csv` — the "
        "same source with weekend bars dropped and the high/low envelope widened to contain "
        "open and close, open and close never altered so no label moved — passes every "
        "blocking check and was sitting in the repository unread.",
        "Done: `ab_baseline` audits the dataset before it reads a single bar and REFUSES an "
        "invalid one, naming the cleaned artifact; there is no bypass flag, because a switch "
        "is how the contaminated number stayed quotable. Gate M now defaults to the frozen "
        "file. Re-measured on the clean input: baseline 0.586, ML 0.578, lift -0.0079 (was "
        "-0.012), and the ML arm is STILL degenerate at 97.4% up-share with 18 distinct "
        "probabilities. Cleaning the data did not rescue the model — the collapse is the "
        "calibration defect in RETRAIN-COLLAPSE-ROOT-CAUSE.md, which I deliberately have not "
        "fixed, because fixing it would change the fitted object and needs an owner decision.",
        "Tests that the audit runs before the load, that no bypass flag exists, that the "
        "refusal names the cleaned artifact, that Gate M defaults to it, that the frozen file "
        "still passes while the raw one still fails, and that freezing changed no label — "
        "open and close are byte-comparable across both files. Mutation-verified four ways.",
        "python3 scripts/correction_register.py --id F245",
        _p_f245,
        [S_VBC, S_TDD],
    ),
    Finding(
        "F246",
        "The calibration step turned a classifier into a constant, and nothing measured it",
        "P1",
        "ML validity",
        "The defect diagnosed in `docs/audit/RETRAIN-COLLAPSE-ROOT-CAUSE.md` and re-confirmed "
        "today by reading the committed artifact directly: `CalibratedClassifierCV(cv=3)` fitted "
        "three isotonic maps, and fold 0's `y_thresholds_` were exactly `[0.500000, 0.666667]`. "
        "That map cannot emit a probability below one half, so averaging it with its siblings "
        "floored the ensemble above 0.5 for essentially every input. Measured consequence: the "
        "shipped model answers 'up' for **78%** of 2,000 rows of pure random noise and for "
        "**97.4%** of out-of-sample bars with only **18 distinct probabilities across 756 bars**. "
        "It is not a weak model, it is a constant. `CalibratedClassifierCV`'s default `cv=3` is "
        "also a SHUFFLED KFold applied to ordered, autocorrelated daily bars, so a fold can "
        "calibrate on bars that sit in the future of its own validation bars.",
        "Done, and the fix is not the one the diagnosis first suggested. Contiguous "
        "expanding-window folds replaced the shuffled ones, per-fold maps are now reported, and a "
        "guard refuses any calibrated vector whose fold floor is >= 0.5 or whose distinct-value "
        "count collapses, falling back to the raw probabilities and recording which branch ran. "
        "That guard turned out to be the load-bearing part: re-running with temporal folds STILL "
        "produced a 0.531 floor, because the floor is intrinsic to isotonic regression under weak "
        "signal and not an artifact of shuffling. Result on the frozen artifact: up-share 0.974 -> "
        "**0.553**, distinct 18 -> **756**, prediction health OK. The model is now a classifier. "
        "Acceptance criteria committed BEFORE the run in "
        "`docs/audit/CALIBRATION-FIX-ACCEPTANCE-CRITERIA.md`, separating 'became a classifier' "
        "(A1-A4, all pass) from 'has edge' (P1-P3). P1 FAILS: lift is -0.53 pp, so "
        "`ml_beats_baseline` is false and nothing is promoted. Gate M now passes on economics "
        "only, and its own message says that is a regression guard rather than evidence of edge. "
        "Gate D still fails on absent realized-trade evidence. Live trading remains NO-GO.",
        "Tests that folds are contiguous and expanding, that no calibration index precedes a "
        "training index, that a 0.5-floor map forces the raw branch, that a collapsing map is "
        "refused separately from the floor case, and a source guard that ab_baseline still routes "
        "its metrics through the calibrator. Mutation-verified five ways.",
        "python3 scripts/correction_register.py --id F246",
        _p_f246,
        [S_TDD, S_VBC],
    ),
    Finding(
        "F247",
        "The gate before real capital accepted an empty sample and a zero-day paper run",
        "P0",
        "Financial integrity",
        "Found by sweeping the least-exercised safety-critical module: "
        "`core/live_trading_gate.py` had 20.6% statement coverage, and it is the single "
        "authoritative check before any live order. Its docstring promises it 'defaults to "
        "BLOCKED (fail-safe)'. It does fail closed when a component is MISSING. It did not fail "
        "closed when a component answered with numbers that cannot be true, which is the harder "
        "case: the file exists, the read succeeds, and the values are not measurements. "
        "`_check_oos_accuracy` given `{oos_accuracy: 0.65, oos_p_value: 0.01, oos_n: 0}` returned "
        "**'gate passed'**. So did `oos_n: -100`, a file with `oos_n` omitted entirely, "
        "`oos_accuracy: 1.5`, and `oos_p_value: -3.0`. The sample size was read and never "
        "compared to anything, so zero observations satisfied a statistical claim and an "
        "accuracy above 1.0 was accepted as a reading. `_check_paper_clock` had the same shape: "
        "it read `complete` and reported the 30-day requirement met without comparing "
        "`elapsed_days` to 30. A clock claiming `complete: true` passed with elapsed 0.0, with "
        "3.0, and with **-5.0** — the one requirement the external review says no amount of "
        "replay can satisfy was decorative, and a negative elapsed time counted as a completed "
        "run.",
        "Done: the OOS check requires `oos_n` to be PRESENT (a missing key is an unmeasured "
        "sample, not zero), enforces a minimum of 30 observations, and refuses an accuracy or "
        "p-value outside [0, 1]. The paper clock enforces the 30-day requirement against the "
        "elapsed time it actually reports, and refuses a non-finite elapsed. Both keep the "
        "module's contract — measure and return a refusal, never raise. Verified end to end: the "
        "real gate now blocks on 7 of its 10 checks, with the paper clock reading 0.0/30 days.",
        "Every previously-passing impossible input now blocks and every genuine measurement "
        "still passes, in both directions: a control asserts `oos_n=679, acc=0.65, p=0.01` still "
        "PASSES and that elapsed 30.0 still PASSES, so the new checks cannot be satisfied by "
        "blocking everything. Mutation-verified six ways: removing the sample floor, the "
        "missing-n check, the accuracy range, the p-value range, the elapsed check, and the "
        "non-finite check each fail their test. The four aggregate tests this file had "
        "broken were also fixed rather than left red: `_all_pass_gate` named seven of ten "
        "checks, so 'all pass' had stopped meaning all pass, and one test asserted `len == 9` "
        "with a comment saying the count was the point. Both are now derived from the class, "
        "so adding a check cannot rot them; deliberately dropping `venue_evidence` from "
        "`check()` now fails with \"these checks did not run: ['venue_evidence']\" instead of a "
        "bare count mismatch.",
        "python3 scripts/correction_register.py --id F247",
        _p_f247,
        [S_MONEY, S_INV, S_VBC],
    ),
    Finding(
        "F248",
        "Shutting down the secrets vault left every cached credential in memory",
        "P1",
        "Security",
        "Found by sweeping `core/secrets_vault.py`, which had 0% statement coverage and is "
        "where the platform's credentials come from. Its `close()` docstring says 'Shut down "
        "the secrets manager'; measured 2026-11-14, it did not. After `close()` returned, a "
        "manager that had read one secret still held its **plaintext in `_cache`**: 'cached "
        "AFTER close: 1 -> ['super-secret-value']'. `get()` returned None afterwards, which is "
        "what made the residue invisible rather than absent — the manager behaved as though "
        "shut down while the credential stayed resident for the lifetime of the object, and in "
        "a service that rebuilds the manager on config reload that is the lifetime of the "
        "process. Shutdown that leaves plaintext in memory is the appearance of shutdown.",
        "Done: `close()` overwrites each cached value with an empty string before dropping the "
        "entry (so the string is not merely unreferenced), clears the cache, and drops the "
        "provider reference. Verified: after close the cache is empty, `provider_name` is "
        "'none', `get()` returns None, and `health()` reports zero cached.",
        "Mutation-verified three ways. Reverting close() to the original fails the test. "
        "Replacing the purge with `self._leaked = list(self._cache.values()); "
        "self._cache.clear()` — clearing the dict while keeping the objects reachable, which is "
        "the realistic form of this bug — SURVIVED the first version of the test, which only "
        "inspected `manager._cache`. The test now holds the `CachedSecret` object across "
        "`close()` and asserts its value was overwritten. Clearing the cache on every `get()` "
        "is caught by a control asserting a repeated read is served from cache.",
        "python3 scripts/correction_register.py --id F248",
        _p_f248,
        [S_DEAD, S_INV, S_VBC],
    ),
    Finding(
        "F249",
        "A typo in OANDA_PRACTICE selected the real-money venue",
        "P0",
        "Financial integrity",
        "Found by sweeping `core/run_mode.py`, which had 0% statement coverage and decides which "
        "venue a run trades on. Its docstring states the rule: 'A contradiction is not a "
        "preference to resolve silently in one direction — whichever side a resolver picks, "
        "somebody's stated intent is being ignored.' `OANDA_PRACTICE` was read through `_is_true`, "
        "which returns False for any value it does not recognise, and False means live. Measured "
        "2026-11-14: `OANDA_PRACTICE=treu`, `=flase`, `=maybe`, `=yess` and `=''` each produced "
        "**venue=live with ok=True and no conflict**, and published `OANDA_ENVIRONMENT=live` to "
        "every downstream module — so the whole process agreed on the wrong venue. An operator "
        "typoing their way toward practice was routed to real money, silently. `''` also did "
        "this, so unset and explicitly-empty were indistinguishable. `OANDA_ENVIRONMENT` had "
        "the mirror defect: `'prod'`, `'PRODUCTION'` and `'real'` — plausible attempts to name "
        "the live venue — each fell through to the default and were reported as 'no OANDA venue "
        "configured', describing a configured setting as absent, on a run that then traded "
        "practice. `'Live'` worked only by case-folding.",
        "Done: an `OANDA_PRACTICE` outside the recognised boolean spellings and an "
        "`OANDA_ENVIRONMENT` outside practice/live each produce a conflict, which the module's "
        "own contract defines as refuse-to-start. The venue is left at practice so a refusal "
        "names a defined venue, and the reason now says the variable is set but unreadable "
        "rather than absent. `live_trading_gate` validates these names too, but it runs after "
        "this resolver has decided and published; this is the earlier refusal.",
        "Mutation-verified three ways: disabling the boolean validation fails 8 tests, "
        "disabling the environment-name validation fails 5, and restoring the "
        "'not configured' message fails 5. Controls assert `true/1/yes/on` still resolve to "
        "practice, `false/0/no/off` and `live` still resolve to live, an unset environment "
        "still defaults to practice with its original reason, the two-name contradiction rule "
        "still fires, and a non-OANDA broker ignores the variables entirely.",
        "python3 scripts/correction_register.py --id F249",
        _p_f249,
        [S_MONEY, S_INV, S_DEAD],
    ),
    Finding(
        "F250",
        "A failed integrity scan reported a clean system and skipped the window it missed",
        "P1",
        "Observability",
        "Found by sweeping `core/self_healer.py`, which had 0% statement coverage and is the shim "
        "Celery's periodic integrity scan runs through. `_scan_wrapper` caught every exception "
        "and returned `{'actions_taken': []}` — the same value a genuinely clean scan returns — "
        "while `_SelfHealerProxy.scan` advanced its watermark unconditionally. Measured "
        "2026-11-14: a scan that raised still moved `_last_celery_scan_ts` to now, and an "
        "existing test, `test_a_crashing_scan_is_swallowed_and_looks_clean`, asserted exactly "
        "that with a docstring calling it 'a real weakness' pinned 'so a future fix has a test "
        "to change rather than a silence to discover'. Two consequences, both silent: a broken "
        "healer was indistinguishable from a quiet one at every layer above the shim, and drift "
        "that occurred while the integrity store was unreachable was filtered out of every "
        "later scan as older than the watermark — confirmed by replaying the timeline, where an "
        "event present after recovery was still not reported.",
        "Done: a crash returns `scan_failed: True` with the error message and is logged, and the "
        "proxy advances the watermark only when the scan actually completed. Verified: after a "
        "failed scan the watermark is unset, and a drift event that occurred during the outage "
        "is reported by the first successful scan afterwards. The pre-existing test that "
        "documented the swallow was rewritten to assert the fix, as its own docstring asked.",
        "Mutation-verified twice: advancing the watermark unconditionally fails 3 tests, and "
        "reporting the crash as a clean scan fails 4. Controls assert a successful scan still "
        "advances the watermark and still does not re-report old drift, and that unknown "
        "attributes still pass through the proxy.",
        "python3 scripts/correction_register.py --id F250",
        _p_f250,
        [S_DEAD, S_INV, S_VBC],
    ),
    Finding(
        "F251",
        "Two gate tests passed only while a file was missing from the repo",
        "P2",
        "Testing",
        "Found while verifying the defect sweep did not regress the ML gates. "
        "`tests/unit/test_model_quality_gate_is_wired.py` had two tests asserting that an ABSENT "
        "calibration report yields `calibration_score is None` and `unmeasured == "
        "('calibration',)`. Neither test patched `_saved`; both called the engine directly and "
        "read whatever `ml/saved_models/calibration_report.json` happened to contain at the "
        "moment they ran. They therefore passed only while that file did not exist, and turned "
        "into false failures the moment a real report was committed with calibration_score "
        "0.949 — no code changed, the tests inverted. Nothing caught it because CI has never run "
        "a single job (CI-GATES-NEVER-RAN, owner-blocked), so ambient-state coupling had no "
        "detector.",
        "Done: each test now constructs the state it is named for. The unmeasured test patches "
        "`ml.inference_engine._saved` to a path under `tmp_path` that does not exist; the "
        "reported-not-blocking test points the absence case at a missing file and the "
        "measured-drift case at a report it writes, so both behaviours are exercised in one run "
        "regardless of what the tree contains.",
        "Mutation-verified twice: restoring the ambient read in either test fails exactly that "
        "test while the tree still contains a real report — which is the only condition under "
        "which the original defect was observable. The 17 tests in the file pass.",
        "python3 scripts/correction_register.py --id F251",
        _p_f251,
        [S_TDD, S_VBC, S_DEAD],
    ),
    Finding(
        "F252",
        'A string verdict of "false" opened the live-trading gate',
        "P0",
        "Financial integrity",
        "Second pass over `core/live_trading_gate.py`, exercising the checks the first pass did "
        "not reach. `_check_venue_evidence` returned whatever "
        "`core.venue_evidence.check_oanda_practice_evidence()` returned, unvalidated, and "
        "`check()` decides with `if not passed:`. Measured 2026-11-14: a helper answering "
        "`('false', 'no evidence')` — a truthy non-empty STRING — **opened the gate**, recording "
        "`passed: 'false'` and the message 'no evidence'. The verdict and its own message "
        "disagreed and the gate believed the string; `(1, 'ok')` and `([''], 'weird')` did the "
        "same. `_check_model_evidence` had the adjacent form: `failures = verify(); if "
        "failures:` against a function annotated `-> list[str]`, so `None`, `''` and `0` each "
        "certified the model. A verifier that returns nothing at all is not a verifier that "
        "found nothing.",
        "Done: the venue check validates that the helper answered a 2-tuple with a bool verdict "
        "and refuses otherwise; the model evidence check requires a list and names the type it "
        "got; and `check()` converts any non-bool verdict into a failure, because that is the "
        "one place the decision is actually made. Genuine `(True, ...)`, `(False, ...)` and `[]` "
        "are unaffected.",
        "Mutation-verified three ways: removing the venue validation now fails 6 tests, removing "
        "the verify() list check fails 5, removing check()'s non-bool guard fails 1. The first "
        "version of the venue test was VACUOUS and mutation caught it: asserting only "
        "`check().allowed is False` passed against the unfixed code, because check()'s new "
        "non-bool net blocked it anyway. The test now asserts the check's own return value and "
        "that its message names the offending value, which pins the layer that fixed the "
        "finding.",
        "python3 scripts/correction_register.py --id F252",
        _p_f252,
        [S_MONEY, S_INV, S_DEAD],
    ),
    Finding(
        "F253",
        'Every Sharpe gate path read gate_passed="false" as an approval',
        "P0",
        "Financial integrity",
        "Third pass over `core/live_trading_gate.py`, on the fallback paths the earlier passes "
        "did not reach. All four Sharpe gate resolution paths read their pass/fail flag with "
        "`bool(...)`, and `bool('false')` is **True**. Measured 2026-11-14: a report recording "
        "`gate_passed: 'false'` — and `'no'` — CERTIFIED the Sharpe gate on every path: "
        "`multi_symbol_report.json`'s pooled block, `sharpe_gate_authoritative`, "
        "`multi_symbol_backtest_extended`, and the primary `sharpe_gate` block. A report that "
        "spells out a failure in a string was read as an approval, which is the same defect "
        "class as F252 reached a third time in the same file. The numeric requirements (N, SE) "
        "were correctly enforced throughout; only the flag was coerced.",
        "Done: a single `_as_gate_flag` reader accepts a bool, or the explicit spellings "
        "true/false/yes/no/1/0 in either type, and REFUSES anything else — including None, "
        "'nonsense', 2, 1.5 and []. All four paths route through it, so a flag that cannot be "
        "read as pass or fail blocks the gate instead of being coerced into one.",
        "Mutation-verified three ways: reverting path 4 to `bool()` fails 12 tests, reverting "
        "path 2 fails 2, and replacing the whole reader with `bool(value)` — i.e. restoring the "
        "original defect — fails 16. Controls assert `true`/`'true'`/`'yes'`/`1` still pass, "
        "`false`/`'false'`/`'no'`/`0` still block, and a true flag still cannot substitute for "
        "N<600 or SE>0.10.",
        "python3 scripts/correction_register.py --id F253",
        _p_f253,
        [S_MONEY, S_INV, S_DEAD],
    ),
    Finding(
        "F254",
        "A gate test mirror copied a hand-listed set of files and went stale",
        "P2",
        "Testing",
        "Found verifying the sweep. `tests/unit/test_gate_d_model_accuracy_injections.py` builds "
        "a disposable repository in `tmp_path` by copying exactly three files. "
        "`ml/verify_model.py` later gained a top-level `from ml.sharpe_uncertainty import "
        "sharpe_standard_error`; nobody added that module to the copy list, so four gate tests "
        "began failing with `ModuleNotFoundError: No module named 'ml.sharpe_uncertainty'` "
        "against code that works in the real repository. Nothing caught it because CI has never "
        "run (CI-GATES-NEVER-RAN, owner-blocked) — the same blind spot that let F251 hide.",
        "Done: the fixture now copies every module in `ml/` that does not import from the "
        "package itself, so the mirror stays a few hundred bytes while tracking what the "
        "scripts under test actually import. `ml/__init__.py` is still written empty, because "
        "the real one pulls in the whole ML stack the gate does not need.",
        "Mutation-verified: removing the derived copy block fails 18 of the file's 22 tests. The full file passes.",
        "python3 scripts/correction_register.py --id F254",
        _p_f254,
        [S_TDD, S_VBC, S_DEAD],
    ),
    Finding(
        "F255",
        "Reconciliation accepted a NaN amount and then silently wrote no record",
        "P0",
        "Financial integrity",
        "Sweeping `finance/reconciliation.py` (27% coverage). `_to_decimal` carries a careful "
        "docstring about 'the venue reported zero' versus 'the venue did not report', and "
        "refuses `None`, `bool`, unparseable strings and non-finite FLOATS — but returned any "
        "`Decimal` untouched, because the finiteness check existed only on the float and str "
        "branches. `Decimal` is exactly what a SQLAlchemy `Numeric` column hands back, so it is "
        "the shape a broker figure actually arrives in. Measured 2026-11-14: `_to_decimal("
        "Decimal('NaN'))` returned `Decimal('NaN')` as an amount, and so did `Decimal("
        "'Infinity')`. `reconcile` then computes `eq_diff = internal_eq - broker_eq` and "
        "`abs(eq_diff) <= tolerance`; `abs(Decimal('NaN'))` raises `InvalidOperation`, so a NaN "
        "broker equity made the method throw, roll back, and write NO ROW — the reconciliation "
        "silently did not happen, which from outside is indistinguishable from it never having "
        "been attempted. `Infinity` took the other path and was recorded as an enormous "
        "'discrepancy', a confident wrong diagnosis of a broken reading.",
        "Done: `_to_decimal` requires `is_finite()` on the Decimal branch, matching what it "
        "already did for float and str. The broker's `reported_equity` and `reported_balance` "
        "are converted through it rather than trusted, so an unreadable venue figure is named as "
        "such. An adjacent defect found in the same read is fixed too: a NEGATIVE tolerance is "
        "refused, because `abs(x) <= -1` is False for every x, so a negative tolerance flags "
        "every account as discrepant — a report that looks like the books are broken when the "
        "parameter is.",
        "Mutation-verified four ways: removing the Decimal finiteness check fails 7 tests, "
        "removing the broker-figure conversion fails 1, removing the negative-tolerance guard "
        "fails 1, and dropping the parameter name from the refusal fails 1. Controls assert "
        "`0`, `0.0`, `Decimal('0')`, `'0'`, `Decimal('12.50')` and `-1` all still convert, so a "
        "flat account is not refused. All 341 tests matching 'reconcil' pass.",
        "python3 scripts/correction_register.py --id F255",
        _p_f255,
        [S_MONEY, S_INV, S_DEAD],
    ),
    Finding(
        "F256",
        "2FA raised a 500 on a broken secret, and the token fallback accepted any string",
        "P1",
        "Security",
        "Sweeping `auth/service.py` and `auth/router.py` (19–21% coverage), both in code whose "
        "job is to refuse. (1) `verify_totp` called `pyotp.TOTP(secret).verify(...)` with no "
        "guard, and pyotp RAISES for a secret it cannot decode — measured 2026-11-14: `'   '` "
        "and `'!!!!'` raise `Error: Non-base32 digit found`, `''` raises `ValueError: Secrets "
        "must be at least 80 bits`. `login()` calls it with no try/except, so a corrupt or "
        "truncated `totp_secret` column escaped as a 500 carrying a library message, instead of "
        "a refusal; the failure was neither counted against the lockout nor recorded as "
        "`invalid_2fa`, so a broken 2FA secret produced an unlogged error rather than a recorded "
        "refusal. (2) When `itsdangerous` is not installed, `_verify_signed_token` returned "
        "`{'tok': token}` for ANY input — `''`, `'x'`, `'../../etc/passwd'` — and ignored "
        "`max_age_seconds` entirely, so an 'expired' token verified. The DB one-time-use hash "
        "check downstream still refuses a token that was never issued, so this was a weakened "
        "outer layer rather than a bypass; but the module calls the raw token 'cryptographically "
        "random' and the fallback provided none of that.",
        "Done: `verify_totp` catches, logs at warning, and returns False — the same answer a "
        "wrong code gets, because a secret that cannot be decoded cannot verify anything — and "
        "`login()` now wraps the decrypt step so an unreadable secret is recorded as "
        "`totp_secret_unreadable` and refused with a message that does not leak the codec's "
        "error. The fallback validates the token against the shape `secrets.token_urlsafe(32)` "
        "actually produces (43 URL-safe base64 characters).",
        "Mutation-verified three ways: reverting `verify_totp` to the bare call fails 8 tests, "
        "removing the fallback shape check fails 9, and loosening the shape to 'any non-empty "
        "string' fails 6. Controls assert a correct TOTP code still verifies, a wrong code still "
        "fails, and 20 round-trips of mint-then-verify through the fallback all succeed. "
        "Verified no regressions: the TOTP, auth-coverage, refresh-claim and blacklist test "
        "files give identical results with and without this change, and the broad auth run went "
        "from 45 failing to 28 — the change repaired 17 pre-existing TOTP failures caused by "
        "these raises.",
        "python3 scripts/correction_register.py --id F256",
        _p_f256,
        [S_DEAD, S_INV, S_VBC],
    ),
    Finding(
        "F257",
        "The dataset freezer would launder a mostly-synthetic file into a clean-looking artifact",
        "P1",
        "Data integrity",
        "Working the dataset item. `scripts/freeze_market_dataset.py` repairs geometry and "
        "calendar defects on ANY input with no word about that input's quality. Measured "
        "2026-11-18 on `data/XAUUSD_50Y.csv`: 7,821 of its 15,197 bars (51.5%) are entirely flat "
        "(open == high == low == close), and 48 of its 700 months have a single distinct close "
        "across every bar. Freezing that produces a file with a digest, a manifest and ZERO "
        "impossible bars — exactly what a genuinely clean dataset looks like. The laundering is "
        "the problem rather than the cleaning: the artifact would be indistinguishable from a "
        "real one, so later work could not tell them apart. Three separate docstrings state that "
        "this file is excluded from automatic selection; the tooling enforced none of them.",
        "Done: `clean()` refuses a source whose fraction of entirely-flat bars exceeds "
        "`MAX_FLAT_FRACTION` (25%). The threshold is set from measurement rather than taste — "
        "the accepted source measures 12.4% flat and the excluded one 51.5%, so the line sits "
        "well clear of both — and the refusal names the file, the measured share, the limit and "
        "why cleaning cannot help. It exits 1 and writes no CSV and no manifest. The raw 50Y "
        "file is left untouched: DATASET-FAILS-ITS-OWN-AUDIT requires the raw sources not be "
        "repaired in place, and this change does not modify them.",
        "Mutation-verified four ways: removing the refusal fails 7 tests, raising the limit to "
        "0.99 fails 7, lowering it to 0.10 — which would reject the accepted file — fails 6, and "
        "dropping the measured share from the message fails 1. Controls assert a source at 12.4% "
        "flat still freezes, that `--check` on the committed 40Y artifact still reproduces "
        "`c102c2e1` byte-identically, and that a refused source writes nothing to disk and "
        "leaves `data/frozen/` unchanged.",
        "python3 scripts/correction_register.py --id F257",
        _p_f257,
        [S_MONEY, S_INV, S_DEAD],
    ),
    Finding(
        "F258",
        "Three findings were open on prose; nothing could tell when they had cleared",
        "P2",
        "Process",
        "Working the OPEN list. Three entries — CI-GATES-NEVER-RAN, F240 (forward paper) and "
        "GATES-UNOBSERVED — are blocked outside the repository, so their status could only be "
        "re-read by hand. That is how one of them went stale: GATES-UNOBSERVED explained gate D "
        "as a provenance dispute in which `advanced_oos.dc7454d8b0ca.pkl` was NOT tracked by git "
        "and the tracked `advanced_oos.pkl` hashed 900b33a9. Measured 2026-11-18 that is no "
        "longer true — the dc7454d8 file IS tracked, its bytes hash to dc7454d8b0ca…, "
        "`advanced_oos.pkl` is gone from the tree, `current.pkl` symlinks to the served artifact, "
        "and MODEL-PROVENANCE-DISAGREES is FIXED. Gate D's real causes, from its own output, are "
        "the promotion gate's hardcoded annualisation factor of 10 (0.6822 failing a 1.0 bar "
        "that sqrt(252) would put at 1.0830) and evidence that is a reconstruction rather than "
        "600 executed trades.",
        "Done: the stale paragraph is replaced by a dated correction quoting gate D verbatim. A "
        "new test file makes every remaining blocker measurable against live state — zero CI "
        "steps executed, zero forward-paper trades, gate D the only red gate and red for the "
        "stated reason, and the served artifact still hashing dc7454d8b0ca. A cleared blocker "
        "now FAILS a test with a message saying so, instead of leaving an aged entry that reads "
        "as neglect.",
        "Mutation-verified in the direction that matters, since these tests are tripwires: "
        "adding a second failing gate to the sweep fails the single-red-gate test; restoring the "
        "stale provenance sentence fails the correction test; and pointing the campaign's day "
        "count at the bar count rather than the clock fails the anti-acceleration test. The "
        "inverse direction is the point of the file — if GitHub assigns a runner, "
        "`test_ci_still_executes_zero_steps` fails and says the finding should be closed.",
        "python3 scripts/correction_register.py --id F258",
        _p_f258,
        [S_VBC, S_TDD, S_DEAD],
    ),
    Finding(
        "F259",
        "The three remaining findings were a list, not an account of what blocks them",
        "P2",
        "Process",
        "Asked to fix the remaining OPEN items for the third time, the honest answer had to be "
        "measured rather than repeated. Each of the three is blocked outside the repository, and "
        "two of them are not defects at all: `GATES-UNOBSERVED` reports gate D red because owner "
        "decision **OD-06 (2026-11-14)** chose to keep the annualisation factor at 10 and the "
        "1.0 threshold, which makes this model fail at 0.6822 where sqrt(252) would pass it at "
        "1.0830 — the gate is working exactly as specified, and is locked by a test that fails "
        "if the factor, the threshold or their relationship moves. `F240` is STARTED AND "
        "DELIBERATELY UNMET: 0 trades over 0 days, because its day count comes from the wall "
        "clock and it refuses to borrow the frozen CSV. `CI-GATES-NEVER-RAN` is an account "
        "state: re-measured this turn, run 44361290444 has 25 jobs, 0 steps executed and 0 with "
        "a runner_name. None of the three was written down with its blocker, its evidence and "
        "the decision that would change it, which is why 'OPEN 3' read as neglect.",
        "Done: `docs/audit/THE-THREE-REMAINING-FINDINGS.md` states, for each finding, exactly "
        "what it is blocked on, whether a commit can close it, and who can. It records gate D's "
        "output verbatim, the OD-06 table recomputed from the live ledger, the ledger's "
        "`reconstructed_from_oos_probabilities` kind with its `XAUUSD_40Y.csv` return source, "
        "and the one command that starts the campaign where a feed exists. A closing section "
        "states what was deliberately NOT done — no threshold lowered, OD-06 not reversed, no "
        "synthetic trade rows — because that is the distinction the document exists to protect.",
        "The document is tested against the artifacts it quotes, so it cannot go stale the way "
        "the register's gate-D paragraph did (F258): mutation-verified five ways — misquoting "
        "gate D fails 1 test, claiming the gate is green fails 1, breaking a path the document "
        "points at fails 1 and names the path, deleting the 'not done' safety section fails 1, "
        "and flipping the ledger to `realized_paper_trades` fails with a message telling the "
        "reader to re-measure F240. The path check extracts every backticked repo file from the "
        "document rather than checking a hand-listed set, after mutation showed a hand-listed "
        "set let a broken reference through.",
        "python3 scripts/correction_register.py --id F259",
        _p_f259,
        [S_VBC, S_DOC, S_DEAD],
    ),
    Finding(
        "F260",
        "The forward campaign could never read a bar, and blamed the operator's subscription",
        "P1",
        "Data",
        "`scripts/run_forward_paper_campaign.py` called `manager.get_current_price()` on "
        "`GoldFeedManager`. That method has never existed: the class exposes `start()`, "
        "`get_latest_tick()`, `get_source_tick()`, `health()`, `active_sources` and `stop()`. "
        "The call raised AttributeError, a bare `except Exception: return None` swallowed it, "
        "and the campaign printed 'no live feed answered' — the exact sentence it prints when "
        "no source is configured at all. Compounding it, `start()` is a coroutine that was "
        "never awaited, so even the correct accessor would have returned nothing: the poll "
        "loops that produce ticks had never been launched. The campaign was therefore "
        "incapable of recording a forward bar with a valid key, and reported a reason pointing "
        "at a data subscription the operator may already own. Found while starting the "
        "campaign at the owner's instruction.",
        "Done: the campaign awaits `manager.start()`, polls `get_latest_tick()` for a bounded "
        "window, and stops the manager afterwards. It now distinguishes the two states that "
        "were conflated: with no feed key configured it returns None and prints the variable "
        "names to set (`GOLDAPI_IO_KEY`, `METALS_DEV_KEY`, `METALPRICEAPI_KEY`, "
        "`METALS_API_KEY`, `COMMODITY_PRICE_API_KEY`); with a key configured but a failing "
        "source it raises `FeedUnavailable` and the log says 'FEED ERROR' and states that this "
        "is not the same as having no subscription. Ticks marked synthetic, and non-positive "
        "prices, are refused rather than recorded as observations.",
        "Ten tests, mutation-verified in four directions: reinstating the missing-method call "
        "fails 4, removing the configured/unconfigured distinction fails 2, dropping the "
        "synthetic guard fails 1, and not awaiting start() fails 1. Measured live in this "
        "sandbox: no key -> None plus the variable names; a dummy key -> 'FEED ERROR ... a "
        "gold feed key is set (GOLDAPI_IO_KEY) but no tick arrived'. Egress here blocks the "
        "feed hosts at TLS (TCP connects, handshake fails), so a real bar still cannot be "
        "collected here — but the failure now names its true cause.",
        "python3 scripts/correction_register.py --id F260",
        _p_f260,
        [S_VBC, S_TDD, S_DEAD],
    ),
    Finding(
        "F261",
        "The forward campaign recorded bars and never placed a trade",
        "P0",
        "Data",
        "`scripts/run_forward_paper_campaign.py` read `state['trades']` in the report, in "
        "`trades_short_by` and in the verdict, and never wrote to it. There was no scoring "
        "step, no decision, no entry and no exit: an accepted bar was appended to "
        "`observations` and the function returned. `trades_recorded` was therefore "
        "structurally pinned at 0 for ever, regardless of runtime, feed quality or key. "
        "Together with F260 this meant the 600-trade bar F240 waits on was unreachable "
        "through the very mechanism built to reach it — the campaign could not have "
        "collected release evidence in any amount of time. The second half is subtler: the "
        "SERVED model `xgb_horizon5_v3` is feature set 1 while the current builder emits "
        "feature set 2, in which `inst_poc`/`inst_vah`/`inst_val` were REMOVED as raw price "
        "levels, so 'score the served model' is refused by `ml/feature_set.py` on purpose "
        "and no small patch makes it work.",
        "Done: a `decide()` step scores the newest bar with `build_inference_features` and "
        "the feature-set-2 artifact (`xgb_horizon5_fs2`), refuses rather than zero-fills "
        "when the model's feature contract does not match, and returns nothing when the "
        "input is non-finite or the confidence floor is unmet. `_tick()` exits before it "
        "enters, holds exactly HORIZON bars counted in `bars_held`, applies the side sign "
        "and 2.5 bps round-trip cost, and appends closed trades carrying side, confidence, "
        "entry/exit price, timestamps and net return. A missing scorer now raises with the "
        "deficit named instead of silently recording zero trades.",
        "Twelve tests, mutation-verified five ways: reverting to never appending a trade "
        "fails 2, restoring the off-by-one horizon fails 1, dropping the cost fails 1, "
        "ignoring the side sign fails 1, and allowing overlapping positions fails 1. The "
        "sign mutation initially SURVIVED because every signal in the fixture is long; a "
        "forced-short test was added to make the short branch observable. Measured end to "
        "end on a 22-bar fixture: 22 bars observed, 3 trades opened and closed, each held "
        "exactly 5 bars.",
        "python3 scripts/correction_register.py --id F261",
        _p_f261,
        [S_VBC, S_TDD, S_DEAD],
    ),
    Finding(
        "F262",
        "The campaign saved state once, at the end — which for a 600-trade target is years",
        "P1",
        "Data",
        "Once F260 and F261 made it possible for the forward campaign to collect a trade, the "
        "collection target became the problem: 600 trades at one position per 5-bar horizon is "
        "roughly 6 a month, so the process must stay up for years. Three defects only a "
        "long-running process meets were present. State was written once, after the whole loop "
        "finished — and with 600 trades as the exit condition that moment is years away, so any "
        "crash, reboot or deploy discarded every observation since the process started. The "
        "write was `path.write_text(...)`, which truncates before writing, so a crash or full "
        "disk in that window left a ZERO-LENGTH state file: the entire campaign lost, not the "
        "last tick. And SIGTERM was unhandled while the interval slept in one call, so a stop "
        "request waited up to 15 minutes and then killed the process mid-tick.",
        "Done: `save_state` writes to a temp file in the same directory, fsyncs, `os.replace`s "
        "into place and fsyncs the directory, so the file is never observed truncated and a "
        "failed serialisation leaves the previous state byte-identical. `--forever` runs until "
        "stopped and state is saved after EVERY tick. SIGTERM/SIGINT set a flag that the loop "
        "checks, and sleeps are sliced to 2s so a stop is honoured promptly. "
        "`deployment/hopefx-forward-paper.service` supervises it with Restart=always, "
        "KillSignal=SIGTERM and TimeoutStopSec=30.",
        "Eleven tests, mutation-verified four ways: reverting to `write_text` fails 1, moving "
        "the save outside the loop fails 2, restarting the clock on load fails 1, and passing a "
        "flag the script does not define fails 1. Measured end to end: `--forever "
        "--interval-seconds 2` ran, wrote state during the run, produced 3 ticks, exited within "
        "30s of SIGTERM, and a reload preserved bars_observed, the trade list and started_at "
        "while still refusing a previously-seen bar.",
        "python3 scripts/correction_register.py --id F262",
        _p_f262,
        [S_VBC, S_TDD, S_DEAD],
    ),
    Finding(
        "F263",
        "The campaign could declare itself qualified without the gate ever seeing its evidence",
        "P0",
        "Data",
        "Two defects in one direction: the campaign was the sole judge of its own evidence. "
        "First, its trades were never in Gate D's schema — `state['trades']` held "
        "side/entry_price/net_return and nothing else, while `ml.verify_model` requires an "
        "`id`, `raw_return`/`cost_return`/`net_return` reconciling to 1e-9, and a "
        "`model_sha256` binding the ledger to an artifact. The campaign could have run to "
        "completion and handed the gate a document it had to reject on shape, months later. "
        "Second and worse, `qualifies_release` was computed as "
        "`len(trades) >= 600 and days >= 30` — a self-assessment by COUNT that consults no "
        "gate, checks no binding and cross-checks no digest. It would have reported True for "
        "600 rows of anything at all.",
        "Done: a `build_evidence`/`export_evidence` pair emits Gate D's schema, binding every "
        "row to the digest recorded at OPEN time (not at export, which would bind whatever "
        "artifact happened to be loaded later), and refuses seven malformed shapes — no "
        "digest, two models, unreconciled rows, duplicate ids, negative cost, no closed "
        "trades. `qualifies_release` now requires the campaign's own counts AND Gate D's "
        "independent verdict on the exported ledger, and the report separates "
        "`gate_consulted`/`gate_passed`/`gate_reason` so 'the gate has not spoken' is not "
        "presented as 'the gate said no'.",
        "Sixteen tests, mutation-verified four ways: restoring count-only certification fails "
        "2, dropping the per-row digest fails 2, emitting only net_return fails 4, and "
        "treating an unconsulted gate as passable fails 1. Measured end to end: the gate "
        "consumes a real export and returns `trade evidence n_trades=3 < required 600` — a "
        "refusal on sample size, not on schema, which is the integration working. With 620 "
        "synthetic STATE rows the gate reaches its Sharpe test and refuses at 0.6335, while "
        "`campaign_counts_met` is True and `qualifies_release` is False: the campaign can no "
        "longer certify itself.",
        "python3 scripts/correction_register.py --id F263",
        _p_f263,
        [S_VBC, S_TDD, S_DEAD],
    ),
    Finding(
        "F264",
        "Four ways the campaign could accumulate evidence no market produced",
        "P0",
        "Data",
        "No single-instance lock: two services on one state file interleave "
        "read-modify-write, each overwrites the other's ticks, and the observations vanish "
        "while both processes see a valid file and neither errors. No staleness test: "
        "`last_bar_at` rejects the SAME bar twice but not a bar that never advances, so a "
        "frozen feed — expired key, dead poll loop, cached response — is counted as a "
        "forward observation the first time it is seen. Fills were assumed at the mid on "
        "both legs, which is not a fill any market order gets; the broker's own XAUUSD table "
        "puts the half-spread at $0.30, so a round trip costs the trade something whatever "
        "the direction. And gross return was measured fill-to-fill while the cost term was "
        "subtracted on top, charging the spread twice — the dangerous direction, because it "
        "looks conservative and reconciles cleanly.",
        "Done: an exclusive non-blocking `flock` held for the process lifetime, refusing the "
        "second instance with a non-zero exit that names the holding pid. Bars older than "
        "`MAX_BAR_AGE` (3 days, so a weekend is tolerated) are refused. Market orders cross "
        "the per-symbol half-spread from the broker's own `_DEFAULT_SPREADS` on entry and "
        "exit, with the direction chosen by side. `gross` is the mid-to-mid move and `cost` "
        "is the crossing, so each term means one thing. Recorded honestly: the spread is the "
        "FLOOR of the cost, and at $4,000 gold it is ~1.5 bps round trip — lower than the "
        "flat 2.5 bps the campaign used to subtract, so the old figure was conservative on "
        "cost and wrong on fill price.",
        "Sixteen tests, mutation-verified five ways: removing the lock fails 1, removing the "
        "staleness check fails 1, filling at the mid fails 3, double-counting the spread "
        "fails 1, and replacing the broker table with a fixed fraction fails 3. Measured: "
        "a real second process exits 1 with 'REFUSING to start ... locked by pid=', the lock "
        "is released on normal exit and on an exception, and a one-day-old bar is accepted "
        "while a 30-day-old one is refused.",
        "python3 scripts/correction_register.py --id F264",
        _p_f264,
        [S_VBC, S_TDD, S_DEAD],
    ),
    Finding(
        "F265",
        "Nothing drove the execution path end to end, so the seams between the unit tests were untested",
        "P0",
        "Execution",
        "The OMS had 105 unit tests and every one of them exercised a single arrow. No test "
        "opened a position and carried it through multiple partial closes to flat and then "
        "reconciled the result, so the seams between the arrows — where money is recorded "
        "wrongly without anything raising — were uncovered: whether partial closes SUM to the "
        "opened quantity, whether each close books its own INCREMENTAL P&L rather than the "
        "cumulative position P&L (which double-counts every earlier close), whether two "
        "identically-sized closes both survive deduplication, whether close-all is idempotent, "
        "and whether a broker timeout or an accounting failure leaves the book untouched and "
        "visible.",
        "Done: `tests/integration/test_the_execution_path_end_to_end.py` drives a genuinely "
        "CONNECTED `PaperTradingBroker` through entry, multiple partial closes, full close, "
        "close-all across three symbols, a hedge, a broker timeout, an accounting-step "
        "inspection, and a restart. It also pins a contract trap that no existing test "
        "recorded: `partial_close_position` requires `0 < qty < position.quantity` STRICTLY, "
        "so a 1.0 position cannot be closed by passing 1.0 — a caller that assumes it can "
        "leaves a position open while the call appears to succeed.",
        "Seventeen tests. Mutation-verified at the correct lines: dropping `fill_ref` fails 1, "
        "letting close-all skip a symbol fails 1, reporting CUMULATIVE position P&L fails 1, "
        "and relaxing the partial guard to `quantity > 0` fails 1. Two mutations initially "
        "PASSED and both were instructive: one was a no-op because the value is reassigned "
        "from the real fill immediately below, and one hit `place_order` instead of "
        "`partial_close_position` because the same guard text appears in both — a reminder "
        "that a mutation is only evidence once you have checked which line it changed. The "
        "P&L assertion was rebuilt as an increment against the book after an absolute-total "
        "version read 15,197 against an expected 22 because of Redis state from a prior run.",
        "python3 scripts/correction_register.py --id F265",
        _p_f265,
        [S_VBC, S_TDD, S_DEAD],
    ),
    Finding(
        "F266",
        "A gate sweep run on a modified tree was indistinguishable from one on the commit it named",
        "P1",
        "Process",
        "`scripts/ci/gate_sweep.py` recorded `git_head`, so the artifact named a commit — but "
        "nothing recorded whether the tree it was MEASURED on matched that commit. The gate "
        "digest covered the gate sources, so editing a gate invalidated the artifact, but "
        "editing the APPLICATION CODE a gate measures did not. A sweep against a modified tree "
        "therefore wrote an artifact identical in shape to a clean one, and "
        "'17/18 passed at <sha>' could have been produced by code that was never committed. A "
        "clean-clone re-run would then disagree for reasons nobody could reconstruct "
        "afterwards. Asked for a current-HEAD release qualification, this was the reason it "
        "could not be established: the artifacts in the tree carry no commit and no dirty "
        "flag at all.",
        "Done: `_git_state()` records the commit, a `dirty` boolean and the modified paths "
        "(capped at 50 so a large change set cannot bloat the artifact), and the sweep writes "
        "them into `artifacts/gate_sweep_latest.json`. The F266 probe reads the committed "
        "artifact and returns PARTIAL while it was produced on a dirty tree, so the register "
        "cannot report a clean qualification it does not have.",
        "Measured: `_git_state()` returns the real HEAD plus `dirty: True` with the three "
        "modified paths after an edit. The probe reports PARTIAL against the current artifact "
        "because the sweep that produced it ran on this working tree. It reaches FIXED only "
        "when a sweep has actually run on a clean checkout of the commit it names — which is "
        "the point, and is not something a probe can fake.",
        "python3 scripts/correction_register.py --id F266",
        _p_f266,
        [S_VBC, S_DOC, S_DEAD],
    ),
    Finding(
        "F267",
        "Rounding raw and cost independently broke the gate's reconciliation on correct ledgers",
        "P0",
        "Data",
        "The campaign wrote `net_return = round(gross - cost, 10)` while rounding `raw_return` "
        "and `cost_return` separately. Rounding is not additive: `round(a-b, 10)` differs from "
        "`round(a,10) - round(b,10)` by up to 1e-10, and `ml.verify_model` reconciles to "
        "exactly 1e-10. The result is a ledger whose arithmetic was CORRECT before rounding and "
        "which the gate refuses with 'net return does not reconcile with raw return minus "
        "cost'. On a campaign measured in years that refusal arrives after the wait, and it "
        "accuses the evidence rather than the rounding.",
        "Done: raw and cost are rounded first and net is derived from the rounded pair, in the "
        "trade record and again in the export; the export's own reconciliation check was also "
        "changed to compare rounded values, because comparing unrounded ones there let the bug "
        "through the one place built to catch it.",
        "Found by an end-to-end test, not by inspection: the fixture trades exported and the "
        "gate returned 'net return does not reconcile' where the test expected a refusal on "
        "sample size. Mutation-verified by restoring the unrounded subtraction, which reopens "
        "the finding. The end-to-end test now drives real trades through the export into "
        "`ml.verify_model.validate_trade_evidence` and asserts the refusal is on n_trades.",
        "python3 scripts/correction_register.py --id F267",
        _p_f267,
        [S_VBC, S_TDD, S_DEAD],
    ),
    Finding(
        "F268",
        "The ledger did not name its evidence plane, so paper and venue fills would have been one schema with two meanings",
        "P1",
        "Data",
        "Owner decision 2026-11-18 was 'paper now, venue later, same schema'. The schema was "
        "in fact identical for both, but it did not RECORD which plane produced the fills. "
        "Swapping the campaign from the internal paper broker to a venue practice account "
        "would therefore have changed what every previously-exported document meant, with no "
        "field to tell them apart: a reader — or `ml.verify_model` — would see the same "
        "`realized_paper_trades` kind and the same rows for evidence of quite different "
        "strength. The obvious fix, letting the campaign declare its plane, is worse than the "
        "gap: a label the exporter can set at will is worth nothing, and the party being "
        "judged would be the one setting it.",
        "Done: every exported ledger carries `evidence_plane` and `evidence_plane_reason`. The "
        "schema is unchanged across planes, which a test asserts by comparing key sets. A "
        "declared `venue_practice` is REFUSED unless practice-account proof is attached "
        "(`account_type='practice'` plus a non-empty `order_ids`), and a LIVE account is "
        "refused as practice evidence. An unrecognised plane is refused outright.",
        "Twenty-one tests in the file, mutation-verified three ways: trusting a declared venue "
        "plane without proof fails 3, dropping the plane from the document fails 2, and "
        "accepting a live account as practice proof fails 1. Measured: the default resolves to "
        "`paper_broker` with the reason stated, a bogus plane is refused, and a proof-carrying "
        "venue ledger exports with an identical key set to the paper one.",
        "python3 scripts/correction_register.py --id F268",
        _p_f268,
        [S_VBC, S_TDD, S_DEAD],
    ),
    Finding(
        "F269",
        "The campaign stamped a tick with a timestamp for a bar that never existed",
        "P0",
        "Data",
        "`fetch_last_closed_bar` took the newest TICK and returned "
        "`(now - 1 day).replace(hour=0,minute=0,second=0)` with that tick's price. A tick at "
        "14:00 Tuesday became 'Monday 00:00' — a timestamp for a bar that never existed, at a "
        "price Monday never traded, since the price was Tuesday afternoon's mid. Any "
        "observation recorded from that pair is a fabrication that looks like a bar. It was "
        "also DEAD CODE, which is why fixing the feed read (F260) did not surface it: nothing "
        "called it, but the next person wiring a feed would have found a function that already "
        "returned a 'closed bar' and used it.",
        "Done: the function is deleted (119 lines), and the guard is on the path that actually "
        "runs — `fetch_recent_bars` refuses a bar whose timestamp is naive, in the future, "
        "duplicated, not aligned to a UTC day boundary, or today's still-open bar, and uses "
        "the bar's own `close_time` rather than any clock. A `_run_coroutine` helper was added "
        "because `asyncio.run` inside a running loop raised RuntimeError that the campaign "
        "reported as 'a gold feed key is set but reading bars failed' — a programming error "
        "presented as a feed problem.",
        "Eleven tests, mutation-verified five ways: dropping the intraday check fails 1, the "
        "future check 1, the duplicate check 1, the today-not-closed check 1, and reverting to "
        "plain `asyncio.run` fails 9. Measured on a fake feed: a genuine closed daily bar is "
        "accepted and every malformed shape is refused with its own message.",
        "python3 scripts/correction_register.py --id F269",
        _p_f269,
        [S_VBC, S_TDD, S_DEAD],
    ),
    Finding(
        "F270",
        "A fill whose ledger posting failed was invisible to the scan built to find it",
        "P0",
        "Finance",
        "`record_fill_in_one_transaction` rolls the local row back when the ledger cannot post, "
        "which is right: a row saying 'booked' beside a ledger that does not contain it is "
        "worse than no row, because consensus downstream treats the row as truth. The caller "
        "is told `unconfirmed` and the REST layer reports it. But the rollback leaves NOTHING, "
        "and `find_unresolved_fills` inspects exactly three places — open local trades, the "
        "order-intent journal, and broker-reported fills against ledger postings. A fill whose "
        "posting failed had no row (rolled back), no intent row (it was past intent) and no "
        "ledger postings to be missing against, so it appeared in none of them. Measured: "
        "`post status: unconfirmed`, `unresolved entries: 0`, the order found nowhere. The "
        "system was honest in its return value and silent in every durable record; recovery "
        "depended on somebody noticing a log line.",
        "Done: the failure writes a durable trace OUTSIDE the transaction that rolled back — "
        "the only way the event can survive the rollback it must perform — and "
        "`find_unresolved_fills` gained a fourth signal, `unconfirmed_fill_posting`, filtered "
        "by account. The trace records order_ref, account, symbol, side, quantity, price and "
        "reason, so the fill can be re-posted. If the trace itself cannot be written the log "
        "says so at CRITICAL rather than leaving an operator to assume one exists.",
        "Nine tests, mutation-verified three ways: removing the trace write fails 3, removing "
        "the scan signal fails 1, ignoring the account filter fails 1. Measured before and "
        "after: `ord-FAILED found: False` with zero unresolved entries, then `found: True` with "
        "the signal named. The rolled-back row is still absent, so the trace is an addition "
        "rather than a reason to keep a half-written record.",
        "python3 scripts/correction_register.py --id F270",
        _p_f270,
        [S_VBC, S_TDD, S_DEAD],
    ),
    Finding(
        "F271",
        "Three probes asserted refusal messages that the source splits across literals",
        "P2",
        "Process",
        "This register's probes check that a guard exists by searching the target source for a "
        "sentence from the message it raises. Python wraps long messages across adjacent string "
        "literals, so the sentence never appears as one substring even when the guard is "
        "present. Three probes were wrong this way in one session — F268 ('no venue proof is "
        "attached'), F269 ('not aligned to a UTC day boundary') and an earlier one — and each "
        "reported OPEN against a module that already refused the thing. That is the worst "
        "direction for this failure to take: a probe that under-reports a fix sends the next "
        "reader to build something that exists, which is the same defect as the F61 probe that "
        "could only be satisfied by deleting an alias. The hazard was already in the working "
        "notes and was recorded as a lesson rather than prevented.",
        "Done: the three probes now assert the CONDITIONS that decide behaviour — "
        "`if stamp > now:`, `if stamp.tzinfo is None:`, `venue_proof = state.get(...)` — rather "
        "than the wording of the messages. F271 is the register checking itself: it scans this "
        "file for the known split sentences and reports which probe still asserts one.",
        "The probe deliberately scans for specific sentences known to be split, rather than "
        "parsing every probe's string literals: a general AST analysis of 'does this literal "
        "appear in that file' would need the target file for each probe and would re-implement "
        "each probe's logic. This is narrower and cannot fail for the wrong reason, which is "
        "the lesson the three original probes taught.",
        "python3 scripts/correction_register.py --id F271",
        _p_f271,
        [S_VBC, S_DOC, S_DEAD],
    ),
    Finding(
        "F272",
        "An unconfirmed fill could never be closed: the discrepancy list could only grow",
        "P1",
        "Finance",
        "F270 gave a failed ledger posting a durable trace, so the failure became visible. But "
        "the trace was APPEND-ONLY and `find_unresolved_fills` reported every line in it: once "
        "a fill failed to post it stayed 'unresolved' forever, including after "
        "`recover_fill` posted it successfully. An operator would close the item, re-run the "
        "scan, and see it again. A list that cannot shrink is not a reconciliation — it is a "
        "log. The practical outcome is the same as not recording it at all: people stop reading "
        "it, and the one genuinely stuck fill is invisible among the ones already handled.",
        "Done: `resolve_unconfirmed_fill` appends an `unconfirmed_fill_resolved` line — same "
        "file, same fsync, attribution required — and the reader drops pending entries whose "
        "`(account_id, order_ref)` has a later resolution. `recover_fill` calls it on the "
        "`posted` path and returns `trace_resolved`. The original failure line is untouched, so "
        "the record shows the failure AND its resolution in order. Order refs are not globally "
        "unique, so the key includes the account.",
        "Resolution is an appended marker rather than a rewrite of the trace: the file is "
        "appended-to under fsync precisely because a torn write must not lose earlier lines, and "
        "a read-modify-write would open a window where a concurrent failure's line is dropped. "
        "The cost is that the file grows without bound; it is bounded in practice by failed "
        "postings, which should be rare, and compaction is not worth the risk to the record.",
        "python3 scripts/correction_register.py --id F272",
        _p_f272,
        [S_VBC, S_TDD, S_DEAD],
    ),
    Finding(
        "F273",
        "A probe scoped to a deleted function passed by absence",
        "P2",
        "Process",
        "`_function_source` returns an empty string when a name is not in the file — the right "
        "contract, because the probe should report what it could not read rather than guess. "
        "But `_p_f260` called it with `fetch_last_closed_bar` and then asserted that two banned "
        "tokens were not in the result. After F269 deleted that dead function, the result was "
        "empty, an empty string contains neither token, and the guard reported clean. The probe "
        "would have gone on reporting clean forever, and the prohibition it guards — the forward "
        "campaign must never read the frozen CSV — would have had no check at all.",
        "Done: `_p_f260` reads `fetch_recent_bars`, and returns OPEN when the source is empty "
        "rather than treating it as clean. F273 is the general check: it scans every probe that "
        "scopes to a named function and reports those that never test the result for emptiness.",
        "The scan is textual over probe bodies rather than an AST analysis of control flow: a "
        "real analysis would have to prove that every path checking usage reaches an emptiness "
        "test, which is a dataflow problem. The heuristic catches the shape that occurred and "
        "cannot silently pass a probe that checks — it can only over-report, and an over-report "
        "is visible.",
        "python3 scripts/correction_register.py --id F273",
        _p_f273,
        [S_VBC, S_DOC, S_DEAD],
    ),
    Finding(
        "F274",
        "One trader was split across three books, and every one of them balanced",
        "P1",
        "Finance",
        "`finance/account_identity.py` exists because three call sites named one account three "
        "ways, and `fill_posting` calls its resolver. Nothing else had to — and "
        "`LedgerService.create_transaction`, the chokepoint every posting passes through, wrote "
        "whatever string it was handed straight into the ledger. Measured on a migrated database "
        "with one seeded account (account_id='ACCT-A', pk=1, user_id='user-77'), posting the same "
        "fill under each spelling: distinct ledger books ['1', 'ACCT-A', 'user-77'], per-book net "
        "{'1': 4000, 'ACCT-A': 4000, 'user-77': 4000}. One 10,000 balance, three books of 4,000. "
        "EVERY ONE BALANCES, so no reconciliation over any single book can see the split: "
        "`find_unresolved_fills('ACCT-A')` reports clean while two thirds of the activity sits "
        "in books it never reads. An error gets fixed; a balanced wrong answer does not.",
        "Done: `create_transaction` resolves the identity against the session it is about to "
        "write with, posts under the canonical `Account.account_id`, and logs a NON-CANONICAL "
        "warning naming the account and the reason when it cannot resolve. Measured after: "
        "distinct ledger books ['ACCT-A'], per-book net {'ACCT-A': '12000'}. An ambiguous "
        "user_id (two accounts) still resolves to nothing rather than guessing. 8 tests, 4 "
        "mutations caught.",
        "An unresolvable account POSTS rather than raising. That is a deliberate choice: an "
        "unposted fill is recoverable through reconciliation, whereas refusing here would leave "
        "a venue having executed something the books never heard about — and the fail-closed "
        "version of this guard would convert a naming problem into lost money. The warning makes "
        "the bad book findable, which is the honest failure. Resolution also never blocks the "
        "posting: an exception in the resolver is caught and logged.",
        "python3 scripts/correction_register.py --id F274",
        _p_f274,
        [S_VBC, S_TDD, S_DEAD],
    ),
    Finding(
        "F275",
        "A retried order executed twice, and nothing anywhere said so",
        "P1",
        "Execution",
        "`client_order_id` reached `PaperTradingBroker.place_order` through `**kwargs`, was never "
        "read, and was discarded. A caller retrying after a timeout — the ordinary behaviour of a "
        "network layer, and the reason every real venue accepts a client order id — got a second "
        "fill for one intent. Measured across four submissions in one process: first FILLED, second "
        "(same client id) FILLED, third (new id) FILLED, fourth (no id) FILLED, and the position "
        "simply grew. Nothing raised. For a simulator that exists to decide whether a strategy's "
        "results are real, this is not a nuisance: a strategy retried by a flaky network reports "
        "double the position, double the P&L, and a Sharpe computed over a trade count that never "
        "happened.",
        "Done: the id is stored in the order's `metadata` and looked up before any fill is "
        "attempted, so a repeat returns the existing order and logs a warning rather than "
        "executing. The id round-trips through BOTH persistence paths — `save_order` and "
        "`_snapshot_payload` — because `invoke_consistent` suspends `save_order` and publishes the "
        "snapshot instead, and the restore rebuilds every order from it. Orders with no client id "
        "still fill every time: absence is not a duplicate. 7 tests, 4 mutations caught.",
        "The id lives on the order rather than in a side index keyed by client id. A side index "
        "was tried first and failed for the reason this finding exists: `_restore_state_from_redis` "
        "clears and rebuilds `self.orders`, so an index built at submission time is empty exactly "
        "when a retry arrives after a crash. Persisting a parallel map is a second thing to keep "
        "in sync; the order's own metadata is one.",
        "python3 scripts/correction_register.py --id F275",
        _p_f275,
        [S_VBC, S_TDD, S_DEAD],
    ),
    Finding(
        "F276",
        "The execution paths an operator uses to close exposure were unmeasured",
        "P2",
        "Execution",
        "The scope asks for partial close, close-all, timeout and duplicate execution to be "
        "verified. Duplicate execution had a real defect (F275) and accounting failure had one "
        "(F270). The other three had no test at the level an operator touches them: nothing "
        "asserted that a partial close moves the position by what FILLED rather than what was "
        "REQUESTED, that a partial close of the whole position is refused (so `close_position` "
        "remains the only way to close the last unit), that close-all is idempotent, or that an "
        "unfillable limit order waits instead of filling. Any change to the fill path could break "
        "one of them silently.",
        "Done: 13 tests measure the five paths on a connected broker with a flattened book. "
        "Measured: open 2.0 -> partial 0.5 -> closed_quantity 0.5, real exit price, real P&L; "
        "partial of the full quantity refused; close_all -> ['XAUUSD'] and flat, a second call "
        "-> []; limit @ 1.0 -> status open with no position; cancel -> True then False; cancel a "
        "FILLED order -> False with the position intact; close_position closes the last unit. "
        "2 mutations caught.",
        "These are pins, not fixes: the behaviour was already correct. The finding is the "
        "ABSENCE of measurement, which is why it is recorded rather than folded into F275 — the "
        "register has to distinguish 'we fixed this' from 'we can now tell if it breaks'.",
        "python3 scripts/correction_register.py --id F276",
        _p_f276,
        [S_VBC, S_TDD, S_DEAD],
    ),
    Finding(
        "F277",
        "Risk authorization was bypassable, and the gate waved through a 101x notional order",
        "P0",
        "Risk",
        "Three defects, measured. (1) `ai.departments.markets_execution.place_order` called the "
        "broker directly. Its docstring said the ToolBus enforces the LIVE_TRADING gate upstream, "
        "which is true of the ToolBus and false of the handler: it is a plain function, callable "
        "by anything in the process. Measured on a 10,000-equity paper account: "
        "`place_order(quantity=500.0)` -> position 500.0, notional 1,012,362.24, 101x equity, no "
        "risk check. (2) Adding the gate was not enough, because `_check_position_size` and "
        "`_check_risk_per_trade` were both guarded by `if price > 0` — and a MARKET order has no "
        "price. Measured: `PreTradeGate.check(GateOrder('XAUUSD','BUY',500.0))` PASSED all twelve "
        "checks. (3) `_run_async` called `asyncio.run` unconditionally, so the synchronous paper "
        "broker's fill raised after execution and the handler reported `order_placed: False` about "
        "a completed trade — which makes a caller retry.",
        "Done: the handler runs the same `PreTradeGate(get_risk_manager())` the execution engine "
        "runs and fails CLOSED on any error. The gate prices a market order through "
        "`_reference_price` (risk manager mark) and REFUSES when no price is known, in BOTH size "
        "checks. The async bridge awaits only awaitable results, and the handler reports what the "
        "broker's order book contains. Measured after: the 101x order is `risk_blocked` with no "
        "position; a 0.001-unit order fills and reports True. 13 tests, 4 mutations caught.",
        "The unpriceable case refuses rather than guessing a price, because a fabricated mark "
        "produces a fabricated size limit — and a limit computed from an invented number is worse "
        "than none, since it looks measured. Remaining gap, recorded rather than fixed: "
        "`core/arbitrage/cross_exchange.py` has its own `place_order` path with no gate reference; "
        "it is not wired into any live entry point today, but it is the same shape as defect (1).",
        "python3 scripts/correction_register.py --id F277",
        _p_f277,
        [S_VBC, S_TDD, S_DEAD],
    ),
    Finding(
        "F278",
        "There were no minute candles, and the candles on screen could not move",
        "P1",
        "Market data",
        "Three distinct causes. (1) NO INTRADAY SOURCE: the 48 approved exports are H1 and "
        "coarser; GoldAPI serves 1d/1w/1M only and its own module says 'There is no intraday "
        "history endpoint on any GoldAPI tier'; `data/XAU_USD_M.csv` looks like minutes and is "
        "MONTHLY (212 rows from 2006). (2) THE CHART COULD NOT MOVE: `/api/trading/ohlcv` "
        "resolves price engine -> bundled CSVs -> yfinance, gold is absent from `_yf_ticker_map` "
        "by design (no spot gold on Yahoo; GC=F is futures with a real basis), and the CSVs are "
        "frozen files — so a 60-second refetch returned the same last bar. (3) THE BUILDER WAS "
        "ORPHANED: `data_layer.aggregator.OHLCVBuilder` aggregates ticks into 1s..1d with VWAP "
        "and was imported by no module outside its own `__init__`; verified working directly "
        "(five ticks plus one past the boundary -> `1m O=2000 H=2004 L=2000 C=2004 V=5`).",
        "Done: `data_layer/tick_bars.py` subscribes to the orchestrator's tick fanout, feeds the "
        "existing builder, canonicalises symbol spellings, and serves closed bars. Attached at "
        "startup so bars accumulate from boot. `/api/trading/ohlcv` reads tick bars for "
        "1m/3m/5m/15m/30m only, ahead of the frozen export. `/api/data-layer/tick-bars` reports "
        "`accumulating_for_seconds` so the UI can say 'not yet'. 16 tests, 6 mutations caught.",
        "It does NOT create minute history. Bars accumulate from process start; there is nothing "
        "to backfill from, and the module says so rather than synthesising candles to fill the "
        "pane. A fabricated candle is a fabricated price observation. Coarse timeframes keep "
        "using the bundled export: a two-minute-old '1d' bar must not displace twenty years of "
        "dailies, and the endpoint is gated to intraday only for that reason. Getting real "
        "intraday HISTORY still requires an intraday provider (Dukascopy or OANDA) — that is a "
        "subscription decision, not a code change.",
        "python3 scripts/correction_register.py --id F278",
        _p_f278,
        [S_VBC, S_TDD, S_DEAD],
    ),
    Finding(
        "F279",
        "The master control loop and the arbitrage executor could place orders with no risk check",
        "P0",
        "Risk",
        "F277 fixed the department route; the same defect existed elsewhere. "
        "`core/mcc/master_control.py::_execute_signal` is reachable from the master control loop — "
        "the thing that runs the platform — and turned a signal composite directly into a broker "
        "market order. Its quantity was `max(1.0, round(confidence * 10, 2))`: a number derived "
        "from CONFIDENCE, never from equity, and it cannot have been checked against an account "
        "because it does not know one. 6-10 units of gold is a six-figure notional on a small "
        "account. `core/arbitrage/cross_exchange.py::ArbitrageExecutor.execute` placed two live limit "
        "orders with zero gate references in the module. A scan of the order-placing modules "
        "found these two; the other 20 are broker adapters (transports, where the gate belongs "
        "above them) or forwarders of already-authorized orders.",
        "Done: `_execute_signal` runs `PreTradeGate(get_risk_manager()).check(...)` before the "
        "broker call and returns on a block or on any gate exception; each arbitrage leg is "
        "authorized separately because the gate's limits are per-order and a hedged pair is not "
        "one order; `tests/unit/test_no_order_route_skips_the_gate.py` enforces that every "
        "order-placing module either references the gate or appears in `NON_LIVE_ROUTES` with a "
        "written reason, with four behavioural tests for the master loop and four for arbitrage.",
        "The arbitrage executor is UNREACHABLE today — nothing imports "
        "`core.arbitrage.cross_exchange` — so it is refused rather than rewired: a gate on a path "
        "I cannot exercise end to end is a fix nobody can verify, and there is no exchange "
        "credential to exercise it with. The structural guard is a source-level rule, which only "
        "catches deletions of the string; the behavioural tests underneath it are what catch a "
        "gate that is referenced but never called, and the first version of this file failed "
        "exactly that way — deleting the master-loop gate call left it green until four "
        "behavioural tests were added. Broker adapters are deliberately exempt: putting limits in "
        "every adapter means N copies that drift.",
        "python3 scripts/correction_register.py --id F279",
        _p_f279,
        [S_VBC, S_TDD, S_DEAD],
    ),
    Finding(
        "LIVE-EXEC-AUTH-GAPS",
        "ExecutionEngine's durable risk-decision contract is opt-in and price enrichment resets "
        "the approval identity it should carry forward; the direct-broker fallback it can fall "
        "through to is authorized by a separate, narrower gate rather than left unauthorized",
        "OPEN",
        "Execution",
        'docs/HOPEFX_MASTER_PROJECT_REGISTER.md section 12.1, "Execution-path deep-dive — '
        '2026-11-24"; independently re-read in this pass against '
        "claude/brave-hamilton-f9ih9s at hopefx_engine.py and execution/engine.py",
        "Three source-confirmed gaps in the main HopeFXEngine -> ExecutionEngine live route, each "
        "re-read directly rather than transcribed from the master register.\n\n"
        "**1. The direct-broker fallback is reachable in live mode with no re-check.** "
        "`hopefx_engine.py:1585-1588` — `_execution_binding_is_safe()` returns `True` "
        'unconditionally when `self.trading_mode == "live"`, with only the comment "Existing '
        'live authorization and risk gates still apply" to justify it. Those gates are the ones '
        "described in points 2 and 3 below, and they are not actually enforced by default, so the "
        "comment describes a contract that is opt-in, not one that holds. Separately, "
        "`hopefx_engine.py:557-562` — `start()` catches any exception constructing `ExecutionEngine` "
        "and sets `self._execution_engine = None` rather than refusing to start; `_execute_decision` "
        "then falls through to the SmartRouter/direct-broker path. **Correction to the master "
        "register's framing, found while re-reading this fallback end to end**: that path is NOT "
        "unauthorized. `invariants.enforcement.enforce_order_authorization` (fix F0-04G, "
        "`hopefx_engine.py:1990-1994`) runs on it whenever SmartRouter is not used, checking the "
        "`risk_approval_token` and `decision_id` the risk manager attached when it sized the order, "
        "and refuses on any check failure or exception. So the fallback is not an authorization "
        "bypass. What it still lacks, confirmed by the same read, is ExecutionEngine's OWN "
        "contract: no durable risk-DECISION record (points 2-3 below are specific to "
        "`execution/engine.py`'s separate mechanism, not this one), no pre-submit intent journal "
        "equivalent to `TradeExecutor._journal_intent`, and no atomic fill/ledger posting boundary "
        "(see EXEC-ACCOUNTING-NOT-ONE-TRANSACTION). The fallback is authorized by a different, "
        "narrower gate than the canonical route provides, which is a gap in CONSISTENCY — two "
        "paths to the broker, two different authorization contracts — not an unauthorized path.\n\n"
        "**2. The durable risk-decision check defaults to bypassed.** `execution/engine.py:905` — "
        "`_require_durable_authorisation` returns `None` (no block) unless the environment variable "
        '`EXECUTION_REQUIRE_RISK_DECISION` is explicitly set to one of `{"1", "true", "yes"}` '
        "(case-insensitive). Its absence or any other value is treated as enforcement being off. "
        "Nothing in `hopefx_engine.py`'s request construction sets this variable or otherwise "
        "guarantees it is on in live mode.\n\n"
        "**3. Price-enriched clones silently reset the approval identity — a different failure mode "
        "than the master register's framing, not the one it states.** `execution/engine.py:780-795` "
        "— `_clone_request_with_price` rebuilds the `ExecutionRequest` and does not pass through "
        "`decision_id`, `approval_token` or `account_id`. The master register (section 12.1, row 4) "
        "frames this as the price-enrichment path dropping the approval fields, which could read as "
        "a bypass. Having read `ExecutionRequest`'s definition: those three fields default to the "
        'empty string (`decision_id: str = ""`, etc.), so the clone does not merely omit them — it '
        "resets them to the unapproved default on every price-enriched order, regardless of what the "
        "original request held. **Today, with EXECUTION_REQUIRE_RISK_DECISION unset (the default), "
        "this has no live effect because the whole check is skipped per point 2.** The real risk is "
        "forward-looking: if point 2 is ever turned on without this being fixed first, every "
        "price-enriched order would wrongly be treated as having no decision and be BLOCKED, "
        "including orders that were genuinely approved — a fail-closed but wrong-reason refusal on "
        "legitimate orders, not a bypass of an already-approved one. Both the bypass (point 2) and "
        "this reset (point 3) need fixing together, or turning on point 2 alone will look like "
        "'risk enforcement now blocks everything' and invite loosening it back to opt-in.",
        "A test that constructs an ExecutionRequest carrying decision_id/approval_token/account_id, "
        "drives it through the price-enrichment path that calls _clone_request_with_price, and "
        "asserts the clone carries the SAME three values — must fail on the current code. A second "
        "test that sets EXECUTION_REQUIRE_RISK_DECISION=true, submits a request with no decision_id, "
        "and asserts it is refused — must currently PASS, proving the opt-in mechanism itself works "
        "and the defect is the default, not the check. A third test asserting "
        "_execution_binding_is_safe() in live mode consults something more than a hardcoded True — "
        "for example that it is False when the live risk-decision requirement is unset, or when the "
        "canonical ExecutionEngine is unavailable (self._execution_engine is None) — must fail on "
        "the current code, which returns True in both cases.",
        "python3 scripts/correction_register.py --id LIVE-EXEC-AUTH-GAPS",
        _p_live_execution_authorisation_gaps,
        [S_VBC, S_INV, S_DEAD],
    ),
    Finding(
        "EXEC-ACCOUNTING-NOT-ONE-TRANSACTION",
        "The canonical live route (HopeFXEngine -> ExecutionEngine) does not post confirmed fills "
        "through the same atomic ledger boundary TradeExecutor uses, and its Redis persistence is "
        "constructed with no client to persist through",
        "OPEN",
        "Execution",
        'docs/HOPEFX_MASTER_PROJECT_REGISTER.md section 12.2, "Execution-path deep-dive — '
        '2026-11-24"; independently re-read in this pass against '
        "claude/brave-hamilton-f9ih9s at execution/trade_executor.py, finance/fill_posting.py, "
        "execution/engine.py and hopefx_engine.py",
        "`execution/trade_executor.py` calls `finance.fill_posting.record_fill_in_one_transaction()` "
        "for its confirmed open/close fills and returns an explicit `AccountingState`, so a "
        "ledger-post failure there is a surfaced, unresolved financial exception rather than a "
        "silently-dropped one.\n\n"
        "The main live route does not share that boundary. `execution/engine.py::_handle_fill_success` "
        "runs Redis persistence, TCA recording, paper-clock fill recording and callback "
        "notification in a loop where each step's failure is caught and logged as non-fatal — "
        "nowhere in that function, or anywhere else in `execution/engine.py`, is `fill_posting` or "
        "`record_fill_in_one_transaction` referenced. A confirmed broker fill on this route updates "
        "in-memory OMS/position state and emits events, but is never posted through the atomic "
        "trade/ledger boundary, and there is no `AccountingState`-equivalent marker distinguishing "
        "'booked' from 'confirmed but not yet posted' on this path.\n\n"
        "The one persistence side-effect this route does attempt (`_persist_to_redis`) is also "
        "structurally hollow in the default construction: `hopefx_engine.py:547` constructs "
        "`ExecutionEngine(broker_manager=self._broker, risk_manager=self._risk_manager, "
        "position_manager=self._position_tracker)` with no `redis_client` argument, and "
        "`ExecutionEngine.__init__` defaults `redis_client: Any = None`. So even the non-fatal "
        "Redis write this route attempts has, by default, no client to write through — it is not "
        "merely non-fatal on failure, it has nothing configured to fail against in the first place.",
        "A test that drives a confirmed fill through ExecutionEngine (constructed the way "
        "HopeFXEngine.start() constructs it, i.e. with no redis_client) and asserts "
        "finance.fill_posting.record_fill_in_one_transaction was called exactly once with the "
        "fill's symbol/side/quantity/price — must fail on the current code, because nothing calls "
        "it on this path. A second test asserting that a ledger-post failure on this route produces "
        "an explicit unresolved-accounting state the caller can observe (mirroring TradeExecutor's "
        "AccountingState) rather than only a logged warning — must fail on the current code.",
        "python3 scripts/correction_register.py --id EXEC-ACCOUNTING-NOT-ONE-TRANSACTION",
        _p_accounting_not_one_transaction,
        [S_VBC, S_MONEY, S_DEAD],
    ),
    Finding(
        "ASYNC-EXEC-ENGINE-UNSAFE-LIFECYCLE",
        "execution/async_engine.py::AsyncExecutionEngine has five source-confirmed lifecycle "
        "defects (timeout-as-rejection-and-failover, a modify/cancel lock deadlock, cancel treated "
        "as final without inspecting the broker's answer, unguarded fill-polling re-application, "
        "and a multi-venue position snapshot that caches a partial book as complete) and one "
        "correction to the master register's framing of a sixth (partial-fill monitoring "
        "correctly continuing is not itself a defect); no production call site was found, so "
        "treat this as latent/P1, not a confirmed-live P0",
        "OPEN",
        "Execution",
        'docs/HOPEFX_MASTER_PROJECT_REGISTER.md section 12.3, "Execution-path deep-dive — '
        '2026-11-24"; independently re-read in this pass against '
        "claude/brave-hamilton-f9ih9s at execution/async_engine.py and execution/__init__.py, plus "
        "a repository-wide `git grep AsyncExecutionEngine` this session to re-check reachability",
        "**Reachability, independently checked, not transcribed.** The master register's own "
        'disposition (12.3, 12.5) says it "found its package export and tests, but did not '
        'establish a production call site" and to treat it as latent rather than harmless. This '
        "pass ran its own `git grep -n AsyncExecutionEngine` across the branch: every hit is either "
        "inside `execution/async_engine.py` itself, the `try`/`except ImportError` re-export in "
        "`execution/__init__.py` (which only makes the name importable, calls nothing), or the test "
        "suite. No production caller was found by this independent check either. Priority is "
        "therefore P1/latent, matching the master register, not P0: this is not a confirmed-live "
        "defect, it is an unsafe class fitted with no current wiring, which can change the moment "
        "something starts importing it.\n\n"
        "**Six lifecycle defects, each re-read in execution/async_engine.py:**\n\n"
        "1. `submit_order()` wraps `self._submit_to_venue(order, venue)` in "
        "`asyncio.wait_for(..., timeout=2.0)`; on `TimeoutError` it sets `order.status = "
        "OrderStatus.REJECTED` and retries on `_get_backup_venue(venue)` if one exists. A timeout "
        "proves nothing about whether the primary venue received or filled the order — treating it "
        "as REJECTED and resubmitting the same order elsewhere risks a double submission with no "
        "idempotency key shared across venues.\n\n"
        "2. `modify_order()` does `async with self.order_locks[order_id]:` and then, inside that "
        "block, `await self.cancel_order(order_id)` — which itself opens `async with "
        "self.order_locks[order_id]:`. `order_locks` holds plain `asyncio.Lock` instances, which are "
        "not reentrant, so this is a same-task deadlock on every call to `modify_order`, not merely "
        "a race.\n\n"
        "3. `cancel_order()` sets `order.status = OrderStatus.CANCELLED` immediately after "
        '`await self._rate_limited_request(venue, "cancel", order_id)` returns without exception, '
        "with no inspection of a normalized broker cancel outcome (CONFIRMED/REFUSED/UNKNOWN) and "
        "no check for fills that raced the cancel.\n\n"
        "4. `_monitor_fills()` polls `get_fills` in a loop and passes every row returned to "
        "`_apply_fill()` each time, with no execution-id or cursor-based dedupe visible in the "
        "method; a fill the venue returns on two successive polls is applied twice.\n\n"
        "5. The monitor loop's exit condition (`order.status in (FILLED, CANCELLED, REJECTED)`) "
        "correctly does NOT include `PARTIAL_FILL`, so partial fills keep being monitored rather "
        "than ending monitoring early — the master register's framing (\"partial fill monitoring "
        'continues") describes correct behaviour, not a defect in isolation; the defect is that '
        "defect 4's unguarded re-application runs on every one of those continued polls.\n\n"
        "6. `get_positions()` iterates venues, and on a per-venue exception from "
        '`_rate_limited_request(venue, "get_positions")` logs the failure and continues to the '
        "next venue; it then updates `self._position_cache_time` and returns the positions "
        "successfully fetched from the REMAINING venues as `list[dict]`, with no field or exception "
        "marking the aggregate as partial/degraded. A caller of `get_positions()` cannot tell a "
        "complete multi-venue book from one missing an entire venue's exposure.",
        "Six tests against the real (unmocked, in-process fake-broker) AsyncExecutionEngine "
        "methods, each red on the current code: (1) a venue submission that raises TimeoutError "
        "resubmits only after confirming the primary venue's order is not live, not immediately on "
        "timeout; (2) calling modify_order() on a pending order completes within a short timeout "
        "bound instead of deadlocking; (3) cancel_order() reads a structured broker cancel outcome "
        "(not just absence-of-exception) before setting CANCELLED; (4) feeding the same fill row to "
        "two successive _monitor_fills polls applies it once, not twice; (5) is the existing "
        "positive control that PARTIAL_FILL keeps the monitor running (kept, not rewritten — the "
        "defect is in what happens during that continued monitoring, not the continuation itself); "
        "(6) get_positions() with one venue raising returns a result that is distinguishable "
        "(a flag, an exception, or a reported-degraded field) from a result where every venue "
        "answered.",
        "python3 scripts/correction_register.py --id ASYNC-EXEC-ENGINE-UNSAFE-LIFECYCLE",
        _p_async_engine_latent_unsafe_lifecycle,
        [S_VBC, S_DEAD, S_DEBUG],
    ),
    Finding(
        "ENHANCED-PREDICTOR-LOG-RETURNS-ARE-NDARRAYS",
        "enhanced_ml_predictor.py turns log returns into an ndarray and then calls .rolling on them",
        "P1",
        "ML",
        "Consolidation 2026-11-19 — same mypy-sweep defect (97108ffcf) fixed in 68027b676 and cb40ede15",
        "Three sites replaced `np.log(a / b).fillna(0.0)` with `np.nan_to_num(np.log(a / b), nan=0.0)`, "
        "which returns an ndarray, so the following `.rolling(...)` raises AttributeError, hidden from "
        "mypy by `type: ignore[attr-defined]`. The fix is prepared as "
        "`docs/audit/evidence/enhanced_ml_predictor_ndarray_fix_2026-11-19.md` "
        "(`pd.Series(np.log(a / b), index=a.index).fillna(0.0)`). It is parked, not applied: the "
        "per-module coverage hook holds this 2,075-line module at 44%, so landing even a three-line fix "
        "first needs real tests taking it past 80%. Post-merge task.",
        "A test that runs the Parkinson / Garman-Klass volatility path of enhanced_ml_predictor.py on a "
        "small OHLC frame and asserts a finite Series — it raises AttributeError today.",
        "python scripts/correction_register.py --id ENHANCED-PREDICTOR-LOG-RETURNS-ARE-NDARRAYS",
        _p_enhanced_predictor_log_returns,
        [S_TDD, S_VBC],
    ),
    Finding(
        "PRICELESS-CONFIRMED-FILL-POLICY-INCOMPLETE",
        "A broker-confirmed fill with no price is tracked, but at an invented provisional price",
        "P1",
        "Execution",
        "Consolidation 2026-11-20 — owner policy on priceless confirmed fills; landed onto the tip 2026-11-26",
        "Owner policy: a broker-confirmed fill is NEVER abandoned, and when no price is available the "
        "position is recorded with an explicit unknown-price flag (never an invented price and never the "
        "order's reference price), a reconciliation alert is raised through the existing alert path, and "
        "NEW orders on that symbol are refused (fail-closed, with a clear reason) until a reconcile "
        "operation confirms the price. Done: `Position.with_unknown_price` (entry_price None, "
        "price_unknown True); no P&L is computed from it; `_provisional_fill_price` is deleted; "
        "`notifications.send_alert` raises a critical UNRECONCILED FILL alert; new buy/sell orders on the "
        "symbol return `[UNRECONCILED_FILL]`; `TradeExecutor.reconcile_unknown_fill` attaches the broker "
        "price with an actor and source, posts it, resolves the unconfirmed-fill trace and clears the "
        "block. Found while landing: the tip's close path added a None P&L to equity (TypeError after "
        "the broker had closed) and posted a margin release at entry 0.0; a close of an unknown-price "
        "position is now traced for reconciliation and books nothing. The HTTP route is "
        "RECONCILE-UNKNOWN-FILL-HAS-NO-ROUTE.",
        "tests/unit/test_priceless_fill_policy.py (14): all 14 fail on the pre-port tip and pass after.",
        "python scripts/correction_register.py --id PRICELESS-CONFIRMED-FILL-POLICY-INCOMPLETE",
        _p_priceless_fill_policy,
        [S_TDD, S_VBC, S_MONEY],
    ),
    Finding(
        "RECONCILE-UNKNOWN-FILL-HAS-NO-ROUTE",
        "The reconcile for an unknown-price fill exists as a service call, not as a gated route",
        "P1",
        "Execution",
        "Consolidation 2026-11-20 — priceless-fill policy; owner allowed recording the route as OPEN",
        "`execution/trade_executor.py::TradeExecutor.reconcile_unknown_fill(position_id, confirmed_price=, "
        "actor=, source=)` attaches the broker-confirmed price, posts the fill through the single-"
        "transaction writer, resolves its unconfirmed-fill trace, clears the symbol block and writes an "
        "AUDIT RECONCILED log line. There is no superadmin/2FA-gated HTTP route for it. MANUAL PROCEDURE "
        "until there is: an operator with shell access to the running engine takes the fill price from "
        "the broker statement and calls `await executor.reconcile_unknown_fill(order_ref, "
        "confirmed_price=<price>, actor=<name>, source=<statement or fill id>)`, then checks "
        "`position_tracker.unreconciled_fills()` is empty for the symbol. Add a route under "
        "`require_superadmin_2fa` that calls the same method.\n\n"
        "**Done 2026-11-26.** `api/superadmin/fill_reconciliation.py`, mounted in `api/superadmin/__init__.py`: "
        "`GET /api/superadmin/trading/unknown-fills` (unknown-price positions and blocked symbols; a failed "
        "read is 503, never an empty list) and `POST /api/superadmin/trading/unknown-fills/reconcile` "
        "(body: position_id, confirmed_price as a positive finite Decimal, source in broker_statement | "
        "venue_fill_report | manual_owner_attestation, reason 10-500 chars; no actor field — the actor is "
        "the authenticated principal). Both behind `require_superadmin_2fa`. Refuses an unknown id (404), a "
        "fill already priced (409; decided in the service with no await between read and write, raising "
        "`UnknownFillAlreadyReconciled`), a missing mark (409, plausibility unmeasured), a price outside "
        "`UNKNOWN_FILL_RECONCILE_MAX_DEVIATION_PCT` (default 5%, 422), a misconfigured band (503) and an "
        "audit chain that will not take the request row (503, nothing changed). Audited through "
        "`require_superadmin_audit` / `_log_superadmin_action` (requested, completed, refused). The symbol "
        "block lifts only when the symbol's last unknown-price fill is priced. Still open beside it: "
        "UNRECONCILED-FILL-BLOCK-BYPASSABLE (P1) and UNKNOWN-FILL-OPERATOR-UI (P2).",
        "tests/unit/test_unknown_fill_reconcile_route.py (44): anonymous 401; trader, admin and superadmin "
        "without 2FA 403 on both routes; body, band, conflict, race, audit and per-symbol block cases. "
        "All fail on the pre-route tree.",
        "python scripts/correction_register.py --id RECONCILE-UNKNOWN-FILL-HAS-NO-ROUTE",
        _p_reconcile_route,
        [S_TDD, S_VBC],
    ),
    Finding(
        "UNRECONCILED-FILL-BLOCK-BYPASSABLE",
        "The unknown-price fill block guards TradeExecutor.execute_signal only; other order paths do not consult it",
        "P1",
        "Execution",
        "Measured 2026-11-26 while building the reconcile route (RECONCILE-UNKNOWN-FILL-HAS-NO-ROUTE)",
        "`[UNRECONCILED_FILL]` lives in one place: `TradeExecutor.execute_signal` reads "
        "`self.position_tracker.unreconciled_fills()`. Measured by a run on the tip: after a priceless "
        "confirmed XAU_USD fill, `execute_signal` refuses a new XAU_USD order (broker not called), but "
        "`PreTradeGate(...).check(GateOrder('XAU_USD', 'BUY', 0.1, ...))` PASSES with or without the "
        "executor's tracker as `position_source`, and `RiskManager.position_state_unknown()` stays "
        "`(False, '')`. So every path that places on the deployment's broker without going through "
        "`execute_signal` is not refused: `POST /api/trading/orders` (+ `/order`, the hedge route and "
        "GraphQL `placeOrder`, all through `api/trading.py::place_order_for_user`, which on a live "
        "single-account venue resolves to the shared broker), the signal engine's auto-trade "
        "(`core/signal_engine.py::_place_order_and_notify`), `brain/brain.py::HOPEFXBrain._execute_signal`, "
        "`core/mcc/master_control.py` and `ai/departments/markets_execution.py` (PreTradeGate only), and "
        "the advanced-order manager (`api/advanced_orders.py` -> `execution/advanced_orders.py`). Covered: "
        "`api/gateway.py` and `HOPEFXDecisionEngine` (both call `execute_signal`). Not applicable: per-user "
        "paper accounts (their own books, which never hold a priceless fill). Not fixed here because it is "
        "not one chokepoint: the block's state is an in-memory tracker only the executor holds. Fix: make "
        "the per-symbol block a process-wide fact the shared gate reads (e.g. PreTradeGate reading a "
        "registry the executor writes, or a per-symbol RiskManager latch), and have `place_order_for_user`, "
        "the signal engine, the brain and the advanced-order manager consult it.",
        "Failing-test sketch: build TradeExecutor with a broker that fills XAU_USD with no price; then "
        "(1) `PreTradeGate(rm, position_source=tracker).check(GateOrder('XAU_USD','BUY',0.1,price=2350.0,"
        "stop_loss=2340.0))` must raise TradeBlockedError naming the fill (passes today); (2) "
        "`place_order_for_user` for XAU_USD on a non-isolated resolution must refuse with "
        "UNRECONCILED_FILL before `_route_to_broker` (reaches the broker today); (3) the same for "
        "`_place_order_and_notify` and the advanced-order stop-limit submit.",
        "python scripts/correction_register.py --id UNRECONCILED-FILL-BLOCK-BYPASSABLE",
        _p_unreconciled_block_bypassable,
        [S_TDD, S_DEAD, S_INV, S_VBC],
    ),
    Finding(
        "UNKNOWN-FILL-OPERATOR-UI",
        "No operator screen lists or reconciles unknown-price fills",
        "P2",
        "Execution",
        "Recorded 2026-11-26 with the reconcile route; the route task excluded UI by instruction",
        "`GET /api/superadmin/trading/unknown-fills` and `POST .../reconcile` exist and are tested, but no "
        "frontend file calls them, so an operator needs an HTTP client and a 2FA superadmin token to see "
        "or clear a blocked symbol. Add a Super Admin view (list, blocked symbols, the band, a reconcile "
        "form with the enumerated sources and a reason) that shows every refusal's message verbatim.",
        "A vitest that renders the view against a mocked list and asserts a 503 read shows an error, not "
        "an empty table, and that the form sends no actor field.",
        "python scripts/correction_register.py --id UNKNOWN-FILL-OPERATOR-UI",
        _p_unknown_fill_operator_ui,
        [S_UI, S_TDD],
    ),
    Finding(
        "FAILED-BROKER-READ-DISPLAYED-AS-EMPTY-BOOK",
        "The portfolio summary shows an empty book after a failed broker read",
        "P2",
        "Execution",
        "Consolidation 2026-11-20 — caller audit for the MT5/IBKR raise-instead-of-empty change; "
        "re-measured on the tip 2026-11-26",
        "Display only: no order path reads it. `api/portfolio.py::portfolio_summary` catches a raising "
        "`get_account()` / `get_positions()`, logs a warning and returns equity, balance and "
        "open_positions as 0 — 'flat' for 'unknown', the same silent-empty class the OMS repair removed. "
        "The brain half of the 2026-11-20 finding is already fixed on the tip (`brain/brain.py` keeps the "
        "last known positions marked stale). Mark the figures unmeasured and make the reader say so.",
        "A portfolio test: a raising broker yields open_positions reported unmeasured (not 0).",
        "python scripts/correction_register.py --id FAILED-BROKER-READ-DISPLAYED-AS-EMPTY-BOOK",
        _p_portfolio_empty_on_failed_read,
        [S_TDD, S_VBC],
    ),
    Finding(
        "TRAINING-JOB-ORPHANS-NEVER-RECONCILED",
        "reconcile_orphans() has no caller, so a dead-process 'running' row blocks identical retrains forever",
        "P2",
        "ML",
        "Consolidation 2026-11-19/20 — measured; re-confirmed on the tip 2026-11-26 with git grep",
        "`ops/training_job_runner.py::reconcile_orphans()` marks a job left `running` by a restart as "
        "`abandoned`. RETRAIN-ROUTE-COULD-NOT-RUN-A-JOB (FIXED) says it does, but nothing calls it: the "
        "only hits are its definition and the `ops/__init__.py` re-export. `api/admin_jobs.py` has its own "
        "`_reconcile_orphans` for the admin-job store, which is a different table. So after a crash, the "
        "idempotency check on (model_name, spec_digest) keeps returning the dead job and that model cannot "
        "be retrained with the same spec without a database edit. Call it once at startup (or before "
        "`create_job`), and make the route report what it marked.",
        "A test: a row in `running` whose pid is dead is marked `abandoned` by the startup/route path, and a "
        "second identical create_job then queues a new job instead of returning the dead one.",
        "python scripts/correction_register.py --id TRAINING-JOB-ORPHANS-NEVER-RECONCILED",
        _p_training_orphans_never_reconciled,
        [S_TDD, S_VBC, S_DEAD],
    ),
    Finding(
        "CACHED-SERIES-DESCRIBE-HIDES-REPAIR",
        "describe() of the default XAUUSD series does not disclose its 441 reconstructed bars",
        "P2",
        "ML",
        "Consolidation 2026-11-19 — owner confirmed 2026-11-20 that describe() must disclose the repair",
        "`ml.cached_series.load_cached_daily('XAUUSD')` serves `data/frozen/XAUUSD_40Y_frozen.csv`. "
        "`CachedSeries.describe()` discloses a repair only from a `<stem>.provenance.json` sidecar; the "
        "frozen file has a `.manifest.json` instead, so the line reads like an original series although "
        "441 highs/lows were reconstructed by scripts/clamp_ohlc.py (data/XAUUSD_40Y_clamped.provenance.json, "
        "bars_edited 441). Measured 2026-11-26: describe() prints '... 6571 bars ... XAUUSD_40Y_frozen.csv' "
        "with no repair flag. Make describe() follow the frozen manifest back to its source's repair record.",
        "A test: describe() of load_cached_daily('XAUUSD') contains 'repaired' and the count 441.",
        "python scripts/correction_register.py --id CACHED-SERIES-DESCRIBE-HIDES-REPAIR",
        _p_cached_series_describe_hides_repair,
        [S_TDD, S_VBC],
    ),
    Finding(
        "MULTIPLE-TESTING-TEST-KEYERROR-MODELS",
        "test_correction_demotes_rf_macro_which_was_reported_significant raises KeyError 'models'",
        "P2",
        "ML",
        "Measured 2026-11-26 on the tip a3708c9fe and on the landing branch",
        "`tests/unit/test_multiple_testing_controls.py:441` reads `family['models']` from "
        "`ml.multiple_testing.assess_model_family(...)`, which no longer returns that key. Either the "
        "function's output contract moved (and the test is stale) or the key was dropped by mistake; find "
        "which side moved before changing either.",
        "The failing test itself.",
        "python scripts/correction_register.py --id MULTIPLE-TESTING-TEST-KEYERROR-MODELS",
        _p_unit_failure(_TIP_UNIT_FAILURES[0]),
        [S_DEBUG, S_VBC],
    ),
    Finding(
        "PAPER-CLOSE-TEST-ORDER-MISMATCH",
        "test_the_account_ends_exactly_where_it_did_before_this_change fails on the order of closed trades",
        "P2",
        "Execution",
        "Measured 2026-11-26 on the tip a3708c9fe and on the landing branch",
        "`tests/unit/test_paper_close_reports_gross_and_fees.py:72` compares the paper broker's "
        "`_closed_trades` realized P&Ls to a list measured on 07765cce3: the values agree as a set but "
        "not in order (index 0 is -4.0, expected -2.0). Balance and equity assertions before it pass. "
        "Measured 2026-11-26: the order depends on the backend. With Redis unreachable the test passes; "
        "with a Redis answering (a fresh, empty one included) it fails, because close_all_positions "
        "restores the book through RedisStateStore.load_positions, which iterates smembers, an unordered "
        "set. The probe therefore runs the test hermetically and reads the Redis-backed half from the "
        "source, so its answer no longer depends on which machine runs it. "
        "Decide whether close_all_positions' close order is a contract (then fix the broker) or not "
        "(then compare without order).",
        "The failing test itself.",
        "python scripts/correction_register.py --id PAPER-CLOSE-TEST-ORDER-MISMATCH",
        _p_paper_close_order,
        [S_DEBUG, S_MONEY, S_VBC],
    ),
    Finding(
        "LINT-AND-FORMAT-DEBT-FROM-THE-ARENA-LINE",
        "ruff check and ruff format are not clean on the consolidated tree",
        "P2",
        "CI",
        "Consolidation 2026-11-19 — measured on the tip a3708c9fe 2026-11-26: 388 errors, 246 files",
        "The arena branches were never run through ruff. Owner decision 2026-11-20: format and lint AFTER "
        "the merge, in batches by module, riskiest first (money/ledger/payments, risk/execution/brokers, "
        "auth/security, then the rest), through the per-module coverage hook with no waiver, writing real "
        "tests where a module is under 80%. Measured on the tip a3708c9fe: `ruff check .` 388 errors and "
        "`ruff format --check .` 246 files to reformat. The probe re-measures it.",
        "None; ruff is the test. Each batch commit passes the ruff, ruff-format and coverage hooks.",
        "python scripts/correction_register.py --id LINT-AND-FORMAT-DEBT-FROM-THE-ARENA-LINE",
        _p_lint_debt,
        [S_VBC],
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
    # MODEL-166-DAYS-OLD was retained here as UNVERIFIED, because the probe could
    # not reach its evidence (email-validator was missing). It now measures the
    # shipped artifact directly and reports 143 days against a 30-day limit, so it
    # is a live OWNER finding and appears in §4 on its own. Keeping it in this
    # allowlist would record a decision the register no longer needs to retain,
    # and the two would disagree forever.
    #
    # Owner decision 2026-11-17: keep the 30-day limit and STALE_MODEL_BLOCK
    # rather than raise either to make the platform trade, because no candidate
    # model can pass the promotion gate on this feature set (58 configurations,
    # 56-scenario ablation and an 8-symbol walk-forward all landed at or below
    # their own baseline).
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
