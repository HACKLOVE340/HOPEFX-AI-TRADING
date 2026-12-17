"""What the model card may say about edge, read from the registry itself.

Stdlib only. `ml/saved_models/registry.json` records under ``serving`` whether
any version passed the promotion gate and, for the paper-only model, why its
recorded accuracy is not evidence of edge. The model card shows that record
instead of the old hand-written accuracy claims. Edge is decided by Gate M and
the pre-registered studies, never by this helper, so ``evidence_of_edge`` is
always False here.
"""

from __future__ import annotations

from typing import Any


def edge_evidence(registry: dict[str, Any]) -> dict[str, Any]:
    serving = registry.get("serving") if isinstance(registry, dict) else None
    serving = serving if isinstance(serving, dict) else {}
    paper = serving.get("paper") if isinstance(serving.get("paper"), dict) else {}
    return {
        "evidence_of_edge": False,
        "promoted": serving.get("promoted"),
        "promotion_reason": serving.get("reason"),
        "assessed_at": serving.get("assessed_at"),
        "paper_version": paper.get("version"),
        "label": paper.get("label"),
        "caveat": paper.get("caveat"),
        "source": "ml/saved_models/registry.json serving block; edge is decided by Gate M",
    }


def known_limitations(registry: dict[str, Any]) -> list[str]:
    ev = edge_evidence(registry)
    out: list[str] = []
    if ev["promoted"] is None:
        out.append(
            "No model version has passed the promotion gate; the served model is paper-only "
            "and its recorded accuracy is not evidence of edge."
        )
    if ev["caveat"]:
        out.append(str(ev["caveat"]))
    out.append(
        "No pre-registered strategy study has shown an edge after costs (Gate M ledger, "
        "docs/audit/evidence/gate_m_trials.jsonl)."
    )
    out.append("Model is trained on daily bars only. Intraday volatility is not captured.")
    return out
