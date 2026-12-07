"""Technology-discovery review queue: nothing installs, everything is reviewed."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from ai.discovery import Classification, DiscoveryError, DiscoveryQueue, Kind, Maturity, compute_overlaps

TITLES = [
    ("domain-28", "RAG and Information Retrieval"),
    ("domain-55", "MLOps, LLMOps, DataOps and AIOps"),
    ("domain-57", "AI Security and Adversarial ML"),
]


def _q() -> DiscoveryQueue:
    return DiscoveryQueue(titles=TITLES)


def _submit(q, **kw):
    args = dict(
        name="FastRetriever", source_url="https://example.org/fr", kind=Kind.LIBRARY, licence="Apache-2.0",
        maturity=Maturity.STABLE, submitted_by="scout", description="Information retrieval and RAG toolkit",
    )  # fmt: skip
    return q.submit(**{**args, **kw})


def test_overlap_matches_register_titles():
    c = _submit(_q())
    assert c.overlaps[0].domain_id == "domain-28" and c.overlaps[0].score == 1.0
    assert compute_overlaps("quantum origami", TITLES) == ()


def test_new_entries_are_pending_and_never_installed():
    q = _q()
    c = _submit(q)
    assert c.pending and c.classification is None and c.installed is False
    assert q.pending() == [c]


def test_suggestion_is_a_hint_only():
    q = _q()
    assert _submit(q, name="Novel", description="origami folding").suggested == Classification.NEW
    assert _submit(q, name="Raw", maturity=Maturity.EXPERIMENTAL).suggested == Classification.EXPERIMENTAL
    c = _submit(q, name="NoLicence", licence="")
    assert c.suggested == Classification.UNSUITABLE and c.licence_unknown and c.classification is None


def test_review_needs_distinct_reviewer_and_rationale_and_is_final():
    q = _q()
    c = _submit(q)
    with pytest.raises(DiscoveryError):
        q.review(c.id, reviewer="scout", classification=Classification.IMPROVEMENT, rationale="mine")
    with pytest.raises(DiscoveryError):
        q.review(c.id, reviewer="rev", classification=Classification.IMPROVEMENT, rationale=" ")
    q.review(c.id, reviewer="rev", classification=Classification.ALTERNATIVE, rationale="overlaps rag")
    assert c.classification == Classification.ALTERNATIVE and not q.pending()
    with pytest.raises(DiscoveryError):
        q.review(c.id, reviewer="rev2", classification=Classification.NEW, rationale="changed my mind")


def test_input_validation_and_dedup():
    q = _q()
    with pytest.raises(DiscoveryError):
        _submit(q, source_url="file:///etc/passwd")
    with pytest.raises(DiscoveryError):
        _submit(q, name=" ")
    assert _submit(q) is _submit(q) and len(q.all()) == 1


def test_reads_the_real_register_titles():
    q = DiscoveryQueue()
    c = _submit(q, name="Adversarial ML toolkit", description="AI Security and Adversarial ML attacks")
    assert any(o.domain_id == "domain-57" for o in c.overlaps)


def test_discovery_module_cannot_install_or_fetch():
    """Static: no network, process or package-manager imports in the discovery package."""
    banned = {
        "subprocess",
        "socket",
        "urllib.request",
        "http",
        "requests",
        "httpx",
        "aiohttp",
        "pip",
        "importlib",
        "os",
    }
    for path in Path(__file__).resolve().parents[2].joinpath("ai", "discovery").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            mods = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                mods = [node.module]
            for m in mods:
                assert m not in banned and m.split(".")[0] not in {
                    "subprocess",
                    "socket",
                    "requests",
                    "httpx",
                    "aiohttp",
                }, (path, m)
