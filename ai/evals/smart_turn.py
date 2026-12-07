"""pipecat smart-turn v3.2 end-of-turn detector, run with onnxruntime on CPU.

Model: pipecat-ai/smart-turn-v3 (BSD-2-Clause; model card and
github.com/pipecat-ai/smart-turn LICENSE read at source 2026-11-30), file
smart-turn-v3.2-cpu.onnx (int8, Whisper-tiny encoder + linear head), pinned in
``ai/perception/weights.py``. Input: the last 8 s of 16 kHz audio (zero-padded
at the START when shorter), normalised to zero mean / unit variance, as
Whisper log-mel features (80 x 800). Output: P(turn complete).

The Whisper feature extractor is reimplemented in numpy (n_fft 400, hop 160,
Slaney mel 0-8 kHz, log10 clamped to max-8, (x+4)/4) so the server needs no
transformers/torch. ``score`` reports accuracy by group for the labelled
smart-turn data v3.2 test split (CC BY 4.0).
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

SR = 16000
N_SAMPLES = 8 * SR
N_FFT, HOP, N_MELS = 400, 160, 80
SMART_TURN_SHA256 = "2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f"  # pragma: allowlist secret
THRESHOLD = 0.5
_SLANEY_BREAK_HZ, _SLANEY_BREAK_MEL = 1000.0, 15.0


def last_8_seconds(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float32)
    if len(x) >= N_SAMPLES:
        return x[-N_SAMPLES:]
    return np.pad(x, (N_SAMPLES - len(x), 0))


def _hz_to_mel(f: np.ndarray) -> np.ndarray:  # Slaney
    f = np.asarray(f, dtype=np.float64)
    mel = f / (200.0 / 3)
    log_t = f >= _SLANEY_BREAK_HZ
    out = np.where(
        log_t, _SLANEY_BREAK_MEL + np.log(np.maximum(f, 1e-10) / _SLANEY_BREAK_HZ) / (np.log(6.4) / 27.0), mel
    )
    if np.isnan(out).any():
        raise ValueError("hz_to_mel produced NaN (NaN frequency input)")
    return out


def _mel_to_hz(m: np.ndarray) -> np.ndarray:
    m = np.asarray(m, dtype=np.float64)
    f = m * (200.0 / 3)
    out = np.where(m >= _SLANEY_BREAK_MEL, _SLANEY_BREAK_HZ * np.exp((np.log(6.4) / 27.0) * (m - _SLANEY_BREAK_MEL)), f)
    if np.isnan(out).any():
        raise ValueError("mel_to_hz produced NaN (NaN mel input)")
    return out


@lru_cache(maxsize=1)
def _mel_filters() -> np.ndarray:
    fft_freqs = np.linspace(0, SR / 2, N_FFT // 2 + 1)
    mel_pts = np.linspace(_hz_to_mel(np.array(0.0)), _hz_to_mel(np.array(SR / 2)), N_MELS + 2)
    hz = _mel_to_hz(mel_pts)
    fdiff = np.diff(hz)
    ramps = hz[:, None] - fft_freqs[None, :]
    lower = -ramps[:-2] / fdiff[:-1, None]
    upper = ramps[2:] / fdiff[1:, None]
    w = np.maximum(0, np.minimum(lower, upper))
    w *= (2.0 / (hz[2 : N_MELS + 2] - hz[:N_MELS]))[:, None]
    return w  # (80, 201)


def whisper_log_mel(audio: np.ndarray) -> np.ndarray:
    x = last_8_seconds(audio).astype(np.float64)
    x = (x - x.mean()) / np.sqrt(x.var() + 1e-7)
    if np.isnan(x).any():
        raise ValueError("audio contains NaN samples; refusing to featurise it")
    pad = N_FFT // 2
    xp = np.pad(x, (pad, pad), mode="reflect")
    window = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(N_FFT) / N_FFT)  # periodic Hann
    n_frames = 1 + (len(xp) - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n_frames)[:, None]
    spec = np.abs(np.fft.rfft(xp[idx] * window, axis=1)) ** 2  # (frames, 201)
    mel = _mel_filters() @ spec.T  # (80, frames)
    log = np.log10(np.maximum(mel, 1e-10))[:, :-1]
    log = np.maximum(log, log.max() - 8.0)
    return ((log + 4.0) / 4.0).astype(np.float32)


class SmartTurn:
    def __init__(self, *, model_path: Path | str | None = None, session: Any = None) -> None:
        if session is None:
            if model_path is None:
                from ai.perception import weights

                model_path = weights.locate("smart-turn-v3.2-cpu.onnx")
            path = Path(model_path)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if digest != SMART_TURN_SHA256:
                raise ValueError(f"smart-turn weights sha256 {digest} is not the pinned {SMART_TURN_SHA256}")
            import onnxruntime as ort

            so = ort.SessionOptions()
            so.inter_op_num_threads = 1
            session = ort.InferenceSession(str(path), sess_options=so, providers=["CPUExecutionProvider"])
        self._session = session

    def predict(self, audio: np.ndarray) -> dict[str, Any]:
        feats = whisper_log_mel(audio)[None, :, :]
        p = float(self._session.run(None, {"input_features": feats})[0][0][0])
        return {"complete": p > THRESHOLD, "probability": p}


def _metrics(preds: Sequence[bool], labels: Sequence[bool]) -> dict[str, Any]:
    p = np.asarray(preds, dtype=bool)
    y = np.asarray(labels, dtype=bool)
    tp, fp, fn = int(np.count_nonzero(p & y)), int(np.count_nonzero(p & ~y)), int(np.count_nonzero(~p & y))
    return {
        "n": int(y.size),
        "accuracy": float(np.count_nonzero(p == y) / y.size) if y.size else None,
        "precision_complete": tp / (tp + fp) if tp + fp else None,
        "recall_complete": tp / (tp + fn) if tp + fn else None,
    }


def score(preds: Sequence[bool], labels: Sequence[bool], groups: Sequence[str]) -> dict[str, Any]:
    out = {"all": _metrics(preds, labels)}
    for g in sorted(set(groups)):
        sel = [i for i, gg in enumerate(groups) if gg == g]
        out[g] = _metrics([preds[i] for i in sel], [labels[i] for i in sel])
    return out


def _decode_bytes(blob: bytes) -> np.ndarray:
    import subprocess

    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", "pipe:0", "-ac", "1", "-ar", str(SR), "-f", "f32le", "pipe:1"],
        input=blob,
        check=True,
        capture_output=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.float32)


def evaluate_parquet(path: Path | str, model: SmartTurn | None = None) -> dict[str, Any]:
    """Score smart-turn on a smart-turn-data test parquet (needs pyarrow and ffmpeg; data stays local)."""
    import pyarrow.parquet as pq

    model = model or SmartTurn()
    t = pq.read_table(path, columns=["audio", "endpoint_bool", "synthetic", "language"]).to_pydict()
    preds, labels, groups = [], [], []
    for audio, label, synthetic in zip(t["audio"], t["endpoint_bool"], t["synthetic"], strict=True):
        preds.append(model.predict(_decode_bytes(audio["bytes"]))["complete"])
        labels.append(bool(label))
        groups.append("synthetic" if synthetic else "human")
    return score(preds, labels, groups)
