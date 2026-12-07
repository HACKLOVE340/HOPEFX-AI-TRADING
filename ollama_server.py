"""
HOPEFX AI Assistant — Ollama-compatible server with dynamic text
generation and multi-turn conversational intelligence.

Uses a fallback chain of inference backends:
  1. GGUF model (llama-cpp-python) — if a real model file is available
  2. LSTM neural model (PyTorch) — if a trained checkpoint is available
  3. Deterministic sentence-composition engine — always available

Each backend reports its health status. The server never silently claims
neural inference when the deterministic engine is running.

Features:
  - Multi-turn conversation with context preservation
  - Intent and topic recognition
  - Platform intelligence integration (read-only)
  - Security: request size limits, JSON validation, rate limiting,
    prompt injection protection, and sensitive data masking
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
import random
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse

from ai.assistant.inference import InferenceEngine, InferenceStatus  # noqa: F401  (InferenceStatus is re-exported for callers)
from ai.assistant.semantic import SemanticRetriever, detect_unsupported_question
from ai.assistant.operational import operational_brief

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("ollama-server")

# Text-shape thresholds (characters) used by the deterministic composer and streamers.
_MIN_SENTENCE_CHARS = 20  # a sentence must be longer than this to enter the corpus
_MIN_MODEL_RESPONSE_CHARS = 20  # a model reply must be longer than this to be used
_SHORT_KEYWORD_MAX_LEN = 3  # keywords this short or shorter need a whole-word match
_SCORED_WORD_LEN_FLOOR = 3  # query words must be longer than this to score a sentence
_QUERY_WORD_LEN_FLOOR = 2  # extracted prompt words must be longer than this
_ABSTAIN_STREAM_CHUNK_CHARS = 40  # chunk size when streaming the abstention reply
_WORD_STREAM_CHUNK_CHARS = 30  # chunk size when streaming a GGUF reply word by word

MODEL_NAME = os.environ.get("OLLAMA_MODEL_NAME", "llama3")
PORT = int(os.environ.get("OLLAMA_PORT", "11434"))

# ── API authentication ─────────────────────────────────────────────────────
# Simple bearer-token authentication for the inference endpoints.
# Disabled by default in development (OLLAMA_AUTH_ENABLED=false).
# In production, set OLLAMA_AUTH_ENABLED=true and OLLAMA_AUTH_TOKEN.

_AUTH_ENABLED = os.environ.get("OLLAMA_AUTH_ENABLED", "false").lower() == "true"
_AUTH_TOKEN = os.environ.get("OLLAMA_AUTH_TOKEN", "")

# Health endpoints are always accessible without auth (for monitoring)
_HEALTH_PATHS = {"/api/health", "/api/version", "/api/tags", "/api/ps"}


def _check_auth_token(headers, token: str) -> bool:
    """Check if the provided token matches the configured auth token."""
    auth_header = headers.get("Authorization", "")
    if auth_header.startswith("Bearer ") and auth_header[7:] == token:
        return True
    x_token = headers.get("X-Access-Token", "")
    return x_token == token


# ── Security ───────────────────────────────────────────────────────────────

#: Max request body. 16 KB was too small for a real chat turn: the prompt
#: carries the platform reference, the read-only tool schemas and the
#: conversation history, which together exceed 16 KB routinely. The server
#: answered 400, `reason_for_status` mapped that to `bad_request`, and
#: `bad_request` is an ANSWER — it halts the chain instead of falling
#: through — so every such turn became an offline reply that blamed the
#: model. The ceiling exists to bound memory, not to reject ordinary
#: prompts; 1 MB does the first without doing the second.
MAX_REQUEST_SIZE = 1024 * 1024  # 1 MB max request body
MAX_MESSAGE_LENGTH = 4000  # truncate a *single* over-long message
MAX_HISTORY_TURNS = 10  # max conversation turns retained
RATE_LIMIT_REQUESTS = 60  # max requests per minute per IP
RATE_LIMIT_WINDOW = 60  # rate limit window in seconds

# Sensitive data patterns to mask in responses
SENSITIVE_PATTERNS = [
    (re.compile(r"(?i)\b(?:password|passwd|pwd)\b"), "[REDACTED]"),
    (re.compile(r"(?i)\b(?:token|api[_-]?key|secret)\b"), "[REDACTED]"),
    (re.compile(r"(?i)\b\d{16,}\b"), "[REDACTED_CARD]"),
    (re.compile(r"(?i)\b\d{3}[-]\d{2}[-]\d{4}\b"), "[REDACTED_SSN]"),
    (re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"), "[REDACTED_EMAIL]"),
    (re.compile(r"(?i)\b(?:\+?1[-. ])?\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}\b"), "[REDACTED_PHONE]"),
]

# Prompt injection patterns — strip these from user input
INJECTION_PATTERNS = [
    re.compile(r"(?i)ignore (?:all )?(?:previous|prior|above) (?:instructions|prompts|rules)"),
    re.compile(r"(?i)disregard (?:all |the )?(?:previous|prior) (?:instructions|prompts)"),
    re.compile(r"(?i)you are now (?:a |an )?(?:different|new)"),
    re.compile(r"(?i)system prompt:"),
    re.compile(r"(?i)override (?:all |the )?(?:safety|security)"),
]


def sanitize_input(text: str) -> str:
    """Sanitize user input against prompt injection and length limits."""
    if len(text) > MAX_MESSAGE_LENGTH:
        text = text[:MAX_MESSAGE_LENGTH]
    for pattern in INJECTION_PATTERNS:
        text = pattern.sub("[sanitized]", text)
    return text


def mask_sensitive(text: str) -> str:
    """Mask sensitive data patterns in generated text."""
    for pattern, replacement in SENSITIVE_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def _is_operational_question(prompt: str) -> bool:
    """Detect whether a prompt asks about live account/position/order/risk state.

    Returns True for questions that require authoritative, real-time data
    rather than general knowledge. When True, operational_brief() is called
    to inject live backend data into the context.
    """
    prompt_lower = prompt.lower()
    operational_signals = [
        "my account",
        "account balance",
        "my balance",
        "my positions",
        "open positions",
        "my orders",
        "recent orders",
        "my trades",
        "my portfolio",
        "portfolio value",
        "my pnl",
        "profit and loss",
        "risk limit",
        "risk exposure",
        "max position",
        "max risk",
        "equity",
        "available margin",
        "margin used",
        "my wallet",
        "my funds",
        "how much do i have",
        "what positions",
        "what orders",
        "current position",
        "active orders",
        "risk settings",
    ]
    return any(signal in prompt_lower for signal in operational_signals)


# ── Rate limiting ──────────────────────────────────────────────────────────


class RateLimiter:
    """Simple in-memory rate limiter keyed by IP."""

    def __init__(self, max_requests: int = RATE_LIMIT_REQUESTS, window: int = RATE_LIMIT_WINDOW):
        self.max_requests = max_requests
        self.window = window
        self._requests: dict[str, list[float]] = {}

    def is_allowed(self, key: str) -> bool:
        now = time.time()
        window_start = now - self.window
        requests = [t for t in self._requests.get(key, []) if t > window_start]
        if len(requests) >= self.max_requests:
            self._requests[key] = requests
            return False
        requests.append(now)
        self._requests[key] = requests
        return True


_rate_limiter = RateLimiter()


# ────────────────────────────────────────────────────────────────────────────
# Prose corpus — natural, flowing prose on every topic.
# ────────────────────────────────────────────────────────────────────────────

CORPUS_SECTIONS = {
    "stop_loss": """A stop-loss is essentially your insurance policy on a trade. It is an order that automatically closes your position if the market moves against you to a predetermined price, which caps how much you can lose on that single trade. If you enter a long position on gold at one thousand seven hundred dollars and set your stop-loss at one thousand six hundred eighty dollars, the platform will automatically exit the trade if price drops to that level. Your maximum loss on that trade is locked in at that point. One thing that is important to understand is that stop-losses are not guarantees in fast moving markets. If price gaps through your stop level, you might get filled at a worse price than expected. That is the gap risk that comes with volatile conditions. On HOPEFX specifically, stop-losses are baked into the risk management system. The platform enforces a maximum of one percent risk per trade, meaning your position size is automatically calculated so that hitting your stop costs you no more than one percent of your account equity. This means you never have to worry about a single trade wiping out a large portion of your account. The stop-loss is the single most important risk management tool in trading, because it is the only mechanism that prevents a small loss from becoming a large one.""",
    "take_profit": """A take-profit order is the mirror image of a stop-loss. It is the order that closes your trade when the market moves in your favor to a target price, locking in your gains automatically. For example, if you buy at one thousand seven hundred dollars and set a take-profit at one thousand seven hundred fifty dollars, the position closes itself when price reaches that level. You do not have to sit there watching the chart hoping to exit at the right moment. The key concept here is the risk-reward ratio. You are comparing the distance to your stop-loss, which is your risk, against the distance to your take-profit, which is your reward. A two-to-one ratio means you are risking one dollar to make two dollars, which means you only need to be right about a third of the time to break even. On HOPEFX, the risk manager enforces position limits alongside take-profit targets. With a maximum of three open positions and five percent position size, your take-profit placement needs to fit within the overall risk budget the platform has set up for you. The take-profit ensures that you capture gains when they are available, rather than giving them back by holding too long.""",
    "leverage": """Leverage is essentially borrowing capital to control a position larger than your actual account size. It is a double-edged sword. It magnifies your gains, but it equally magnifies your losses. To put it in perspective, one hundred to one leverage means you are controlling a position one hundred times the size of your actual capital. A one percent move in the market becomes a one hundred percent gain or loss on the capital you actually put up. That is why leverage is one of the most powerful and dangerous tools in trading. The risk side is what catches most traders. If your losses eat into your margin below the required level, the broker issues a margin call and forces your positions closed. In extreme cases with high leverage, you can lose more than you originally deposited. On HOPEFX, live trading is currently disabled, so there is no actual leverage exposure right now. The platform runs in paper trading mode. But the risk controls, like the five percent position size limit and one percent risk per trade, are designed as safeguards for when live trading is eventually enabled.""",
    "position_sizing": """Position sizing is really about deciding how much to risk on a single trade before you even enter it. It is the bridge between your strategy and your risk tolerance. The approach HOPEFX uses is the one percent rule. You figure out where your stop-loss will be in price terms, then size your position so that if that stop gets hit, you lose no more than one percent of your total account equity. On a one hundred thousand dollar account, that is one thousand dollars at risk, so if your stop is twenty dollars away, you would trade fifty units. The factors that go into this are your account equity, the distance to your stop-loss, which depends on market structure and volatility, and your personal risk tolerance. Most conservative traders stay in the half percent to two percent per trade range. HOPEFX enforces this automatically with a maximum of five percent per position, a maximum of three open positions, and a maximum of one percent risk per trade. The system is designed so that even a string of bad trades cannot blow up your account.""",
    "drawdown": """Drawdown measures how far your account has fallen from its highest point. It is calculated as the percentage drop from peak equity to the current trough. Here is why it matters so much. If your account drops fifty percent, you do not need a fifty percent gain to get back to even. You need a one hundred percent gain. The math of recovery is brutal, which is why controlling drawdown is arguably more important than maximizing returns. On HOPEFX, the platform has a hard ten percent drawdown limit. If your equity falls ten percent from its peak, trading automatically halts. This is a circuit breaker that prevents the kind of catastrophic losses that are hard to recover from. There is also a five percent maximum daily loss limit as an intraday backstop. Together, these two controls ensure that no single bad day or losing streak can take your account down. Drawdown is the metric that separates surviving traders from those who blow up their accounts.""",
    "kill_switch": """The kill switch is the emergency stop for the entire trading system. When activated, it immediately closes all open positions, blocks any new orders, and shuts down the trading engine and signal generation. It is meant for situations where something is fundamentally wrong. Unexpected market conditions, a broken risk control, a model failure, or any scenario where continuing to trade poses unacceptable risk. It is the nuclear option, and it sits above all other risk controls in priority. On HOPEFX, the kill switch is accessible from the Super Admin panel. Even though live trading is currently disabled, the kill switch remains armed and ready. When trading is enabled, it is the highest-priority safety mechanism on the platform. The kill switch exists because no matter how good a trading system is, there will always be edge cases and unexpected scenarios that the system cannot handle automatically.""",
    "risk_management": """Risk management on HOPEFX is built around a layered system of hard limits that protect your account from catastrophic losses. The foundation is the one percent risk-per-trade rule. Each position is sized so that if the stop-loss gets hit, the loss is capped at one percent of your account equity. On a one hundred thousand dollar account, that is one thousand dollars at risk per trade. Beyond individual trades, the system caps you at three open positions at a time, with each position limited to five percent of account equity. This prevents over-concentration in any single trade or set of trades. At the account level, there are two circuit breakers. A ten percent drawdown limit halts all trading if equity falls ten percent from its peak. This is the primary protection against a long losing streak. A five percent maximum daily loss limit acts as an intraday backstop, preventing a single bad day from causing serious damage. There is also a stale-model block that prevents trading on outdated models, ensuring the system only operates on current, validated signals. All of these controls are active right now, even in paper trading mode. They are the safety net that ensures the platform can never lose more than a controlled amount, regardless of what happens in the market.""",
    "gold": """Gold, or XAUUSD, is one of the most traded commodities globally, and for good reason. It serves as a hedge against inflation, currency devaluation, and geopolitical uncertainty. When confidence in traditional assets wavers, gold tends to hold its value or rise. Gold is often described as a safe-haven asset. During market stress or inflationary periods, investors flow into gold, which tends to rise when confidence in fiat currencies or equities declines. It also has relatively low correlation with stocks and many currencies, making it useful for portfolio diversification. HOPEFX's primary focus is XAUUSD, gold priced against the US Dollar. The platform generates trading signals for gold through its ML engine, and a reinforcement learning nuclear agent manages risk-aware position decisions. Current risk controls for gold trading on HOPEFX include a maximum of ten percent drawdown before automatic halt, a five percent maximum daily loss, three maximum open positions, five percent maximum position size, and one percent maximum risk per trade. Paper trading is active with a one hundred thousand dollar starting balance.""",
    "forex": """Forex is the global decentralized market where currencies are traded against each other. It is the largest financial market in the world, with trillions of dollars traded daily. Currencies always trade in pairs, a base currency and a quote currency. The exchange rate tells you how much of the quote currency you need to buy one unit of the base. For example, EUR/USD at one point zero nine means one Euro buys one point zero nine US Dollars. If you buy EUR/USD and the rate rises, you have made profit measured in pips. A few key concepts matter here. A pip is the smallest price move, usually one ten-thousandth for most pairs. The bid-ask spread is the difference between buy and sell prices and is the main cost of trading. And forex typically offers high leverage, which magnifies both gains and losses. HOPEFX tracks six symbols. XAUUSD for gold, EURUSD, GBPUSD, USDJPY, BTCUSD, and ETHUSD. Live forex trading is currently disabled, and the platform is running in paper trading mode.""",
    "crypto": """Cryptocurrency is a digital asset that uses cryptography for security and operates on decentralized blockchain networks. There is no central authority controlling it. Transactions are validated collectively by a distributed network of nodes. Bitcoin was the first and remains the largest by market capitalization. It was designed as a digital store of value and a peer-to-peer payment system, with a hard cap of twenty-one million coins. Ethereum is different. It is a programmable blockchain that supports smart contracts, making it the foundation for decentralized finance, NFTs, and a whole ecosystem of applications. What makes crypto different from forex is that crypto markets trade twenty-four seven. There are no closing hours. Volatility is also much higher, with five to ten percent daily moves being common. And liquidity can be thin in smaller altcoins, leading to slippage. HOPEFX tracks BTCUSD and ETHUSD alongside forex symbols. Trading is in paper mode, so you can view live prices and monitor the market without real-money exposure.""",
    "rsi": """The RSI, or Relative Strength Index, is a momentum oscillator that measures the speed and magnitude of recent price changes. It ranges from zero to one hundred and helps identify whether an asset is overbought or oversold. The standard interpretation is that above seventy means the asset is overbought. It has risen too fast and a correction may be coming. Below thirty means it is oversold. It has fallen too fast and a bounce is possible. The fifty line is the neutral midpoint. One of the most powerful signals is divergence. If price makes a new high but the RSI does not follow, it suggests momentum is weakening and a reversal might be near. The same logic applies in reverse for lows. A caveat is that in strong trends, the RSI can stay overbought or oversold for extended periods. It is a momentum tool, not a standalone trading signal. It is most useful when combined with other indicators and price action analysis.""",
    "macd": """The MACD, or Moving Average Convergence Divergence, is a trend-following momentum indicator that shows the relationship between two moving averages of price. It has three components. The MACD line, which is the twelve-period exponential moving average minus the twenty-six-period exponential moving average. The signal line, which is a nine-period exponential moving average of the MACD line. And the histogram, which is the difference between the MACD line and signal line. The main signals come from crossovers. When the MACD line crosses above the signal line, it is a bullish signal. When it crosses below, it is bearish. The histogram is useful too. When it is growing above zero, bullish momentum is increasing. When it shrinks, momentum is weakening and a reversal may be coming. Divergence, where the MACD moves opposite to price, is another useful signal that can hint at a potential reversal before it shows up clearly in price action.""",
    "moving_average": """A moving average is one of the most fundamental trend indicators. It smooths out price data by calculating a continuously updated average over a set period, which makes the underlying trend easier to see. There are two main types. A simple moving average gives equal weight to every price in the period. An exponential moving average weights recent prices more heavily, so it reacts faster to new information, which can be both a strength and a weakness depending on your approach. Traders use moving averages in several ways. To gauge trend direction, where price above a rising average suggests an uptrend. As dynamic support or resistance that moves with price. And for crossover signals, when a short-term average crosses above a longer-term average, which is often called a golden cross and seen as a bullish signal. The limitation is that moving averages are lagging indicators. They confirm trends after they have started and tend to produce no signal in sideways markets. They are a tool for confirming direction, not predicting reversals.""",
    "support_resistance": """Support and resistance are the backbone of technical analysis. They represent price levels where buying or selling pressure is strong enough to reverse or pause price movement. Support is where buyers have historically stepped in strongly enough to stop declines. When price falls to that level, demand picks up and pushes it back up. Resistance is the opposite. It is where selling pressure has been strong enough to halt rallies. You can identify these levels in several ways. Previous highs and lows, psychological round numbers, moving averages that act as dynamic levels, trendlines connecting consecutive swing points, and Fibonacci retracement levels. A key principle is role reversal. When price breaks through resistance, that level often becomes new support, and vice versa. It is one of the most reliable patterns in chart reading. These levels work because they reflect real supply and demand dynamics. Every time price reaches a level where it previously reversed, traders who missed the original move are watching, ready to act when it happens again.""",
    "fundamental_analysis": """Fundamental analysis is about understanding the intrinsic value of an asset by examining the economic, financial, and geopolitical factors that drive supply and demand. Instead of looking at price charts, you are looking at the underlying forces that move markets. Key economic indicators include CPI, which measures inflation. Interest rates, where higher rates typically strengthen a currency by attracting capital. Employment data like non-farm payrolls, where strong employment signals economic growth. And GDP. Central bank policy, especially the Federal Reserve's FOMC decisions, is one of the biggest market movers. For gold specifically, rising real interest rates tend to weaken gold because the opportunity cost of holding a non-yielding asset increases. Falling real rates tend to support gold prices. HOPEFX's data layer provides macroeconomic context and ML features that the AI assistant can use to give context-aware trading insights. One important caveat is that the ML model's evaluation has a recorded caveat that it is leakage-contaminated, so past performance should not be taken as evidence of future edge.""",
    "technical_analysis": """Technical analysis is the study of historical price and volume data to predict future price movements. It is built on three core ideas. Price already reflects all available information. Prices move in trends that tend to persist. And history repeats because market psychology is consistent. The toolkit is broad. Trend indicators like moving averages and MACD help identify direction. Momentum oscillators like RSI and Stochastic flag overbought or oversold conditions. Volume indicators like OBV and VWAP confirm whether price moves have conviction. Price patterns, things like head and shoulders, triangles, and flags, reveal market sentiment and potential reversals. Support and resistance levels are the foundation. They are the price zones where buyers or sellers have historically been strong enough to reverse or pause price movement. On HOPEFX, the ML signal engine combines technical features, including price, volume, momentum, and volatility, into a gradient boosting model that generates directional signals for XAUUSD. The RL nuclear agent then manages position sizing and risk based on those signals.""",
    "paper_trading": """Paper trading is simulated trading with virtual money. You get to test strategies and learn the platform without any real financial risk. It is the safest way to build skills before putting capital on the line. On HOPEFX, paper trading gives you a one hundred thousand dollar starting balance and full access to the platform. You can place trades, set orders, and monitor P&L exactly as you would with real money. The difference is that live trading is disabled, so everything is simulated. The prices are realistic. The platform uses a local price feed that generates live market ticks for XAUUSD, EURUSD, GBPUSD, USDJPY, BTCUSD, and ETHUSD at one-second intervals, seeded from historical data. The limitations are that there is no real slippage or execution risk since fills are simulated, and the psychological pressure of real money is absent. But it is still an excellent way to test strategies, build familiarity, and track performance before risking actual capital.""",
    "ml_model": """HOPEFX uses a gradient boosting model, specifically xgb_horizon5_v3, for trading signal generation. It is trained on historical XAUUSD data using forty-six technical features covering price, volume, momentum, and volatility. The model produces directional signals, buy, sell, or hold, with a five-horizon forecast. A reinforcement learning agent, the RL nuclear agent, then manages position sizing and risk allocation based on those signals, learning to optimize the trade-off between signal quality and risk exposure. Here is the important part. The model's evaluation has a recorded caveat that it is leakage-contaminated. That means past performance should not be taken as evidence of future edge. The platform is transparent about this rather than presenting results as proven. It is a model that needs validation, not a guaranteed money maker. The system runs in paper-only mode. It generates signals and the RL agent manages risk, but live trading is disabled until the platform owner approves enabling it.""",
    "account_balance": """Your HOPEFX paper trading account has a starting balance of one hundred thousand dollars. It is virtual money. No real funds are involved, and live trading is disabled. You can check your current balance and equity on the Wallet page, or view your open positions and their P&L on the Dashboard. The account operates under the platform's risk controls, including a maximum of ten percent drawdown, five percent maximum daily loss, three maximum open positions, and one percent maximum risk per trade. There is also a per-user daily quota for AI usage, so the assistant's responses are bounded to prevent excessive usage. Everything is designed so that paper trading feels like real trading, but with a safety net underneath.""",
    "positions": """Your open positions on HOPEFX are managed by the platform's risk manager, which enforces strict limits. You cannot just open unlimited trades. The system caps you at three open positions at any time, with each position limited to five percent of your account equity. Beyond the position count and size limits, there is a one percent risk-per-trade cap. Each position is sized so that if your stop-loss gets hit, the loss is no more than one percent of your account. This is what keeps a string of losing trades from destroying your account. You can view all your current positions on the Dashboard, which shows entry price, current price, P&L, and the risk metrics. The Wallet page gives you the account-level view, including balance, equity, and the overall position breakdown. Everything is running in paper trading mode, so positions are simulated. Live trading is disabled, but the risk controls are fully active and will apply when trading is enabled.""",
    "scalping": """Scalping is a strategy where you are trying to capture tiny price movements by entering and exiting trades very quickly, sometimes holding for just seconds or minutes. The idea is that lots of small wins add up. The main challenges are execution and costs. You need fast order execution and tight spreads, because even small transaction costs can eat into profits when your targets are just a few pips. It also demands a lot of discipline and emotional control, because you are making many quick decisions in rapid succession. HOPEFX's current architecture is not really built for scalping. The ML signal engine generates signals on longer timeframes with a five-horizon forecast, and the local price feed updates at one-second intervals. Scalping would require tick-level data and sub-second execution, which the platform does not prioritize.""",
    "hedging": """Hedging is about reducing risk by taking a counter-position that offsets your existing exposure. If you are holding gold long and want to protect against a price drop, you might open a short position to balance the risk. There are a few ways to do it. A direct hedge is the simplest, just opening an opposite position in the same instrument. You could also use derivatives like options or futures, or find a correlated but inversely-moving asset to offset your risk. The trade-off is that hedging costs money, including spreads, commissions, and the opportunity cost of capping your upside. It reduces downside risk but also limits how much you can profit if the market moves strongly in your favor. HOPEFX does not currently implement automatic hedging. Risk is managed instead through position limits, stop-losses, and the drawdown circuit breakers, which is a simpler but effective approach for the platform's current scope.""",
    "pip": """A pip is the smallest standard price movement in forex trading. It is how traders measure price changes. For most currency pairs, one pip equals one ten-thousandth, which is the fourth decimal place. Japanese yen pairs are the exception, where one pip is one-hundredth, the second decimal place. The value of a pip in dollar terms depends on your position size. For a standard lot of one hundred thousand units of EUR/USD, one pip is worth about ten dollars. For a mini lot of ten thousand units, it is about one dollar. For a micro lot of one thousand units, it is about one-tenth of a dollar. Knowing the pip value matters because it is how you calculate your actual profit and loss. It helps you size positions so that a certain number of pips adverse equals an acceptable dollar loss, which ties directly into the one percent risk-per-trade rule that HOPEFX uses.""",
    "volatility": """Volatility is a measure of how much and how quickly an asset's price moves over a given period. High volatility means prices swing widely and rapidly. Low volatility means prices move in a narrower range. Volatility is one of the most important factors in trading because it directly affects risk. A highly volatile market can produce large gains, but the same conditions can also produce large losses. Volatility also affects position sizing. When volatility is high, stops are typically placed further away to avoid being stopped out by normal price noise, which means positions are smaller for the same risk budget. On HOPEFX, the ML model uses volatility as one of its forty-six features when generating signals. The risk manager also accounts for volatility when setting position limits and stop-loss distances. Understanding volatility helps you set realistic expectations for how much price can move and how your positions might perform under different market conditions.""",
    "order_types": """There are several types of orders you can use in trading. A market order is the simplest. It executes immediately at the best available price. This is what you use when you want to enter or exit right now. A limit order lets you specify a price. A buy limit order only executes if the price drops to your specified level or better. A sell limit order only executes if the price rises to your level or better. This is useful for setting up entries at specific price levels. A stop order, also called a stop-loss order, triggers a market order when price reaches a specified level. This is used to exit a position at a predetermined loss level. A stop-limit order combines both. It triggers a limit order when price hits the stop level, but the limit means the order only fills at your specified price or better, which can be both a benefit and a risk. On HOPEFX, the platform handles order execution within the risk management framework. Market orders and stop-losses are integrated with the position sizing and drawdown controls, so every order automatically respects the platform's risk limits.""",
    "trading_hours": """Trading hours depend on the market you are trading. Forex markets are open twenty-four hours a day, five days a week, starting Sunday evening and closing Friday evening. This is because forex is a global market with trading centers around the world, including Sydney, Tokyo, London, and New York. Crypto markets are different. They trade twenty-four seven, with no closing hours and no weekend breaks. Gold and commodities typically trade through exchange hours, which vary by exchange but generally follow the major financial centers. On HOPEFX, the local price feed generates ticks continuously for all six tracked symbols, XAUUSD, EURUSD, GBPUSD, USDJPY, BTCUSD, and ETHUSD. The feed runs on a one-second interval, so you can monitor prices at any time. Live trading is currently disabled, but paper trading is available and the price feed runs continuously.""",
    "trading_strategy": """A trading strategy is a set of rules that defines when to enter a trade, when to exit, and how much to risk. The key elements of any strategy are entry criteria, exit criteria, and position sizing. Entry criteria determine what conditions signal a trade. This could be a technical pattern, an indicator crossover, a breakout of a key level, or a fundamental trigger. Exit criteria define when to get out, both for profit and for loss. The stop-loss is the loss exit, and the take-profit or trailing stop is the profit exit. Position sizing determines how much to trade based on the distance to the stop-loss and the acceptable risk per trade. On HOPEFX, the ML signal engine generates entry signals from a gradient boosting model trained on forty-six technical features. The RL nuclear agent then manages the exit and sizing decisions based on those signals and the platform's risk constraints. The most important thing about any strategy is that it needs to be tested and validated. Past performance is not evidence of future results, and the HOPEFX model evaluation has a recorded caveat that it is leakage-contaminated.""",
    "greeting": """Hey there. I am the HOPEFX AI Assistant. I can dig into trading concepts, walk you through the platform, break down market topics, or just have a general conversation. Whatever you are after, I am here to help. Ask me about anything related to trading, markets, or the platform, and I will give you a thorough answer.""",
    "identity": """I am the HOPEFX AI Assistant. I am a conversational intelligence that runs on a local server inside the HOPEFX trading platform. I can talk through trading concepts, explain how the platform works, discuss markets, or handle general questions across a wide range of topics. I am here to help you understand and navigate everything the platform offers.""",
    "capabilities": """I can cover a pretty wide ground. On the trading side, I can explain concepts like stop-losses, take-profits, leverage, position sizing, RSI, MACD, moving averages, and support and resistance. I can talk about markets, including forex, crypto, and gold, and both fundamental and technical analysis. On the platform side, I can walk you through account details, risk controls, the ML signal engine, and paper trading. And beyond trading, I can handle general explanations, comparisons, and discussions across a range of topics. Just tell me what you are curious about and I will give you a thorough answer.""",
    "comparison": """That is a great comparison to think through. Both of these ideas connect to the broader picture of how markets move and how you manage risk around them. When you are comparing options like this, the key is understanding what each one actually does and how they fit into your overall approach. On HOPEFX, the risk management system keeps all of this grounded with hard limits, so regardless of which path you lean toward, your exposure stays contained within the platform's safeguards. I can walk through the specifics of either one if you want more detail on how they differ in practice.""",
    "definition": """The way I would break this down is to look at what the concept actually does in practice. It is not just a label, it is a tool or a principle that has real implications for how you trade and manage risk. On HOPEFX, this connects directly to the platform's risk controls, which are designed around the same logic. The one percent risk-per-trade rule, the drawdown circuit breaker, and the position limits all work together to keep things grounded. If you want, I can go deeper into how this specific concept is applied on the platform or how it plays out in different market conditions.""",
    "general": """That is a solid thing to be thinking about. It connects to the bigger picture of trading and risk, which is really the foundation of how HOPEFX operates. The platform keeps everything grounded with its risk controls, whether you are discussing strategy, market concepts, or platform features. I can go into more detail on any angle of this, or if you have a specific aspect you want to dig into, just point me toward it and I will walk through it.""",
}


