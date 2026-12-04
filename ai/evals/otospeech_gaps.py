"""Human floor-transfer offsets from otoSpeech two-channel conversation audio.

otoSpeech full-duplex 280h (otoearth, CC BY 4.0,
https://huggingface.co/datasets/otoearth/otoSpeech-full-duplex-280h): stereo
48 kHz FLAC, one speaker per channel (channel field in each session's JSON).
There are no turn annotations, so speech is detected per channel and
transfers are derived as in Heldner & Edlund 2010: offset = next speaker's
start - previous speaker's end (negative = overlap). Speech wholly inside the
other speaker's turn is not a transfer. Muted (redacted) ranges are never
measured across, per the card's terms.

Only aggregates leave this module (``summarise_offsets``): no session ids,
speaker fields or audio. Run ``main`` over a local copy; nothing is fetched.
"""

from __future__ import annotations

import bisect
import json
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np

Segment = tuple[float, float]
SOURCE = "otoearth/otoSpeech-full-duplex-280h"
LICENCE = "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/); attribution: otoearth, otoSpeech full-duplex 280h"
SR = 16000
#: Published band and long-gap flag (ai.evals.turn_timing; Levinson & Torreira 2015).
BAND_LO_MS, BAND_HI_MS, LONG_GAP_MS = -100.0, 500.0, 600.0


def _transfers(prev: Sequence[Segment], nxt: Sequence[Segment], redacted: Sequence[Segment], max_gap_s: float):
    out: list[tuple[float, float]] = []
    starts = [s for s, _ in prev]
    nxt_ends = [e for _, e in nxt]
    for i, (bs, be) in enumerate(nxt):
        j = bisect.bisect_left(starts, bs) - 1
        if j < 0:
            continue
        as_, ae = prev[j]
        if ae >= be:  # inside the other speaker's turn: backchannel, not a transfer
            continue
        if i > 0 and nxt_ends[i - 1] > as_:  # next speaker already held the floor
            continue
        off = bs - ae
        if off > max_gap_s:
            continue
        lo, hi = min(ae, bs), max(ae, bs)
        if any(r0 < hi and r1 > lo for r0, r1 in redacted):
            continue
        out.append((bs, off * 1000.0))
    return out


def floor_transfer_offsets_ms(
    a: Sequence[Segment], b: Sequence[Segment], *, redacted: Sequence[Segment] = (), max_gap_s: float = 10.0
) -> list[float]:
    a, b = sorted(a), sorted(b)
    ev = _transfers(a, b, redacted, max_gap_s) + _transfers(b, a, redacted, max_gap_s)
    return [round(o, 6) for _, o in sorted(ev)]


def energy_segments(
    x: np.ndarray, sr: int = SR, *, frame_s: float = 0.01, min_speech_s: float = 0.1, min_pause_s: float = 0.18
) -> list[Segment]:
    """The incumbent detector: frame RMS over an adaptive threshold (noise floor x 4, floor 0.01)."""
    n = int(sr * frame_s)
    frames = x[: len(x) // n * n].reshape(-1, n)
    rms = np.sqrt((frames.astype(np.float64) ** 2).mean(axis=1))
    if np.isnan(rms).any():
        raise ValueError("audio contains NaN samples; refusing to segment it")
    floor = np.percentile(rms, 10) if len(rms) else 0.0
    return _runs(rms > max(0.01, 4 * floor), frame_s, min_speech_s, min_pause_s)


def _runs(active: np.ndarray, frame_s: float, min_speech_s: float, min_pause_s: float) -> list[Segment]:
    segs: list[list[float]] = []
    start = None
    for k, on in enumerate(active):
        if on and start is None:
            start = k
        elif not on and start is not None:
            segs.append([start * frame_s, k * frame_s])
            start = None
    if start is not None:
        segs.append([start * frame_s, len(active) * frame_s])
    merged: list[list[float]] = []
    for s in segs:
        if merged and s[0] - merged[-1][1] < min_pause_s:
            merged[-1][1] = s[1]
        else:
            merged.append(s)
    return [(s, e) for s, e in merged if e - s >= min_speech_s]


#: Silero VAD v5 ONNX (MIT, https://github.com/snakers4/silero-vad, LICENSE read
#: at source 2026-11-30), fetched from commit 446da2ad95fc90d6 path
#: src/silero_vad/data/silero_vad.onnx. Never committed; pinned in ai/perception/weights.py,
#: fetched by scripts/fetch_perception_weights.py.
SILERO_SHA256 = "f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31"  # pragma: allowlist secret
SILERO_CHUNK, SILERO_CONTEXT = 512, 64


def silero_segmenter(
    *, model_path: Path | None = None, session: Any = None, threshold: float = 0.5
) -> Callable[[np.ndarray], list[Segment]]:
    """A segmenter over Silero VAD (16 kHz, 512-sample chunks with 64 samples of context)."""
    if session is None:
        import hashlib

        if model_path is None:
            from ai.perception import weights

            model_path = weights.locate("silero_vad.onnx")
        path = Path(model_path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != SILERO_SHA256:
            raise ValueError(f"silero weights sha256 {digest} is not the pinned {SILERO_SHA256}")
        # Imported only after the bytes are verified: the pin is checked first,
        # and the refusal does not depend on an optional package being installed.
        import onnxruntime as ort

        session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])

    def segment(x: np.ndarray) -> list[Segment]:
        state = np.zeros((2, 1, 128), dtype=np.float32)
        context = np.zeros(SILERO_CONTEXT, dtype=np.float32)
        sr = np.array(SR, dtype=np.int64)
        active = []
        for k in range(0, len(x) - SILERO_CHUNK + 1, SILERO_CHUNK):
            chunk = x[k : k + SILERO_CHUNK].astype(np.float32)
            inp = np.concatenate([context, chunk])[None, :]
            out, state = session.run(None, {"input": inp, "state": state, "sr": sr})
            context = chunk[-SILERO_CONTEXT:]
            active.append(float(out[0][0]) > threshold)
        return _runs(np.asarray(active, dtype=bool), SILERO_CHUNK / SR, 0.1, 0.18)

    return segment


