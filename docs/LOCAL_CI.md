# Local CI — owner-controlled verification evidence

GitHub Actions cannot run while the owner's billing is blocked. Until it can,
`scripts/local_ci.py` is how this repository produces CI evidence.

```bash
python scripts/local_ci.py --setup          # once: .local_ci/venvs/py3.11, py3.12 from requirements-ci.lock.txt
python scripts/local_ci.py                  # full profile on a CLEAN tree; writes a record
python scripts/local_ci.py --verify         # recompute the hash chain (and HMACs if the key is set)
python scripts/local_ci.py --profile fast   # ruff, compile, register checks; no pytest, no record
python scripts/local_ci.py --install-hook   # opt-in pre-push hook running the fast profile
python scripts/local_ci.py --pytest-path tests/unit/test_local_ci.py   # a SUBSET: recorded in the job argv
LOCAL_CI_POSTGRES_URL=postgresql://user@127.0.0.1:5432/postgres python scripts/local_ci.py
python scripts/local_ci.py --profile mutation   # opt-in, slow: mutmut on MUTATION_TARGETS; writes a record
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

It does **not** reproduce: a redis service, coverage floors, mypy, pylint,
flake8-bugbear, bandit, pip-audit, trivy, codeql, playwright (no browser runner),
docker image builds (no daemon) or the C++ shim. Each record lists these under
`not_reproduced`; they are UNMEASURED, not passed.

### Postgres-marked tests (opt-in by environment)

`postgres-tests` runs `POSTGRES_TESTS` (the Alembic upgrade/downgrade/upgrade
chain, the `create_all()` check and the backup/restore round trip) when
`LOCAL_CI_POSTGRES_URL` (or `TEST_POSTGRES_URL` / `HOPEFX_TEST_PG_URL`) names a server, with `HOPEFX_REQUIRE_POSTGRES=1` so a
missing server fails instead of skipping. Without the variable the job is
**UNMEASURED** with that reason. A run in which any of those tests skipped is
also UNMEASURED: a skip proved nothing. Use `postgresql://user@host:port/db`; the
tests choose the driver themselves (`postgresql+psycopg2`, the one
`requirements.txt` installs). The role needs `CREATEDB`: each test makes and drops
its own databases.

### Mutation testing (opt-in, slow)

`--profile mutation` runs mutmut **2.x** (`requirements-dev.txt` pins `<3`; the
`[mutmut]` block in `setup.cfg` uses the 2.x keys only) on each module in
`MUTATION_TARGETS` against the tests listed beside it, about 7 s per mutant. It
mutates a throw-away export of `HEAD` under `.local_ci/mutation/`, never the
working tree, and records killed / survived / timeout / suspicious / untested
counts, the survivor ids and a hash of their diffs. Survivors make the job
FAILED: a surviving mutant is a test gap and is reported, never hidden. Zero
mutants, or a fatal mutmut exit, is UNMEASURED. Add a module by adding a line to
`MUTATION_TARGETS` with the tests that must kill its mutants. The export holds
tracked files only, so a target whose tests need gitignored artifacts cannot be
measured this way.

## Clean-container pre-merge gate

`scripts/ci/local_container_ci.sh` runs CI's test shards and gates in clean
Docker containers, so a merge does not have to wait for the hosted queue. Run
it before merging; CI stays the final check.

```bash
scripts/ci/local_container_ci.sh                       # HEAD, Python 3.12, 8 shards, 2 at a time
scripts/ci/local_container_ci.sh --ref origin/main --parallel 4
scripts/ci/local_container_ci.sh --python 3.11 --frontend
scripts/ci/local_container_ci.sh --only gates          # gates only, a few minutes
scripts/ci/local_container_ci.sh --shard 5             # one shard, to re-check a fix
```

Why a container and not your machine: a development machine already has Redis,
Postgres, a venv and `node_modules`, so a local pass can hide the setup breakage
CI then finds. Each run here:

- clones the commit fresh (tracked files only, full history, an `origin/main`
  ref), so nothing from your working tree reaches the tests;
- builds a dependency image from `requirements-ci.lock.txt` with hashes, a
  PostgreSQL 16 client and Node 20 (`scripts/ci/local_container_ci.Dockerfile`),
  rebuilt only when the lockfile changes;
- gives each shard its own `postgres:16` and `redis:7`, runs `alembic upgrade
  head`, then the same sharded `pytest` command and environment as the CI test
  job;
- runs the coverage job (every shard must report, 70% overall, the per-package
  floors);
- runs the gates: pre-commit on the files the commit changes, Gate C, Gate D
  quarantine, requirements traceability, the correction register, decision
  reviews (`adr.py --check`), doc metrics, skill claims, invariant coverage, the
  flake8-bugbear (the ruff ratchet runs inside pre-commit, with its pinned ruff);
- with `--frontend`: `npm run typecheck`, the vitest suite, the build and the
  frontend ratchets.

It prints PASSED / FAILED / UNMEASURED per job and exits 0 (all passed),
1 (something failed) or 2 (something could not run, nothing failed). A missing
docker daemon is UNMEASURED, never a pass. Logs are under
`.local_ci/container/<commit>-py<version>/logs/`.

If every shard fails at `alembic upgrade head` with a Postgres connection
timeout, the Docker host cannot route between containers on a user bridge
network. This happens on sandboxed hosts whose kernel has no iptables `raw`
table, where Docker has to run with iptables off. Re-run with
`--host-network`: every container then uses the host network, and shard N's
Postgres and Redis listen on 127.0.0.1 ports 15432+N and 16379+N, so those
ports must be free.

It does not run: the 3.11 and 3.12 matrices together (pass `--python` twice in
two runs), the `tests.yml` Gates A to N jobs other than those listed, Gate M,
mypy, CodeQL, Trivy, the e2e and Playwright jobs, the docker image build and
stack smoke test, or the C++ shim. `tests/unit/test_local_container_ci_mirrors_ci.py`
fails when the shard's pytest flags, its environment or the coverage floors in
`ci.yml` change without this script.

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
