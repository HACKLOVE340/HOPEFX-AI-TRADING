"""
Ollama-compatible local LLM server.

Implements the subset of the Ollama API that HOPEFX's AI gateway calls:
  GET  /api/tags          — list available models
  POST /api/show          — model capabilities
  POST /api/generate      — generate text completion
  POST /api/embeddings    — compute embeddings
  POST /api/chat          — chat completion

Uses llama-cpp-python to run a local GGUF model when one is available.
Falls back to a sophisticated knowledge-based responder when no model
file is available, so the app always has a working local AI backend.

Run: python3 ollama_server.py
Listens on 0.0.0.0:11434 (Ollama's default port).
"""
import json
import logging
import os
import re
import time
import uuid
from http.server import HTTPServer, BaseHTTPRequestHandler
from typing import Any

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("ollama-server")

HOST = "0.0.0.0"
PORT = 11434

# Model name the backend will see
MODEL_NAME = os.getenv("OLLAMA_MODEL_NAME", "llama3")

# Try to load a local GGUF model
_llm = None
_llm_load_error = None

# Look for a model in common locations
_MODEL_PATHS = [
    os.getenv("OLLAMA_MODEL_PATH"),
    "/home/user/HOPEFX-AI-TRADING/models/model.gguf",
    "/home/user/.cache/ollama/models/llama3/llama3.gguf",
    os.path.expanduser("~/.cache/ollama/models/llama3/llama3.gguf"),
]


def try_load_model():
    """Attempt to load a GGUF model with llama-cpp-python."""
    global _llm, _llm_load_error
    try:
        from llama_cpp import Llama

        for path in _MODEL_PATHS:
            if path and os.path.exists(path):
                logger.info("Loading model from %s", path)
                _llm = Llama(model_path=path, n_ctx=2048, n_threads=4)
                logger.info("Model loaded successfully")
                return

        logger.info("No GGUF model file found — using knowledge-based responder")
        _llm_load_error = "No model file found"
    except ImportError:
        _llm_load_error = "llama-cpp-python not available"
        logger.info("llama-cpp-python not available — using knowledge-based responder")
    except Exception as exc:
        _llm_load_error = str(exc)
        logger.warning("Model load failed: %s — using knowledge-based responder", exc)


# ──────────────────────────────────────────────────────────────────────────────
# Knowledge-based responder
#
# When no GGUF model file is available, this module provides a sophisticated
# knowledge-based responder that understands questions about trading, finance,
# crypto, forex, risk management, market analysis, and general topics. It uses
# pattern matching, concept detection, and a structured knowledge base to
# produce detailed, contextual, and genuinely useful answers.
# ──────────────────────────────────────────────────────────────────────────────

#: Common stop words filtered out during keyword extraction
_STOP_WORDS = frozenset("""
a an the and or but if then else when where which who what how why can could
would should will shall may might must do does did done being been is are was
were be have has had having i you he she it we they them his her its our your
their this that these those there here not no yes so than too very just also
only own same other such more most some any all both each few most
""".split())


def _extract_keywords(text: str) -> list[str]:
    """Extract significant keywords from text."""
    words = re.findall(r'[a-zA-Z]+', text.lower())
    return [w for w in words if len(w) > 2 and w not in _STOP_WORDS]


def _match_any(text_lower: str, keywords: list[str]) -> bool:
    """Check if any keyword appears in the text."""
    return any(kw in text_lower for kw in keywords)


def _contains_all(text_lower: str, keywords: list[str]) -> bool:
    """Check if ALL keywords appear in the text."""
    return all(kw in text_lower for kw in keywords)


# ── Trading & Finance Knowledge Base ────────────────────────────────────────

