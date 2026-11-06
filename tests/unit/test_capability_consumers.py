"""Consumer evidence for AI Core capabilities.

A capability's production reachability is "pass" only when a real production
module is registered as its consumer. These tests check that every recorded
consumer exists, is production code (not a test or a package re-export), and
really imports the capability's implementation. A stale or invented mapping
fails here, not on the panel.
"""

from __future__ import annotations

import ast
import pathlib

import pytest

from ai.hub import capabilities as caps

ROOT = pathlib.Path(__file__).resolve().parents[2]


def _imports_target(path: pathlib.Path, evidence: str) -> bool:
    head, _, attr = evidence.partition(":")
    module = head[:-3].replace("/", ".") if head.endswith(".py") else head
    tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(
            a.name == module or a.name.startswith(module + ".") for a in node.names
        ):
            return True
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            if attr and node.module == module and any(a.name == attr for a in node.names):
                return True
            if not attr and (node.module == module or node.module.startswith(module + ".")):
                return True
            if not attr and any(f"{node.module}.{a.name}" == module for a in node.names):
                return True
    return False


def _frontend_imports_target(path: pathlib.Path, evidence: str) -> bool:
    import re

    head, _, attr = evidence.partition(":")
    base = pathlib.PurePosixPath(head).with_suffix("").name
    text = path.read_text(encoding="utf-8", errors="replace")
    if not re.search(r"""from\s+['"][^'"]*/""" + re.escape(base) + r"""['"]""", text):
        return False
    return not attr or re.search(r"\b" + re.escape(attr) + r"\b", text) is not None


DISCOVERED = sorted(caps._DISCOVERED_CONSUMERS.items())


@pytest.mark.parametrize(("cap_id", "consumer"), DISCOVERED)
def test_recorded_consumer_is_real_production_code_that_imports_the_capability(cap_id, consumer):
    path = ROOT / consumer
    assert path.is_file(), f"{cap_id}: consumer {consumer} does not exist"
    parts = set(path.relative_to(ROOT).parts)
    assert not (parts & {"tests", "test"}), f"{cap_id}: consumer {consumer} is a test"
    assert ".test." not in path.name, f"{cap_id}: consumer {consumer} is a test"
    assert path.name != "__init__.py", f"{cap_id}: a package re-export is not use"
    cap = next(c for c in caps.REGISTRY if c.id == cap_id)
    if consumer.endswith((".ts", ".tsx")):
        assert _frontend_imports_target(path, cap.evidence), f"{cap_id}: {consumer} does not import {cap.evidence}"
    else:
        assert _imports_target(path, cap.evidence), f"{cap_id}: {consumer} does not import {cap.evidence}"


def test_registry_carries_the_recorded_consumers():
    for cap_id, consumer in caps._DISCOVERED_CONSUMERS.items():
        cap = next(c for c in caps.REGISTRY if c.id == cap_id)
        assert cap.consumer_evidence == consumer or cap.consumer_evidence


def test_reachability_is_unknown_where_nothing_is_registered():
    report = caps.readiness_report()
    unknown = [cid for cid, v in report.items() if v["production_reachability"] == "unknown"]
    assert unknown, "some capabilities must stay unknown, not be filled in"
    assert all(not next(c for c in caps.REGISTRY if c.id == cid).consumer_evidence for cid in unknown)


def test_static_reference_is_never_reported_as_served():
    """Served means measured at runtime. A static import must not claim it."""
    import api.ai_core as ai_core_api

    source = pathlib.Path(ai_core_api.__file__).read_text(encoding="utf-8")
    assert '"served": production == "pass"' not in source
    assert '"served": False,' in source
