#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Fetch the pinned Qwen3-4B GGUF and import it into Ollama for the AI Hub (HF plan item 9).

Operator command; never called by the API. Qwen/Qwen3-4B-GGUF, Q4_K_M (2.5 GB),
Apache-2.0 (LICENSE file read 2026-11-30). The download goes through
``ai.hf_models.pins`` (revision + sha256 pinned, refused below the 4 GB free floor),
then ``scripts/import_unsloth_gguf.py``'s Modelfile import. Select it with the printed
``OLLAMA_MODEL=...`` (read by ``ai/gateway/chain.py``) or AI Core's ``llm_local_model``.
The gateway's authorisation, egress and audit controls are unchanged.

``--private-hf`` (the second route): the owner's OWN fine-tune, pushed by
``scripts/publish_assistant_hf.py`` to his private Hugging Face model repo. Nothing about it
is committed: the pin is the server's configuration, copied from the upload's output into
the VPS ``.env``, and the read token is a server secret:

* ``HOPEFX_ASSISTANT_HF_REPO``          OWNER/NAME
* ``HOPEFX_ASSISTANT_HF_REVISION``      the upload's 40-hex commit (never ``main``)
* ``HOPEFX_ASSISTANT_GGUF_FILE``        the GGUF's file name
* ``HOPEFX_ASSISTANT_GGUF_SHA256``      its sha256 (64 hex)
* ``HOPEFX_ASSISTANT_GGUF_SIZE``        its size in bytes
* ``HOPEFX_ASSISTANT_MODELFILE_SHA256`` the Modelfile's sha256
* ``HOPEFX_ASSISTANT_HF_TOKEN``         fine-grained READ token for that repo (secret)

Both files go through ``ai.hf_models.pins.fetch``: the revision is pinned, the disk floor
holds, and a sha256 mismatch is discarded and refused. The token is sent only to
``huggingface.co`` (never to the storage host a download redirects to) and never printed.
The Modelfile must read the pinned GGUF beside it; ``ollama create hopefx-assistant`` then
loads it with the template it was trained with. Nothing is pulled from Ollama's registry.
"""

from __future__ import annotations

import os
import re
import sys
import subprocess  # nosec B404 - fixed argv lists, no shell
import urllib.request
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai.hf_models import pins

PIN_KEY = "qwen3_4b.q4_k_m.gguf"
OLLAMA_NAME = "hopefx-assistant:qwen3-4b-q4km"
pins.register(
    pins.HFPin(
        PIN_KEY,
        "Qwen/Qwen3-4B-GGUF",
        "bc640142c66e1fdd12af0bd68f40445458f3869b",  # pragma: allowlist secret
        "Qwen3-4B-Q4_K_M.gguf",
        "7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5",  # pragma: allowlist secret
        2497280256,
        "Apache-2.0",
        "https://huggingface.co/Qwen/Qwen3-4B-GGUF/blob/main/LICENSE",
        "assistant-llm",
        "4-bit K-quant GGUF for Ollama; not downloaded by any test",
    )
)


def run(
    *,
    directory: Path | None = None,
    opener: Any = None,
    importer: Callable[..., Any] | None = None,
    free_bytes: Callable[[Path], int] | None = None,
) -> str:
    kw = {"opener": opener}
    if free_bytes is not None:
        kw["free_bytes"] = free_bytes
    path = pins.fetch(PIN_KEY, directory, **kw)
    if importer is None:
        from scripts.import_unsloth_gguf import import_model as importer
    importer(path, OLLAMA_NAME)
    return f"OLLAMA_MODEL={OLLAMA_NAME}"


# --------------------------------------------------------------------------- private HF route

#: The fixed name the platform is configured with (``scripts/export_assistant_gguf.py``).
PRIVATE_OLLAMA_NAME = "hopefx-assistant"
PRIVATE_GGUF_KEY = "hopefx_assistant.private.gguf"
PRIVATE_MODELFILE_KEY = "hopefx_assistant.private.modelfile"
TOKEN_ENV = "HOPEFX_ASSISTANT_HF_TOKEN"  # noqa: S105 - the variable NAME, not a token
MODELFILE_MAX_BYTES = 64 * 1024
_HF_HOST = "https://huggingface.co/"
_REPO_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}/[A-Za-z0-9][A-Za-z0-9._-]{0,95}")
_GGUF_NAME = re.compile(r"[A-Za-z0-9._-]+\.gguf")


class PrivatePinError(RuntimeError):
    """The private-route pin is missing or malformed; nothing was downloaded."""


def private_pins(env: Mapping[str, str]) -> tuple[pins.HFPin, pins.HFPin]:
    """The GGUF and Modelfile pins from the server's configuration, strictly validated."""

    def need(name: str, pattern: str) -> str:
        value = (env.get(name) or "").strip()
        if not re.fullmatch(pattern, value):
            raise PrivatePinError(f"{name} is missing or malformed; copy it from the upload's printed pin")
        return value

    repo = need("HOPEFX_ASSISTANT_HF_REPO", _REPO_ID.pattern)
    revision = need("HOPEFX_ASSISTANT_HF_REVISION", r"[0-9a-f]{40}")
    gguf = need("HOPEFX_ASSISTANT_GGUF_FILE", _GGUF_NAME.pattern)
    gguf_sha = need("HOPEFX_ASSISTANT_GGUF_SHA256", r"[0-9a-f]{64}")
    size = int(need("HOPEFX_ASSISTANT_GGUF_SIZE", r"[1-9][0-9]{0,12}"))
    mf_sha = need("HOPEFX_ASSISTANT_MODELFILE_SHA256", r"[0-9a-f]{64}")
    note = "owner's own fine-tune, private repo; boundary-clean data (rule 63.7, hopefx_release.json)"
    licence = "owner's fine-tune of Qwen3 (Apache-2.0 base)"
    return (
        pins.HFPin(PRIVATE_GGUF_KEY, repo, revision, gguf, gguf_sha, size, licence, f"{_HF_HOST}{repo}",
                   "assistant-llm-private", note),
        pins.HFPin(PRIVATE_MODELFILE_KEY, repo, revision, "Modelfile", mf_sha, MODELFILE_MAX_BYTES, licence,
                   f"{_HF_HOST}{repo}", "assistant-llm-private", "Ollama Modelfile written by the export"),
    )  # fmt: skip


