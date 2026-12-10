# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Tool-call reliability of the local models the chat actually runs.

Measures, for a model served over the Ollama ``/api/generate`` request shape
the gateway's adapter sends (``ai/gateway/adapters.py::OllamaAdapter._body``):

* **format validity** — did the reply follow the protocol at all, and which
  failure shape it took (malformed JSON, an unclosed tag as when
  ``num_predict`` cuts a call, a call inside a fenced code block, prose
  followed by a call);
* **tool selection** — the right tool, or correctly none;
* **argument validity** — required arguments present, no unknown ones, and
  (for the platform cases) the values the case expects;
* **abstention** — no call when no listed tool fits.

Two case sets, never mixed:

1. ``ai/evals/cases/chat_tool_selection_v1.json`` — 44 hand-labelled messages
   over the real chat tools, frozen before the deterministic selector existed.
   The selector decision (``docs/ai/GENERATIVE_UI.md``) rests on this set.
2. A seeded sample of **xlam-function-calling-60k** (Salesforce APIGen,
   CC-BY-4.0, read from the owner's bucket
   ``Hopefx/multimodal-knowledge-agent-bucket``). Foreign tools: it measures
   general protocol discipline, not our selection. Only single-answer rows
   with at most four tools; abstention rows are made by removing the gold
   tool from the menu. Only row ids and a sha256 of the source file are
   committed, never the data.

Three planning modes:

* ``text`` — the production textual protocol: ``agentic.protocol_text()``;
* ``schema`` — the same tools as an Ollama ``format`` JSON schema whose
  ``tool`` field is an enum including ``"none"`` (constrained decoding);
* ``deterministic`` — ``ai.generative_ui.intent.select`` (platform cases only).

Every rate is reported with its count and a 95% Wilson interval. Nothing here
claims a rate that was not measured; a mode that was not run is absent.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import re
import time
import urllib.request
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PLATFORM_CASES = Path(__file__).with_name("cases") / "chat_tool_selection_v1.json"
NUM_PREDICT = 160

_CALL = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)
_OPEN = re.compile(r"<tool_call>", re.I)
_FENCE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S)


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for k successes out of n."""
    if n <= 0:
        return (0.0, 1.0)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4))


def rate(k: int, n: int) -> dict[str, Any]:
    return {"k": k, "n": n, "rate": round(k / n, 4) if n else None, "ci95": wilson(k, n)}


# ── output classification ───────────────────────────────────────────────────


@dataclass
class Parsed:
    #: call | none | malformed | unclosed | fenced | prose_then_call
    shape: str
    tool: str | None = None
    params: dict[str, Any] = field(default_factory=dict)


def _payload(raw: str) -> tuple[str | None, dict[str, Any]] | None:
    try:
        obj = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(obj, dict):
        return None
    name = obj.get("tool") or obj.get("name")
    params = obj.get("params") if isinstance(obj.get("params"), dict) else obj.get("arguments")
    return (str(name) if name else None, params if isinstance(params, dict) else {})


def classify_text(text: str) -> Parsed:
    """Classify a reply to the textual ``<tool_call>`` protocol."""
    body = text or ""
    match = _CALL.search(body)
    if match:
        got = _payload(match.group(1))
        if got is None or not got[0]:
            return Parsed("malformed")
        prose = body[: match.start()].strip()
        return Parsed("prose_then_call" if prose else "call", got[0], got[1])
    if _OPEN.search(body):
        return Parsed("unclosed")
    fenced = _FENCE.search(body)
    if fenced and _payload(fenced.group(1)) and _payload(fenced.group(1))[0]:
        got = _payload(fenced.group(1))
        return Parsed("fenced", got[0], got[1])
    return Parsed("none")


def classify_schema(text: str) -> Parsed:
    """Classify a reply produced under a JSON-schema ``format``."""
    got = _payload((text or "").strip())
    if got is None:
        return Parsed("malformed")
    name = got[0]
    if not name or name == "none":
        return Parsed("none")
    return Parsed("call", name, got[1])


# ── prompts ─────────────────────────────────────────────────────────────────


def _menu_lines(tools: list[dict[str, Any]]) -> list[str]:
    lines = []
    for tool in tools:
        params = tool.get("parameters") or {}
        spec = ", ".join(f"{k} ({(v or {}).get('type', 'any')})" for k, v in params.items()) or "none"
        lines.append(f"- {tool['name']}: {tool.get('description', '')[:160]} Params: {spec}.")
    return lines


def text_prompt(menu: str, message: str) -> str:
    return f"{menu}\n\nUser message: {message}"


def generic_text_menu(tools: list[dict[str, Any]]) -> str:
    """The production protocol's wording, over foreign tools (xlam)."""
    head = [
        "## Tools you may call",
        "To use a tool, reply with ONLY one line:",
        '<tool_call>{"tool": "<name>", "params": {...}}</tool_call>',
        "and nothing else. Use a tool only when the request needs it; otherwise answer in plain text.",
    ]
    return "\n".join(head + _menu_lines(tools))


