# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Broker Factory — creates and registers broker instances by name.

Broker selection priority
-------------------------
1. Explicit name passed to create_broker(name)
2. BROKER env var (e.g. BROKER=mt5, BROKER=oanda, BROKER=paper)
3. Default: "paper" (safe fallback)

MT5 is a first-class broker. Set BROKER=mt5 to route the entire
tick → signal → risk → execute pipeline through MT5Bridge.
"""

import logging
import os
from pathlib import Path
from types import ModuleType
from typing import ClassVar

yaml: ModuleType | None
try:
    import yaml
except ImportError:  # optional dependency for YAML-backed broker loading
    yaml = None

logger = logging.getLogger(__name__)


def _configured_broker() -> str:
    """Read the broker selector at call time with backwards-compatible aliases."""
    return (os.getenv("BROKER_TYPE") or os.getenv("BROKER") or "paper").strip().lower()


# Kept for callers that import the legacy module constant; broker creation reads
# the environment at call time so test and process-level configuration changes apply.
_DEFAULT_BROKER = _configured_broker()


class BrokerFactory:
    """Factory for creating broker instances."""

    _brokers: ClassVar[dict[str, type]] = {}

    #: Why each optional venue could not be loaded, keyed by every name it answers to.
    #: A missing SDK is normal; a *configured* venue that silently is not there is not, and
    #: both looked identical while each handler printed one debug line. This map is what lets
    #: `create_broker` say why, and lets a diagnostics endpoint say that.
    _unavailable: ClassVar[dict[str, str]] = {}

    @classmethod
    def _registration_failed(
        cls,
        name: str,
        exc: BaseException,
        *,
        aliases: tuple[str, ...] = (),
    ) -> None:
        """Record why *name* is absent, and say it at the volume the situation deserves.

        Measured here 2026-11-17: fourteen `except Exception` handlers in
        `_ensure_registered` each logged at DEBUG and carried on; `create_broker` answered any
        name that failed to load with a bare `None`; and `hopefx_engine._init_generic_broker`
        turned that `None` into `paper` while logging `Broker ready: <the venue the operator
        configured>`. Nothing in the log contradicted a trading engine that had stopped
        pointing at the venue it was told to use.

        DEBUG stays correct for a venue nobody asked for — that was the original comment's
        concern, and missing SDKs in CI are expected. The configured name is the exception:
        then it is ERROR, with the reason and the list of what *is* available, because the
        failure changes what the process will do with money.
        """
        reason = f"{type(exc).__name__}: {exc}"
        for key in (name, *aliases):
            cls._unavailable[key] = reason
        configured = _configured_broker()
        if configured and configured in (name, *aliases):
            logger.error(
                "configured broker %s could not be registered — %s. Available now: %s",
                name,
                reason,
                sorted(cls._brokers) or ["(none)"],
            )
        else:
            logger.debug("%s broker unavailable: %s", name, reason)

    @classmethod
    def availability_report(cls) -> dict:
        """Registered venues, plus the reason for every one that is missing.

        For `/health`, superadmin diagnostics, and the operator who asks why `BROKER=mt5`
        produced a paper fill: the answer is one call instead of a debug-level search.
        """
        cls._ensure_registered()
        return {"registered": sorted(cls._brokers), "unavailable": dict(cls._unavailable)}

    @classmethod
    def _ensure_registered(cls) -> None:
        """Lazy-register all built-in brokers on first use."""
        if cls._brokers:
            return
        # Each broker is optional — a missing SDK is expected in CI. Absence is logged at
        # debug, EXCEPT for the venue the configuration names, which is an ERROR with the
        # reason: see `_registration_failed`.
        try:
            from brokers.paper_trading import PaperTradingBroker

            cls._brokers["paper"] = PaperTradingBroker
        except Exception as exc:
            cls._registration_failed("paper", exc)
        try:
            from brokers.alpaca import AlpacaConnector

            cls._brokers["alpaca"] = AlpacaConnector
        except Exception as exc:
            cls._registration_failed("alpaca", exc)
        try:
            from brokers.binance import BinanceConnector

            cls._brokers["binance"] = BinanceConnector
        except Exception as exc:
            cls._registration_failed("binance", exc)
        try:
            from brokers.oanda import OANDAConnector

            cls._brokers["oanda"] = OANDAConnector
        except Exception as exc:
            cls._registration_failed("oanda", exc)
        try:
            from brokers.mt5 import MT5Connector

            cls._brokers["mt5"] = MT5Connector
        except Exception as exc:
            cls._registration_failed("mt5", exc)
        try:
            from brokers.ibkr_connector import IBKRConnector

            cls._brokers["ibkr"] = IBKRConnector
            cls._brokers["ib"] = IBKRConnector
            cls._brokers["interactive_brokers"] = IBKRConnector
        except Exception as exc:
            cls._registration_failed("ibkr", exc, aliases=("ibkr", "ib", "interactive_brokers"))
            # Legacy fallback
            try:
                from brokers.interactive_brokers import InteractiveBrokersConnector

                cls._brokers["ib"] = InteractiveBrokersConnector
                cls._brokers["interactive_brokers"] = InteractiveBrokersConnector
            except Exception as exc2:
                cls._registration_failed("interactive_brokers", exc2, aliases=("interactive_brokers", "ib"))
        try:
            from brokers.bybit_connector import ByBitConnector

            cls._brokers["bybit"] = ByBitConnector
            cls._brokers["bybit_futures"] = ByBitConnector
        except Exception as exc:
            cls._registration_failed("bybit", exc)
        try:
            from brokers.prop_firms.ftmo import FTMOConnector

            cls._brokers["ftmo"] = FTMOConnector
        except Exception as exc:
            cls._registration_failed("ftmo", exc)
        try:
            from brokers.prop_firms.topstep import TopstepTraderConnector

            cls._brokers["topstep"] = TopstepTraderConnector
            cls._brokers["topsteptrader"] = TopstepTraderConnector
        except Exception as exc:
            cls._registration_failed("topstep", exc)
        try:
            from brokers.prop_firms.the5ers import The5ersConnector

            cls._brokers["the5ers"] = The5ersConnector
        except Exception as exc:
            cls._registration_failed("the5ers", exc)
        try:
            from brokers.prop_firms.myforexfunds import MyForexFundsConnector

            cls._brokers["myforexfunds"] = MyForexFundsConnector
            cls._brokers["mff"] = MyForexFundsConnector
        except Exception as exc:
            cls._registration_failed("myforexfunds", exc)
        try:
            from brokers.cme_comex import CMEComexConnector

            cls._brokers["cme"] = CMEComexConnector
            cls._brokers["cme_comex"] = CMEComexConnector
            cls._brokers["comex"] = CMEComexConnector
            cls._brokers["gc"] = CMEComexConnector  # GC futures shorthand
        except Exception as exc:
            cls._registration_failed("cme_comex", exc)
        try:
            from brokers.cpp_shim_connector import CPPShimConnector

            # Register the class so it can be looked up by name, but
            # instantiation is gated by _check_latency_opt_gate() in
            # execution/execution.py. The factory only registers; it does
            # not enforce the phase gate (that is the execution layer's job).
            cls._brokers["cpp_shim"] = CPPShimConnector
            cls._brokers["shim"] = CPPShimConnector
        except Exception as exc:
            cls._registration_failed("cpp_shim", exc)

    @classmethod
    def register_broker(cls, name: str, broker_class: type) -> None:
        """Register a broker class. Raises ValueError if not a BrokerConnector subclass."""
        try:
            from brokers.base import BrokerConnector

            if not (isinstance(broker_class, type) and issubclass(broker_class, BrokerConnector)):
                raise ValueError(f"{broker_class} is not a BrokerConnector subclass")
        except ImportError as exc:
            logger.debug(
                "BrokerConnector base class unavailable during registration: %s",
                exc,
            )
        cls._brokers[name.lower()] = broker_class
        cls._unavailable.pop(name.lower(), None)  # a later registration clears the old reason
        logger.info("Broker registered: %s", name)

    @classmethod
    def create_broker(cls, name: str | None = None, config: dict | None = None):
        """
        Create a broker instance by name (case-insensitive).

        If name is None, uses the BROKER env var (default: "paper").
        Returns None for unknown brokers.

        MT5 special handling: when name="mt5", creates an MT5Bridge-backed
        connector that supports the full hot path including modify/cancel.
        """
        cls._ensure_registered()
        resolved = (name or _configured_broker()).lower()
        broker_class = cls._brokers.get(resolved)
        if broker_class is None:
            # Two situations used to print one message. "no such venue" is a typo in a
            # config file; "the venue you configured could not be loaded" is a broken
            # deployment, and an operator told the first about the second goes looking in
            # the wrong file while the engine trades somewhere else.
            reason = cls._unavailable.get(resolved)
            if reason:
                logger.error(
                    "broker %r is configured but could not be loaded — %s. Registered venues: %s",
                    resolved,
                    reason,
                    list(cls._brokers.keys()),
                )
            else:
                logger.warning(
                    "Unknown broker: %s (available: %s)",
                    resolved,
                    list(cls._brokers.keys()),
                )
            return None
        logger.info("Creating broker: %s (%s)", resolved, broker_class.__name__)
        return broker_class(config or {})

    @classmethod
    def list_brokers(cls) -> list:
        """Return list of registered broker names."""
        cls._ensure_registered()
        return list(cls._brokers.keys())

    @classmethod
    def get_broker_info(cls, name: str) -> dict:
        cls._ensure_registered()
        broker_class = cls._brokers.get(name.lower())
        if not broker_class:
            return {}
        return {
            "name": name,
            "class": broker_class.__name__,
        }

    # ── YAML-config-based factory ─────────────��────────────────────────────────

    @classmethod
    def get_broker_from_yaml(
        cls,
        name: str | None = None,
        config_path: str = "config/brokers.yaml",
    ):
        """
        Instantiate a broker using credentials from ``config/brokers.yaml``.

        Supported broker types (``type`` key in YAML profile):
          mt5      — MetaTrader 5 (any MT5-connected broker)
          oanda    — OANDA v20 REST (practice or live)
          ibkr     — Interactive Brokers TWS/Gateway
          alpaca   — Alpaca Markets (US stocks, crypto)
          binance  — Binance spot/futures
          bybit    — ByBit spot/futures
          ccxt     — Any ccxt-supported exchange (50+ exchanges)
                     Requires ``exchange`` key in the profile config.
          paper    — Paper trading (no real money, always available)

        Parameters
        ----------
        name:
            Key in the ``brokers`` section of the YAML file (e.g. ``oanda_practice``).
            Falls back to the ``default`` key, then to the ``BROKER`` env var.
        config_path:
            Path to the YAML config file (relative to CWD or absolute).

        Returns
        -------
        BrokerConnector instance, or None on failure.
        """
        cfg = cls._load_yaml_config(config_path)
        if cfg is None:
            return None

        brokers_section: dict = cfg.get("brokers", {})
        if name:
            resolved_name = name
        elif os.getenv("BROKER_TYPE") or os.getenv("BROKER"):
            resolved_name = _configured_broker()
        else:
            resolved_name = brokers_section.get("default", "paper")
        resolved_name = str(resolved_name).strip().lower()

        broker_cfg = brokers_section.get(resolved_name)
        if broker_cfg is None:
            logger.error(
                "Broker '%s' not found in %s. Available: %s",
                resolved_name,
                config_path,
                [k for k in brokers_section if k != "default"],
            )
            return None

        broker_type: str = broker_cfg.get("type", "").lower()

        try:
            if broker_type == "mt5":
                from brokers.mt5_broker import MT5Broker

                logger.info("Creating MT5Broker for profile '%s'", resolved_name)
                return MT5Broker(broker_cfg)

            if broker_type == "oanda":
                from brokers.oanda_broker import OandaBroker

                logger.info("Creating OandaBroker for profile '%s'", resolved_name)
                return OandaBroker(broker_cfg)

            if broker_type == "ibkr":
                from brokers.ibkr_broker import IBKRBroker

                logger.info("Creating IBKRBroker for profile '%s'", resolved_name)
                return IBKRBroker(broker_cfg)

            if broker_type == "alpaca":
                from brokers.alpaca import AlpacaConnector

                logger.info("Creating AlpacaConnector for profile '%s'", resolved_name)
                return AlpacaConnector(broker_cfg)

            if broker_type == "binance":
                from brokers.binance import BinanceConnector

                logger.info("Creating BinanceConnector for profile '%s'", resolved_name)
                return BinanceConnector(broker_cfg)

            if broker_type == "bybit":
                from brokers.bybit_connector import ByBitConnector

                logger.info("Creating ByBitConnector for profile '%s'", resolved_name)
                return ByBitConnector(broker_cfg)

            if broker_type == "ccxt":
                from brokers.ccxt_connector import CCXTConnector

                exchange = broker_cfg.get("exchange", "")
                if not exchange:
                    logger.error(
                        "CCXT profile '%s' missing required 'exchange' key. "
                        "Set exchange: binance (or okx, kraken, coinbase, etc.)",
                        resolved_name,
                    )
                    return None
                logger.info(
                    "Creating CCXTConnector for profile '%s' (exchange=%s)",
                    resolved_name,
                    exchange,
                )
                return CCXTConnector(broker_cfg)

            if broker_type == "paper":
                from brokers.paper_trading import PaperTradingBroker

                logger.info("Creating PaperTradingBroker for profile '%s'", resolved_name)
                return PaperTradingBroker(broker_cfg)

            logger.error(
                "Unsupported broker type '%s' for profile '%s'. "
                "Supported: mt5, oanda, ibkr, alpaca, binance, bybit, ccxt, paper",
                broker_type,
                resolved_name,
            )
            return None

        except ImportError as exc:
            logger.error(
                "Cannot import broker class for type '%s': %s. Ensure the required SDK is installed.",
                broker_type,
                exc,
            )
            return None

    @classmethod
    def list_available(cls) -> dict[str, dict]:
        """
        Return a dict of all registered broker names with availability status.

        Probes each broker class for import availability. Does not attempt
        to connect — just checks that the class can be imported.

        Returns
        -------
        dict mapping broker name → {"class": str, "available": bool, "error": str|None}
        """
        cls._ensure_registered()
        result: dict[str, dict] = {}
        seen_classes: set[str] = set()
        for name, broker_class in cls._brokers.items():
            class_name = broker_class.__name__
            if class_name in seen_classes:
                # Skip aliases — only report the canonical name
                continue
            seen_classes.add(class_name)
            result[name] = {
                "class": class_name,
                "available": True,
                "error": None,
            }
        return result

    @staticmethod
    def _load_yaml_config(path: str) -> dict | None:
        """Load and return the YAML config, or None if the file is missing."""
        if yaml is None:
            logger.error("PyYAML is not installed. Add pyyaml to your dependencies to load YAML broker configs.")
            return None

        config_path = Path(path)
        if not config_path.exists():
            logger.error("Broker config not found: %s", config_path.resolve())
            return None
        with config_path.open("r", encoding="utf-8") as fh:
            return yaml.safe_load(fh)
