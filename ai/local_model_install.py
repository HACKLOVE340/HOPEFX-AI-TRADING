"""Install a local model into Ollama from inside the platform (owner request 2026-12-16).

Before this, the fine-tuned assistant needed ``ollama create hopefx-assistant -f
Modelfile`` typed on the server. This module does the same through Ollama's own HTTP
API, so a superadmin can press a button:

* ``hopefx-assistant``: read the export folder written by
  ``scripts/export_assistant_gguf.py`` (``export.json``, the GGUF, the ``Modelfile``),
  check every file against the sha256 in ``export.json``, upload the GGUF as a blob
  (``POST /api/blobs/sha256:<digest>``, skipped when Ollama already has it), then
  ``POST /api/create`` with the template, system prompt and parameters from the
  ``Modelfile``.
* ``llama3``: ``POST /api/pull``.

Any other name is refused. Installing never changes which model answers: the picker
(``llm_local_model``) stays as it was. One install runs at a time.

The HTTP API is used, not the ``ollama`` binary, so it also works when Ollama runs in
another container (``OLLAMA_BASE_URL``). ``/api/create`` with ``files`` needs Ollama
0.5.5 or later. The GGUF still has to be in the export folder on the API server
(``HOPEFX_ASSISTANT_EXPORT_DIR``); this module does not download it.

Stdlib only; the HTTP transport is injectable so the tests use a fake Ollama.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.request
from http import HTTPStatus
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Final

logger = logging.getLogger(__name__)

ASSISTANT_MODEL: Final = "hopefx-assistant"
STOCK_MODELS: Final = frozenset({"llama3"})
INSTALLABLE: Final = frozenset({ASSISTANT_MODEL, *STOCK_MODELS})

EXPORT_DIR_ENV: Final = "HOPEFX_ASSISTANT_EXPORT_DIR"
DEFAULT_EXPORT_DIR: Final = "/app/state/models/hopefx-assistant"
#: A pull or a 4 GB blob upload on a slow disk can take a long time.
REQUEST_TIMEOUT_S: Final = 3600.0

_GGUF_NAME = re.compile(r"^[A-Za-z0-9._-]+\.gguf$")
_DIGEST = re.compile(r"^[0-9a-f]{64}$")


class InstallRefused(Exception):
    """A precondition failed; nothing was sent to Ollama."""


# ── transport ────────────────────────────────────────────────────────────────


class OllamaHTTP:
    """A minimal Ollama HTTP client. No proxy: the prompt path never leaves the box."""

    def __init__(self, base_url: str | None = None, timeout_s: float = REQUEST_TIMEOUT_S) -> None:
        self.base = (base_url or os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")).rstrip("/")
        self.timeout_s = timeout_s
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def has_blob(self, digest: str) -> bool:
        request = urllib.request.Request(f"{self.base}/api/blobs/sha256:{digest}", method="HEAD")
        try:
            with self._opener.open(request, timeout=30) as response:
                return response.status == HTTPStatus.OK
        except urllib.error.HTTPError as exc:
            if exc.code == HTTPStatus.NOT_FOUND:
                return False
            raise

    def push_blob(self, digest: str, path: Path) -> None:
        size = path.stat().st_size
        with path.open("rb") as body:
            request = urllib.request.Request(
                f"{self.base}/api/blobs/sha256:{digest}",
                data=body,
                method="POST",
                headers={"Content-Length": str(size), "Content-Type": "application/octet-stream"},
            )
            with self._opener.open(request, timeout=self.timeout_s) as response:
                if response.status not in (HTTPStatus.OK, HTTPStatus.CREATED):
                    raise RuntimeError(f"Ollama refused the blob upload (HTTP {response.status})")

    def stream(self, path: str, payload: dict) -> Iterator[dict]:
        """POST ``payload`` and yield each NDJSON status line Ollama sends back."""
        request = urllib.request.Request(
            f"{self.base}{path}",
            data=json.dumps({**payload, "stream": True}).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with self._opener.open(request, timeout=self.timeout_s) as response:
            for raw in response:
                line = raw.decode("utf-8", "replace").strip()
                if line:
                    yield json.loads(line)


# ── the export folder ────────────────────────────────────────────────────────


def export_dir() -> Path:
    return Path(os.getenv(EXPORT_DIR_ENV, "") or DEFAULT_EXPORT_DIR)


def _sha256(path: Path, chunk: int = 8 * 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(chunk), b""):
            digest.update(block)
    return digest.hexdigest()


def parse_modelfile(text: str) -> dict[str, Any]:
    """The TEMPLATE, SYSTEM and PARAMETER lines of an export Modelfile, as API fields.

    Only the shape ``scripts/export_assistant_gguf.py`` writes is accepted; anything
    else (an ADAPTER, a FROM that is not a local GGUF, an unknown instruction) refuses.
    """
    fields: dict[str, Any] = {}
    parameters: dict[str, Any] = {}
    gguf: str | None = None
    pattern = re.compile(r"^(FROM|TEMPLATE|SYSTEM|PARAMETER)\s+(.*?)\s*$", re.S)
    for block in re.split(r"\n(?=(?:FROM|TEMPLATE|SYSTEM|PARAMETER)\s)", text.strip()):
        match = pattern.match(block)
        if not match:
            raise InstallRefused("the Modelfile has an instruction this installer does not accept")
        keyword, rest = match.groups()
        if keyword == "FROM":
            name = rest.strip()
            name = name[2:] if name.startswith("./") else name
            if not _GGUF_NAME.fullmatch(name):
                raise InstallRefused("the Modelfile's FROM must name a .gguf file in the same folder")
            gguf = name
        elif keyword in ("TEMPLATE", "SYSTEM"):
            if not (rest.startswith('"""') and rest.endswith('"""')) or len(rest) < len('"""') * 2:
                raise InstallRefused(f"the Modelfile's {keyword} must be quoted with three double quotes")
            fields[keyword.lower()] = rest[3:-3]
        else:
            key, _, value = rest.partition(" ")
            value = value.strip()
            if value.startswith('"') and value.endswith('"'):
                value = value[1:-1]
            if key == "stop":
                parameters.setdefault("stop", []).append(value)
            elif key in {"temperature", "top_p"}:
                parameters[key] = float(value)
            elif key in {"top_k", "num_ctx"}:
                parameters[key] = int(value)
            else:
                raise InstallRefused(f"the Modelfile sets a parameter this installer does not accept: {key}")
    if gguf is None:
        raise InstallRefused("the Modelfile has no FROM line")
    fields["gguf"] = gguf
    if parameters:
        fields["parameters"] = parameters
    return fields


