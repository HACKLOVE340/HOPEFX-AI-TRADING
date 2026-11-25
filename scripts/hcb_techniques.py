#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Measure answering-layer techniques against a local model on HCB (open split).

Runs the unmodified model (the baseline) and each technique in
`ai.inference.standard_techniques` -- scaffold, extract, scaffold+extract,
self-consistency@N, best-of-N@N -- over the same HCB items, after
pre-registering every pair, and writes one JSON report with paired McNemar,
bootstrap CIs, Holm within each pair and Holm across the whole family, calls
per item, and each verifier's measured precision and recall.

It talks only to an Ollama-compatible server on THIS host (loopback); any
other address is refused, so sealed or open items never leave the machine.

How to run it against the real local model (see the HCB local setup notes):

    # 1. start a server on 127.0.0.1:11434. Real Ollama honours per-request
    #    options.temperature / seed / num_predict. The llama-cpp shim used for
    #    the first baseline FIXES temperature 0, top_k 1 and seed 0 and only
    #    honours num_predict, so with it every sample is identical and
    #    self-consistency cannot help (sample correlation 1).
    # 2. run, from the repository root:
    python scripts/hcb_techniques.py --model qwen2.5:1.5b-instruct-q4_K_M \\
        --temperature 0 --num-predict 512 --domains reasoning,math,code \\
        --out /tmp/hcb_techniques.json
    # For voting, sample: --temperature 0.7 --n 5. The baseline then also runs
    # at 0.7 (N=1), so both arms share every setting except the technique.

Use `--sizes 20` for a quick wiring check; a 20-item domain can detect only
about a 20-point effect, so it is not a measurement of a gain. Until a run
like the above has been made with both arms, every technique's gain is
UNMEASURED.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
import urllib.parse
import urllib.request
from typing import Any

_LOOPBACK = {"127.0.0.1", "localhost", "::1"}
_DEFAULT_DOMAINS = "reasoning,math,code"


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--base-url", default="http://127.0.0.1:11434")
    p.add_argument("--model", required=True)
    p.add_argument("--temperature", type=float, default=0.0, help="applies to every call, baseline included")
    p.add_argument("--seed", type=int, default=0, help="sample i uses seed + i; single-answer arms use seed")
    p.add_argument("--num-predict", type=int, default=512, help="same cap for every arm")
    p.add_argument("--n", type=int, default=5, help="samples for self-consistency and best-of-N")
    p.add_argument("--sizes", default="full", help="'full' (HCB defaults) or items per domain")
    p.add_argument("--domains", default=_DEFAULT_DOMAINS, help="registered domains, comma-separated")
    p.add_argument("--min-effect", type=float, default=0.10)
    p.add_argument("--timeout", type=float, default=600.0, help="seconds per model call")
    p.add_argument(
        "--techniques",
        default="all",
        help="comma-separated subset of scaffold, extract, scaffold+extract, self_consistency, best_of_n",
    )
    p.add_argument("--out", type=pathlib.Path)
    p.add_argument("--dry-run", action="store_true", help="validate arguments and print the plan; call nothing")
    return p


def _is_loopback(base_url: str) -> bool:
    parsed = urllib.parse.urlparse(base_url)
    return parsed.scheme == "http" and parsed.hostname in _LOOPBACK


def _check_loopback(parser: argparse.ArgumentParser, base_url: str) -> None:
    if not _is_loopback(base_url):
        parser.error(f"--base-url must be http:// on this host ({sorted(_LOOPBACK)}), got {base_url!r}")


