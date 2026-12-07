# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# ruff: noqa: PLR2004  (image geometry, thresholds and landmark indices are named where used)
"""Real CPU perception providers behind ``ai.perception.contract``.

Each provider imports its package lazily and raises ``PerceptionUnavailable`` when the
package or its verified weights are absent -- it never returns an empty answer in place
of a refusal. Every model runs on CPU; onnxruntime picks a CUDA provider automatically
when one is installed and available.

* ``RapidOCRProvider``   -- OCR + text detection (3.8.18, 3.8.17), rapidocr-onnxruntime,
  PP-OCR ONNX weights bundled in the wheel (Apache-2.0).
* ``YoloxOnnxProvider``  -- COCO-80 object detection (3.8.16), YOLOX-nano ONNX from the
  YOLOX GitHub release, sha256-pinned in ``ai.perception.weights`` (Apache-2.0).
* ``MediaPipeHandsProvider`` -- hand landmarks (mediapipe legacy ``solutions.hands``,
  models in the wheel, Apache-2.0); gestures are RULES over the 21 landmarks, not a
  learned gesture model (the MediaPipe gesture .task file is hosted on a blocked domain).
* ``MediaPipeFaceExpressionProvider`` -- face mesh landmarks (wheel-bundled); expression
  is a geometric heuristic (mouth opening, mouth-corner lift), not a trained expression
  model. Consent-gated by the contract; emits no identity, embedding or landmarks.
* ``TfidfToxicityProvider`` -- TF-IDF + logistic regression trained on the pinned
  Davidson et al. (2017) tweet corpus (MIT). Only labels ``toxic`` / ``hate``.
  Measured quality is in ``docs/audit/evidence/perception-models-2026-11-08.json``.
"""

from __future__ import annotations

import csv
import importlib.util
import logging
import os
import sys
import threading
from collections.abc import Sequence
from typing import Any

import numpy as np

from ai.perception import weights
from ai.perception.contract import (
    Label,
    PerceptionRegistry,
    PerceptionRequest,
    PerceptionTask,
    PerceptionUnavailable,
)

logger = logging.getLogger(__name__)

COCO_CLASSES = [
    "person",
    "bicycle",
    "car",
    "motorcycle",
    "airplane",
    "bus",
    "train",
    "truck",
    "boat",
    "traffic_light",
    "fire_hydrant",
    "stop_sign",
    "parking_meter",
    "bench",
    "bird",
    "cat",
    "dog",
    "horse",
    "sheep",
    "cow",
    "elephant",
    "bear",
    "zebra",
    "giraffe",
    "backpack",
    "umbrella",
    "handbag",
    "tie",
    "suitcase",
    "frisbee",
    "skis",
    "snowboard",
    "sports_ball",
    "kite",
    "baseball_bat",
    "baseball_glove",
    "skateboard",
    "surfboard",
    "tennis_racket",
    "bottle",
    "wine_glass",
    "cup",
    "fork",
    "knife",
    "spoon",
    "bowl",
    "banana",
    "apple",
    "sandwich",
    "orange",
    "broccoli",
    "carrot",
    "hot_dog",
    "pizza",
    "donut",
    "cake",
    "chair",
    "couch",
    "potted_plant",
    "bed",
    "dining_table",
    "toilet",
    "tv",
    "laptop",
    "mouse",
    "remote",
    "keyboard",
    "cell_phone",
    "microwave",
    "oven",
    "toaster",
    "sink",
    "refrigerator",
    "book",
    "clock",
    "vase",
    "scissors",
    "teddy_bear",
    "hair_drier",
    "toothbrush",
]