def authed_opener(token: str, timeout_cap: float = 3600.0) -> pins.StreamOpener:
    """An opener that sends the token to huggingface.co only, never to a redirect target."""

    def opener(url: str, timeout: float) -> Iterator[bytes]:
        if not url.startswith(_HF_HOST):
            raise PrivatePinError("refusing to send the token anywhere but https://huggingface.co/")
        req = urllib.request.Request(url)
        # unredirected: urllib does not copy it onto the request a redirect makes (the storage host).
        req.add_unredirected_header("Authorization", f"Bearer {token}")
        with urllib.request.urlopen(req, timeout=min(timeout, timeout_cap)) as resp:  # nosec B310 - pinned https
            while chunk := resp.read(1 << 20):
                yield chunk

    return opener


def _redact(text: str, token: str) -> str:
    return text.replace(token, "[redacted]") if token else text


def _ollama_create(modelfile: Path, name: str) -> None:  # pragma: no cover - needs ollama
    import shutil

    exe = shutil.which("ollama")
    if not exe:
        raise RuntimeError("Ollama is not installed; see scripts/install_ollama.sh")
    subprocess.run([exe, "create", name, "-f", modelfile.name], cwd=modelfile.parent, check=True, timeout=1800)  # nosec B603


def run_private(
    *,
    env: Mapping[str, str] | None = None,
    directory: Path | None = None,
    opener_factory: Callable[[str], pins.StreamOpener] | None = None,
    creator: Callable[[Path, str], Any] | None = None,
    free_bytes: Callable[[Path], int] | None = None,
) -> str:
    """Fetch the pinned private GGUF + Modelfile, verify both, and load them into Ollama."""
    env = os.environ if env is None else env
    gguf_pin, mf_pin = private_pins(env)
    token = (env.get(TOKEN_ENV) or "").strip()
    if not token:
        raise PrivatePinError(f"{TOKEN_ENV} is not set: add the read token as a server secret")
    pins.register(gguf_pin)
    pins.register(mf_pin)
    opener = (opener_factory or authed_opener)(token)
    kw: dict[str, Any] = {"opener": opener}
    if free_bytes is not None:
        kw["free_bytes"] = free_bytes
    try:
        # pins.fetch writes to a ".part" file and deletes it on any error or sha256 mismatch,
        # so a refused download leaves nothing behind; a verified file that fails a check
        # below is deleted here too, so the next run downloads it afresh.
        modelfile = pins.fetch(PRIVATE_MODELFILE_KEY, directory, **kw)
        first = modelfile.read_text(encoding="utf-8").splitlines()[:1]
        if first != [f"FROM ./{gguf_pin.path}"]:
            modelfile.unlink(missing_ok=True)
            raise PrivatePinError(f"the Modelfile does not read the pinned GGUF ./{gguf_pin.path}")
        gguf = pins.fetch(PRIVATE_GGUF_KEY, directory, **kw)
    except (pins.PinUnavailable, OSError) as exc:  # OSError covers urllib's URLError / HTTPError
        raise PrivatePinError(_redact(f"{type(exc).__name__}: {exc}", token)) from None
    if gguf.parent != modelfile.parent:
        raise PrivatePinError("the GGUF and the Modelfile did not land in the same folder")
    with gguf.open("rb") as fh:
        magic = fh.read(4)
    if magic != b"GGUF":
        gguf.unlink(missing_ok=True)
        raise PrivatePinError(f"{gguf.name} has no GGUF magic header; deleted")
    (creator or _ollama_create)(modelfile, PRIVATE_OLLAMA_NAME)
    return f"LOCAL_MODEL_NAMES={PRIVATE_OLLAMA_NAME},llama3"


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--private-hf", action="store_true", help="the owner's fine-tune from his private HF repo")
    args = ap.parse_args(argv)
    if args.private_hf:
        try:
            print(run_private())
        except PrivatePinError as exc:
            print(f"REFUSED: {exc}", file=sys.stderr)
            return 2
        return 0
    from scripts.fetch_hf_models import _stream

    print(run(opener=_stream))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
