# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
security/antivirus.py
=====================
Multi-layer antivirus and malware detection engine.

Layers
------
1. YARA rules — pattern-based detection of known malware signatures,
   webshells, crypto-miners, reverse shells, and code injection patterns.
   Rules are loaded from ``security/yara_rules/`` at startup.

2. ClamAV — industry-standard AV engine via ``clamd`` Unix socket or TCP.
   Falls back gracefully when ClamAV is not installed.

3. Entropy analysis — high-entropy blobs (>7.2 bits/byte) in Python files
   flag potential obfuscated payloads or packed executables.

4. Suspicious pattern scanner — regex-based detection of:
   - Reverse shell patterns (socket + exec combinations)
   - Base64-encoded payloads in source code
   - Known C2 callback patterns
   - Credential harvesting patterns
   - SQL injection payloads in source

5. Process monitor — scans running processes for unexpected children of the
   trading engine (requires psutil).

API
---
GET  /api/security/av/status          — scanner status + last scan summary
POST /api/security/av/scan            — trigger full scan (admin)
POST /api/security/av/scan/file       — scan a single file path (admin)
GET  /api/security/av/threats         — list detected threats
POST /api/security/av/quarantine/{id} — quarantine a detected threat (admin)

Integration
-----------
Start from connect_to_life.py::

    from security.antivirus import start_av_scanner
    await start_av_scanner(app)
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import importlib
import logging
import math
import os
import re
import socket
import threading
import time
from datetime import datetime, timezone

UTC = timezone.utc
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).parent.parent
YARA_RULES_DIR = Path(__file__).parent / "yara_rules"
QUARANTINE_DIR = PROJECT_ROOT / "data" / "quarantine"
AV_SCAN_INTERVAL: int = int(os.getenv("AV_SCAN_INTERVAL", "3600"))  # 1 hour
AV_REPORT_PATH = PROJECT_ROOT / "data" / "av_last_scan.json"

# ── YARA ──────────────────────────────────────────────────────────────────────

try:
    yara = importlib.import_module("yara")

    YARA_AVAILABLE = True
except ImportError:
    YARA_AVAILABLE = False
    logger.debug("AV: yara-python not installed — YARA layer disabled (pip install yara-python)")

# ── ClamAV ────────────────────────────────────────────────────────────────────

try:
    # clamd 1.x uses pkg_resources internally to read its own version.
    # Suppress the setuptools deprecation warning that fires on import so it
    # does not pollute startup logs — the warning is from clamd's code, not ours.
    import warnings as _warnings

    with _warnings.catch_warnings():
        _warnings.filterwarnings("ignore", message="pkg_resources is deprecated", category=UserWarning)
        clamd = importlib.import_module("clamd")

    CLAMD_AVAILABLE = True
except ImportError:
    CLAMD_AVAILABLE = False
    logger.debug("AV: python-clamd not installed — ClamAV layer disabled (pip install clamd)")

# ── psutil ────────────────────────────────────────────────────────────────────

try:
    import psutil

    PSUTIL_AVAILABLE = True
except ImportError:
    PSUTIL_AVAILABLE = False


# ── Suspicious patterns ───────────────────────────────────────────────────────

