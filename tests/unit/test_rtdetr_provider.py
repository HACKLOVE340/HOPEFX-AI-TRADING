"""RT-DETR r18 detection provider beside yolox_nano (HF plan item 7), registered only when present."""

from __future__ import annotations


import numpy as np

from ai.hf_models import pins
from ai.perception import rtdetr


def test_pins_apache_and_revision_pinned():
    for k in pins.GROUPS["rtdetr"]:
        p = pins.PINS[k]
        assert p.licence.startswith("Apache-2.0") and len(p.revision) == 40 and len(p.sha256) == 64


def test_coco_subset_uses_only_commercially_licensed_images():
    man = rtdetr.COCO_IMAGES
    assert len(man) == 60 and {m[2] for m in man} <= {4, 5, 7, 8}
    assert all(f"coco.{m[1]}" in pins.PINS and len(m[3]) == 64 for m in man)


def test_ap50_perfect_and_empty():
    gt = {1: [("cat", (0, 0, 10, 10))]}
    assert rtdetr.ap50(gt, {1: [("cat", 0.9, (0, 0, 10, 10))]}) == 1.0
    assert rtdetr.ap50(gt, {1: []}) == 0.0


def test_ap50_wrong_class_does_not_match():
    gt = {1: [("cat", (0, 0, 10, 10))]}
    assert rtdetr.ap50(gt, {1: [("dog", 0.9, (0, 0, 10, 10))]}) == 0.0


def test_ap50_ranks_by_score():
    gt = {1: [("cat", (0, 0, 10, 10))]}
    high_fp = {1: [("cat", 0.9, (50, 50, 60, 60)), ("cat", 0.5, (0, 0, 10, 10))]}
    assert 0.0 < rtdetr.ap50(gt, high_fp) < 1.0


def test_not_available_without_weights(tmp_path, monkeypatch):
    monkeypatch.setenv("HOPEFX_MODEL_CACHE", str(tmp_path))
    assert rtdetr.available() is False


def test_provider_maps_outputs_to_labels():
    class _M:
        def detect(self, rgb, threshold):
            return [("person", 0.9, (1.0, 2.0, 30.0, 40.0)), ("dog", 0.2, (0.0, 0.0, 5.0, 5.0))]

    p = rtdetr.RTDetrProvider(model=_M(), score_threshold=0.5)
    labels = p.detect_array(np.zeros((50, 50, 3), np.uint8))
    assert [(lab.label, lab.box) for lab in labels] == [("person", (1.0, 2.0, 30.0, 40.0))]


def test_registered_only_when_present_and_adopted(monkeypatch):
    from ai.perception import providers

    # RT-DETR also needs transformers and torch (providers.available_providers checks
    # them first); report them present so this test measures the files/verdict branch
    # on a runner without either, and leave every other package probe unchanged.
    real_has = providers._has
    monkeypatch.setattr(providers, "_has", lambda m: m in {"transformers", "torch"} or real_has(m))
    monkeypatch.setattr(rtdetr, "available", lambda: True)
    monkeypatch.setattr(rtdetr, "adopted", lambda: True)
    assert "rtdetr_r18" in [p.name for p in providers.available_providers()]
    monkeypatch.setattr(rtdetr, "adopted", lambda: False)
    assert "rtdetr_r18" not in [p.name for p in providers.available_providers()]
    assert "measured win" in providers.SKIPPED["rtdetr_r18"]
    monkeypatch.setattr(rtdetr, "available", lambda: False)
    providers.available_providers()
    assert "not cached" in providers.SKIPPED["rtdetr_r18"]


def test_run_converts_grey_frames_and_supports_detection_only():
    from ai.perception.contract import PerceptionRequest, PerceptionTask
    from ai.vision.contract import ImageInput

    seen = {}

    class _M:
        def detect(self, rgb, threshold):
            seen["shape"] = rgb.shape
            return []

    p = rtdetr.RTDetrProvider(model=_M())
    assert p.supports(PerceptionTask.OBJECT_DETECTION) and not p.supports(PerceptionTask.OCR)
    req = PerceptionRequest(PerceptionTask.OBJECT_DETECTION, frames=(ImageInput(np.zeros((8, 9), np.uint8), "t"),))
    assert p.run(req) == [] and seen["shape"] == (8, 9, 3)


