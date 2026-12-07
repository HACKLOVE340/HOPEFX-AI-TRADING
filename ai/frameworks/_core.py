# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Framework adapter contract, registry and shared refusals.

Nothing here imports a third-party framework. ``available()`` asks
``importlib.util.find_spec`` whether the package could be imported, which
locates it without executing it; ``require()`` is the only place a framework is
imported, and every bridge calls it from inside a function.

A missing framework is a typed refusal (``FrameworkUnavailable``) carrying the
install hint, never a silent fallback that pretends the framework ran.
"""

from __future__ import annotations

import importlib
import importlib.metadata
import importlib.util
import sys
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any, Protocol, runtime_checkable


class FrameworkError(RuntimeError):
    """Base class for every refusal raised by ``ai.frameworks``."""


class FrameworkUnavailable(FrameworkError):
    """The framework's package is not installed; nothing was run."""

    def __init__(self, name: str, import_name: str, install_hint: str) -> None:
        super().__init__(f"{name} is not installed (import {import_name!r} not found). Install with: {install_hint}")
        self.framework = name
        self.import_name = import_name
        self.install_hint = install_hint


class FrameworkGovernanceError(FrameworkError):
    """An external orchestrator asked for something HOPEFX governance forbids."""


class ArtifactNotVerified(FrameworkError):
    """A model artifact was refused before loading because it did not verify."""


@runtime_checkable
class FrameworkAdapter(Protocol):
    key: str
    name: str
    import_name: str
    capability: str

    def available(self) -> bool: ...

    def version(self) -> str | None: ...


@dataclass(frozen=True)
class Adapter:
    """One framework: how to find it, what HOPEFX uses it for, where the bridge is."""

    key: str
    name: str
    import_name: str  # top-level importable module, probed without importing
    distribution: str  # PyPI distribution name, used for version and the install hint
    capability: str
    crosswalk_id: str
    bridge: str | None  # repo-relative module path of the bridge, None for the in-repo partial integrations

    @property
    def install_hint(self) -> str:
        return f"pip install -r requirements-frameworks.txt  (or: pip install {self.distribution})"

    def available(self) -> bool:
        """True if the package can be imported. Does not import it."""
        if sys.modules.get(self.import_name) is not None:
            return True
        try:
            return importlib.util.find_spec(self.import_name) is not None
        except (ImportError, ValueError):
            return False

    def version(self) -> str | None:
        try:
            return importlib.metadata.version(self.distribution)
        except importlib.metadata.PackageNotFoundError:
            module = sys.modules.get(self.import_name)
            found = getattr(module, "__version__", None) if module is not None else None
            return str(found) if found is not None else None

    def require(self, module: str | None = None) -> ModuleType:
        """Import the framework (or one of its submodules) or refuse with the install hint."""
        if not self.available():
            raise FrameworkUnavailable(self.name, self.import_name, self.install_hint)
        try:
            return importlib.import_module(module or self.import_name)
        except ImportError as exc:
            raise FrameworkUnavailable(self.name, module or self.import_name, self.install_hint) from exc


