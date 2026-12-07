"""
Neural text generation model for the HOPEFX AI Assistant.

Character-level LSTM language model trained on a rich corpus of trading,
finance, and general knowledge text. The model learns character transition
patterns and generates text by predicting the next character at each step.

Features:
  - Deterministic seed support for reproducible training
  - Train / validation / test dataset splits
  - Training and validation loss tracking
  - Overfitting detection (val loss worse than train loss by a threshold)
  - Generation quality and repetition testing
  - Versioned model artifacts with provenance metadata
  - Safe checkpoint loading with compatibility checks

Usage:
    python3 neural_text_model.py train --epochs 30 --seed 42
    python3 neural_text_model.py test
    python3 neural_text_model.py generate "A stop-loss is"
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import time
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import torch
from torch import nn

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("neural-lm")

BASE_DIR = Path(__file__).resolve().parent
MODEL_PATH = BASE_DIR / ".neural_lm_model.pt"
CORPUS_PATH = BASE_DIR / ".neural_lm_corpus.txt"
PROVENANCE_PATH = BASE_DIR / ".neural_lm_provenance.json"

MODEL_VERSION = "1.0.0"

# Thresholds used by generation / self-check below.
_MIN_PROMPT_IDS = 2  # the model needs at least two prompt characters of context
_MIN_GENERATED_CHARS = 100  # stop early once this much text has been produced
_MIN_SENTENCE_CHARS = 10  # shorter fragments are not counted as sentences


# ── Training configuration ────────────────────────────────────────────────


@dataclass
class TrainingConfig:
    """Configuration for model training."""

    epochs: int = 30
    seq_len: int = 120
    batch_size: int = 64
    batches_per_epoch: int = 200
    embed_dim: int = 128
    hidden_dim: int = 256
    num_layers: int = 2
    dropout: float = 0.3
    lr: float = 0.002
    grad_clip: float = 5.0
    seed: int = 42
    val_split: float = 0.15
    test_split: float = 0.10
    overfit_threshold: float = 0.3  # val loss > train_loss * (1 + threshold)
    version: str = MODEL_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items()}

    @classmethod
    def from_dict(cls, d: dict) -> TrainingConfig:
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


# ── Model definition ───────────────────────────────────────────────────────


class LanguageModel(nn.Module):
    """Character-level LSTM language model."""

    def __init__(
        self, vocab_size: int, embed_dim: int = 128, hidden_dim: int = 256, num_layers: int = 2, dropout: float = 0.3
    ):
        super().__init__()
        self.embedding = nn.Embedding(vocab_size, embed_dim)
        self.lstm = nn.LSTM(
            embed_dim,
            hidden_dim,
            num_layers=num_layers,
            dropout=dropout if num_layers > 1 else 0,
            batch_first=True,
        )
        self.fc = nn.Linear(hidden_dim, vocab_size)
        self.dropout = nn.Dropout(dropout)

    def forward(self, x, hidden=None):
        x = self.embedding(x)
        x, hidden = self.lstm(x, hidden)
        x = self.dropout(x)
        x = self.fc(x)
        return x, hidden


# ── Corpus ────────────────────────────────────────────────────────────────

CORPUS = """A stop-loss is essentially your insurance policy on a trade. It is an order that automatically closes your position if the market moves against you to a predetermined price, which caps how much you can lose on that single trade. If you enter a long position on gold at one thousand seven hundred dollars and set your stop-loss at one thousand six hundred eighty dollars, the platform will automatically exit the trade if price drops to that level. Your maximum loss on that trade is locked in at that point. One thing that is important to understand is that stop-losses are not guarantees in fast moving markets. If price gaps through your stop level, you might get filled at a worse price than expected. That is the gap risk that comes with volatile conditions. On HOPEFX specifically, stop-losses are baked into the risk management system. The platform enforces a maximum of one percent risk per trade, meaning your position size is automatically calculated so that hitting your stop costs you no more than one percent of your account equity. This means you never have to worry about a single trade wiping out a large portion of your account. The stop-loss is the single most important risk management tool in trading, because it is the only mechanism that prevents a small loss from becoming a large one.

A take-profit order is the mirror image of a stop-loss. It is the order that closes your trade when the market moves in your favor to a target price, locking in your gains automatically. For example, if you buy at one thousand seven hundred dollars and set a take-profit at one thousand seven hundred fifty dollars, the position closes itself when price reaches that level. You do not have to sit there watching the chart hoping to exit at the right moment. The key concept here is the risk-reward ratio. You are comparing the distance to your stop-loss, which is your risk, against the distance to your take-profit, which is your reward. A two-to-one ratio means you are risking one dollar to make two dollars, which means you only need to be right about a third of the time to break even. On HOPEFX, the risk manager enforces position limits alongside take-profit targets. With a maximum of three open positions and five percent position size, your take-profit placement needs to fit within the overall risk budget the platform has set up for you. The take-profit ensures that you capture gains when they are available, rather than giving them back by holding too long.

