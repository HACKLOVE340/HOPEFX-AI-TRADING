"""The Hostinger compose variant is hand-maintained; its alerting variables must not drift (A21 item 5).

Before 2026-10-22 the header claimed the file was generated, and no generator existed. One
drift was measured: ALERTMANAGER_PAGERDUTY_KEY reached the root file's alertmanager but not
this one. This test pins the alerting environment of both files to each other.
"""

from __future__ import annotations

from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

REPO = Path(__file__).resolve().parents[2]
HOSTINGER = REPO / "deployments" / "docker-compose.hostinger.yml"
ROOT = REPO / "docker-compose.yml"


def _alertmanager_env(path: Path) -> dict:
    services = yaml.safe_load(path.read_text(encoding="utf-8"))["services"]
    return dict(services["alertmanager"].get("environment", {}) or {})


def test_the_hostinger_file_admits_it_is_hand_maintained():
    header = HOSTINGER.read_text(encoding="utf-8").split("services:")[0]
    assert "HAND-MAINTAINED" in header
    assert "GENERATED from" not in header


def test_alertmanager_alerting_variables_match_the_root_file():
    root = {k for k in _alertmanager_env(ROOT) if k.startswith("ALERTMANAGER_")}
    hostinger = {k for k in _alertmanager_env(HOSTINGER) if k.startswith("ALERTMANAGER_")}
    assert root == hostinger, f"only in root: {sorted(root - hostinger)}; only in hostinger: {sorted(hostinger - root)}"


@pytest.mark.parametrize("path", [ROOT, HOSTINGER], ids=["root", "hostinger"])
def test_the_pagerduty_key_reaches_the_alertmanager(path):
    assert "ALERTMANAGER_PAGERDUTY_KEY" in _alertmanager_env(path)
