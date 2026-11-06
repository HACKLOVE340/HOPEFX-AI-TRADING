"""The broken-imports scan re-parses only files that changed.

Before this cache, `check_broken_imports` parsed every .py file under the root on
every call. The awareness watcher calls it each cycle, and roughly ten tests ran it
against the whole repository, about 22 s each. These tests pin the cache's contract:
an unchanged file is not parsed again, an edited or deleted file is handled, and
whether an import resolves is decided again on every call.
"""

from __future__ import annotations

import importlib
import os
import sys
import uuid

import pytest

from ai.departments import platform_engineering as pe

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _fresh_cache():
    pe._IMPORT_CACHE.clear()
    yield
    pe._IMPORT_CACHE.clear()


@pytest.fixture
def parse_counter(monkeypatch):
    calls: list[str] = []
    real = pe._parse_imports

    def counting(path):
        calls.append(os.fspath(path))
        return real(path)

    monkeypatch.setattr(pe, "_parse_imports", counting)
    return calls


def _write(path, text):
    path.write_text(text, encoding="utf-8")


def test_an_unchanged_file_is_not_parsed_again(tmp_path, parse_counter):
    _write(tmp_path / "a.py", "import os\n")
    _write(tmp_path / "b.py", "import json\n")

    first = pe.check_broken_imports(root=str(tmp_path))
    assert len(parse_counter) == 2

    second = pe.check_broken_imports(root=str(tmp_path))
    assert len(parse_counter) == 2, "a second scan of an unchanged tree must not re-parse"
    assert first == second


def test_an_edited_file_is_parsed_again_and_its_new_break_is_seen(tmp_path, parse_counter):
    target = tmp_path / "a.py"
    _write(target, "import os\n")
    assert pe.check_broken_imports(root=str(tmp_path))["broken"] == []

    _write(target, "import definitely_not_a_real_module_zq9\n")
    result = pe.check_broken_imports(root=str(tmp_path))

    assert len(parse_counter) == 2
    assert [b["module"] for b in result["broken"]] == ["definitely_not_a_real_module_zq9"]


def test_a_deleted_file_leaves_no_cache_entry_behind(tmp_path):
    target = tmp_path / "gone.py"
    _write(target, "import os\n")
    pe.check_broken_imports(root=str(tmp_path))
    assert os.path.abspath(target) in pe._IMPORT_CACHE

    target.unlink()
    result = pe.check_broken_imports(root=str(tmp_path))

    assert os.path.abspath(target) not in pe._IMPORT_CACHE
    assert result["files_scanned"] == 0


def test_resolution_is_decided_again_on_every_call(tmp_path, monkeypatch):
    # A module that does not exist yet is reported; once it exists, the next scan
    # must stop reporting it even though the importing file did not change.
    name = f"zz_scan_bound_{uuid.uuid4().hex[:10]}"
    _write(tmp_path / "uses_it.py", f"import {name}\n")
    monkeypatch.syspath_prepend(str(tmp_path / "pkgs"))

    before = pe.check_broken_imports(root=str(tmp_path))
    assert [b["module"] for b in before["broken"]] == [name]

    (tmp_path / "pkgs").mkdir()
    _write(tmp_path / "pkgs" / f"{name}.py", "")
    importlib.invalidate_caches()
    try:
        after = pe.check_broken_imports(root=str(tmp_path))
        assert after["broken"] == []
    finally:
        sys.modules.pop(name, None)


def test_a_file_that_fails_to_parse_is_reported_from_the_cache_too(tmp_path):
    _write(tmp_path / "bad.py", "def broken(:\n")
    first = pe.check_broken_imports(root=str(tmp_path))
    second = pe.check_broken_imports(root=str(tmp_path))
    assert len(first["unparseable"]) == 1
    assert first["unparseable"] == second["unparseable"]


def test_a_cold_scan_and_a_warm_scan_give_the_same_answer(tmp_path):
    _write(tmp_path / "ok.py", "import os\nfrom . import sibling\n")
    _write(tmp_path / "nope.py", "import zz_no_such_module_for_test\n")
    cold = pe.check_broken_imports(root=str(tmp_path))
    pe._IMPORT_CACHE.clear()
    cold_again = pe.check_broken_imports(root=str(tmp_path))
    warm = pe.check_broken_imports(root=str(tmp_path))
    assert cold == cold_again == warm
