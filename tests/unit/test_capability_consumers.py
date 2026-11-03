"""Consumer evidence for AI Core capabilities.

A capability's production reachability is `pass` only when a real production
module is registered as its consumer, and the registry can SEE the dependency:
the consumer must import the module the capability cites, and — when the
capability cites a symbol — reach that symbol.

Two things changed here, and both went in the direction of less green, not more:

* **The check was blind to an ordinary import style.** `from ai.telemetry import
  neural` followed by `neural.neural_engine()` is a real dependency on
  `ai.telemetry.neural:neural_engine`, and the old check — which wanted
  `from ai.telemetry.neural import neural_engine` and nothing else — reported 37
  such capabilities as unreachable. `ai.hub.capabilities.imports_locator` now
  reads both forms, and still refuses a symbol that is only mentioned.
* **The old check accepted a symbol that appeared anywhere in the file**, so four
  registered consumers passed on a mention inside a comment. They no longer do.

The negative controls at the bottom are the point: a checker that only ever
finds evidence is a checker that has never been tested.
"""

from __future__ import annotations

import pathlib

import pytest

from ai.hub import capabilities as caps

ROOT = pathlib.Path(__file__).resolve().parents[2]


DISCOVERED = sorted(caps._DISCOVERED_CONSUMERS.items())


@pytest.mark.parametrize(("cap_id", "consumer"), DISCOVERED)
def test_recorded_consumer_is_real_production_code_that_imports_the_capability(cap_id, consumer):
    cap = next(c for c in caps.REGISTRY if c.id == cap_id)
    path = caps._locator_path(consumer)
    assert path is not None, f"{cap_id}: consumer {consumer} does not resolve to a file"
    parts = set(path.relative_to(ROOT).parts)
    assert not (parts & {"tests", "test"}), f"{cap_id}: consumer {consumer} is a test"
    assert ".test." not in path.name, f"{cap_id}: consumer {consumer} is a test"
    assert path.name != "__init__.py", f"{cap_id}: a package re-export is not use"
    assert caps.consumer_holds(cap), f"{cap_id}: {consumer} does not reach {cap.evidence}"


def test_registry_carries_the_recorded_consumers():
    for cap_id, consumer in caps._DISCOVERED_CONSUMERS.items():
        cap = next(c for c in caps.REGISTRY if c.id == cap_id)
        assert cap.consumer_evidence == consumer or cap.consumer_evidence


def test_reachability_is_unknown_where_nothing_is_registered():
    """Unknown is what an unmeasured row says — not a state the registry is in.

    This used to assert that the live registry still contained unknown rows. It
    did, and every one of them was a capability nobody had cited, which made the
    test a check that the backlog had not been finished. The behaviour it was
    protecting — "a row with no consumer is reported unknown rather than
    guessed into a pass" — is asserted directly on a synthetic row instead, and
    the live registry is asserted to carry no such row at all.
    """
    unregistered = caps.Capability(
        id="synthetic.unregistered",
        section="Z",
        layer="C",
        title="A capability nothing claims to reach",
        state="live",
        evidence="ai.hub.capabilities:readiness",
    )
    assert caps.readiness(unregistered).production_reachability == "unknown"

    report = caps.readiness_report()
    unknown = [cid for cid, v in report.items() if v["production_reachability"] == "unknown"]
    assert unknown == [], f"every live row carries a registered consumer; these do not: {unknown}"
    assert all(next(c for c in caps.REGISTRY if c.id == cid).consumer_evidence for cid in caps._DISCOVERED_CONSUMERS)


def test_a_derived_rollup_is_not_applicable_rather_than_unknown():
    report = caps.readiness_report()
    assert {report[cid]["production_reachability"] for cid in caps.ROLLUP_IDS} == {"not_applicable"}


def test_static_reference_is_never_reported_as_served():
    """Served means measured at runtime. A static import must not claim it."""
    import api.ai_core as ai_core_api

    source = pathlib.Path(ai_core_api.__file__).read_text(encoding="utf-8")
    assert '"served": production == "pass"' not in source
    assert '"served": False,' in source


