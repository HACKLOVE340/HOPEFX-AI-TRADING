"""Computer vision (domain 21): synthetic arrays only. No model, so no detections may appear."""

from __future__ import annotations

import numpy as np
import pytest

from ai.vision import (
    BoundingBox,
    CapabilityUnavailable,
    Detection,
    GatewayVisionProvider,
    ImageInput,
    LocalStatsProvider,
    VisionError,
    VisionProvider,
    check_chart_image,
    find_duplicates,
    hamming_distance,
    image_statistics,
    perceptual_hash,
)

RNG = np.random.default_rng(7)


def img(a: np.ndarray, source: str = "chart_screenshot") -> ImageInput:
    return ImageInput(a, source)


def chart(h: int = 128, w: int = 192) -> np.ndarray:
    a = np.full((h, w, 3), 245, np.uint8)
    xs = np.arange(w)
    ys = (h / 2 + 30 * np.sin(xs / 9.0)).astype(int)
    for x, y in zip(xs, ys, strict=True):
        a[max(y - 1, 0) : y + 2, x] = (20, 60, 200)
    a[::16, :] = 200
    return a


def test_input_validates_and_hashes():
    a = chart()
    assert img(a).sha256 == img(a.copy()).sha256
    assert img(a).sha256 != img(a[::-1].copy()).sha256
    with pytest.raises(VisionError):
        ImageInput(a.astype(np.float32), "x")
    with pytest.raises(VisionError):
        ImageInput(np.zeros((4, 4, 2), np.uint8), "x")
    with pytest.raises(VisionError):
        ImageInput(a, " ")


def test_box_and_confidence_validation():
    with pytest.raises(VisionError):
        BoundingBox(5, 5, 5, 9)
    with pytest.raises(VisionError):
        Detection("x", BoundingBox(0, 0, 1, 1), 1.5, "p", "h")
    with pytest.raises(VisionError):
        Detection("x", BoundingBox(0, 0, 1, 1), float("nan"), "p", "h")


def test_statistics():
    s = image_statistics(img(np.full((10, 10), 100, np.uint8)))
    assert s.std == 0 and s.unique_gray_levels == 1 and s.entropy_bits == 0


def test_chart_check_accepts_a_plausible_chart():
    assert check_chart_image(img(chart())).ok


@pytest.mark.parametrize(
    "arr,issue",
    [
        (np.full((128, 128, 3), 255, np.uint8), "blank_or_uniform"),
        (np.zeros((128, 128, 3), np.uint8), "all_black"),
        (np.full((128, 128, 3), 255, np.uint8), "all_white"),
        (chart(16, 16), "too_small"),
    ],
)
def test_chart_check_flags_bad_images(arr, issue):
    res = check_chart_image(img(arr))
    assert not res.ok and issue in res.issues


def test_chart_check_flags_truncated_capture():
    a = chart(200, 200)
    a[80:] = 128  # decoder filled the rest with grey
    assert "truncated_tail" in check_chart_image(img(a)).issues


def test_phash_stable_under_noise_and_distinct_across_images():
    base = chart()
    noisy = np.clip(base.astype(int) + RNG.integers(-3, 4, base.shape), 0, 255).astype(np.uint8)
    other = RNG.integers(0, 256, base.shape, dtype=np.uint8)
    assert hamming_distance(perceptual_hash(img(base)), perceptual_hash(img(noisy))) <= 6
    assert hamming_distance(perceptual_hash(img(base)), perceptual_hash(img(other))) > 10


def test_find_duplicates():
    base = chart()
    noisy = np.clip(base.astype(int) + RNG.integers(-2, 3, base.shape), 0, 255).astype(np.uint8)
    other = RNG.integers(0, 256, base.shape, dtype=np.uint8)
    pairs = find_duplicates([img(base), img(other), img(noisy)])
    assert [(i, j) for i, j, _ in pairs] == [(0, 2)]


def test_local_provider_never_fabricates():
    p = LocalStatsProvider()
    assert isinstance(p, VisionProvider)
    i = img(chart())
    for call in (p.detect, p.read_text):
        with pytest.raises(CapabilityUnavailable):
            call(i)
    with pytest.raises(CapabilityUnavailable):
        p.describe(i, "what is this")
    assert p.classify(i)[0].label == "usable_chart_image"
    assert p.classify(img(np.zeros((90, 90), np.uint8)))[0].label == "unusable_chart_image"
    assert p.capabilities() == {"chart_image_check"}


def test_gateway_provider_refuses_without_route():
    p = GatewayVisionProvider()
    assert p.capabilities() == frozenset()
    with pytest.raises(CapabilityUnavailable, match="no gateway client"):
        p.describe(img(chart()), "describe")


def test_gateway_provider_refuses_when_no_provider_sees_images():
    class Blind:
        supports_images = False

    class Client:
        _providers = {"text_only": Blind()}

        def available_providers(self):
            return frozenset({"text_only"})

    p = GatewayVisionProvider(Client())
    with pytest.raises(CapabilityUnavailable, match="accepts images"):
        p.describe(img(chart()), "describe")


def test_gateway_provider_never_turns_prose_into_detections():
    class Sighted:
        supports_images = True

    class Client:
        _providers = {"v": Sighted()}

        def available_providers(self):
            return frozenset({"v"})

    p = GatewayVisionProvider(Client())
    assert p.capabilities() == {"describe"}
    for call in (p.detect, p.classify, p.read_text):
        with pytest.raises(CapabilityUnavailable):
            call(img(chart()))