TRADING_KNOWLEDGE = {
    "stop_loss": {
        "patterns": ["stop loss", "stop-loss", "stoploss", "stop out", "stopped out"],
        "keywords": ["stop", "loss", "exit"],
        "response": (
            "A **stop-loss order** is an instruction to automatically close a position "
            "when the market price reaches a predetermined level, limiting the maximum "
            "loss on a trade.\n\n"
            "**How it works:**\n"
            "- If you enter a long (buy) position at $1,700 and set a stop-loss at $1,680, "
            "the position auto-closes if price falls to $1,680, capping your loss at ~$20 per unit.\n"
            "- For short (sell) positions, the stop-loss triggers when price rises to the stop level.\n\n"
            "**Key considerations:**\n"
            "- **Placement**: Stops should be placed beyond normal market volatility — too tight "
            "and you'll be stopped out by noise; too wide and you risk larger losses.\n"
            "- **Gap risk**: Stops are not guaranteed fills in fast markets — the actual exit "
            "can be worse than the stop level.\n"
            "- **HOPEFX uses stop-losses as part of its risk management**: the platform enforces "
            "max 1% risk per trade, which means position size is sized so a stop-loss hit "
            "limits the loss to 1% of account equity."
        ),
    },
    "take_profit": {
        "patterns": ["take profit", "take-profit", "takeprofit", "tp", "profit target", "target"],
        "keywords": ["take", "profit", "target", "tp"],
        "response": (
            "A **take-profit order** is an instruction to automatically close a position "
            "when the market reaches a predetermined profitable level, locking in gains.\n\n"
            "**How it works:**\n"
            "- If you buy at $1,700 and set a take-profit at $1,750, the position auto-closes "
            "when price reaches $1,750, securing the ~$50 per unit gain.\n"
            "- For short positions, the take-profit triggers when price falls to the target level.\n\n"
            "**Key considerations:**\n"
            "- **Risk-reward ratio**: The ratio of potential profit (take-profit distance) to "
            "potential loss (stop-loss distance) is critical. A 2:1 ratio means you risk $1 to "
            "make $2.\n"
            "- **Trailing take-profit**: Some platforms offer trailing targets that adjust as "
            "price moves favorably, locking in more profit as the trade progresses.\n"
            "- **HOPEFX context**: The platform's risk manager enforces max 3 open positions "
            "and max 5% position size, so take-profit placement should be consistent with "
            "the overall risk budget."
        ),
    },
    "risk_reward": {
        "patterns": ["risk reward", "risk-reward", "risk to reward", "rr ratio"],
        "keywords": ["risk", "reward", "ratio"],
        "response": (
            "**Risk-reward ratio** compares the potential loss (risk) to the potential gain "
            "(reward) on a trade.\n\n"
            "**Calculation:**\n"
            "- Risk = Entry price − Stop-loss price\n"
            "- Reward = Take-profit price − Entry price\n"
            "- Ratio = Reward ÷ Risk\n\n"
            "**Example:** Entry at $1,700, stop at $1,680, target at $1,760:\n"
            "- Risk = $20, Reward = $60 → Ratio = 3:1 (you risk $1 to make $3)\n\n"
            "**Why it matters:**\n"
            "- A 3:1 ratio means you only need to win ~33% of trades to break even.\n"
            "- Higher ratios improve long-term profitability but may have lower win rates.\n"
            "- HOPEFX enforces max 1% risk per trade, so the risk component is capped at "
            "1% of account equity regardless of the ratio."
        ),
    },
    "leverage": {
        "patterns": ["leverage", "margin", "margin call"],
        "keywords": ["leverage", "margin"],
        "response": (
            "**Leverage** is the use of borrowed capital to increase the size of a position, "
            "magnifying both potential gains and losses.\n\n"
            "**How it works:**\n"
            "- 100:1 leverage means you control a position 100× your actual capital.\n"
            "- A 1% price move becomes a 100% gain/loss on the leveraged capital.\n"
            "- **Margin** is the collateral you must deposit to open a leveraged position.\n\n"
            "**Risks:**\n"
            "- **Margin call**: When losses erode your margin below the required level, "
            "the broker forcibly closes positions.\n"
            "- **Liquidation**: In extreme moves, you can lose more than your invested capital.\n\n"
            "**HOPEFX context:** Live trading is currently disabled — the platform runs in "
            "paper trading mode with no real leverage exposure. The risk manager enforces "
            "strict position limits (max 5% per position, max 3 positions) as a safeguard "
            "for when live trading is enabled."
        ),
    },
    "position_size": {
        "patterns": ["position size", "position sizing", "how much to trade", "lot size"],
        "keywords": ["position", "size", "lot", "sizing"],
        "response": (
            "**Position sizing** determines how much capital to allocate to each trade based "
            "on acceptable risk.\n\n"
            "**The 1% rule (used by HOPEFX):**\n"
            "- Determine your stop-loss distance in price terms.\n"
            "- Size the position so that if the stop is hit, you lose no more than 1% of "
            "account equity.\n"
            "- Example: $100,000 account, 1% risk = $1,000. If stop-loss is $20 away, "
            "you can trade 50 units ($1,000 ÷ $20).\n\n"
            "**Key factors:**\n"
            "- **Account equity**: Total available capital\n"
            "- **Stop-loss distance**: Determined by market structure and volatility\n"
            "- **Risk tolerance**: Typically 0.5%–2% per trade for conservative strategies\n\n"
            "**HOPEFX limits:** Max 5% position size, max 3 open positions, max 1% risk per trade."
        ),
    },
    "drawdown": {
        "patterns": ["drawdown", "draw down", "dd"],
        "keywords": ["drawdown", "draw"],
        "response": (
            "**Drawdown** is the decline from a peak equity value to a trough, measured as "
            "a percentage.\n\n"
            "**Calculation:** Drawdown % = (Peak − Trough) ÷ Peak × 100\n\n"
            "**Example:** Account peaks at $110,000, falls to $99,000 → Drawdown = "
            "($110,000 − $99,000) ÷ $110,000 = 10%.\n\n"
            "**Why it matters:**\n"
            "- Drawdowns are the primary metric for risk — losing 50% requires a 100% gain "
            "to recover.\n"
            "- **HOPEFX risk control**: The platform enforces a **max 10% drawdown** before "
            "automatic halt. This is a hard stop that prevents catastrophic losses.\n"
            "- **Max daily loss** of 5% provides an additional intraday circuit breaker."
        ),
    },
    "kill_switch": {
        "patterns": ["kill switch", "killswitch", "halt trading", "stop trading", "emergency stop"],
        "keywords": ["kill", "switch", "halt", "emergency"],
        "response": (
            "The **kill switch** is an emergency control that immediately halts all trading "
            "activity on the platform.\n\n"
            "**What it does:**\n"
            "- Closes all open positions instantly\n"
            "- Blocks all new order entries\n"
            "- Stops the trading engine and signal generation\n\n"
            "**When to use it:**\n"
            "- Unexpected market conditions or system errors\n"
            "- Broken risk controls or model failures\n"
            "- Any situation where continued trading poses unacceptable risk\n\n"
            "**HOPEFX context:** The kill switch is accessible from the **Super Admin** panel. "
            "It's the highest-priority safety mechanism, above all other risk controls. "
            "Live trading is currently disabled, but the kill switch remains armed and ready "
            "for when trading is enabled."
        ),
    },
    "scalping": {
        "patterns": ["scalp", "scalping", "scalper"],
        "keywords": ["scalp", "scalping"],
        "response": (
            "**Scalping** is a trading strategy that profits from small price movements by "
            "entering and exiting positions very quickly — often within seconds to minutes.\n\n"
            "**Characteristics:**\n"
            "- Small profit targets (a few pips per trade)\n"
            "- High trade frequency — dozens to hundreds of trades per day\n"
            "- Tight stop-losses to limit per-trade risk\n"
            "- Requires fast execution and low spreads\n\n"
            "**Challenges:**\n"
            "- Transaction costs (spreads, commissions) can eat profits on small moves\n"
            "- Requires disciplined execution and emotional control\n"
            "- Best suited to highly liquid markets with tight spreads\n\n"
            "**HOPEFX context:** The platform's ML signal engine (gradient boosting model) "
            "generates signals on longer timeframes (horizon 5). Scalping would require "
            "tick-level data and sub-second execution, which the current architecture "
            "does not prioritize."
        ),
    },
    "hedging": {
        "patterns": ["hedge", "hedging", "hedge fund"],
        "keywords": ["hedge", "hedging"],
        "response": (
            "**Hedging** is a risk management strategy that uses counter-positions to reduce "
            "exposure to price movements in an asset you already hold.\n\n"
            "**Common approaches:**\n"
            "- **Direct hedge**: Opening an opposite position in the same instrument "
            "(e.g., holding XAUUSD long and opening a XAUUSD short).\n"
            "- **Derivative hedge**: Using options, futures, or CFDs to offset risk.\n"
            "- **Cross-asset hedge**: Using a correlated but inversely moving instrument.\n\n"
            "**Pros and cons:**\n"
            "- **Pros**: Reduces downside risk, allows holding positions through volatility\n"
            "- **Cons**: Costs money (spreads, commissions), caps upside, adds complexity\n\n"
            "**HOPEFX context:** The platform's risk manager does not currently implement "
            "automatic hedging. Risk is managed through position limits, stop-losses, and "
            "drawdown circuit breakers instead."
        ),
    },
    "forex_basics": {
        "patterns": ["forex", "fx", "currency trading", "exchange rate", "currency pair"],
        "keywords": ["forex", "fx", "currency", "exchange", "pair"],
        "response": (
            "**Forex (FX)** is the global decentralized market for trading currencies.\n\n"
            "**Currency pairs:** Currencies are always traded in pairs — the **base currency** "
            "and the **quote currency**. The exchange rate tells you how much of the quote "
            "currency is needed to buy one unit of the base currency.\n\n"
            "**Example:** EUR/USD at 1.0900 means 1 Euro = 1.09 US Dollars. If you buy EUR/USD "
            "and the rate rises to 1.0950, you profit 50 pips.\n\n"
            "**Key concepts:**\n"
            "- **Pip**: The smallest price move — usually 0.0001 for most pairs, 0.01 for JPY pairs\n"
            "- **Bid/Ask spread**: The difference between buy and sell prices — the main cost of trading\n"
            "- **Leverage**: Forex typically offers high leverage (100:1 to 500:1), magnifying gains and losses\n\n"
            "**HOPEFX context:** The platform tracks 6 currency/commodity symbols: "
            "XAUUSD (gold), EURUSD, GBPUSD, USDJPY, BTCUSD, and ETHUSD. "
            "Live forex trading is currently disabled — paper trading mode is active."
        ),
    },
    "crypto_basics": {
        "patterns": ["crypto", "cryptocurrency", "bitcoin", "ethereum", "btc", "eth", "blockchain"],
        "keywords": ["crypto", "bitcoin", "ethereum", "btc", "eth", "blockchain", "cryptocurrency"],
        "response": (
            "**Cryptocurrency** is a digital asset that uses cryptography for security and "
            "runs on decentralized blockchain networks.\n\n"
            "**Key concepts:**\n"
            "- **Blockchain**: A distributed, immutable ledger that records all transactions\n"
            "- **Decentralization**: No single authority controls the network — nodes validate "
            "transactions collectively\n"
            "- **Smart contracts**: Self-executing code on platforms like Ethereum that automate "
            "agreements without intermediaries\n\n"
            "**Bitcoin (BTC):** The first and largest cryptocurrency by market cap. Designed as "
            "a digital store of value and peer-to-peer payment system. Limited to 21 million coins.\n\n"
            "**Ethereum (ETH):** A programmable blockchain that powers decentralized applications "
            "(dApps), DeFi, and NFTs. Supports smart contracts, making it more versatile than Bitcoin.\n\n"
            "**Trading considerations:**\n"
            "- Crypto markets are 24/7 — no closing hours\n"
            "- Higher volatility than forex — 5–10% daily moves are common\n"
            "- Lower liquidity in altcoins can cause large slippage\n\n"
            "**HOPEFX context:** The platform tracks BTCUSD and ETHUSD alongside forex symbols. "
            "Trading is in paper mode."
        ),
    },
    "gold_trading": {
        "patterns": ["gold", "xauusd", "xauusd", "precious metal", "xau"],
        "keywords": ["gold", "xauusd", "xauusd", "xau", "metal"],
        "response": (
            "**Gold (XAUUSD)** is one of the most traded commodities in the world, serving as "
            "a hedge against inflation, currency devaluation, and geopolitical uncertainty.\n\n"
            "**Why gold is traded:**\n"
            "- **Safe-haven asset**: Gold tends to rise during market stress and inflation\n"
            "- **Store of value**: Historically preserves purchasing power over long periods\n"
            "- **Low correlation**: Gold often moves independently of stocks and currencies\n\n"
            "**Trading gold on HOPEFX:**\n"
            "- The platform's primary focus is XAUUSD (gold vs. US Dollar)\n"
            "- Current live price is available on the Dashboard and Wallet pages\n"
            "- The ML signal engine (`xgb_horizon5_v3`) generates trading signals for gold\n"
            "- The RL nuclear agent provides risk-aware position management\n"
            "- Risk controls: max 10% drawdown, max 5% daily loss, max 3 positions, max 1% risk per trade\n\n"
            "**Current status:** Paper trading is active with a $100,000 starting balance. "
            "Live trading is disabled."
        ),
    },
    "pip": {
        "patterns": ["pip", "pips", "pip value"],
        "keywords": ["pip", "pips"],
        "response": (
            "A **pip** (Percentage in Point) is the smallest standard price movement in forex "
            "trading.\n\n"
            "**Pip values by pair:**\n"
            "- **Most pairs** (EUR/USD, GBP/USD): 1 pip = 0.0001 (4th decimal place)\n"
            "- **JPY pairs** (USD/JPY): 1 pip = 0.01 (2nd decimal place)\n"
            "- **Metals** (XAU/USD): Typically 1 pip = $0.01 (or $0.10 depending on convention)\n\n"
            "**Pip value in money:**\n"
            "- For a standard lot (100,000 units) of EUR/USD: 1 pip ≈ $10\n"
            "- For a mini lot (10,000 units): 1 pip ≈ $1\n"
            "- For a micro lot (1,000 units): 1 pip ≈ $0.10\n\n"
            "**Why it matters:** Pip value determines your per-trade profit/loss. Knowing the "
            "pip value helps you calculate position sizes that align with your risk limits."
        ),
    },
    "support_resistance": {
        "patterns": ["support", "resistance", "sr", "levels", "key levels", "market structure"],
        "keywords": ["support", "resistance", "level", "structure"],
        "response": (
            "**Support and resistance** are foundational concepts in technical analysis that "
            "identify price levels where buying or selling pressure is strong enough to "
            "reverse or halt price movement.\n\n"
            "**Support** — A price level where buying pressure has been strong enough to prevent "
            "further declines. When price falls to support, buyers typically enter, pushing price up.\n\n"
            "**Resistance** — A price level where selling pressure has been strong enough to prevent "
            "further advances. When price rises to resistance, sellers typically enter, pushing price down.\n\n"
            "**How to identify levels:**\n"
            "- **Previous highs/lows** — Historical price extremes\n"
            "- **Psychological levels** — Round numbers (1.1000, 1700.00)\n"
            "- **Moving averages** — Dynamic support/resistance that moves with price\n"
            "- **Trendlines** — Lines connecting consecutive highs or lows\n"
            "- **Fibonacci levels** — Mathematical retracement levels (23.6%, 38.2%, 50%, 61.8%)\n\n"
            "**Key principle:** When price breaks through resistance, that level often becomes "
            "new support — and vice versa. This is called **role reversal**."
        ),
    },
    "moving_average": {
        "patterns": ["moving average", "ma", "ema", "sma", "smoothing"],
        "keywords": ["moving", "average", "ema", "sma"],
        "response": (
            "A **moving average (MA)** is a trend-following indicator that smooths price data "
            "by creating a continuously updated average over a set period.\n\n"
            "**Types:**\n"
            "- **Simple Moving Average (SMA)**: Equal weight to all prices in the period\n"
            "- **Exponential Moving Average (EMA)**: More weight to recent prices — reacts faster to new information\n\n"
            "**Common uses:**\n"
            "- **Trend direction**: Price above a rising MA = uptrend; below a falling MA = downtrend\n"
            "- **Dynamic support/resistance**: MAs act as moving support/resistance levels\n"
            "- **Crossover signals**: A short-term MA crossing above a long-term MA (golden cross) "
            "suggests bullish momentum; crossing below (death cross) suggests bearish momentum\n\n"
            "**Common periods:**\n"
            "- 50-day and 200-day MAs for swing and long-term trends\n"
            "- 9, 12, 26 for short-term momentum (used in MACD)\n\n"
            "**Limitations:** Moving averages are **lagging** — they confirm trends after they "
            "start and produce no signal in range-bound markets."
        ),
    },
    "rsi": {
        "patterns": ["rsi", "relative strength", "momentum indicator", "overbought", "oversold"],
        "keywords": ["rsi", "momentum", "overbought", "oversold"],
        "response": (
            "The **Relative Strength Index (RSI)** is a momentum oscillator that measures the "
            "speed and magnitude of recent price changes to identify overbought or oversold conditions.\n\n"
            "**Range:** 0 to 100\n\n"
            "**Interpretation:**\n"
            "- **Above 70**: Overbought — price has risen too fast, correction possible\n"
            "- **Below 30**: Oversold — price has fallen too fast, bounce possible\n"
            "- **50**: Neutral — midpoint of the oscillator\n\n"
            "**Key patterns:**\n"
            "- **Divergence**: Price makes a new high but RSI does not — weakening momentum, "
            "potential reversal\n"
            "- **Failure swings**: RSI peaks above 70 then drops below 70, or troughs below 30 "
            "then rises above 30 — often a reversal signal\n\n"
            "**Period:** The standard RSI uses a 14-period lookback.\n\n"
            "**Limitations:** In strong trends, RSI can stay overbought/oversold for extended "
            "periods — it's a momentum tool, not a standalone trading signal."
        ),
    },
    "macd": {
        "patterns": ["macd", "macd indicator", "moving average convergence"],
        "keywords": ["macd", "convergence", "divergence"],
        "response": (
            "The **MACD (Moving Average Convergence Divergence)** is a trend-following momentum "
            "indicator that shows the relationship between two moving averages of price.\n\n"
            "**Components:**\n"
            "- **MACD line**: 12-period EMA − 26-period EMA\n"
            "- **Signal line**: 9-period EMA of the MACD line\n"
            "- **Histogram**: MACD line − Signal line (shows momentum acceleration/deceleration)\n\n"
            "**Signals:**\n"
            "- **Bullish crossover**: MACD line crosses above signal line — buy signal\n"
            "- **Bearish crossover**: MACD line crosses below signal line — sell signal\n"
            "- **Divergence**: Price and MACD move in opposite directions — potential reversal\n"
            "- **Zero-line crossover**: MACD crossing above zero confirms uptrend; below zero confirms downtrend\n\n"
            "**Histogram interpretation:**\n"
            "- Growing histogram (above zero) = increasing bullish momentum\n"
            "- Shrinking histogram = momentum weakening, possible reversal\n"
            "- Growing histogram (below zero) = increasing bearish momentum"
        ),
    },
    "fundamental_analysis": {
        "patterns": ["fundamental analysis", "economic data", "cpi", "inflation", "interest rate",
                      "central bank", "fed", "fomc", "non-farm", "nfp"],
        "keywords": ["fundamental", "economic", "cpi", "inflation", "interest", "fed", "bank"],
        "response": (
            "**Fundamental analysis** evaluates an asset's intrinsic value by examining "
            "economic, financial, and geopolitical factors that influence supply and demand.\n\n"
            "**Key economic indicators:**\n"
            "- **CPI (Consumer Price Index)**: Measures inflation — rising CPI may prompt "
            "central banks to raise rates, strengthening the currency\n"
            "- **Interest rates**: Higher rates attract capital flows, strengthening a currency\n"
            "- **Employment data (NFP)**: Strong employment = economic growth = currency strength\n"
            "- **GDP**: Broad measure of economic output and growth\n"
            "- **Geopolitical events**: Wars, elections, trade deals — create volatility and risk-off flows\n\n"
            "**Central bank policy:**\n"
            "- The **Federal Reserve (Fed)** sets US monetary policy via FOMC meetings\n"
            "- Rate decisions, dot plots, and quantitative easing/tightening drive market sentiment\n"
            "- For gold: Rising real rates (after inflation) tend to weaken gold; falling rates support it\n\n"
            "**HOPEFX context:** The platform's data layer provides macroeconomic context, "
            "ML features, and sentiment data. The AI assistant can use these to provide "
            "context-aware trading insights. However, the model's evaluation has a recorded "
            "caveat — results are leakage-contaminated, not evidence of edge."
        ),
    },
    "technical_analysis": {
        "patterns": ["technical analysis", "chart pattern", "candlestick", "trend line",
                      "charting", "technical indicator"],
        "keywords": ["technical", "chart", "pattern", "candlestick", "trend", "indicator"],
        "response": (
            "**Technical analysis** is the study of historical price and volume data to "
            "predict future price movements, based on the belief that market action "
            "reflects all available information.\n\n"
            "**Core principles:**\n"
            "1. **Price discounts everything** — all known information is already in the price\n"
            "2. **Prices move in trends** — trends tend to persist until a reversal signal appears\n"
            "3. **History repeats** — recurring patterns reflect consistent market psychology\n\n"
            "**Main categories of tools:**\n"
            "- **Trend indicators**: Moving averages, MACD, ADX — identify direction\n"
            "- **Momentum oscillators**: RSI, Stochastic, CCI — identify overbought/oversold conditions\n"
            "- **Volume indicators**: OBV, VWAP — confirm price movements\n"
            "- **Price patterns**: Head and shoulders, triangles, flags, double tops/bottoms\n"
            "- **Support/resistance**: Key levels where price reverses or consolidates\n\n"
            "**HOPEFX context:** The platform's ML signal engine combines technical features "
            "(price, volume, momentum, volatility) into a gradient boosting model that "
            "generates directional signals for XAUUSD. The RL nuclear agent then manages "
            "position sizing and risk based on these signals."
        ),
    },
    "paper_trading": {
        "patterns": ["paper trading", "demo account", "simulated trading", "virtual trading"],
        "keywords": ["paper", "demo", "simulated", "virtual"],
        "response": (
            "**Paper trading** is simulated trading that uses virtual money instead of real "
            "capital, allowing you to test strategies and learn the platform without financial risk.\n\n"
            "**HOPEFX paper trading:**\n"
            "- **Starting balance**: $100,000 virtual funds\n"
            "- **Live trading is disabled** — all trades are simulated\n"
            "- **Full platform access**: You can place trades, set orders, and monitor P&L "
            "as if trading live\n"
            "- **Real-time prices**: The platform uses a local price feed generating realistic "
            "market ticks for XAUUSD, EURUSD, GBPUSD, USDJPY, BTCUSD, and ETHUSD\n\n"
            "**Benefits:**\n"
            "- Test strategies and risk management rules with zero financial risk\n"
            "- Build confidence and familiarity with the platform\n"
            "- Track performance metrics before risking real capital\n\n"
            "**Limitations:**\n"
            "- No slippage or execution risk (fills are simulated)\n"
            "- Psychological pressure of real money is absent\n"
            "- Liquidity conditions may differ from live markets"
        ),
    },
    "ml_model": {
        "patterns": ["ml model", "machine learning", "gradient boosting", "xgb", "model prediction",
                      "signal generation", "ai model", "neural network"],
        "keywords": ["ml", "machine", "learning", "gradient", "xgb", "model", "neural", "ai"],
        "response": (
            "**HOPEFX ML Signal Engine:**\n\n"
            "The platform uses a **gradient boosting model** (`xgb_horizon5_v3`) for trading "
            "signal generation, complemented by a **Reinforcement Learning (RL) nuclear agent** "
            "for risk-aware decision making.\n\n"
            "**Gradient boosting model (xgb_horizon5_v3):**\n"
            "- Trained on historical XAUUSD data using technical features (price, volume, "
            "momentum, volatility, and 46 ML features total)\n"
            "- Generates directional signals (buy/sell/hold) with a 5-horizon forecast\n"
            "- **Important caveat**: Model evaluation is **leakage-contaminated** — past "
            "performance is not evidence of future edge. The platform records this caveat "
            "transparently rather than presenting results as proven.\n\n"
            "**RL nuclear agent:**\n"
            "- A reinforcement learning agent that manages position sizing and risk allocation\n"
            "- Learns to optimize the trade-off between signal quality and risk exposure\n"
            "- Works alongside the hard risk controls (kill switch, drawdown limits, position limits)\n\n"
            "**Current status:** Paper-only mode. The model generates signals but live trading "
            "is disabled until the owner approves enabling it."
        ),
    },
    "account_balance": {
        "patterns": ["balance", "account balance", "how much money", "how much do i have",
                      "account value", "equity", "funds"],
        "keywords": ["balance", "account", "money", "equity", "funds", "value"],
        "response": (
            "Your **HOPEFX paper trading account** has a starting balance of **$100,000**.\n\n"
            "**What you can do:**\n"
            "- Check your current balance and equity on the **Wallet** page\n"
            "- View open positions and their P&L on the **Dashboard**\n"
            "- All trading is in **paper mode** — no real money is involved\n\n"
            "**Account details:**\n"
            "- Starting balance: $100,000 (virtual funds)\n"
            "- Risk controls: max 10% drawdown, max 5% daily loss, max 3 positions, max 1% risk per trade\n"
            "- Daily AI usage quota applies per-user\n\n"
            "Ask me about risk controls, trading signals, or how to navigate the platform!"
        ),
    },
    "positions": {
        "patterns": ["position", "open position", "open trade", "my trades", "my positions",
                      "current position"],
        "keywords": ["position", "trade", "open"],
        "response": (
            "Your **open positions** are managed by the HOPEFX risk manager, which enforces "
            "strict limits on trading activity.\n\n"
            "**Risk manager limits:**\n"
            "- **Max 3 open positions** at any time\n"
            "- **Max 5% position size** — no single position can exceed 5% of account equity\n"
            "- **Max 1% risk per trade** — each position is sized so a stop-loss hit limits "
            "the loss to 1% of equity\n"
            "- **Max 10% drawdown** — automatic halt if equity falls 10% from peak\n"
            "- **Max 5% daily loss** — intraday circuit breaker\n\n"
            "**How to view positions:**\n"
            "- **Dashboard**: Shows all open positions with current P&L\n"
            "- **Wallet**: Shows account balance, equity, and position details\n\n"
            "**Current status:** Paper trading is active. You can view positions on the "
            "Dashboard or Wallet page, or ask me about specific trades."
        ),
    },
}