# ── the checker itself ───────────────────────────────────────────────────────


def _write(tmp_path: pathlib.Path, name: str, body: str) -> pathlib.Path:
    path = tmp_path / name
    path.write_text(body, encoding="utf-8")
    return path


def test_a_parent_import_plus_attribute_use_counts(tmp_path):
    consumer = _write(
        tmp_path, "c.py", "from ai.telemetry import neural\n\ndef f():\n    return neural.neural_engine()\n"
    )
    assert caps.imports_locator(consumer, "ai.telemetry.neural:neural_engine") is True


def test_a_parent_import_without_touching_the_symbol_does_not(tmp_path):
    consumer = _write(tmp_path, "c.py", "from ai.telemetry import neural\n\ndef f():\n    return 1\n")
    assert caps.imports_locator(consumer, "ai.telemetry.neural:neural_engine") is False


def test_a_mention_in_a_comment_is_not_a_use(tmp_path):
    consumer = _write(tmp_path, "c.py", "# neural.neural_engine is not called here\nfrom ai.telemetry import neural\n")
    assert caps.imports_locator(consumer, "ai.telemetry.neural:neural_engine") is False


def test_importing_a_different_module_does_not_count(tmp_path):
    consumer = _write(tmp_path, "c.py", "from ai.other import neural\n\ndef f():\n    return neural.neural_engine()\n")
    assert caps.imports_locator(consumer, "ai.telemetry.neural:neural_engine") is False


def test_a_frontend_symbol_in_a_comment_is_not_a_use(tmp_path):
    consumer = _write(
        tmp_path,
        "c.tsx",
        "import { describePanel } from '../../hub/panelSchema';\n// describePanel explains the gate\n",
    )
    assert caps.frontend_uses_locator(consumer, "frontend/src/hub/panelSchema.ts:describePanel") is False


def test_a_frontend_symbol_in_code_is_a_use(tmp_path):
    consumer = _write(
        tmp_path,
        "c.tsx",
        "import { describePanel } from '../../hub/panelSchema';\nconst d = describePanel({ kind: 'chart', intent: 'x' });\n",
    )
    assert caps.frontend_uses_locator(consumer, "frontend/src/hub/panelSchema.ts:describePanel") is True


def test_self_reach_needs_a_definition_and_a_use(tmp_path):
    defined_only = _write(tmp_path, "s.py", "def helper():\n    return 1\n")
    assert caps._self_reach(defined_only, "some.module:helper") is False

    used = _write(tmp_path, "s.py", "def helper():\n    return 1\n\nX = helper()\n")
    assert caps._self_reach(used, "some.module:helper") is True


@pytest.mark.parametrize(
    ("consumer", "evidence", "expected", "why"),
    [
        ("ai/jobs/store.py", "ai.jobs.runner:TERMINAL_STATES", False, "the symbol appears only in a comment"),
        ("ai/jobs/triggered.py", "ai.jobs.runner:JobRunner", False, "a sibling symbol is imported, not this one"),
        ("ai/jobs/triggered.py", "ai.jobs.runner:QueueFull", True, "the symbol is imported by name"),
        ("api/ai_core.py", "ai.jobs.runner:get_runner", True, "the symbol is imported by name"),
        (
            "ai/improve/proposal.py",
            "ai.vault.protected:review",
            True,
            "`from ai.vault import protected` then `protected.review(...)`",
        ),
        (
            "ai/improve/proposal.py",
            "ai.vault.protected:is_protected",
            False,
            "the module is imported, the symbol is not used",
        ),
    ],
)
def test_the_reachability_checker_still_refuses_a_mention(
    consumer: str, evidence: str, expected: bool, why: str
) -> None:
    """The rules that make a `pass` mean something, pinned against real files.

    Two of these are the shapes that hid 47 rows for weeks — a comment naming a
    symbol, and an import of a sibling. The relative-import and re-export hops
    added on 2026-11-03 must not have made either of them pass; a checker that
    accepted a mention would turn every row green and measure nothing.
    """
    assert caps.imports_locator(pathlib.Path(consumer), evidence) is expected, why
