#!/usr/bin/env python3
"""Create review-only PNG charts from Arena candidate and simulation artifacts."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

BG = "#0b1220"
PANEL = "#111c2e"
TEXT = "#e8eef7"
MUTED = "#9fb0c5"
BLUE = "#6ea8fe"
ORANGE = "#ffb86b"
RED = "#ff7b8a"
GREEN = "#52d273"


def style(ax, title: str, subtitle: str | None = None):
    ax.set_facecolor(PANEL)
    ax.set_title(title, color=TEXT, loc="left", fontsize=15, fontweight="bold", pad=14)
    if subtitle:
        ax.text(0, 1.01, subtitle, transform=ax.transAxes, color=MUTED, fontsize=9, va="bottom")
    ax.tick_params(colors=MUTED, labelsize=9)
    for spine in ax.spines.values():
        spine.set_color("#2a3a52")
    ax.grid(axis="y", color="#24344c", alpha=0.7, linewidth=0.7)
    ax.set_axisbelow(True)


def save(fig, path: Path):
    fig.patch.set_facecolor(BG)
    fig.savefig(path, dpi=180, bbox_inches="tight", facecolor=BG)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--simulation", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    cand = json.loads(args.candidate.read_text())
    sim = json.loads((args.simulation / "metrics.json").read_text())
    cal = json.loads((args.candidate.parent / "calibration_report.json").read_text())
    oos = cand["oos"]

    fig, ax = plt.subplots(figsize=(9, 5))
    style(
        ax,
        "OOS directional accuracy",
        "Fresh approved-spot candidate | 2024-10-29 → 2026-10-25 | lower is better only for the baseline gap",
    )
    labels = ["Candidate", "Majority baseline", "Balanced baseline"]
    vals = [oos["accuracy"], oos["majority_baseline_accuracy"], 0.4742]
    bars = ax.bar(labels, [v * 100 for v in vals], color=[BLUE, ORANGE, "#778da9"], width=0.58)
    ax.axhline(50, color=MUTED, linestyle="--", linewidth=0.8)
    ax.set_ylabel("Accuracy (%)", color=MUTED)
    ax.set_ylim(0, 75)
    for bar, val in zip(bars, vals, strict=False):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 1.2,
            f"{val * 100:.1f}%",
            ha="center",
            color=TEXT,
            fontsize=11,
            fontweight="bold",
        )
    ax.text(
        0.99,
        0.03,
        "Candidate does not beat majority baseline",
        transform=ax.transAxes,
        ha="right",
        color=RED,
        fontsize=10,
        fontweight="bold",
    )
    save(fig, args.out_dir / "oos_accuracy.png")

    fig, ax = plt.subplots(figsize=(9, 5))
    style(ax, "Execution-cost slippage reference", "Review-only sample statistics; not account-specific evidence")
    stats = {"Mean": 2.2416666667, "Median": 2.2, "P95": 3.6, "P99": 3.6}
    bars = ax.bar(list(stats), list(stats.values()), color=[BLUE, "#8fb3ff", ORANGE, RED], width=0.58)
    ax.set_ylabel("Slippage (bps per side)", color=MUTED)
    ax.set_ylim(0, 4.5)
    for bar, val in zip(bars, stats.values(), strict=False):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 0.12,
            f"{val:.2f}",
            ha="center",
            color=TEXT,
            fontsize=11,
            fontweight="bold",
        )
    ax.text(
        0.99,
        0.03,
        "Synthetic review input used only in the simulation",
        transform=ax.transAxes,
        ha="right",
        color=ORANGE,
        fontsize=9,
    )
    save(fig, args.out_dir / "slippage_statistics.png")

    fig, ax = plt.subplots(figsize=(9, 5))
    style(ax, "Probability calibration", "Fresh approved-spot candidate | lower is better for ECE and Brier")
    labels = ["ECE", "Brier"]
    vals = [cal["ece"], cal["brier"]]
    bars = ax.bar(labels, vals, color=[ORANGE, BLUE], width=0.58)
    ax.set_ylabel("Score", color=MUTED)
    ax.set_ylim(0, max(vals) * 1.35)
    for bar, val in zip(bars, vals, strict=False):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 0.006,
            f"{val:.3f}",
            ha="center",
            color=TEXT,
            fontsize=11,
            fontweight="bold",
        )
    ax.text(0.99, 0.03, f"OOS n={cal['n_samples']}", transform=ax.transAxes, ha="right", color=MUTED, fontsize=9)
    save(fig, args.out_dir / "calibration_metrics.png")

    trades = pd.read_csv(args.simulation / "trades.csv", parse_dates=["exit_timestamp_utc"])
    fig, ax = plt.subplots(figsize=(10, 5.5))
    style(
        ax,
        "Simulated OOS equity trajectory",
        "Research simulation only | 571 trades | fixed 5-bar hold | review-only slippage assumption",
    )
    ax.plot(trades["exit_timestamp_utc"], trades["equity_usd"], color=GREEN, linewidth=1.8, label="Simulated equity")
    ax.fill_between(
        trades["exit_timestamp_utc"],
        trades["peak_equity_usd"],
        trades["equity_usd"],
        color=RED,
        alpha=0.16,
        label="Drawdown",
    )
    ax.axhline(100000, color=MUTED, linestyle="--", linewidth=0.8)
    ax.set_ylabel("Equity (USD)", color=MUTED)
    ax.legend(frameon=False, labelcolor=TEXT, loc="upper left")
    ax.text(
        0.99,
        0.03,
        f"Net P&L ${sim['net_pnl_usd']:+,.0f} | Max DD {sim['max_drawdown_pct']:.1f}%",
        transform=ax.transAxes,
        ha="right",
        color=TEXT,
        fontsize=10,
    )
    fig.autofmt_xdate()
    save(fig, args.out_dir / "pnl_trajectory.png")

    print("generated", ", ".join(str(p) for p in sorted(args.out_dir.glob("*.png"))))


if __name__ == "__main__":
    main()
