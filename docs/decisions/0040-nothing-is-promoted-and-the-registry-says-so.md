# 0040. Nothing is promoted, and the registry says so

- Status: accepted
- Date: 2026-11-05

## Context

The registry's `active_version` named `xgb_horizon5_v3`, whose state is
`quarantined`: its recorded OOS accuracy 0.5734 comes from a window containing
synthetic flat bars, its clean-data accuracy 0.534 sits below that window's
0.5578 baseline, and no AUC confidence bound exists. `ModelRegistry.active_version()`
therefore returns `None` — correctly, because a serving pointer is not a name
lookup — and eight consumers that ask it refuse to serve.

The platform had no model at all, in any mode, and the only trace of that was an
ERROR log line repeated once per call. `/health` reported the `ml_model`
component as "degraded" with the reason "the active predictor has not loaded and
verified a model", which reads as a loading fault. The AI Core council showed
"the model layer is offline", which is about vendor reachability and answers a
different question.

No promotion is available to fix it. The base-rate gate requires strictly
beating the same-window always-majority baseline *and* an AUC lower bound above
0.5; 62 configurations have been scored and 0 pass. The fresh eight-symbol panel
scores 0.5081 and 0.4994 against a 0.5214 baseline, with AUC lower bounds 0.4932
and 0.4963. The retrain the owner commissioned is registered as
`xgb_horizon5_v4_candidate` and refused on the age of its training data.

The owner's decision, given those numbers: keep the gate and make the absence
explicit.

## Options considered

- **Leave the pointer as it is and let each consumer refuse.** Costs: the state
  exists only in a log line and a `None`; nothing an operator reads says "no
  model is promoted", and the health probe blames a loading fault for a
  governance answer. This was the state before, and it survived long enough for
  the owner to read the panel and ask why the platform had no model.
- **Promote the quarantined model to `active`.** Costs: the registry would then
  assert evidence it does not have — the same bytes whose clean-data accuracy is
  below their own baseline — and every downstream gate that trusts `active`
  would be passing them. It buys a green label by changing the definition of
  green, which is the one move the promotion gate exists to prevent.
- **Make the absence explicit, and record a labelled paper substitute.** Costs: a
  registry block and a serving path to maintain; a substitute is still a model
  being used, so its caveat has to travel into the predictor, the council and
  health rather than sitting in a document; and the substitute must be
  unreachable in live mode, which is one more gate to keep honest. It does not
  produce a promoted model — it produces a platform that says what it is doing.
- **Let the loader find a default file when the registry names nothing.** Costs:
  that is a third path nobody recorded, which is how an unmeasured artifact ends
  up in front of a trader wearing a version label it never had. `find_model_file`
  already did this in local environments; extending it to production would make
  the registry advisory.

## Decision

`ml/saved_models/registry.json` gains a `serving` block with `promoted: null`,
the reason no version passes, and a `serving.paper` substitute
(`xgb_horizon5_v3`, `modes: ["paper"]`, plus the caveat in full). The registry
gains `serving_state()`, `paper_serving()` and `paper_serving_path()`; the
pointer keeps naming v3 because `ml/verify_model.py` needs it for identity, and
`active_version()` keeps returning `None` because v3 was never promoted.

The substitute is gated on the trading mode, not on `APP_ENV`: a paper
deployment usually runs with `APP_ENV=production` and `PAPER_TRADING=true`, so
keying on `APP_ENV` would have served a quarantined model in the one
configuration it must never reach. `serving_mode()` reads
`LIVE_TRADING_ENABLED`/`FEATURE_LIVE_TRADING` and defaults to paper.

`AdvancedModelPredictor` carries `evidence_caveat` — empty for a promoted model,
the registry's own wording for a substitute — and `_verify_model_integrity`
accepts the substitute only by resolving it through the registry and verifying
its SHA-256, exactly as it verifies an active model. The council gains
`system_ops.model_serving`, and `/health` stops calling a loaded model healthy.

Registry hygiene, decided in the same pass: `advanced_oos_v1` and
`advanced_oos_v2` are retired (they point at v3's bytes, so `staging` was
claiming two candidates that were one artifact), and `rf_gcf_v1`,
`rf_xauusd_v1` and `stacking_ensemble_v1` are restored to `staging` with
`evidence: none`.

## Consequences

Easy: "is anything promoted" has one answer in one place, and it is in the
payload of a council reading and a health component rather than in a log line.
A prediction made from quarantined bytes carries the sentence saying so. When a
candidate does pass, `promote()` sets an active version and the substitute
disappears from every surface at once — `paper_serving()` returns `None` the
moment something is promoted.

Hard: the platform still has no promoted model, and paper inference is served by
a model whose metrics are contaminated — labelled, not fixed. Two staging rows
now exist that cannot be promoted until somebody measures them, so the registry
is more honest and slightly more cluttered. And the substitute is a real
serving path that has to keep failing closed: the tests that assert live mode
gets nothing are the load-bearing ones.

## Evidence

```bash
python -c "from ml.model_registry import get_registry; import json; \
print(json.dumps(get_registry().serving_state(), indent=1))"
# promoted None, pointer xgb_horizon5_v3, pointer_state quarantined,
# reason 'No version passes the promotion gate. …', paper {xgb_horizon5_v3, modes [paper]}

python -c "from ml.live_inference import AdvancedModelPredictor as P; p = P(); \
print(p.version, p.evidence_caveat[:60], p._load())"
# xgb_horizon5_v3  xgb_horizon5_v3 has state=quarantined: its recorded OOS …  True
```

`python -m ml.verify_model` still fails, for a different and accurate reason: the
trade evidence file that binds outcomes to these bytes does not exist.

Tests: `tests/unit/test_no_model_is_promoted_and_the_platform_says_so.py` (24
cases), including live-mode reachability, a promoted registry suppressing the
substitute, and the three registry-hygiene decisions.