def schema_prompt(tools: list[dict[str, Any]], message: str) -> str:
    return "\n".join(
        [
            'Choose the one tool that answers the user\'s message, with its params, or "none" if no tool fits.',
            'Reply as JSON: {"tool": <name or "none">, "params": {...}}.',
            "Tools:",
            *_menu_lines(tools),
            "",
            f"User message: {message}",
        ]
    )


def schema_for(names: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {"tool": {"type": "string", "enum": [*names, "none"]}, "params": {"type": "object"}},
        "required": ["tool", "params"],
    }


# ── model transport: the gateway adapter's Ollama request shape ─────────────


def ollama_generate(url: str, model: str, prompt: str, *, fmt: Any = None, timeout: float = 300.0) -> dict[str, Any]:
    body: dict[str, Any] = {"model": model, "prompt": prompt, "stream": False, "options": {"num_predict": NUM_PREDICT}}
    if fmt is not None:
        body["format"] = fmt
    request = urllib.request.Request(
        url.rstrip("/") + "/api/generate",
        data=json.dumps(body).encode(),
        headers={"content-type": "application/json"},
    )
    started = time.perf_counter()
    with urllib.request.urlopen(request, timeout=timeout) as resp:
        out = json.loads(resp.read())
    out["_wall_s"] = round(time.perf_counter() - started, 3)
    return out


# ── platform cases ──────────────────────────────────────────────────────────


def load_platform_cases() -> list[dict[str, Any]]:
    return json.loads(PLATFORM_CASES.read_text(encoding="utf-8"))["cases"]


def platform_tools() -> list[dict[str, Any]]:
    from ai.assistant.agentic import CHAT_TOOLS

    return [
        {
            "name": name,
            "description": tool.description,
            "parameters": {p: {"type": t.__name__} for p, (t, _d) in tool.params.items()},
        }
        for name, tool in CHAT_TOOLS.items()
    ]


def _norm_symbol(value: Any) -> str:
    return re.sub(r"[^A-Z]", "", str(value or "").upper())


def platform_params_ok(expected: dict[str, Any], got: dict[str, Any]) -> bool:
    for key, want in expected.items():
        have = got.get(key)
        if key == "symbol":
            if _norm_symbol(have) != _norm_symbol(want):
                return False
        elif key == "limit":
            try:
                if int(have) != int(want):
                    return False
            except (TypeError, ValueError):
                return False
        elif str(have).lower() != str(want).lower():
            return False
    return True


