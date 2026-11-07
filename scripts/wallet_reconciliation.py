#!/usr/bin/env python
"""Seed the wallet ledger with a recorded opening balance for each existing account.

Dry-run by default. This writes money records, so it takes `--apply --confirm
RECONCILE` to do anything, and it prints the plan it would write either way.

    python scripts/wallet_reconciliation.py --users-file /tmp/users.txt
    python scripts/wallet_reconciliation.py --users-file /tmp/users.txt --apply --confirm RECONCILE
    python scripts/wallet_reconciliation.py --users-file /tmp/users.txt --readiness

Where the legacy figures come from, in order:

1. `--from-json` — a mapping of ``{"<user id>": {"amount": "1234.56", "source":
   "broker"}}`` captured by whoever can see the broker accounts. The broker is a
   per-account object inside the running process; a batch job cannot read it for
   every user, and inventing the number is worse than asking for it.
2. The subscription manager, which is synchronous and process-local.

A user with no figure from either source is reported as skipped with "no source
established this balance" and is **not** seeded. An unattributed opening balance
cannot be told apart from money the reconciler made up, and the whole point of
this exercise is that every number in the ledger has a reason.

Run `--readiness` afterwards. `WITHDRAWAL_DEBITS_LEDGER=true` is only safe when it
reports ``ready: true``.

The broker figures have to come from a process that can see the accounts, and the
owner runs the write against production — so there is a second mode:

    python scripts/wallet_reconciliation.py --users-file /tmp/users.txt \
        --export-figures /tmp/broker-figures.json

That reads each account's broker balance out of the account registry and writes
the `--from-json` file this script consumes, plus a report of the accounts it
could **not** read and why. It writes no ledger row. An account whose broker is
not materialised in this process is reported, not resolved: `resolve()` connects
a new broker, and an export that creates accounts is not an export.
"""

from __future__ import annotations

import argparse
import asyncio
import inspect
import json
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

CONFIRMATION_WORD = "RECONCILE"


def _users_from_args(args: argparse.Namespace) -> list[str]:
    users: list[str] = []
    if args.users:
        users.extend(u.strip() for u in args.users.split(",") if u.strip())
    if args.users_file:
        users.extend(
            line.strip()
            for line in Path(args.users_file).read_text().splitlines()
            if line.strip() and not line.startswith("#")
        )
    # Order is preserved, duplicates are not: the plan is per account.
    seen: set[str] = set()
    unique = []
    for user in users:
        if user not in seen:
            seen.add(user)
            unique.append(user)
    return unique


def _legacy_figures(users: list[str], from_json: str | None):
    from payments.wallet_reconciliation import UNKNOWN_SOURCE, LegacyBalance

    captured: dict[str, dict] = {}
    if from_json:
        captured = json.loads(Path(from_json).read_text())

    candidates: list[LegacyBalance] = []
    for user in users:
        entry = captured.get(user)
        if entry is not None:
            try:
                amount = Decimal(str(entry["amount"]))
            except (KeyError, InvalidOperation) as exc:
                candidates.append(
                    LegacyBalance(
                        user_id=user,
                        amount=None,
                        source=UNKNOWN_SOURCE,
                        detail=f"unreadable captured figure: {exc}",
                    )
                )
                continue
            candidates.append(
                LegacyBalance(
                    user_id=user,
                    amount=amount,
                    source=str(entry.get("source") or UNKNOWN_SOURCE),
                    detail=str(entry.get("detail") or ""),
                )
            )
            continue

        amount = None
        detail = "subscription manager could not answer"
        try:
            from api.billing import _get_subscription_manager

            subscription = _get_subscription_manager().get_user_subscription(user)
            if subscription is not None and hasattr(subscription, "wallet_balance"):
                amount = Decimal(str(subscription.wallet_balance))
                detail = ""
        except Exception as exc:
            detail = f"subscription manager: {exc}"
        candidates.append(
            LegacyBalance(
                user_id=user,
                amount=amount,
                source="subscription_manager" if amount is not None else UNKNOWN_SOURCE,
                detail=detail,
            )
        )
    return candidates