def _has(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def mediapipe_legacy_solutions_reason() -> str | None:
    """None when mediapipe exposes the legacy ``solutions`` API the hand/face providers use.

    Newer mediapipe releases removed ``mp.solutions``; ``requirements-perception.txt`` pins a
    release that has it. Returns the reason string when the API is missing, so registration can
    record it in ``SKIPPED`` instead of registering a provider that fails on first use.
    """
    if not _has("mediapipe"):
        return "mediapipe is not installed"
    try:
        import mediapipe as mp  # type: ignore[import-not-found]

        solutions = mp.solutions
        solutions.hands, solutions.face_mesh  # noqa: B018 - attribute probe
    except Exception as exc:  # ImportError/AttributeError, or a broken native build
        version = getattr(sys.modules.get("mediapipe"), "__version__", "unknown")
        return f"mediapipe {version} lacks the legacy solutions API ({type(exc).__name__}); install the version pinned in requirements-perception.txt"
    return None


def _rgb(frame: np.ndarray) -> np.ndarray:
    if frame.ndim == 2:
        return np.repeat(frame[:, :, None], 3, axis=2)
    if frame.shape[2] == 1:
        return np.repeat(frame, 3, axis=2)
    return np.ascontiguousarray(frame[:, :, :3])


def _clip_box(box: Sequence[float], w: int, h: int) -> tuple[float, float, float, float] | None:
    x1, y1, x2, y2 = (float(v) for v in box)
    x1, x2 = max(0.0, min(x1, w)), max(0.0, min(x2, w))
    y1, y2 = max(0.0, min(y1, h)), max(0.0, min(y2, h))
    if x2 - x1 < 1 or y2 - y1 < 1:
        return None
    return (x1, y1, x2, y2)


def _ort_providers() -> list[str]:
    import onnxruntime as ort  # type: ignore[import-not-found]

    avail = ort.get_available_providers()
    return [p for p in ("CUDAExecutionProvider", "CPUExecutionProvider") if p in avail]


# --------------------------------------------------------------------------- OCR
class RapidOCRProvider:
    name = "rapidocr"
    model_id = "rapidocr-onnxruntime PP-OCR (det+cls+rec, wheel-bundled)"

    def __init__(self) -> None:
        self._engine: Any = None
        self._lock = threading.Lock()

    def supports(self, task: PerceptionTask) -> bool:
        return task is PerceptionTask.OCR

    def _load(self) -> Any:
        with self._lock:
            if self._engine is None:
                try:
                    from rapidocr_onnxruntime import RapidOCR  # type: ignore[import-not-found]
                except ImportError as exc:
                    raise PerceptionUnavailable(PerceptionTask.OCR, "rapidocr-onnxruntime is not installed") from exc
                self._engine = RapidOCR()
            return self._engine

    def run(self, request: PerceptionRequest) -> Sequence[Label]:
        engine = self._load()
        frame = request.frames[0]
        h, w = frame.pixels.shape[:2]
        result, _ = engine(_rgb(frame.pixels)[:, :, ::-1])  # rapidocr expects BGR like cv2
        labels: list[Label] = []
        for quad, text, score in result or []:
            pts = np.asarray(quad, dtype=float)
            box = _clip_box((pts[:, 0].min(), pts[:, 1].min(), pts[:, 0].max(), pts[:, 1].max()), w, h)
            if box is None or not str(text).strip():
                continue
            conf = float(min(1.0, max(0.0, float(score))))
            labels.append(Label("text", conf, box=box, text=str(text), extra={"quad": pts.tolist()}))
        return labels


# --------------------------------------------------------------------------- detection
def _nms(boxes: np.ndarray, scores: np.ndarray, thr: float) -> list[int]:
    order = scores.argsort()[::-1]
    keep: list[int] = []
    while order.size:
        i = int(order[0])
        keep.append(i)
        xx1 = np.maximum(boxes[i, 0], boxes[order[1:], 0])
        yy1 = np.maximum(boxes[i, 1], boxes[order[1:], 1])
        xx2 = np.minimum(boxes[i, 2], boxes[order[1:], 2])
        yy2 = np.minimum(boxes[i, 3], boxes[order[1:], 3])
        inter = np.clip(xx2 - xx1, 0, None) * np.clip(yy2 - yy1, 0, None)
        area = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
        iou = inter / (area[i] + area[order[1:]] - inter + 1e-9)
        order = order[1:][iou <= thr]
    return keep


class YoloxOnnxProvider:
    name = "yolox_onnx"
    model_id = "yolox_nano.onnx (YOLOX 0.1.1rc0, COCO-80)"
    input_size = 416

    def __init__(self, *, score_threshold: float = 0.35, nms_threshold: float = 0.45) -> None:
        self._session: Any = None
        self._lock = threading.Lock()
        self.score_threshold = score_threshold
        self.nms_threshold = nms_threshold

    def supports(self, task: PerceptionTask) -> bool:
        return task is PerceptionTask.OBJECT_DETECTION

    def _load(self) -> Any:
        with self._lock:
            if self._session is None:
                if not _has("onnxruntime"):
                    raise PerceptionUnavailable(PerceptionTask.OBJECT_DETECTION, "onnxruntime is not installed")
                try:
                    path = weights.locate("yolox_nano.onnx")
                except weights.WeightsUnavailable as exc:
                    raise PerceptionUnavailable(PerceptionTask.OBJECT_DETECTION, str(exc)) from exc
                import onnxruntime as ort

                self._session = ort.InferenceSession(str(path), providers=_ort_providers())
            return self._session

    def run(self, request: PerceptionRequest) -> Sequence[Label]:
        sess = self._load()
        img = _rgb(request.frames[0].pixels)
        h, w = img.shape[:2]
        s = self.input_size
        ratio = min(s / h, s / w)
        nh, nw = int(round(h * ratio)), int(round(w * ratio))
        ys = np.minimum((np.arange(nh) / ratio).astype(int), h - 1)
        xs = np.minimum((np.arange(nw) / ratio).astype(int), w - 1)
        padded = np.full((s, s, 3), 114, dtype=np.uint8)
        padded[:nh, :nw] = img[ys][:, xs]
        bgr = padded[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32)  # YOLOX trained on BGR 0..255
        out = sess.run(None, {sess.get_inputs()[0].name: bgr})[0][0]
        grids, strides = [], []
        for stride in (8, 16, 32):
            g = s // stride
            yv, xv = np.meshgrid(np.arange(g), np.arange(g), indexing="ij")
            grids.append(np.stack((xv, yv), 2).reshape(-1, 2))
            strides.append(np.full((g * g, 1), stride))
        grid = np.concatenate(grids)
        st = np.concatenate(strides)
        xy = (out[:, :2] + grid) * st
        with np.errstate(over="ignore"):
            # a non-finite size is masked out below, never emitted
            wh = np.exp(out[:, 2:4]) * st  # healer: ignore
        cls = out[:, 5:] * out[:, 4:5]
        cid = cls.argmax(1)
        score = cls[np.arange(len(cls)), cid]
        m = (score >= self.score_threshold) & np.isfinite(xy).all(axis=1) & np.isfinite(wh).all(axis=1)
        if not m.any():
            return []
        xy, wh, cid, score = xy[m], wh[m], cid[m], score[m]
        boxes = np.concatenate([xy - wh / 2, xy + wh / 2], 1) / ratio
        labels: list[Label] = []
        for c in np.unique(cid):
            idx = np.where(cid == c)[0]
            for k in _nms(boxes[idx], score[idx], self.nms_threshold):
                i = idx[k]
                box = _clip_box(boxes[i], w, h)
                if box is not None:
                    labels.append(Label(COCO_CLASSES[int(c)], float(score[i]), box=box))
        return labels


# --------------------------------------------------------------------------- hands / gestures
_TIPS, _PIPS = (8, 12, 16, 20), (6, 10, 14, 18)


def classify_hand(lm: np.ndarray) -> str:
    """Rule-based gesture over 21 normalised landmarks (x, y). Not a learned model."""
    extended = [bool(lm[t, 1] < lm[p, 1]) for t, p in zip(_TIPS, _PIPS, strict=True)]
    thumb_up = lm[4, 1] < lm[3, 1] < lm[2, 1] and not any(extended)
    if all(extended):
        return "open_palm"
    if thumb_up:
        return "thumb_up"
    if extended == [True, True, False, False]:
        return "victory"
    if extended == [True, False, False, False]:
        return "pointing_up"
    if not any(extended):
        return "closed_fist"
    return "unknown"


class MediaPipeHandsProvider:
    name = "mediapipe_hands"
    model_id = "mediapipe solutions.hands (wheel-bundled palm+landmark tflite) + rule gestures"

    def __init__(self) -> None:
        self._hands: Any = None
        self._lock = threading.Lock()

    def supports(self, task: PerceptionTask) -> bool:
        return task is PerceptionTask.GESTURE

    def _load(self) -> Any:
        with self._lock:
            if self._hands is None:
                try:
                    import mediapipe as mp

                    self._hands = mp.solutions.hands.Hands(static_image_mode=True, max_num_hands=2)
                except (ImportError, AttributeError) as exc:
                    raise PerceptionUnavailable(
                        PerceptionTask.GESTURE, "mediapipe with legacy solutions.hands is not installed"
                    ) from exc
            return self._hands

    def landmarks(self, frame: np.ndarray) -> list[np.ndarray]:
        res = self._load().process(_rgb(frame))
        return [np.array([(p.x, p.y) for p in hand.landmark]) for hand in (res.multi_hand_landmarks or [])]

    def run(self, request: PerceptionRequest) -> Sequence[Label]:
        fps = float(request.fps or 1)
        labels: list[Label] = []
        current, start, conf_sum, n = None, 0, 0.0, 0
        for i, frame in enumerate(request.frames):
            hands = self.landmarks(frame.pixels)
            g = classify_hand(hands[0]) if hands else None
            if g != current:
                if current not in (None, "unknown"):
                    labels.append(
                        Label(current, conf_sum / n, start_s=start / fps, end_s=i / fps, extra={"rule": True})
                    )
                current, start, conf_sum, n = g, i, 0.0, 0
            conf_sum, n = conf_sum + 1.0, n + 1
        if current not in (None, "unknown"):
            end = len(request.frames) / fps
            labels.append(Label(current, conf_sum / n, start_s=start / fps, end_s=end, extra={"rule": True}))
        return labels


# --------------------------------------------------------------------------- facial expression
class MediaPipeFaceExpressionProvider:
    name = "mediapipe_face_expression"
    model_id = "mediapipe solutions.face_mesh (wheel-bundled) + geometric expression heuristic"

    def __init__(self) -> None:
        self._mesh: Any = None
        self._lock = threading.Lock()

    def supports(self, task: PerceptionTask) -> bool:
        return task is PerceptionTask.FACIAL_EXPRESSION

    def _load(self) -> Any:
        with self._lock:
            if self._mesh is None:
                try:
                    import mediapipe as mp

                    self._mesh = mp.solutions.face_mesh.FaceMesh(static_image_mode=True, max_num_faces=1)
                except (ImportError, AttributeError) as exc:
                    raise PerceptionUnavailable(
                        PerceptionTask.FACIAL_EXPRESSION, "mediapipe with legacy solutions.face_mesh is not installed"
                    ) from exc
            return self._mesh

    def run(self, request: PerceptionRequest) -> Sequence[Label]:
        res = self._load().process(_rgb(request.frames[0].pixels))
        if not res.multi_face_landmarks:
            return []
        p = np.array([(q.x, q.y) for q in res.multi_face_landmarks[0].landmark])
        face_h = abs(p[152, 1] - p[10, 1]) or 1e-6
        mouth_open = abs(p[14, 1] - p[13, 1]) / face_h
        corner_lift = ((p[13, 1] + p[14, 1]) / 2 - (p[61, 1] + p[291, 1]) / 2) / face_h
        if mouth_open > 0.08:
            label, conf = "surprised", min(1.0, mouth_open / 0.15)
        elif corner_lift > 0.015:
            label, conf = "happy", min(1.0, corner_lift / 0.04)
        else:
            label, conf = "neutral", 0.5
        return [Label(label, float(conf), extra={"heuristic": True})]


# --------------------------------------------------------------------------- toxicity
class TfidfToxicityProvider:
    name = "tfidf_toxicity_davidson"
    model_id = "tfidf+logreg on Davidson 2017 (seed 0, 80/20 split)"
    # Licence not cleared for this use: see weights.PINS[...].needs_review.
    needs_review = weights.PINS["davidson_labeled_data.csv"].needs_review

    def __init__(self, *, threshold: float = 0.5) -> None:
        self._model: Any = None
        self._lock = threading.Lock()
        self.threshold = threshold
        self.metrics: dict[str, float] = {}

    def supports(self, task: PerceptionTask) -> bool:
        return task is PerceptionTask.TOXICITY

    @staticmethod
    def load_corpus() -> tuple[list[str], np.ndarray]:
        try:
            path = weights.locate("davidson_labeled_data.csv")
        except weights.WeightsUnavailable as exc:
            raise PerceptionUnavailable(PerceptionTask.TOXICITY, str(exc)) from exc
        texts, cls = [], []
        with path.open(encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                texts.append(row["tweet"])
                cls.append(int(row["class"]))  # 0 hate, 1 offensive, 2 neither
        return texts, np.asarray(cls)

    def _load(self) -> Any:
        with self._lock:
            if self._model is None:
                if not _has("sklearn"):
                    raise PerceptionUnavailable(PerceptionTask.TOXICITY, "scikit-learn is not installed")
                from sklearn.feature_extraction.text import TfidfVectorizer  # type: ignore[import-untyped]
                from sklearn.linear_model import LogisticRegression  # type: ignore[import-untyped]
                from sklearn.metrics import f1_score, roc_auc_score  # type: ignore[import-untyped]
                from sklearn.model_selection import train_test_split  # type: ignore[import-untyped]
                from sklearn.pipeline import make_pipeline  # type: ignore[import-untyped]

                texts, cls = self.load_corpus()
                y = (cls != 2).astype(int)  # toxic = hate or offensive
                x_tr, x_te, y_tr, y_te, c_tr, c_te = train_test_split(
                    texts, y, cls, test_size=0.2, random_state=0, stratify=cls
                )
                toxic = make_pipeline(
                    TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True),
                    LogisticRegression(max_iter=2000, class_weight="balanced"),
                ).fit(x_tr, y_tr)
                hate = make_pipeline(
                    TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True),
                    LogisticRegression(max_iter=2000, class_weight="balanced"),
                ).fit(x_tr, (c_tr == 0).astype(int))
                pt = toxic.predict_proba(x_te)[:, 1]
                ph = hate.predict_proba(x_te)[:, 1]
                self.metrics = {
                    "n_train": float(len(x_tr)),
                    "n_test": float(len(x_te)),
                    "toxic_auc": float(roc_auc_score(y_te, pt)),
                    "toxic_f1": float(f1_score(y_te, pt >= 0.5)),
                    "toxic_base_rate": float(y_te.mean()),
                    "hate_auc": float(roc_auc_score(c_te == 0, ph)),
                    "hate_f1": float(f1_score(c_te == 0, ph >= 0.5)),
                }
                self._model = (toxic, hate)
            return self._model

    def run(self, request: PerceptionRequest) -> Sequence[Label]:
        toxic, hate = self._load()
        text = str(request.text)
        out: list[Label] = []
        for name, model in (("toxic", toxic), ("hate", hate)):
            p = float(model.predict_proba([text])[0, 1])
            if p >= self.threshold:
                out.append(Label(name, p, extra={"trained_on": "davidson2017_tweets", "licence_needs_review": True}))
        return out