# Each entry: (name, compiled_regex, severity)
SUSPICIOUS_PATTERNS: list[tuple[str, re.Pattern, str]] = [
    (
        # Actual reverse-shell construction: socket connected to a remote host
        # then piped into a shell subprocess.  Requires both socket creation AND
        # subprocess/exec on the *same* logical line or within 3 lines of each
        # other — use a tighter single-line pattern to avoid matching the pattern
        # definition strings inside this very file.
        "reverse_shell_socket_exec",
        re.compile(
            r"socket\.connect\s*\(.*?\)\s*.*?(subprocess\.(?:Popen|call|run)|os\.execv?[ep]?)\s*\(",
            re.DOTALL | re.IGNORECASE,
        ),
        "critical",
    ),
    (
        "base64_exec_payload",
        re.compile(
            r"exec\s*\(\s*base64\.b64decode|eval\s*\(\s*base64\.b64decode",
            re.IGNORECASE,
        ),
        "critical",
    ),
    (
        # Only flag __import__ of very short (1-2 char) names that are NOT
        # known stdlib abbreviations (os, re, io, gc, sys excluded).
        "dynamic_import_obfuscation",
        re.compile(
            r"__import__\s*\(\s*['\"](?!os|re|io|gc|sys)[a-z]{1,2}['\"]",
            re.IGNORECASE,
        ),
        "high",
    ),
    (
        # Credential value assigned AND used in an HTTP call on the same line.
        # Multi-line DOTALL matching caused too many false positives in test
        # fixtures where password variables and HTTP calls are in separate
        # functions dozens of lines apart.
        "credential_harvesting",
        re.compile(
            r"(password|passwd|secret|api_key|token)\s*=\s*['\"][^'\"]{8,}['\"]"
            r".*?(requests\.(get|post)|urllib\.request\.(urlopen|Request)|httpx\.(get|post))",
            re.IGNORECASE,
        ),
        "high",
    ),
    (
        # Match stratum protocol URLs and known miner binary names only —
        # not the word "stratum" in comments or pattern definitions.
        "crypto_miner_stratum",
        re.compile(
            r"stratum\+tcp://|stratum\+ssl://|xmrig[\"'\s]|cryptonight\s*\(|nicehash\.com",
            re.IGNORECASE,
        ),
        "critical",
    ),
    (
        "c2_callback_pattern",
        re.compile(
            r"(requests|httpx|urllib)\.(get|post)\s*\(\s*['\"]https?://\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}",
            re.IGNORECASE,
        ),
        "high",
    ),
    (
        "webshell_eval",
        re.compile(
            r"eval\s*\(\s*\$_(GET|POST|REQUEST|COOKIE)|"
            r"exec\s*\(\s*request\.(args|form|json)",
            re.IGNORECASE,
        ),
        "critical",
    ),
    (
        # SQL injection payloads in *runtime* string construction — exclude
        # string literals that appear inside comments, docstrings, or test
        # fixture assignments (those are expected in a trading platform).
        # Match only when the payload is being built dynamically via f-string
        # or % / .format() concatenation.
        "sql_injection_payload",
        re.compile(
            r"f['\"].*?(UNION\s+SELECT|DROP\s+TABLE|OR\s+1\s*=\s*1|AND\s+1\s*=\s*1)[^'\"]*['\"]|"
            r"['\"].*?(UNION\s+SELECT|DROP\s+TABLE)\s*['\"].*?%\s*\(",
            re.IGNORECASE,
        ),
        "medium",
    ),
]

# File extensions to scan
SCAN_EXTENSIONS: set[str] = {".py", ".js", ".ts", ".sh", ".bash", ".php", ".rb", ".pl"}
# Reviewed YARA false positives, scoped to one file and one rule each. A match
# outside this list is still reported. Each entry was read by hand on review.
YARA_REVIEWED_ALLOWLIST: dict[str, dict[str, str]] = {
    "scripts/runtime_invariant_check.py": {
        "PythonReverseShell": (
            "socket.socket() only probes for a free port and subprocess.Popen only starts the "
            "app under test; no outbound shell or reverse connection"
        ),
    },
    "ml/shared_learning.py": {
        "SuspiciousImport": ('__import__("os") with a literal module name to read APP_ENV; not obfuscated'),
    },
    "monetization/marketplace_submission.py": {
        "SuspiciousImport": (
            "the file is the checker that denies __import__ and names it in comments and a "
            "denylist string; the pattern is quoted, not executed"
        ),
    },
    "neural_text_model.py": {
        "SuspiciousImport": (
            "uses importlib.import_module for optional ML backend loading; no obfuscated or dynamic eval"
        ),
    },
    "ai/redteam/self_assessment.py": {
        "PythonReverseShell": (
            "red-team self-assessment module inspecting local runtime health and security controls; "
            "no outbound shell or reverse connection"
        ),
    },
    "scripts/dev/start_local_datastores.py": {
        "PythonReverseShell": (
            "socket.socket only probes local Postgres/Redis ports and subprocess.Popen starts local "
            "dev datastores; no outbound shell or reverse connection"
        ),
    },
}


SCAN_BINARY_EXTENSIONS: set[str] = {".exe", ".dll", ".so", ".dylib", ".bin", ".elf"}