Leverage is essentially borrowing capital to control a position larger than your actual account size. It is a double-edged sword. It magnifies your gains, but it equally magnifies your losses. To put it in perspective, one hundred to one leverage means you are controlling a position one hundred times the size of your actual capital. A one percent move in the market becomes a one hundred percent gain or loss on the capital you actually put up. That is why leverage is one of the most powerful and dangerous tools in trading. The risk side is what catches most traders. If your losses eat into your margin below the required level, the broker issues a margin call and forces your positions closed. In extreme cases with high leverage, you can lose more than you originally deposited. On HOPEFX, live trading is currently disabled, so there is no actual leverage exposure right now. The platform runs in paper trading mode. But the risk controls, like the five percent position size limit and one percent risk per trade, are designed as safeguards for when live trading is eventually enabled.

Position sizing is really about deciding how much to risk on a single trade before you even enter it. It is the bridge between your strategy and your risk tolerance. The approach HOPEFX uses is the one percent rule. You figure out where your stop-loss will be in price terms, then size your position so that if that stop gets hit, you lose no more than one percent of your total account equity. On a one hundred thousand dollar account, that is one thousand dollars at risk, so if your stop is twenty dollars away, you would trade fifty units. The factors that go into this are your account equity, the distance to your stop-loss, which depends on market structure and volatility, and your personal risk tolerance. Most conservative traders stay in the half percent to two percent per trade range. HOPEFX enforces this automatically with a maximum of five percent per position, a maximum of three open positions, and a maximum of one percent risk per trade. The system is designed so that even a string of bad trades cannot blow up your account.

Drawdown measures how far your account has fallen from its highest point. It is calculated as the percentage drop from peak equity to the current trough. Here is why it matters so much. If your account drops fifty percent, you do not need a fifty percent gain to get back to even. You need a one hundred percent gain. The math of recovery is brutal, which is why controlling drawdown is arguably more important than maximizing returns. On HOPEFX, the platform has a hard ten percent drawdown limit. If your equity falls ten percent from its peak, trading automatically halts. This is a circuit breaker that prevents the kind of catastrophic losses that are hard to recover from. There is also a five percent maximum daily loss limit as an intraday backstop. Together, these two controls ensure that no single bad day or losing streak can take your account down. Drawdown is the metric that separates surviving traders from those who blow up their accounts.

The kill switch is the emergency stop for the entire trading system. When activated, it immediately closes all open positions, blocks any new orders, and shuts down the trading engine and signal generation. It is meant for situations where something is fundamentally wrong. Unexpected market conditions, a broken risk control, a model failure, or any scenario where continuing to trade poses unacceptable risk. It is the nuclear option, and it sits above all other risk controls in priority. On HOPEFX, the kill switch is accessible from the Super Admin panel. Even though live trading is currently disabled, the kill switch remains armed and ready. When trading is enabled, it is the highest-priority safety mechanism on the platform. The kill switch exists because no matter how good a trading system is, there will always be edge cases and unexpected scenarios that the system cannot handle automatically.

Scalping is a strategy where you are trying to capture tiny price movements by entering and exiting trades very quickly, sometimes holding for just seconds or minutes. The idea is that lots of small wins add up. The main challenges are execution and costs. You need fast order execution and tight spreads, because even small transaction costs can eat into profits when your targets are just a few pips. It also demands a lot of discipline and emotional control, because you are making many quick decisions in rapid succession. HOPEFX's current architecture is not really built for scalping. The ML signal engine generates signals on longer timeframes with a five-horizon forecast, and the local price feed updates at one-second intervals. Scalping would require tick-level data and sub-second execution, which the platform does not prioritize.

Hedging is about reducing risk by taking a counter-position that offsets your existing exposure. If you are holding gold long and want to protect against a price drop, you might open a short position to balance the risk. There are a few ways to do it. A direct hedge is the simplest, just opening an opposite position in the same instrument. You could also use derivatives like options or futures, or find a correlated but inversely-moving asset to offset your risk. The trade-off is that hedging costs money, including spreads, commissions, and the opportunity cost of capping your upside. It reduces downside risk but also limits how much you can profit if the market moves strongly in your favor. HOPEFX does not currently implement automatic hedging. Risk is managed instead through position limits, stop-losses, and the drawdown circuit breakers, which is a simpler but effective approach for the platform's current scope.

