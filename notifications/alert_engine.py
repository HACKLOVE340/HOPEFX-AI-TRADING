# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Server-Side Alert Engine

Persistent, server-side alert monitoring system:
- Complex condition monitoring
- Multiple condition types (price, indicator, volume, pattern)
- Alert expiration and cooldown
- Multi-channel notifications
- Alert history and analytics

Inspired by: TradingView alerts, MT5 alerts, cTrader alerts
"""

import asyncio
import logging
import threading
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


class AlertConditionType(Enum):
    """Types of alert conditions."""

    # Price conditions
    PRICE_ABOVE = "price_above"
    PRICE_BELOW = "price_below"
    PRICE_CROSS_ABOVE = "price_cross_above"
    PRICE_CROSS_BELOW = "price_cross_below"

    # Percentage change
    PRICE_CHANGE_PCT = "price_change_pct"
    PRICE_CHANGE_ABS = "price_change_abs"

    # Range conditions
    PRICE_INSIDE_RANGE = "price_inside_range"
    PRICE_OUTSIDE_RANGE = "price_outside_range"

    # Indicator conditions
    INDICATOR_ABOVE = "indicator_above"
    INDICATOR_BELOW = "indicator_below"
    INDICATOR_CROSS_ABOVE = "indicator_cross_above"
    INDICATOR_CROSS_BELOW = "indicator_cross_below"

    # Volume conditions
    VOLUME_ABOVE = "volume_above"
    VOLUME_SPIKE = "volume_spike"

    # Technical patterns
    RSI_OVERBOUGHT = "rsi_overbought"
    RSI_OVERSOLD = "rsi_oversold"
    MACD_CROSS = "macd_cross"
    MA_CROSS = "ma_cross"

    # Order book / DOM
    SPREAD_ABOVE = "spread_above"
    IMBALANCE_THRESHOLD = "imbalance_threshold"

    # Custom
    CUSTOM = "custom"


class AlertPriority(Enum):
    """Alert priority levels."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class AlertStatus(Enum):
    """Alert status."""

    ACTIVE = "active"
    TRIGGERED = "triggered"
    PAUSED = "paused"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


@dataclass
class AlertCondition:
    """Single condition for an alert."""

    type: AlertConditionType
    threshold: float
    threshold_2: float | None = None  # For range conditions
    indicator: str | None = None  # For indicator conditions
    period: int | None = None  # Timeframe/period
    operator: str = ">"  # Comparison operator

    def to_dict(self) -> dict:
        return {
            "type": self.type.value,
            "threshold": self.threshold,
            "threshold_2": self.threshold_2,
            "indicator": self.indicator,
            "period": self.period,
            "operator": self.operator,
        }


@dataclass
class Alert:
    """
    Alert definition.
    """

    id: str
    name: str
    symbol: str
    conditions: list[AlertCondition]
    priority: AlertPriority = AlertPriority.MEDIUM
    status: AlertStatus = AlertStatus.ACTIVE

    # Notification settings
    notify_channels: list[str] = field(default_factory=lambda: ["web"])
    message_template: str | None = None

    # Timing settings
    expires_at: datetime | None = None
    cooldown_minutes: int = 5  # Min time between triggers
    max_triggers: int = 0  # 0 = unlimited

    # State
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    last_triggered_at: datetime | None = None
    trigger_count: int = 0
    last_value: float | None = None
    previous_value: float | None = None

    # User/ownership
    user_id: str | None = None
    tags: list[str] = field(default_factory=list)

    def is_active(self) -> bool:
        """Check if alert is currently active."""
        if self.status != AlertStatus.ACTIVE:
            return False

        # Check expiration
        if self.expires_at and datetime.now(UTC) > self.expires_at:
            return False

        # Check max triggers
        return not (self.max_triggers > 0 and self.trigger_count >= self.max_triggers)

    def is_in_cooldown(self) -> bool:
        """Check if alert is in cooldown period."""
        if not self.last_triggered_at:
            return False

        cooldown_end = self.last_triggered_at + timedelta(minutes=self.cooldown_minutes)
        return datetime.now(UTC) < cooldown_end

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "symbol": self.symbol,
            "conditions": [c.to_dict() for c in self.conditions],
            "priority": self.priority.value,
            "status": self.status.value,
            "notify_channels": self.notify_channels,
            "message_template": self.message_template,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "cooldown_minutes": self.cooldown_minutes,
            "max_triggers": self.max_triggers,
            "created_at": self.created_at.isoformat(),
            "last_triggered_at": self.last_triggered_at.isoformat() if self.last_triggered_at else None,
            "trigger_count": self.trigger_count,
            "is_active": self.is_active(),
            "is_in_cooldown": self.is_in_cooldown(),
            "user_id": self.user_id,
            "tags": self.tags,
        }


