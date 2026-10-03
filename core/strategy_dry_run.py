# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
core/strategy_dry_run.py — the composed pre-deployment dry run (§A24)
=====================================================================

``backtesting/strategy_dry_run.py`` holds the mechanics: the policy, the
held-out bars, the harness the sandbox runs, the verdict. It may not import
``ai`` or ``security``, and ``strategies`` may not import ``backtesting``
(``package_register.toml``; the reverse edge already exists, so it would be a
cycle). ``core`` may import all four, so the dry run is composed here and the
registry calls this module:

* the sandbox is ``ai.sandbox.runner.run`` — the one shared sandbox;
* the static screen is the registry's AST denylist plus
  ``security.ai_repair_sandbox.validate_repair_source``, the same two screens
  ``DynamicStrategyRegistry.register_strategy`` applies.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from backtesting.strategy_dry_run import DryRunPolicy, DryRunReport, held_out_bars, refusal, run_dry_run

__all__ = ["DryRunPolicy", "DryRunReport", "dry_run_strategy", "held_out_bars"]


def _security_screen(source_code: str) -> list[str]:
    from security.ai_repair_sandbox import validate_repair_source

    screened = validate_repair_source(source_code)
    return [] if screened.accepted else list(screened.reason_codes)


def dry_run_strategy(
    source_code: str,
    *,
    name: str,
    symbol: str,
    timeframe: str,
    bars: Any = None,
    provenance: dict[str, Any] | None = None,
    bars_loader: Callable[[str], tuple[Any, dict[str, Any]]] | None = None,
    policy: DryRunPolicy | None = None,
) -> DryRunReport:
    """Dry-run *source_code* in the shared sandbox. Blocking; never raises.

    ``bars_loader(symbol)`` supplies held-out bars when ``bars`` is not given
    (the registry passes its own seam); with neither, the committed history is
    used. A loader that cannot find history is a ``NO_DATA`` refusal.
    """
    if bars is None and bars_loader is not None:
        try:
            bars, provenance = bars_loader(symbol)
        except FileNotFoundError as exc:
            return refusal(source_code, "NO_DATA", f"no held-out history to dry-run against: {exc}", policy)
    try:
        from ai.sandbox import runner

        sandbox_run = runner.run
    except Exception:  # an unavailable sandbox is a refusal, decided downstream
        sandbox_run = None
    return run_dry_run(
        source_code,
        name=name,
        symbol=symbol,
        timeframe=timeframe,
        sandbox_run=sandbox_run,
        screen=_security_screen,
        bars=bars,
        provenance=provenance,
        policy=policy,
    )