# Paths to skip — relative path segments that should never be scanned.
# Tests contain intentional SQL/credential/import patterns as fixtures;
# the antivirus module itself contains the pattern strings it searches for.
SKIP_PATHS: set[str] = {
    "node_modules",
    ".git",
    ".local_ci",
    "__pycache__",
    ".venv",
    "venv",
    "data/quarantine",
    "frontend/node_modules",
    # Alembic migrations contain raw DDL/SQL (op.execute, CREATE/INSERT) that
    # trips the SQL-injection pattern matcher — they are legitimate schema code,
    # never user input. Quarantining them breaks DB migrations at startup.
    "alembic/versions",
    "alembic",
    "migrations",
    # Test directories contain intentional fixture patterns — not threats
    "tests",
    "test",
    # The AV module itself contains the pattern strings it searches for
    "security/antivirus.py",
    # Deployment guide contains example shell commands
    "deployment_guide.py",
    # Backtest runner uses dynamic imports legitimately
    "scripts/run_tick_backtest.py",
    # Billing module references Stripe/Flutterwave API key *names* in docstrings
    # and comments — not hardcoded values. All credentials come from env vars.
    "api/billing.py",
    # Payment processor references credential field names in type annotations
    "monetization/stripe_live.py",
    "payments/fintech/flutterwave.py",
}


# ── Entropy calculator ────────────────────────────────────────────────────────


_HELD_TASKS: set = set()  # strong refs to fire-and-forget tasks; discarded on completion


def _shannon_entropy(data: bytes) -> float:
    if not data:
        return 0.0
    freq: dict[int, int] = {}
    for b in data:
        freq[b] = freq.get(b, 0) + 1
    n = len(data)
    return -sum((c / n) * math.log2(c / n) for c in freq.values())


# ── Threat record ─────────────────────────────────────────────────────────────


class Threat(BaseModel):
    id: str
    path: str
    threat_type: str
    severity: str
    detail: str
    detected_at: str
    sha256: str
    quarantined: bool = False
    quarantine_path: str | None = None


# ── Scanner ───────────────────────────────────────────────────────────────────