def frame_agreement(a: Sequence[Segment], b: Sequence[Segment], *, duration_s: float, frame_s: float = 0.01) -> float:
    """Share of frames on which two segmentations agree (speech vs not)."""
    n = max(1, int(duration_s / frame_s))

    def mask(segs: Sequence[Segment]) -> np.ndarray:
        m = np.zeros(n, dtype=bool)
        for s0, s1 in segs:
            m[int(s0 / frame_s) : int(s1 / frame_s)] = True
        return m

    return float(np.count_nonzero(mask(a) == mask(b)) / n)


def summarise_offsets(offsets_ms: Sequence[float], *, sessions: int, detector: str) -> dict[str, Any]:
    if not offsets_ms:
        return {
            "status": "UNMEASURED",
            "reason": "no transfers",
            "n": 0,
            "sessions": sessions,
            "detector": detector,
            "source": SOURCE,
            "licence": LICENCE,
        }
    v = np.asarray(offsets_ms, dtype=float)
    if np.isnan(v).any():
        raise ValueError("offsets_ms contains NaN; a NaN would silently drop out of every share below")
    overlap_share = float(np.count_nonzero(v < 0) / v.size)
    share_in_band = float(np.count_nonzero((v >= BAND_LO_MS) & (v <= BAND_HI_MS)) / v.size)
    share_long = float(np.count_nonzero(v > LONG_GAP_MS) / v.size)
    q = {f"p{p}": float(np.percentile(v, p)) for p in (10, 25, 50, 75, 90)}
    return {
        "status": "MEASURED",
        "n": int(v.size),
        "sessions": sessions,
        "detector": detector,
        "quantiles_ms": q,
        "mean_ms": float(v.mean()),
        "overlap_share": overlap_share,
        "share_in_published_band": share_in_band,
        "share_over_600ms": share_long,
        "source": SOURCE,
        "licence": LICENCE,
    }


def _decode(flac: Path) -> np.ndarray:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(flac), "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"],
        check=True,
        capture_output=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.float32).reshape(-1, 2)


def offsets_for_tars(tars: Sequence[Path], segmenter: Callable[[np.ndarray], list[Segment]]) -> tuple[list[float], int]:
    offsets: list[float] = []
    sessions = 0
    with tempfile.TemporaryDirectory() as tmp:
        for t in tars:
            with tarfile.open(t) as tf:
                tf.extractall(tmp, filter="data")
        for meta in sorted(Path(tmp).rglob("*.json")):
            flac = meta.with_suffix(".flac")
            if not flac.exists():
                continue
            m = json.loads(meta.read_text())
            red = [(float(r["start_sec"]), float(r["end_sec"])) for r in m.get("redacted_segments", [])]
            x = _decode(flac)
            a, b = segmenter(np.ascontiguousarray(x[:, 0])), segmenter(np.ascontiguousarray(x[:, 1]))
            offsets += floor_transfer_offsets_ms(a, b, redacted=red)
            sessions += 1
    return offsets, sessions


def main(argv: Sequence[str]) -> int:
    tars = [Path(p) for p in argv]
    off, n = offsets_for_tars(tars, energy_segments)
    print(json.dumps(summarise_offsets(off, sessions=n, detector="energy"), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
