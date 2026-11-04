# 0027. A prediction carries a typed, verified contract — and the signal engine refuses one that does not

- Status: accepted
- Date: 2026-11-04

## Context

The `inference-contract` finding in `docs/ai/MASTER_OUTSTANDING.md` has been open
since the audit began, in one sentence: *the contract is in
`docs/ai/CAUSAL_ENSEMBLE_CONTRACT.md`; `PredictionResult` does not carry its
fields.* Measured on 2026-11-04, the gap is worse than that sentence says.

`InferenceEngine.predict` returned a bare `dict`. Provenance — model version,
artefact digest, calibrator, feature schema, event time — lived in the adjacent
`evidence` blob, in Prometheus labels and in the lineage store, so a consumer
holding a probability had no single object that said where it came from. The one
field that looked like identity was not: `evidence["model_checksum"]` was
`sha256(model_version)`, a digest of the *string* `"advanced_oos_v1"`. It is the
same constant for every artefact that ever carried that version name, and says
nothing about the bytes that produced the number. A control that cannot fail.

Downstream, `core/signal_engine.py::_compute_ml_probability` accepted any dict
with the right shape — `fallback is False`, `evidence["model_quality_passed"] is
True`, a finite probability in range. Shape is not provenance: a number assembled
anywhere in the process could be served as a model opinion. And after ADR 0019
split measured failure from absence, `passed is True` became unsatisfiable on
this platform (the isotonic calibrator is absent), so that check admitted nothing.
The old fallback for a refusal was the strategy's own `base_confidence`, which
turned "the model declined" into "the strategy is confident" — the same trade
with a different justification.

## Options considered

- **Typed record only** (return a dataclass from `predict`). Costs: breaks every
  existing consumer and every test that indexes the dict, for no gain in what is
  *checked*.
- **Typed record beside the dict, unverified.** Costs: two sources of truth that
  can silently disagree, which is the current state of the `evidence` blob
  described above.
- **Typed record attached to the dict and verified on read** (chosen). The record
  travels with the prediction it describes, carries its own digest, and
  `from_result` re-checks the digest *and* the probability against the dict, so
  the pair cannot be split or borrowed. Dict compatibility is preserved.

## Decision

`ml/prediction_contract.py` defines a frozen, validated `PredictionContract`:
`decision_id`, `symbol`, `event_time` (UTC), `model_version`, `artifact_digest`
(SHA-256 of the artefact bytes, empty when none was loaded), `provider_chain`,
`calibrator`, `feature_schema_digest`, `probability`, `confidence`, `direction`,
`refused`, `refusal_reason`, `quality_blocking`, `quality_unmeasured`.

Construction refuses three states that used to be representable: a refusal with
no reason, a refusal carrying a probability, and a naive `event_time`.

`InferenceEngine` attaches the record and its digest to every prediction, served
or refused (`predict_with_contract` returns the pair; `last_contract` holds the
most recent). `evidence["model_checksum"]` now carries the artefact digest rather
than a hash of the version string.

`core/signal_engine.py::_compute_ml_probability` reads the record with
`PredictionContract.from_result` and serves the probability only when
`contract.servable` — no refusal, no measured quality failure, a real model
version, a measured probability. A dict without a record, a record with a
mismatched digest, and a record whose probability disagrees with the dict are all
refusals. Strategy confidence is never substituted.

`quality_blocking` replaces the `model_quality_passed is True` test, because the
correct question is whether a *measured* signal failed, not whether all three
were measured. That keeps ADR 0019's separation intact end to end.

Both halves of the owner's answer are implemented: the typed record on the
engine, and the signal engine refusing a probability that did not come through it.

## Consequences

Easy: a probability reaching the trading path is answerable — which artefact,
which schema, which stages, which refusal. The `sha256(version)` constant is gone
and cannot come back without failing a test. The unsatisfiable `passed is True`
gate is replaced by one that admits a measured prediction and still refuses a
measured failure.

Hard: any future code path that wants to trade on a probability must go through
`InferenceEngine.predict`. That is the intent, but it is now a hard dependency
rather than a convention, and a stub that returns a bare dict in a test must
build a real contract to be served.

## Evidence

- `tests/unit/test_prediction_contract_is_the_provenance.py` — 11 cases: the
  artefact digest is not `sha256(model_version)`, round-trip stability, the three
  construction refusals, `servable` on six shapes, `from_result` rejecting a bare
  dict, a borrowed record and a mismatched digest.
- `tests/unit/test_signal_engine_refuses_an_uncontracted_probability.py` — 10
  cases, including an end-to-end `predict_with_contract` assertion that the
  engine's own output passes the engine's own check.
- `tests/unit/test_core_signal_engine.py::test_compute_ml_probability_uses_quality_gated_gateway`
  now stubs a real contract, so the stub exercises the production path.
- Row `prediction_carries_a_verified_contract` in `docs/GATE_EVIDENCE.toml`, with
  its mutation in `scripts/gate_mutation_probe.py`.
