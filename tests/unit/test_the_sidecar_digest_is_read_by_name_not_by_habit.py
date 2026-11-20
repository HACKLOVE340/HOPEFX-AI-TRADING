"""The artifact digest has one canonical field name and one reader.

Measured 2026-10-13, before this fix: the shipped ``advanced_oos_meta.json`` records
``artifact_sha256``, the trainer (``ml/train_advanced.py``) writes ``model_sha256``,
and each reader asked for exactly one of the two names:

===========================  ==========================  ==========================
reader                       asked for                   behaviour on this artifact
===========================  ==========================  ==========================
``ml/verify_model.py`` [#1]  ``model_sha256``            FAILED
``ml/verify_model.py`` [#2]  ``model_sha256``            FAILED
``validate_trade_evidence``  ``model_sha256``            (ledger had no digest tests)
``ml/inference_engine.py``   ``artifact_sha256``         passed — and *silently
                                                         skipped* the check when
                                                         neither name was present
``strategy_allocator``       ``model_sha256``            logged "Production pod not
                                                         seeded: active model
                                                         artifact mismatch" for a
                                                         digest that matched
===========================  ==========================  ==========================

The digest itself was never wrong: it was present, and it matched the artifact's
bytes, the ``current.pkl`` pointer target and the registry's ``sha256``. Two of the
four readers looked for the name the *shipped* file does not use, and Gate D could
not pass an artifact produced by the path that wrote the sidecar.

The fix is ``ml/artifact_provenance.py``: one declaration of the field set, both
names read, canonical (``model_sha256`` — what the trainer emits) written. Two known
fields that *disagree* yield no digest at all, because a contradiction between two
records of the same fact is not a fact, and this repo's rule is that an unmeasured
value is absent, never a guess.

Every test below runs the real reader against real files. The injections are the
single-name lookups: restore ``meta.get("model_sha256")`` anywhere and exactly the
``artifact_sha256`` cases go red.
"""

from __future__ import annotations

import hashlib
import json
import logging
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ml.artifact_provenance import (
    CANONICAL_DIGEST_FIELD,
    SIDECAR_DIGEST_FIELDS,
    digest_matches,
    recorded_digest_fields,
    sidecar_digest,
)
from ml.verify_model import validate_trade_evidence, verify_live_evidence

CANON = "model_sha256"
ALIAS = "artifact_sha256"
SHA_A = "a" * 64
SHA_B = "b" * 64


# ─────────────────────────────────────────────────────────────────────────────
# The declaration: which names are known, and what a contradiction means
# ─────────────────────────────────────────────────────────────────────────────


def test_both_known_fields_are_read_and_the_canonical_one_is_what_gets_written():
    assert SIDECAR_DIGEST_FIELDS == (CANON, ALIAS), (
        "the field set is a declaration, not a list of guesses: both names are read, the trainer's name first"
    )
    assert CANONICAL_DIGEST_FIELD == CANON


@pytest.mark.parametrize("field", [CANON, ALIAS])
def test_either_field_name_records_the_digest(field: str):
    assert sidecar_digest({field: SHA_A}) == (SHA_A, "")
    assert digest_matches({field: SHA_A}, SHA_A)[0] is True


def test_two_fields_that_agree_are_one_digest():
    meta = {CANON: SHA_A, ALIAS: SHA_A}
    assert sidecar_digest(meta) == (SHA_A, "")
    assert digest_matches(meta, SHA_A)[0] is True


def test_two_fields_that_disagree_are_no_digest():
    """A contradiction is not a fact; the reader must not pick a winner."""
    meta = {CANON: SHA_A, ALIAS: SHA_B}
    recorded, why = sidecar_digest(meta)
    assert recorded is None
    assert CANON in why and ALIAS in why
    assert digest_matches(meta, SHA_A)[0] is False


def test_which_fields_recorded_a_digest_is_visible_to_callers():
    """Absence and self-contradiction are different facts, and callers can tell."""
    assert recorded_digest_fields({}) == ()
    assert recorded_digest_fields({CANON: None, ALIAS: "  "}) == ()
    assert recorded_digest_fields({CANON: SHA_A}) == (CANON,)
    assert recorded_digest_fields({CANON: SHA_A, ALIAS: SHA_B}) == (CANON, ALIAS)