# The sixteen 3.16 framework rows this package bridges, plus the four that were
# already partial elsewhere in the repository (listed so the registry is the
# one place that answers "which frameworks, and are they here").
ADAPTERS: tuple[Adapter, ...] = (
    Adapter("pytorch", "PyTorch", "torch", "torch", "Deep learning (existing guarded imports in ml/)", "3.16.01", None),
    Adapter(
        "tensorflow",
        "TensorFlow",
        "tensorflow",
        "tensorflow",
        "LSTM path in ml/models/lstm.py",
        "3.16.02",
        None,
    ),
    Adapter(
        "jax",
        "JAX",
        "jax",
        "jax",
        "Array backend for pure numeric utilities",
        "3.16.03",
        "ai/frameworks/jax_bridge.py",
    ),
    Adapter(
        "transformers",
        "Hugging Face Transformers",
        "transformers",
        "transformers",
        "Local-files-only pipeline wrapper with fenced output",
        "3.16.04",
        "ai/frameworks/transformers_bridge.py",
    ),
    Adapter(
        "langchain",
        "LangChain",
        "langchain_core",
        "langchain-core",
        "Governed read-only ToolBus tools as LangChain tools",
        "3.16.05",
        "ai/frameworks/langchain_bridge.py",
    ),
    Adapter(
        "langgraph",
        "LangGraph",
        "langgraph",
        "langgraph",
        "Graph node that executes tool calls through a governed AgentSpec",
        "3.16.06",
        "ai/frameworks/langgraph_bridge.py",
    ),
    Adapter(
        "llamaindex",
        "LlamaIndex",
        "llama_index",
        "llama-index-core",
        "Governed read-only ToolBus tools as LlamaIndex FunctionTools",
        "3.16.07",
        "ai/frameworks/llamaindex_bridge.py",
    ),
    Adapter(
        "crewai",
        "CrewAI",
        "crewai",
        "crewai",
        "Governed AgentSpec tools as CrewAI tools",
        "3.16.08",
        "ai/frameworks/crewai_bridge.py",
    ),
    Adapter(
        "autogen",
        "AutoGen",
        "autogen_core",
        "autogen-core",
        "Governed AgentSpec tools as AutoGen FunctionTools",
        "3.16.09",
        "ai/frameworks/autogen_bridge.py",
    ),
    Adapter(
        "semantic_kernel",
        "Microsoft Semantic Kernel",
        "semantic_kernel",
        "semantic-kernel",
        "Governed AgentSpec tools as kernel functions",
        "3.16.10",
        "ai/frameworks/semantic_kernel_bridge.py",
    ),
    Adapter(
        "haystack",
        "Haystack",
        "haystack",
        "haystack-ai",
        "Governed read-only ToolBus tools as Haystack Tools",
        "3.16.11",
        "ai/frameworks/haystack_bridge.py",
    ),
    Adapter(
        "vllm",
        "vLLM",
        "vllm",
        "vllm",
        "OpenAI-compatible local endpoint config and offline engine",
        "3.16.12",
        "ai/frameworks/vllm_bridge.py",
    ),
    Adapter("ollama", "Ollama", "ollama", "ollama", "Used over HTTP by ai/local_model.py", "3.16.13", None),
    Adapter(
        "onnxruntime",
        "ONNX Runtime",
        "onnxruntime",
        "onnxruntime",
        "Manifest-verified CPU inference session",
        "3.16.14",
        "ai/frameworks/onnxruntime_bridge.py",
    ),
    Adapter(
        "tensorrt",
        "NVIDIA TensorRT",
        "tensorrt",
        "tensorrt",
        "Manifest-verified engine deserialisation",
        "3.16.15",
        "ai/frameworks/tensorrt_bridge.py",
    ),
    Adapter(
        "ray",
        "Ray",
        "ray",
        "ray",
        "Distributed map over a pure function on an already-initialised cluster",
        "3.16.16",
        "ai/frameworks/ray_bridge.py",
    ),
    Adapter("mlflow", "MLflow", "mlflow", "mlflow", "Metric logging in scripts/retrain_model.py", "3.16.17", None),
    Adapter(
        "wandb",
        "Weights & Biases",
        "wandb",
        "wandb",
        "Offline mirror of ml/experiment_tracker.py runs",
        "3.16.18",
        "ai/frameworks/wandb_bridge.py",
    ),
    Adapter(
        "dspy",
        "DSPy",
        "dspy",
        "dspy",
        "Governed AgentSpec tools as dspy.Tool",
        "3.16.19",
        "ai/frameworks/dspy_bridge.py",
    ),
    Adapter(
        "openai_agents",
        "OpenAI Agents SDK",
        "agents",
        "openai-agents",
        "Governed AgentSpec tools as Agents SDK function tools",
        "3.16.20",
        "ai/frameworks/openai_agents_bridge.py",
    ),
)

_BY_KEY = {a.key: a for a in ADAPTERS}


def get_adapter(key: str) -> Adapter:
    try:
        return _BY_KEY[key]
    except KeyError:
        raise KeyError(f"unknown framework {key!r}; known: {sorted(_BY_KEY)}") from None


def list_adapters() -> tuple[Adapter, ...]:
    return ADAPTERS


def status() -> list[dict[str, Any]]:
    """Presence report. Probes only; imports nothing."""
    return [
        {
            "key": a.key,
            "name": a.name,
            "available": a.available(),
            "version": a.version() if a.available() else None,
            "bridge": a.bridge,
            "crosswalk_id": a.crosswalk_id,
        }
        for a in ADAPTERS
    ]


def fence_output(value: Any, source: str) -> str:
    """Model or framework output, fenced as untrusted data for any later prompt."""
    from ai.guardrails.untrusted import guard

    return guard(value if isinstance(value, str) else repr(value), source).fenced


def verified_artifact(
    path: str | Path,
    *,
    manifest: Any = None,
    base_dir: str | Path | None = None,
    key: str | bytes | None = None,
    require_manifest: bool = True,
) -> Path:
    """Return ``path`` only if a signed ``ai.supply_chain`` manifest vouches for it.

    ``require_manifest=False`` is an explicit opt-out for local experiments; the
    default refuses an unverified artifact before any framework sees its bytes.
    """
    target = Path(path)
    if not target.is_file():
        raise ArtifactNotVerified(f"model artifact not found: {target}")
    if not require_manifest:
        return target
    if manifest is None or base_dir is None:
        raise ArtifactNotVerified("a signed manifest and its base_dir are required (require_manifest=True)")
    from ai.supply_chain.manifest import ManifestError, verify_manifest

    try:
        report = verify_manifest(manifest, base_dir, key=key)
    except ManifestError as exc:
        raise ArtifactNotVerified(f"manifest could not be verified: {exc}") from exc
    if not report.ok:
        raise ArtifactNotVerified(
            f"manifest did not verify (signature_valid={report.signature_valid}, tampered={report.tampered}, "
            f"missing={report.missing}, size_mismatch={report.size_mismatch})"
        )
    base = Path(base_dir).resolve()
    try:
        rel = target.resolve().relative_to(base).as_posix()
    except ValueError:
        raise ArtifactNotVerified(f"{target} is outside the manifest base_dir") from None
    if rel not in {e.path for e in manifest.entries}:
        raise ArtifactNotVerified(f"{rel} is not listed in the manifest")
    return target