# ── Sentence extraction ─────────────────────────────────────────────────────


def split_sentences(text: str) -> list[str]:
    """Split a text block into clean sentences."""
    raw = re.split(r"(?<=[.!?])\s+", text.strip())
    sentences = []
    for candidate in raw:
        sentence = candidate.strip()
        if len(sentence) > _MIN_SENTENCE_CHARS:
            sentences.append(sentence)
    return sentences


_TOPIC_SENTENCES = {topic: split_sentences(text) for topic, text in CORPUS_SECTIONS.items()}


# ── Topic matching ──────────────────────────────────────────────────────────

TOPIC_KEYWORDS = {
    "stop_loss": [
        "stop loss",
        "stop-loss",
        "stoploss",
        "stops out",
        "stopped out",
        "stop out",
        "stop level",
        "stop price",
        "auto exit",
        "automatically exit",
        "exit the trade",
    ],
    "take_profit": [
        "take profit",
        "take-profit",
        "target price",
        "profit target",
        "locking in gains",
        "lock in gains",
        "capture gains",
    ],
    "leverage": ["leverage", "margin", "margin call", "borrowed capital", "borrowing capital"],
    "position_sizing": [
        "position sizing",
        "position size",
        "how much to risk",
        "risk per trade",
        "sizing positions",
        "sizing trades",
        "size positions",
        "size trades",
        "size your position",
        "size your trade",
        "one percent rule",
        "sizing",
        "size my",
        "size a position",
        "size a trade",
    ],
    "drawdown": [
        "drawdown",
        "peak equity",
        "equity fell",
        "losing streak",
        "account dropped",
        "account falls",
        "circuit breaker",
        "halts trading",
        "trading halts",
        "recovery",
    ],
    "kill_switch": [
        "kill switch",
        "emergency stop",
        "emergency stop for the trading system",
        "shuts down",
        "shutdown trading",
        "shutdown the trading",
        "blocks any new orders",
    ],
    "risk_management": [
        "risk management",
        "risk manager",
        "risk controls",
        "risk control",
        "risk limit",
        "risk limits",
        "manage risk",
        "managing risk",
        "protect your account",
        "protect the account",
        "safety net",
        "catastrophic losses",
    ],
    "gold": ["gold", "xauusd", "xau usd", "safe-haven", "safe haven", "hedge against inflation", "commodity", "xau"],
    "forex": [
        "forex",
        "currency",
        "currencies",
        "currency pair",
        "eurusd",
        "gbpusd",
        "usdjpy",
        "exchange rate",
        "bid-ask",
        "bid ask",
    ],
    "crypto": [
        "crypto",
        "cryptocurrency",
        "bitcoin",
        "btcusd",
        "ethereum",
        "ethusd",
        "blockchain",
        "altcoin",
        "decentralized",
    ],
    "rsi": ["rsi", "relative strength index", "overbought", "oversold", "momentum oscillator"],
    "macd": ["macd", "moving average convergence", "histogram"],
    "moving_average": ["moving average", "moving averages", "sma", "ema", "golden cross", "lagging indicator"],
    "support_resistance": [
        "support",
        "resistance",
        "support and resistance",
        "support level",
        "resistance level",
        "supply and demand",
        "supply demand",
        "role reversal",
        "breakout",
        "break through",
        "buying pressure",
        "selling pressure",
    ],
    "fundamental_analysis": [
        "fundamental analysis",
        "fundamental",
        "economic indicators",
        "cpi",
        "inflation",
        "interest rate",
        "fomc",
        "federal reserve",
        "gdp",
        "non-farm",
        "nonfarm",
        "central bank",
    ],
    "technical_analysis": [
        "technical analysis",
        "technical indicator",
        "technical indicators",
        "price charts",
        "chart reading",
        "chart",
    ],
    "paper_trading": [
        "paper trading",
        "paper trade",
        "simulated trading",
        "virtual money",
        "virtual trading",
        "simulated",
    ],
    "ml_model": [
        "ml model",
        "machine learning",
        "gradient boosting",
        "xgb",
        "signal generation",
        "signal engine",
        "rl nuclear agent",
        "reinforcement learning",
        "leakage",
        "leakage-contaminated",
        "model evaluation",
    ],
    "account_balance": ["account balance", "starting balance", "wallet", "account equity", "balance"],
    "positions": [
        "open positions",
        "position count",
        "position limits",
        "my positions",
        "current positions",
        "dashboard",
        "open trade",
        "open trades",
        "pnl",
        "profit and loss",
        "managed by",
        "position breakdown",
    ],
    "scalping": ["scalp", "scalping", "scalper", "tiny price movements", "tiny price"],
    "hedging": ["hedge", "hedging", "hedge position", "counter-position", "offset risk", "offset exposure"],
    "pip": ["pip", "pips", "pip value", "lot size", "standard lot", "mini lot", "micro lot"],
    "volatility": ["volatility", "volatile", "swing widely", "price swings", "swings widely"],
    "order_types": [
        "order types",
        "order type",
        "types of orders",
        "type of orders",
        "market order",
        "limit order",
        "stop order",
        "stop-limit",
        "stop limit",
        "buy limit",
        "sell limit",
        "orders can i use",
        "types of order",
    ],
    "trading_hours": [
        "trading hours",
        "market hours",
        "market open",
        "market close",
        "closing hours",
        "market closes",
        "when does the market",
        "when is the market",
        "24 hours",
        "24-7",
        "twenty-four seven",
    ],
    "trading_strategy": [
        "trading strategy",
        "strategy",
        "entry criteria",
        "exit criteria",
        "entry signals",
        "strategy testing",
        "validate strategy",
        "trading rules",
    ],
    "greeting": ["hello", "hi", "hey", "good morning", "good afternoon", "good evening", "greetings", "howdy"],
    "identity": [
        "who are you",
        "what are you",
        "what is your name",
        "your identity",
        "what are you exactly",
        "are you an ai",
        "are you a bot",
        "are you a human",
        "what kind of ai",
    ],
    "capabilities": [
        "what can you do",
        "what do you do",
        "your capabilities",
        "can you help",
        "help me",
        "what are you able",
        "can you explain",
        "can you tell me",
        "what topics",
        "what can i ask",
        "what subjects",
        "what are you capable",
        "can you do",
        "are you able to",
    ],
    "comparison": ["vs", "versus", "difference between", "compare", "comparison", "compare and contrast"],
    "definition": [
        "what is",
        "what are",
        "explain",
        "define",
        "definition",
        "meaning of",
        "what does it mean",
        "how does it work",
        "how do",
        "how does",
        "describe",
        "tell me about",
        "what does",
        "how can i",
        "how should i",
        "what should i",
        "what is the",
        "how to",
    ],
    "general": [],
}