def test_a_recorded_digest_that_matches_nothing_is_refused():
    """Present but stale is refused, and the reason names both digests."""
    ok, why = digest_matches({ALIAS: SHA_B}, SHA_A)
    assert ok is False
    assert SHA_B[:12] in why and SHA_A[:12] in why


@pytest.mark.parametrize("meta", [{}, {"sha256": SHA_A}, {"artifact_hash": SHA_A}, {CANON: None}, {ALIAS: ""}])
def test_a_sidecar_with_no_known_field_records_no_digest(meta: dict):
    recorded, why = sidecar_digest(meta)
    assert recorded is None
    assert why


@pytest.mark.parametrize("value", [12345, ["a" * 64], {"hex": "a" * 64}, "   "])
def test_a_non_text_value_is_absent_not_stringified(value: object):
    """``str(value)`` would turn 12345 into a digest-shaped string. It must not."""
    recorded, why = sidecar_digest({CANON: value})
    assert recorded is None
    assert "text" in why or "string" in why


# ─────────────────────────────────────────────────────────────────────────────
# Reader 1: the live-evidence half of Gate D, on real files
# ─────────────────────────────────────────────────────────────────────────────


def _live_evidence_tree(tmp_path: Path, meta: dict) -> tuple[Path, Path, Path]:
    """A model, a sidecar and a pointer symlink — the real shape Gate D checks."""
    model = tmp_path / "advanced_oos.pkl"
    model.write_bytes(b"artifact bytes whose digest is recomputed, not trusted")
    meta_path = tmp_path / "advanced_oos_meta.json"
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    pointer = tmp_path / "current.pkl"
    pointer.symlink_to(model)
    return model, meta_path, pointer


@pytest.mark.parametrize("field", [CANON, ALIAS])
def test_gate_d_reads_the_digest_under_either_name(tmp_path: Path, field: str):
    digest = hashlib.sha256(b"artifact bytes whose digest is recomputed, not trusted").hexdigest()
    model, meta_path, pointer = _live_evidence_tree(tmp_path, {field: digest})

    _ok, reason = verify_live_evidence(model, meta_path, pointer)

    assert "artifact-bound digest" not in reason, (
        f"a sidecar recording the correct digest under {field!r} was refused: {reason}"
    )


def test_gate_d_refuses_a_disagreeing_pair_before_it_reads_the_ledger(tmp_path: Path):
    model, meta_path, pointer = _live_evidence_tree(tmp_path, {CANON: SHA_A, ALIAS: SHA_B})

    ok, reason = verify_live_evidence(model, meta_path, pointer)

    assert ok is False
    assert "artifact-bound digest" in reason
    assert CANON in reason and ALIAS in reason


def test_gate_d_refuses_a_wrong_digest(tmp_path: Path):
    model, meta_path, pointer = _live_evidence_tree(tmp_path, {ALIAS: SHA_B})

    ok, reason = verify_live_evidence(model, meta_path, pointer)

    assert ok is False
    assert "artifact-bound digest" in reason


# ─────────────────────────────────────────────────────────────────────────────
# Reader 2: the trade ledger, which names the digest too
# ─────────────────────────────────────────────────────────────────────────────


def _ledger(field: str, digest: str) -> dict:
    # Labelled as realised paper fills from the platform's own broker, so the gate
    # reaches its symbols check. Without the labels it refuses earlier -- for a
    # missing evidence_kind or evidence_plane -- and this test would pass or fail
    # for a reason unrelated to which digest field the ledger used.
    return {
        "symbols": [],
        field: digest,
        "evidence_kind": "realized_paper_trades",
        "evidence_plane": "paper_broker",
        "note": "schema shape only",
    }


@pytest.mark.parametrize("field", [CANON, ALIAS])
def test_the_ledger_binds_the_artifact_under_either_name(tmp_path: Path, field: str):
    path = tmp_path / "trade_evidence.json"
    path.write_text(json.dumps(_ledger(field, SHA_A)), encoding="utf-8")

    ok, reason, _metrics = validate_trade_evidence(path, SHA_A)

    # No symbols ⇒ the ledger is empty and cannot pass the gate — but it is refused
    # for *that* reason, not for an unrecognised digest field.
    assert ok is False
    assert "does not bind the active artifact" not in reason, reason
    assert "symbols" in reason


