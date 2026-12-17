# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Controlled sampling for gateway calls: validation, per-leg mapping, N samples.

## Why this exists

`ModelRequest` carried no temperature, seed, top_p or output limit, and no
adapter sent one, so sample diversity was whatever each vendor defaulted to and
no evaluation could be reproduced (compound-intelligence blueprint §3.1).

## The rules

* **A request that sets nothing is unchanged.** Every field defaults to None
  and `sample_index` to 0; then no provider gets a new keyword, no adapter body
  changes, the cache state is the old one and the audit record has no new key.
* **A field reaches a vendor only where its adapter declares it.** An adapter
  states `sampling_support`: field name -> highest value it may send (None means
  no extra bound). Everything requested and not sent is reported as
  `unsupported` in `ModelResponse.sampling` and in the audit record. Nothing is
  dropped silently. The gateway knows what it put on the wire; whether the
  server honoured it is not something this module can see, and it does not
  claim it (the local shim in this sandbox, for one, fixes its own sampling).
* **Declarations are conservative.** A vendor 400 maps to `bad_request`, which
  `chain.should_fall_through` treats as an ANSWER, so one unsupported field
  would halt the whole chain. When it is not known that a vendor's chain model
  accepts a field, the adapter does not declare it.
* **N samples are N gateway calls.** `sample_n` calls `call_sync` once per
  sample, sequentially, so every sample is screened, budget-checked, charged in
  whichever lane the caller is already in, audited and cached under its own
  key. It never opens a budget lane itself. The eval lane is a ContextVar and
  only `ai/evals/` opens it; threads would lose it, which is one more reason the
  calls are sequential.
* **A refusal is an answer.** The first answer-class failure (a guardrail
  violation, a budget refusal, a non-fall-through provider reason such as
  `refusal` or `content_filtered`) propagates out of `sample_n` at once. It is
  not retried with another seed or another sample: drawing again until a sample
  agrees would launder the refusal the chain already refuses to launder by
  fallback.
* **`n` stays off the wire.** One response carries one text. Asking a vendor
  for n completions would bill n while the gateway read one, which is spend the
  ceiling cannot see. N is a property of `sample_n`, not of a request.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from dataclasses import replace
from typing import TYPE_CHECKING, Any, Final

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ai.gateway.client import GatewayClient, ModelRequest, ModelResponse

#: The fields a request may set, in the order they are reported.
SAMPLING_FIELDS: Final[tuple[str, ...]] = ("temperature", "top_p", "seed", "max_tokens")

#: Highest temperature any request may ask for. Individual adapters may declare
#: a lower bound in `sampling_support`.
MAX_TEMPERATURE: Final[float] = 2.0

#: Seeds are kept to a non-negative 31-bit range, which every vendor that takes
#: a seed accepts.
SEED_LIMIT: Final[int] = 2**31

#: Upper bound on `max_tokens` (matches Claude 5/5.5 128K output window so
#: callers enabling adaptive or extended thinking are not stuck at
#: `DEFAULT_MAX_TOKENS = 2048`). `_hold_paid_attempt` reserves
#: `max(DEFAULT_MAX_TOKENS, request.max_tokens or 0)` output tokens before a
#: paid call, so a larger request never under-reserves and a typo cannot reserve
#: unbounded spend. Individual adapters may expose a lower per-model cap via
#: `max_output_tokens(model)` (for example 64,000 on `claude-haiku-4-5-20251001`
#: and 65,536 on `gemini-3.1-pro` / `gemini-3.5-flash`); `GatewayClient` skips
#: legs whose cap is below `request.max_tokens` instead of hitting a terminal
#: HTTP 400 or silently truncating to `DEFAULT_MAX_TOKENS`.
MAX_TOKENS_CEILING: Final[int] = 128_000

#: Upper bound on N for `sample_n`. Each sample is a real call against the
#: caller's budget; this stops a typo from becoming thousands of calls.
MAX_SAMPLES: Final[int] = 32


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _real(name: str, value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"{name} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite")
    return number


def validate(
    *,
    temperature: Any = None,
    top_p: Any = None,
    seed: Any = None,
    max_tokens: Any = None,
    sample_index: Any = 0,
) -> None:
    """Raise TypeError or ValueError for any field outside its range."""
    if temperature is not None:
        t = _real("temperature", temperature)
        if not 0.0 <= t <= MAX_TEMPERATURE:
            raise ValueError(f"temperature must be within [0, {MAX_TEMPERATURE}]")
    if top_p is not None:
        p = _real("top_p", top_p)
        if not 0.0 < p <= 1.0:
            raise ValueError("top_p must be within (0, 1]")
    if seed is not None:
        if not _is_int(seed):
            raise TypeError("seed must be an integer")
        if not 0 <= seed < SEED_LIMIT:
            raise ValueError(f"seed must be within [0, {SEED_LIMIT})")
    if max_tokens is not None:
        if not _is_int(max_tokens):
            raise TypeError("max_tokens must be an integer")
        if not 1 <= max_tokens <= MAX_TOKENS_CEILING:
            raise ValueError(f"max_tokens must be within [1, {MAX_TOKENS_CEILING}]")
    if not _is_int(sample_index):
        raise TypeError("sample_index must be an integer")
    if sample_index < 0:
        raise ValueError("sample_index must be non-negative")