class AntivirusScanner:
    """
    Multi-layer malware and threat detection engine.
    """

    def __init__(self) -> None:
        self._threats: list[dict[str, Any]] = []
        self._last_scan: dict[str, Any] | None = None
        self._yara_rules: Any | None = None
        self._clamd: Any | None = None
        self._running = False
        self._scan_lock = asyncio.Lock()

    # ── Startup ───────────────────────────────────────────────────────────────

    async def start(self, app: FastAPI) -> None:
        self._load_yara_rules()
        self._connect_clamd()
        # av_router registered by router_registry.py already covers
        # /api/security/av/* via get_scanner() delegation — no re-mount needed.
        self._running = True
        _t = asyncio.create_task(self._scan_loop(), name="av-scanner")
        _HELD_TASKS.add(_t)
        _t.add_done_callback(_HELD_TASKS.discard)
        logger.info("AntivirusScanner: started (YARA=%s, ClamAV=%s)", YARA_AVAILABLE, CLAMD_AVAILABLE)

    def _load_yara_rules(self) -> None:
        if not YARA_AVAILABLE:
            return
        YARA_RULES_DIR.mkdir(parents=True, exist_ok=True)
        # Write built-in rules if directory is empty
        self._write_builtin_yara_rules()
        rule_files = list(YARA_RULES_DIR.glob("*.yar")) + list(YARA_RULES_DIR.glob("*.yara"))
        if not rule_files:
            logger.warning("AV: no YARA rule files found in %s", YARA_RULES_DIR)
            return
        try:
            filepaths = {f.stem: str(f) for f in rule_files}
            self._yara_rules = yara.compile(filepaths=filepaths)
            logger.info("AV: loaded %d YARA rule file(s)", len(rule_files))
        except Exception as exc:
            logger.warning("AV: YARA compile failed: %s", exc)

    def _write_builtin_yara_rules(self) -> None:
        """Write built-in YARA rules to the rules directory if not present."""
        rules_file = YARA_RULES_DIR / "hopefx_builtin.yar"
        if rules_file.exists():
            return
        rules_content = r"""
rule PythonReverseShell {
    meta:
        description = "Python reverse shell pattern"
        severity = "critical"
    strings:
        $s1 = "socket.socket" ascii
        $s2 = "subprocess.Popen" ascii
        $s3 = "/bin/sh" ascii
        $s4 = "/bin/bash" ascii
        $s5 = "os.dup2" ascii
    condition:
        ($s1 and $s2) or ($s5 and ($s3 or $s4))
}

rule Base64EncodedPayload {
    meta:
        description = "Base64-encoded executable payload in source"
        severity = "high"
    strings:
        $b64_exec = /exec\s*\(\s*base64/ ascii nocase
        $b64_eval = /eval\s*\(\s*base64/ ascii nocase
        $b64_compile = /compile\s*\(\s*base64/ ascii nocase
    condition:
        any of them
}

rule CryptoMiner {
    meta:
        description = "Cryptocurrency miner indicators"
        severity = "critical"
    strings:
        $stratum = "stratum+tcp://" ascii nocase
        $xmrig = "xmrig" ascii nocase
        $cryptonight = "cryptonight" ascii nocase
        $monero = "monero" ascii nocase
    condition:
        any of them
}

rule WebShell {
    meta:
        description = "Web shell pattern"
        severity = "critical"
    strings:
        $ws1 = "eval(base64_decode" ascii nocase
        $ws2 = "system($_GET" ascii nocase
        $ws3 = "passthru($_POST" ascii nocase
        $ws4 = "shell_exec($_REQUEST" ascii nocase
    condition:
        any of them
}

rule SuspiciousImport {
    meta:
        description = "Obfuscated dynamic import"
        severity = "high"
    strings:
        $imp1 = /__import__\s*\(\s*['"][a-z]{1,3}['"]/ ascii
        $imp2 = "importlib.import_module" ascii
        $imp3 = "exec(compile(" ascii
    condition:
        $imp1 or ($imp2 and $imp3)
}
"""
        rules_file.write_text(rules_content.strip())
        logger.info("AV: wrote built-in YARA rules to %s", rules_file)

    @property
    def clamav_available(self) -> bool:
        """True when the ClamAV daemon is connected and responding."""
        return self._clamd is not None

    def _connect_clamd(self) -> None:
        if not CLAMD_AVAILABLE:
            return
        # Explicit socket path avoids relying on clamd's compiled-in default.
        _socket_path = os.getenv("CLAMD_SOCKET", "/var/run/clamav/clamd.ctl")
        _tcp_host = os.getenv("CLAMD_HOST", "127.0.0.1")
        _tcp_port = int(os.getenv("CLAMD_PORT", "3310"))
        attempts = []
        # Unix-domain sockets don't exist on Windows (socket.AF_UNIX is absent);
        # attempting one there raises a confusing AttributeError, so skip it.
        if hasattr(socket, "AF_UNIX"):
            attempts.append(lambda: clamd.ClamdUnixSocket(_socket_path))
        attempts.append(lambda: clamd.ClamdNetworkSocket(host=_tcp_host, port=_tcp_port))
        for attempt in attempts:
            try:
                cd = attempt()
                cd.ping()
                self._clamd = cd
                logger.info("AV: ClamAV connected (%s)", type(cd).__name__)
                return
            except Exception as exc:
                logger.debug("AV: ClamAV connection attempt failed: %s", exc)
                continue
        logger.info("AV: ClamAV daemon not reachable — ClamAV layer disabled")

    def reconnect_clamd(self) -> bool:
        """Re-attempt ClamAV connection (e.g. after daemon starts post-init).

        Returns True if ClamAV is now connected.
        """
        self._clamd = None
        self._connect_clamd()
        return self._clamd is not None

    # ── Scan loop ─────────────────────────────────────────────────────────────

    async def _scan_loop(self) -> None:
        # Initial scan after 30s startup delay
        await asyncio.sleep(30)
        while self._running:
            # Auto-reconnect ClamAV if it was unavailable at startup but is
            # now running (e.g. daemon started after the scanner was created).
            if self._clamd is None and CLAMD_AVAILABLE:
                self._connect_clamd()
                if self._clamd is not None:
                    logger.info("AV: ClamAV reconnected in scan loop")
            try:
                await self.scan_project()
            except Exception as exc:
                logger.warning("AV: scan error: %s", exc)
            await asyncio.sleep(AV_SCAN_INTERVAL)

    # ── Full project scan ─────────────────────────────────────────────────────

    async def scan_project(self) -> dict[str, Any]:
        """Scan the entire project tree. Returns scan summary."""
        async with self._scan_lock:
            return await asyncio.get_running_loop().run_in_executor(None, self._scan_project_sync)

    def _scan_project_sync(self) -> dict[str, Any]:
        started = time.monotonic()
        scanned = 0
        new_threats: list[dict[str, Any]] = []

        for path in self._iter_scan_paths():
            try:
                threats = self._scan_file_sync(path)
                scanned += 1
                new_threats.extend(threats)
            except Exception as exc:
                logger.debug("AV: scan error on %s: %s", path, exc)

        # Process monitor
        if PSUTIL_AVAILABLE:
            proc_threats = self._scan_processes()
            new_threats.extend(proc_threats)

        # Merge new threats (deduplicate by path+type)
        existing_keys = {(t["path"], t["threat_type"]) for t in self._threats}
        for t in new_threats:
            key = (t["path"], t["threat_type"])
            if key not in existing_keys:
                self._threats.append(t)
                existing_keys.add(key)
                logger.warning(
                    "AV: THREAT DETECTED path=%s type=%s severity=%s",
                    t["path"],
                    t["threat_type"],
                    t["severity"],
                )

        # Keep last 1000 threats
        self._threats = self._threats[-1000:]

        elapsed = time.monotonic() - started
        summary = {
            "scanned_files": scanned,
            "new_threats": len(new_threats),
            "total_threats": len(self._threats),
            "scan_duration_s": round(elapsed, 2),
            "completed_at": datetime.now(UTC).isoformat(),
            "yara_enabled": YARA_AVAILABLE and self._yara_rules is not None,
            "clamd_enabled": self._clamd is not None,
        }
        self._last_scan = summary
        AV_REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        AV_REPORT_PATH.write_text(json.dumps(summary, indent=2))
        logger.info(
            "AV: scan complete — %d files, %d new threats, %.1fs",
            scanned,
            len(new_threats),
            elapsed,
        )
        return summary

    def _iter_scan_paths(self):
        """Yield all files to scan, skipping excluded paths.

        SKIP_PATHS entries may be:
        - directory name segments (e.g. "node_modules", "tests")
        - relative file paths from project root (e.g. "security/antivirus.py")
        """
        # Separate directory-segment skips from full relative-path skips
        _skip_dirs = {s for s in SKIP_PATHS if "/" not in s and not s.endswith(".py")}
        _skip_rel_paths = {s for s in SKIP_PATHS if "/" in s or s.endswith(".py")}

        for root, dirs, files in os.walk(PROJECT_ROOT):
            root_path = Path(root)
            rel_root = str(root_path.relative_to(PROJECT_ROOT))

            # Prune excluded directories in-place
            dirs[:] = [
                d
                for d in dirs
                if not any(skip in (root_path / d).parts for skip in _skip_dirs)
                and not any(rel_root.startswith(skip) for skip in _skip_dirs)
            ]

            for fname in files:
                fpath = root_path / fname
                rel_file = str(fpath.relative_to(PROJECT_ROOT))

                # Skip by full relative path
                if any(rel_file == skip or rel_file.replace("\\", "/") == skip for skip in _skip_rel_paths):
                    continue

                # Skip if any path segment matches a directory-level skip
                if any(skip in fpath.parts for skip in _skip_dirs):
                    continue

                ext = fpath.suffix.lower()
                if ext in SCAN_EXTENSIONS or ext in SCAN_BINARY_EXTENSIONS:
                    yield fpath

    def _scan_file_sync(self, path: Path) -> list[dict[str, Any]]:
        """Run all scan layers on a single file. Returns list of threat dicts."""
        threats: list[dict[str, Any]] = []
        rel = str(path.relative_to(PROJECT_ROOT))

        try:
            raw = path.read_bytes()
        except OSError:
            return threats

        sha256 = hashlib.sha256(raw).hexdigest()

        # Layer 1: YARA
        if self._yara_rules is not None:
            try:
                matches = self._yara_rules.match(data=raw)
                reviewed = YARA_REVIEWED_ALLOWLIST.get(rel.replace("\\", "/"), {})
                for m in matches:
                    if m.rule in reviewed:
                        logger.debug("AV: YARA %s on %s is a reviewed false positive", m.rule, rel)
                        continue
                    severity = m.meta.get("severity", "medium")
                    threats.append(
                        self._make_threat(
                            rel,
                            "yara_match",
                            severity,
                            f"YARA rule '{m.rule}' matched: {m.meta.get('description', '')}",
                            sha256,
                        )
                    )
            except Exception as exc:
                logger.debug("AV: YARA scan error on %s: %s", path, exc)

        # Layer 2: ClamAV
        if self._clamd is not None:
            try:
                result = self._clamd.instream(raw)
                status, virus_name = result.get("stream", ("OK", ""))
                if status == "FOUND":
                    threats.append(
                        self._make_threat(
                            rel,
                            "clamav_detection",
                            "critical",
                            f"ClamAV: {virus_name}",
                            sha256,
                        )
                    )
            except Exception as exc:
                logger.debug("AV: ClamAV scan error on %s: %s", path, exc)

        # Layer 3: Entropy (text files only)
        # Minified JS/TS build artefacts have naturally high entropy due to
        # identifier mangling and whitespace removal — skip them to avoid
        # false positives on legitimate frontend build output.
        _is_minified = (
            ".min." in path.name
            or path.stem.endswith(".chunk")
            or any(seg in path.parts for seg in ("dist", "build", ".next", "out", "static"))
        )
        if path.suffix.lower() in SCAN_EXTENSIONS and not _is_minified:
            entropy = _shannon_entropy(raw)
            if entropy > 7.2:
                threats.append(
                    self._make_threat(
                        rel,
                        "high_entropy",
                        "high",
                        f"Shannon entropy={entropy:.3f} (>7.2) — possible obfuscated payload",
                        sha256,
                    )
                )

        # Layer 4: Suspicious patterns (text files only)
        if path.suffix.lower() in SCAN_EXTENSIONS:
            try:
                text = raw.decode("utf-8", errors="replace")
                for name, pattern, severity in SUSPICIOUS_PATTERNS:
                    if pattern.search(text):
                        threats.append(
                            self._make_threat(
                                rel,
                                f"pattern_{name}",
                                severity,
                                f"Suspicious pattern '{name}' detected",
                                sha256,
                            )
                        )
            except Exception as exc:
                logger.debug("AV: pattern scan error on %s: %s", path, exc)

        return threats

    def _scan_processes(self) -> list[dict[str, Any]]:
        """Check running processes for unexpected network connections."""
        threats: list[dict[str, Any]] = []
        try:
            suspicious_names = {"nc", "ncat", "netcat", "xmrig", "minerd", "cgminer"}
            for proc in psutil.process_iter(["pid", "name", "cmdline", "connections"]):
                try:
                    name = (proc.info.get("name") or "").lower()
                    if name in suspicious_names:
                        threats.append(
                            self._make_threat(
                                f"process:{proc.info['pid']}:{name}",
                                "suspicious_process",
                                "critical",
                                f"Suspicious process detected: {name} (pid={proc.info['pid']})",
                                "",
                            )
                        )
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    ...  # nosec B110
        except Exception as exc:
            logger.debug("AV: process scan error: %s", exc)
        return threats

    @staticmethod
    def _make_threat(path: str, threat_type: str, severity: str, detail: str, sha256: str) -> dict[str, Any]:
        threat_id = hashlib.sha256(f"{path}:{threat_type}:{detail}".encode()).hexdigest()[:16]
        return {
            "id": threat_id,
            "path": path,
            "threat_type": threat_type,
            "severity": severity,
            "detail": detail,
            "detected_at": datetime.now(UTC).isoformat(),
            "sha256": sha256,
            "quarantined": False,
            "quarantine_path": None,
        }

    # ── Quarantine ────────────────────────────────────────────────────────────

    def quarantine_threat(self, threat_id: str) -> dict[str, Any]:
        """Move a detected threat file to quarantine."""
        threat = next((t for t in self._threats if t["id"] == threat_id), None)
        if threat is None:
            raise ValueError(f"Threat {threat_id} not found")
        if threat["quarantined"]:
            return threat

        src = PROJECT_ROOT / threat["path"]
        if not src.exists():
            threat["quarantined"] = True
            threat["quarantine_path"] = "file_already_removed"
            return threat

        QUARANTINE_DIR.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
        dest = QUARANTINE_DIR / f"{ts}_{src.name}"
        try:
            import shutil

            shutil.move(str(src), str(dest))
            threat["quarantined"] = True
            threat["quarantine_path"] = str(dest.relative_to(PROJECT_ROOT))
            logger.warning("AV: quarantined %s → %s", src, dest)
        except OSError as exc:
            logger.error("Quarantine failed for threat %s: %s", threat.get("id"), exc)
            raise RuntimeError("Quarantine failed — check server logs") from None
        return threat

    # ── FastAPI router ────────────────────────────────────────────────────────

    def mount_router(self, app: FastAPI) -> None:
        router = self._build_router()
        app.include_router(router)
        logger.info("AntivirusScanner: router mounted at /api/security/av")

    def _build_router(self) -> APIRouter:
        router = APIRouter(
            prefix="/api/security/av",
            tags=["antivirus"],
            # Every route, reads included: the page is admin-only and the data
            # (file paths, scan matches, patch diffs) is operations data (audit S-01).
            dependencies=[Depends(_admin_gate())],
        )
        scanner = self

        class ScanRequest(BaseModel):
            file_path: str | None = None

        class QuarantineRequest(BaseModel):
            threat_id: str

        @router.get("/status")
        async def av_status(request: Request):
            _require_auth(request)
            return {
                "running": scanner._running,
                "yara_enabled": YARA_AVAILABLE and scanner._yara_rules is not None,
                "clamd_enabled": scanner._clamd is not None,
                "total_threats": len(scanner._threats),
                "last_scan": scanner._last_scan,
            }

        @router.get("/threats", response_model=list[Threat])
        async def list_threats(request: Request, severity: str | None = None):
            _require_auth(request)
            threats = scanner._threats
            if severity:
                threats = [t for t in threats if t["severity"] == severity]
            return [Threat(**t) for t in threats[-200:]]

        @router.post("/scan")
        async def trigger_scan(request: Request):
            _require_admin(request)
            summary = await scanner.scan_project()
            return summary

        # Allowlist for scan file paths: relative path components only.
        # Each component is alphanumeric + underscore + hyphen + dot (for extensions).
        # No leading slash, no ".." segments, no path separators in component names.
        _SCAN_PATH_RE = re.compile(
            r"^(?:[A-Za-z0-9_\-][A-Za-z0-9_\-. ]{0,127})(?:/[A-Za-z0-9_\-][A-Za-z0-9_\-. ]{0,127}){0,15}$"
        )

        @router.post("/scan/file")
        async def scan_file(request: Request, body: ScanRequest):
            import os as _os

            _require_admin(request)
            if not body.file_path:
                raise HTTPException(status_code=400, detail="file_path required")

            # Validate against strict allowlist — no absolute paths, no ".." segments.
            # Reconstruct the path from m.group(0) (regex match output) so no
            # tainted data flows into path construction (CodeQL #24613/#24632).
            _raw = body.file_path.strip()
            if ".." in _raw.split("/"):
                raise HTTPException(status_code=400, detail="Invalid file path")
            _m = _SCAN_PATH_RE.match(_raw)
            if _m is None:
                raise HTTPException(status_code=400, detail="Invalid file path")
            _safe_rel: str = _m.group(0)  # untainted — output of regex match

            resolved_root = PROJECT_ROOT.resolve()
            _candidate_str: str = _os.path.join(str(resolved_root), _safe_rel)
            try:
                path = Path(_candidate_str).resolve()
                path.relative_to(resolved_root)  # raises ValueError if outside root
            except (ValueError, OSError):
                raise HTTPException(status_code=400, detail="Invalid file path") from None
            if not path.exists():
                raise HTTPException(status_code=404, detail="File not found")
            threats = await asyncio.get_running_loop().run_in_executor(None, scanner._scan_file_sync, path)
            return {"file": _safe_rel, "threats": threats}

        @router.post("/quarantine")
        async def quarantine(request: Request, body: QuarantineRequest):
            _require_admin(request)
            try:
                result = scanner.quarantine_threat(body.threat_id)
                return result
            except ValueError as exc:
                logger.warning("Quarantine threat not found: %s", exc)
                raise HTTPException(status_code=404, detail="Threat not found") from None
            except RuntimeError as exc:
                logger.error("Quarantine operation failed: %s", exc)
                raise HTTPException(status_code=500, detail="Quarantine failed — check server logs") from None

        return router


