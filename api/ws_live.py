# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
api/ws_live.py
==============
Live WebSocket endpoint at /ws/live — matches the frontend protocol.

Message format (server → client):
  { "type": "price_tick",      "data": PriceTick }
  { "type": "position_update", "data": Position  }
  { "type": "position_close",  "data": {"id": str} }
  { "type": "signal",          "data": Signal    }
  { "type": "account_update",  "data": AccountMetrics }
  { "type": "heartbeat" }
  { "type": "error",           "code": str, "message": str }
  { "type": "microstructure",  "data": MicrostructureSnapshot }  — chart-bot channel
  { "type": "volume_delta",    "data": VolumeDeltaBar }          — chart-bot channel
  { "type": "sentiment_update","data": { "signal": SentimentSignal, "recent_articles": NewsArticle[] } }  — chart-bot channel
  { "type": "risk_update",     "data": RiskSnapshot }            — chart-bot channel
  { "type": "equity_update",   "data": EquitySnapshot }          — chart-bot channel
  { "type": "news_item",       "data": NewsItem }                — chart-bot channel

Message format (client → server):
  { "type": "auth",        "token": "Bearer <jwt>" }
  { "type": "subscribe",   "channels": ["prices", "signals", ...] }
  { "type": "ping" }
  { "type": "unsubscribe", "channels": [...] }

Authentication
--------------
Clients MUST send an auth message within AUTH_TIMEOUT_SECONDS (default 5 s)
of connecting, or the connection is closed with code 4001.

  { "type": "auth", "token": "Bearer eyJ..." }

After successful auth, the connection is associated with a user_id so
per-user channels (e.g. "account", "positions") only deliver that user's data.

Heartbeat
---------
Server sends { "type": "heartbeat" } every HEARTBEAT_INTERVAL_SECONDS.
Clients should respond with { "type": "ping" } to confirm liveness.
Connections that miss HEARTBEAT_MISS_LIMIT consecutive heartbeats are closed.