@dataclass
class AlertTrigger:
    """Record of an alert trigger."""

    alert_id: str
    alert_name: str
    symbol: str
    triggered_at: datetime
    trigger_value: float
    threshold: float
    condition_type: str
    message: str
    priority: str
    notify_channels: list[str]
    user_id: str | None = None  # owner of the alert that fired

    def to_dict(self) -> dict:
        return {
            "alert_id": self.alert_id,
            "alert_name": self.alert_name,
            "symbol": self.symbol,
            "triggered_at": self.triggered_at.isoformat(),
            "trigger_value": self.trigger_value,
            "threshold": self.threshold,
            "condition_type": self.condition_type,
            "message": self.message,
            "priority": self.priority,
            "notify_channels": self.notify_channels,
            "user_id": self.user_id,
        }


@dataclass
class AlertConfig:
    """Parameters for :meth:`AlertEngine.create_alert`."""

    name: str
    symbol: str
    condition_type: AlertConditionType
    threshold: float
    threshold_2: float | None = None
    indicator: str | None = None
    period: int | None = None
    priority: AlertPriority = AlertPriority.MEDIUM
    notify_channels: list[str] | None = None
    message_template: str | None = None
    expires_in_hours: int | None = None
    cooldown_minutes: int = 5
    max_triggers: int = 0
    user_id: str | None = None
    tags: list[str] | None = None


