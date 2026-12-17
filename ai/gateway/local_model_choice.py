"""Which local model answers first, as a superadmin sees and picks it.

Owner request 2026-12-16: choose the presence's local model (the fine-tuned
HOPEFX assistant or Llama 3) in the app, not by editing ``LOCAL_MODEL_NAMES``
on the server.

The setting already existed: ``llm_local_model`` in the platform configuration,
read by :func:`ai.gateway.chain._local_leg`, was a free-text box. This module
adds the two things that box lacked:

* a check on what may be saved (an Ollama model name, or empty for the
  default), so a typo or pasted text cannot become the first leg; and
* a report of what the chain will actually do: the local legs in order, and
  for each whether the Ollama server lists it. A chosen model the server does
  not have is still tried, fails at once (404), and the next leg answers; the
  report says so instead of leaving it to be discovered in a chat.

Which model answers changes nothing about what may run: approvals, tools and
trading never read this setting (``ai/chat/policy.py``). The model still runs
in Ollama on the server; this picks it, it does not install it.

Stdlib and :mod:`ai.gateway.chain` only, so it is testable without the web stack.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable
from typing import Final

from ai.gateway import chain

#: The fine-tuned assistant's Ollama name (docs/ai/ASSISTANT_LOCAL_MODEL.md).
ASSISTANT_MODEL: Final = "hopefx-assistant"

#: Ollama names: letters, digits and ``. _ - / :``; a tag after one colon.
#: Not a full grammar of Ollama names, a fence against what is not a name.
_MODEL_NAME: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-/]{0,99}(:[A-Za-z0-9][A-Za-z0-9._\-]{0,49})?$")


class InvalidLocalModel(ValueError):
    """The value cannot be an Ollama model name."""


def validate_local_model(value: object) -> str:
    """Return the cleaned name to save, or raise :class:`InvalidLocalModel`.

    Empty means "the default": the chain then uses ``OLLAMA_MODEL`` or the first
    text model in ``LOCAL_MODEL_NAMES``, else ``llama3``.
    """
    if value is None:
        return ""
    if not isinstance(value, str):
        raise InvalidLocalModel("llm_local_model must be a string")
    name = value.strip()
    if name and not _MODEL_NAME.fullmatch(name):
        raise InvalidLocalModel(
            "llm_local_model must be an Ollama model name such as 'hopefx-assistant' or 'llama3:8b'"
        )
    return name


def _listed_names(listed: Iterable[str]) -> set[str]:
    names: set[str] = set()
    for raw in listed:
        item = str(raw or "").strip()
        if not item:
            continue
        names.add(item)
        if item.endswith(":latest"):
            names.add(item[: -len(":latest")])
    return names


def is_installed(name: str, listed: Iterable[str] | None) -> bool | None:
    """True/False against the server's list; None when the list is unknown."""
    if listed is None:
        return None
    names = _listed_names(listed)
    return name in names or f"{name}:latest" in names


def _choice_source(config: dict) -> str:
    saved = str(config.get("llm_local_model", "") or "").strip()
    if saved and saved != chain.DEFAULT_LOCAL_MODEL:
        return "saved"
    if (os.getenv("OLLAMA_MODEL", "") or "").strip():
        return "env:OLLAMA_MODEL"
    if chain._models_told_to_pull():
        return "env:LOCAL_MODEL_NAMES"
    return "default"


def local_model_report(
    config: dict,
    *,
    listed: Iterable[str] | None,
    reachable: bool,
    unreachable_reason: str = "",
) -> dict:
    """What the local legs are, which the server has, and which will answer.

    ``listed`` is the model list the Ollama probe returned, or None when no
    probe has succeeded (then "installed" is unknown, never assumed).
    """
    listed_tuple = tuple(listed) if listed is not None else None
    legs = [leg.model for leg in chain._local_legs(config, "reasoning")]
    candidates = [
        {"position": index + 1, "model": name, "installed": is_installed(name, listed_tuple)}
        for index, name in enumerate(legs)
    ]

    options: list[str] = []
    for name in [ASSISTANT_MODEL, chain.DEFAULT_LOCAL_MODEL, *legs, *chain._models_told_to_pull()]:
        if name and name not in options and not chain._is_vision_family(name):
            options.append(name)
    for name in listed_tuple or ():
        short = name[: -len(":latest")] if name.endswith(":latest") else name
        if short and short not in options and not chain._is_vision_family(short):
            options.append(short)

    first = legs[0] if legs else None
    answering: str | None = None
    if listed_tuple is not None:
        answering = next((c["model"] for c in candidates if c["installed"]), None)

    warnings: list[str] = []
    if not reachable:
        warnings.append(
            "The Ollama server did not answer"
            + (f" ({unreachable_reason})" if unreachable_reason else "")
            + ", so no local model can answer right now."
        )
    elif first is not None and candidates[0]["installed"] is False:
        if answering:
            warnings.append(
                f"Ollama does not have '{first}', so '{answering}' answers instead. Install it on the server to use it."
            )
        else:
            warnings.append(f"Ollama has none of the local models in the chain; '{first}' is not installed.")

    saved = str(config.get("llm_local_model", "") or "").strip()
    return {
        "saved": saved,
        "source": _choice_source(config),
        "first": first,
        "candidates": candidates,
        "answering": answering,
        "options": [{"model": name, "installed": is_installed(name, listed_tuple)} for name in options],
        "server_reachable": bool(reachable),
        "installed_known": listed_tuple is not None,
        "warnings": warnings,
        "assistant_model": ASSISTANT_MODEL,
        "default_model": chain.DEFAULT_LOCAL_MODEL,
    }
