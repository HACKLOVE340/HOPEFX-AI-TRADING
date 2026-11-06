"""Time-windowed loss guard for the live trade executor.

Re-implements the *pattern* of Freqtrade's StoplossGuard (GPL-3.0; no code
copied). The existing consecutive-loss streak in ``TradeExecutor`` resets on
any win. This guard instead counts losing closes inside a rolling window, so
``max_losses`` losses within ``window_seconds`` pause new entries for
``pause_seconds``, even when wins are interleaved.

Definition of a loss matches ``TradeExecutor._update_streak``: a realised P&L
of zero or less. Non-finite P&L is unmeasured, so it changes nothing: it is
neither a loss nor a win, and it is never recorded as zero.

Exits are not blocked here. The executor only consults this guard on the
entry path (``execute_signal``), not on ``close_position``.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from numbers import Real


class StoplossGuard:
    """Rolling-window loss counter with a timed entry pause."""

    def __init__(
        self,
        max_losses: int = 3,
        window_seconds: float = 3600.0,
        pause_seconds: float = 3600.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if isinstance(max_losses, bool) or not isinstance(max_losses, int) or max_losses < 1:
            raise ValueError(f"max_losses must be an integer >= 1, got {max_losses!r}")
        for name, value in (("window_seconds", window_seconds), ("pause_seconds", pause_seconds)):
            if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be a finite number > 0, got {value!r}")
        if clock is None:
            import time

            clock = time.monotonic
        self.max_losses = max_losses
        self.window_seconds = float(window_seconds)
        self.pause_seconds = float(pause_seconds)
        self._clock = clock
        self._loss_times: list[float] = []
        self._paused_until: float | None = None

    def record_close(self, realized_pnl: object) -> bool:
        """Record one closed trade. Returns True when this close starts a pause."""
        if isinstance(realized_pnl, bool) or not isinstance(realized_pnl, Real):
            return False
        pnl = float(realized_pnl)
        if not math.isfinite(pnl):
            return False
        if pnl > 0:
            return False

        now = self._clock()
        self._loss_times = [t for t in self._loss_times if now - t < self.window_seconds]
        self._loss_times.append(now)
        if len(self._loss_times) >= self.max_losses:
            self._paused_until = now + self.pause_seconds
            self._loss_times = []
            return True
        return False

    def blocked(self) -> tuple[bool, float]:
        """Return ``(paused, seconds_remaining)``. Expires the pause when due."""
        if self._paused_until is None:
            return False, 0.0
        remaining = self._paused_until - self._clock()
        if remaining > 0:
            return True, remaining
        self._paused_until = None
        return False, 0.0

    def recent_losses(self) -> int:
        """Losses still inside the window (for status reporting)."""
        now = self._clock()
        return sum(1 for t in self._loss_times if now - t < self.window_seconds)
