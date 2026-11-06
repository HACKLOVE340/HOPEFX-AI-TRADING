# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The per-module coverage gate measures a root-level module by its own name.

`--cov=.` for `connect_to_life.py` measured the whole repository: about 65 s
for tests that run in 12 s, so the gate timed out. The module's own stem is a
single-segment name and measures only that file. A directory of the same name
would be resolved as a package instead, so the gate keeps `.` in that case.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "pre_commit_coverage.py"


@pytest.fixture(scope="module")
def hook():
    spec = importlib.util.spec_from_file_location("pre_commit_coverage_under_test", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_a_root_module_is_measured_by_its_own_name(hook):
    assert hook._coverage_target(Path("connect_to_life.py")) == "connect_to_life"


def test_a_root_module_whose_stem_is_a_directory_keeps_the_tree_target(hook, tmp_path, monkeypatch):
    (tmp_path / "shadow").mkdir()
    (tmp_path / "shadow.py").write_text("", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert hook._coverage_target(Path("shadow.py")) == "."


def test_a_package_module_still_uses_its_directory(hook):
    assert hook._coverage_target(Path("risk/manager.py")) == "risk"
    assert hook._coverage_target(Path("data_layer/feeds/macro/store.py")) == "data_layer/feeds/macro"