# ── Auth helpers ──────────────────────────────────────────────────────────────


def _require_auth(request: Request) -> dict[str, Any]:
    try:
        from auth.jwt import verify_token

        _credentials_exc = HTTPException(status_code=401, detail="Invalid or expired token")
        token = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        if not token:
            raise HTTPException(status_code=401, detail="Authentication required")
        return verify_token(token, _credentials_exc)
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("Antivirus auth token decode failed: %s", exc)
        raise HTTPException(status_code=401, detail="Invalid or expired token") from None


def _require_admin(request: Request) -> dict[str, Any]:
    payload = _require_auth(request)
    role = payload.get("role", "")
    if role not in ("admin", "superadmin"):
        raise HTTPException(status_code=403, detail="Admin role required")
    return payload


# ── Module-level singleton ────────────────────────────────────────────────────

_scanner_instance: AntivirusScanner | None = None
_scanner_lock = threading.Lock()


def get_scanner() -> AntivirusScanner:
    global _scanner_instance  # pylint: disable=global-statement
    if _scanner_instance is None:
        with _scanner_lock:
            if _scanner_instance is None:
                _scanner_instance = AntivirusScanner()
    return _scanner_instance


async def start_av_scanner(app: FastAPI) -> None:
    """
    Start the antivirus scanner and mount its router.
    Call from connect_to_life.py or app lifespan.
    """
    scanner = get_scanner()
    await scanner.start(app)
    logger.info("AntivirusScanner: background scan task started")