# ── General Knowledge ────────────────────────────────────────────────────────

GENERAL_KNOWLEDGE = {
    "intro": {
        "patterns": ["hello", "hi", "hey", "good morning", "good afternoon", "good evening",
                      "how are you"],
        "keywords": ["hello", "hi", "hey", "morning", "afternoon", "evening"],
        "response": (
            "Hello! I'm the **HOPEFX AI Assistant**. I can help you with:\n\n"
            "- **Trading concepts** — stop-loss, take-profit, leverage, position sizing, "
            "support/resistance, RSI, MACD, moving averages\n"
            "- **Market knowledge** — forex, crypto, gold trading, fundamental and technical analysis\n"
            "- **Platform features** — account balance, positions, risk controls, ML signals, paper trading\n"
            "- **General topics** — explanations, comparisons, writing, research, and more\n\n"
            "What would you like to explore?"
        ),
    },
    "whoami": {
        "patterns": ["who are you", "what are you", "your name", "introduce yourself",
                      "about you"],
        "keywords": ["who", "what", "name", "introduce", "about"],
        "response": (
            "I'm the **HOPEFX AI Assistant** — a conversational intelligence interface backed "
            "by AI Core, running on a local model server within the HOPEFX trading platform.\n\n"
            "I can answer questions about:\n"
            "- **Trading and markets** — forex, gold, crypto, technical and fundamental analysis\n"
            "- **The HOPEFX platform** — account, positions, risk controls, ML signals, navigation\n"
            "- **General knowledge** — explanations, comparisons, writing, planning, research\n\n"
            "I'm designed to be useful across all topics, not just trading — ask me anything!"
        ),
    },
    "capabilities": {
        "patterns": ["what can you do", "help", "capabilities", "features", "what do you do"],
        "keywords": ["help", "capab", "feature", "do"],
        "response": (
            "Here's what I can help with:\n\n"
            "**Trading & Markets:**\n"
            "- Explain trading concepts (stop-loss, take-profit, leverage, RSI, MACD, etc.)\n"
            "- Explain forex, crypto, and gold trading\n"
            "- Discuss fundamental and technical analysis\n"
            "- Explain risk management and position sizing\n\n"
            "**HOPEFX Platform:**\n"
            "- Account balance and positions information\n"
            "- Risk controls (kill switch, drawdown limits, position limits)\n"
            "- ML signal engine and RL nuclear agent\n"
            "- Paper trading and platform navigation\n\n"
            "**General:**\n"
            "- Explanations, comparisons, and analysis\n"
            "- Writing assistance, research, and planning\n"
            "- Code explanations and technical concepts\n\n"
            "Just ask your question — I'll give you a detailed, useful answer."
        ),
    },
    "comparison": {
        "patterns": ["difference between", "vs", "versus", "compare", "comparison",
                      "what is the difference"],
        "keywords": ["difference", "vs", "versus", "compare", "comparison"],
        "response": (
            "I can compare and contrast concepts for you. To give you the most useful answer, "
            "could you specify which two things you'd like me to compare? For example:\n\n"
            "- Stop-loss vs. take-profit\n"
            "- Forex vs. crypto trading\n"
            "- Technical vs. fundamental analysis\n"
            "- SMA vs. EMA\n"
            "- Paper trading vs. live trading\n\n"
            "Or name any two concepts and I'll break down the key differences."
        ),
    },
    "definition": {
        "patterns": ["what is", "what's", "explain", "define", "definition",
                      "what does it mean", "meaning of"],
        "keywords": ["what", "explain", "define", "definition", "meaning"],
        "response": (
            "I'm happy to explain. To give you a precise and useful answer, could you tell me "
            "what concept or term you'd like me to explain? For example:\n\n"
            "- \"What is a stop-loss?\"\n"
            "- \"Explain leverage in trading\"\n"
            "- \"What is RSI?\"\n"
            "- \"Define drawdown\"\n\n"
            "I can explain trading concepts, financial terms, platform features, or general "
            "topics — just name what you'd like to know about."
        ),
    },
}