A pip is the smallest standard price movement in forex trading. It is how traders measure price changes. For most currency pairs, one pip equals one ten-thousandth, which is the fourth decimal place. Japanese yen pairs are the exception, where one pip is one-hundredth, the second decimal place. The value of a pip in dollar terms depends on your position size. For a standard lot of one hundred thousand units of EUR/USD, one pip is worth about ten dollars. For a mini lot of ten thousand units, it is about one dollar. For a micro lot of one thousand units, it is about one-tenth of a dollar. Knowing the pip value matters because it is how you calculate your actual profit and loss. It helps you size positions so that a certain number of pips adverse equals an acceptable dollar loss, which ties directly into the one percent risk-per-trade rule that HOPEFX uses.

Support and resistance are the backbone of technical analysis. They represent price levels where buying or selling pressure is strong enough to reverse or pause price movement. Support is where buyers have historically stepped in strongly enough to stop declines. When price falls to that level, demand picks up and pushes it back up. Resistance is the opposite. It is where selling pressure has been strong enough to halt rallies. You can identify these levels in several ways. Previous highs and lows, psychological round numbers, moving averages that act as dynamic levels, trendlines connecting consecutive swing points, and Fibonacci retracement levels. A key principle is role reversal. When price breaks through resistance, that level often becomes new support, and vice versa. It is one of the most reliable patterns in chart reading. These levels work because they reflect real supply and demand dynamics. Every time price reaches a level where it previously reversed, traders who missed the original move are watching, ready to act when it happens again.

A moving average is one of the most fundamental trend indicators. It smooths out price data by calculating a continuously updated average over a set period, which makes the underlying trend easier to see. There are two main types. A simple moving average gives equal weight to every price in the period. An exponential moving average weights recent prices more heavily, so it reacts faster to new information, which can be both a strength and a weakness depending on your approach. Traders use moving averages in several ways. To gauge trend direction, where price above a rising average suggests an uptrend. As dynamic support or resistance that moves with price. And for crossover signals, when a short-term average crosses above a longer-term average, which is often called a golden cross and seen as a bullish signal. The limitation is that moving averages are lagging indicators. They confirm trends after they have started and tend to produce no signal in sideways markets. They are a tool for confirming direction, not predicting reversals.

The RSI, or Relative Strength Index, is a momentum oscillator that measures the speed and magnitude of recent price changes. It ranges from zero to one hundred and helps identify whether an asset is overbought or oversold. The standard interpretation is that above seventy means the asset is overbought. It has risen too fast and a correction may be coming. Below thirty means it is oversold. It has fallen too fast and a bounce is possible. The fifty line is the neutral midpoint. One of the most powerful signals is divergence. If price makes a new high but the RSI does not follow, it suggests momentum is weakening and a reversal might be near. The same logic applies in reverse for lows. A caveat is that in strong trends, the RSI can stay overbought or oversold for extended periods. It is a momentum tool, not a standalone trading signal. It is most useful when combined with other indicators and price action analysis.

The MACD, or Moving Average Convergence Divergence, is a trend-following momentum indicator that shows the relationship between two moving averages of price. It has three components. The MACD line, which is the twelve-period exponential moving average minus the twenty-six-period exponential moving average. The signal line, which is a nine-period exponential moving average of the MACD line. And the histogram, which is the difference between the MACD line and signal line. The main signals come from crossovers. When the MACD line crosses above the signal line, it is a bullish signal. When it crosses below, it is bearish. The histogram is useful too. When it is growing above zero, bullish momentum is increasing. When it shrinks, momentum is weakening and a reversal may be coming. Divergence, where the MACD moves opposite to price, is another useful signal that can hint at a potential reversal before it shows up clearly in price action.

Forex is the global decentralized market where currencies are traded against each other. It is the largest financial market in the world, with trillions of dollars traded daily. Currencies always trade in pairs, a base currency and a quote currency. The exchange rate tells you how much of the quote currency you need to buy one unit of the base. For example, EUR/USD at one point zero nine means one Euro buys one point zero nine US Dollars. If you buy EUR/USD and the rate rises, you have made profit measured in pips. A few key concepts matter here. A pip is the smallest price move, usually one ten-thousandth for most pairs. The bid-ask spread is the difference between buy and sell prices and is the main cost of trading. And forex typically offers high leverage, which magnifies both gains and losses. HOPEFX tracks six symbols. XAUUSD for gold, EURUSD, GBPUSD, USDJPY, BTCUSD, and ETHUSD. Live forex trading is currently disabled, and the platform is running in paper trading mode.

Cryptocurrency is a digital asset that uses cryptography for security and operates on decentralized blockchain networks. There is no central authority controlling it. Transactions are validated collectively by a distributed network of nodes. Bitcoin was the first and remains the largest by market capitalization. It was designed as a digital store of value and a peer-to-peer payment system, with a hard cap of twenty-one million coins. Ethereum is different. It is a programmable blockchain that supports smart contracts, making it the foundation for decentralized finance, NFTs, and a whole ecosystem of applications. What makes crypto different from forex is that crypto markets trade twenty-four seven. There are no closing hours. Volatility is also much higher, with five to ten percent daily moves being common. And liquidity can be thin in smaller altcoins, leading to slippage. HOPEFX tracks BTCUSD and ETHUSD alongside forex symbols. Trading is in paper mode, so you can view live prices and monitor the market without real-money exposure.

