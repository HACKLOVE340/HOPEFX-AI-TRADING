# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Static pickle scanner: reads opcodes with `pickletools`, never unpickles.

A pickle is a program; loading one runs it. This walks the opcode stream and
reports every callable reference (GLOBAL / INST / STACK_GLOBAL) so a reviewer
can see what a file would import, and flags those that reach the OS, a
subprocess, the network or `builtins.eval`-style escape hatches.

Limits, stated plainly:
* Heuristic on STACK_GLOBAL: the module/name come from the two most recent
  string pushes (memo lookups followed). Where they cannot be resolved the
  finding is `unresolved` -- reported, never silently passed.
* A clean scan means "no denylisted callable seen", NOT "safe". Allowed
  callables (e.g. `copyreg._reconstructor`) are still code execution paths in
  principle; they are listed as `modules_seen` for review.
* Files that are not raw pickles (compressed joblib, zip) are `unparseable`,
  which is a finding of its own: unmeasured is not clean.

Why this lives in `core`: it is stdlib-only, and two packages need the SAME
denylist -- `ai.supply_chain` (report-only: `scripts/model_provenance_report.py`,
`scripts/local_ci.py`) and `ml.load_artifact`, which refuses a model whose pickle
names a denylisted callable before it is unpickled (owner decision 2026-11-24).
`ml` may import `core` but not `ai` (`package_register.toml`; `ai` already
imports `ml`), so the implementation moved here and
`ai/supply_chain/pickle_scan.py` re-exports it. One copy, one denylist.
"""

from __future__ import annotations

import pickletools
import re
import zlib
from dataclasses import dataclass, field
from pathlib import Path

DANGEROUS_MODULES = frozenset(
    {
        "os", "posix", "nt", "subprocess", "sys", "socket", "shutil", "pty", "ctypes",
        "importlib", "runpy", "marshal", "pickle", "_pickle", "webbrowser", "urllib",
        "http", "ftplib", "smtplib", "telnetlib", "code", "codeop", "multiprocessing",
        "platform", "commands", "popen2", "requests", "httpx",
    }
)  # fmt: skip
DANGEROUS_BUILTINS = frozenset(
    {
        "eval", "exec", "compile", "open", "__import__", "getattr", "setattr", "delattr",
        "globals", "locals", "input", "breakpoint", "vars", "execfile",
    }
)  # fmt: skip
_BUILTIN_MODULES = frozenset({"builtins", "__builtin__"})

_STRING_OPS = frozenset(
    {"SHORT_BINUNICODE", "BINUNICODE", "BINUNICODE8", "UNICODE", "STRING", "BINSTRING", "SHORT_BINSTRING"}
)
_GET_OPS = frozenset({"BINGET", "LONG_BINGET", "GET"})
_PUT_OPS = frozenset({"BINPUT", "LONG_BINPUT", "PUT"})
_CALL_OPS = frozenset({"REDUCE", "NEWOBJ", "NEWOBJ_EX", "OBJ", "BUILD", "INST"})


@dataclass(frozen=True)
class Finding:
    severity: str  # "dangerous" | "unresolved" | "unparseable"
    opcode: str
    module: str
    name: str
    position: int
    detail: str = ""


@dataclass
class ScanResult:
    path: str
    findings: list[Finding] = field(default_factory=list)
    modules_seen: set[str] = field(default_factory=set)
    globals_seen: set[str] = field(default_factory=set)
    call_opcodes: int = 0
    bytes_scanned: int = 0
    #: Offset at which opcode parsing stopped on an error (None = parsed to the end).
    stopped_at: int | None = None
    #: True when the file was zlib-compressed (joblib compress=N) and scanned after inflating.
    inflated: bool = False

    @property
    def dangerous(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "dangerous"]

    @property
    def clean(self) -> bool:
        """No finding of any severity. Unparseable is NOT clean."""
        return not self.findings


def _stop_offset(message: str) -> int | None:
    m = re.search(r"position (\d+)", message)
    return int(m.group(1)) if m else None


def _classify(module: str, name: str) -> bool:
    root = module.split(".")[0]
    if root in DANGEROUS_MODULES:
        return True
    return module in _BUILTIN_MODULES and name in DANGEROUS_BUILTINS


_MIN_ZLIB = 2
_ZLIB_CMF = 0x78
_STACK_GLOBAL_ARGS = 2
MAX_INFLATED_BYTES = 1 << 30  # decompression-bomb cap


def _inflate(data: bytes) -> bytes | None:
    """Inflate zlib data (never unpickle). None if not zlib or over the cap."""
    if len(data) < _MIN_ZLIB or data[0] != _ZLIB_CMF:
        return None
    d = zlib.decompressobj()
    try:
        out = d.decompress(data, MAX_INFLATED_BYTES + 1)
    except zlib.error:
        return None
    return out if len(out) <= MAX_INFLATED_BYTES else None


def scan_pickle_bytes(data: bytes, path: str = "<bytes>") -> ScanResult:
    inflated = _inflate(data)
    if inflated is not None:
        data = inflated
    result = ScanResult(path=path, bytes_scanned=len(data), inflated=inflated is not None)
    strings: list[str] = []  # most recent string-like pushes
    memo: dict[int, str] = {}
    last_value: str | None = None
    next_memo = 0

    def record(op: str, module: str, name: str, pos: int) -> None:
        result.modules_seen.add(module.split(".")[0])
        result.globals_seen.add(f"{module}.{name}")
        if _classify(module, name):
            result.findings.append(Finding("dangerous", op, module, name, pos, "denylisted callable"))

    try:
        for opcode, arg, pos in pickletools.genops(data):
            op = opcode.name
            at = pos or 0
            if op in _STRING_OPS and isinstance(arg, str):
                strings.append(arg)
                last_value = arg
            elif op in _GET_OPS:
                last_value = memo.get(int(arg or 0))
                if last_value is not None:
                    strings.append(last_value)
            elif op in _PUT_OPS:
                if last_value is not None:
                    memo[int(arg or 0)] = last_value
            elif op == "MEMOIZE":
                if last_value is not None:
                    memo[next_memo] = last_value
                next_memo += 1
            elif op in {"GLOBAL", "INST"} and isinstance(arg, str):
                module, _, name = arg.partition(" ")
                record(op, module, name, at)
            elif op == "STACK_GLOBAL":
                if len(strings) >= _STACK_GLOBAL_ARGS:
                    record(op, strings[-2], strings[-1], at)
                else:
                    result.findings.append(
                        Finding("unresolved", op, "?", "?", at, "STACK_GLOBAL operands could not be resolved")
                    )
            if op in _CALL_OPS:
                result.call_opcodes += 1
            if op not in _STRING_OPS and op not in _GET_OPS and op not in _PUT_OPS and op != "MEMOIZE":
                last_value = None
    except Exception as exc:  # genops raises ValueError/EOFError/struct errors on non-pickle data
        # joblib interleaves raw array bytes between pickle segments, which genops
        # cannot cross: coverage ends here and the report says so.
        result.stopped_at = _stop_offset(str(exc))
        result.findings.append(
            Finding("unparseable", "?", "?", "?", result.stopped_at or 0, f"{type(exc).__name__}: {exc}")
        )
    return result


def scan_pickle_file(path: str | Path) -> ScanResult:
    p = Path(path)
    return scan_pickle_bytes(p.read_bytes(), str(p))


def scan_directory(root: str | Path, suffixes: tuple[str, ...] = (".pkl", ".pickle")) -> list[ScanResult]:
    base = Path(root)
    return [scan_pickle_file(p) for p in sorted(base.rglob("*")) if p.is_file() and p.suffix in suffixes]