@pytest.mark.parametrize("ledger", [{}, {"sha256": SHA_A}, {"model_sha256": SHA_B, "artifact_sha256": SHA_A}])
def test_the_ledger_is_refused_when_it_cannot_bind_the_artifact(tmp_path: Path, ledger: dict):
    path = tmp_path / "trade_evidence.json"
    path.write_text(json.dumps({"symbols": [], **ledger}), encoding="utf-8")

    ok, reason, _metrics = validate_trade_evidence(path, SHA_A)

    assert ok is False
    assert "does not bind the active artifact" in reason


# ─────────────────────────────────────────────────────────────────────────────
# Reader 4: the staleness provenance path, which used to skip the check silently
# ─────────────────────────────────────────────────────────────────────────────


def _staleness_tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sidecar: dict | None) -> tuple[Path, str]:
    """A registry entry bound to a real artifact, and an optional sidecar.

    ``_model_training_time`` is the platform's staleness gate and the age reader in
    the correction register, so a digest that is not read here is a digest that is
    not read on any freshness decision.
    """
    from ml import inference_engine as ie

    saved = tmp_path / "saved_models"
    saved.mkdir()
    model = saved / "advanced_oos.pkl"
    model.write_bytes(b"the artifact whose age is being judged")
    stat = model.stat()
    digest = ie._model_sha256(str(model), stat.st_size, stat.st_mtime_ns)
    (saved / "registry.json").write_text(
        json.dumps(
            {
                "active_version": "xgb_horizon5_v3",
                "versions": {
                    "xgb_horizon5_v3": {
                        "sha256": digest,
                        "state": "active",
                        "trained_at": "2026-10-01T00:00:00+00:00",
                        "horizon": 5,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    if sidecar is not None:
        (saved / "advanced_oos_meta.json").write_text(json.dumps(sidecar), encoding="utf-8")
    monkeypatch.setattr(ie, "_SAVED", saved)
    return model, digest


@pytest.mark.parametrize("field", [CANON, ALIAS])
def test_the_staleness_gate_reads_the_digest_under_either_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, field: str
):
    from ml import inference_engine as ie

    model, digest = _staleness_tree(tmp_path, monkeypatch, None)
    (model.parent / "advanced_oos_meta.json").write_text(json.dumps({field: digest, "horizon": 5}), encoding="utf-8")

    stamp, why = ie._model_training_time(model)

    assert stamp is not None, why


def test_the_staleness_gate_refuses_a_canonical_digest_that_contradicts_the_artifact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The injected defect: reading only the alias made this sidecar invisible."""
    from ml import inference_engine as ie

    model, _digest = _staleness_tree(tmp_path, monkeypatch, {CANON: SHA_B})

    stamp, why = ie._model_training_time(model)

    assert stamp is None
    assert "does not match the artifact" in why


def test_the_staleness_gate_refuses_a_disagreeing_pair(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from ml import inference_engine as ie

    model, _digest = _staleness_tree(tmp_path, monkeypatch, {CANON: SHA_B, ALIAS: SHA_A})

    stamp, why = ie._model_training_time(model)

    assert stamp is None
    assert "contradicts itself" in why
    assert CANON in why and ALIAS in why


def test_a_sidecar_with_no_digest_is_reported_not_silently_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    """Absence is allowed — the registry entry is the binding — but it is visible."""
    from ml import inference_engine as ie

    model, _digest = _staleness_tree(tmp_path, monkeypatch, {"horizon": 5, "n_trades": 2016})

    with caplog.at_level(logging.WARNING, logger="ml.inference_engine"):
        stamp, why = ie._model_training_time(model)

    assert stamp is not None, why
    assert any("records no artifact digest" in r.getMessage() for r in caplog.records)


# ─────────────────────────────────────────────────────────────────────────────
# Reader 3: the allocator that seeds the production pod
# ─────────────────────────────────────────────────────────────────────────────


@pytest.fixture()
def seeded_registry(tmp_path: Path):
    """A `ml/saved_models` tree the allocator will actually read.

    ``_seed_production_pod`` derives its directory from ``__file__``, so the module's
    ``Path`` is pointed at a copy of the package layout under ``tmp_path``. Nothing
    about the lookup is mocked: the allocator reads these real files.
    """
    from portfolio import strategy_allocator as mod

    real = Path
    repo = tmp_path / "repo"
    saved = repo / "ml" / "saved_models"
    saved.mkdir(parents=True)

    def fake(arg=None):
        if arg is not None and str(arg).endswith("portfolio/strategy_allocator.py"):
            return real(repo) / "portfolio" / "strategy_allocator.py"
        return real(arg) if arg is not None else real()

    return mod, saved, fake


def _write_saved_tree(saved: Path, meta_of_digest) -> str:
    """Write the real shape: an artifact, a pointer symlink, a sidecar, a registry."""
    artifact = saved / "advanced_oos.pkl"
    artifact.write_bytes(b"the active model's bytes")
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    pointer = saved / "current.pkl"
    if pointer.is_symlink():
        pointer.unlink()
    pointer.symlink_to(artifact)
    (saved / "advanced_oos_meta.json").write_text(json.dumps(meta_of_digest(digest)), encoding="utf-8")
    (saved / "registry.json").write_text(
        json.dumps(
            {
                "active_version": "xgb_horizon5_v3",
                "versions": {"xgb_horizon5_v3": {"file": "advanced_oos.pkl", "sha256": digest}},
            }
        ),
        encoding="utf-8",
    )
    return digest


def _seed_and_capture(monkeypatch: pytest.MonkeyPatch, mod, fake, saved: Path, meta_of_digest, caplog):
    digest = _write_saved_tree(saved, meta_of_digest)
    monkeypatch.setattr(mod, "Path", fake)
    with caplog.at_level(logging.WARNING, logger="portfolio.strategy_allocator"):
        allocator = mod.StrategyAllocator()
    warnings = [r.getMessage() for r in caplog.records if "Production pod not seeded" in r.getMessage()]
    return allocator, digest, warnings


@pytest.mark.parametrize("field", [CANON, ALIAS])
def test_the_allocator_seeds_the_pod_when_either_name_carries_the_digest(
    monkeypatch: pytest.MonkeyPatch, seeded_registry, caplog: pytest.LogCaptureFixture, field: str
):
    mod, saved, fake = seeded_registry

    def meta_of_digest(digest: str) -> dict:
        return {"sharpe_gate": {"sharpe": 1.52, "n_trades": 2016, "se": 0.05}, field: digest}

    _allocator, digest, warnings = _seed_and_capture(monkeypatch, mod, fake, saved, meta_of_digest, caplog)

    assert digest, "the fixture must produce a real digest"
    assert warnings == [], f"a matching digest under {field!r} was refused: {warnings}"


def test_the_allocator_refuses_a_disagreeing_pair_and_says_why(
    monkeypatch: pytest.MonkeyPatch, seeded_registry, caplog: pytest.LogCaptureFixture
):
    mod, saved, fake = seeded_registry

    def meta_of_digest(_digest: str) -> dict:
        return {"sharpe_gate": {"sharpe": 1.52, "n_trades": 2016, "se": 0.05}, CANON: SHA_A, ALIAS: SHA_B}

    _allocator, _digest, warnings = _seed_and_capture(monkeypatch, mod, fake, saved, meta_of_digest, caplog)

    assert len(warnings) == 1
    assert CANON in warnings[0] and ALIAS in warnings[0]


def test_the_allocator_refuses_a_digest_that_matches_nothing(
    monkeypatch: pytest.MonkeyPatch, seeded_registry, caplog: pytest.LogCaptureFixture
):
    mod, saved, fake = seeded_registry

    def meta_of_digest(_digest: str) -> dict:
        return {"sharpe_gate": {"sharpe": 1.52, "n_trades": 2016, "se": 0.05}, ALIAS: SHA_B}

    _allocator, _digest, warnings = _seed_and_capture(monkeypatch, mod, fake, saved, meta_of_digest, caplog)

    assert len(warnings) == 1
    assert "the artifact's digest" in warnings[0]