Gold, or XAUUSD, is one of the most traded commodities globally, and for good reason. It serves as a hedge against inflation, currency devaluation, and geopolitical uncertainty. When confidence in traditional assets wavers, gold tends to hold its value or rise. Gold is often described as a safe-haven asset. During market stress or inflationary periods, investors flow into gold, which tends to rise when confidence in fiat currencies or equities declines. It also has relatively low correlation with stocks and many currencies, making it useful for portfolio diversification. HOPEFX's primary focus is XAUUSD, gold priced against the US Dollar. The platform generates trading signals for gold through its ML engine, and a reinforcement learning nuclear agent manages risk-aware position decisions. Current risk controls for gold trading on HOPEFX include a maximum of ten percent drawdown before automatic halt, a five percent maximum daily loss, three maximum open positions, five percent maximum position size, and one percent maximum risk per trade. Paper trading is active with a one hundred thousand dollar starting balance.

Fundamental analysis is about understanding the intrinsic value of an asset by examining the economic, financial, and geopolitical factors that drive supply and demand. Instead of looking at price charts, you are looking at the underlying forces that move markets. Key economic indicators include CPI, which measures inflation. Interest rates, where higher rates typically strengthen a currency by attracting capital. Employment data like non-farm payrolls, where strong employment signals economic growth. And GDP. Central bank policy, especially the Federal Reserve's FOMC decisions, is one of the biggest market movers. For gold specifically, rising real interest rates tend to weaken gold because the opportunity cost of holding a non-yielding asset increases. Falling real rates tend to support gold prices. HOPEFX's data layer provides macroeconomic context and ML features that the AI assistant can use to give context-aware trading insights. One important caveat is that the ML model's evaluation has a recorded caveat that it is leakage-contaminated, so past performance should not be taken as evidence of future edge.

Technical analysis is the study of historical price and volume data to predict future price movements. It is built on three core ideas. Price already reflects all available information. Prices move in trends that tend to persist. And history repeats because market psychology is consistent. The toolkit is broad. Trend indicators like moving averages and MACD help identify direction. Momentum oscillators like RSI and Stochastic flag overbought or oversold conditions. Volume indicators like OBV and VWAP confirm whether price moves have conviction. Price patterns, things like head and shoulders, triangles, and flags, reveal market sentiment and potential reversals. Support and resistance levels are the foundation. They are the price zones where buyers or sellers have historically been strong enough to reverse or pause price movement. On HOPEFX, the ML signal engine combines technical features, including price, volume, momentum, and volatility, into a gradient boosting model that generates directional signals for XAUUSD. The RL nuclear agent then manages position sizing and risk based on those signals.

Paper trading is simulated trading with virtual money. You get to test strategies and learn the platform without any real financial risk. It is the safest way to build skills before putting capital on the line. On HOPEFX, paper trading gives you a one hundred thousand dollar starting balance and full access to the platform. You can place trades, set orders, and monitor P&L exactly as you would with real money. The difference is that live trading is disabled, so everything is simulated. The prices are realistic. The platform uses a local price feed that generates live market ticks for XAUUSD, EURUSD, GBPUSD, USDJPY, BTCUSD, and ETHUSD at one-second intervals, seeded from historical data. The limitations are that there is no real slippage or execution risk since fills are simulated, and the psychological pressure of real money is absent. But it is still an excellent way to test strategies, build familiarity, and track performance before risking actual capital.

HOPEFX uses a gradient boosting model, specifically xgb_horizon5_v3, for trading signal generation. It is trained on historical XAUUSD data using forty-six technical features covering price, volume, momentum, and volatility. The model produces directional signals, buy, sell, or hold, with a five-horizon forecast. A reinforcement learning agent, the RL nuclear agent, then manages position sizing and risk allocation based on those signals, learning to optimize the trade-off between signal quality and risk exposure. Here is the important part. The model's evaluation has a recorded caveat that it is leakage-contaminated. That means past performance should not be taken as evidence of future edge. The platform is transparent about this rather than presenting results as proven. It is a model that needs validation, not a guaranteed money maker. The system runs in paper-only mode. It generates signals and the RL agent manages risk, but live trading is disabled until the platform owner approves enabling it.