# --------------------------------------------------------------------------- registration
# Why each provider was left out by the last ``available_providers`` call.
SKIPPED: dict[str, str] = {}


def available_providers() -> list[Any]:
    """Providers whose package (and pinned weights, where needed) are present. Loads no model.

    A provider left out is recorded in ``SKIPPED`` with its reason and logged at WARNING,
    never dropped silently.
    """
    found: list[Any] = []
    SKIPPED.clear()

    def skip(name: str, reason: str) -> None:
        SKIPPED[name] = reason
        logger.warning("perception provider %s unavailable: %s", name, reason)

    if _has("rapidocr_onnxruntime"):
        found.append(RapidOCRProvider())
    else:
        skip("rapidocr", "rapidocr-onnxruntime is not installed")
    if _has("onnxruntime"):
        try:
            weights.locate("yolox_nano.onnx")
            found.append(YoloxOnnxProvider())
        except weights.WeightsUnavailable as exc:
            skip("yolox_onnx", str(exc))
    else:
        skip("yolox_onnx", "onnxruntime is not installed")
    from ai.perception import rtdetr  # local: keeps this module importable without the HF pins

    if not _has("transformers"):
        skip("rtdetr_r18", "transformers is not installed")
    elif not _has("torch"):
        # the wrapper imports torch on first load; registering it here would make the
        # registry pick it for detection and fail there instead of using yolox_nano
        skip("rtdetr_r18", "torch is not installed (requirements-cpu.txt)")
    elif not rtdetr.available():
        skip("rtdetr_r18", "pinned RT-DETR files not cached (scripts/fetch_hf_models.py --group rtdetr)")
    elif not rtdetr.adopted():
        skip("rtdetr_r18", "no measured win over yolox_nano recorded in rtdetr_verdict.json")
    else:
        # measured win over yolox_nano: serve detection first (the registry uses the
        # first provider that supports a task); yolox_nano stays registered behind it
        found.insert(0, rtdetr.RTDetrProvider())
    from ai.perception import florence  # local: keeps this module importable without the HF pins

    if not _has("transformers"):
        skip("florence2_ocr", "transformers is not installed")
    elif not _has("torch"):
        skip("florence2_ocr", "torch is not installed (requirements-cpu.txt)")
    elif not florence.available():
        skip("florence2_ocr", "pinned Florence-2 files not cached (scripts/fetch_hf_models.py --group florence)")
    elif not florence.adopted():
        skip("florence2_ocr", "no measured win over rapidocr recorded in florence_verdict.json")
    else:
        found.insert(0, florence.FlorenceOcrProvider())
    mp_reason = mediapipe_legacy_solutions_reason()
    if mp_reason is None:
        found.extend([MediaPipeHandsProvider(), MediaPipeFaceExpressionProvider()])
    else:
        skip("mediapipe_hands", mp_reason)
        skip("mediapipe_face_expression", mp_reason)
    if _has("sklearn"):
        try:
            weights.locate("davidson_labeled_data.csv")
            found.append(TfidfToxicityProvider())
        except weights.WeightsUnavailable as exc:
            skip("tfidf_toxicity_davidson", str(exc))
    else:
        skip("tfidf_toxicity_davidson", "scikit-learn is not installed")
    return found


def register_available(registry: PerceptionRegistry | None = None) -> list[str]:
    """Register every available provider unless ``PERCEPTION_PROVIDERS_ENABLED`` is false."""
    if os.getenv("PERCEPTION_PROVIDERS_ENABLED", "true").strip().lower() in {"0", "false", "no", "off"}:
        return []
    if registry is None:
        from ai.perception.contract import process_registry

        registry = process_registry()
    present = set(registry.provider_names())
    added = []
    for p in available_providers():
        if p.name not in present:
            registry.register(p)
            added.append(p.name)
    return added