def collect_broker_figures(
    users: list[str],
    *,
    peek: "Callable[[str], object] | None" = None,
    info: "Callable[[str, object], object] | None" = None,
) -> tuple[dict[str, dict], list[dict]]:
    """Read each account's broker balance. Returns (figures, skipped).

    `peek` and `info` are injectable so the refusals below can be driven without a
    live broker: the interesting behaviour is what happens when there is no
    figure, and that is exactly the case a live broker will not produce on
    demand.

    A skipped account is never turned into a number. `0.00` from a broker that
    timed out is a confiscation, and an unattributed figure cannot be told apart
    from money the reconciler invented — the rule the whole script is built on.
    """
    from decimal import Decimal, InvalidOperation

    if peek is None or info is None:
        from core.account_registry import get_account_registry

        registry = get_account_registry()
        peek = peek or registry.peek

        def _read(user_id: str, broker: object) -> object:
            get = getattr(broker, "get_account_info", None)
            if get is None:
                return None
            result = get()
            if inspect.isawaitable(result):
                return asyncio.run(result)
            return result

        info = info or _read

    figures: dict[str, dict] = {}
    skipped: list[dict] = []
    for user in users:
        broker = peek(user)
        if broker is None:
            skipped.append(
                {"user_id": user, "reason": "no broker is materialised for this account in this process"}
            )
            continue
        try:
            account = info(user, broker)
        except Exception as exc:  # a broker that raises is not a zero balance
            skipped.append({"user_id": user, "reason": f"broker read failed: {exc}"})
            continue
        balance = getattr(account, "balance", None)
        if balance is None and isinstance(account, dict):
            balance = account.get("balance")
        if balance is None:
            skipped.append({"user_id": user, "reason": "broker returned no balance"})
            continue
        try:
            amount = Decimal(str(balance))
        except (InvalidOperation, ValueError, TypeError) as exc:
            skipped.append({"user_id": user, "reason": f"unreadable broker balance: {exc}"})
            continue
        if not amount.is_finite():
            # NaN and Infinity are not money. Seeding one writes a balance no
            # arithmetic can recover from, and it would pass a `is not None` test.
            skipped.append({"user_id": user, "reason": "broker balance is not a finite number"})
            continue
        # The owner's answer to "which venue" was "any connected broker", so the
        # source names the broker rather than a venue chosen in advance: a figure
        # is attributed to the class that answered, and a mixed estate stays
        # readable in `--from-json`.
        kind = type(broker).__name__ or "unknown"
        figures[user] = {
            "amount": str(amount),
            "source": f"broker:{kind}",
            "detail": f"read from the account registry at {datetime.now(UTC).isoformat()}",
        }
    return figures, skipped


def export_broker_figures(users: list[str], destination: str) -> int:
    """Write the `--from-json` file and report what could not be read."""
    figures, skipped = collect_broker_figures(users)
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(figures, indent=2, sort_keys=True) + "\n")
    print(f"wrote {len(figures)} broker figure(s) to {path}")
    for row in skipped:
        print(f"  skipped  {row['user_id']:<28} {row['reason']}")
    if skipped:
        print(
            f"\n{len(skipped)} account(s) have no captured figure. They are NOT in the file: "
            "run this from a process that has their broker materialised, or capture the "
            "figure by hand and add it with a source. An absent figure must not become 0.00.",
            file=sys.stderr,
        )
    return 0 if figures else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--users", help="comma-separated user ids")
    parser.add_argument("--users-file", help="one user id per line")
    parser.add_argument("--from-json", help="captured broker figures, keyed by user id")
    parser.add_argument("--apply", action="store_true", help="write the seeds")
    parser.add_argument("--confirm", help=f"must be {CONFIRMATION_WORD} with --apply")
    parser.add_argument("--readiness", action="store_true", help="report ledger maturity")
    parser.add_argument(
        "--export-figures",
        metavar="PATH",
        help="read each account's broker balance into a --from-json file; writes no ledger row",
    )
    parser.add_argument(
        "--all-users",
        action="store_true",
        help="with --export-figures: every user the account registry knows, instead of a list",
    )
    args = parser.parse_args(argv)

    users = _users_from_args(args)
    if not users and not (args.export_figures and args.all_users):
        parser.error("no users given — pass --users or --users-file (or --all-users with --export-figures)")

    if args.export_figures:
        # Before the wallet check: the export writes no ledger row, so it must
        # work in a process that has brokers but no ledger wired in.
        if args.all_users:
            from core.account_registry import get_account_registry

            known = get_account_registry().known_user_ids()
            if not known:
                print(
                    "The account registry knows no users, so there is nothing to export. "
                    "An empty file here would look like a complete capture of no accounts.",
                    file=sys.stderr,
                )
                return 1
            users = list(known)
        return export_broker_figures(users, args.export_figures)

    from core.app_state import app_state
    from payments.wallet_reconciliation import apply, plan, readiness

    wallet_manager = getattr(app_state, "wallet_manager", None)
    if wallet_manager is None:
        print(
            "No wallet ledger is wired into this process. Start the app or configure "
            "the database first — seeding into nothing would report success and write "
            "no rows.",
            file=sys.stderr,
        )
        return 2

    if args.readiness:
        state = readiness(wallet_manager, users)
        print(json.dumps(state, indent=2))
        return 0 if state["ready"] else 1

    seeds = plan(wallet_manager, _legacy_figures(users, args.from_json))
    print("plan:")
    for seed in seeds:
        if seed.will_apply:
            print(f"  SEED  {seed.user_id:<28} {seed.amount:>10} from {seed.source}")
        else:
            print(f"  skip  {seed.user_id:<28} {seed.skip_reason}")

    if not args.apply:
        print(f"\nDry run. {sum(1 for s in seeds if s.will_apply)} account(s) would be seeded.")
        print(f"Re-run with --apply --confirm {CONFIRMATION_WORD} to write.")
        return 0

    if args.confirm != CONFIRMATION_WORD:
        print(
            f"--apply writes money records and needs --confirm {CONFIRMATION_WORD}.",
            file=sys.stderr,
        )
        return 2

    report = apply(wallet_manager, seeds)
    print(json.dumps(report.as_dict(), indent=2))
    if report.failed:
        print("Some seeds failed. The ledger was not fully reconciled.", file=sys.stderr)
        return 1
    state = readiness(wallet_manager, users)
    print(json.dumps({"readiness": state}, indent=2))
    return 0 if state["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