class AlertEngine:
    """
    Server-side alert engine for persistent alert monitoring.

    Features:
    - Multiple condition types
    - Alert cooldown and expiration
    - Multi-channel notifications
    - Alert history
    - Real-time checking
    - Background monitoring

    Usage:
        alert_engine = AlertEngine()

        # Create alert
        alert = alert_engine.create_alert(
            name="Gold Above 2000",
            symbol="XAUUSD",
            condition_type=AlertConditionType.PRICE_ABOVE,
            threshold=2000.00,
            notify_channels=['discord', 'email']
        )

        # Check alerts in main loop
        triggered = alert_engine.check_alerts(market_data)

        # Start background monitoring
        await alert_engine.start_monitoring()
    """

    def __init__(self, config: dict | None = None):
        """
        Initialize alert engine.

        Args:
            config: Configuration options
        """
        self.config = config or {}

        # Alert storage
        self._alerts: dict[str, Alert] = {}
        self._alerts_by_symbol: dict[str, list[str]] = {}

        # History
        self._history_size = self.config.get("history_size", 1000)
        self._trigger_history: deque[AlertTrigger] = deque(maxlen=self._history_size)

        # Notification callbacks
        self._notification_handlers: list[Callable] = []

        # Indicator cache
        self._indicator_cache: dict[str, dict[str, float]] = {}

        # Thread safety
        self._lock = threading.RLock()

        # Background monitoring
        self._monitoring = False
        self._monitor_task: asyncio.Task | None = None

        # Statistics
        self._stats = {
            "total_alerts_created": 0,
            "total_triggers": 0,
            "alerts_by_type": {},
            "triggers_by_symbol": {},
        }

        logger.info("Alert Engine initialized")

    # ================================================================
    # ALERT MANAGEMENT
    # ================================================================

    def create_alert(
        self,
        name: str,
        symbol: str,
        condition_type: AlertConditionType,
        threshold: float,
        threshold_2: float | None = None,
        indicator: str | None = None,
        period: int | None = None,
        priority: AlertPriority = AlertPriority.MEDIUM,
        notify_channels: list[str] | None = None,
        message_template: str | None = None,
        expires_in_hours: int | None = None,
        cooldown_minutes: int = 5,
        max_triggers: int = 0,
        user_id: str | None = None,
        tags: list[str] | None = None,
    ) -> Alert:
        """
        Create a new alert.

        Args:
            name: Alert name
            symbol: Trading symbol
            condition_type: Type of condition
            threshold: Threshold value
            threshold_2: Second threshold for range conditions
            indicator: Indicator name for indicator conditions
            period: Indicator period
            priority: Alert priority
            notify_channels: Notification channels
            message_template: Custom message template
            expires_in_hours: Alert expiration
            cooldown_minutes: Cooldown between triggers
            max_triggers: Maximum triggers (0 = unlimited)
            user_id: User ID
            tags: Alert tags

        Returns:
            Created Alert
        """
        with self._lock:
            alert_id = f"ALERT-{uuid.uuid4().hex[:8].upper()}"

            condition = AlertCondition(
                type=condition_type,
                threshold=threshold,
                threshold_2=threshold_2,
                indicator=indicator,
                period=period,
            )

            expires_at = None
            if expires_in_hours:
                expires_at = datetime.now(UTC) + timedelta(hours=expires_in_hours)

            alert = Alert(
                id=alert_id,
                name=name,
                symbol=symbol,
                conditions=[condition],
                priority=priority,
                notify_channels=notify_channels or ["web"],
                message_template=message_template,
                expires_at=expires_at,
                cooldown_minutes=cooldown_minutes,
                max_triggers=max_triggers,
                user_id=user_id,
                tags=tags or [],
            )

            self._alerts[alert_id] = alert

            # Index by symbol
            if symbol not in self._alerts_by_symbol:
                self._alerts_by_symbol[symbol] = []
            self._alerts_by_symbol[symbol].append(alert_id)

            # Update stats
            self._stats["total_alerts_created"] += 1  # type: ignore[operator]
            type_key = condition_type.value
            self._stats["alerts_by_type"][type_key] = self._stats["alerts_by_type"].get(type_key, 0) + 1  # type: ignore[index, attr-defined]

            logger.info("Alert created: %s - %s for %s", alert_id, name, symbol)

            return alert

    def create_complex_alert(
        self,
        name: str,
        symbol: str,
        conditions: list[AlertCondition],
        require_all: bool = True,
        **kwargs,
    ) -> Alert:
        """
        Create an alert with multiple conditions.

        Args:
            name: Alert name
            symbol: Trading symbol
            conditions: List of AlertCondition objects
            require_all: If True, all conditions must be met
            **kwargs: Additional alert parameters

        Returns:
            Created Alert
        """
        with self._lock:
            alert_id = f"ALERT-{uuid.uuid4().hex[:8].upper()}"

            alert = Alert(id=alert_id, name=name, symbol=symbol, conditions=conditions, **kwargs)

            # Store metadata about condition logic
            alert.tags.append(f"logic:{'all' if require_all else 'any'}")

            self._alerts[alert_id] = alert

            if symbol not in self._alerts_by_symbol:
                self._alerts_by_symbol[symbol] = []
            self._alerts_by_symbol[symbol].append(alert_id)

            logger.info("Complex alert created: %s with %s conditions", alert_id, len(conditions))

            return alert

    def update_alert(self, alert_id: str, **updates) -> Alert | None:
        """Update an alert."""
        with self._lock:
            if alert_id not in self._alerts:
                return None

            alert = self._alerts[alert_id]

            for key, value in updates.items():
                if hasattr(alert, key):
                    setattr(alert, key, value)

            logger.info("Alert updated: %s", alert_id)

            return alert

    def delete_alert(self, alert_id: str) -> bool:
        """Delete an alert."""
        with self._lock:
            if alert_id not in self._alerts:
                return False

            alert = self._alerts[alert_id]

            # Remove from symbol index
            if alert.symbol in self._alerts_by_symbol:
                self._alerts_by_symbol[alert.symbol] = [
                    aid for aid in self._alerts_by_symbol[alert.symbol] if aid != alert_id
                ]

            del self._alerts[alert_id]
            logger.info("Alert deleted: %s", alert_id)

            return True

    def pause_alert(self, alert_id: str) -> bool:
        """Pause an alert."""
        with self._lock:
            if alert_id not in self._alerts:
                return False
            self._alerts[alert_id].status = AlertStatus.PAUSED
            return True

    def resume_alert(self, alert_id: str) -> bool:
        """Resume a paused alert."""
        with self._lock:
            if alert_id not in self._alerts:
                return False
            self._alerts[alert_id].status = AlertStatus.ACTIVE
            return True

    def get_alert(self, alert_id: str) -> Alert | None:
        """Get an alert by ID."""
        return self._alerts.get(alert_id)

    def get_alerts(
        self,
        symbol: str | None = None,
        user_id: str | None = None,
        status: AlertStatus | None = None,
        priority: AlertPriority | None = None,
    ) -> list[Alert]:
        """Get alerts with optional filters."""
        with self._lock:
            alerts = list(self._alerts.values())

            if symbol:
                alerts = [a for a in alerts if a.symbol == symbol]
            if user_id:
                alerts = [a for a in alerts if a.user_id == user_id]
            if status:
                alerts = [a for a in alerts if a.status == status]
            if priority:
                alerts = [a for a in alerts if a.priority == priority]

            return alerts

    def get_active_alerts(
        self,
        symbol: str | None = None,
        user_id: str | None = None,
    ) -> list[Alert]:
        """Get all active alerts, optionally scoped to a user."""
        return [a for a in self.get_alerts(symbol=symbol, user_id=user_id) if a.is_active()]

    # ================================================================
    # ALERT CHECKING
    # ================================================================

    def check_alerts(self, market_data: dict[str, dict[str, Any]]) -> list[AlertTrigger]:
        """
        Check all active alerts against market data.

        Args:
            market_data: Dict of symbol -> data dict
                Expected format:
                {
                    'XAUUSD': {
                        'price': 1950.50,
                        'bid': 1950.45,
                        'ask': 1950.55,
                        'volume': 1000,
                        'indicators': {
                            'rsi_14': 65.5,
                            'macd': 0.5,
                            ...
                        }
                    }
                }

        Returns:
            List of triggered AlertTrigger objects
        """
        triggered = []

        with self._lock:
            for symbol, data in market_data.items():
                # Get alerts for this symbol
                alert_ids = self._alerts_by_symbol.get(symbol, [])

                for alert_id in alert_ids:
                    alert = self._alerts.get(alert_id)
                    if not alert or not alert.is_active() or alert.is_in_cooldown():
                        continue

                    # Check conditions
                    trigger = self._check_alert_conditions(alert, data)
                    if trigger:
                        triggered.append(trigger)

        # Send notifications
        for trigger in triggered:
            self._send_notifications(trigger)

        return triggered

    def _check_alert_conditions(self, alert: Alert, data: dict[str, Any]) -> AlertTrigger | None:
        """Check if alert conditions are met."""
        price = data.get("price", 0)
        volume = data.get("volume", 0)
        indicators = data.get("indicators", {})
        spread = data.get("spread", 0)
        imbalance = data.get("imbalance", 0)

        # Determine if we need all conditions or any
        require_all = "logic:all" in alert.tags or "logic:any" not in alert.tags

        conditions_met = []

        for condition in alert.conditions:
            met, trigger_value = self._evaluate_condition(
                condition,
                price,
                volume,
                indicators,
                spread,
                imbalance,
                alert.previous_value,
            )
            conditions_met.append((met, trigger_value, condition))

        # Update previous value for cross-type conditions
        alert.previous_value = alert.last_value
        alert.last_value = price

        # Check if conditions are satisfied
        if require_all:
            all_met = all(m for m, _, _ in conditions_met)
            if not all_met:
                return None
        else:
            any_met = any(m for m, _, _ in conditions_met)
            if not any_met:
                return None

        # Get the first satisfied condition for the trigger
        for met, trigger_value, condition in conditions_met:
            if met:
                return self._create_trigger(alert, trigger_value, condition)

        return None

    def _evaluate_condition(
        self,
        condition: AlertCondition,
        price: float,
        volume: float,
        indicators: dict[str, float],
        spread: float,
        imbalance: float,
        previous_value: float | None,
    ) -> tuple:
        """
        Evaluate a single condition.

        Returns:
            (condition_met: bool, trigger_value: float)
        """
        ctype = condition.type
        threshold = condition.threshold
        threshold_2 = condition.threshold_2

        # Price conditions
        if ctype == AlertConditionType.PRICE_ABOVE:
            return price > threshold, price

        if ctype == AlertConditionType.PRICE_BELOW:
            return price < threshold, price

        if ctype == AlertConditionType.PRICE_CROSS_ABOVE:
            if previous_value is None:
                return False, price
            return previous_value <= threshold < price, price

        if ctype == AlertConditionType.PRICE_CROSS_BELOW:
            if previous_value is None:
                return False, price
            return previous_value >= threshold > price, price

        if ctype == AlertConditionType.PRICE_INSIDE_RANGE:
            if threshold_2 is None:
                return False, price
            return threshold <= price <= threshold_2, price

        if ctype == AlertConditionType.PRICE_OUTSIDE_RANGE:
            if threshold_2 is None:
                return False, price
            return price < threshold or price > threshold_2, price

        if ctype == AlertConditionType.PRICE_CHANGE_PCT:
            if previous_value is None or previous_value == 0:
                return False, 0
            change_pct = ((price - previous_value) / previous_value) * 100
            return abs(change_pct) >= threshold, change_pct

        if ctype == AlertConditionType.PRICE_CHANGE_ABS:
            if previous_value is None:
                return False, 0
            change = abs(price - previous_value)
            return change >= threshold, change

        # Volume conditions
        if ctype == AlertConditionType.VOLUME_ABOVE:
            return volume > threshold, volume

        if ctype == AlertConditionType.VOLUME_SPIKE:
            # Would need average volume for comparison
            return volume > threshold, volume

        # Indicator conditions
        if ctype == AlertConditionType.INDICATOR_ABOVE:
            indicator_value = indicators.get(condition.indicator, 0)  # type: ignore[arg-type]
            return indicator_value > threshold, indicator_value

        if ctype == AlertConditionType.INDICATOR_BELOW:
            indicator_value = indicators.get(condition.indicator, 0)  # type: ignore[arg-type]
            return indicator_value < threshold, indicator_value

        # RSI conditions
        if ctype == AlertConditionType.RSI_OVERBOUGHT:
            rsi = indicators.get("rsi", indicators.get("rsi_14", 50))
            return rsi > threshold, rsi

        if ctype == AlertConditionType.RSI_OVERSOLD:
            rsi = indicators.get("rsi", indicators.get("rsi_14", 50))
            return rsi < threshold, rsi

        # Spread/imbalance
        if ctype == AlertConditionType.SPREAD_ABOVE:
            return spread > threshold, spread

        if ctype == AlertConditionType.IMBALANCE_THRESHOLD:
            return abs(imbalance) > threshold, imbalance

        return False, 0

    def _create_trigger(self, alert: Alert, trigger_value: float, condition: AlertCondition) -> AlertTrigger:
        """Create an alert trigger record."""
        now = datetime.now(UTC)

        # Update alert state
        alert.last_triggered_at = now
        alert.trigger_count += 1

        # Generate message
        message = self._generate_message(alert, trigger_value, condition)

        trigger = AlertTrigger(
            alert_id=alert.id,
            alert_name=alert.name,
            symbol=alert.symbol,
            triggered_at=now,
            trigger_value=trigger_value,
            threshold=condition.threshold,
            condition_type=condition.type.value,
            message=message,
            priority=alert.priority.value,
            notify_channels=alert.notify_channels,
            user_id=alert.user_id,
        )

        # Store in history (deque auto-evicts oldest at maxlen)
        self._trigger_history.append(trigger)

        # Update stats
        self._stats["total_triggers"] += 1  # type: ignore[operator]
        self._stats["triggers_by_symbol"][alert.symbol] = self._stats["triggers_by_symbol"].get(alert.symbol, 0) + 1  # type: ignore[index, attr-defined]

        logger.info("Alert triggered: %s - %s", alert.id, alert.name)

        return trigger

    def _generate_message(self, alert: Alert, trigger_value: float, condition: AlertCondition) -> str:
        """Generate alert message."""
        if alert.message_template:
            return alert.message_template.format(
                symbol=alert.symbol,
                value=trigger_value,
                threshold=condition.threshold,
                name=alert.name,
            )

        return (
            f"🚨 {alert.name}\n"
            f"Symbol: {alert.symbol}\n"
            f"Condition: {condition.type.value}\n"
            f"Value: {trigger_value:.4f}\n"
            f"Threshold: {condition.threshold:.4f}"
        )

    # ================================================================
    # NOTIFICATIONS
    # ================================================================

    def register_notification_handler(self, handler: Callable):
        """
        Register a notification handler.

        Handler signature: handler(trigger: AlertTrigger)
        """
        self._notification_handlers.append(handler)

    def _send_notifications(self, trigger: AlertTrigger):
        """Send notifications for a trigger."""
        for handler in self._notification_handlers:
            try:
                handler(trigger)
            except Exception as e:
                logger.error("Notification handler error: %s", e)

    # ================================================================
    # HISTORY & STATISTICS
    # ================================================================

    def get_trigger_history(
        self,
        symbol: str | None = None,
        alert_id: str | None = None,
        limit: int = 50,
        user_id: str | None = None,
    ) -> list[AlertTrigger]:
        """Get trigger history, optionally scoped to a user."""
        # Convert deque to list immediately — deque does not support slice
        # notation (deque[-limit:] raises TypeError), so we must have a list
        # before applying the limit.  Filters also produce lists, but the
        # unfiltered path previously returned a deque.copy() and then sliced it.
        history: list[AlertTrigger] = list(self._trigger_history)

        if symbol:
            history = [t for t in history if t.symbol == symbol]
        if alert_id:
            history = [t for t in history if t.alert_id == alert_id]
        if user_id:
            history = [t for t in history if t.user_id == user_id]

        return history[-limit:]

    def get_stats(self) -> dict:
        """Get alert engine statistics."""
        with self._lock:
            return {
                **self._stats,
                "active_alerts": len([a for a in self._alerts.values() if a.is_active()]),
                "total_alerts": len(self._alerts),
                "alerts_in_cooldown": len([a for a in self._alerts.values() if a.is_in_cooldown()]),
                "trigger_history_size": len(self._trigger_history),
            }

    # ================================================================
    # BACKGROUND MONITORING
    # ================================================================

    async def start_monitoring(self, data_provider: Callable, interval_seconds: float = 1.0):
        """
        Start background alert monitoring.

        Args:
            data_provider: Async callable that returns market data dict
            interval_seconds: Check interval
        """
        self._monitoring = True
        logger.info("Alert monitoring started")

        while self._monitoring:
            try:
                market_data = await data_provider()
                self.check_alerts(market_data)
            except Exception as e:
                logger.error("Alert monitoring error: %s", e)

            await asyncio.sleep(interval_seconds)

    def stop_monitoring(self):
        """Stop background monitoring."""
        self._monitoring = False
        logger.info("Alert monitoring stopped")

    # ================================================================
    # NOTIFICATION DISPATCH
    # ================================================================

    async def send_alert(
        self,
        level: str,
        message: str,
        data: dict | None = None,
    ) -> bool:
        """Send a system-level alert to the log **and** the notification channels.

        Called by HOPEFXBrain._safe_notify(), RiskManager._send_telegram_alert(),
        the circuit breakers and the position reconciler to dispatch critical
        events (emergency stop, drawdown breach, position drift).

        This used to delegate to ``notifications.get_alert_engine()`` guarded by
        ``singleton is not self``. That guard could never open: ``notifications``
        re-exports ``get_alert_engine`` from this very module, so the "singleton"
        it returned *was* this AlertEngine. The guard and the delivery were the
        same branch, and every alert stopped at the log line (F159). The target
        is ``notifications.notifications`` — the NotificationManager wrapper that
        owns the Telegram / Discord / webhook fan-out.

        Args:
            level:   Severity string — 'debug', 'info', 'warning', 'error', 'critical'.
            message: Human-readable alert text.
            data:    Optional structured payload attached to the alert.

        Returns:
            True when the alert was handed to at least one channel. False means
            it exists in the log and nowhere else — never treat that as sent.
        """
        import logging as _logging

        logger.log(
            getattr(_logging, level.upper(), _logging.INFO),
            "AlertEngine [%s]: %s",
            level,
            message,
        )

        try:
            from notifications import notifications as _channels

            delivered = bool(await _channels.send_alert(level, message, data))
        except Exception as exc:
            # Delivery must never crash the caller — an emergency stop still has
            # to complete. It must not be silent either: this was logged at
            # DEBUG, which is off in production.
            logger.error("Alert dispatch failed for [%s] %s: %s", level, message, exc)
            return False

        if not delivered and level.lower() in ("error", "critical", "fatal", "emergency"):
            logger.error(
                "Alert NOT DELIVERED — no notification channel is configured. [%s] %s reached the log only.",
                level,
                message,
            )
        return delivered