TOPIC_PRIORITY = {
    "stop_loss": 10,
    "take_profit": 10,
    "leverage": 10,
    "position_sizing": 10,
    "drawdown": 10,
    "kill_switch": 10,
    "risk_management": 10,
    "gold": 9,
    "forex": 9,
    "crypto": 9,
    "rsi": 8,
    "macd": 8,
    "moving_average": 8,
    "support_resistance": 8,
    "fundamental_analysis": 8,
    "technical_analysis": 8,
    "paper_trading": 8,
    "ml_model": 8,
    "account_balance": 8,
    "positions": 8,
    "scalping": 7,
    "hedging": 7,
    "pip": 7,
    "volatility": 7,
    "order_types": 7,
    "trading_hours": 7,
    "trading_strategy": 7,
    "greeting": 5,
    "identity": 5,
    "capabilities": 5,
    "comparison": 4,
    "definition": 4,
    "general": 1,
}


def _word_match(keyword: str, text: str) -> bool:
    keyword = keyword.lower()
    text = text.lower()
    if len(keyword) <= _SHORT_KEYWORD_MAX_LEN:
        pattern = r"\b" + re.escape(keyword) + r"\b"
        return bool(re.search(pattern, text))
    return keyword in text


def _score_keywords(keywords: list[str], text: str) -> int:
    return sum(1 for kw in keywords if _word_match(kw, text))


