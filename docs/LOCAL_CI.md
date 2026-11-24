# Local CI — owner-controlled verification evidence

GitHub Actions cannot run while the owner's billing is blocked. Until it can,
`scripts/local_ci.py` is how this repository produces CI evidence.

```bash
python scripts/local_ci.py --setup          # once: .local_ci/venvs/py3.11, py3.12 from requirements-ci.lock.txt
python scripts/local_ci.py                  # full profile on a CLEAN tree; writes a record
python scripts/local_ci.py --verify         # recompute the hash chain (and HMACs if the key is set)
python scripts/local_ci.py --profile fast   # ruff, compile, register checks; no pytest, no record
python scripts/local_ci.py --install-hook   # opt-in pre-push hook running the fast profile
```

## What it runs

From `.github/workflows/ci.yml`: `ruff check`, `ruff format --check`, a compile
of every tracked `.py` file per interpreter, the register/ratchet checks the
pre-commit hooks run (`--check` mode), `scripts/ci/gate_d_model_accuracy.py
--ci-quarantine`, a real `supply-chain-scan` job (a static pickletools scan via
`ai.supply_chain.scan_directory` over `ml/saved_models/` + `ml/rl_models/`;
PASSED only if it ran and found no denylisted callable, FAILED if it found one,
UNMEASURED if it could not run or found nothing to scan), the fast suite
`pytest tests/ -m "not slow and not e2e"` on
every interpreter found (3.11 / 3.12 / 3.13, preferring the `.local_ci` venvs),
and `npm run typecheck` / `npm run test` when the frontend's npm dependencies are installed (`npm ci` in `frontend/`);
otherwise both jobs are UNMEASURED.

It does **not** reproduce: postgres/redis services, coverage floors, mypy,
pylint, flake8-bugbear, bandit, pip-audit, trivy, codeql, playwright, docker or
the C++ shim. Each record lists these under `not_reproduced`.

## Rules

* **PASSED** only when a job ran and exited 0 (pytest also needs junit results).
  Could-not-run, timeout, missing dependencies and pytest exits 2-5 are
  **UNMEASURED**, never passed. The verdict is PASSED only if every job is.
* A dirty tree is refused (exit 3). A tree a job modified is recorded under
  `dirty_after_run`.
* Records live in `docs/audit/evidence/local-ci/<commit>.json` and are linked by
  sha256 through `INDEX.jsonl` (append-only). `LOCAL_CI_SIGNING_KEY` (no default)
  adds an HMAC; without it a record says `unsigned` and is self-attested.

## Runtime evidence for the capability registers

A row in `docs/ai/specs/AI_60_DOMAINS.toml` or
`AI_320_CAPABILITY_CROSSWALK.toml` may name

```toml
runtime_evidence = ["local-ci:<commit>:tests/unit/test_x.py"]
```

`scripts/ai_domain_capabilities.py` and `scripts/ai_capability_crosswalk.py`
accept it only when the chain verifies, the record's commit is an ancestor of
HEAD, and that file passed (≥1 pass, 0 failures/errors) on every interpreter
whose pytest job ran. Any other form is refused. `pytest tests/unit/test_local_ci.py`.