# ================================================================
# FASTAPI INTEGRATION
# ================================================================


def create_alert_router(alert_engine: AlertEngine):
    """
    Create FastAPI router with alert endpoints.

    Args:
        alert_engine: AlertEngine instance

    Returns:
        FastAPI APIRouter
    """
    from fastapi import APIRouter, Depends, HTTPException
    from pydantic import BaseModel
    from api.auth import get_current_user

    router = APIRouter(prefix="/api/alerts", tags=["Alerts"], dependencies=[Depends(get_current_user)])

    class CreateAlertRequest(BaseModel):
        name: str
        symbol: str
        condition_type: str
        threshold: float
        threshold_2: float | None = None
        indicator: str | None = None
        priority: str = "medium"
        notify_channels: list[str] = ["web"]
        expires_in_hours: int | None = None
        cooldown_minutes: int = 5
        max_triggers: int = 0

    @router.post("/")
    async def create_alert(request: CreateAlertRequest):
        """Create a new alert."""
        try:
            condition_type = AlertConditionType(request.condition_type)
            priority = AlertPriority(request.priority)
        except ValueError as e:
            logger.warning("create_alert validation error: %s", e)
            raise HTTPException(status_code=400, detail="Invalid condition type or priority") from None

        alert = alert_engine.create_alert(
            name=request.name,
            symbol=request.symbol,
            condition_type=condition_type,
            threshold=request.threshold,
            threshold_2=request.threshold_2,
            indicator=request.indicator,
            priority=priority,
            notify_channels=request.notify_channels,
            expires_in_hours=request.expires_in_hours,
            cooldown_minutes=request.cooldown_minutes,
            max_triggers=request.max_triggers,
        )
        return alert.to_dict()

    @router.get("/")
    async def list_alerts(symbol: str | None = None, status: str | None = None):
        """List all alerts."""
        status_enum = AlertStatus(status) if status else None
        alerts = alert_engine.get_alerts(symbol=symbol, status=status_enum)
        return [a.to_dict() for a in alerts]

    @router.get("/active")
    async def get_active_alerts(symbol: str | None = None):
        """Get active alerts."""
        alerts = alert_engine.get_active_alerts(symbol)
        return [a.to_dict() for a in alerts]

    @router.get("/{alert_id}")
    async def get_alert(alert_id: str):
        """Get alert by ID."""
        alert = alert_engine.get_alert(alert_id)
        if not alert:
            raise HTTPException(status_code=404, detail="Alert not found")
        return alert.to_dict()

    @router.delete("/{alert_id}")
    async def delete_alert(alert_id: str):
        """Delete an alert."""
        if not alert_engine.delete_alert(alert_id):
            raise HTTPException(status_code=404, detail="Alert not found")
        return {"status": "deleted"}

    @router.post("/{alert_id}/pause")
    async def pause_alert(alert_id: str):
        """Pause an alert."""
        if not alert_engine.pause_alert(alert_id):
            raise HTTPException(status_code=404, detail="Alert not found")
        return {"status": "paused"}

    @router.post("/{alert_id}/resume")
    async def resume_alert(alert_id: str):
        """Resume an alert."""
        if not alert_engine.resume_alert(alert_id):
            raise HTTPException(status_code=404, detail="Alert not found")
        return {"status": "resumed"}

    @router.get("/history/triggers")
    async def get_trigger_history(symbol: str | None = None, alert_id: str | None = None, limit: int = 50):
        """Get trigger history."""
        history = alert_engine.get_trigger_history(symbol, alert_id, limit)
        return [t.to_dict() for t in history]

    @router.get("/stats")
    async def get_stats():
        """Get alert engine statistics."""
        return alert_engine.get_stats()

    return router


# Global instance for easy access
_alert_engine: AlertEngine | None = None


def get_alert_engine() -> AlertEngine:
    """Get the global alert engine instance."""
    global _alert_engine
    if _alert_engine is None:
        _alert_engine = AlertEngine()
    return _alert_engine


# Module-level router — imported by core.router_registry
router = create_alert_router(get_alert_engine())