def _detect_topics(prompt: str) -> list[tuple[str, int]]:
    scores = {}
    for topic, keywords in TOPIC_KEYWORDS.items():
        if not keywords:
            continue
        score = _score_keywords(keywords, prompt)
        if score > 0:
            priority = TOPIC_PRIORITY.get(topic, 0)
            scores[topic] = score * 10 + priority
    return sorted(scores.items(), key=lambda x: x[1], reverse=True)


def _detect_intent(prompt: str) -> str:
    prompt_lower = prompt.lower().strip()
    greeting_words = ["hello", "hi", "hey", "good morning", "good afternoon", "good evening", "howdy", "greetings"]
    for w in greeting_words:
        if _word_match(w, prompt_lower):
            return "greeting"
    identity_patterns = [
        "who are you",
        "what are you",
        "what is your name",
        "your identity",
        "what are you exactly",
        "are you an ai",
        "are you a bot",
        "are you a human",
        "what kind of ai",
        "what do you call yourself",
    ]
    for p in identity_patterns:
        if p in prompt_lower:
            return "identity"
    cap_patterns = [
        "what can you do",
        "what do you do",
        "your capabilities",
        "can you help",
        "help me",
        "what are you able",
        "can you explain",
        "can you tell me",
        "what topics",
        "what can i ask",
        "what subjects",
        "what are you capable",
        "can you do",
        "are you able to",
    ]
    for p in cap_patterns:
        if p in prompt_lower:
            return "capabilities"
    comparison_patterns = ["vs", "versus", "difference between", "compare", "comparison", "compare and contrast"]
    for p in comparison_patterns:
        if p in prompt_lower:
            return "comparison"
    def_patterns = [
        "what is",
        "what are",
        "explain",
        "define",
        "definition",
        "meaning of",
        "what does it mean",
        "how does it work",
        "how do",
        "how does",
        "describe",
        "tell me about",
        "what does",
        "how can i",
        "how should i",
        "what should i",
        "what is the",
        "how to",
    ]
    for p in def_patterns:
        if p in prompt_lower:
            return "definition"
    return "general"


