"""Real child-process tests; fixtures are not genuine rendered-video proof."""

from __future__ import annotations

import asyncio
import importlib
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

from ai.media.scene import SceneRequest

SCENE = {"template": "line", "title": "Example", "values": [1, 2], "unit": "USD"}
FAKE_MP4 = b"\x00\x00\x00\x18ftypisom" + bytes(32)


class AnimationSupervisorTests(unittest.IsolatedAsyncioTestCase):
    def api(self):
        self.assertIsNotNone(importlib.util.find_spec("ai.media.supervisor"), "render supervision is not implemented")
        return importlib.import_module("ai.media.supervisor")

    async def run_worker(self, code, **kwargs):
        api = self.api()
        with tempfile.TemporaryDirectory() as temp:
            script = Path(temp) / "worker.py"
            script.write_text(code)
            return await api.render_scene(
                SceneRequest.parse(SCENE), python=Path(sys.executable), worker=script, **kwargs
            )

    async def test_returns_bounded_bytes_and_scene_digest(self):
        artifact = await self.run_worker(
            "from pathlib import Path\nPath('scene.mp4').write_bytes(" + repr(FAKE_MP4) + ")"
        )
        self.assertEqual(artifact.video, FAKE_MP4)
        self.assertEqual(artifact.scene_sha256, SceneRequest.parse(SCENE).digest())
        self.assertFalse(artifact.performance_evidence)

    async def test_refuses_missing_output_and_failed_child(self):
        api = self.api()
        for code, reason in (("pass", "artifact_missing"), ("raise SystemExit(7)", "renderer_failed")):
            with self.subTest(reason=reason), self.assertRaises(api.RenderFailure) as caught:
                await self.run_worker(code)
            self.assertEqual(caught.exception.reason, reason)

    async def test_timeout_terminates_child_before_late_write(self):
        api = self.api()
        with tempfile.TemporaryDirectory() as temp:
            late = Path(temp) / "late"
            with self.assertRaises(api.RenderFailure) as caught:
                await self.run_worker(
                    "import time\nfrom pathlib import Path\ntime.sleep(0.5)\nPath(" + repr(str(late)) + ").touch()",
                    timeout_s=0.1,
                )
            self.assertEqual(caught.exception.reason, "timed_out")
            await asyncio.sleep(0.6)
            self.assertFalse(late.exists())

    async def test_cancellation_terminates_child(self):
        self.api()  # asserts the module exists before the child is spawned
        task = asyncio.create_task(self.run_worker("import time\ntime.sleep(60)"))
        await asyncio.sleep(0.1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await asyncio.wait_for(task, 2)

    async def test_refuses_symlink_or_non_mp4_artifact(self):
        api = self.api()
        for code, reason in (
            ("from pathlib import Path\nPath('scene.mp4').symlink_to('/etc/passwd')", "artifact_invalid"),
            ("from pathlib import Path\nPath('scene.mp4').write_bytes(b'not a video')", "artifact_invalid"),
        ):
            with self.subTest(reason=reason), self.assertRaises(api.RenderFailure) as caught:
                await self.run_worker(code)
            self.assertEqual(caught.exception.reason, reason)

    async def test_secret_environment_is_not_inherited(self):
        os.environ["HOPEFX_TEST_SECRET"] = (
            "must-not-reach-child"  # pragma: allowlist secret — the value the child must never see; this is the assertion
        )
        try:
            artifact = await self.run_worker(
                "import os\nfrom pathlib import Path\nassert 'HOPEFX_TEST_SECRET' not in os.environ\nPath('scene.mp4').write_bytes("
                + repr(FAKE_MP4)
                + ")"
            )
            self.assertEqual(artifact.video, FAKE_MP4)
        finally:
            os.environ.pop("HOPEFX_TEST_SECRET", None)

    async def test_refuses_oversized_artifact(self):
        api = self.api()
        with self.assertRaises(api.RenderFailure) as caught:
            await self.run_worker(
                "from pathlib import Path\np=Path('scene.mp4')\np.write_bytes(b'0')\np.open('r+b').truncate(33*1024*1024)"
            )
        self.assertEqual(caught.exception.reason, "artifact_too_large")

    async def test_worker_output_cannot_exhaust_captured_memory(self):
        # Output goes to DEVNULL; it is not captured into application memory.
        artifact = await self.run_worker(
            "import sys\nfrom pathlib import Path\nsys.stdout.write('x'*1000000)\nsys.stderr.write('x'*1000000)\nPath('scene.mp4').write_bytes("
            + repr(FAKE_MP4)
            + ")"
        )
        self.assertEqual(artifact.video, FAKE_MP4)


if __name__ == "__main__":
    unittest.main()
