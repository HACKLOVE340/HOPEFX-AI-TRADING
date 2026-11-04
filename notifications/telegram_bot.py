# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Telegram Bot Controller

Lets traders manage HOPEFX via Telegram messages.

Commands:
    /start          — welcome + help
    /status         — account balance, open positions, P&L
    /positions      — list all open positions
    /balance        — account balance only
    /signals        — latest strategy brain signals
    /health         — API health check
    /pause          — pause auto-trading
    /resume         — resume auto-trading
    /stop           — emergency stop (close all + pause)
    /help           — command list

Setup:
    1. Create a bot via @BotFather → get TELEGRAM_BOT_TOKEN
    2. Get your chat ID via @userinfobot → set TELEGRAM_CHAT_ID
    3. Set env vars and the bot starts automatically on app startup.

Environment variables:
    TELEGRAM_BOT_TOKEN   — bot token from BotFather
    TELEGRAM_CHAT_ID     — your personal or group chat ID (comma-separated for multiple)
    TELEGRAM_ALLOWED_IDS — same as TELEGRAM_CHAT_ID (alias)
"""

import asyncio
import logging
import os
from collections.abc import Callable
from datetime import datetime, timezone

from ai.chat import policy as chat_policy

_ASKED = (
    "Asked, and nothing has run.\n\n"
    "/{name} changes state, so it needs an approval record — a chat message is not one. "
    "{queued_line} Approve it in the app under AI Core → review tasks."
)

UTC = timezone.utc
from typing import Any

logger = logging.getLogger(__name__)

_COMMANDS = """
/status    — balance, positions, daily P&L
/positions — open positions
/balance   — account balance
/signals   — latest strategy signals
/health    — system health
/pause     — pause auto-trading
/resume    — resume auto-trading
/stop      — emergency stop (close all)
/help      — this list
""".strip()


class TelegramBot:
    """
    Async Telegram bot that bridges chat commands to app_state.

    Pass ``app_state`` after construction so the bot can read
    live data (broker, risk_manager, strategy_brain, etc.).
    """

    def __init__(
        self,
        token: str | None = None,
        allowed_chat_ids: list[int] | None = None,
        app_state: Any | None = None,
        operator: str = "",
    ):
        self.token = token or os.getenv("TELEGRAM_BOT_TOKEN", "")
        raw_ids = os.getenv("TELEGRAM_CHAT_ID", os.getenv("TELEGRAM_ALLOWED_IDS", ""))
        if allowed_chat_ids:
            self.allowed_ids: list[int] = allowed_chat_ids
        else:
            self.allowed_ids = [int(x.strip()) for x in raw_ids.split(",") if x.strip().lstrip("-").isdigit()]
        # Which operator the allowed chats act for. A chat id on the allowlist
        # with no operator would have nowhere to attribute a write, so a write
        # from it is refused (`_identity`), not attributed to "the system".
        self.operator = operator or os.getenv("TELEGRAM_OPERATOR", "")
        self.app_state = app_state
        self._app = None  # telegram.ext.Application
        self._paused = False
        self._running = False

    # ── Public API ───────────────────────────────────────────────────────────

    def is_configured(self) -> bool:
        return bool(self.token)

    async def start(self):
        """Start the bot (non-blocking — runs as background task).

        Refuses to start with an empty allowlist. The previous behaviour was to
        start and authorise everybody: `if self.allowed_ids and ...` skips the
        check entirely when the list is empty, and the list is empty by default,
        so an unconfigured bot answered any chat that found it. A bot with no
        allowlist is not a bot with no restrictions — it is a bot with no owner,
        and it does not start.
        """
        if not self.is_configured():
            logger.warning("Telegram bot not started: TELEGRAM_BOT_TOKEN not set")
            return
        if not self.allowed_ids:
            logger.error(
                "Telegram bot not started: no allowlist configured. Set TELEGRAM_CHAT_ID "
                "(or TELEGRAM_ALLOWED_IDS) to the owner's chat id — an empty allowlist "
                "would authorise every chat that can reach the bot."
            )
            return
        try:
            from telegram.ext import Application

            self._app = Application.builder().token(self.token).build()
            self._register_handlers()
            await self._app.initialize()
            await self._app.start()
            await self._app.updater.start_polling(drop_pending_updates=True)
            self._running = True
            logger.info("Telegram bot started (allowed_ids=%s)", self.allowed_ids)
        except Exception as exc:
            logger.error("Telegram bot failed to start: %s", exc)

    async def stop(self):
        if self._app and self._running:
            try:
                await self._app.updater.stop()
                await self._app.stop()
                await self._app.shutdown()
            except Exception as exc:
                logger.warning("Telegram bot stop error: %s", exc)
            self._running = False

    async def send_message(self, text: str, chat_id: int | None = None):
        """Send a message to all allowed chats (or a specific one)."""
        if not self._app:
            return
        targets = [chat_id] if chat_id else self.allowed_ids
        for cid in targets:
            try:
                await self._app.bot.send_message(chat_id=cid, text=text, parse_mode="Markdown")
            except Exception as exc:
                logger.warning("Telegram send to %s failed: %s", cid, exc)

    async def notify_signal(self, symbol: str, direction: str, confidence: float, price: float):
        """Broadcast a trading signal to all allowed chats."""
        emoji = "🟢" if direction.upper() == "BUY" else "🔴"
        msg = (
            f"{emoji} *Signal* — {symbol}\n"
            f"Direction: `{direction.upper()}`\n"
            f"Confidence: `{confidence:.0%}`\n"
            f"Price: `{price:,.5f}`\n"
            f"Time: `{datetime.now(UTC).strftime('%H:%M:%S UTC')}`"
        )
        await self.send_message(msg)

    async def notify_trade(self, symbol: str, side: str, quantity: float, price: float, order_id: str = ""):
        """Broadcast a trade execution."""
        emoji = "✅" if side.upper() == "BUY" else "🔻"
        msg = (
            f"{emoji} *Trade Executed* — {symbol}\n"
            f"Side: `{side.upper()}`\n"
            f"Qty: `{quantity}`\n"
            f"Price: `{price:,.5f}`\n"
            f"ID: `{order_id}`"
        )
        await self.send_message(msg)

    async def notify_alert(self, title: str, body: str, level: str = "INFO"):
        """Send a generic alert."""
        icons = {"INFO": "ℹ️", "WARNING": "⚠️", "ERROR": "🚨", "CRITICAL": "🆘"}
        icon = icons.get(level.upper(), "ℹ️")
        await self.send_message(f"{icon} *{title}*\n{body}")

    # ── Command handlers ─────────────────────────────────────────────────────

    def _register_handlers(self):
        from telegram.ext import CommandHandler

        cmds = {
            "start": self._cmd_start,
            "help": self._cmd_help,
            "status": self._cmd_status,
            "positions": self._cmd_positions,
            "balance": self._cmd_balance,
            "signals": self._cmd_signals,
            "health": self._cmd_health,
            "pause": self._cmd_pause,
            "resume": self._cmd_resume,
            "stop": self._cmd_stop,
        }
        for name, handler in cmds.items():
            self._app.add_handler(CommandHandler(name, self._guard(handler)))

    def _identity(self, update) -> chat_policy.ChatIdentity | None:
        """The owner behind this update, or None. Never falls through.

        Uses the shared rule in `ai/chat/policy.py` so Slack and Discord, when
        they are added, cannot answer a different question than this one does.
        """
        owners = {f"telegram:{cid}": self.operator for cid in self.allowed_ids if self.operator}
        try:
            return chat_policy.authorise(
                platform="telegram",
                sender_id=str(update.effective_chat.id),
                owners=owners,
            )
        except chat_policy.ChatDenied:
            return None

    def _guard(self, fn: Callable) -> Callable:
        """Wrap a handler with the allowlist and the command's approval tier.

        Two refusals happen here, before the handler runs:

        *   a sender that is not the owner gets one line and no data;
        *   a command whose tier says "ask" files a review task and runs nothing.

        The handler is only reached for `view` commands and for `pause`, which
        only ever reduces exposure (see `ai/chat/policy.py`).
        """

        async def wrapper(update, context):
            identity = self._identity(update)
            if identity is None:
                logger.warning(
                    "telegram: refused a command from chat %s (not on the allowlist)",
                    getattr(update.effective_chat, "id", "?"),
                )
                await update.message.reply_text("⛔ Unauthorized.")
                return

            name = (getattr(update.message, "text", "") or "").split(" ", 1)[0].lstrip("/").split("@", 1)[0]
            command = chat_policy.classify(name)
            decision = chat_policy.gate(command) if command else "refuse"
            if decision == "ask":
                queued = self._file_approval_request(identity, command)
                queued_line = (
                    "It is in your review queue." if queued
                    else "It could not be stored durably, so treat this as not filed."
                )
                await update.message.reply_text(
                    _ASKED.format(name=command.name, queued_line=queued_line)
                )
                return
            if decision == "refuse":
                await update.message.reply_text(
                    "That command is not one this bot may run. Nothing has happened."
                )
                return
            await fn(update, context)

        return wrapper

    def _file_approval_request(self, identity: chat_policy.ChatIdentity, command: chat_policy.Command) -> bool:
        """Put the request in the operator's review queue. Never runs the command.

        Returns whether the row was stored durably — the reply says which, so a
        person is not told to look for an approval that was not written.
        """
        try:
            from ai.core import review_store

            result = review_store.create_task(
                identity.operator,
                title=f"Chat request: {command.name}",
                rationale=(
                    f"{identity.platform} command /{command.name} from {identity.sender_id}: "
                    f"{command.summary}. Asked from a chat message, which is not an approval."
                ),
                source=f"chat:{identity.platform}",
                evidence_digest=None,
            )
            return bool(result.get("durable"))
        except Exception:
            logger.exception("telegram: could not file the approval request for /%s", command.name)
            return False

    async def _cmd_start(self, update, context):
        await update.message.reply_text(f"👋 *HOPEFX AI Trading Bot*\n\n{_COMMANDS}", parse_mode="Markdown")

    async def _cmd_help(self, update, context):
        await update.message.reply_text(f"*Commands:*\n{_COMMANDS}", parse_mode="Markdown")

    async def _cmd_status(self, update, context):
        lines = ["*📊 Status*"]
        broker = getattr(self.app_state, "broker", None)
        if broker:
            try:
                info = (
                    await broker.get_account_info()
                    if asyncio.iscoroutinefunction(broker.get_account_info)
                    else broker.get_account_info()
                )
                lines.append(f"Balance: `${info.balance:,.2f}`")
                lines.append(f"Equity: `${info.equity:,.2f}`")
                lines.append(f"Positions: `{info.positions_count}`")
            except Exception as exc:
                lines.append(f"Broker error: {exc}")
        else:
            lines.append("No broker connected")
        lines.append(f"Auto-trade: `{'PAUSED' if self._paused else 'ACTIVE'}`")
        await update.message.reply_text("\n".join(lines), parse_mode="Markdown")

    async def _cmd_positions(self, update, context):
        broker = getattr(self.app_state, "broker", None)
        if not broker:
            await update.message.reply_text("No broker connected.")
            return
        try:
            positions = (
                await broker.get_positions()
                if asyncio.iscoroutinefunction(broker.get_positions)
                else broker.get_positions()
            )
            if not positions:
                await update.message.reply_text("No open positions.")
                return
            lines = ["*📈 Open Positions*"]
            for p in positions:
                pnl_sign = "+" if p.unrealized_pnl >= 0 else ""
                lines.append(
                    f"`{p.symbol}` {p.side} {p.quantity} @ {p.entry_price:.5f} | PnL: {pnl_sign}{p.unrealized_pnl:.2f}"
                )
            await update.message.reply_text("\n".join(lines), parse_mode="Markdown")
        except Exception as exc:
            await update.message.reply_text(f"Error: {exc}")

    async def _cmd_balance(self, update, context):
        broker = getattr(self.app_state, "broker", None)
        if not broker:
            await update.message.reply_text("No broker connected.")
            return
        try:
            info = (
                await broker.get_account_info()
                if asyncio.iscoroutinefunction(broker.get_account_info)
                else broker.get_account_info()
            )
            await update.message.reply_text(
                f"💰 *Balance*: `${info.balance:,.2f}`\n"
                f"💼 *Equity*: `${info.equity:,.2f}`\n"
                f"📉 *Margin used*: `${info.margin_used:,.2f}`",
                parse_mode="Markdown",
            )
        except Exception as exc:
            await update.message.reply_text(f"Error: {exc}")

    async def _cmd_signals(self, update, context):
        brain = getattr(self.app_state, "strategy_brain", None)
        if not brain:
            await update.message.reply_text("Strategy Brain not running.")
            return
        history = getattr(brain, "signal_history", [])
        if not history:
            await update.message.reply_text("No signals yet.")
            return
        lines = ["*🧠 Recent Signals*"]
        for sig in list(history)[-5:]:
            lines.append(f"`{sig.get('symbol', '?')}` {sig.get('direction', '?')} conf={sig.get('confidence', 0):.0%}")
        await update.message.reply_text("\n".join(lines), parse_mode="Markdown")

    async def _cmd_health(self, update, context):
        initialized = getattr(self.app_state, "initialized", False)
        db_ok = getattr(self.app_state, "db_engine", None) is not None
        brain_ok = getattr(self.app_state, "strategy_brain", None) is not None
        lines = [
            "*🏥 Health*",
            f"API: `{'✅' if initialized else '❌'}`",
            f"Database: `{'✅' if db_ok else '❌'}`",
            f"Strategy Brain: `{'✅' if brain_ok else '❌'}`",
            f"Auto-trade: `{'PAUSED ⏸' if self._paused else 'ACTIVE ▶️'}`",
        ]
        await update.message.reply_text("\n".join(lines), parse_mode="Markdown")

    async def _cmd_pause(self, update, context):
        self._paused = True
        os.environ["SIGNAL_ENGINE_AUTO_TRADE"] = "false"
        await update.message.reply_text("⏸ Auto-trading *paused*.", parse_mode="Markdown")

    async def _cmd_resume(self, update, context):
        self._paused = False
        os.environ["SIGNAL_ENGINE_AUTO_TRADE"] = "true"
        await update.message.reply_text("▶️ Auto-trading *resumed*.", parse_mode="Markdown")

    async def _cmd_stop(self, update, context):
        self._paused = True
        os.environ["SIGNAL_ENGINE_AUTO_TRADE"] = "false"
        broker = getattr(self.app_state, "broker", None)
        closed = 0
        if broker:
            try:
                positions = (
                    await broker.get_positions()
                    if asyncio.iscoroutinefunction(broker.get_positions)
                    else broker.get_positions()
                )
                for pos in positions:
                    try:
                        if asyncio.iscoroutinefunction(broker.close_position):
                            await broker.close_position(pos.symbol)
                        else:
                            broker.close_position(pos.symbol)
                        closed += 1
                    except Exception as _exc:
                        logger.debug("Suppressed exception: %s", _exc)
            except Exception as _exc:
                logger.debug("Suppressed exception: %s", _exc)
        await update.message.reply_text(
            f"🛑 *Emergency stop*\nAuto-trade paused. Closed {closed} position(s).",
            parse_mode="Markdown",
        )


# Module-level singleton — wired up in app.py startup
_bot_instance: TelegramBot | None = None


def get_telegram_bot() -> TelegramBot | None:
    return _bot_instance


def init_telegram_bot(app_state: Any) -> TelegramBot | None:
    """Create and return the bot instance. Called from app.py startup."""
    global _bot_instance
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    if not token:
        return None
    _bot_instance = TelegramBot(app_state=app_state)
    return _bot_instance