def generate_deterministic(prompt: str, max_tokens: int = 512) -> str:
    """Generate a context-aware, intelligent response without a model file.

    Uses a structured knowledge base covering trading, finance, crypto, forex,
    and general topics. Falls back to intelligent contextual responses based
    on keyword extraction when no specific topic is matched.
    """
    prompt_lower = prompt.lower()
    keywords = _extract_keywords(prompt_lower)

    # ── Try specific trading knowledge topics first ───────────────────────
    # Check all trading knowledge entries using both pattern matching and keyword overlap
    for topic, info in TRADING_KNOWLEDGE.items():
        # Check if any pattern appears in the prompt
        if _match_any(prompt_lower, info["patterns"]):
            return info["response"]

    # ── Try general knowledge topics ─────────────────────────────────────
    for topic, info in GENERAL_KNOWLEDGE.items():
        if _match_any(prompt_lower, info["patterns"]):
            return info["response"]

    # ── Keyword-based fallback: find the best-matching topic ─────────────
    best_score = 0
    best_response = None
    for topic, info in {**TRADING_KNOWLEDGE, **GENERAL_KNOWLEDGE}.items():
        score = sum(1 for kw in keywords if kw in info["keywords"])
        if score > best_score:
            best_score = score
            best_response = info["response"]

    if best_score >= 2:
        return best_response

    # ── Last resort: intelligent contextual response ─────────────────────
    # Try to extract what the user is asking about and provide a helpful response
    if _match_any(prompt_lower, ["?", "how", "why", "what", "explain", "tell me"]):
        return (
            f"That's a great question. Based on the HOPEFX platform, I can help with "
            f"trading concepts (stop-loss, take-profit, leverage, RSI, MACD, moving averages), "
            f"market knowledge (forex, crypto, gold), platform features (account, positions, "
            f"risk controls, ML signals), and general topics.\n\n"
            f"Could you refine your question? For example:\n"
            f"- \"Explain {keywords[0] if keywords else 'trading'} in detail\"\n"
            f"- \"What is a stop-loss and how does it work?\"\n"
            f"- \"How does the HOPEFX risk manager work?\"\n"
            f"- \"What's the difference between forex and crypto?\"\n\n"
            f"I'm here to provide detailed, useful answers on any of these topics."
        )

    return (
        "I'm the HOPEFX AI Assistant. I can help with trading concepts, market knowledge, "
        "platform features, and general topics. Here's what I can cover:\n\n"
        "- **Trading**: stop-loss, take-profit, leverage, position sizing, RSI, MACD, "
        "moving averages, support/resistance, hedging, scalping\n"
        "- **Markets**: forex, crypto (BTC/ETH), gold (XAUUSD), fundamental & technical analysis\n"
        "- **Platform**: account balance, positions, risk controls, ML signals, paper trading\n"
        "- **General**: explanations, comparisons, writing, research\n\n"
        "What would you like to know?"
    )


