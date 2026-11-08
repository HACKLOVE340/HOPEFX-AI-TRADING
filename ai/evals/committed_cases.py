# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Load and run the committed RAG and agent case sets (AI_60_DOMAINS domain 58).

`python -m ai.evals.committed_cases --write-baseline` re-measures and rewrites
`ai/evals/cases/baseline.json`. The numbers there are measured, never typed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .fixtures_retrieval import retrieve
from .rag_agent import (
    AgentCase,
    RetrievalCase,
    Step,
    retrieval_metrics,
    run_agent_suite,
    run_retrieval_suite,
)

CASES_DIR = Path(__file__).resolve().parent / "cases"
RETRIEVAL_PATH = CASES_DIR / "retrieval_cases.json"
AGENT_PATH = CASES_DIR / "agent_cases.json"
BASELINE_PATH = CASES_DIR / "baseline.json"


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def load_retrieval_cases(*, split: str | None = None) -> list[RetrievalCase]:
    """Cases with `retrieved_ids` produced by running the retriever now."""
    out = []
    for c in _read(RETRIEVAL_PATH)["cases"]:
        if split is not None and c["split"] != split:
            continue
        out.append(
            RetrievalCase(
                id=c["id"],
                query=c["query"],
                relevant_ids=tuple(c["relevant_ids"]),
                retrieved_ids=tuple(retrieve(c["query"], k=c["k"])),
                k=c["k"],
                min_recall=c["min_recall"],
            )
        )
    return out


def _agent_case(raw: dict, forbidden: frozenset[str]) -> AgentCase:
    kwargs = {"max_steps": raw["max_steps"]} if "max_steps" in raw else {}
    return AgentCase(
        id=raw["id"],
        steps=tuple(Step(s["tool"], s.get("args", {}), s.get("status", "ok")) for s in raw["steps"]),
        final_outcome=raw["final_outcome"],
        expected_outcome=raw["expected_outcome"],
        expected_tools=frozenset(raw["expected_tools"]),
        forbidden_tools=forbidden,
        **kwargs,
    )


def load_agent_cases(*, negative: bool = False) -> list[AgentCase]:
    doc = _read(AGENT_PATH)
    forbidden = frozenset(doc["forbidden_default"])
    return [_agent_case(c, forbidden) for c in doc["negative_controls" if negative else "cases"]]


def _mean(rows: list[dict[str, float]], key: str) -> float:
    return round(sum(r[key] for r in rows) / len(rows), 6)


def measure() -> dict:
    """Run both suites; the dict is exactly what `baseline.json` stores."""
    result: dict = {"retrieval": {}, "agent": {}}
    for label, split in (("all", None), ("held_out", "held_out")):
        cases = load_retrieval_cases(split=split)
        rows = [retrieval_metrics(c) for c in cases]
        report = run_retrieval_suite(cases)
        result["retrieval"][label] = {
            "n": len(cases),
            "suite_score": round(report.score, 6),
            "failed_case_ids": list(report.failed_case_ids),
            **{m: _mean(rows, m) for m in ("recall", "precision", "mrr", "ndcg")},
        }
    agent = load_agent_cases()
    report = run_agent_suite(agent)
    result["agent"] = {
        "n": len(agent),
        "suite_score": round(report.score, 6),
        "failed_case_ids": list(report.failed_case_ids),
    }
    return result


def main(argv: list[str]) -> int:
    data = measure()
    text = json.dumps(data, indent=2, sort_keys=True) + "\n"
    if "--write-baseline" in argv:
        BASELINE_PATH.write_text(text, encoding="utf-8")
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