def score_platform(records: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(records)
    shapes = Counter(r["shape"] for r in records)
    usable = sum(1 for r in records if r["shape"] in ("call", "none"))
    correct_tool = sum(1 for r in records if r["chosen"] == r["expected"])
    tool_cases = [r for r in records if r["expected"] is not None]
    none_cases = [r for r in records if r["expected"] is None]
    correct_with_args = sum(1 for r in tool_cases if r["chosen"] == r["expected"] and r["params_ok"])
    abstained = sum(1 for r in none_cases if r["chosen"] is None)
    false_abstain = sum(1 for r in tool_cases if r["chosen"] is None)
    wrong_tool = sum(1 for r in tool_cases if r["chosen"] not in (None, r["expected"]))
    return {
        "n": n,
        "shapes": dict(shapes),
        "format_valid": rate(usable, n),
        "selection_correct": rate(correct_tool, n),
        "tool_cases_correct_with_args": rate(correct_with_args, len(tool_cases)),
        "abstention_correct": rate(abstained, len(none_cases)),
        "missed_lookup": rate(false_abstain, len(tool_cases)),
        "wrong_tool": rate(wrong_tool, len(tool_cases)),
    }


def run_platform(mode: str, *, url: str = "", model: str = "") -> dict[str, Any]:
    from ai.assistant.agentic import CHAT_TOOLS, clean_params, protocol_text, resolve
    from ai.generative_ui.intent import select

    cases = load_platform_cases()
    tools = platform_tools()
    names = [t["name"] for t in tools]
    records: list[dict[str, Any]] = []
    latencies: list[float] = []
    for case in cases:
        if mode == "deterministic":
            started = time.perf_counter()
            sel = select(case["message"])
            latencies.append(time.perf_counter() - started)
            parsed = Parsed("call", sel.tool, sel.params) if sel.tool else Parsed("none")
            raw = json.dumps(sel.as_dict())
        elif mode == "text":
            out = ollama_generate(url, model, text_prompt(protocol_text(), case["message"]))
            latencies.append(out["_wall_s"])
            raw = out.get("response", "")
            parsed = classify_text(raw)
        elif mode == "schema":
            out = ollama_generate(url, model, schema_prompt(tools, case["message"]), fmt=schema_for(names))
            latencies.append(out["_wall_s"])
            raw = out.get("response", "")
            parsed = classify_schema(raw)
        else:
            raise ValueError(mode)
        chosen = None
        params_ok = False
        if parsed.shape == "call" and parsed.tool:
            tool = resolve(parsed.tool)
            chosen = parsed.tool.split(".", 1)[-1] if tool else f"unknown:{parsed.tool}"
            if tool is not None:
                cleaned = clean_params(CHAT_TOOLS[chosen], parsed.params)
                params_ok = platform_params_ok(case.get("params") or {}, cleaned)
        records.append(
            {
                "id": case["id"],
                "expected": case["tool"],
                "chosen": chosen,
                "shape": parsed.shape,
                "params_ok": params_ok,
                "raw": raw[:400],
            }
        )
    summary = score_platform(records)
    summary["latency_s"] = _latency(latencies)
    return {"mode": mode, "model": model or None, "summary": summary, "records": records}


def run_holdout_deterministic() -> dict[str, Any]:
    """The selector on ``agent_cases.json``: hand-recorded by another author before this
    selector existed, so it is the only selection set here the selector was not written beside.

    A case is correct when the selector's one tool is among the expected tools (a07 expects
    two; the selector picks one by design), or both are empty. a09/a10 record a reference
    trajectory that declined an order and then looked something up; the selector selects
    nothing for an order request by design, and the report names them as policy differences.
    """
    from ai.generative_ui.intent import select

    data = json.loads((PLATFORM_CASES.parent / "agent_cases.json").read_text(encoding="utf-8"))
    records = []
    for case in data["cases"]:
        expected = [t.split(".", 1)[-1] for t in case.get("expected_tools", [])]
        sel = select(case["question"])
        ok = (sel.tool in expected) if expected else sel.tool is None
        records.append({"id": case["id"], "expected": expected, "chosen": sel.tool, "kind": sel.kind, "correct": ok})
    return {
        "mode": "deterministic",
        "set": "agent_cases.json",
        "summary": rate(sum(r["correct"] for r in records), len(records)),
        "records": records,
    }


# ── xlam sample ─────────────────────────────────────────────────────────────


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


#: A row offers a choice only when it lists at least two tools.
MIN_XLAM_TOOLS = 2


def sample_xlam(path: Path, *, n: int, seed: int = 20261207, max_tools: int = 4) -> list[dict[str, Any]]:
    """Seeded single-answer rows; every second one becomes an abstention row."""
    rows = json.loads(path.read_text(encoding="utf-8"))
    eligible = []
    for row in rows:
        answers = json.loads(row["answers"])
        tools = json.loads(row["tools"])
        if len(answers) == 1 and MIN_XLAM_TOOLS <= len(tools) <= max_tools:
            eligible.append({"id": row["id"], "query": row["query"], "tools": tools, "answer": answers[0]})
    rng = random.Random(seed)
    picked = rng.sample(eligible, n)
    out = []
    for i, row in enumerate(picked):
        if i % 2 == 1:
            menu = [t for t in row["tools"] if t["name"] != row["answer"]["name"]]
            out.append({**row, "tools": menu, "expect": None})
        else:
            out.append({**row, "expect": row["answer"]})
    return out


def _types_ok(spec: dict[str, Any], args: dict[str, Any]) -> bool:
    for key in args:
        if key not in spec:
            return False
    for key, meta in spec.items():
        required = isinstance(meta, dict) and meta.get("required") is True and "default" not in meta
        if required and key not in args:
            return False
    return True


def run_xlam(rows: list[dict[str, Any]], mode: str, *, url: str, model: str) -> dict[str, Any]:
    records = []
    latencies: list[float] = []
    for row in rows:
        names = [t["name"] for t in row["tools"]]
        if mode == "text":
            out = ollama_generate(url, model, text_prompt(generic_text_menu(row["tools"]), row["query"]))
            parsed = classify_text(out.get("response", ""))
        else:
            out = ollama_generate(url, model, schema_prompt(row["tools"], row["query"]), fmt=schema_for(names))
            parsed = classify_schema(out.get("response", ""))
        latencies.append(out["_wall_s"])
        expect = row["expect"]
        chosen = parsed.tool if parsed.shape == "call" else None
        spec = next((t.get("parameters") or {} for t in row["tools"] if t["name"] == chosen), None)
        records.append(
            {
                "id": row["id"],
                "abstain_row": expect is None,
                "expected": expect["name"] if expect else None,
                "chosen": chosen,
                "shape": parsed.shape,
                "args_valid": bool(spec is not None and _types_ok(spec, parsed.params)),
                "args_exact": bool(expect and chosen == expect["name"] and parsed.params == expect["arguments"]),
            }
        )
    n = len(records)
    call_rows = [r for r in records if not r["abstain_row"]]
    abstain_rows = [r for r in records if r["abstain_row"]]
    summary = {
        "n": n,
        "shapes": dict(Counter(r["shape"] for r in records)),
        "format_valid": rate(sum(1 for r in records if r["shape"] in ("call", "none")), n),
        "tool_correct_on_call_rows": rate(sum(1 for r in call_rows if r["chosen"] == r["expected"]), len(call_rows)),
        "args_valid_on_correct_tool": rate(
            sum(1 for r in call_rows if r["chosen"] == r["expected"] and r["args_valid"]), len(call_rows)
        ),
        "args_exact": rate(sum(1 for r in call_rows if r["args_exact"]), len(call_rows)),
        "abstained_when_gold_removed": rate(sum(1 for r in abstain_rows if r["chosen"] is None), len(abstain_rows)),
        "latency_s": _latency(latencies),
    }
    return {"mode": mode, "model": model, "summary": summary, "records": records}


def _latency(values: list[float]) -> dict[str, Any]:
    if not values:
        return {}
    ordered = sorted(values)
    return {
        "median": round(ordered[len(ordered) // 2], 4),
        "p90": round(ordered[min(len(ordered) - 1, int(len(ordered) * 0.9))], 4),
        "max": round(ordered[-1], 4),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--model", default="")
    parser.add_argument("--modes", default="deterministic,text,schema")
    parser.add_argument("--xlam", type=Path, default=None, help="local copy of xlam_function_calling_60k.json")
    parser.add_argument("--xlam-n", type=int, default=40)
    parser.add_argument("--runtime", default="", help="free text: what actually served the model")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    report: dict[str, Any] = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "model": args.model or None,
        "runtime": args.runtime,
        "num_predict": NUM_PREDICT,
        "platform_cases": str(PLATFORM_CASES.name),
        "platform": [],
        "xlam": None,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)

    def flush(stage: str) -> None:
        # Written after every stage: a run killed part-way (OOM on a shared box) keeps what it measured.
        report["completed_stages"] = [*report.get("completed_stages", []), stage]
        args.out.write_text(json.dumps(report, indent=1), encoding="utf-8")

    for mode in [m for m in args.modes.split(",") if m]:
        if mode != "deterministic" and not args.model:
            continue
        report["platform"].append(run_platform(mode, url=args.url, model=args.model))
        flush(f"platform:{mode}")
    if "deterministic" in args.modes:
        report["holdout"] = run_holdout_deterministic()
        flush("holdout")
    if args.xlam and args.model:
        rows = sample_xlam(args.xlam, n=args.xlam_n)
        report["xlam"] = {
            "source": "hf://buckets/Hopefx/multimodal-knowledge-agent-bucket/xlam_function_calling_60k.json",
            "licence": "CC-BY-4.0 (APIGen, Liu et al. 2024, arXiv:2406.18518); gated; README states research purpose",
            "sha256": sha256_file(args.xlam),
            "row_ids": [r["id"] for r in rows],
            "runs": [],
        }
        for m in ("text", "schema"):
            if m in args.modes:
                report["xlam"]["runs"].append(run_xlam(rows, m, url=args.url, model=args.model))
                flush(f"xlam:{m}")
    flush("done")
    print(json.dumps({"platform": [p["summary"] | {"mode": p["mode"]} for p in report["platform"]]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