Reconnection
------------
On disconnect the client should reconnect with exponential back-off.
The server assigns a new connection_id on each reconnect — no session state
is preserved server-side (stateless design).
"""

from __future__ import annotations

import asyncio
import importlib
import itertools
import json
import logging
import os
from datetime import datetime, timezone

UTC = timezone.utc
from typing import Any

from core.account_metrics import margin_level as _margin_level
from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

logger = logging.getLogger(__name__)

router = APIRouter(tags=["WebSocket Live"])

# Tracks last mid price per symbol for change_pct calculation
import threading as _threading

_last_mid: dict[str, float] = {}
_last_mid_lock = _threading.Lock()

# ── Auth / heartbeat config ───────────────────────────────────────────────────
# 5 s is sufficient for any legitimate client on a normal connection.
# 30 s was too long — it allowed unauthenticated connections to hold a slot
# for half a minute, enabling trivial resource exhaustion.
# 20s (was 5s): on a cold page load the client must first silently refresh its
# access token before it can send the WS auth message; on a busy/slow machine
# that round-trip can exceed 5s, causing the server to drop the socket (4001)
# and churn reconnects. 20s is comfortably above any normal auth round-trip.
AUTH_TIMEOUT_SECONDS: float = float(os.getenv("WS_AUTH_TIMEOUT", "20"))
HEARTBEAT_INTERVAL_SECONDS: float = float(os.getenv("WS_HEARTBEAT_INTERVAL", "30"))
HEARTBEAT_MISS_LIMIT: int = int(os.getenv("WS_HEARTBEAT_MISS_LIMIT", "3"))
# Hard bound on a single socket write. A frozen TCP window makes send_text
# block rather than raise, so without this one stalled client held the shared
# broadcast loop and every other client stopped receiving data (S8-01).
_SEND_TIMEOUT_S: float = float(os.getenv("WS_SEND_TIMEOUT_S", "2.0"))
# Set to "false" to allow unauthenticated connections (dev/demo mode only).
# In production this MUST be true — all WS data (prices, signals, account
# updates) would otherwise be broadcast to unauthenticated connections.
#
# Fail closed: only an explicit false spelling turns authentication off. An
# exact "true" comparison made "1", "yes" and "on" turn it OFF (third
# independent review of PR #438). Every WebSocket reader uses this one parser.
_WS_AUTH_FALSE = frozenset({"0", "false", "no", "off"})
_WS_AUTH_TRUE = frozenset({"1", "true", "yes", "on"})


def ws_auth_required() -> bool:
    """WS_AUTH_REQUIRED, read now. False only for 0/false/no/off; anything else requires auth."""
    raw = (os.getenv("WS_AUTH_REQUIRED") or "").strip().lower()
    if raw in _WS_AUTH_FALSE:
        return False
    if raw and raw not in _WS_AUTH_TRUE:
        logger.warning("WS_AUTH_REQUIRED=%r is not a recognised boolean; WebSocket auth stays required", raw)
    return True


WS_AUTH_REQUIRED: bool = ws_auth_required()

_APP_ENV: str = os.getenv("APP_ENV", "development").strip().lower()
if _APP_ENV == "production" and not WS_AUTH_REQUIRED:
    raise RuntimeError(
        "WS_AUTH_REQUIRED=false is not permitted in production (APP_ENV=production). "
        "Set WS_AUTH_REQUIRED=true or remove the override."
    )


async def _safe_ws_close(websocket: Any, code: int = 1000, reason: str = "") -> None:
    """Close a WebSocket, ignoring errors when it is already closed."""
    import contextlib

    with contextlib.suppress(RuntimeError):
        await websocket.close(code=code, reason=reason)


def _ws_origin_allowed(websocket: Any) -> bool:
    """Defense-in-depth against cross-site WebSocket hijacking.

    Browsers attach an ``Origin`` header to WS upgrade requests. We allow:
      - a *missing* Origin (non-browser clients — server scripts, mobile, tests):
        the JWT handshake still gates access, so this isn't a bypass;
      - an Origin in the app's configured allow-list (same list as CORS);
      - a same-origin request (Origin host == Host header).
    A *present* Origin matching none of these is rejected. When no allow-list is
    configured (local dev / misconfig) we don't block, to avoid breaking dev.
    """
    origin = websocket.headers.get("origin")
    if not origin:
        return True
    try:
        allowed = list(getattr(websocket.app.state, "allowed_origins", []) or [])
    except Exception:
        allowed = []
    if not allowed:
        return True
    if origin in allowed:
        return True
    host = websocket.headers.get("host", "")
    return bool(host) and origin.endswith("://" + host)


async def _reject_ws_bad_origin(websocket: Any) -> bool:
    """Reject (close before accept) a WS whose Origin isn't allowed.

    Returns True if the connection was rejected so the caller can ``return``.
    """
    if _ws_origin_allowed(websocket):
        return False
    import contextlib

    logger.warning("WS rejected: disallowed Origin %r", websocket.headers.get("origin"))
    with contextlib.suppress(Exception):
        await websocket.close(code=4403, reason="origin_not_allowed")
    return True


# ─── WebSocket credential channel ─────────────────────────────────────────────
#
# Browsers give `new WebSocket()` no way to set a header, so the token has to
# ride on something the handshake already carries. The subprotocol list is that
# something: it travels in `Sec-WebSocket-Protocol`, a header, and so stays out
# of access logs, browser history and `Referer` — unlike the query string, which
# is where this product used to put it.

WS_AUTH_SUBPROTOCOL = "hopefx.auth.bearer"


def ws_accept_subprotocol(websocket: Any) -> str | None:
    """The subprotocol to echo on ``accept()``, or None.

    RFC 6455 requires the server to name back one of the client's offered
    subprotocols. A browser that offers ``hopefx.auth.bearer`` and hears
    nothing back closes the connection immediately — a silent failure that
    looks like a broken endpoint rather than a handshake mismatch.
    """
    try:
        offered = websocket.headers.get("sec-websocket-protocol") or ""
    except Exception:
        return None
    parts = [p.strip() for p in offered.split(",")]
    return WS_AUTH_SUBPROTOCOL if WS_AUTH_SUBPROTOCOL in parts else None


WS_TICKET_TTL_S = 30.0
_WS_TICKET_PREFIX = "wstkt:"
_ws_tickets: dict[str, tuple[dict[str, Any], float]] = {}


def issue_ws_ticket(sub: str, *, role: str = "trader", ttl_s: float = WS_TICKET_TTL_S) -> dict[str, Any]:
    """Issue a single-use short-lived WebSocket auth ticket (Directive 76)."""
    import secrets as _secrets
    import time as _time

    now = _time.monotonic()
    for tok in [k for k, (_p, exp) in _ws_tickets.items() if exp <= now]:
        _ws_tickets.pop(tok, None)
    raw = _secrets.token_urlsafe(24)
    _ws_tickets[raw] = ({"sub": sub, "role": role, "auth_via": "ws_ticket"}, now + max(1.0, float(ttl_s)))
    return {"ticket": raw, "expires_in_s": int(ttl_s)}


def consume_ws_ticket(ticket: str) -> dict[str, Any] | None:
    """Consume a single-use WebSocket ticket; returns payload once or None if expired/unknown."""
    import time as _time

    entry = _ws_tickets.pop(ticket, None)
    if entry is None:
        return None
    payload, expires_at = entry
    if _time.monotonic() > expires_at:
        return None
    return dict(payload)


def ws_auth_token(websocket: Any) -> str | None:
    """Extract the bearer token or single-use ticket a client offered, preferring header/ticket.

    Order:

    1. ``Sec-WebSocket-Protocol: hopefx.auth.bearer, <token>`` — preferred.
    2. ``?ticket=<one-time-ticket>`` — single-use 30s ticket (Directive 76), never a JWT.
    3. ``?token=<token>`` — deprecated. Still accepted so existing scripts and
       non-browser clients keep working, but every use is logged, and a
       deployment whose clients have all moved can refuse it outright with
       ``WS_ALLOW_QUERY_TOKEN=false``.

    Runs before authentication, so every input here is attacker-controlled and
    nothing in it may raise.
    """
    try:
        offered = websocket.headers.get("sec-websocket-protocol") or ""
    except Exception:
        offered = ""
    parts = [p.strip() for p in offered.split(",") if p.strip()]
    if len(parts) >= 2 and parts[0] == WS_AUTH_SUBPROTOCOL:
        return parts[1]

    try:
        ticket = websocket.query_params.get("ticket") or ""
    except Exception:
        ticket = ""
    if ticket:
        return f"{_WS_TICKET_PREFIX}{ticket}"

    if os.getenv("WS_ALLOW_QUERY_TOKEN", "true").strip().lower() in {"0", "false", "no", "off"}:
        return None

    try:
        token = websocket.query_params.get("token") or ""
    except Exception:
        return None
    if not token:
        return None

    client = getattr(getattr(websocket, "client", None), "host", "unknown")
    logger.warning(
        "WS auth token supplied in the query string by %s — deprecated, it reaches access "
        "logs and Referer headers; use the %r subprotocol or ?ticket= instead",
        client,
        WS_AUTH_SUBPROTOCOL,
    )
    return token


def _validate_ws_token(token: str) -> dict | None:
    """Validate a Bearer token or single-use ticket from a WS auth message. Returns payload or None."""
    if token.startswith(_WS_TICKET_PREFIX):
        return consume_ws_ticket(token[len(_WS_TICKET_PREFIX) :])
    token = token.removeprefix("Bearer ")
    try:
        from auth.jwt import decode_access_token

        return decode_access_token(token)
    except Exception as exc:
        logger.debug("WS token validation failed: %s", exc)
        return None


# ─── Connection registry ──────────────────────────────────────────────────────


class LiveConnectionManager:
    """
    Manages all active /ws/live connections.

    Per-connection state:
      - WebSocket object
      - Subscribed channels (set of strings)
      - Authenticated user_id (None = unauthenticated)
      - Heartbeat miss counter
    """

    # Channels carrying account-private financial data. These must NEVER be
    # delivered via the "empty subscription = all channels" firehose — a
    # freshly-connected client would otherwise passively receive private
    # balance/PnL/risk data without ever opting in. They require an explicit
    # subscribe, and account/equity/risk should be pushed via send_to_user.
    # `ai_jobs` carries the operator's prompt and the model's answer, so it is
    # private for the same reason `account` is: without this, a connection with
    # an EMPTY subscription receives it, and one operator's prompt lands on
    # another's screen. That is S8-02's exact shape — right user, wrong channel.
    # `support_queue` carries other customers' subject lines and escalation
    # reasons, so it is private for the same reason `account` is — and
    # privileged as well, see below.
    _PRIVATE_CHANNELS: frozenset[str] = frozenset(
        {"account", "equity", "risk", "positions", "alerts", "ai_jobs", "support_queue"}
    )

    #: Channels an explicit subscribe is NOT enough to join.
    #:
    #: `_PRIVATE_CHANNELS` solves a different problem: it keeps private data out
    #: of the "empty subscription means every channel" firehose (S8-02). It says
    #: nothing about a client that *does* subscribe, and `subscribe()` used to
    #: add whatever it was given without asking who was asking.
    #:
    #: For `prices` that is right. For a channel carrying other customers'
    #: support threads it is a disclosure: any authenticated account could have
    #: subscribed to `support_queue` and watched the operator's screen.
    #:
    #: Every privileged channel must also be private, or the role check is
    #: bypassed by not subscribing at all. A test asserts that containment.
    _PRIVILEGED_CHANNELS: dict[str, frozenset[str]] = {
        "support_queue": frozenset({"admin", "superadmin"}),
    }

    def __init__(self) -> None:
        self._connections: dict[str, WebSocket] = {}
        self._subscriptions: dict[str, set[str]] = {}
        # connection_id → user_id (None until auth message received)
        self._user_ids: dict[str, str | None] = {}
        # connection_id → role from the token, or None
        self._roles: dict[str, str | None] = {}
        # Monotonic per-CHANNEL sequence. A client tracks the last seq it saw
        # on each channel; a jump means it missed a message and should
        # resynchronise. This matters for the state channels — positions,
        # account, risk are deltas, so a dropped one leaves the UI wrong
        # indefinitely rather than for one tick. See S8-03.
        #
        # Per channel rather than per connection on purpose: the payload is
        # serialised once per broadcast and shared by every subscriber (the
        # O(1) fan-out S8-01 depends on). A per-connection counter would force
        # a re-serialise per client.
        self._channel_seq: dict[str, int] = {}
        # connection_id → heartbeat miss count
        self._hb_misses: dict[str, int] = {}
        # itertools.count is thread-safe in CPython (C-level increment) and
        # produces unique IDs even when multiple coroutines call connect()
        # concurrently — no lock needed for ID generation.
        self._counter = itertools.count(1)

    def _new_id(self) -> str:
        return f"conn_{next(self._counter)}"

    async def connect(self, ws: WebSocket) -> str:
        # Generate the ID before the await so the counter advances atomically
        # relative to other synchronous code. The await in ws.accept() is a
        # suspension point; generating the ID first ensures no two connections
        # share the same ID even if accept() yields to another coroutine.
        cid = self._new_id()
        await ws.accept()
        self._connections[cid] = ws
        self._subscriptions[cid] = set()
        self._user_ids[cid] = None
        self._roles[cid] = None
        self._hb_misses[cid] = 0
        logger.info("WS connected: %s  total=%d", cid, len(self._connections))
        return cid

    def authenticate(self, cid: str, user_id: str, *, role: str | None = None) -> None:
        """Associate a connection with an authenticated user."""
        self._user_ids[cid] = user_id
        # No role claim means no role — an unmeasured value is absent, never
        # best-case. `subscribe` fails closed on it.
        self._roles[cid] = role
        logger.info("WS authenticated: %s  user=%s", cid, user_id)

    def is_authenticated(self, cid: str) -> bool:
        return self._user_ids.get(cid) is not None

    def get_user_id(self, cid: str) -> str | None:
        return self._user_ids.get(cid)

    def disconnect(self, cid: str) -> None:
        self._connections.pop(cid, None)
        self._subscriptions.pop(cid, None)
        self._user_ids.pop(cid, None)
        # Dropped with the connection: a leaked entry would let a later
        # connection reusing this id inherit an operator's role.
        self._roles.pop(cid, None)
        self._hb_misses.pop(cid, None)
        logger.info("WS disconnected: %s  total=%d", cid, len(self._connections))

    def role_for(self, cid: str) -> str | None:
        """The role this connection authenticated with, if any."""
        return self._roles.get(cid)

    def subscribe(self, cid: str, channels: list[str]) -> list[str]:
        """Subscribe, and return the channels refused for lack of a role.

        Returns rather than silently dropping, and the caller tells the client.
        A client that believes it is subscribed and receives nothing looks
        exactly like a quiet channel — on the support queue that is an operator
        watching an empty screen while customers wait.

        One refused channel does not discard the rest of the request.
        """
        if cid not in self._subscriptions:
            return []

        role = self._roles.get(cid)
        refused: list[str] = []
        allowed: list[str] = []
        for channel in channels:
            required = self._PRIVILEGED_CHANNELS.get(channel)
            if required is not None and role not in required:
                refused.append(channel)
                logger.warning("WS %s refused privileged channel %r (role=%r)", cid, channel, role)
                continue
            allowed.append(channel)

        self._subscriptions[cid].update(allowed)
        return refused

    def unsubscribe(self, cid: str, channels: list[str]) -> None:
        if cid in self._subscriptions:
            self._subscriptions[cid].difference_update(channels)

    def record_pong(self, cid: str) -> None:
        """Reset heartbeat miss counter when client responds."""
        self._hb_misses[cid] = 0

    def record_hb_miss(self, cid: str) -> int:
        """Increment miss counter. Returns new count."""
        self._hb_misses[cid] = self._hb_misses.get(cid, 0) + 1
        return self._hb_misses[cid]

    def _stamp(self, channel: str, msg: dict) -> dict:
        """Return a copy of *msg* carrying its channel and next sequence number.

        A copy, not an in-place update: broadcasters reuse message dicts, and
        mutating one would leave a stale ``seq`` on the caller's object.
        """
        seq = self._channel_seq.get(channel, 0) + 1
        self._channel_seq[channel] = seq
        return {**msg, "channel": channel, "seq": seq}

    async def _send_bounded(self, cid: str, ws: Any, payload: str) -> bool:
        """Send *payload* to one socket under a hard timeout.

        A frozen TCP window (sleeping laptop, congested mobile link) makes
        ``send_text`` **block** rather than raise once the kernel buffer fills.
        Every ``asyncio.wait_for`` in this module wrapped a ``receive_text``;
        none wrapped a send, so one such client could hold the shared fan-out
        indefinitely. See docs/HARDENING_BACKLOG.md S8-01.

        Returns True on success; False when the client should be disconnected.
        """
        try:
            await asyncio.wait_for(ws.send_text(payload), timeout=_SEND_TIMEOUT_S)
            return True
        except TimeoutError:
            logger.warning(
                "WS send timed out after %.1fs for %s — disconnecting slow consumer",
                _SEND_TIMEOUT_S,
                cid,
            )
            return False
        except Exception as exc:
            # INFO, not debug: at production log level a client silently losing
            # messages produced no operational signal at all (S8-04).
            logger.info("WS send failed for %s: %s", cid, exc)
            return False

    async def send(self, cid: str, msg: dict) -> None:
        ws = self._connections.get(cid)
        if ws and not await self._send_bounded(cid, ws, json.dumps(msg)):
            self.disconnect(cid)

    async def broadcast(self, channel: str, msg: dict) -> None:
        """Send to all connections subscribed to channel.

        JSON serialization is performed once before the loop so the cost is
        O(1) regardless of the number of connected clients. Previously the
        message was serialized inside the loop — O(n) allocations per tick.

        Empty subscription set = subscribed to all channels (pre-subscribe
        state while the client is still sending its subscribe message).
        """
        # Serialize once — reuse the string for every send. The sequence is
        # stamped here, before serialisation, so every subscriber gets the same
        # bytes (S8-03 without undoing S8-01's O(1) fan-out).
        payload = json.dumps(self._stamp(channel, msg))
        # Private channels require an explicit subscription; never deliver them
        # via the implicit "empty subscription = all channels" firehose.
        implicit_all_ok = channel not in self._PRIVATE_CHANNELS

        targets = [
            (cid, ws)
            for cid, subs in list(self._subscriptions.items())
            if (channel in subs or (not subs and implicit_all_ok)) and (ws := self._connections.get(cid)) is not None
        ]
        if not targets:
            return

        # Fan out CONCURRENTLY under a per-send timeout. This loop used to await
        # each socket in turn, so one client whose TCP window had frozen blocked
        # the shared tick broadcaster and every other trader stopped receiving
        # prices — while the 30s stale-feed watchdog could not fire either,
        # because its deadline is only refreshed at the top of a loop that was
        # no longer iterating. See docs/HARDENING_BACKLOG.md S8-01.
        results = await asyncio.gather(
            *(self._send_bounded(cid, ws, payload) for cid, ws in targets),
            return_exceptions=True,
        )
        for (cid, _ws), ok in zip(targets, results, strict=False):
            if ok is not True:
                self.disconnect(cid)

    async def broadcast_signal(self, symbol: str, signal: dict) -> None:
        """Called by signal_engine.py to push a signal to all 'signals' subscribers."""
        await self.broadcast("signals", {"type": "signal", "data": signal})
        try:
            from api.social_feed import _social_feed_broadcast as _sf_broadcast

            await _sf_broadcast(signal)
        except Exception:  # nosec B110  # noqa: S110
            pass

    async def send_to_user(self, user_id: str, channel: str, msg: dict) -> None:
        """Send a message only to connections belonging to a specific user.

        Used for per-user channels: account updates, position fills, alerts.
        JSON is serialized once before the loop (same rationale as broadcast).
        """
        payload = json.dumps(self._stamp(channel, msg))
        # Same private-channel rule as broadcast(). This method kept the
        # "empty subscription = all channels" fallback without the guard, so a
        # connection still mid-handshake — or deliberately subscribed to
        # `prices` only — received private account and risk messages it never
        # asked for. Right user, wrong channel: the Round 2 fix was applied to
        # one of two sibling senders. See docs/HARDENING_BACKLOG.md S8-02.
        implicit_all_ok = channel not in self._PRIVATE_CHANNELS

        targets = [
            (cid, ws)
            for cid, uid in list(self._user_ids.items())
            if uid == user_id
            and (
                channel in self._subscriptions.get(cid, set())
                or (not self._subscriptions.get(cid, set()) and implicit_all_ok)
            )
            and (ws := self._connections.get(cid)) is not None
        ]
        if not targets:
            return

        results = await asyncio.gather(
            *(self._send_bounded(cid, ws, payload) for cid, ws in targets),
            return_exceptions=True,
        )
        for (cid, _ws), ok in zip(targets, results, strict=False):
            if ok is not True:
                self.disconnect(cid)

    @property
    def connection_count(self) -> int:
        return len(self._connections)

    def connected_user_ids(self) -> list[str]:
        """Distinct authenticated users currently connected.

        Connections whose ``user_id`` is still ``None`` — authenticated by the
        handshake but not yet identified — are omitted. The per-user account
        broadcaster iterates this, and an unidentified connection has no account
        of its own; including it would mean picking somebody's balance to send,
        which is the bug this replaced.
        """
        return sorted({uid for uid in self._user_ids.values() if uid})


# Singleton
_manager = LiveConnectionManager()


def get_live_manager() -> LiveConnectionManager:
    return _manager


# ─── Price source (live broker → price engine → GBM fallback) ────────────────

# Symbol config: vol and spread used only when no live price is available.
# Keys use the slash format the frontend expects (XAU/USD etc.).
# Seed price + quoted spread per symbol.
#
# This dict is the BASE broadcast set, not the whole of it — the broadcaster
# unions it with whatever the price engine actually carries (see
# `_broadcastable_symbols`). It must, however, cover everything the frontend
# offers, because a symbol absent from both sources is never ticked at all.
#
# It used to hold six entries while config/multi_source_feed.yaml configured
# twelve and Trade.tsx let you select all twelve. The other six were fetched,
# validated and cached by the feed, then never broadcast: selecting XPT/USD,
# USD/CHF, AUD/USD, USD/CAD, NZD/USD or ETH/USD showed "No feed" for ever, and
# Watchlist showed live prices for five of its ten symbols for the same reason.
#
# `price` is scratch space, NOT a quote. Every broadcast mid comes from
# `_get_live_price`, and `_make_tick` overwrites this field with it. Nothing may
# read `price` as if it were a price: it was read exactly once, to initialise
# the `_open_prices` change-percentage baseline, and that one read put gold's
# 3300.0 behind the header's "+33%" against a real 4,390 tick. `spread` is the
# quoted bid/ask width around the mid and IS used.
_SYMBOLS: dict[str, dict[str, float]] = {
    # ── Precious metals ──────────────────────────────────────────────────────
    "XAU/USD": {"price": 3300.0, "spread": 0.30},
    "XAG/USD": {"price": 33.0, "spread": 0.03},
    "XPT/USD": {"price": 1000.0, "spread": 0.50},
    # ── Majors ───────────────────────────────────────────────────────────────
    "EUR/USD": {"price": 1.0820, "spread": 0.0001},
    "GBP/USD": {"price": 1.2940, "spread": 0.0002},
    "USD/JPY": {"price": 149.50, "spread": 0.02},
    "USD/CHF": {"price": 0.8800, "spread": 0.0002},
    "AUD/USD": {"price": 0.6500, "spread": 0.0002},
    "USD/CAD": {"price": 1.3700, "spread": 0.0002},
    "NZD/USD": {"price": 0.6000, "spread": 0.0002},
    # ── Crypto ───────────────────────────────────────────────────────────────
    "BTC/USD": {"price": 85000.0, "spread": 10.0},
    "ETH/USD": {"price": 3000.0, "spread": 1.0},
    # Indices & energy: non-pair tickers, published and keyed as-is (the
    # store's normaliser passes non-pair tickers through unchanged).
    "US30": {"price": 44000.0, "spread": 3.0},
    "NAS100": {"price": 21000.0, "spread": 1.5},
    "USOIL": {"price": 70.0, "spread": 0.03},
}


def _broadcastable_symbols() -> list[str]:
    """Symbols to publish on the 'prices' channel this cycle.

    The base set (`_SYMBOLS`) unioned with whatever the price engine is
    actually carrying, normalised to the slash form the frontend keys on.

    The broadcaster used to iterate `_SYMBOLS` alone. That made this dict the
    real limit on what the UI could ever show, independently of the feed: a
    symbol added to config/multi_source_feed.yaml was fetched and cached and
    then silently never sent. Reading the engine's own symbol list means the
    YAML stays the single place a symbol is declared.
    """
    symbols = set(_SYMBOLS)
    try:
        from core.app_state import app_state

        pe = getattr(app_state, "price_engine", None)
        for raw in getattr(pe, "symbols", None) or ():
            slash = _to_slash(str(raw))
            if slash:
                symbols.add(slash)
    except Exception as exc:  # pragma: no cover - defensive
        logger.debug("_broadcastable_symbols: %s", exc)
    return sorted(symbols)


def _spread_for(symbol: str, mid: float) -> float:
    """Quoted spread for a symbol, falling back to 2 bps of the mid.

    The fallback matters for symbols that reach us from the price engine
    without a `_SYMBOLS` entry — they are still broadcast rather than dropped.
    """
    cfg = _SYMBOLS.get(symbol)
    if cfg and cfg.get("spread"):
        return float(cfg["spread"])
    return max(mid * 0.0002, 1e-5)


# Slash → no-slash lookup for broker.market_prices keys
# Only needed where the broker key is NOT simply the slash stripped out;
# `_get_live_price` falls back to `symbol.replace("/", "")` for everything else,
# which is correct for every pair the feed configures.
#
# "BTC/USD" used to map to "BTC/USD" — keeping the slash, unlike every other
# entry. Levels 1 and 2 look up `price_engine.get_last_price(key)` and
# `broker.market_prices[key]`, both of which key on "BTCUSD" (the name used in
# config/multi_source_feed.yaml), so Bitcoin missed the two freshest sources
# and fell through to Redis or yfinance.
_BROKER_KEY: dict[str, str] = {}

# Reverse map: broker/no-slash symbol → frontend slash format
_SLASH_SYMBOL: dict[str, str] = {v: k for k, v in _BROKER_KEY.items()}
# Extra aliases that may arrive from various publishers.
#
# GC=F and SI=F are intentionally ABSENT here. They are gold/silver FUTURES,
# a different instrument from spot XAU/USD and XAG/USD with a real, varying
# basis to spot. This table used to map "GC=F" -> "XAU/USD" and "SI=F" ->
# "XAG/USD", so any tick published under a futures ticker — from any
# publisher, present or future — would be silently relabelled as spot and
# broadcast to every connected client with no field disclosing the swap.
# CLAUDE.md: "Do not put a yfinance ticker back." Same defect ce72406 closed
# on api/ws_public.py, api/data_layer.py, api/advanced_trading.py and
# data/scheduler.py; this is the authenticated live socket's copy of it.
# With no entry, `_to_slash` below has no pair-structure rule that could
# reconstruct "XAU/USD" from "GC=F" either, so it falls through unchanged —
# a futures tick stays labelled as what it is, never fabricated as spot.
_SLASH_SYMBOL.update(
    {
        "XAUUSD": "XAU/USD",
        "XAGUSD": "XAG/USD",
        "EURUSD": "EUR/USD",
        "GBPUSD": "GBP/USD",
        "USDJPY": "USD/JPY",
        "BTCUSD": "BTC/USD",
        "ETHUSD": "ETH/USD",
        "EURUSD=X": "EUR/USD",
        "GBPUSD=X": "GBP/USD",
        "USDJPY=X": "USD/JPY",
    }
)


def _to_slash(raw: str) -> str:
    """Normalise a publisher's symbol to the slash form the frontend keys on.

    The alias table above is hand-maintained and had drifted: USDCHF, AUDUSD,
    USDCAD, NZDUSD and XPTUSD were all missing. Their ticks were published
    unchanged as "USDCHF", while frontend/src/pages/Trade.tsx looks them up as
    prices['USD/CHF'] — so the data arrived and landed under a key nothing
    read, and the tile rendered "No feed" while the feed was in fact healthy.

    Falling back to a rule instead of another list entry means the next symbol
    added to config/multi_source_feed.yaml works without a matching edit here:

      XAUUSD   -> XAU/USD      (6-char pair, split 3/3)
      XAUUSD=X -> XAU/USD      (Yahoo FX suffix stripped first)
      BTC-USD  -> BTC/USD      (dash form)
      XAU/USD  -> XAU/USD      (already normalised)
      US30     -> US30         (index — no pair structure, left alone)
    """
    if not raw:
        return raw
    if raw in _SLASH_SYMBOL:
        return _SLASH_SYMBOL[raw]
    if "/" in raw:
        return raw
    s = raw.upper()
    if s.endswith("=X"):  # Yahoo FX/metal spot suffix
        s = s[:-2]
    if "-" in s:  # BTC-USD
        base, _, quote = s.partition("-")
        return f"{base}/{quote}" if base and quote else raw
    if len(s) == 6 and s.isalpha():  # USDCHF -> USD/CHF
        return f"{s[:3]}/{s[3:]}"
    return raw  # indices, futures codes: no pair structure to infer


#: Previous-close baseline per symbol, used only for `change_pct`.
#:
#: This used to be initialised from `_SYMBOLS` — i.e. from the same synthetic
#: seed table whose gold entry is 3300.0. Stopping `_seed_from_broker` from
#: writing broker seeds in here closed one writer and left this one, which runs
#: unconditionally at import. On a fresh process the gold baseline was therefore
#: 3300.0, and the first real tick near 4,390 rendered as roughly +33%.
#:
#: It now starts empty and is filled by `_baseline_for()` from the first *real*
#: price each symbol receives. Not knowing the change yet is reported as 0.00%,
#: which is what we actually know — as opposed to a number computed against a
#: price that was never quoted.
_open_prices: dict[str, float] = {}
_prices_seeded = False


def _baseline_for(symbol: str, mid: float) -> float:
    """Previous-close baseline for *symbol*, seeded from the first real price.

    Returns *mid* itself the first time a symbol is seen, so `change_pct` is
    0.00% rather than a percentage against a fabricated open.
    """
    existing = _open_prices.get(symbol)
    if existing and existing > 0:
        return existing
    _open_prices[symbol] = mid
    return mid


def _seed_from_broker() -> None:
    """Seed _SYMBOLS and _open_prices from paper broker on first call."""
    global _prices_seeded
    if _prices_seeded:
        return
    try:
        from core.app_state import app_state

        broker = getattr(app_state, "broker", None)
        market_prices = getattr(broker, "market_prices", {}) if broker else {}
        # Only adopt values a feed actually wrote. `market_prices` is seeded
        # with a hardcoded table so offline fills work, and those seeds are not
        # quotes — gold's is 3300.0 against a spot nearer 4400.
        #
        # `_get_live_price` level 2 already screens them with has_live_price().
        # This did not, so the seeds were copied into `_SYMBOLS[sym]["price"]`
        # and, worse, into `_open_prices` — the previous-close baseline for
        # change_pct. That is why the header read "3,300.00 +0.00%": the
        # baseline and the price were the same fabricated number, so the change
        # was structurally zero and stayed zero even once real prices arrived.
        _checker = getattr(broker, "has_live_price", None)
        for sym, cfg in _SYMBOLS.items():
            broker_key = _BROKER_KEY.get(sym, sym.replace("/", ""))
            live = market_prices.get(broker_key)
            is_fed = _checker(broker_key) if callable(_checker) else True
            if is_fed and live and live > 0:
                cfg["price"] = float(live)
                _open_prices[sym] = float(live)
        _prices_seeded = True
    except Exception as exc:
        logger.debug(
            "_seed_prices_from_broker: app_state not ready yet, will retry next tick: %s",
            exc,
        )


def _fed_broker_price(broker_key: str) -> float | None:
    """Level 2: the broker's market price, only where a feed has written it.

    A broker without has_live_price() is not the paper broker and keeps the
    old behaviour. The paper broker's seed table is never returned.
    """
    try:
        from core.app_state import app_state

        broker = getattr(app_state, "broker", None)
        market_prices = getattr(broker, "market_prices", {}) if broker else {}
        live = market_prices.get(broker_key)
        _checker = getattr(broker, "has_live_price", None)
        _is_fed = _checker(broker_key) if callable(_checker) else True
        if _is_fed and live and float(live) > 0:
            return float(live)
    except Exception as exc:
        logger.debug("_get_live_price L2 (%s): %s", broker_key, exc)
    return None


def _get_live_price(symbol: str) -> float | None:
    """
    Return the current mid price from the 4-level live price chain.

    Level 1 — price_engine.get_last_price()
        Real ticks from the connected data feed (NuclearStreamer / ProductionDataEngine).
    Level 1.5 — data_layer.orchestrator.get_market_quote()
        The multi-source feed's own validated quote for this symbol. Without it
        the feed's ticks had no route to this socket at all.
    Level 2 — broker.market_prices, but only where a feed has written them
        The paper broker seeds this dict with a hardcoded table so orders can
        fill offline. Those seeds are not quotes. Being "always available when
        the broker is connected" is precisely why they must not short-circuit
        the chain: gold's seed is 3300.0 and never moves, so the header showed
        "3,300.00 +0.00%" beside a candle series near 4,400 while the badge read
        DISCONNECTED, and levels 3 and 4 below were unreachable in every
        deployment. `has_live_price()` separates fed values from seeds.
    Level 3 — Redis tick cache
        Most recent tick stored by the data feed writer (hopefx:tick_cache:{symbol}).
    Level 4 — EventBus last-known price
        Last price published on CH_TICK, held in the module-level _last_mid dict
        by the _eventbus_tick_broadcaster coroutine.

    Returns None only when all four levels fail, which triggers a no_live_feed
    status message to the client instead of fabricating a price.
    """
    broker_key = _BROKER_KEY.get(symbol, symbol.replace("/", ""))

    # Gold must not fall through to opaque legacy Redis/event-bus caches.
    # They may contain the removed Yahoo GC=F-to-spot instrument swap.
    if broker_key == "XAUUSD":
        from data_layer.orchestrator import get_market_quote

        quote = get_market_quote(broker_key)
        if quote:
            return quote.mid
        # A price a feed wrote to the broker is still a live quote. The seed
        # table never is, which _fed_broker_price() enforces.
        return _fed_broker_price(broker_key)
    # ── Level 1: price engine ─────────────────────────────────────────────────
    try:
        from core.app_state import app_state

        pe = getattr(app_state, "price_engine", None)
        if pe is not None:
            tick = pe.get_last_price(broker_key)
            if tick is not None:
                mid = getattr(tick, "mid", None) or ((getattr(tick, "bid", 0) + getattr(tick, "ask", 0)) / 2)
                if mid and mid > 0:
                    return float(mid)
    except Exception as exc:
        logger.debug("_get_live_price L1 (%s): %s", symbol, exc)

    # ── Level 1.5: the data layer's own quote surface ────────────────────────
    # The multi-source feed (Twelve Data / Alpha Vantage / Yahoo) is what prices
    # every symbol the gold manager does not, and it had no route into this
    # chain: it writes Redis (absent in most deployments) and calls its own
    # subscribers (nobody subscribed). Its validated ticks reached
    # /api/data-layer/tick and the presence plane and never the socket the UI
    # draws its price from — "the feed is running and the screen does not move".
    try:
        from data_layer.orchestrator import get_market_quote

        quote = get_market_quote(broker_key)
        if quote is not None and quote.mid > 0:
            return float(quote.mid)
    except Exception as exc:
        logger.debug("_get_live_price L1.5 (%s): %s", symbol, exc)

    # ── Level 2: broker market prices ───────────────────────────────────────
    fed = _fed_broker_price(broker_key)
    if fed is not None:
        return fed

    # ── Level 3: Redis tick cache ─────────────────────────────────────────────
    try:
        from market_data.redis_cache import MarketDataCache
        from cache.redis_pool import get_sync_client

        rc = MarketDataCache(get_sync_client())
        tick_data = rc.get_latest_tick(broker_key) or rc.get_latest_tick(symbol)
        if tick_data:
            bid = float(tick_data.get("bid", 0))
            ask = float(tick_data.get("ask", 0))
            mid = (bid + ask) / 2.0
            if mid > 0:
                return mid
    except Exception as exc:
        logger.debug("_get_live_price L3 (%s): %s", symbol, exc)

    # ── Level 4: EventBus last-known price (module-level _last_mid) ───────────
    # _last_mid is populated by _eventbus_tick_broadcaster as ticks arrive on
    # CH_TICK.  It is the last resort — stale but better than nothing.
    cached_mid = _last_mid.get(symbol) or _last_mid.get(broker_key)
    if cached_mid and cached_mid > 0:
        logger.debug("_get_live_price L4 (%s): using last-known mid=%.5f", symbol, cached_mid)
        return float(cached_mid)

    return None


def _feed_source_label() -> str | None:
    """ "simulated" when the price engine is running on its simulated feed.

    The poll path serves whatever the 4-level price chain returns; when the
    engine is on its last-resort simulated feed the ticks it serves are
    model-generated, and the frontend badges them rather than presenting them
    as live.
    """
    try:
        from core.app_state import app_state

        pe = getattr(app_state, "price_engine", None)
        if pe is not None and hasattr(pe, "get_status") and pe.get_status().get("simulated_active"):
            return "simulated"
    except Exception as exc:
        logger.debug("_feed_source_label: %s", exc)
    return None


def _make_tick(symbol: str) -> dict | None:
    """
    Build a price_tick message for the given symbol from live sources only.

    Returns None when no live price is available — callers must send a
    no_live_feed status message instead of fabricating prices.
    """
    from core.app_state import app_state
    from data_layer.orchestrator import get_display_quote

    quote = get_display_quote(
        symbol,
        price_engine=getattr(app_state, "price_engine", None),
        broker=getattr(app_state, "broker", None),
    )
    if quote is not None:
        data = quote.to_dict()
        data["symbol"] = symbol
        data["timestamp"] = int(quote.timestamp * 1000)
        data["change_pct"] = 0.0 if quote.paper_only else ((quote.mid / _baseline_for(symbol, quote.mid) - 1) * 100)
        # Provenance applies on this path too: a quote served from a simulated
        # engine must not reach the chart labelled as live.
        src = _feed_source_label()
        if src:
            data["source"] = src
        return {"type": "price_tick", "data": data}
    if symbol.replace("/", "") == "XAUUSD":
        return None
    _seed_from_broker()

    live = _get_live_price(symbol)
    if live is None:
        return None

    mid = live
    # `_SYMBOLS[symbol]` was a hard index, so a symbol reaching us from the
    # price engine without a seed entry raised KeyError inside the broadcast
    # loop instead of being ticked.
    cfg = _SYMBOLS.setdefault(symbol, {"price": mid, "spread": _spread_for(symbol, mid)})
    cfg["price"] = mid

    spread = _spread_for(symbol, mid)
    half = spread / 2
    prev = _baseline_for(symbol, mid)
    change = (mid - prev) / prev * 100 if prev > 0 else 0.0
    data = {
        "symbol": symbol,
        "bid": round(mid - half, 5),
        "ask": round(mid + half, 5),
        "mid": round(mid, 5),
        "spread": spread,
        "timestamp": int(datetime.now(UTC).timestamp() * 1000),
        "change_pct": round(change, 3),
    }
    # Provenance: badge model-generated prices as simulated (see
    # _feed_source_label).
    src = _feed_source_label()
    if src:
        data["source"] = src
    return {"type": "price_tick", "data": data}


# ─── Background broadcaster ───────────────────────────────────────────────────

_broadcast_task: asyncio.Task | None = None


#: How long the event-bus tick subscription waits without a message before it
#: treats the channel as dead. Module-level since `_eventbus_tick_once` was
#: extracted from the loop that used to own it (§E44).
_EVENTBUS_STALE_TIMEOUT_S = 30  # seconds without a tick before giving up
#: Reconnect backoff, indexed by attempt.
_retry_delays = [5, 10, 20, 30, 60]


async def _eventbus_tick_once(attempt: int) -> int:
    """One pass of the event-bus tick subscription.

    The whole loop body is a `try`, so it extracts wholesale (§E44). The
    loop's own `continue`s became `return`s: this function IS one
    iteration. Its sleeps live inside the retry paths in the body, which is
    why the shell has none — a `return` here still reaches a sleep before
    the next attempt.

    `attempt` is the reconnect backoff counter. It is taken and RETURNED rather
    than passed as state the body mutates: a parameter reassigned inside a
    function does not persist, so the shell would have retried at delay[0]
    forever and the backoff would have been silently flat.
    """
    try:
        from core.event_bus import CH_TICK, bus

        await bus.connect()
        logger.info("WS live: connected to EventBus — streaming real ticks.")
        attempt = 0  # successful connect resets backoff counter

        # Wrap each message receive with a timeout so we detect a silent
        # dead channel (connected but no publishers) within 30 s.
        _stale_deadline = asyncio.get_event_loop().time() + _EVENTBUS_STALE_TIMEOUT_S
        async for msg in bus.subscribe(CH_TICK):
            _stale_deadline = asyncio.get_event_loop().time() + _EVENTBUS_STALE_TIMEOUT_S
            if _manager.connection_count == 0:
                continue
            # Normalise to frontend PriceTick schema:
            # { type: "price_tick", data: PriceTick }

            # 1. Normalise symbol to slash format (XAU/USD, EUR/USD …)
            raw_symbol = msg.get("symbol", "XAU/USD")
            symbol = _to_slash(raw_symbol)

            if symbol in {"XAU/USD", "XAU_USD"}:
                # Read the shared service, not a competing publisher's scalar.
                # In particular never forward a legacy Yahoo futures tick.
                tick = _make_tick("XAU/USD")
                if tick is not None:
                    await _manager.broadcast("prices", tick)
                continue
            # 2. Resolve mid from bid+ask or price field
            raw_bid = msg.get("bid")
            raw_ask = msg.get("ask")
            raw_price = msg.get("price") or msg.get("mid")

            if raw_bid is not None and raw_ask is not None:
                bid = float(raw_bid)
                ask = float(raw_ask)
                mid = (bid + ask) / 2.0
            elif raw_price is not None:
                # Derive bid/ask from price using per-symbol spread config
                mid = float(raw_price)
                cfg = _SYMBOLS.get(symbol, {})
                half_spread = cfg.get("spread", mid * 0.0002) / 2
                bid = round(mid - half_spread, 5)
                ask = round(mid + half_spread, 5)
            else:
                # No usable price — skip this message
                logger.debug("_eventbus_tick_broadcaster: no price in msg for %s, skipping", symbol)
                continue

            if mid <= 0:
                continue

            spread = round(ask - bid, 5)

            # 3. Normalise timestamp to integer milliseconds
            raw_ts = msg.get("timestamp") or msg.get("ts")
            if raw_ts is None:
                ts_ms = int(datetime.now(UTC).timestamp() * 1000)
            elif isinstance(raw_ts, str):
                # ISO string → ms
                try:
                    from datetime import datetime as _dt

                    ts_ms = int(_dt.fromisoformat(raw_ts.replace("Z", "+00:00")).timestamp() * 1000)
                except Exception:
                    ts_ms = int(datetime.now(UTC).timestamp() * 1000)
            elif isinstance(raw_ts, float) and raw_ts < 1e12:
                # Unix seconds → ms
                ts_ms = int(raw_ts * 1000)
            else:
                ts_ms = int(raw_ts)

            # 4. Track previous mid for change_pct calculation (lock prevents
            #    concurrent broadcaster tasks racing on the same symbol dict)
            with _last_mid_lock:
                prev = _last_mid.get(symbol, mid)
                _last_mid[symbol] = mid
            change = ((mid - prev) / prev * 100) if prev else 0.0

            tick_data = {
                "symbol": symbol,
                "bid": round(bid, 5),
                "ask": round(ask, 5),
                "mid": round(mid, 5),
                "spread": spread,
                "timestamp": ts_ms,
                "change_pct": round(change, 4),
            }
            # Provenance: simulated-feed ticks carry source="simulated" so the
            # frontend can badge them instead of presenting them as live.
            msg_source = msg.get("source")
            if msg_source:
                tick_data["source"] = str(msg_source)
            tick = {"type": "price_tick", "data": tick_data}
            await _manager.broadcast("prices", tick)
            # Also write tick:{symbol} so ws_public.py Redis fallback chain is populated.
            try:
                from cache.redis_client import get_redis as _get_redis

                _rc = await _get_redis()
                if _rc is not None:
                    await _rc.setex(f"tick:{symbol}", 60, json.dumps(tick_data))
            except Exception as exc:
                logger.debug("Public tick cache write unavailable: %s", type(exc).__name__)
    except Exception as exc:
        delay = _retry_delays[min(attempt, len(_retry_delays) - 1)]
        logger.warning(
            "WS live: EventBus tick stream failed (%s) — retrying in %ds (attempt %d).",
            exc,
            delay,
            attempt + 1,
        )
        attempt += 1
        # The backoff sleep must happen BEFORE returning, or the shell loops
        # straight back into a reconnect and the delay this branch computed is
        # never waited. The first version returned first; the repository's own
        # unreachable-code gate caught it.
        await asyncio.sleep(delay)
        return attempt

    # Every path returns an int. Without this the success path fell off the
    # end returning None, and the next failure would index the backoff table
    # with None — a TypeError inside the reconnect handler, which is the one
    # place that must not raise.
    return attempt


async def _eventbus_tick_broadcaster() -> None:
    """Subscribe to the tick channel and fan out. Body in `_eventbus_tick_once`."""
    attempt = 0
    while True:
        attempt = await _eventbus_tick_once(attempt)


def _compute_atr_sl_tp(
    symbol: str,
    mid: float,
    direction: str,
    sl_atr_mult: float = 1.5,
    tp_atr_mult: float = 3.0,
) -> tuple[float | None, float | None]:
    """
    Compute ATR(14)-based stop-loss and take-profit prices.

    Resolution order:
    1. Recent H1 CSV from data/<symbol>_H1.csv
    2. Percentage fallback: 1% of mid stands in for ATR when no price history
       is available, so the returned levels are sl_mult/tp_mult times that.

    Returns (stop_loss, take_profit) rounded to 5 decimal places.
    sl_atr_mult and tp_atr_mult are read from env vars SL_ATR_MULT / TP_ATR_MULT
    at call time so they can be tuned without a restart.
    """
    sl_mult = float(os.getenv("SL_ATR_MULT", str(sl_atr_mult)))
    tp_mult = float(os.getenv("TP_ATR_MULT", str(tp_atr_mult)))

    atr: float | None = None

    # A tier above this one read `core.signal_engine._data_buffers`. No such
    # object exists anywhere in the repository, so the import raised on every
    # call, the handler logged it at DEBUG, and the tier never ran once. The
    # CSV below is the real first source: data/*_H1.csv is gitignored as
    # runtime market data the scheduler writes, so it is absent from a fresh
    # checkout but present in a deployment.

    # ── 1. H1 CSV written by the market-data scheduler ───────────────────────
    if atr is None:
        try:
            import pathlib

            import pandas as _pd

            broker_sym = _BROKER_KEY.get(symbol, symbol.replace("/", ""))
            csv_path = pathlib.Path(f"data/{broker_sym}_H1.csv")
            if not csv_path.exists():
                csv_path = pathlib.Path(f"data/{symbol.replace('/', '')}_H1.csv")
            if csv_path.exists():
                df = _pd.read_csv(csv_path, usecols=["high", "low", "close"]).tail(20)
                if len(df) >= 15:
                    highs = df["high"].to_numpy(dtype=float)
                    lows = df["low"].to_numpy(dtype=float)
                    closes = df["close"].to_numpy(dtype=float)
                    import numpy as _np

                    tr = _np.maximum(
                        highs[1:] - lows[1:],
                        _np.maximum(
                            _np.abs(highs[1:] - closes[:-1]),
                            _np.abs(lows[1:] - closes[:-1]),
                        ),
                    )
                    atr = float(_np.mean(tr[-14:]))
        except Exception as exc:
            logger.debug(
                "_compute_atr_sl_tp: CSV ATR calc failed, using percentage fallback: %s",
                exc,
            )

    # ── 2. Percentage fallback ────────────────────────────────────────────────
    if atr is None or atr <= 0:
        atr = mid * 0.01  # 1% percentage fallback

    # Normalised, not compared raw. The bare `direction in ("long", "buy")`
    # treated ANY other string as a short, so "LONG" or "BUY" would have put
    # the stop ABOVE a long entry — a stop that closes the position instead of
    # protecting it. Today's only caller (`_eventbus_signal_broadcaster`)
    # lower-cases and maps to exactly "long"/"short" first, so the hazard was
    # not reachable; this function's signature is public and permissive, and
    # the next caller need not be so careful. Behaviour for "long"/"short" is
    # unchanged by construction.
    is_long = direction.strip().lower() in ("long", "buy") if isinstance(direction, str) else False
    if is_long:
        return round(mid - atr * sl_mult, 5), round(mid + atr * tp_mult, 5)
    return round(mid + atr * sl_mult, 5), round(mid - atr * tp_mult, 5)


async def _signal_message_once(msg: dict) -> None:
    """Handle ONE signal_event from the bus.

    Extracted from `_eventbus_signal_broadcaster` (§E44). That function is
    an `async for` over a live bus subscription: it never returns and
    cannot be driven in-process, so everything it does — including the ATR
    stop-loss computation — had never been executed by a test.

    The loop's own `continue`s became `return`s. This function IS one
    iteration, so returning ends it exactly as `continue` did.
    """
    if msg.get("type") != "signal_event":
        return
    if _manager.connection_count == 0:
        return
    # Normalise to the frontend WsMessage schema:
    # { type: "signal", data: Signal }
    direction_raw = (msg.get("direction") or "neutral").lower()
    direction_fe = "long" if direction_raw == "buy" else "short" if direction_raw == "sell" else "neutral"
    mid = msg.get("mid", 0.0)
    symbol = msg.get("symbol", "XAU/USD")

    # Use signal-engine-provided SL/TP when present; compute ATR-based
    # levels only when the upstream signal did not supply them.
    sl = msg.get("stop_loss")
    tp = msg.get("take_profit")
    if (sl is None or tp is None) and mid > 0 and direction_fe != "neutral":
        computed_sl, computed_tp = _compute_atr_sl_tp(symbol, mid, direction_fe)
        sl = sl if sl is not None else computed_sl
        tp = tp if tp is not None else computed_tp

    signal = {
        "type": "signal",
        "data": {
            "id": f"sig_{msg.get('tick_seq', 0)}",
            "symbol": symbol,
            "direction": direction_fe,
            "confidence": msg.get("confidence", 0.0),
            "model": msg.get("model_version", "advanced_oos"),
            "entry_price": mid,
            "stop_loss": sl,
            "take_profit": tp,
            "generated_at": msg.get("timestamp", ""),
            "status": "active",
        },
    }
    await _manager.broadcast("signals", signal)


async def _eventbus_signal_broadcaster() -> None:
    """
    Subscribe to hopefx:signal and forward signal_events to clients
    subscribed to the 'signals' channel.
    """
    try:
        from core.event_bus import CH_SIGNAL, bus

        await bus.connect()
        async for msg in bus.subscribe(CH_SIGNAL):
            await _signal_message_once(msg)
    except Exception as exc:
        logger.warning("WS live: EventBus signal stream failed: %s", exc)


async def _broadcast_no_live_feed() -> None:
    """
    Notify all connected clients that no live price feed is available.

    Sends a single status message then polls every 30 s, re-sending only
    while the feed remains disconnected.  When a live price becomes
    available the EventBus broadcaster will take over on the next restart.
    """
    _NO_FEED_INTERVAL = 30  # seconds between repeat notifications
    logger.warning("WS live: no live broker feed — GBM simulation disabled.")
    while True:
        if _manager.connection_count > 0:
            await _manager.broadcast(
                "prices",
                {
                    "type": "no_live_feed",
                    "message": ("No live broker connection. Connect a broker in Settings to receive real-time prices."),
                    "timestamp": int(datetime.now(UTC).timestamp() * 1000),
                },
            )
        await asyncio.sleep(_NO_FEED_INTERVAL)


async def _price_live_only_once(no_feed_warned: set[str], startup_grace_until: float) -> None:
    """One sweep of the live-only price fan-out.

    `no_feed_warned` and `startup_grace_until` are owned by the shell and passed
    in, because they carry state ACROSS iterations: the set remembers which
    symbols have already been warned about, and re-creating it per call would
    re-warn on every tick. Parameters rather than module globals so the two
    price broadcasters cannot share one memo, and so a test can supply its own.
    """
    if _manager.connection_count == 0:
        return
    # Re-seed from broker on every cycle until we have prices
    if not _prices_seeded:
        _seed_from_broker()
    any_live = False
    for symbol in _broadcastable_symbols():
        tick = _make_tick(symbol)
        if tick is not None:
            any_live = True
            no_feed_warned.discard(symbol)
            await _manager.broadcast("prices", tick)
        else:
            # Level 5: use yfinance cache to synthesize a tick so the
            # no_live_feed banner is not shown when yfinance is working.
            yf_price = _yf_last_prices.get(symbol)
            if yf_price and yf_price > 0:
                any_live = True
                no_feed_warned.discard(symbol)
                cfg = _SYMBOLS.get(symbol, {})
                spread = cfg.get("spread", yf_price * 0.0002)
                prev = _baseline_for(symbol, yf_price)
                change_pct = ((yf_price - prev) / prev * 100) if prev > 0 else 0.0
                await _manager.broadcast(
                    "prices",
                    {
                        "type": "price_tick",
                        "data": {
                            "symbol": symbol,
                            "bid": round(yf_price - spread / 2, 5),
                            "ask": round(yf_price + spread / 2, 5),
                            "mid": round(yf_price, 5),
                            "spread": spread,
                            "timestamp": int(datetime.now(UTC).timestamp() * 1000),
                            "change_pct": round(change_pct, 4),
                        },
                    },
                )
            elif symbol not in no_feed_warned and asyncio.get_running_loop().time() > startup_grace_until:
                # Only warn after the grace period so we don't flash the
                # banner during the initial yfinance fetch.
                no_feed_warned.add(symbol)
                await _manager.broadcast(
                    "prices",
                    {
                        "type": "no_live_feed",
                        "symbol": symbol,
                        "message": (f"No live price for {symbol}. Connect a broker in Settings."),
                        "timestamp": int(datetime.now(UTC).timestamp() * 1000),
                    },
                )
    if not any_live:
        # All symbols missing — slow down polling to avoid log spam
        await asyncio.sleep(9)


async def _price_broadcaster_live_only() -> None:
    """Body in `_price_live_only_once` so a test can reach it — see §E44. Sleep stays here."""
    _no_feed_warned: set[str] = set()
    _startup_grace_until = asyncio.get_running_loop().time() + 20
    while True:
        await asyncio.sleep(1)
        await _price_live_only_once(_no_feed_warned, _startup_grace_until)


# Last-resort fallback only — the real feed (twelve_data / alpha_vantage /
# broker) is preferred at all four levels above this.
#
# XPT/USD is deliberately absent: config/multi_source_feed.yaml records that
# Yahoo no longer serves spot platinum, and that quoting an ETF or a futures
# contract in its place "would be far worse than no quote at all". It reaches
# the UI via twelve_data / alpha_vantage, or shows no feed.
#
# XAU/USD and XAG/USD are likewise deliberately absent, for the identical
# reason and not merely by analogy: Yahoo has no spot gold/silver ticker
# (delisted, verified 2026-07-26), and GC=F/SI=F are FUTURES — a different
# instrument with a real, varying basis to spot. This map used to point
# "XAU/USD" -> "GC=F" and "XAG/USD" -> "SI=F", so `_yfinance_price_once`
# below — which `start_broadcasters()` runs unconditionally every 15s for as
# long as any client is connected — fetched a futures price every cycle and
# broadcast it under the "XAU/USD"/"XAG/USD" label with nothing disclosing
# the swap. CLAUDE.md: "Do not put a yfinance ticker back." Same defect
# ce72406 closed on api/ws_public.py, api/data_layer.py,
# api/advanced_trading.py and data/scheduler.py. With no entry here, gold and
# silver are simply never fetched or broadcast by this fallback poller; they
# still reach the client through `_get_live_price`'s four legitimate levels
# (price engine / broker / Redis tick cache / EventBus) when a real feed is
# configured, or show "No live feed" otherwise.
_YF_SYMBOL_MAP: dict[str, str] = {
    "EUR/USD": "EURUSD=X",
    "GBP/USD": "GBPUSD=X",
    "USD/JPY": "USDJPY=X",
    "USD/CHF": "CHF=X",
    "AUD/USD": "AUDUSD=X",
    "USD/CAD": "CAD=X",
    "NZD/USD": "NZDUSD=X",
    "BTC/USD": "BTC-USD",
    "ETH/USD": "ETH-USD",
}

# Cache last yfinance prices so we can broadcast change_pct correctly
_yf_last_prices: dict[str, float] = {}


async def _yfinance_price_once() -> None:
    import time as _time

    if _manager.connection_count == 0:
        return
    try:
        _yf = importlib.import_module("yfinance")

        tickers = list(_YF_SYMBOL_MAP.values())
        data = await asyncio.wait_for(
            asyncio.to_thread(
                _yf.download,
                tickers,
                period="1d",
                interval="1m",
                progress=False,
                auto_adjust=True,
            ),
            # A multi-symbol Yahoo request can legitimately take longer than
            # the single-symbol REST path, especially after a circuit breaker
            # cooldown. Keep the broadcaster alive instead of dropping every
            # quote batch at the old 12-second cutoff.
            timeout=30.0,
        )
        now_ms = int(_time.time() * 1000)
        for ws_sym, yf_ticker in _YF_SYMBOL_MAP.items():
            try:
                if hasattr(data.columns, "levels"):
                    col = ("Close", yf_ticker)
                    if col not in data.columns:
                        continue
                    series = data[col].dropna()
                else:
                    series = data["Close"].dropna()
                if series.empty:
                    continue
                price = float(series.iloc[-1])
                if price <= 0:
                    continue
                cfg = _SYMBOLS.get(ws_sym, {"spread": price * 0.0002})
                spread = cfg.get("spread", price * 0.0002)
                prev = _yf_last_prices.get(ws_sym, price)
                change_pct = ((price - prev) / prev * 100) if prev > 0 else 0.0
                _yf_last_prices[ws_sym] = price
                tick = {
                    "type": "price_tick",
                    "data": {
                        "symbol": ws_sym,
                        "bid": round(price - spread / 2, 5),
                        "ask": round(price + spread / 2, 5),
                        "mid": round(price, 5),
                        "spread": spread,
                        "timestamp": now_ms,
                        "change_pct": round(change_pct, 4),
                    },
                }
                await _manager.broadcast("prices", tick)
            except Exception as _sym_exc:
                logger.debug("yfinance tick for %s failed: %s", ws_sym, _sym_exc)
    except Exception as exc:
        logger.warning("yfinance price broadcaster error (%s): %s", type(exc).__name__, exc)


async def _yfinance_price_broadcaster() -> None:
    """Body in `_yfinance_price_once` so a test can reach it — see §E44.

    The shell keeps the first-run/steady-state sleep choice, so the body's
    early `return` cannot become a spin.
    """
    _POLL_INTERVAL = 15  # seconds between yfinance fetches
    first_run = True
    while True:
        if first_run:
            first_run = False
            # Small yield so the event loop can start other tasks, then fetch.
            await asyncio.sleep(0.5)
        else:
            await asyncio.sleep(_POLL_INTERVAL)
        await _yfinance_price_once()


async def _price_broadcaster() -> None:
    """
    Broadcast price ticks.

    Runs three concurrent tasks:
    1. EventBus (hopefx:tick) — forwards real ticks from the multi-source feed
       when Redis pub/sub is active.  Silently idle when no publisher is present.
    2. yfinance poller        — fetches real market prices every 15 s and
       broadcasts ticks for all symbols.  Ensures the dashboard always has live
       prices even when the EventBus feed is silent (no API keys configured).
    3. Direct broker poll     — polls paper broker market_prices every second
       and broadcasts ticks; sends no_live_feed per-symbol only when both the
       broker AND yfinance have no price.

    All three run concurrently so yfinance prices are always flowing regardless
    of EventBus state.
    """
    await asyncio.gather(
        _eventbus_tick_broadcaster(),
        _price_broadcaster_live_only(),
        _yfinance_price_broadcaster(),
        return_exceptions=True,
    )


async def _heartbeat_once() -> None:
    if _manager.connection_count == 0:
        return
    dead: list[str] = []
    for cid in list(_manager._connections.keys()):
        await _manager.send(cid, {"type": "heartbeat"})
        if cid not in _manager._connections:
            # send() already called disconnect() on failure — skip
            continue
        misses = _manager.record_hb_miss(cid)
        if misses > HEARTBEAT_MISS_LIMIT:
            logger.info("WS closing stale connection %s (missed %d heartbeats)", cid, misses)
            dead.append(cid)
    for cid in dead:
        ws = _manager._connections.get(cid)
        if ws:
            try:
                await ws.close(code=1001, reason="heartbeat timeout")
            except Exception as exc:
                logger.debug(
                    "_heartbeat_broadcaster: error closing stale connection %s: %s",
                    cid,
                    exc,
                )
        _manager.disconnect(cid)


async def _heartbeat_broadcaster() -> None:
    """Send a heartbeat to every connection every HEARTBEAT_INTERVAL_SECONDS.

    Body in `_heartbeat_once` so a test can call it — this shell blocks
    uninterruptibly (§E44). The sleep stays here, which is what makes the
    body's early `return` equivalent to the `continue` it replaced.
    """
    while True:
        await asyncio.sleep(HEARTBEAT_INTERVAL_SECONDS)
        await _heartbeat_once()


_CHARTBOT_POLL_INTERVAL: float = float(os.getenv("WS_CHARTBOT_POLL_INTERVAL", "5"))


async def _chartbot_once() -> None:
    try:
        from data_layer.orchestrator import orchestrator as _orch

        # ── microstructure + volume_delta ─────────────────────────────────
        try:
            snap = _orch.get_microstructure_snapshot()
            if snap is not None:
                micro_data = {
                    "timestamp": snap.timestamp.isoformat(),
                    "bid": snap.bid,
                    "ask": snap.ask,
                    "spread": snap.spread,
                    "spread_pct": snap.spread_pct,
                    "volume_delta": snap.volume_delta,
                    "cumulative_delta": snap.cumulative_delta,
                    "buy_pressure": snap.buy_pressure,
                    "sell_pressure": snap.sell_pressure,
                    "order_flow_imbalance": snap.order_flow_imbalance,
                    "trade_pressure": snap.trade_pressure,
                    "vwap": snap.vwap,
                    "tick_count": snap.tick_count,
                }
                await _manager.broadcast("microstructure", {"type": "microstructure", "data": micro_data})
                await _manager.broadcast(
                    "volume_delta",
                    {
                        "type": "volume_delta",
                        "data": {
                            "volume_delta": snap.volume_delta,
                            "cumulative_delta": snap.cumulative_delta,
                            "timestamp": snap.timestamp.isoformat(),
                        },
                    },
                )
        except Exception as _exc:
            logger.debug("chartbot_broadcaster: microstructure error: %s", _exc)

        # ── sentiment ─────────────────────────────────────────────────────
        try:
            sentiment_snap = _orch.get_sentiment_snapshot()
            if sentiment_snap is not None:
                await _manager.broadcast(
                    "sentiment",
                    {"type": "sentiment_update", "data": sentiment_snap},
                )
                for article in (sentiment_snap.get("recent_articles") or [])[:3]:
                    await _manager.broadcast("news", {"type": "news_item", "data": article})
        except Exception as _exc:
            logger.debug("chartbot_broadcaster: sentiment error: %s", _exc)

        # ── risk snapshot ─────────────────────────────────────────────────
        try:
            from core.app_state import app_state as _app_state

            rm = getattr(_app_state, "risk_manager", None) if _app_state else None
            if rm is not None:
                risk_data: dict = {}
                for attr in (
                    "daily_loss_pct",
                    "max_drawdown_pct",
                    "open_risk_pct",
                    "kill_switch_active",
                ):
                    val = getattr(rm, attr, None)
                    if val is not None:
                        risk_data[attr] = val
                if risk_data:
                    await _manager.broadcast("risk", {"type": "risk_update", "data": risk_data})
        except Exception as _exc:
            logger.debug("chartbot_broadcaster: risk error: %s", _exc)

        # ── equity snapshot ───────────────────────────────────────────────
        try:
            from core.app_state import app_state as _app_state

            broker = getattr(_app_state, "broker", None) if _app_state else None
            if broker is not None:
                _acct_coro = broker.get_account_info()
                acct = await _acct_coro if asyncio.iscoroutine(_acct_coro) else _acct_coro
                if acct:
                    await _manager.broadcast(
                        "equity",
                        {
                            "type": "equity_update",
                            "data": {
                                "balance": acct.get("balance", 0.0),
                                "equity": acct.get("equity", 0.0),
                                "unrealized_pnl": acct.get("unrealized_pnl", 0.0),
                                "margin_used": acct.get("margin_used", 0.0),
                                "timestamp": datetime.now(UTC).isoformat(),
                            },
                        },
                    )
        except Exception as _exc:
            logger.debug("chartbot_broadcaster: equity error: %s", _exc)

        # ── AI analysis broadcast (from Redis cache) ──────────────────────
        # The /trading/ai-analysis REST endpoint caches its result in Redis
        # under "ai_analysis:{symbol}". We broadcast it so chart-bot clients
        # receive updates without polling.
        try:
            from cache.redis_client import get_sync_redis_client as _get_rc
            import json as _json

            _rc = _get_rc()
            if _rc:
                for _sym in ("XAUUSD", "EURUSD", "GBPUSD", "USDJPY", "BTCUSD", "ETHUSD"):
                    _raw = _rc.get(f"ai_analysis:{_sym}")
                    if _raw:
                        _analysis = _json.loads(_raw)
                        await _manager.broadcast(
                            "prices",
                            {"type": "ai_analysis", "data": _analysis},
                        )
        except Exception as _exc:
            logger.debug("chartbot_broadcaster: ai_analysis error: %s", _exc)

        # ── Pattern detection broadcast ───────────────────────────────────
        try:
            from cache.redis_client import get_sync_redis_client as _get_rc2
            import json as _json2

            _rc2 = _get_rc2()
            if _rc2:
                _praw = _rc2.get("chart_patterns:latest")
                if _praw:
                    _patterns = _json2.loads(_praw)
                    for _pat in (_patterns if isinstance(_patterns, list) else [_patterns])[:3]:
                        await _manager.broadcast(
                            "patterns",
                            {"type": "pattern_detected", "data": _pat},
                        )
        except Exception as _exc:
            logger.debug("chartbot_broadcaster: patterns error: %s", _exc)

        # ── Support/resistance level updates ──────────────────────────────
        try:
            from cache.redis_client import get_sync_redis_client as _get_rc3
            import json as _json3

            _rc3 = _get_rc3()
            if _rc3:
                _lraw = _rc3.get("sr_levels:latest")
                if _lraw:
                    _levels = _json3.loads(_lraw)
                    await _manager.broadcast(
                        "levels",
                        {"type": "level_update", "data": _levels},
                    )
        except Exception as _exc:
            logger.debug("chartbot_broadcaster: levels error: %s", _exc)

    except Exception as exc:
        logger.debug("chartbot_broadcaster: outer error: %s", exc)


async def _chartbot_broadcaster() -> None:
    """Body in `_chartbot_once` so a test can reach it — see §E44. Sleep stays here."""
    while True:
        await asyncio.sleep(_CHARTBOT_POLL_INTERVAL)
        await _chartbot_once()


async def _build_account_message(broker: Any) -> dict | None:
    """Render one account's metrics in the AccountMetrics shape the frontend
    store expects. Returns None when the broker has nothing to report."""
    # A broker that is not there has nothing to report, which is exactly what
    # the docstring promises this returns None for. Without this the call
    # raised AttributeError. Its only caller checks `resolution.broker is None`
    # first, so this was never reachable — but the contract said one thing and
    # the code did another, and the next caller reads the contract.
    if broker is None:
        return None

    from execution.broker_call import call_broker

    acct_raw = await call_broker(broker.get_account_info)
    if not acct_raw:
        return None

    # acct_raw may be an AccountInfo dataclass or a dict — handle both.
    def _acct_get(key: str, default: float = 0.0) -> Any:
        if hasattr(acct_raw, key):
            return getattr(acct_raw, key) or default
        if isinstance(acct_raw, dict):
            return acct_raw.get(key, default) or default
        return default

    balance = float(_acct_get("balance", 0.0))
    equity = float(_acct_get("equity", balance))
    margin_used = float(_acct_get("margin_used", 0.0))
    margin_free = float(_acct_get("margin_free", equity - margin_used))
    # Shared definition — core/account_metrics.margin_level. api/trading.py
    # used to return 0.0 for the same state, so a flat account read as
    # "no risk" over this socket and "margin call" over REST.
    margin_level = _margin_level(equity, margin_used)
    daily_pnl = float(_acct_get("daily_pnl", _acct_get("unrealized_pnl", 0.0)))
    daily_pnl_pct = (daily_pnl / balance * 100) if balance > 0 else 0.0
    total_pnl = float(_acct_get("total_pnl", _acct_get("realized_pnl", 0.0)))

    # This message is sent per user. Shared engine risk statistics would
    # overwrite the authenticated account statistics fetched by REST.
    closed = await call_broker(broker.get_closed_trades) if hasattr(broker, "get_closed_trades") else []
    pnls = [float(t.realized_pnl) for t in closed]
    win_rate = round(sum(p > 0 for p in pnls) / len(pnls) * 100, 2) if pnls else None
    initial = float(getattr(broker, "initial_balance", 0) or 0)
    running = initial
    peak = initial
    max_dd = None
    for pnl in pnls:
        running += pnl
        peak = max(peak, running)
        dd = (peak - running) / peak * 100 if peak > 0 else 0
        max_dd = max(max_dd or 0, dd)
    sharpe = None
    if initial > 0 and len(pnls) >= 50:
        import math

        returns = [p / initial for p in pnls]
        mean = sum(returns) / len(returns)
        std = math.sqrt(sum((r - mean) ** 2 for r in returns) / len(returns))
        sharpe = round(mean / std * math.sqrt(252), 3) if std > 0 else None

    positions = await call_broker(broker.get_positions) if hasattr(broker, "get_positions") else []
    open_trades = len(positions) if positions else int(_acct_get("open_trades", 0))

    return {
        "type": "account_update",
        "data": {
            "balance": balance,
            "equity": equity,
            "margin_used": margin_used,
            "margin_free": margin_free,
            "margin_level": round(margin_level, 2),
            "daily_pnl": round(daily_pnl, 2),
            "daily_pnl_pct": round(daily_pnl_pct, 4),
            "total_pnl": round(total_pnl, 2),
            "win_rate": win_rate,
            "sharpe_ratio": sharpe,
            "max_drawdown": round(max_dd, 4) if max_dd is not None else None,
            "open_trades": open_trades,
        },
    }


async def _account_update_once() -> None:
    if _manager.connection_count == 0:
        return
    try:
        from core.account_registry import get_account_registry

        registry = get_account_registry()
        for user_id in _manager.connected_user_ids():
            try:
                resolution = await registry.resolve(user_id)
                if resolution.broker is None:
                    continue
                if not resolution.isolated:
                    # A live single-account venue: this is the deployment's
                    # account, not this user's. Sending it would restate the
                    # exact bug in a new place.
                    continue
                account_msg = await _build_account_message(resolution.broker)
                if account_msg is None:
                    continue
                await _manager.send_to_user(user_id, "account", account_msg)
            except Exception as per_user_exc:
                logger.debug("account_update for user=%s: %s", user_id, per_user_exc)
    except Exception as exc:
        logger.debug("account_update_broadcaster: %s", exc)


async def _account_update_broadcaster() -> None:
    """Push each connected user their OWN account every _POLL_INTERVAL seconds.

    Body in `_account_update_once` so a test can reach it (§E44).
    """
    _POLL_INTERVAL = 5  # seconds
    while True:
        await asyncio.sleep(_POLL_INTERVAL)
        await _account_update_once()


# Broadcaster specs at module level so the restart callback can look them up.
_BROADCASTER_SPECS: list[tuple[str, Any]] = []

# Strong references to broadcaster tasks so they are not garbage-collected.
_broadcaster_tasks: list[asyncio.Task] = []

# True between `stop_broadcasters()` and the next `start_broadcasters()`. The
# done-callback reads it instead of re-deriving anything: without the guard,
# a broadcaster that dies BECAUSE shutdown is underway (loop teardown, a feed
# closing) was cheerfully restarted — a task created after the loop has taken
# its cancellation snapshot is a task nobody cancels, which is how a process
# that should exit in a second waits out SIGTERM (F-33).
_broadcasters_stopping: bool = False


def _broadcaster_done_callback(task: asyncio.Task) -> None:
    """Restart any broadcaster that exits unexpectedly — except during shutdown."""
    name = task.get_name()
    if task.cancelled():
        logger.debug("WS broadcaster task %r was cancelled", name)
        return

    if _broadcasters_stopping:
        logger.debug("WS broadcaster task %r exited during shutdown — not restarted", name)
        return

    exc = task.exception() if not task.cancelled() else None
    if exc is not None:
        logger.error("WS broadcaster task %r crashed: %s — restarting", name, exc, exc_info=exc)
    else:
        logger.warning("WS broadcaster task %r exited cleanly — restarting", name)

    for spec_name, coro_fn in _BROADCASTER_SPECS:
        if spec_name == name:
            try:
                loop = asyncio.get_running_loop()
                new_task = loop.create_task(coro_fn(), name=spec_name)
                new_task.add_done_callback(_broadcaster_done_callback)
                _broadcaster_tasks[:] = [t for t in _broadcaster_tasks if t.get_name() != spec_name]
                _broadcaster_tasks.append(new_task)
                logger.info("WS broadcaster %r restarted successfully", spec_name)
            except Exception as restart_exc:
                logger.error("WS broadcaster %r restart failed: %s", spec_name, restart_exc)
            break


def start_broadcasters() -> None:
    """Start background tasks (call once from app lifespan)."""
    global _broadcaster_tasks, _BROADCASTER_SPECS, _broadcasters_stopping
    loop = asyncio.get_running_loop()

    # A second lifespan in the same process (TestClient reuse, a reload) must
    # be able to start them again — so leaving must not be a one-way door.
    _broadcasters_stopping = False

    _BROADCASTER_SPECS = [
        ("price_broadcaster", _price_broadcaster),
        ("heartbeat_broadcaster", _heartbeat_broadcaster),
        ("signal_broadcaster", _eventbus_signal_broadcaster),
        ("chartbot_broadcaster", _chartbot_broadcaster),
        ("account_update_broadcaster", _account_update_broadcaster),
    ]

    _broadcaster_tasks = []
    for name, coro_fn in _BROADCASTER_SPECS:
        task = loop.create_task(coro_fn(), name=name)
        task.add_done_callback(_broadcaster_done_callback)
        _broadcaster_tasks.append(task)

    logger.info("WS live broadcasters started (price → account → signal → heartbeat → chart-bot)")


async def stop_broadcasters(timeout: float = 10.0) -> list[str]:
    """Cancel every broadcaster and report what would not stop, by name.

    The counterpart `start_broadcasters()` never had (F-33): without it, the
    only thing that ended those tasks was the interpreter destroying the event
    loop, and the restart callback fought shutdown by recreating tasks after
    the loop had taken its cancellation snapshot. The wait is bounded by
    `timeout` — a broadcaster that refuses to stop is *named and reported*,
    never waited on indefinitely, so a process that is exiting still exits.
    """
    global _broadcasters_stopping
    # The flag goes up BEFORE cancelling: the done-callbacks fire as these
    # tasks end, and a cancellation is exactly the "ended without finishing"
    # event the restart policy exists for.
    _broadcasters_stopping = True

    tasks = [t for t in _broadcaster_tasks if not t.done()]
    for task in tasks:
        task.cancel()

    if not tasks:
        return []

    done, pending = await asyncio.wait(tasks, timeout=timeout)
    stragglers = sorted(t.get_name() for t in pending)
    if stragglers:
        logger.warning(
            "WS broadcasters did not stop within %.1fs: %s — shutdown continues",
            timeout,
            ", ".join(stragglers),
        )
    else:
        logger.info("WS live broadcasters stopped")
    return stragglers


# ─── Endpoint ─────────────────────────────────────────────────────────────────


@router.websocket("/ws/live")
async def ws_live(websocket: WebSocket) -> None:
    """
        Main live WebSocket endpoint.

        Auth flow:
          1. Server accepts connection and sends { "type": "connected" }
    async def _ws_auth_gate(cid: str, websocket: WebSocket) -> bool:
             within AUTH_TIMEOUT_SECONDS, or connection is closed (4001).
          3. Server sends { "type": "auth_ok", "user_id": "..." }
          4. Client subscribes to channels and receives live data.

        Heartbeat:
          Server sends { "type": "heartbeat" } every HEARTBEAT_INTERVAL_SECONDS.
          Client should respond with { "type": "ping" } to reset the miss counter.
          After HEARTBEAT_MISS_LIMIT missed heartbeats the connection is closed (1001).

        Rate limiting:
          Max WS_MAX_CONNECTIONS_PER_IP concurrent connections per IP (default 10).
          Max WS_MAX_CONNECTIONS_PER_MINUTE new connections per IP per minute (default 20).
          Excess connections are rejected with close code 1008 before accept().
    """
    from rate_limiting.websocket_limiter import get_client_ip, get_ws_limiter

    if await _reject_ws_bad_origin(websocket):
        return

    limiter = get_ws_limiter()
    client_ip = get_client_ip(websocket)

    allowed, reason = await limiter.check_and_register(websocket, client_ip)
    if not allowed:
        return

    cid = await _manager.connect(websocket)

    await _manager.send(
        cid,
        {
            "type": "connected",
            "connection_id": cid,
            "auth_required": WS_AUTH_REQUIRED,
            "timestamp": datetime.now(UTC).isoformat(),
        },
    )

    if WS_AUTH_REQUIRED:
        try:
            raw = await asyncio.wait_for(websocket.receive_text(), timeout=AUTH_TIMEOUT_SECONDS)
            msg = json.loads(raw)
            if msg.get("type") != "auth":
                await _manager.send(
                    cid,
                    {
                        "type": "error",
                        "code": "AUTH_REQUIRED",
                        "message": "First message must be {type: auth, token: ...}",
                    },
                )
                await _safe_ws_close(websocket, code=4001)
                _manager.disconnect(cid)
                return

            payload = _validate_ws_token(msg.get("token", ""))
            if payload is None:
                await _manager.send(
                    cid,
                    {
                        "type": "error",
                        "code": "AUTH_FAILED",
                        "message": "Invalid or expired token",
                    },
                )
                await _safe_ws_close(websocket, code=4001)
                _manager.disconnect(cid)
                return

            # Register the authenticated user and notify the client.
            user_id = str(payload.get("sub", payload.get("user_id", "unknown")))
            _manager.authenticate(cid, user_id)
            await _manager.send(
                cid,
                {
                    "type": "auth_ok",
                    "user_id": user_id,
                    "role": payload.get("role", "trader"),
                },
            )
        except TimeoutError:
            await _manager.send(
                cid,
                {
                    "type": "error",
                    "code": "AUTH_TIMEOUT",
                    "message": f"Auth required within {AUTH_TIMEOUT_SECONDS}s",
                },
            )
            await _safe_ws_close(websocket, code=4001)
            _manager.disconnect(cid)
            return
        except Exception:
            _manager.disconnect(cid)
            return
    else:
        # Auth not required — mark connection as authenticated with a dev user_id
        # so broadcast() delivers messages to this connection on all channels.
        _manager.authenticate(cid, "dev_anonymous")

    try:
        await _ws_message_loop(cid, websocket)
    finally:
        from rate_limiting.websocket_limiter import get_ws_limiter, get_client_ip

        await get_ws_limiter().release(get_client_ip(websocket))


async def _ws_auth_gate(cid: str, websocket: Any) -> bool:
    """Perform the initial auth handshake. Returns True if authenticated."""
    try:
        raw = await asyncio.wait_for(websocket.receive_text(), timeout=AUTH_TIMEOUT_SECONDS)
        msg = json.loads(raw)
        if msg.get("type") != "auth":
            await _manager.send(
                cid,
                {
                    "type": "error",
                    "code": "AUTH_REQUIRED",
                    "message": "First message must be {type: auth, token: ...}",
                },
            )
            await _safe_ws_close(websocket, code=4001)
            _manager.disconnect(cid)
            return False
        payload = _validate_ws_token(msg.get("token", ""))
        if payload is None:
            await _manager.send(cid, {"type": "error", "code": "AUTH_FAILED", "message": "Invalid or expired token"})
            await _safe_ws_close(websocket, code=4001)
            _manager.disconnect(cid)
            return False
        user_id = str(payload.get("sub", payload.get("user_id", "unknown")))
        _manager.authenticate(cid, user_id)
        await _manager.send(cid, {"type": "auth_ok", "user_id": user_id, "role": payload.get("role", "trader")})
        return True
    except TimeoutError:
        await _manager.send(
            cid,
            {
                "type": "error",
                "code": "AUTH_TIMEOUT",
                "message": f"Auth required within {AUTH_TIMEOUT_SECONDS}s",
            },
        )
        await _safe_ws_close(websocket, code=4001)
        _manager.disconnect(cid)
        return False
    except (WebSocketDisconnect, Exception) as exc:
        logger.debug("WS auth phase error [%s]: %s", cid, exc)
        _manager.disconnect(cid)
        return False


async def _ws_handle_message(cid: str, msg: dict) -> None:
    """Dispatch a single parsed WebSocket message."""
    msg_type = msg.get("type", "")
    if msg_type == "subscribe":
        channels = msg.get("channels", [])
        refused = _manager.subscribe(cid, channels)
        granted = [c for c in channels if c not in refused]
        # `channels` is what was asked for; `granted` is what happened. Echoing
        # the request as if it were the outcome is how a client ends up waiting
        # on a channel it was never joined to — on the operator queue, an empty
        # screen while customers wait.
        reply: dict = {"type": "subscribed", "channels": granted}
        if refused:
            reply["refused"] = refused
            reply["reason"] = "insufficient role for a privileged channel"
        await _manager.send(cid, reply)
    elif msg_type == "unsubscribe":
        channels = msg.get("channels", [])
        _manager.unsubscribe(cid, channels)
        await _manager.send(cid, {"type": "unsubscribed", "channels": channels})
    elif msg_type == "ping":
        _manager.record_pong(cid)
        await _manager.send(cid, {"type": "pong"})
    elif msg_type == "auth":
        # FIX: block re-authentication after the connection is already authenticated.
        # Allowing re-auth mid-session lets a connected user escalate to a different
        # user_id by sending a second auth message with a different token.
        if _manager.is_authenticated(cid):
            await _manager.send(
                cid,
                {
                    "type": "error",
                    "code": "ALREADY_AUTHENTICATED",
                    "message": "Connection is already authenticated; re-auth is not permitted",
                },
            )
        else:
            payload = _validate_ws_token(msg.get("token", ""))
            if payload:
                user_id = str(payload.get("sub", "unknown"))
                # The role travels with the connection so `subscribe` can
                # refuse a privileged channel. A token with no role claim gets
                # None, and None is refused — an absent value is not a
                # permissive one.
                claimed_role = payload.get("role")
                role = str(claimed_role) if claimed_role else None
                _manager.authenticate(cid, user_id, role=role)
                await _manager.send(cid, {"type": "auth_ok", "user_id": user_id, "role": role})
            else:
                await _manager.send(
                    cid,
                    {"type": "error", "code": "AUTH_FAILED", "message": "Invalid or expired token"},
                )
    else:
        await _manager.send(
            cid,
            {
                "type": "error",
                "code": "UNKNOWN_MESSAGE_TYPE",
                "message": f"Unknown message type: {msg_type}",
            },
        )


async def _ws_message_loop(cid: str, websocket: Any) -> None:
    """Run the main receive loop for a WebSocket connection."""
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                await _manager.send(
                    cid,
                    {
                        "type": "error",
                        "code": "INVALID_JSON",
                        "message": "Message must be valid JSON",
                    },
                )
                continue
            await _ws_handle_message(cid, msg)
    except WebSocketDisconnect:
        _manager.disconnect(cid)
    except Exception as exc:
        logger.error("WS live error [%s]: %s", cid, exc)
        _manager.disconnect(cid)


# ─── REST helpers ─────────────────────────────────────────────────────────────


def _stats_caller():
    """T0-02 (owner decision 2026-11-27): connection stats require a token."""
    from api.auth import get_current_user

    return get_current_user


def _get_current_user_dep():
    """The access-token dependency for HTTP routes in this module.

    Imported lazily, as :func:`_stats_caller` does. The name keeps Gate A's
    source scan able to see that the ticket route is authenticated.
    """
    from api.auth import get_current_user

    return get_current_user


@router.get("/ws/live/stats", dependencies=[Depends(_stats_caller())])
async def ws_live_stats() -> dict:
    """Current WebSocket connection stats."""
    return {
        "connections": _manager.connection_count,
        "symbols": list(_SYMBOLS.keys()),
        "timestamp": datetime.now(UTC).isoformat(),
    }


# ─── Push helpers (called from trading/signal routers) ───────────────────────


async def push_position_update(position: dict, user_id: str | None = None) -> None:
    """Push a position update to its owner.

    ``positions`` is a private channel. The ``else`` branch here used to
    ``broadcast`` whenever the caller omitted ``user_id``, which sent one user's
    symbol, size, entry and P&L to every subscriber — the default argument was
    ``None``, so a caller that simply did not pass an owner got the leaking path
    silently. A position with no identifiable owner is now dropped and logged,
    because there is no safe audience for it.
    """
    if not user_id:
        logger.warning(
            "position_update dropped: no owning user_id. A private position "
            "update has no safe audience; pass the owner. position=%s",
            position.get("id") or position.get("symbol") or "<unknown>",
        )
        return
    await _manager.send_to_user(user_id, "positions", {"type": "position_update", "data": position})


async def push_position_close(position_id: str, user_id: str | None = None) -> None:
    """Push a position close to its owner. See ``push_position_update``."""
    if not user_id:
        logger.warning("position_close dropped: no owning user_id. position_id=%s", position_id)
        return
    await _manager.send_to_user(user_id, "positions", {"type": "position_close", "data": {"id": position_id}})


async def push_signal(signal: dict) -> None:
    """Signals are broadcast to all subscribers (not user-specific)."""
    await _manager.broadcast("signals", {"type": "signal", "data": signal})
    # Also forward to /ws/social-feed subscribers
    try:
        from api.social_feed import _social_feed_broadcast as _sf_broadcast

        await _sf_broadcast(signal)
    except Exception:  # nosec B110  # noqa: S110
        pass


async def push_account_update(account: dict, user_id: str | None = None) -> None:
    """Account updates are per-user — equity/balance is private."""
    msg = {"type": "account_update", "data": account}
    if user_id:
        await _manager.send_to_user(user_id, "account", msg)
    else:
        await _manager.broadcast("account", msg)


async def push_alert(alert: dict, user_id: str) -> None:
    """Price alerts are always per-user."""
    await _manager.send_to_user(
        user_id,
        "alerts",
        {
            "type": "alert_triggered",
            "data": alert,
        },
    )


# ─── /ws/nuclear ─────────────────────────────────────────────────────────────
# Nuclear dashboard WebSocket endpoint.
# Frontend useNuclearWS hook connects here and expects:
#   nuclear_chart_update  — periodic NuclearState snapshot
#   nuclear_alert         — severity >= 7 event
#   nuclear_resume        — trading resumed after halt
#   heartbeat             — 30s keepalive

_NUCLEAR_HEARTBEAT_INTERVAL = 30  # seconds
_NUCLEAR_POLL_INTERVAL = 2  # seconds between state snapshots


def _get_nuclear_state() -> dict | None:
    """The nuclear supervisor + risk orchestrator snapshot the dashboard reads.

    Hoisted out of `ws_nuclear` (§E45). Nested inside that endpoint it was
    unreachable from a test — the only way in was through a post-auth loop
    that cannot be driven in-process — so the kill-switch state feed, which is
    what tells an operator trading is paused, had never been exercised.
    """
    try:
        from brain.nuclear_supervisor import get_nuclear_supervisor as _get_sup
        from risk.orchestrator import risk_orchestrator as _orch_singleton

        sup = _get_sup()
        sup_status = sup.get_status() if sup else {}
        orch_status = _orch_singleton.get_status() if _orch_singleton else {}
        return {
            "severity": sup_status.get("nuclear_level", 0),
            "action": sup_status.get("action", "normal"),
            "nuclear_level": sup_status.get("nuclear_level", 0),
            "trading_paused": sup_status.get("trading_paused", False),
            "rl_action": sup_status.get("rl_action", 0),
            "rl_action_label": sup_status.get("rl_action_label", "NORMAL"),
            "rl_agent_loaded": sup_status.get("rl_agent_loaded", False),
            "confidence": sup_status.get("confidence", 0.0),
            "raw_score": sup_status.get("raw_score", 0.0),
            "matched_terms": sup_status.get("matched_terms", []),
            "category_scores": sup_status.get("category_scores", {}),
            "vol_factor": sup_status.get("vol_factor", 1.0),
            "sentiment_factor": sup_status.get("sentiment_factor", 0.0),
            "explanation": sup_status.get("explanation", ""),
            "alert_active": sup_status.get("alert_active", False),
            "historical_analog": sup_status.get("historical_analog"),
            "cooldown_remaining": sup_status.get("cooldown_remaining", 0),
            "event_count": sup_status.get("event_count", 0),
            "hedge_active": orch_status.get("hedge_active", False),
            "max_risk_fraction": orch_status.get("max_risk_fraction", 1.0),
        }
    except Exception as exc:
        logger.debug("ws_nuclear: state fetch failed: %s", exc)
        return None


async def _nuclear_stream_once(websocket: Any, last_heartbeat: float, last_severity: int) -> tuple[float, int] | None:
    """One pass of the nuclear dashboard feed.

    Returns the next `(last_heartbeat, last_severity)`, or **None when the
    socket should close** — the same sentinel contract as `_pubsub_pump_once`,
    for the same reason: `break` cannot cross a function boundary.

    `last_severity` is the state that makes this feed correct rather than
    merely noisy. It is what fires the alert on the *crossing* into severity 7
    and the resume on the way back down, instead of on every two-second tick.
    Extracted (§E45) because it lived in a `while True:` that never returns, so
    the code telling an operator that trading has halted had never run in a
    test.
    """

    async def _send(data: dict) -> bool:
        try:
            await websocket.send_text(json.dumps(data))
            return True
        except Exception:
            return False

    now = asyncio.get_running_loop().time()

    # Heartbeat
    if now - last_heartbeat >= _NUCLEAR_HEARTBEAT_INTERVAL:
        if not await _send({"type": "heartbeat", "ts": datetime.now(UTC).isoformat()}):
            return None
        last_heartbeat = now

    # State snapshot
    state = _get_nuclear_state()
    if state is not None:
        if not await _send({"type": "nuclear_chart_update", "data": state}):
            return None

        # Alert if severity crossed threshold
        severity = state.get("severity", 0)
        if (
            severity >= 7
            and last_severity < 7
            and not await _send(
                {
                    "type": "nuclear_alert",
                    "data": {
                        "severity": severity,
                        "action": state.get("action"),
                        "explanation": state.get("explanation", ""),
                        "ts": datetime.now(UTC).isoformat(),
                    },
                }
            )
        ):
            return None

        # Resume notification
        if (
            last_severity >= 7
            and severity < 7
            and not await _send({"type": "nuclear_resume", "data": {"ts": datetime.now(UTC).isoformat()}})
        ):
            return None

        last_severity = severity

    # Drain any inbound messages (subscribe/ping) without blocking
    try:
        raw = await asyncio.wait_for(websocket.receive_text(), timeout=_NUCLEAR_POLL_INTERVAL)
        inbound = json.loads(raw)
        if inbound.get("type") == "ping":
            await _send({"type": "pong"})
    except TimeoutError:  # nosec B110 — poll timeout is expected; loop continues
        pass
    except (WebSocketDisconnect, json.JSONDecodeError):  # nosec B110 — client disconnect ends loop
        return None

    return last_heartbeat, last_severity


@router.websocket("/ws/nuclear")
async def ws_nuclear(websocket: WebSocket) -> None:
    """
    Nuclear dashboard real-time feed.

    Auth: JWT bearer token sent as { type: 'auth', token: 'Bearer <jwt>' }
    immediately after connect, matching the same handshake as /ws/live.

    Outbound message types:
      connected            — initial handshake
      auth_ok              — auth accepted
      nuclear_chart_update — NuclearState snapshot every 2s
      nuclear_alert        — severity >= 7 event
      nuclear_resume       — trading resumed
      heartbeat            — 30s keepalive
      error                — auth failure or server error
    """
    if await _reject_ws_bad_origin(websocket):
        return
    await websocket.accept()
    await websocket.send_text(json.dumps({"type": "connected", "auth_required": True}))

    # ── Auth gate ─────────────────────────────────────────────────────────────
    try:
        raw = await asyncio.wait_for(websocket.receive_text(), timeout=10.0)
        msg = json.loads(raw)
    except (TimeoutError, json.JSONDecodeError):
        await _safe_ws_close(websocket, code=4001, reason="auth_timeout")
        return
    except WebSocketDisconnect:
        return

    if msg.get("type") != "auth":
        await websocket.send_text(json.dumps({"type": "error", "code": "AUTH_REQUIRED"}))
        await _safe_ws_close(websocket, code=4001)
        return

    payload = _validate_ws_token(msg.get("token", ""))
    if not payload:
        await websocket.send_text(
            json.dumps({"type": "error", "code": "AUTH_FAILED", "message": "Invalid or expired token"})
        )
        await _safe_ws_close(websocket, code=4001)
        return

    user_id = str(payload.get("sub", "unknown"))
    await websocket.send_text(json.dumps({"type": "auth_ok", "user_id": user_id}))

    # ── Nuclear availability check ────────────────────────────────────────────
    # If the charting engine failed to load at startup, tell the client
    # immediately instead of silently streaming null state every 2 seconds.
    try:
        from app import app as _app

        _nuclear_ok = getattr(_app.state, "nuclear_available", True)
    except Exception:
        _nuclear_ok = True  # assume available if we can't check

    if not _nuclear_ok:
        await websocket.send_text(
            json.dumps(
                {
                    "type": "nuclear_unavailable",
                    "message": "Nuclear engine did not load at startup — check server logs.",
                }
            )
        )
        await _safe_ws_close(websocket, code=1001)
        return

    # ── Stream loop ───────────────────────────────────────────────────────────
    last_heartbeat = asyncio.get_running_loop().time()
    last_severity = -1

    try:
        while True:
            nxt = await _nuclear_stream_once(websocket, last_heartbeat, last_severity)
            if nxt is None:
                break
            last_heartbeat, last_severity = nxt

    except WebSocketDisconnect:  # nosec B110 — normal client disconnect; no action needed
        pass
    except Exception as exc:
        logger.error("ws_nuclear error for user %s: %s", user_id, exc)
    finally:
        logger.debug("ws_nuclear: disconnected user=%s", user_id)


async def broadcast_system_event(event: dict) -> None:
    """Broadcast a system-level event to all connected WebSocket clients.

    Used by superadmin endpoints (e.g. nuclear halt, maintenance mode).

    Args:
        event: dict payload to broadcast — should include a ``type`` key.
    """
    await _manager.broadcast("system", event)


# ─── /ws/notifications ────────────────────────────────────────────────────────


async def _pubsub_pump_once(websocket: Any, pubsub: Any, last_heartbeat: float, *, message_type: str) -> float | None:
    """One pass of a Redis pub/sub pump: heartbeat if due, then poll Redis.

    Returns the new heartbeat stamp, or **None when the socket should close**.
    The loop this came from used `break`, which cannot cross a function
    boundary; a sentinel return is the equivalent the shell acts on.

    Extracted (§E45) because the loop it lived in never returns and cannot be
    driven in-process — so the code that decides whether a customer's
    notification is delivered had never run inside a test.

    `/ws/notifications` and `/ws/audit-events` carried byte-identical copies of
    this loop differing only in the message type, so `message_type` is required
    rather than defaulted: a caller that forgets it does not silently label an
    audit record as a notification.
    """
    now = asyncio.get_running_loop().time()
    if now - last_heartbeat >= HEARTBEAT_INTERVAL_SECONDS:
        try:
            await websocket.send_text(json.dumps({"type": "heartbeat"}))
        except Exception:
            return None
        last_heartbeat = now

    try:
        message = await asyncio.wait_for(pubsub.get_message(ignore_subscribe_messages=True), timeout=2.0)
        if message and message.get("type") == "message":
            try:
                data = json.loads(message["data"])
                await websocket.send_text(json.dumps({"type": message_type, "data": data}))
            except Exception:  # nosec B110  # noqa: S110
                pass
    except TimeoutError:  # nosec B110
        pass
    except WebSocketDisconnect:
        return None
    return last_heartbeat


async def _heartbeat_only_once(websocket: Any, last_heartbeat: float) -> float | None:
    """The Redis-less fallback pass: keepalive plus a drain of client input.

    Same sentinel contract as `_pubsub_pump_once` — None means close.
    """
    now = asyncio.get_running_loop().time()
    if now - last_heartbeat >= HEARTBEAT_INTERVAL_SECONDS:
        try:
            await websocket.send_text(json.dumps({"type": "heartbeat"}))
        except Exception:
            return None
        last_heartbeat = now
    try:
        await asyncio.wait_for(websocket.receive_text(), timeout=5.0)
    except TimeoutError:  # nosec B110
        pass
    except WebSocketDisconnect:
        return None
    return last_heartbeat


@router.websocket("/ws/notifications")
async def ws_notifications(websocket: WebSocket) -> None:
    """
    Real-time notification push channel.

    Auth: JWT token offered as the `hopefx.auth.bearer` subprotocol (preferred —
    it travels in a header, so it stays out of access logs and Referer), as a
    deprecated ?token=<jwt> query param, or as an
    { type: 'auth', token: 'Bearer <jwt>' } message after connect.

    Outbound message types:
      connected      — initial handshake
      auth_ok        — auth accepted
      notification   — new notification payload
      heartbeat      — 30s keepalive
      error          — auth failure
    """
    if await _reject_ws_bad_origin(websocket):
        return
    await websocket.accept(subprotocol=ws_accept_subprotocol(websocket))
    await websocket.send_text(json.dumps({"type": "connected", "auth_required": True}))

    # Preferred: the hopefx.auth.bearer subprotocol (a header). The query
    # string is still accepted for existing clients, and logged.
    token_param = ws_auth_token(websocket) or ""
    payload = _validate_ws_token(token_param) if token_param else None

    if not payload:
        # Fall back to auth message handshake
        try:
            raw = await asyncio.wait_for(websocket.receive_text(), timeout=AUTH_TIMEOUT_SECONDS)
            msg = json.loads(raw)
        except (TimeoutError, json.JSONDecodeError):
            await _safe_ws_close(websocket, code=4001, reason="auth_timeout")
            return
        except WebSocketDisconnect:
            return

        if msg.get("type") != "auth":
            await websocket.send_text(json.dumps({"type": "error", "code": "AUTH_REQUIRED"}))
            await _safe_ws_close(websocket, code=4001)
            return

        payload = _validate_ws_token(msg.get("token", ""))
        if not payload:
            await websocket.send_text(
                json.dumps({"type": "error", "code": "AUTH_FAILED", "message": "Invalid or expired token"})
            )
            await _safe_ws_close(websocket, code=4001)
            return

    user_id = str(payload.get("sub", "unknown"))
    await websocket.send_text(json.dumps({"type": "auth_ok", "user_id": user_id}))

    # Subscribe to Redis pub/sub channel for this user's notifications
    _NOTIF_CHANNEL = f"hopefx:notif:push:{user_id}"
    last_heartbeat = asyncio.get_running_loop().time()

    try:
        # Use the shared factory so production TLS enforcement (_enforce_tls /
        # IS_FORCE_TLS) applies — a direct aioredis.from_url(REDIS_URL) bypassed
        # it and could carry notifications/PII over plaintext redis://.
        from cache.redis_client import get_redis

        r = await get_redis(decode_responses=True)
        if r is None:
            await websocket.close(code=1011)
            return
        pubsub = r.pubsub()
        await pubsub.subscribe(_NOTIF_CHANNEL)

        try:
            while True:
                nxt = await _pubsub_pump_once(websocket, pubsub, last_heartbeat, message_type="notification")
                if nxt is None:
                    break
                last_heartbeat = nxt

        finally:
            await pubsub.unsubscribe(_NOTIF_CHANNEL)
            await r.aclose()

    except Exception:
        # Redis unavailable — fall back to heartbeat-only loop
        try:
            while True:
                nxt = await _heartbeat_only_once(websocket, last_heartbeat)
                if nxt is None:
                    break
                last_heartbeat = nxt
        except WebSocketDisconnect:  # nosec B110
            pass
    finally:
        logger.debug("ws_notifications: disconnected user=%s", user_id)


# ─── /ws/audit-events ─────────────────────────────────────────────────────────


@router.websocket("/ws/audit-events")
async def ws_audit_events(websocket: WebSocket) -> None:
    """
    Real-time audit event stream (admin/superadmin only).

    Auth: JWT token offered as the `hopefx.auth.bearer` subprotocol (preferred —
    it travels in a header, so it stays out of access logs and Referer), as a
    deprecated ?token=<jwt> query param, or as an
    { type: 'auth', token: 'Bearer <jwt>' } message after connect.

    Outbound message types:
      connected    — initial handshake
      auth_ok      — auth accepted
      audit_event  — new audit log entry
      heartbeat    — 30s keepalive
      error        — auth failure or insufficient role
    """
    if await _reject_ws_bad_origin(websocket):
        return
    await websocket.accept(subprotocol=ws_accept_subprotocol(websocket))
    try:
        await websocket.send_text(json.dumps({"type": "connected", "auth_required": True}))
    except (WebSocketDisconnect, RuntimeError):
        # Client hung up during the handshake — nothing to clean up, just return
        # rather than letting the ASGI layer surface a WebSocketDisconnect traceback.
        return

    # Preferred: the hopefx.auth.bearer subprotocol (a header). The query
    # string is still accepted for existing clients, and logged.
    token_param = ws_auth_token(websocket) or ""
    payload = _validate_ws_token(token_param) if token_param else None

    if not payload:
        try:
            raw = await asyncio.wait_for(websocket.receive_text(), timeout=AUTH_TIMEOUT_SECONDS)
            msg = json.loads(raw)
        except (TimeoutError, json.JSONDecodeError):
            await _safe_ws_close(websocket, code=4001, reason="auth_timeout")
            return
        except WebSocketDisconnect:
            return

        if msg.get("type") != "auth":
            await websocket.send_text(json.dumps({"type": "error", "code": "AUTH_REQUIRED"}))
            await _safe_ws_close(websocket, code=4001)
            return

        payload = _validate_ws_token(msg.get("token", ""))
        if not payload:
            await websocket.send_text(
                json.dumps({"type": "error", "code": "AUTH_FAILED", "message": "Invalid or expired token"})
            )
            await _safe_ws_close(websocket, code=4001)
            return

    user_id = str(payload.get("sub", "unknown"))
    role = str(payload.get("role", ""))

    # Restrict to admin and superadmin roles
    if role not in ("admin", "superadmin"):
        await websocket.send_text(json.dumps({"type": "error", "code": "FORBIDDEN", "message": "Admin role required"}))
        await _safe_ws_close(websocket, code=4003)
        return

    await websocket.send_text(json.dumps({"type": "auth_ok", "user_id": user_id, "role": role}))

    _AUDIT_CHANNEL = "hopefx:audit:events"
    last_heartbeat = asyncio.get_running_loop().time()

    try:
        # Shared factory → production TLS enforcement applies (see ws_notifications).
        from cache.redis_client import get_redis

        r = await get_redis(decode_responses=True)
        if r is None:
            await websocket.close(code=1011)
            return
        pubsub = r.pubsub()
        await pubsub.subscribe(_AUDIT_CHANNEL)

        try:
            while True:
                nxt = await _pubsub_pump_once(websocket, pubsub, last_heartbeat, message_type="audit_event")
                if nxt is None:
                    break
                last_heartbeat = nxt

        finally:
            await pubsub.unsubscribe(_AUDIT_CHANNEL)
            await r.aclose()

    except Exception:
        # Redis unavailable — heartbeat-only loop
        try:
            while True:
                nxt = await _heartbeat_only_once(websocket, last_heartbeat)
                if nxt is None:
                    break
                last_heartbeat = nxt
        except WebSocketDisconnect:  # nosec B110
            pass
    finally:
        logger.debug("ws_audit_events: disconnected user=%s", user_id)


@router.post("/api/ws/ticket", summary="Issue a single-use 30-second WebSocket auth ticket (Directive 76)")
async def create_ws_ticket(user: Any = Depends(_get_current_user_dep())) -> dict[str, Any]:
    """Issue a single-use 30s WebSocket ticket so clients never pass a JWT in `?token=`."""
    return issue_ws_ticket(str(user.sub), role=str(getattr(user, "role", "trader")))
