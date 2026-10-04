from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REQUIREMENT_MANIFESTS = (
    "requirements.txt",
    "requirements-ci.txt",
    "requirements.lock",
)


@pytest.mark.parametrize("manifest", REQUIREMENT_MANIFESTS)
def test_pyjwt_is_pinned_to_the_audited_security_release(manifest: str) -> None:
    lines = (ROOT / manifest).read_text(encoding="utf-8").splitlines()
    pins = [
        line.split("#", 1)[0].strip()
        for line in lines
        if line.split("#", 1)[0].strip().lower().startswith("pyjwt")
    ]

    assert [pin.lower() for pin in pins] == ["pyjwt==2.15.1"]
