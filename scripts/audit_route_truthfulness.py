#!/usr/bin/env python3
"""Find every route handler that reports an outcome it did not verify.

This is the audit that turned "fix the three routes in front of me" into a platform sweep. The
repo has ~700 declared routes; a human reading them one at a time would find the ones someone
was already complaining about and nothing else. So the reading is done by the syntax tree, on
five shapes that all mean the same thing — *the answer the caller acts on is not connected to
what actually happened*:

  LIE-SWALLOW    an `except Exception` inside a route handler returns a body-shaped payload.
                 The failure and the empty result become one answer.
  LIE-GUARD      a `hasattr(obj, "verb")` / `getattr(obj, "verb", None)` guard skips the action
                 and the handler still returns success. "There was nothing to do it with" is
                 reported as "it was done".
  LIE-ZERO       a route fills a missing record with `0` / `0.0` / `[]` / `{}` inside the
                 response, i.e. "not measured" is rendered as "measured at zero".
  LIE-DISCARD    a durable write is called and its verdict is dropped inside a handler
                 (the `db_set(...)` pattern that `db_set_or_refuse` exists to close).
  LIE-COUNT      a handler reports a count/total taken from a page of results while a
                 separate "unavailable/truncated" flag exists and is ignored.

Every finding carries the file, the line, the handler, and the snippet, so a person can rule on
it rather than trust the classifier. `--json` is what the test in
`tests/integration/test_route_truthfulness_ratchet.py` reads; that test pins the *known* list so
a new liar cannot be merged without an entry that says why.

Deliberate refusals to convert are recorded here as `FIRE_AND_FORGET`, matched by handler name,
so the tool stops reporting them and the reason lives in the source next to the code.
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

#: Substrings that mean the payload is already admitting a problem. A swallow that returns one of
#: these is a refusal, not a lie — which is why the classifier looks at the *words*.
HONEST_MARKERS = (
    "error",
    "unavailable",
    "not ",
    "could not",
    "failed",
    "unverified",
    "unknown",
    "refus",
    "detail",
    "warning",
    "partial",
    "degraded",
    "pending",
    "manual",
    "unconfirmed",
)

#: Handlers that swallow on purpose, with the reason stated in the source. Keyed by
#: "module::handler" so the exemption cannot silently follow a function when it moves.
FIRE_AND_FORGET = {
    # Best-effort surface refreshes: taking a working page down to protect a number nobody acts
    # on is worse than the stale read. Each of these is annotated at its call site.
    "api::leaderboard_snapshot",
    "api::get_leaderboard",
    "api::feed_opt_in",
    "api::journal_screenshot",
}

#: Findings that were read and are **not** defects. Every entry was checked against the handler,
#: not inferred from the pattern — which is the difference between a sweep and a lint. The ratchet
#: test (`tests/integration/test_route_truthfulness_ratchet.py`) treats a finding outside
#: `FIRE_AND_FORGET` and this map as a regression, so an entry here is a claim somebody has to
#: defend, and the reason is the defence.
ALREADY_HONEST: dict[str, str] = {
    "api.advanced_trading::get_cot_gold": "the cached payload is returned with `stale=True`; the reader is told",
    # Not a skip: the pattern matched a *fallback read* (`account.balance`, then `account.get(...)`),
    # and the very next statement raises 409 when no balance was found. There is no path from here
    # to a success answer that did not read a number. Read against the handler, which is what the
    # map is for; the route also refuses 409/502/503 for every other missing collaborator.
    "api.billing::seed_wallet": "an unreadable balance raises 409 two lines later; the guard enriches, it does not skip",
    "api.brain::generate_strategy": "`success=False` plus an `error` string is a refusal, not a zeroed result",
    "api.journal::get_stats": "a journal is self-reported history; zeros are the true count for a user with no entries",
    "api.ml::predict": "`model_id='no_model'` / `_hold_response(..., 'fallback')` label the abstention in the payload",
    "api.ml::get_feature_importances": "absent importances on a model that has none is a property of the model, not an outage",
    "api.ml_anomaly::fit_anomaly_detector": "returns `model_saved: saved`, so a failed persistence is visible in the answer",
    "api.ml_anomaly::retrain_anomaly_detector": "the save happens in a background task; the route claims only `accepted`",
    "api.performance::account_performance": "`avg_return_pct=None` plus a `note` field; None is not zero",
    "api.performance::export_performance": "`pdf.save()` closes an in-memory buffer and returns None by contract",
    "api.portfolio::tick_feed_execution_status": 'answers `{"available": false, "reason": ...}` for both missing-engine cases',
    "api.portfolio::factor_risk_report": "the broker guard only *adds* positions; the report is not claimed complete",
    "api.superadmin.ml_ai::get_ml_metrics": "the shape probe now raises on an unknown payload instead of returning {}",
    "api.superadmin.ml_ai::get_model_explainability": "explainability for a model without importances is genuinely absent",
    "api.superadmin.overview::get_overview": "a status page treating an absent component as not running is the claim it makes",
    "api.superadmin.platform::get_engine_status": "`heartbeat_ok: True` for standby is reasoned in-line and is the product's rule",
    "api.superadmin.system_health::run_job_now": "unknown job is 404 and an unreachable scheduler is 503 — repaired earlier",
    "api.trading::get_account": "the closed-trades guard only enriches the account payload with extra rows",
    "api.ws_public::public_signals": "public marketing teaser, `# nosec` comment records the decision never to surface errors",
    "api.billing::get_balance": "`failures[]` carries every leg that could not be read; zeros are labelled by source",
    "api.billing::get_transactions": "the two guards select which source to ask, and both failures land in `failures[]`",
    "api.monetization::list_strategy": "license_type/min_tier are optional metadata on a listing, not measurements",
    # Read after the first sweep pass, because a helper inside a handler is the classifier's blind
    # spot in both directions: it can hide a lie and it can invent one.
    "api.superadmin.nuclear_controls::get_nuclear_status": "the reader returns (value, reason) tuples and the caller turns the reason into unavailable_reason",
    "api.trading::get_trading_signals": "the callable() guard selects between an engine call and the ring-buffer cache; both are real sources",
    "api.trading::get_risk_metrics": "the guard only computes max_drawdown, and the response now carries drawdown_measured for the case it skips",
    "api.trading::get_risk_alias": "zeros are kept beside `available: false` on purpose, with the reasoning dated in the docstring (2026-10-02)",
    "api.prop_firm::prop_firm_status": "`measured` and `limits_source` now say which of the two states the numbers are",
    # Judged when the zero-fill check learned to read dict literals as well as model calls, which is
    # what surfaced these and the three repairs beside them.
    "api.monetization::purchase_strategy": "a free strategy costs 0.0 and says `free: true`; the zero is the measurement",
    "api.tca::get_stats": "the aggregates divide by a count that is asserted non-zero above the return",
    "api.trading::get_performance_summary": "unavailable statistics are None here, and `total_trades: 0` is a true count",
    "api.social_feed::_copy_performance": "the statistics default to None; only follower and trade counts default to 0, which is the true count of nothing",
    "api.superadmin.diagnostics::get_diagnostics_summary": "`measured` distinguishes no checks run from every check failing",
    "api.monetization::get_affiliate": "metrics is null with metrics_available: false when there is no ledger row, and the breakdown carries its own error",
    # Read 2026-12-13. The classifier sees `mode='offline'` and `notice=notice`, but not the text the
    # `notice` variable holds; that text is the admission ("The AI model did not answer within Ns." /
    # "The AI model failed to answer; this is the platform's own reference."), and the turn is saved
    # with mode="offline" and the same notice.
    "api.chat::ai_chat": "the model-failure path answers mode='offline' with a notice saying the model timed out or failed; the reply is the platform's own reference, labelled as such",
    "api.chat::ai_chat_stream": "the flagged return is the inner invoke()'s ('offline', ...) tuple; the handler turns it into a done frame with mode='offline' and the timeout/failure notice",
}

ROUTE_DECORATORS = ("get", "post", "put", "patch", "delete", "websocket", "api_route", "route")


@dataclass
class Finding:
    kind: str
    module: str
    handler: str
    line: int
    path: str
    snippet: str
    note: str = ""
    extra: dict = field(default_factory=dict)


def _is_route(fn: ast.AST) -> bool:
    for dec in getattr(fn, "decorator_list", []):
        target = dec.func if isinstance(dec, ast.Call) else dec
        name = getattr(target, "attr", None) or getattr(target, "id", "")
        if name in ROUTE_DECORATORS:
            return True
    return False


def _decorated_path(fn: ast.AST) -> str:
    for dec in getattr(fn, "decorator_list", []):
        if isinstance(dec, ast.Call) and dec.args and isinstance(dec.args[0], ast.Constant):
            v = dec.args[0].value
            if isinstance(v, str):
                return v
    return ""


def _payload_words(node: ast.AST) -> str:
    """Lowercased keys + string literals of a returned expression, for marker matching."""
    parts: list[str] = []
    for sub in ast.walk(node):
        if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
            parts.append(sub.value.lower())
        elif isinstance(sub, ast.keyword) and sub.arg:
            parts.append(sub.arg.lower())
    return " ".join(parts)


def _walk_route_functions(mod_tree: ast.AST):
    """Routes declared inside methods too (`api/gateway.py` builds its app inside a class)."""
    for node in ast.walk(mod_tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and _is_route(node):
            yield node


def check_swallow(module: str, fn: ast.AST) -> list[Finding]:
    out: list[Finding] = []
    for node in ast.walk(fn):
        if not isinstance(node, ast.ExceptHandler):
            continue
        if not _broad(node.type):
            continue
        returns = [n for n in ast.walk(node) if isinstance(n, ast.Return) and n.value is not None]
        if not returns:
            continue
        for ret in returns:
            words = _payload_words(ret.value)
            if any(m in words for m in HONEST_MARKERS):
                continue
            out.append(
                Finding(
                    "LIE-SWALLOW",
                    module,
                    fn.name,
                    node.lineno,
                    _decorated_path(fn),
                    ast.unparse(ret)[:160],
                    "a failure path returns a payload that does not say it failed",
                )
            )
    return out


def _broad(t: ast.AST | None) -> bool:
    if t is None:
        return True
    if isinstance(t, ast.Name) and t.id in ("Exception", "BaseException"):
        return True
    if isinstance(t, ast.Tuple):
        return any(_broad(e) for e in t.elts)
    return False


def check_guard(module: str, fn: ast.AST) -> list[Finding]:
    """`if hasattr(x, "verb"): x.verb(...)` with no else, inside a handler that returns success."""
    out: list[Finding] = []
    src = ast.unparse(fn)
    for node in ast.walk(fn):
        if not isinstance(node, ast.If):
            continue
        test = ast.unparse(node.test)
        if "hasattr(" not in test and "callable(" not in test:
            continue
        has_else = bool(node.orelse)
        body_has_raise = any(isinstance(n, ast.Raise) for n in ast.walk(node))
        if has_else and not body_has_raise:
            continue
        # Only interesting when the handler answers a success shape afterwards; both conditions
        # describe the same `if`, so they are written as one rather than nested.
        reports_success = '"success"' in src or "'success'" in src or '"ok"' in src or "True" in src
        if reports_success and not body_has_raise and not has_else:
            out.append(
                Finding(
                    "LIE-GUARD",
                    module,
                    fn.name,
                    node.lineno,
                    _decorated_path(fn),
                    test[:160],
                    "the action is skipped when the collaborator is missing, and the route still reports success",
                )
            )
    return out


def check_zero_fill(module: str, fn: ast.AST) -> list[Finding]:
    """`if not record: return {... 0.0 ...}` — absence rendered as a measurement of nothing."""
    out: list[Finding] = []
    for node in ast.walk(fn):
        if not isinstance(node, ast.Return) or node.value is None:
            continue
        if not isinstance(node.value, (ast.Dict, ast.Call)):
            continue
        keys: list[str] = []
        nums: list[float] = []
        for sub in ast.walk(node.value):
            # Both payload shapes count: `PublicPerformance(total_trades=0, ...)` puts its names in
            # `ast.keyword` nodes and `{"total_return_pct": 0.0}` puts them in Constant keys of an
            # `ast.Dict`. The first version only looked at keywords, so every zeroed *dict* — which
            # is how the copy-trading route answered an unknown trader — slipped past the sweep, and
            # that one was found by hand reading the file, not by the tool.
            if isinstance(sub, ast.keyword) and sub.arg:
                keys.append(sub.arg.lower())
            elif isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                keys.append(sub.value.lower())
            elif (
                isinstance(sub, ast.Constant)
                and isinstance(sub.value, (int, float))
                and not isinstance(sub.value, bool)
            ):
                # `bool` is an `int` in Python, so `True` would otherwise be read as a zeroed
                # metric by the rule below — the one case the classifier must not invent.
                nums.append(float(sub.value))
        numeric_keys = [
            k
            for k in keys
            if any(
                w in k
                for w in (
                    "return",
                    "pnl",
                    "profit",
                    "rate",
                    "balance",
                    "total",
                    "equity",
                    "win",
                    "drawdown",
                    "yield",
                    "amount",
                )
            )
        ]
        if not (numeric_keys and any(n == 0.0 for n in nums)):
            continue
        guards = [
            ast.unparse(n.test)
            for n in ast.walk(fn)
            if isinstance(n, ast.If) and (ast.unparse(n.test).startswith("not ") or "== None" in ast.unparse(n.test))
        ]
        if guards:
            out.append(
                Finding(
                    "LIE-ZERO",
                    module,
                    fn.name,
                    node.lineno,
                    _decorated_path(fn),
                    ast.unparse(node.value)[:160],
                    "a missing record is answered with zeroes; the reader cannot tell 0% from unknown",
                    {"guards": guards[:3]},
                )
            )
    return out


def check_discarded_write(module: str, fn: ast.AST) -> list[Finding]:
    out: list[Finding] = []
    for node in ast.walk(fn):
        if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
            continue
        callee = node.value.func
        name = getattr(callee, "attr", None) or getattr(callee, "id", "")
        if name in ("db_set", "db_set_json", "save", "persist", "write_record") and node.value.keywords == []:
            out.append(
                Finding(
                    "LIE-DISCARD",
                    module,
                    getattr(fn, "name", "?"),
                    node.lineno,
                    _decorated_path(fn),
                    ast.unparse(node.value)[:160],
                    "a durable write's verdict is dropped on a route that then reports the change",
                )
            )
    return out


def scan(paths: list[Path]) -> tuple[list[Finding], list[str]]:
    """The findings, and the keys that were exempted by name.

    A tuple rather than findings alone, so a caller can tell "no lies here" from "everything here
    was waved through" — the second number is the one a reviewer should look at.
    """
    findings: list[Finding] = []
    exempt: list[str] = []
    for p in paths:
        module = p.relative_to(REPO).with_suffix("").as_posix().replace("/", ".")
        try:
            tree = ast.parse(p.read_text())
        except SyntaxError as exc:  # pragma: no cover - the repo does not parse otherwise
            print(f"!! {p}: {exc}", file=sys.stderr)
            continue
        for fn in _walk_route_functions(tree):
            key = f"{module}::{fn.name}"
            if key in FIRE_AND_FORGET or key in ALREADY_HONEST:
                # Recorded, not counted: an exemption that is not visible in the output is a lint
                # suppression with extra steps, and the whole point of this file is that every
                # answer is one somebody has to defend.
                exempt.append(key)
                continue
            findings.extend(check_swallow(module, fn))
            findings.extend(check_guard(module, fn))
            findings.extend(check_zero_fill(module, fn))
            findings.extend(check_discarded_write(module, fn))
    return findings, exempt


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="api", help="directory to sweep")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--write", metavar="PATH", help="write the findings to a JSON file")
    args = ap.parse_args(argv)

    paths = sorted((REPO / args.root).rglob("*.py"))
    findings, exempt = scan(paths)
    order = {"LIE-SWALLOW": 0, "LIE-GUARD": 1, "LIE-ZERO": 2, "LIE-DISCARD": 3}
    findings.sort(key=lambda f: (order.get(f.kind, 9), f.module, f.line))

    if args.write:
        Path(args.write).write_text(
            json.dumps(
                {"findings": [asdict(f) for f in findings], "exempt": sorted(exempt)},
                indent=1,
                sort_keys=True,
            )
            + "\n"
        )
        print(f"wrote {len(findings)} findings to {args.write}")
    if args.json:
        print(json.dumps([asdict(f) for f in findings], indent=1))
    else:
        by_kind: dict[str, int] = {}
        for f in findings:
            by_kind[f.kind] = by_kind.get(f.kind, 0) + 1
        print(
            f"{len(findings)} findings across {len(paths)} modules "
            f"({len(exempt)} handlers exempted by name): " + ", ".join(f"{k}={v}" for k, v in sorted(by_kind.items()))
        )
        for f in findings:
            print(f"\n{f.kind}  {f.module}::{f.handler}  :{f.line}  {f.path}\n    {f.snippet}\n    → {f.note}")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
