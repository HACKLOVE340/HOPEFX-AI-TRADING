# Retired model artifacts

## `advanced_oos.pkl` + `advanced_oos_meta.json` — REMOVED 2026-11-14 (OD-07)

Both files were tracked and both were real, and together they made the model
provenance look contradictory. Measured before removal:

| file | sha256 | sidecar `oos_accuracy` | `trained_at` |
|---|---|---|---|
| `advanced_oos.pkl` | `900b33a9…` | **0.4927** | 2026-11-16 |
| `advanced_oos.dc7454d8b0ca.pkl` | `dc7454d8…` | **0.5734** | 2026-06-26 |

The registry names `dc7454d8`, that file is tracked, its sidecar binds its bytes,
and `verify_active()` reports `Integrity OK`. So the registry was never wrong —
the repository simply also carried a second artifact that nothing served.

Why remove rather than annotate: the retired file scores **0.4927**, worse than a
coin, and it was reachable only through `ml/__init__.py`'s Priority-2 fallback,
which runs exclusively when `registry.json` is ABSENT. Any reader coming to these
two `.pkl` files would reasonably have picked the one that is not the model.

One detail worth recording, because it is the kind of thing that makes an audit
look careless in hindsight: both sidecars record `"model_file":
"advanced_oos.pkl"`. The surviving artifact's sidecar names a filename that no
longer exists. I did not edit it — that field was written by the trainer, it is
bound into the digest story, and rewriting a sidecar to match a later
reorganisation is exactly how provenance becomes fiction. The registry's
`file` field is authoritative and names the real path.

## References that still say `advanced_oos.pkl`

Deliberately NOT rewritten, because each is a *default path string*, not a claim
about which artifact is served:

* `ml/__init__.py` — the Priority-2 fallback, unreachable while `registry.json`
  exists (a present registry that fails to load returns early and refuses
  substitution).
* `api/ml.py`, `api/health.py` — default filenames in health probes.
* `.github/workflows/retrain*.yml` — these paths refer to a *trainer's output*
  under `${{ runner.temp }}`, not to the committed artifact, and the trainer
  still writes that name.

Renaming them would be a larger change than the finding justifies. If the trainer
is ever re-run and produces `advanced_oos.pkl` again, it should be registered —
with a digest — rather than allowed to sit beside the served file.

## Recovering the retired artifacts

They remain in git history at the commit before this one:

```bash
git log --oneline -- ml/saved_models/advanced_oos.pkl
git show <commit>:ml/saved_models/advanced_oos.pkl > /tmp/recovered.pkl
```
