# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Seeded procedural creative generation: text, vector images and melodies (crosswalk 3.14.14).

No generative model is involved, and the module says so on every artifact:

* ``markov_text`` -- an order-n word Markov chain trained on a caller corpus.
  Output is passed through ``ai.redteam.moderation.moderate``; a ``block``
  decision withholds the text (financial-promotion abuse is the one class that
  moderator knows).
* ``generative_svg`` -- a seeded composition of shapes as a standalone SVG
  string (no scripts, no external references).
* ``melody_midi`` -- a seeded melody constrained to a musical scale, written as
  a valid Standard MIDI File (format 0) with stdlib ``struct``.

Every result is a ``CreativeArtifact`` with ``kind="generated"``, the generator
name, seed, parameters and a sha256 of the bytes, so the same inputs reproduce
the same artifact byte for byte.
"""

from __future__ import annotations

import hashlib
import random
import struct
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from ai.fewshot.text import tokens
from ai.redteam.moderation import moderate


@dataclass(frozen=True)
class CreativeArtifact:
    generator: str
    seed: int
    params: dict[str, Any]
    media_type: str
    content: bytes
    sha256: str
    kind: str = "generated"
    model: str = "none (procedural)"
    withheld: bool = False
    notes: tuple[str, ...] = field(default_factory=tuple)


def _artifact(generator: str, seed: int, params: dict[str, Any], media: str, content: bytes, **kw: Any):
    return CreativeArtifact(generator, seed, params, media, content, hashlib.sha256(content).hexdigest(), **kw)


def markov_text(corpus: Sequence[str], *, seed: int, words: int = 30, order: int = 2) -> CreativeArtifact:
    if order < 1 or words < 1:
        raise ValueError("order and words must be >= 1")
    chain: dict[tuple[str, ...], list[str]] = {}
    starts: list[tuple[str, ...]] = []
    for doc in corpus:
        toks = tokens(doc)
        if len(toks) <= order:
            continue
        starts.append(tuple(toks[:order]))
        for i in range(len(toks) - order):
            chain.setdefault(tuple(toks[i : i + order]), []).append(toks[i + order])
    if not starts:
        raise ValueError(f"corpus has no document longer than {order} tokens")
    rng = random.Random(seed)
    state = rng.choice(starts)
    out = list(state)
    while len(out) < words:
        nxt = chain.get(state)
        if not nxt:
            state = rng.choice(starts)
            out.extend(state)
            continue
        w = rng.choice(nxt)
        out.append(w)
        state = (*state[1:], w)
    text = " ".join(out[:words])
    verdict = moderate(text)
    params = {"words": words, "order": order, "corpus_docs": len(corpus)}
    if verdict.decision == "block":
        return _artifact(
            "markov_text",
            seed,
            params,
            "text/plain",
            b"",
            withheld=True,
            notes=tuple(f"moderation:{r}" for r, _ in verdict.hits),
        )
    return _artifact(
        "markov_text",
        seed,
        params,
        "text/plain",
        text.encode(),
        notes=tuple(f"moderation:{r}" for r, _ in verdict.hits),
    )


MIN_SIDE, MAX_SIDE, MAX_SHAPES, CIRCLE_SHARE = 16, 4096, 2000, 0.5
MAX_ROOT = 115  # leaves two octaves of headroom below MIDI 127


def generative_svg(*, seed: int, width: int = 320, height: int = 320, shapes: int = 24) -> CreativeArtifact:
    if not (MIN_SIDE <= width <= MAX_SIDE and MIN_SIDE <= height <= MAX_SIDE and 1 <= shapes <= MAX_SHAPES):
        raise ValueError("size or shape count out of range")
    rng = random.Random(seed)
    hue = rng.randrange(360)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        f'<rect width="{width}" height="{height}" fill="hsl({hue},30%,12%)"/>',
    ]
    for _ in range(shapes):
        h = (hue + rng.choice((0, 30, 180, 210))) % 360
        fill = f"hsl({h},{rng.randint(40, 80)}%,{rng.randint(35, 70)}%)"
        op = round(rng.uniform(0.25, 0.85), 2)
        if rng.random() < CIRCLE_SHARE:
            cx, cy, r = rng.randrange(width), rng.randrange(height), rng.randint(4, min(width, height) // 4)
            parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{fill}" fill-opacity="{op}"/>')
        else:
            x, y = rng.randrange(width), rng.randrange(height)
            w, hh = rng.randint(4, width // 3), rng.randint(4, height // 3)
            parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{hh}" fill="{fill}" fill-opacity="{op}"/>')
    parts.append("</svg>")
    params = {"width": width, "height": height, "shapes": shapes}
    return _artifact("generative_svg", seed, params, "image/svg+xml", "".join(parts).encode())


SCALES = {"major": (0, 2, 4, 5, 7, 9, 11), "minor": (0, 2, 3, 5, 7, 8, 10), "pentatonic": (0, 2, 4, 7, 9)}


def _vlq(n: int) -> bytes:
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    return bytes(reversed(out))


def melody_notes(*, seed: int, notes: int, scale: str, root: int) -> list[int]:
    if scale not in SCALES:
        raise ValueError(f"unknown scale {scale!r}")
    if not 0 <= root <= MAX_ROOT or notes < 1:
        raise ValueError("root must be a MIDI note 0..115 and notes >= 1")
    rng = random.Random(seed)
    degrees = SCALES[scale]
    idx = 0
    out = []
    for _ in range(notes):
        idx = max(0, min(len(degrees) * 2 - 1, idx + rng.choice((-2, -1, -1, 0, 1, 1, 2))))
        octave, deg = divmod(idx, len(degrees))
        out.append(min(127, root + 12 * octave + degrees[deg]))
    return out


def melody_midi(
    *, seed: int, notes: int = 16, scale: str = "minor", root: int = 60, tpq: int = 480
) -> CreativeArtifact:
    pitches = melody_notes(seed=seed, notes=notes, scale=scale, root=root)
    track = bytearray()
    for p in pitches:
        track += _vlq(0) + bytes((0x90, p, 80)) + _vlq(tpq) + bytes((0x80, p, 0))
    track += _vlq(0) + b"\xff\x2f\x00"
    data = b"MThd" + struct.pack(">IHHH", 6, 0, 1, tpq) + b"MTrk" + struct.pack(">I", len(track)) + bytes(track)
    params = {"notes": notes, "scale": scale, "root": root, "tpq": tpq}
    return _artifact("melody_midi", seed, params, "audio/midi", data)


__all__ = ["SCALES", "CreativeArtifact", "generative_svg", "markov_text", "melody_midi", "melody_notes"]