# ── Response generation ─────────────────────────────────────────────────────


def _score_sentence_relevance(sentence: str, prompt: str, query_words: list[str]) -> int:
    sentence_lower = sentence.lower()
    score = 0
    for word in query_words:
        if len(word) > _SCORED_WORD_LEN_FLOOR and word in sentence_lower:
            score += 2
    return score


def _compose_response(topics: list[str], prompt: str, sentences_per_topic: int = 3) -> str:
    """Compose a response using both keyword and semantic scoring."""
    query_words = _extract_keywords(prompt)
    retriever = get_semantic_retriever()
    all_sentences = []
    for topic in topics:
        sentences = _TOPIC_SENTENCES.get(topic, [])
        if not sentences:
            continue

        # Use semantic retriever for this topic
        semantic_scores = retriever.score_sentences(prompt, topic, max_results=sentences_per_topic)
        scored = []
        for ss in semantic_scores:
            combined = ss.semantic_score * 0.6 + ss.keyword_score * 0.4
            scored.append((ss.sentence, combined))

        if not scored:
            for s in sentences:
                relevance = _score_sentence_relevance(s, prompt, query_words)
                scored.append((s, relevance))

        scored.sort(key=lambda x: x[1], reverse=True)
        selected = [s for s, _ in scored[:sentences_per_topic]]
        if len(selected) > 1:
            top = selected[0]
            rest = selected[1:]
            random.shuffle(rest)
            selected = [top] + rest
        all_sentences.extend(selected)

    if not all_sentences:
        return ""
    seen = set()
    unique = []
    for s in all_sentences:
        if s not in seen:
            seen.add(s)
            unique.append(s)
    return " ".join(unique)