Your HOPEFX paper trading account has a starting balance of one hundred thousand dollars. It is virtual money. No real funds are involved, and live trading is disabled. You can check your current balance and equity on the Wallet page, or view your open positions and their P&L on the Dashboard. The account operates under the platform's risk controls, including a maximum of ten percent drawdown, five percent maximum daily loss, three maximum open positions, and one percent maximum risk per trade. There is also a per-user daily quota for AI usage, so the assistant's responses are bounded to prevent excessive usage. Everything is designed so that paper trading feels like real trading, but with a safety net underneath.

Your open positions on HOPEFX are managed by the platform's risk manager, which enforces strict limits. You cannot just open unlimited trades. The system caps you at three open positions at any time, with each position limited to five percent of your account equity. Beyond the position count and size limits, there is a one percent risk-per-trade cap. Each position is sized so that if your stop-loss gets hit, the loss is no more than one percent of your account. This is what keeps a string of losing trades from destroying your account. You can view all your current positions on the Dashboard, which shows entry price, current price, P&L, and the risk metrics. The Wallet page gives you the account-level view, including balance, equity, and the overall position breakdown. Everything is running in paper trading mode, so positions are simulated. Live trading is disabled, but the risk controls are fully active and will apply when trading is enabled.

Risk management on HOPEFX is built around a layered system of hard limits that protect your account from catastrophic losses. The foundation is the one percent risk-per-trade rule. Each position is sized so that if the stop-loss gets hit, the loss is capped at one percent of your account equity. On a one hundred thousand dollar account, that is one thousand dollars at risk per trade. Beyond individual trades, the system caps you at three open positions at a time, with each position limited to five percent of account equity. This prevents over-concentration in any single trade or set of trades. At the account level, there are two circuit breakers. A ten percent drawdown limit halts all trading if equity falls ten percent from its peak. This is the primary protection against a long losing streak. A five percent maximum daily loss limit acts as an intraday backstop, preventing a single bad day from causing serious damage. There is also a stale-model block that prevents trading on outdated models, ensuring the system only operates on current, validated signals. All of these controls are active right now, even in paper trading mode. They are the safety net that ensures the platform can never lose more than a controlled amount, regardless of what happens in the market.

A trading strategy is a set of rules that defines when to enter a trade, when to exit, and how much to risk. The key elements of any strategy are entry criteria, exit criteria, and position sizing. Entry criteria determine what conditions signal a trade. This could be a technical pattern, an indicator crossover, a breakout of a key level, or a fundamental trigger. Exit criteria define when to get out, both for profit and for loss. The stop-loss is the loss exit, and the take-profit or trailing stop is the profit exit. Position sizing determines how much to trade based on the distance to the stop-loss and the acceptable risk per trade. On HOPEFX, the ML signal engine generates entry signals from a gradient boosting model trained on forty-six technical features. The RL nuclear agent then manages the exit and sizing decisions based on those signals and the platform's risk constraints. The most important thing about any strategy is that it needs to be tested and validated. Past performance is not evidence of future results, and the HOPEFX model evaluation has a recorded caveat that it is leakage-contaminated.

Volatility is a measure of how much and how quickly an asset's price moves over a given period. High volatility means prices swing widely and rapidly. Low volatility means prices move in a narrower range. Volatility is one of the most important factors in trading because it directly affects risk. A highly volatile market can produce large gains, but the same conditions can also produce large losses. Volatility also affects position sizing. When volatility is high, stops are typically placed further away to avoid being stopped out by normal price noise, which means positions are smaller for the same risk budget. On HOPEFX, the ML model uses volatility as one of its forty-six features when generating signals. The risk manager also accounts for volatility when setting position limits and stop-loss distances. Understanding volatility helps you set realistic expectations for how much price can move and how your positions might perform under different market conditions.

There are several types of orders you can use in trading. A market order is the simplest. It executes immediately at the best available price. This is what you use when you want to enter or exit right now. A limit order lets you specify a price. A buy limit order only executes if the price drops to your specified level or better. A sell limit order only executes if the price rises to your level or better. This is useful for setting up entries at specific price levels. A stop order, also called a stop-loss order, triggers a market order when price reaches a specified level. This is used to exit a position at a predetermined loss level. A stop-limit order combines both. It triggers a limit order when price hits the stop level, but the limit means the order only fills at your specified price or better, which can be both a benefit and a risk. On HOPEFX, the platform handles order execution within the risk management framework. Market orders and stop-losses are integrated with the position sizing and drawdown controls, so every order automatically respects the platform's risk limits.

Trading hours depend on the market you are trading. Forex markets are open twenty-four hours a day, five days a week, starting Sunday evening and closing Friday evening. This is because forex is a global market with trading centers around the world, including Sydney, Tokyo, London, and New York. Crypto markets are different. They trade twenty-four seven, with no closing hours and no weekend breaks. Gold and commodities typically trade through exchange hours, which vary by exchange but generally follow the major financial centers. On HOPEFX, the local price feed generates ticks continuously for all six tracked symbols, XAUUSD, EURUSD, GBPUSD, USDJPY, BTCUSD, and ETHUSD. The feed runs on a one-second interval, so you can monitor prices at any time. Live trading is currently disabled, but paper trading is available and the price feed runs continuously.