def requested(request: Any) -> dict[str, Any]:
    """The sampling fields a request set, in `SAMPLING_FIELDS` order."""
    return {name: getattr(request, name) for name in SAMPLING_FIELDS if getattr(request, name, None) is not None}


def is_sampled(request: Any) -> bool:
    """Whether the request sets any sampling field or a non-zero sample index."""
    return bool(requested(request)) or bool(getattr(request, "sample_index", 0))


def fingerprint(request: Any) -> str:
    """A stable digest of the sampling fields and sample index, or "" for none.

    Joins the cache key, so a temperature-0 answer is never served for a
    temperature-0.8 request and sample 3 is never served sample 0's answer.
    """
    if not is_sampled(request):
        return ""
    material = json.dumps(
        {"fields": requested(request), "sample_index": int(getattr(request, "sample_index", 0))},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(material.encode()).hexdigest()


def split_for_leg(
    wanted: Mapping[str, Any], support: Mapping[str, float | None] | None
) -> tuple[dict[str, Any], dict[str, str]]:
    """(fields to send, {field: why not sent}) for one leg.

    `support` is the adapter's `sampling_support`. A field it does not name is
    `not_supported_by_adapter`; a value above the bound it names is
    `above_vendor_range`. Neither is sent.
    """
    support = support or {}
    sent: dict[str, Any] = {}
    unsupported: dict[str, str] = {}
    for name, value in wanted.items():
        if name not in support:
            unsupported[name] = "not_supported_by_adapter"
            continue
        bound = support[name]
        if bound is not None and float(value) > float(bound):
            unsupported[name] = "above_vendor_range"
            continue
        sent[name] = value
    return sent, unsupported


def leg_support(provider: Any) -> Mapping[str, float | None]:
    """The adapter's declared support; an adapter that declares none has none."""
    declared = getattr(provider, "sampling_support", None)
    return declared if isinstance(declared, Mapping) else {}


def report(request: Any, sent: Mapping[str, Any] | None = None, unsupported: Mapping[str, str] | None = None) -> dict:
    """The metadata block for a response or audit record, or {} for none."""
    if not is_sampled(request):
        return {}
    block: dict[str, Any] = {
        "requested": requested(request),
        "sample_index": int(getattr(request, "sample_index", 0)),
    }
    if sent is not None:
        block["sent"] = dict(sent)
    if unsupported is not None:
        block["unsupported"] = dict(unsupported)
    return block


def derive_seed(base_seed: int, sample_index: int) -> int:
    """A reproducible per-sample seed in [0, SEED_LIMIT)."""
    if not _is_int(base_seed) or not _is_int(sample_index):
        raise TypeError("base_seed and sample_index must be integers")
    digest = hashlib.sha256(f"hopefx-sample:{base_seed}:{sample_index}".encode()).digest()
    return int.from_bytes(digest[:8], "big") % SEED_LIMIT


def sample_n(
    client: GatewayClient,
    request: ModelRequest,
    *,
    n: int,
    operator: str,
    base_seed: int,
) -> tuple[ModelResponse, ...]:
    """Draw `n` samples of `request`, one gateway call each, in order.

    Sample i is `request` with `seed=derive_seed(base_seed, i)` and
    `sample_index=i`. All samples are returned in order and unfiltered; what to
    do with them (vote, verify, escalate) is the caller's decision.

    The first answer-class failure propagates immediately (module docstring):
    no further sample is drawn and nothing is retried.
    """
    if not _is_int(n):
        raise TypeError("n must be an integer")
    if not 1 <= n <= MAX_SAMPLES:
        raise ValueError(f"n must be within [1, {MAX_SAMPLES}]")
    if not _is_int(base_seed):
        raise TypeError("base_seed must be an integer")
    samples: list[ModelResponse] = []
    for index in range(n):
        one = replace(request, seed=derive_seed(base_seed, index), sample_index=index)
        samples.append(client.call_sync(one, operator=operator))
    return tuple(samples)


__all__ = [
    "MAX_SAMPLES",
    "MAX_TEMPERATURE",
    "MAX_TOKENS_CEILING",
    "SAMPLING_FIELDS",
    "SEED_LIMIT",
    "derive_seed",
    "fingerprint",
    "is_sampled",
    "leg_support",
    "report",
    "requested",
    "sample_n",
    "split_for_leg",
    "validate",
]