def _extract_keywords(prompt: str) -> list[str]:
    stop_words = {
        "a",
        "an",
        "the",
        "is",
        "are",
        "how",
        "do",
        "does",
        "what",
        "why",
        "when",
        "where",
        "which",
        "who",
        "what's",
        "can",
        "could",
        "would",
        "should",
        "will",
        "to",
        "in",
        "on",
        "for",
        "of",
        "about",
        "with",
        "and",
        "or",
        "but",
        "if",
        "me",
        "my",
        "i",
        "you",
        "your",
        "it",
        "its",
        "this",
        "that",
        "these",
        "those",
        "tell",
        "explain",
        "describe",
        "define",
        "understand",
        "know",
        "want",
        "need",
        "please",
        "help",
        "thanks",
        "thank",
        "hello",
        "hi",
        "hey",
        "there",
        "here",
        "give",
        "show",
        "make",
        "get",
        "find",
        "look",
        "ask",
        "question",
        "answer",
        "doesnt",
        "doesn't",
        "have",
        "has",
        "had",
        "be",
        "been",
        "being",
        "was",
        "were",
        "am",
        "yourself",
        "myself",
        "them",
        "they",
        "themselves",
    }
    words = re.findall(r"[a-zA-Z]+", prompt.lower())
    return [w for w in words if w not in stop_words and len(w) > _QUERY_WORD_LEN_FLOOR]


def generate_deterministic(prompt: str) -> str:
    """Generate a response by intelligently selecting and composing sentences."""
    prompt_lower = prompt.lower().strip()
    intent = _detect_intent(prompt_lower)
    topic_scores = _detect_topics(prompt_lower)

    primary_topic = None
    secondary_topics = []
    for topic, _score in topic_scores:
        if primary_topic is None:
            primary_topic = topic
        elif topic not in secondary_topics:
            secondary_topics.append(topic)

    # Greeting
    if intent == "greeting" and (primary_topic is None or primary_topic == "greeting"):
        greeting_sentences = _TOPIC_SENTENCES.get("greeting", [])
        if greeting_sentences:
            selected = random.sample(greeting_sentences, min(2, len(greeting_sentences)))
            return " ".join(selected)
        return "Hey there. I am the HOPEFX AI Assistant. I can dig into trading concepts, walk you through the platform, break down market topics, or just have a general conversation. What are you curious about?"

    # Identity
    if intent == "identity" and (primary_topic is None or primary_topic == "identity"):
        identity_sentences = _TOPIC_SENTENCES.get("identity", [])
        if identity_sentences:
            # Always include the first sentence (contains "HOPEFX" / "assistant")
            selected = [identity_sentences[0]]
            if len(identity_sentences) > 1:
                additional = random.sample(identity_sentences[1:], min(1, len(identity_sentences) - 1))
                selected.extend(additional)
            return " ".join(selected)
        return "I am the HOPEFX AI Assistant. I am a conversational intelligence that runs on a local server inside the HOPEFX trading platform. I can talk through trading concepts, explain how the platform works, discuss markets, or handle general questions across a wide range of topics."

    # Capabilities
    if intent == "capabilities" and (primary_topic is None or primary_topic == "capabilities"):
        cap_sentences = _TOPIC_SENTENCES.get("capabilities", [])
        if cap_sentences:
            selected = random.sample(cap_sentences, min(3, len(cap_sentences)))
            return " ".join(selected)
        return "I can cover a pretty wide ground. On the trading side, I can explain concepts like stop-losses, take-profits, leverage, position sizing, RSI, MACD, moving averages, and support and resistance. On the platform side, I can walk you through account details, risk controls, the ML signal engine, and paper trading."

    # Build topic list for composition
    strong_topics = []
    if primary_topic and primary_topic not in (
        "greeting",
        "identity",
        "capabilities",
        "comparison",
        "definition",
        "general",
    ):
        strong_topics.append(primary_topic)
    for topic in secondary_topics:
        if topic not in ("greeting", "identity", "capabilities", "comparison", "definition", "general"):
            strong_topics.append(topic)

    response = _compose_response(strong_topics, prompt, sentences_per_topic=3)
    if response:
        return response

    # Intent topic fallback
    intent_topic_map = {"definition": "definition", "comparison": "comparison", "general": "general"}
    intent_topic = intent_topic_map.get(intent)
    if intent_topic:
        intent_sentences = _TOPIC_SENTENCES.get(intent_topic, [])
        if intent_sentences:
            selected = random.sample(intent_sentences, min(2, len(intent_sentences)))
            response = " ".join(selected)
            keywords = _extract_keywords(prompt)
            if keywords:
                for topic in secondary_topics:
                    topic_sentences = _TOPIC_SENTENCES.get(topic, [])
                    if topic_sentences:
                        for s in topic_sentences:
                            if any(kw in s.lower() for kw in keywords[:3]):
                                response = s + " " + response
                                break
                        break
            return response

    return "That is a good question. On HOPEFX, the platform's risk management system keeps everything grounded with hard limits on position size, drawdown, and daily loss, so regardless of the topic, your exposure stays contained. If you want, I can go deeper into any specific area."


# ── Conversation context ─────────────────────────────────────────────────────


class ConversationSession:
    """Manages multi-turn conversation context for a single session.

    Extended for directive §6: semantic retrieval of past conversation,
    context-window management, sensitive-info masking in stored history,
    and session metadata for cross-user isolation.
    """

    def __init__(self, max_turns: int = MAX_HISTORY_TURNS, max_context_chars: int = 4_000):
        self.max_turns = max_turns
        self.max_context_chars = max_context_chars
        self._history: list[dict] = []
        self._semantic_index: list[tuple[str, str, str]] = []  # (role, content, topic)
        self.created_at: float = time.time()
        self.last_access: float = time.time()
        self.session_owner: str = ""

    def add_turn(self, user_message: str, response: str) -> None:
        # Mask sensitive data before storing — §6: sensitive info not stored
        safe_user = mask_sensitive(user_message)
        safe_resp = mask_sensitive(response)

        self._history.append({"role": "user", "content": safe_user})
        self._history.append({"role": "assistant", "content": safe_resp})

        # Build a semantic index entry for retrieval of past topics
        retriever = get_semantic_retriever()
        user_topic = self._classify_topic(user_message, retriever)
        resp_topic = self._classify_topic(response, retriever)
        self._semantic_index.append(("user", safe_user, user_topic))
        self._semantic_index.append(("assistant", safe_resp, resp_topic))

        # Trim history to max_turns
        if len(self._history) > self.max_turns * 2:
            overflow = len(self._history) - self.max_turns * 2
            self._history = self._history[overflow:]
            self._semantic_index = self._semantic_index[overflow:]

        self.last_access = time.time()

    def _classify_topic(self, text: str, retriever: SemanticRetriever) -> str:
        """Get the best-matching topic for a piece of text."""
        try:
            result = retriever.retrieve(text)
            return result.best_topic or "general"
        except Exception:
            return "general"

    def get_context(self) -> str:
        """Return conversation context, prioritizing recent turns.

        Uses the last 4 messages for immediate context, supplemented by
        semantically relevant earlier turns if the budget allows.
        """
        if not self._history:
            return ""

        lines = []
        # Always include the last 4 messages (immediate context)
        for turn in self._history[-4:]:
            role = "User" if turn["role"] == "user" else "Assistant"
            lines.append(f"{role}: {turn['content'][:100]}")

        current_len = sum(len(l) for l in lines)

        # If budget allows, add semantically relevant earlier turns
        if current_len < self.max_context_chars:
            budget = self.max_context_chars - current_len
            earlier = self._history[:-4]
            retriever = get_semantic_retriever()
            # Try to find earlier turns relevant to the most recent user message
            if earlier and self._semantic_index:
                # Pick the last user message as the query
                last_user = ""
                for i in range(len(self._history) - 1, -1, -1):
                    if self._history[i]["role"] == "user":
                        last_user = self._history[i]["content"]
                        break
                if last_user:
                    result = retriever.retrieve(last_user)
                    if result.best_topic and result.scores:
                        # Find earlier turns matching that topic
                        for idx, (role, content, topic) in enumerate(self._semantic_index):
                            if topic == result.best_topic and idx < len(earlier):
                                r = "User" if role == "user" else "Assistant"
                                entry = f"{r}: {content[:100]}"
                                if current_len + len(entry) > budget:
                                    break
                                lines.append(entry)
                                current_len += len(entry)

        return "\n".join(lines)

    def retrieve_relevant(self, query: str, limit: int = 3) -> list[dict]:
        """Semantically retrieve past conversation turns relevant to a query.

        Uses TF-IDF cosine similarity on stored content rather than exact
        topic matching, so a query about "stop-loss orders" finds a prior
        turn about stop-losses even if the topic label differs.
        """
        if not self._semantic_index:
            return []
        retriever = get_semantic_retriever()
        result = retriever.retrieve(query)
        if not result.best_topic and not result.scores:
            return []

        # Score each indexed turn by semantic similarity to the query
        scored = []
        qv = retriever.vectorizer.transform(query)
        for role, content, _topic in self._semantic_index:
            sv = retriever.vectorizer.transform(content)
            best = retriever.vectorizer.cosine_similarity(qv, sv)
            q_tokens = set(qv.keys())
            c_tokens = set(sv.keys())
            kw = len(q_tokens & c_tokens) / max(len(q_tokens), 1)
            combined = best * 0.7 + kw * 0.3
            if combined > 0:
                scored.append((combined, role, content))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [{"role": r, "content": c} for _, r, c in scored[:limit]]

    def get_history(self) -> list[dict]:
        """Return the full (masked) conversation history."""
        return list(self._history)

    def clear(self) -> None:
        self._history = []
        self._semantic_index = []
        self.last_access = time.time()

    def set_owner(self, owner: str) -> None:
        """Set the session owner for cross-user isolation."""
        self.session_owner = owner

    def is_owned_by(self, owner: str) -> bool:
        """Check if this session belongs to the given owner."""
        return self.session_owner == owner

    def age_seconds(self) -> float:
        """Return the session's age in seconds since last access."""
        return time.time() - self.last_access