def test_adopted_reads_the_verdict(tmp_path, monkeypatch):
    p = tmp_path / "v.json"
    monkeypatch.setattr(rtdetr, "VERDICT_PATH", p)
    assert rtdetr.adopted() is False
    p.write_text('{"adopt": true}')
    assert rtdetr.adopted() is True


def test_transformers_wrapper_loads_locally_and_post_processes(monkeypatch, tmp_path):
    import sys
    import types

    seen = {}

    class _T:
        def __init__(self, v):
            self.v = v

        def __iter__(self):
            return iter(self.v)

    class _Proc:
        @staticmethod
        def from_pretrained(d, **k):
            seen["proc"] = k
            return _Proc()

        def __call__(self, images, return_tensors):
            return {"pixel_values": 0}

        def post_process_object_detection(self, out, target_sizes, threshold):
            seen["sizes"] = target_sizes
            return [{"scores": _T([0.9]), "labels": _T([0]), "boxes": _T([[1.0, 2.0, 3.0, 4.0]])}]

    class _Model:
        config = types.SimpleNamespace(id2label={0: "person"})

        @staticmethod
        def from_pretrained(d, **k):
            seen["model"] = k
            return _Model()

        def eval(self):
            return self

        def __call__(self, **k):
            return "out"

    class _Ctx:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    torch = types.ModuleType("torch")
    torch.inference_mode = lambda: _Ctx()
    tf = types.ModuleType("transformers")
    tf.RTDetrForObjectDetection, tf.RTDetrImageProcessor = _Model, _Proc
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "transformers", tf)
    monkeypatch.setattr(rtdetr, "locate", lambda k: tmp_path / "model.safetensors")
    m = rtdetr.TransformersRTDetr()
    assert m.detect(np.zeros((20, 30, 3), np.uint8), 0.5) == [("person", 0.9, (1.0, 2.0, 3.0, 4.0))]
    assert seen["sizes"] == [(20, 30)] and seen["model"]["trust_remote_code"] is False
    assert seen["proc"]["local_files_only"] is True
    assert rtdetr.RTDetrProvider()._load is not None


def test_available_true_when_pins_verify(monkeypatch):
    monkeypatch.setattr(rtdetr, "locate", lambda k: k)
    assert rtdetr.available() is True


def test_ap50_with_no_ground_truth_is_zero():
    assert rtdetr.ap50({}, {1: [("cat", 0.9, (0, 0, 1, 1))]}) == 0.0


def test_an_adopted_rtdetr_serves_detection_before_yolox(monkeypatch):
    from ai.perception import providers

    monkeypatch.setattr(providers, "_has", lambda m: True)
    monkeypatch.setattr(providers.weights, "locate", lambda k: k)
    monkeypatch.setattr(rtdetr, "available", lambda: True)
    monkeypatch.setattr(rtdetr, "adopted", lambda: True)
    names = [p.name for p in providers.available_providers()]
    assert "yolox_onnx" in names and names.index("rtdetr_r18") < names.index("yolox_onnx")


def test_boxes_past_the_frame_are_clipped_and_pass_the_registry_contract():
    from ai.perception.contract import PerceptionRegistry, PerceptionRequest, PerceptionTask
    from ai.vision.contract import ImageInput

    class _M:
        def detect(self, rgb, threshold):
            return [("person", 0.9, (-3.0, 2.0, 70.0, 40.0)), ("cat", 0.9, (60.0, 60.0, 80.0, 80.0))]

    reg = PerceptionRegistry()
    reg.register(rtdetr.RTDetrProvider(model=_M()))
    req = PerceptionRequest(PerceptionTask.OBJECT_DETECTION, frames=(ImageInput(np.zeros((50, 50, 3), np.uint8), "t"),))
    res = reg.run(req)
    assert [(lab.label, lab.box) for lab in res.labels] == [("person", (0.0, 2.0, 50.0, 40.0))]


def test_class_names_are_normalised_to_coco_for_both_models():
    n = rtdetr.coco_name
    assert n("dining_table") == n("diningtable") == "dining table"
    assert n("aeroplane") == "airplane" and n("tvmonitor") == "tv" and n("sofa") == "couch"
    assert n("motorbike") == "motorcycle" and n("pottedplant") == "potted plant" and n("person") == "person"