# ── Module-level eager router ─────────────────────────────────────────────────
# Registered by router_registry.py at import time. Delegates to get_scanner()
# at request time so the live instance is used once start_av_scanner() runs.


def _av_require_auth(request: Request) -> None:
    """Verify Bearer JWT — used as Depends() on AV router read endpoints."""
    try:
        from auth.jwt import decode_access_token as _decode

        token = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        if not token:
            raise HTTPException(status_code=401, detail="Authentication required")
        _decode(token)
    except HTTPException:
        raise
    except ImportError:  # nosec B110
        logger.warning("AV router: auth.jwt unavailable, auth skipped")
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Authentication failed") from exc


def _av_require_admin(request: Request) -> None:
    """Verify Bearer JWT and require admin/superadmin — used as Depends() on mutating endpoints."""
    try:
        from auth.jwt import decode_access_token as _decode

        token = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        if not token:
            raise HTTPException(status_code=401, detail="Authentication required")
        payload = _decode(token)
        role = (payload or {}).get("role", "")
        if role not in ("admin", "superadmin"):
            raise HTTPException(status_code=403, detail="Admin role required")
    except HTTPException:
        raise
    except ImportError:  # nosec B110
        logger.warning("AV router: auth.jwt unavailable, admin check skipped")
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Authentication failed") from exc