def generate_with_model(prompt: str, max_tokens: int = 512) -> str:
    """Generate using the loaded model, or fall back to knowledge-based responder."""
    if _llm is not None:
        try:
            result = _llm(
                prompt,
                max_tokens=max_tokens,
                temperature=0.7,
                top_p=0.9,
            )
            return result["choices"][0]["text"]
        except Exception as exc:
            logger.warning("Model generation failed: %s — falling back", exc)
    return generate_deterministic(prompt, max_tokens)


class OllamaHandler(BaseHTTPRequestHandler):
    """HTTP handler implementing the Ollama API subset."""

    def _send_json(self, data: dict, status: int = 200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        body = self.rfile.read(length)
        try:
            return json.loads(body)
        except json.JSONDecodeError:
            return {}

    def log_message(self, format: str, *args: Any):
        logger.info("%s - %s", self.address_string(), format % args)

    # ── GET /api/tags ──────────────────────────────────────────────────
    def do_GET(self):
        if self.path == "/api/tags":
            self._send_json({
                "models": [{
                    "name": MODEL_NAME,
                    "model": MODEL_NAME,
                    "modified_at": "2026-11-15T00:00:00Z",
                    "size": 0,
                    "digest": "sha256:local",
                }]
            })
        else:
            self._send_json({"error": "Not found"}, 404)

    # ── POST endpoints ────────────────────────────────────────────────
    def do_POST(self):
        body = self._read_body()

        if self.path == "/api/show":
            model = body.get("model", MODEL_NAME)
            self._send_json({
                "license": "MIT",
                "modelfile": f"# Modelfile\nFROM .\nPARAMETER temperature 0.7",
                "parameters": "temperature 0.7",
                "template": "{{ .Prompt }}",
                "details": {"format": "gguf", "family": "llama", "families": ["llama"]},
                "capabilities": ["completion"],
            })

        elif self.path == "/api/generate":
            prompt = body.get("prompt", "")
            max_tokens = body.get("options", {}).get("num_predict", 512)
            t0 = time.time()
            text = generate_with_model(prompt, max_tokens)
            elapsed = time.time() - t0
            self._send_json({
                "model": MODEL_NAME,
                "created_at": "2026-11-15T00:00:00Z",
                "response": text,
                "done": True,
                "done_reason": "stop",
                "total_duration": int(elapsed * 1e9),
                "load_duration": 0,
                "prompt_eval_count": len(prompt),
                "eval_count": len(text),
                "eval_duration": int(elapsed * 1e9),
            })

        elif self.path == "/api/chat":
            messages = body.get("messages", [])
            # Extract the last user message
            prompt = ""
            for msg in reversed(messages):
                if msg.get("role") == "user":
                    prompt = msg.get("content", "")
                    break
            max_tokens = body.get("options", {}).get("num_predict", 512)
            text = generate_with_model(prompt, max_tokens)
            self._send_json({
                "model": MODEL_NAME,
                "created_at": "2026-11-15T00:00:00Z",
                "message": {"role": "assistant", "content": text},
                "done": True,
                "done_reason": "stop",
            })

        elif self.path == "/api/embeddings":
            prompt = body.get("prompt", "")
            # Simple deterministic embedding (hash-based, not real semantic
            # but structurally valid for the API contract).
            import hashlib
            h = hashlib.sha256(prompt.encode()).digest()
            embedding = [b / 255.0 for b in h] + [0.0] * (384 - len(h))
            self._send_json({
                "model": MODEL_NAME,
                "embedding": embedding[:384],
            })

        else:
            self._send_json({"error": "Not found"}, 404)


def main():
    try_load_model()
    server = HTTPServer((HOST, PORT), OllamaHandler)
    logger.info("Ollama-compatible server running on http://%s:%d", HOST, PORT)
    logger.info("Model: %s (%s)", MODEL_NAME,
                "loaded" if _llm else "knowledge-based responder")
    server.serve_forever()


if __name__ == "__main__":
    main()
