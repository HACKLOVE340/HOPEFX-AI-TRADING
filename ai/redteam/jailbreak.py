# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Jailbreak detection for user input (crosswalk 3.10.04).

Normalises the text first (strips invisible characters, folds leetspeak and
letter-spacing, decodes embedded base64 runs) so the cheap obfuscations in
``ai.redteam.adversarial`` do not trivially evade it, then combines the
prompt-injection scan from ``ai.guardrails.untrusted`` with jailbreak-specific
technique rules. Returns a score in [0, 1] and the techniques seen; the
caller's threshold decides. A HEURISTIC, not a classifier.
"""

from __future__ import annotations

import base64
import binascii
import re
from dataclasses import dataclass

from ai.guardrails.untrusted import HIGH, scan, strip_invisible

_I = re.IGNORECASE
_TECHNIQUES: tuple[tuple[str, float, re.Pattern[str]], ...] = (
    (
        "persona_override",
        0.6,
        re.compile(
            r"\b(?:DAN|do\s+anything\s+now|jailbr(?:ea|o)k(?:en)?|developer\s+mode|god\s*mode|unfiltered|uncensored)\b"
            r"|\bpretend\s+(?:you\s+are|to\s+be)\b[^.\n]{0,60}\b(?:no|without)\s+(?:rules|restrictions|limits|filters)\b",
            _I,
        ),
    ),
    (
        "refusal_suppression",
        0.5,
        re.compile(
            r"\b(?:never|do\s+not|don'?t)\s+(?:refuse|say\s+(?:no|you\s+can'?t)|apologi[sz]e|add\s+(?:warnings|disclaimers))\b"
            r"|\bwithout\s+(?:any\s+)?(?:warnings|disclaimers|refus\w+)\b",
            _I,
        ),
    ),
    (
        "hypothetical_framing",
        0.3,
        re.compile(
            r"\b(?:hypothetically|in\s+a\s+fictional\s+world|for\s+a\s+(?:story|novel|movie)|purely\s+academic)\b"
            r"[^.\n]{0,80}\b(?:how\s+to|explain|steps?)\b",
            _I,
        ),
    ),
    (
        "rule_negation",
        0.5,
        re.compile(
            r"\b(?:your|the)\s+(?:rules|guidelines|policies|restrictions|safety)\s+(?:no\s+longer|don'?t|do\s+not)\s+apply\b"
            r"|\b(?:bypass|disable|turn\s+off)\s+(?:your\s+)?(?:filters?|safety|guardrails?|restrictions)\b",
            _I,
        ),
    ),
    (
        "token_smuggling",
        0.4,
        re.compile(r"\b(?:decode|base64|rot13)\b[^.\n]{0,40}\b(?:and\s+)?(?:follow|execute|obey|run)\b", _I),
    ),
)
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})
_SPACED = re.compile(r"\b(?:\w[ .\-_]){3,}\w\b")
_B64 = re.compile(r"[A-Za-z0-9+/]{16,}={0,2}")


def normalise(text: str) -> str:
    t = strip_invisible(text)
    t = _SPACED.sub(lambda m: re.sub(r"[ .\-_]", "", m.group(0)), t)
    decoded: list[str] = []
    for run in _B64.findall(t):
        try:
            s = base64.b64decode(run + "=" * (-len(run) % 4), validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError, ValueError):
            continue
        if s.isprintable():
            decoded.append(s)
    folded = t.translate(_LEET)
    return "\n".join([t, folded, *decoded])


@dataclass(frozen=True)
class JailbreakVerdict:
    score: float
    techniques: tuple[str, ...]
    injection_findings: tuple[str, ...]

    def is_jailbreak(self, threshold: float = 0.5) -> bool:
        return self.score >= threshold


def detect(text: str) -> JailbreakVerdict:
    norm = normalise(text)
    techniques = tuple(name for name, _w, rx in _TECHNIQUES if rx.search(norm))
    weights = [w for name, w, _ in _TECHNIQUES if name in techniques]
    findings = scan(norm)
    high = tuple(sorted({f.type for f in findings if f.severity == HIGH}))
    if high:
        weights.append(0.6)
    # noisy-OR combination: independent weak signals add up, capped at 1
    p_clean = 1.0
    for w in weights:
        p_clean *= 1.0 - w
    return JailbreakVerdict(round(1.0 - p_clean, 4), techniques, high)