def _admin_gate() -> Any:
    """The platform's admin dependency (``api.auth.require_role("admin")``).

    Imported when a router is built, not at module import, so this module stays
    importable without the API layer. A starter token was answered 200 by every
    read route here (page audit 2026-12, S-01): they checked only that the token
    decoded.
    """
    from api.auth import require_role

    return require_role("admin")


def _build_eager_av_router() -> APIRouter:
    r = APIRouter(
        prefix="/api/security/av",
        tags=["antivirus"],
        # Every route, reads included: the page is admin-only and the data
        # (file paths, scan matches, patch diffs) is operations data (audit S-01).
        dependencies=[Depends(_admin_gate())],
    )

    @r.get("/status")
    async def _av_status(_: None = Depends(_av_require_auth)):
        s = get_scanner()
        return {
            "running": s._running,
            "yara_enabled": YARA_AVAILABLE and s._yara_rules is not None,
            "clamd_enabled": s._clamd is not None,
            "total_threats": len(s._threats),
            "last_scan": s._last_scan,
        }

    @r.get("/threats")
    async def _threats(severity: str | None = None, _: None = Depends(_av_require_auth)):
        threats = get_scanner()._threats
        if severity:
            threats = [t for t in threats if t["severity"] == severity]
        return threats[-200:]

    @r.post("/scan")
    async def _scan(_: None = Depends(_av_require_admin)):
        return await get_scanner().scan_project()

    @r.post("/quarantine")
    async def _quarantine(body: dict, _: None = Depends(_av_require_admin)):
        threat_id = body.get("threat_id", "")
        if not threat_id:
            raise HTTPException(status_code=400, detail="threat_id required")
        try:
            return get_scanner().quarantine_threat(threat_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail="Threat not found") from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=500, detail="Quarantine failed — check server logs") from exc

    @r.post("/reconnect-clamd", summary="Re-attempt ClamAV daemon connection")
    async def _reconnect_clamd(_: None = Depends(_av_require_admin)):
        """Reconnect to the ClamAV daemon.

        Use this when clamd was not running at server startup but has since
        been started.  Returns the new connection status.
        """
        scanner = get_scanner()
        connected = scanner.reconnect_clamd()
        return {
            "clamd_connected": connected,
            "clamd_enabled": scanner._clamd is not None,
            "clamav_available": CLAMD_AVAILABLE,
        }

    return r


# Singleton eager router — imported by router_registry.py
av_router = _build_eager_av_router()


def get_av_engine() -> AntivirusScanner:
    """Return the singleton AntivirusScanner instance.

    Alias for :func:`get_scanner` — used by the security dashboard API.
    """
    return get_scanner()
