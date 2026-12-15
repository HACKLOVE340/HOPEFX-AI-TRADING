# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""vLLM: OpenAI-compatible endpoint configuration and a local offline engine.

`VLLMEndpoint` only describes a server; it opens no connection. It refuses a
non-loopback/non-private host unless `allow_remote=True`, because a remote
endpoint is model egress the gateway's policy must decide. `serve_argv` gives
the command an operator runs; `gateway_route` gives the dict an
`ai/gateway` OpenAI-compatible provider is configured with.
`OfflineEngine` runs `vllm.LLM` in-process on a local model path, with fenced output.
"""

from __future__ import annotations

import ipaddress
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from ai.frameworks._core import FrameworkError, fence_output, get_adapter, verified_artifact


def _is_local(host: str) -> bool:
    if host in {"localhost"}:
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private


@dataclass(frozen=True)
class VLLMEndpoint:
    base_url: str = "http://127.0.0.1:8001/v1"
    model: str = ""
    api_key_env: str = "VLLM_API_KEY"  # name of an env var, never the key itself
    allow_remote: bool = False

    def __post_init__(self) -> None:
        parsed = urlparse(self.base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise FrameworkError(f"base_url must be an http(s) URL: {self.base_url!r}")
        if not self.allow_remote and not _is_local(parsed.hostname):
            raise FrameworkError(f"{parsed.hostname} is not local; set allow_remote=True deliberately")
        if not self.model.strip():
            raise FrameworkError("model is required")

    def gateway_route(self) -> dict[str, Any]:
        return {
            "provider": "openai_compatible",
            "base_url": self.base_url,
            "model": self.model,
            "api_key_env": self.api_key_env,
        }

    def serve_argv(self, model_path: str, *, port: int | None = None) -> list[str]:
        get_adapter("vllm").require()  # refuse to describe a command that cannot run here
        p = port if port is not None else (urlparse(self.base_url).port or 8000)
        host = urlparse(self.base_url).hostname or "127.0.0.1"
        return [
            sys.executable,
            "-m",
            "vllm.entrypoints.openai.api_server",
            "--model",
            model_path,
            "--served-model-name",
            self.model,
            "--host",
            host,
            "--port",
            str(p),
        ]


@dataclass
class OfflineEngine:
    model_path: str | Path
    manifest: Any = None
    base_dir: str | Path | None = None
    key: str | bytes | None = None
    require_manifest: bool = False
    artifact_path: str | Path | None = None
    _llm: Any = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        if not Path(self.model_path).exists():
            raise FrameworkError(f"model_path must exist locally: {self.model_path}")
        if self.require_manifest or self.manifest is not None:
            default_target = (
                Path(self.model_path) / "config.json" if Path(self.model_path).is_dir() else Path(self.model_path)
            )
            target = Path(self.artifact_path) if self.artifact_path is not None else default_target
            verified_artifact(
                target,
                manifest=self.manifest,
                base_dir=self.base_dir,
                key=self.key,
                require_manifest=True,
            )

    def generate(self, prompt: str, *, max_tokens: int = 256, temperature: float = 0.0) -> str:
        vllm = get_adapter("vllm").require()
        if self._llm is None:
            self._llm = vllm.LLM(model=str(self.model_path))
        params = vllm.SamplingParams(max_tokens=max_tokens, temperature=temperature)
        outputs = self._llm.generate([prompt], params)
        text = outputs[0].outputs[0].text if outputs and outputs[0].outputs else ""
        return fence_output(text, "vllm:offline")