class OllamaClient:
    """`/api/generate` on a loopback server, with explicit per-request options.

    It refuses any other address when constructed, so it can never claim
    `off_host = False` for a server that is not on this host.
    """

    off_host = False

    def __init__(self, base_url: str, model: str, *, temperature: float, seed: int, num_predict: int, timeout: float):
        if not _is_loopback(base_url):
            raise ValueError(f"not an http:// loopback server: {base_url!r}")
        self.url = base_url.rstrip("/") + "/api/generate"
        self.model, self.temperature, self.seed = model, temperature, seed
        self.num_predict, self.timeout = num_predict, timeout
        # No proxy: the server is on this host.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def generate(self, prompt: str, index: int = 0) -> str:
        body = json.dumps(
            {
                "model": self.model,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": self.temperature,
                    "seed": self.seed + index,
                    "num_predict": self.num_predict,
                },
            }
        ).encode()
        request = urllib.request.Request(self.url, data=body, headers={"Content-Type": "application/json"})
        # The URL was checked to be http:// on a loopback host before any call.
        with self._opener.open(request, timeout=self.timeout) as response:  # nosec B310
            return str(json.loads(response.read().decode())["response"])

    def __call__(self, prompt: str) -> str:
        return self.generate(prompt, 0)


class ClientSampler:
    """`sampler(prompt, index)` over an `OllamaClient`, local like the client."""

    off_host = False

    def __init__(self, client: OllamaClient) -> None:
        self.client = client

    def __call__(self, prompt: str, index: int = 0) -> str:
        return self.client.generate(prompt, index)


def _selected(techniques: dict[str, Any], args: argparse.Namespace, parser: argparse.ArgumentParser) -> dict[str, Any]:
    """The requested subset; the family Holm then covers exactly what was run."""
    if args.techniques == "all":
        return techniques
    wanted = {t.strip() for t in args.techniques.split(",") if t.strip()}
    chosen = {name: t for name, t in techniques.items() if name.split("@")[0] in wanted}
    unknown = wanted - {name.split("@")[0] for name in chosen}
    if unknown:
        parser.error(f"unknown techniques: {sorted(unknown)}")
    return chosen


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    _check_loopback(parser, args.base_url)
    domains = tuple(d.strip() for d in args.domains.split(",") if d.strip())
    sizes = None if args.sizes == "full" else int(args.sizes)
    plan = {
        "model": args.model,
        "base_url": args.base_url,
        "temperature": args.temperature,
        "seed": args.seed,
        "num_predict": args.num_predict,
        "n": args.n,
        "domains": domains,
        "sizes": args.sizes,
        "techniques": args.techniques,
    }
    if args.dry_run:
        print(json.dumps({"dry_run": True, **plan}, indent=1))
        return 0
    if args.out is None:
        parser.error("--out is required unless --dry-run")

    repo = pathlib.Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(repo))
    from ai.evals.hcb import DOMAINS, OPEN, build_items
    from ai.inference import run_technique_comparison, sampler_from_indexed, standard_techniques

    built_sizes = None if sizes is None else dict.fromkeys(DOMAINS, sizes)
    items = build_items(OPEN, sizes=built_sizes)
    client = OllamaClient(
        args.base_url,
        args.model,
        temperature=args.temperature,
        seed=args.seed,
        num_predict=args.num_predict,
        timeout=args.timeout,
    )
    result: dict[str, Any] = run_technique_comparison(
        items,
        client,
        _selected(standard_techniques(client, sampler_from_indexed(ClientSampler(client)), n=args.n), args, parser),
        domains=domains,
        min_effect=args.min_effect,
        evidence=(
            f"real model {args.model} at {args.base_url}; temperature {args.temperature}, seed {args.seed}, "
            f"num_predict {args.num_predict}, the same for every arm"
        ),
    )
    result["plan"] = plan
    args.out.write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    for name, row in result["techniques"].items():
        cmp = row.get("comparison") or {}
        for domain, stats in cmp.get("domains", {}).items():
            print(
                f"{name:>20} {domain:<12} {stats['baseline_accuracy']:.3f} -> {stats['treatment_accuracy']:.3f} "
                f"p_holm(family)={result['family_holm'].get(f'{name}/{domain}', float('nan')):.4f} "
                f"calls/item={row['calls_per_item']}"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
