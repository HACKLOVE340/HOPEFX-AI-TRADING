"""Enforce the audio retention setting (ai/privacy/audio_retention.py). Run by the admin job."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai.privacy import audio_retention


def main() -> int:
    s = audio_retention.read_setting()
    n = audio_retention.purge()
    print(f"audio retention: policy={s['policy']} removed={n} dir={audio_retention.audio_dir()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
