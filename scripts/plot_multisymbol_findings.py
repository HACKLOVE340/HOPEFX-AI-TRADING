#!/usr/bin/env python3
"""Two figures for the multi-symbol brief, drawn from the archived reports.

Nothing here computes a score. Both figures read a `walk_forward_report.json` or
an `attribution_report.json` that a training run wrote, so a figure cannot
disagree with the report it illustrates — regenerating the reports regenerates
the pictures.

    python scripts/plot_multisymbol_findings.py

Figure 1 — per-symbol OOS accuracy against the same-window majority baseline,
for the baseline feature set and the macro/institutional one. The gap is the
whole point: every bar under its own baseline is a symbol where predicting
"up" every day would have scored better.
Figure 2 — the macro/institutional model's SHAP ranking (exact linear SHAP on
the standardised log-odds, mean background) beside permutation AUC loss, because
agreement between an attribution method and an ablation is the only reason to
believe either.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
BASE_REPORT = ROOT / "ml/saved_models/candidates/adaptive_multisymbol_h10_20261105/walk_forward_report.json"
MACRO_REPORT = (
    ROOT / "ml/saved_models/candidates/adaptive_multisymbol_macro_institutional_h10_20261105/walk_forward_report.json"
)
MACRO_ATTRIBUTION = (
    ROOT / "ml/saved_models/candidates/adaptive_multisymbol_macro_institutional_h10_20261105/attribution_report.json"
)
FIGURES = ROOT / "docs/ml/figures"

INK = "#1b1b1f"
MUTED = "#6b6b76"
BASELINE = "#b8b8c4"
BASELINE_SET = "#4c6ef5"
MACRO_SET = "#12b886"
BEHIND = "#e03131"

#: Gold and the two crypto symbols are the ones the loss-function work is about,
#: so they are named on the figure rather than left to the reader's eye.
FOCUS = {"XAUUSD", "BTCUSD", "ETHUSD"}


def _load(path: Path) -> dict:
    if not path.exists():
        raise SystemExit(f"missing report: {path.relative_to(ROOT)} — run the trainer first")
    return json.loads(path.read_text())


def figure_accuracy_vs_baseline() -> Path:
    base = _load(BASE_REPORT)
    macro = _load(MACRO_REPORT)
    symbols = sorted(base["per_symbol"])
    rows = []
    for symbol in symbols:
        b = base["per_symbol"][symbol]
        m = macro["per_symbol"][symbol]
        rows.append(
            {
                "symbol": symbol,
                "baseline_acc": b["oos_accuracy"],
                "macro_acc": m["oos_accuracy"],
                "majority": b["oos_majority_baseline_accuracy"],
                "n": b["oos_n"],
            }
        )

    x = np.arange(len(rows))
    width = 0.27
    fig, ax = plt.subplots(figsize=(11.2, 5.6), dpi=200)
    ax.bar(
        x - width, [r["majority"] for r in rows], width * 0.92, color=BASELINE, label="always-up baseline (same window)"
    )
    ax.bar(
        x,
        [r["baseline_acc"] for r in rows],
        width * 0.92,
        color=BASELINE_SET,
        label="adaptive ensemble, baseline features",
    )
    ax.bar(
        x + width,
        [r["macro_acc"] for r in rows],
        width * 0.92,
        color=MACRO_SET,
        label="adaptive ensemble, macro/institutional",
    )

    for i, r in enumerate(rows):
        best = max(r["baseline_acc"], r["macro_acc"])
        gap = best - r["majority"]
        ax.annotate(
            f"{gap * 100:+.1f}",
            (i, max(r["majority"], best) + 0.004),
            ha="center",
            va="bottom",
            fontsize=7.5,
            color=BEHIND if gap < 0 else INK,
            fontweight="bold" if gap < 0 else "normal",
        )

    ax.axhline(0.5, color=MUTED, linewidth=0.8, linestyle=":")
    ax.text(-0.45, 0.5006, "coin flip", fontsize=7, color=MUTED, ha="left", va="bottom")

    ax.set_xticks(x)
    ax.set_xticklabels([r["symbol"] for r in rows], fontsize=9)
    for tick, r in zip(ax.get_xticklabels(), rows, strict=False):
        if r["symbol"] in FOCUS:
            tick.set_fontweight("bold")
    ax.set_ylabel("OOS accuracy (purged walk-forward, h=10)", fontsize=9)
    ax.set_ylim(0.40, 0.60)
    fig.suptitle(
        "Most symbols lose to predicting 'up' every day — the labels are the gap",
        fontsize=11.5,
        x=0.01,
        ha="left",
        y=0.985,
        color=INK,
    )
    fig.text(
        0.01,
        0.938,
        "Number above each group is the better of the two models minus its own majority baseline; "
        "negative means a constant predictor wins on that symbol, positive means the model does.",
        fontsize=8,
        color=MUTED,
    )
    ax.legend(frameon=False, fontsize=8.5, loc="upper right", ncol=1)
    ax.grid(axis="y", color="#e9e9ef", linewidth=0.7)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.spines["left"].set_color("#d5d5dd")
    ax.spines["bottom"].set_color("#d5d5dd")

    pooled_base = base["pooled"]
    pooled_macro = macro["pooled"]
    foot = (
        f"Pooled: baseline features {pooled_base['oos_accuracy']:.4f} vs baseline {pooled_base['oos_majority_baseline_accuracy']:.4f} "
        f"(AUC {pooled_base['oos_auc']:.4f}); macro/institutional {pooled_macro['oos_accuracy']:.4f} vs "
        f"{pooled_macro['oos_majority_baseline_accuracy']:.4f} (AUC {pooled_macro['oos_auc']:.4f}). "
        f"n = {sum(r['n'] for r in rows):,} OOS rows across 8 symbols."
    )
    fig.text(0.01, 0.015, foot, fontsize=7.4, color=MUTED)
    fig.tight_layout(rect=(0, 0.035, 1, 0.925))
    out = FIGURES / "multisymbol_oos_accuracy_vs_majority.png"
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    return out


def figure_shap_ranking() -> Path:
    attribution = _load(MACRO_ATTRIBUTION)
    shap_rows = attribution["pooled_weighted_mean_abs_shap"][:15]
    perm = {r["feature"]: r["mean_auc_loss"] for r in attribution["diagnostic_suffix"]["permutation_importance"]}

    names = [r["feature"] for r in shap_rows][::-1]
    shap_values = [r["weighted_mean_abs_shap"] for r in shap_rows][::-1]
    perm_values = [perm.get(n, 0.0) for n in names]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.4, 6.0), dpi=200, sharey=True)
    y = np.arange(len(names))
    ax1.barh(y, shap_values, color=MACRO_SET, height=0.72)
    ax2.barh(y, perm_values, color=BASELINE_SET, height=0.72)
    ax1.set_yticks(y)
    ax1.set_yticklabels(names, fontsize=8)
    ax1.set_xlabel("mean |SHAP| (log-odds, weighted across experts)", fontsize=8.5)
    ax2.set_xlabel("AUC loss when shuffled (diagnostic suffix)", fontsize=8.5)
    ax1.set_title("SHAP ranking — macro/institutional model", fontsize=10.5, loc="left")
    ax2.set_title("Permutation ablation — does the ranking survive?", fontsize=10.5, loc="left")

    for ax in (ax1, ax2):
        ax.grid(axis="x", color="#e9e9ef", linewidth=0.7)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        ax.spines["left"].set_color("#d5d5dd")
        ax.spines["bottom"].set_color("#d5d5dd")

    oos = attribution["oos_reference"]
    fig.suptitle(
        "Institutional microstructure carries the model — and it still does not clear the gate",
        fontsize=11.5,
        x=0.01,
        ha="left",
        y=0.985,
        color=INK,
    )
    negative = [
        r["feature"] for r in attribution["diagnostic_suffix"]["permutation_importance"] if r["mean_auc_loss"] < 0
    ]
    fig.text(
        0.01,
        0.055,
        f"Attribution explains the fitted candidate ({attribution['feature_set']}); it is not independent OOS evidence. "
        f"Reported OOS: accuracy {oos['accuracy']:.4f} vs majority {oos['majority_baseline']:.4f}, "
        f"AUC {oos['auc']:.4f} (lower bound {oos['auc_ci_low']:.4f}).",
        fontsize=7.4,
        color=MUTED,
    )
    fig.text(
        0.01,
        0.018,
        f"{len(negative)} of {len(perm)} features have NEGATIVE permutation loss — shuffling them improved AUC on the "
        f"diagnostic suffix ({', '.join(negative[:3])}{', …' if len(negative) > 3 else ''}). "
        "A model that uses a feature in the wrong direction is a model whose coefficients are not stable.",
        fontsize=7.4,
        color=BEHIND,
    )
    fig.tight_layout(rect=(0, 0.075, 1, 0.95))
    out = FIGURES / "macro_institutional_shap_ranking.png"
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    return out


def main() -> int:
    FIGURES.mkdir(parents=True, exist_ok=True)
    for path in (figure_accuracy_vs_baseline(), figure_shap_ranking()):
        print(path.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