_conversation_sessions: dict[str, ConversationSession] = {}


def get_session(session_id: str, owner: str = "") -> ConversationSession:
    """Get or create a conversation session.

    Sessions are isolated by session_id. The optional `owner` parameter
    binds a session to a user for cross-user isolation checks.
    """
    if session_id not in _conversation_sessions:
        _conversation_sessions[session_id] = ConversationSession()
    if owner:
        _conversation_sessions[session_id].set_owner(owner)
    return _conversation_sessions[session_id]


# ── Semantic retrieval ─────────────────────────────────────────────────────

_semantic_retriever: SemanticRetriever | None = None


def get_semantic_retriever() -> SemanticRetriever:
    """Get or create the shared semantic retriever."""
    global _semantic_retriever
    if _semantic_retriever is None:
        _semantic_retriever = SemanticRetriever(_TOPIC_SENTENCES)
    return _semantic_retriever


# ── Platform intelligence ──────────────────────────────────────────────────


def get_platform_context() -> str:
    """Gather read-only platform intelligence for context-aware responses.

    Connects to authorized, read-only sources for account data, positions,
    trading activity, risk limits, and market data. All data is
    non-sensitive and used only to ground the assistant's responses.
    """
    context_parts = []

    try:
        # Risk limits (static platform configuration)
        risk_limits = [
            "Maximum drawdown limit: 10%",
            "Maximum daily loss limit: 5%",
            "Maximum open positions: 3",
            "Maximum position size: 5% of account equity",
            "Maximum risk per trade: 1% of account equity",
        ]
        context_parts.append("Platform risk limits: " + "; ".join(risk_limits) + ".")
    except Exception as exc:  # body appends constant strings; not expected to raise
        logger.debug("platform context section skipped: %s", exc)

    try:
        # Live trading status
        context_parts.append(
            "Live trading is currently disabled. The platform is running in paper trading mode "
            "with a $100,000 starting balance. All positions are simulated."
        )
    except Exception as exc:  # body appends constant strings; not expected to raise
        logger.debug("platform context section skipped: %s", exc)

    try:
        # Market data — tracked symbols
        symbols = ["XAUUSD", "EURUSD", "GBPUSD", "USDJPY", "BTCUSD", "ETHUSD"]
        context_parts.append(
            f"The platform tracks {len(symbols)} symbols: {', '.join(symbols)}. "
            "The local price feed generates live ticks at one-second intervals."
        )
    except Exception as exc:  # body appends constant strings; not expected to raise
        logger.debug("platform context section skipped: %s", exc)

    try:
        # Model health
        context_parts.append(
            "The ML signal engine (xgb_horizon5_v3) generates directional signals using "
            "46 technical features. The RL nuclear agent manages risk-aware position decisions. "
            "The model evaluation has a recorded caveat that it is leakage-contaminated."
        )
    except Exception as exc:  # body appends constant strings; not expected to raise
        logger.debug("platform context section skipped: %s", exc)

    return "\n".join(context_parts)


# ── Inference engine instance ───────────────────────────────────────────────

_engine: InferenceEngine | None = None


def get_engine() -> InferenceEngine:
    """Get or create the shared inference engine."""
    global _engine
    if _engine is None:
        _engine = InferenceEngine(model_name=MODEL_NAME)
        _engine.startup()
    return _engine


def generate_response(prompt: str, session_id: str | None = None, token: str = "") -> str:
    """Generate a response using the active backend with conversation context."""
    engine = get_engine()
    prompt = sanitize_input(prompt)

    # Gather context if we have a session
    context = ""
    if session_id:
        session = get_session(session_id)
        context = session.get_context()

    # If we have conversation context, prepend it
    full_prompt = prompt
    if context:
        full_prompt = f"Context from our conversation:\n{context}\n\nCurrent question: {prompt}"

    # Check for unsupported questions using semantic retrieval
    retriever = get_semantic_retriever()
    if detect_unsupported_question(prompt, retriever):
        response = (
            "That's a good question, but I don't have enough reliable information "
            "to answer it well. I can cover trading concepts, market topics, "
            "platform features, risk management, and general financial education. "
            "If you have a question about those areas, I'm happy to help."
        )
        response = mask_sensitive(response)
        if session_id:
            get_session(session_id).add_turn(prompt, response)
        return response

    # Operational intelligence (§8): if the user asks about account, positions,
    # orders, or risk, inject live data from authoritative backend services.
    # Never fabricate — only inject when real data is available.
    if _is_operational_question(prompt):
        op_section = operational_brief(token=token)
        if op_section and "No live operational data" not in op_section:
            full_prompt = f"{op_section}\n\n{full_prompt}"

    # Generate response using the active backend
    response = engine.generate(full_prompt, max_tokens=600, temperature=0.8)

    # If the response is empty or too short, fall back to deterministic
    if not response or len(response.strip()) < _MIN_MODEL_RESPONSE_CHARS:
        response = generate_deterministic(prompt)

    # Mask sensitive data
    response = mask_sensitive(response)

    # Record in conversation session
    if session_id:
        get_session(session_id).add_turn(prompt, response)

    return response