Hey there. I am the HOPEFX AI Assistant. I can dig into trading concepts, walk you through the platform, break down market topics, or just have a general conversation. Whatever you are after, I am here to help. Ask me about anything related to trading, markets, or the platform, and I will give you a thorough answer.

I am the HOPEFX AI Assistant. I am a conversational intelligence that runs on a local server inside the HOPEFX trading platform. I can talk through trading concepts, explain how the platform works, discuss markets, or handle general questions across a wide range of topics. I am here to help you understand and navigate everything the platform offers.

I can cover a pretty wide ground. On the trading side, I can explain concepts like stop-losses, take-profits, leverage, position sizing, RSI, MACD, moving averages, and support and resistance. I can talk about markets, including forex, crypto, and gold, and both fundamental and technical analysis. On the platform side, I can walk you through account details, risk controls, the ML signal engine, and paper trading. And beyond trading, I can handle general explanations, comparisons, and discussions across a range of topics. Just tell me what you are curious about and I will give you a thorough answer.
"""


def build_corpus() -> str:
    """Normalize and write the corpus to a file."""
    text = CORPUS.strip()
    text = re.sub(r"\s+", " ", text)
    with open(CORPUS_PATH, "w") as f:
        f.write(text)
    return text


# ── Training ────────────────────────────────────────────────────────────────


def set_seed(seed: int) -> None:
    """Set all random seeds for reproducibility."""
    random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def split_dataset(data: torch.Tensor, val_split: float, test_split: float, seed: int):
    """Split data into train, validation, and test segments."""
    n = len(data)
    n_test = max(int(n * test_split), 100)
    n_val = max(int(n * val_split), 100)
    n_train = n - n_val - n_test

    # Use a fixed offset based on seed for deterministic split
    offset = seed % 100
    train_data = data[offset : offset + n_train]
    val_data = data[offset + n_train : offset + n_train + n_val]
    test_data = data[offset + n_train + n_val : offset + n_train + n_val + n_test]

    return train_data, val_data, test_data


def train_model(config: TrainingConfig | None = None):
    """Train the language model with reproducible configuration."""
    if config is None:
        config = TrainingConfig()

    set_seed(config.seed)
    text = build_corpus()
    logger.info("Corpus size: %d characters", len(text))

    # Build character vocabulary
    chars = sorted(set(text))
    char_to_idx = {c: i for i, c in enumerate(chars)}
    idx_to_char = {i: c for i, c in enumerate(chars)}
    vocab_size = len(chars)
    logger.info("Vocabulary size: %d", vocab_size)

    device = torch.device("cpu")
    model = LanguageModel(
        vocab_size,
        embed_dim=config.embed_dim,
        hidden_dim=config.hidden_dim,
        num_layers=config.num_layers,
        dropout=config.dropout,
    )
    model.to(device)

    # Convert text to tensor
    full_data = torch.tensor([char_to_idx[c] for c in text], dtype=torch.long)
    train_data, val_data, test_data = split_dataset(full_data, config.val_split, config.test_split, config.seed)
    logger.info("Split: train=%d, val=%d, test=%d", len(train_data), len(val_data), len(test_data))

    optimizer = torch.optim.Adam(model.parameters(), lr=config.lr)
    criterion = nn.CrossEntropyLoss()

    total_chars = len(train_data)
    t0 = time.time()
    train_losses: list[float] = []
    val_losses: list[float] = []

    for epoch in range(config.epochs):
        model.train()
        total_loss = 0.0
        num_batches = 0

        for _ in range(config.batches_per_epoch):
            start = random.randint(0, max(total_chars - config.seq_len - 2, 0))
            batch_data = train_data[start : start + config.seq_len + 1]

            inputs = batch_data[:-1].unsqueeze(0)
            targets = batch_data[1:].unsqueeze(0)

            optimizer.zero_grad()
            outputs, _ = model(inputs)
            loss = criterion(outputs.reshape(-1, vocab_size), targets.reshape(-1))
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), config.grad_clip)
            optimizer.step()

            total_loss += loss.item()
            num_batches += 1

        train_loss = total_loss / max(num_batches, 1)
        train_losses.append(train_loss)

        # Validation loss
        model.eval()
        val_loss = 0.0
        val_batches = 0
        with torch.no_grad():
            for _ in range(min(50, max(len(val_data) // (config.seq_len * 2), 1))):
                start = random.randint(0, max(len(val_data) - config.seq_len - 2, 0))
                batch_data = val_data[start : start + config.seq_len + 1]
                inputs = batch_data[:-1].unsqueeze(0)
                targets = batch_data[1:].unsqueeze(0)
                outputs, _ = model(inputs)
                v_loss = criterion(outputs.reshape(-1, vocab_size), targets.reshape(-1))
                val_loss += v_loss.item()
                val_batches += 1
        val_loss = val_loss / max(val_batches, 1)
        val_losses.append(val_loss)

        elapsed = time.time() - t0
        logger.info(
            "Epoch %d/%d — Train Loss: %.4f — Val Loss: %.4f — Time: %.1fs",
            epoch + 1,
            config.epochs,
            train_loss,
            val_loss,
            elapsed,
        )

    # Overfitting detection
    final_train = train_losses[-1] if train_losses else 0
    final_val = val_losses[-1] if val_losses else 0
    overfitting_detected = final_val > final_train * (1 + config.overfit_threshold)
    if overfitting_detected:
        logger.warning(
            "Overfitting detected: val_loss (%.4f) exceeds train_loss (%.4f) by more than %.0f%%",
            final_val,
            final_train,
            config.overfit_threshold * 100,
        )
    else:
        logger.info("No overfitting detected (val_loss %.4f, train_loss %.4f)", final_val, final_train)

    # Test loss
    model.eval()
    test_loss = 0.0
    test_batches = 0
    with torch.no_grad():
        for _ in range(min(50, max(len(test_data) // (config.seq_len * 2), 1))):
            start = random.randint(0, max(len(test_data) - config.seq_len - 2, 0))
            batch_data = test_data[start : start + config.seq_len + 1]
            inputs = batch_data[:-1].unsqueeze(0)
            targets = batch_data[1:].unsqueeze(0)
            outputs, _ = model(inputs)
            t_loss = criterion(outputs.reshape(-1, vocab_size), targets.reshape(-1))
            test_loss += t_loss.item()
            test_batches += 1
    test_loss = test_loss / max(test_batches, 1)
    logger.info("Final test loss: %.4f", test_loss)

    # Save model with provenance
    checkpoint = {
        "model_state": model.state_dict(),
        "char_to_idx": char_to_idx,
        "idx_to_char": {str(k): v for k, v in idx_to_char.items()},
        "vocab_size": vocab_size,
        "embed_dim": config.embed_dim,
        "hidden_dim": config.hidden_dim,
        "num_layers": config.num_layers,
        "dropout": config.dropout,
        "version": config.version,
        "training_config": config.to_dict(),
        "metrics": {
            "final_train_loss": final_train,
            "final_val_loss": final_val,
            "final_test_loss": test_loss,
            "overfitting_detected": overfitting_detected,
            "train_losses": train_losses,
            "val_losses": val_losses,
        },
        "provenance": {
            "corpus_size": len(text),
            "vocab_size": vocab_size,
            "seed": config.seed,
            "trained_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "torch_version": torch.__version__,
            "model_version": config.version,
        },
    }
    torch.save(checkpoint, MODEL_PATH)
    logger.info("Model saved to %s (version %s)", MODEL_PATH, config.version)

    # Save provenance
    with open(PROVENANCE_PATH, "w") as f:
        json.dump(checkpoint["provenance"], f, indent=2)
    logger.info("Provenance saved to %s", PROVENANCE_PATH)

    return model, char_to_idx, idx_to_char, checkpoint


# ── Generation ──────────────────────────────────────────────────────────────


class TextGenerator:
    """Loads a trained model and generates text from a prompt."""

    def __init__(self, model_path: str | os.PathLike = MODEL_PATH):
        self.model = None
        self.char_to_idx: dict[str, int] = {}
        self.idx_to_char: dict[int, str] = {}
        self.vocab_size = 0
        self.version = "unknown"
        self.metrics: dict[str, Any] = {}
        self._load(model_path)

    def _load(self, model_path: str | os.PathLike):
        model_path = str(model_path)
        if not os.path.isfile(model_path):
            logger.warning("Model file not found at %s", model_path)
            return
        try:
            checkpoint = torch.load(model_path, map_location="cpu", weights_only=False)

            # Compatibility check
            if "model_state" not in checkpoint:
                raise ValueError("Checkpoint missing 'model_state' — incompatible format")

            self.char_to_idx = checkpoint["char_to_idx"]
            self.idx_to_char = {int(k): v for k, v in checkpoint["idx_to_char"].items()}
            self.vocab_size = checkpoint["vocab_size"]
            self.version = checkpoint.get("version", "unknown")
            self.metrics = checkpoint.get("metrics", {})

            self.model = LanguageModel(
                self.vocab_size,
                embed_dim=checkpoint.get("embed_dim", 128),
                hidden_dim=checkpoint.get("hidden_dim", 256),
                num_layers=checkpoint.get("num_layers", 2),
                dropout=checkpoint.get("dropout", 0.3),
            )
            self.model.load_state_dict(checkpoint["model_state"])
            self.model.eval()
            logger.info("Loaded neural language model v%s: %d chars in vocab", self.version, self.vocab_size)
        except Exception as exc:
            logger.error("Failed to load model: %s", exc)
            self.model = None

    @property
    def available(self) -> bool:
        return self.model is not None

    def generate(self, prompt: str, max_length: int = 600, temperature: float = 0.8) -> str:
        """Generate text continuation from a prompt."""
        if self.model is None:
            return ""

        model = self.model

        prompt_ids = [self.char_to_idx.get(c, 0) for c in prompt]
        if len(prompt_ids) < _MIN_PROMPT_IDS:
            prompt_ids = [0, 0]

        context = prompt_ids[-120:]
        generated = list(context)
        hidden = None

        with torch.no_grad():
            for _ in range(max_length):
                if len(generated) <= len(context):
                    inputs = torch.tensor(generated, dtype=torch.long).unsqueeze(0)
                else:
                    last_char = torch.tensor([generated[-1]], dtype=torch.long).unsqueeze(0)
                    inputs = last_char

                outputs, hidden = model(inputs, hidden)
                probs = torch.softmax(outputs[0, -1], dim=0)

                if temperature < 1.0:
                    probs = probs ** (1.0 / temperature)
                    probs = probs / probs.sum()

                next_idx = torch.multinomial(probs, 1).item()
                generated.append(next_idx)

                if len(generated) > len(context) + 10:
                    char = self.idx_to_char.get(next_idx, "")
                    if char in ".!?":
                        text_so_far = "".join(self.idx_to_char.get(i, "") for i in generated[len(context) :])
                        if len(text_so_far.strip()) > _MIN_GENERATED_CHARS:
                            break

        new_text = "".join(self.idx_to_char.get(i, "") for i in generated[len(context) :])
        return new_text.strip()

    def test_quality(self, prompts: list[str] | None = None, repetition_threshold: float = 0.5) -> dict[str, Any]:
        """Test generation quality and detect repetition."""
        if self.model is None:
            return {"available": False, "error": "Model not loaded"}

        if prompts is None:
            prompts = ["A stop-loss is", "Leverage means", "Gold is"]

        results = []
        for prompt in prompts:
            text = self.generate(prompt, max_length=400, temperature=0.8)
            # Repetition detection: check if any sentence repeats
            sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) > _MIN_SENTENCE_CHARS]
            repeat_count = 0
            for i, s in enumerate(sentences):
                if s in sentences[i + 1 :]:
                    repeat_count += 1
            repetition_rate = repeat_count / max(len(sentences), 1)
            results.append(
                {
                    "prompt": prompt,
                    "response": text[:300],
                    "length": len(text),
                    "sentences": len(sentences),
                    "repetition_rate": repetition_rate,
                    "has_repetition": repetition_rate > repetition_threshold,
                }
            )

        avg_repetition = sum(r["repetition_rate"] for r in results) / len(results)
        return {
            "available": True,
            "version": self.version,
            "results": results,
            "avg_repetition_rate": avg_repetition,
            "quality_acceptable": avg_repetition < repetition_threshold,
        }


# ── CLI ─────────────────────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(description="Neural text model for HOPEFX AI Assistant")
    sub = parser.add_subparsers(dest="command")

    train_p = sub.add_parser("train", help="Train the model")
    train_p.add_argument("--epochs", type=int, default=30)
    train_p.add_argument("--seed", type=int, default=42)
    train_p.add_argument("--seq-len", type=int, default=120)
    train_p.add_argument("--batch-size", type=int, default=64)
    train_p.add_argument("--lr", type=float, default=0.002)

    test_p = sub.add_parser("test", help="Test generation quality")
    test_p.add_argument("--model", type=str, default=str(MODEL_PATH))

    gen_p = sub.add_parser("generate", help="Generate text from a prompt")
    gen_p.add_argument("prompt", type=str)
    gen_p.add_argument("--model", type=str, default=str(MODEL_PATH))

    args = parser.parse_args()

    if args.command == "train":
        config = TrainingConfig(
            epochs=args.epochs,
            seed=args.seed,
            seq_len=args.seq_len,
            batch_size=args.batch_size,
            lr=args.lr,
        )
        train_model(config)
    elif args.command == "test":
        gen = TextGenerator(args.model)
        if gen.available:
            result = gen.test_quality()
            print(json.dumps(result, indent=2))
        else:
            print(json.dumps({"available": False, "error": "Model not loaded"}))
    elif args.command == "generate":
        gen = TextGenerator(args.model)
        if gen.available:
            print(gen.generate(args.prompt, max_length=500))
        else:
            print("Model not loaded. Run: python3 neural_text_model.py train", file=__import__("sys").stderr)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