@dataclass(frozen=True)
class AssistantExport:
    folder: Path
    gguf: Path
    digest: str
    template: str | None
    system: str | None
    parameters: dict[str, Any]


def read_export(folder: Path | None = None, *, hasher: Callable[[Path], str] = _sha256) -> AssistantExport:
    """Check the export folder. Refuses a missing file or any sha256 mismatch."""
    folder = folder or export_dir()
    record_path = folder / "export.json"
    if not record_path.is_file():
        raise InstallRefused(
            f"no export found: {record_path} is missing. Copy the folder the Colab export wrote "
            f"to this server (or set {EXPORT_DIR_ENV})."
        )
    try:
        record = json.loads(record_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise InstallRefused("export.json is not valid JSON") from exc
    if record.get("ollama_name") != ASSISTANT_MODEL:
        raise InstallRefused(f"export.json is for '{record.get('ollama_name')}', not '{ASSISTANT_MODEL}'")
    files = record.get("files") or {}
    modelfile = folder / "Modelfile"
    if not modelfile.is_file():
        raise InstallRefused("the Modelfile is missing from the export folder")
    expected_modelfile = str(files.get("Modelfile", ""))
    if not _DIGEST.fullmatch(expected_modelfile) or hasher(modelfile) != expected_modelfile:
        raise InstallRefused("the Modelfile does not match the sha256 in export.json")
    parsed = parse_modelfile(modelfile.read_text(encoding="utf-8"))
    gguf_name = parsed.pop("gguf")
    expected = str(files.get(gguf_name, ""))
    if not _DIGEST.fullmatch(expected):
        raise InstallRefused(f"export.json has no sha256 for {gguf_name}")
    gguf = folder / gguf_name
    if not gguf.is_file():
        raise InstallRefused(f"{gguf_name} is missing from the export folder")
    if hasher(gguf) != expected:
        raise InstallRefused(f"{gguf_name} does not match the sha256 in export.json")
    return AssistantExport(
        folder=folder,
        gguf=gguf,
        digest=expected,
        template=parsed.get("template"),
        system=parsed.get("system"),
        parameters=parsed.get("parameters", {}),
    )


# ── running an install ───────────────────────────────────────────────────────


@dataclass
class InstallStatus:
    model: str | None = None
    state: str = "idle"  # idle | running | succeeded | failed
    step: str = ""
    completed: int | None = None
    total: int | None = None
    error: str = ""
    started_by: str = ""
    started_at: float | None = None
    finished_at: float | None = None
    log: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class LocalModelInstaller:
    """One install at a time; status readable while it runs."""

    def __init__(self, client_factory: Callable[[], Any] = OllamaHTTP) -> None:
        self._client_factory = client_factory
        self._lock = threading.Lock()
        self._status = InstallStatus()

    def status(self) -> dict[str, Any]:
        with self._lock:
            return InstallStatus(**{**asdict(self._status), "log": list(self._status.log)}).as_dict()

    def _set(self, **changes: Any) -> None:
        with self._lock:
            note = changes.pop("note", None)
            for key, value in changes.items():
                setattr(self._status, key, value)
            if note:
                self._status.log.append(note)
                del self._status.log[:-50]

    def begin(self, model: str, actor: str) -> None:
        """Claim the installer for ``model`` or refuse. Raises :class:`InstallRefused`."""
        if model not in INSTALLABLE:
            raise InstallRefused(f"'{model}' cannot be installed here; only {sorted(INSTALLABLE)}")
        with self._lock:
            if self._status.state == "running":
                raise InstallRefused(f"an install of '{self._status.model}' is already running")
            self._status = InstallStatus(
                model=model, state="running", step="starting", started_by=actor, started_at=time.time()
            )

    def run(self, model: str) -> dict[str, Any]:
        """Do the install claimed by :meth:`begin`. Never raises; the status says what happened."""
        try:
            client = self._client_factory()
            if model == ASSISTANT_MODEL:
                self._install_assistant(client)
            else:
                self._follow(client.stream("/api/pull", {"model": model}))
            self._set(state="succeeded", step="done", finished_at=time.time(), note=f"{model} is installed")
        except InstallRefused as exc:
            self._set(state="failed", error=str(exc), finished_at=time.time(), note=str(exc))
        except Exception as exc:  # the status is the report; log the type for the operator
            logger.error("local model install of %s failed: %s", model, exc)
            message = f"{type(exc).__name__}: {str(exc)[:200]}"
            self._set(state="failed", error=message, finished_at=time.time(), note=message)
        return self.status()

    def _install_assistant(self, client: Any) -> None:
        self._set(step="checking the export files", note="checking sha256 of the export files")
        export = read_export()
        if client.has_blob(export.digest):
            self._set(step="model file already on the Ollama server", note="blob already present")
        else:
            self._set(step="uploading the model file to Ollama", note=f"uploading {export.gguf.name}")
            client.push_blob(export.digest, export.gguf)
        payload: dict[str, Any] = {"model": ASSISTANT_MODEL, "files": {export.gguf.name: f"sha256:{export.digest}"}}
        if export.template is not None:
            payload["template"] = export.template
        if export.system is not None:
            payload["system"] = export.system
        if export.parameters:
            payload["parameters"] = export.parameters
        self._set(step="creating the model in Ollama", note="POST /api/create")
        self._follow(client.stream("/api/create", payload))

    def _follow(self, lines: Iterator[dict]) -> None:
        last = ""
        for line in lines:
            if line.get("error"):
                raise RuntimeError(f"Ollama: {line['error']}")
            status = str(line.get("status", "") or "")
            changes: dict[str, Any] = {"step": status or last}
            if "total" in line:
                changes["total"] = int(line.get("total") or 0)
                changes["completed"] = int(line.get("completed") or 0)
            if status and status != last:
                changes["note"] = status
                last = status
            self._set(**changes)
        if last != "success":
            raise RuntimeError(f"Ollama did not report success (last status: '{last or 'none'}')")


_installer: LocalModelInstaller | None = None


def get_installer() -> LocalModelInstaller:
    global _installer
    if _installer is None:
        _installer = LocalModelInstaller()
    return _installer