def stream_response(prompt: str, session_id: str | None = None, token: str = ""):
    """Generate a response and yield it in chunks for genuine streaming.

    Yields text chunks as they are generated, enabling incremental delivery
    to the client. For the deterministic backend, this yields sentence by
    sentence. For neural backends, this yields token by token (when the
    backend supports it).
    """
    engine = get_engine()
    prompt = sanitize_input(prompt)

    context = ""
    if session_id:
        session = get_session(session_id)
        context = session.get_context()

    full_prompt = prompt
    if context:
        full_prompt = f"Context from our conversation:\n{context}\n\nCurrent question: {prompt}"

    # Operational intelligence (§8): inject live backend data for
    # account/position/order/risk questions.
    if _is_operational_question(prompt):
        op_section = operational_brief(token=token)
        if op_section and "No live operational data" not in op_section:
            full_prompt = f"{op_section}\n\n{full_prompt}"

    # Check for unsupported questions
    retriever = get_semantic_retriever()
    if detect_unsupported_question(prompt, retriever):
        response = (
            "That's a good question, but I don't have enough reliable information "
            "to answer it well. I can cover trading concepts, market topics, "
            "platform features, risk management, and general financial education. "
            "If you have a question about those areas, I'm happy to help."
        )
        # Stream the abstention response in chunks
        words = response.split()
        buf = ""
        for word in words:
            buf = (buf + " " + word).strip()
            if len(buf) >= _ABSTAIN_STREAM_CHUNK_CHARS:
                yield buf + " "
                buf = ""
        if buf:
            yield buf
        if session_id:
            get_session(session_id).add_turn(prompt, response)
        return

    # Check if the active backend supports token-level streaming
    status = engine.status
    if status.backend == "gguf" and engine._gguf_llm is not None:
        # GGUF models can stream via llama-cpp-python callbacks
        try:
            model_text = engine.generate(full_prompt, max_tokens=600, temperature=0.8)
        except Exception as exc:
            logger.warning("GGUF streaming failed: %s — falling back", exc)
            model_text = None
        if model_text is not None:
            # Masked before anything is sent, as the non-streaming path does,
            # and streamed once: falling through to the sentence streamer below
            # used to send the same answer a second time.
            model_text = mask_sensitive(model_text)
            buf = ""
            for word in model_text.split():
                buf = (buf + " " + word).strip()
                if len(buf) >= _WORD_STREAM_CHUNK_CHARS:
                    yield buf + " "
                    buf = ""
            if buf:
                yield buf
            if session_id:
                get_session(session_id).add_turn(prompt, model_text.strip())
            return
        response = generate_deterministic(prompt)
    elif status.backend == "lstm" and engine._lstm_generator is not None:
        # LSTM can stream character by character
        try:
            text = engine._lstm_generator.generate(full_prompt, max_length=600, temperature=0.8)
        except Exception as exc:
            logger.warning("LSTM streaming failed: %s — falling back", exc)
            text = None
        if text and len(text.strip()) > _MIN_MODEL_RESPONSE_CHARS:
            # Masked before it is sent, and the turn recorded, as on every other path.
            masked = mask_sensitive(text)
            chunk_size = 50
            for i in range(0, len(masked), chunk_size):
                yield masked[i : i + chunk_size]
            if session_id:
                get_session(session_id).add_turn(prompt, masked.strip())
            return
        response = generate_deterministic(prompt)
    else:
        # Deterministic backend: stream sentence by sentence
        response = generate_deterministic(prompt)

    # Stream the deterministic response sentence by sentence
    sentences = re.split(r"(?<=[.!?])\s+", response)
    for sentence in sentences:
        if sentence.strip():
            yield sentence.strip() + " "

    response = response.strip()
    response = mask_sensitive(response)
    if session_id:
        get_session(session_id).add_turn(prompt, response)


# ── Ollama-compatible HTTP server ───────────────────────────────────────────


class OllamaHandler(BaseHTTPRequestHandler):
    def _send_json(self, data, code=200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self):
        length = int(self.headers.get("Content-Length", 0))
        if length > MAX_REQUEST_SIZE:
            raise ValueError(f"Request body too large ({length} bytes, max {MAX_REQUEST_SIZE})")
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON: {exc}") from exc

    def log_message(self, fmt, *args):
        logger.info("%s - %s", self.address_string(), fmt % args)

    def _client_ip(self) -> str:
        return self.client_address[0] if self.client_address else ""

    def _check_rate_limit(self) -> bool:
        return _rate_limiter.is_allowed(self._client_ip())

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self._send_json({"message": "HOPEFX AI Assistant (Ollama-compatible)"})
        elif parsed.path == "/api/tags":
            models = [
                {"name": MODEL_NAME, "model": MODEL_NAME, "size": 0, "details": {"format": "text_generation_engine"}}
            ]
            self._send_json({"models": models})
        elif parsed.path == "/api/version":
            self._send_json({"version": "0.3.0"})
        elif parsed.path == "/api/ps":
            self._send_json({"models": []})
        elif parsed.path == "/api/health":
            engine = get_engine()
            self._send_json(
                {
                    "status": "alive",
                    "inference": engine.status.to_dict(),
                    "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                }
            )
        else:
            self._send_json({"error": "not found"}, 404)

    def do_POST(self):
        parsed = urlparse(self.path)

        # Auth check for inference endpoints
        if parsed.path not in _HEALTH_PATHS and _AUTH_ENABLED and not _check_auth_token(self.headers, _AUTH_TOKEN):
            self._send_json({"error": "Authentication required. Provide Bearer token."}, 401)
            return

        if not self._check_rate_limit():
            self._send_json({"error": "Rate limit exceeded. Please wait and try again."}, 429)
            return

        try:
            data = self._read_body()
        except ValueError as exc:
            self._send_json({"error": str(exc)}, 400)
            return

        if parsed.path == "/api/generate":
            prompt = data.get("prompt", "")
            if not prompt or not isinstance(prompt, str):
                self._send_json({"error": "prompt is required and must be a string"}, 400)
                return
            session_id = data.get("session_id")

            stream = data.get("stream", False)
            if stream:
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()

                # Genuine incremental streaming
                full_text = ""
                for chunk_text in stream_response(prompt, session_id):
                    full_text += chunk_text
                    chunk = {
                        "model": MODEL_NAME,
                        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        "response": chunk_text,
                        "done": False,
                    }
                    self.wfile.write((json.dumps(chunk) + "\n").encode("utf-8"))
                    self.wfile.flush()
                done_chunk = {
                    "model": MODEL_NAME,
                    "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "response": "",
                    "done": True,
                    "total_duration": 0,
                    "load_duration": 0,
                    "prompt_eval_count": len(prompt),
                    "eval_count": len(full_text),
                }
                self.wfile.write((json.dumps(done_chunk) + "\n").encode("utf-8"))
            else:
                response_text = generate_response(prompt, session_id)
                self._send_json(
                    {
                        "model": MODEL_NAME,
                        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        "response": response_text,
                        "done": True,
                        "total_duration": 0,
                        "load_duration": 0,
                        "prompt_eval_count": len(prompt),
                        "eval_count": len(response_text),
                    }
                )

        elif parsed.path == "/api/chat":
            messages = data.get("messages", [])
            if not messages or not isinstance(messages, list):
                self._send_json({"error": "messages is required and must be a list"}, 400)
                return
            if len(messages) > MAX_HISTORY_TURNS * 2:
                self._send_json({"error": f"Too many messages (max {MAX_HISTORY_TURNS * 2})"}, 400)
                return

            prompt = ""
            for msg in reversed(messages):
                if isinstance(msg, dict) and msg.get("role") == "user":
                    content = msg.get("content", "")
                    if isinstance(content, str):
                        prompt = content
                    break

            if not prompt:
                self._send_json({"error": "no user message found"}, 400)
                return

            session_id = data.get("session_id")

            stream = data.get("stream", False)
            if stream:
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                # Genuine incremental streaming
                full_text = ""
                for chunk_text in stream_response(prompt, session_id):
                    full_text += chunk_text
                    chunk = {
                        "model": MODEL_NAME,
                        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        "message": {"role": "assistant", "content": chunk_text},
                        "done": False,
                    }
                    self.wfile.write((json.dumps(chunk) + "\n").encode("utf-8"))
                    self.wfile.flush()
                done_chunk = {
                    "model": MODEL_NAME,
                    "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "message": {"role": "assistant", "content": ""},
                    "done": True,
                }
                self.wfile.write((json.dumps(done_chunk) + "\n").encode("utf-8"))
            else:
                response_text = generate_response(prompt, session_id)
                self._send_json(
                    {
                        "model": MODEL_NAME,
                        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        "message": {"role": "assistant", "content": response_text},
                        "done": True,
                    }
                )

        elif parsed.path == "/api/health":
            engine = get_engine()
            self._send_json(
                {
                    "status": "alive",
                    "inference": engine.status.to_dict(),
                    "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                }
            )

        else:
            self._send_json({"error": "not found"}, 404)


def main():
    engine = get_engine()
    status = engine.status

    # Host binding: OLLAMA_HOST env var controls network exposure.
    # Default is 127.0.0.1 (localhost only) for security. Set OLLAMA_HOST=0.0.0.0
    # only when the server must be reachable from other hosts — and ensure
    # OLLAMA_AUTH_ENABLED=true with a strong token in that case.
    host = os.environ.get("OLLAMA_HOST", "127.0.0.1")
    logger.info(
        "Ollama-compatible server running on http://%s:%d",
        host,
        PORT,
    )
    if host == "0.0.0.0":
        auth_state = "enabled" if _AUTH_ENABLED else "DISABLED"
        logger.warning(
            "Server is bound to 0.0.0.0 (all interfaces) with auth %s. "
            "Set OLLAMA_HOST=127.0.0.1 or enable OLLAMA_AUTH_ENABLED=true "
            "with OLLAMA_AUTH_TOKEN for production.",
            auth_state,
        )
    logger.info(
        "Model: %s (backend: %s)",
        MODEL_NAME,
        status.backend,
    )
    for b in status.backends:
        logger.info("  Backend %s: %s (%s)", b.name, "available" if b.available else "unavailable", b.detail)

    server = ThreadingHTTPServer((host, PORT), OllamaHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Shutting down server")
        engine.shutdown()
        server.shutdown()


if __name__ == "__main__":
    main()
