"""Bounded animation inputs: no executable content or invented provenance."""
from __future__ import annotations

import importlib
import importlib.util
import unittest


def example():
    return {"template": "line", "title": "Illustrative gold scenario", "values": [10, 12, 11], "unit": "USD", "duration_s": 5}


class AnimationSceneTests(unittest.TestCase):
    def api(self):
        self.assertIsNotNone(importlib.util.find_spec("ai.media.scene"), "bounded scene contract is not implemented")
        return importlib.import_module("ai.media.scene")

    def test_valid_scene_is_immutable_and_explicitly_illustrative(self):
        api = self.api()
        value = example()
        scene = api.SceneRequest.parse(value)
        value["values"][0] = 999
        self.assertEqual(scene.values, (10.0, 12.0, 11.0))
        self.assertEqual(scene.as_dict()["data_origin"], "illustrative")
        self.assertEqual(len(scene.digest()), 64)
        with self.assertRaises(AttributeError):
            scene.title = "changed"

    def test_rejects_unknown_and_executable_fields(self):
        api = self.api()
        for key in ("code", "argv", "url", "source_path", "operator", "data_origin", "narration"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                api.SceneRequest.parse({**example(), key: "untrusted"})

    def test_rejects_nonfinite_boolean_and_oversized_values(self):
        api = self.api()
        for values in ([10**400, 1], [True, 2], [float("nan"), 1], [float("inf"), 1], [1e100, 1], [1], [1] * 121, "12", ["1", "2"]):
            with self.subTest(values=str(values)[:30]), self.assertRaises(ValueError):
                api.SceneRequest.parse({**example(), "values": values})

    def test_rejects_unsupported_template_duration_and_text(self):
        api = self.api()
        for change in ({"template": "python"}, {"duration_s": True}, {"duration_s": 60}, {"duration_s": "5"}, {"title": ""}, {"title": "x" * 161}, {"title": "hidden\x00text"}, {"unit": "x" * 25}, {"values": [1, 2, 3], "template": "risk"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                api.SceneRequest.parse({**example(), **change})

    def test_risk_requires_exactly_two_values(self):
        api = self.api()
        scene = api.SceneRequest.parse({**example(), "template": "risk", "values": [2, 5]})
        self.assertEqual(scene.template, "risk")

    def test_digest_binds_all_scene_fields(self):
        api = self.api()
        scene = api.SceneRequest.parse(example())
        self.assertEqual(scene.digest(), api.SceneRequest.parse(dict(reversed(list(example().items())))).digest())
        self.assertNotEqual(scene.digest(), api.SceneRequest.parse({**example(), "unit": "percent"}).digest())

    def test_direct_construction_cannot_bypass_validation(self):
        api = self.api()
        with self.assertRaises(ValueError):
            api.SceneRequest(template="line", title="example", values=(float("nan"), 1), unit="USD", duration_s=5)


if __name__ == "__main__":
    unittest.main()
