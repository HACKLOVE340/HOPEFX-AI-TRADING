# Runbook: put the gates on a self-hosted runner

**Closes:** F95 (`OWNER`, CI — "GitHub Actions does not run"). **Owner:** the
account holder, because the decision and the machine are outside this repository.
**Decision taken 2026-11-04:** self-hosted runner, rather than waiting for the
GitHub billing state to change.

## What is actually broken

Measured against the API on 2026-09-13, not inferred: run `34780841624` on PR #315
(head `3cc8e217`) produced 68 checks, every one `failure`, the whole run created
and closed in **39 seconds**, individual jobs in **one to three seconds**.
`GET /actions/jobs/103787449312` returns `runner_id: 0`, `runner_name: ""`,
`runner_group_id: 0`, and the job log 404s because nothing ran. Runs are still
being created (`run_number` 5740), so Actions is not disabled — no job reaches a
machine. That is the billing signature.

The consequence worth stating plainly: **none of those red checks is a code
failure, and a green PR is currently unreachable by any change to this
repository.** Until a runner registers, `gates-self-hosted.yml` queues and reports
nothing, which is the same silence with a different reason.

## 1. Provision the machine

Minimum, measured against what the suite needs (the local sandbox that runs it is
2 vCPU / 3 GB and the unit suite takes about 45 minutes there):

| resource | minimum | why |
| --- | --- | --- |
| CPU | 4 vCPU | the unit suite is single-process; the frontend vitest run is not |
| RAM | 8 GB | 3 GB completes but swaps once vitest and pytest overlap |
| disk | 40 GB | venv, `npm ci`, `.next`-style caches, model artefacts |
| OS | Ubuntu 22.04+ | the workflow assumes `linux` + `x64` labels |

It needs outbound HTTPS to `github.com`, `registry.npmjs.org` and `pypi.org`. It
needs **no** inbound ports: the runner polls.

## 1a. Check the machine before registering it

```bash
python scripts/ci/runner_preflight.py
```

It measures the table above and prints the exact `config.sh` line if the machine
passes. It exists because a too-small box fails in the most expensive way: the
runner registers, the job is picked up, and the suite either swaps or times out at
ninety minutes — which reads like flaky tests, and the tempting fix is raising the
timeout.

Measured on 2026-11-04, the development sandbox this work was done in is **2 vCPU,
3.8 GB RAM, 14.5 GB free**: below every row. That is why its full unit sweep takes
45–50 minutes and why it is not the machine to register.

## 2. Register the runner with the labels the workflow asks for

The workflow is `runs-on: [self-hosted, linux, x64, hopefx]`. The last one is not a
default label — it is the one that decides whether this job is picked up at all.

```bash
mkdir -p ~/actions-runner && cd ~/actions-runner
curl -fsSLO https://github.com/actions/runner/releases/latest/download/actions-runner-linux-x64.tar.gz
tar xzf actions-runner-linux-x64.tar.gz
./config.sh --url https://github.com/HACKLOVE340/HOPEFX-AI-TRADING \
            --token <registration token from Settings → Actions → Runners> \
            --labels self-hosted,linux,x64,hopefx \
            --unattended --replace
sudo ./svc.sh install && sudo ./svc.sh start
```

The registration token is short-lived and is issued in the repository settings; it
is never written to this repository, and this runbook does not ask for a PAT.

## 3. Verify it is registered, not merely configured

```bash
gh api repos/HACKLOVE340/HOPEFX-AI-TRADING/actions/runners \
  --jq '.runners[] | {name, status, busy, labels: [.labels[].name]}'
```

`status` must be `online` and the label list must contain `hopefx`. A runner that
is configured but offline looks identical to no runner from the workflow's side.

## 4. Make the first run green, and prove it ran

```bash
gh workflow run gates-self-hosted.yml --ref arena/d4139f7a-hopefx-ai-trading
gh run list --workflow gates-self-hosted.yml --limit 1
gh run view <run-id> --log
```

The run's summary step prints the **hostname of the machine that ran it**. That
line is the evidence: `runner_id: 0` and an empty runner name were what proved
nothing ran before, and a hostname is what proves something did.

A job that stays `queued` for more than a minute is a label mismatch, not a code
problem. Check step 3.

## 5. What changes in the repository

Nothing needs to change to switch over: `gates-self-hosted.yml` runs the same
checks the local sweep runs, listed explicitly so a failure names its gate. The
owner-gated `test_component_skill_weighting` case is deselected by name — it fails
identically on every commit in this repository because it needs a skill ledger that
only exists where the owner's data lives, and that is recorded rather than silently
skipped.

## 6. Closing F95

The finding is `OWNER` and closes when a run on this repository completes on a
registered runner. Record the run id in `docs/ai/MASTER_OUTSTANDING.md` — a green
badge is not evidence, a run id with a hostname in its summary is.

## What this looks like before it is done — measured 2026-11-04

The workflow is not a theory. On the push of commit `6cd6663` to
`arena/d4139f7a-hopefx-ai-trading`:

```
$ gh run list --branch arena/d4139f7a-hopefx-ai-trading --limit 1
queued  Close BOPS rows 5, 7, 12 and 15: …  Gates (self-hosted)  push  41838201642  4s
```

**Queued in four seconds with no runner.** That is the expected shape and it is
the honest one: nothing claimed to run, and GitHub says so instead of a green
tick over an empty job. It then stayed queued for **50m55s** and was cancelled —
not by a machine appearing, but by the concurrency group of the next push
(`cancel-in-progress: true`). An earlier run in this repository was cancelled
after 15m24s for the same reason. A queued job that is eventually cancelled is
not evidence of anything except that nobody was listening.

So the two states this runbook distinguishes are:

| `gh run list` says | What it means |
|---|---|
| `queued` | No runner holds the `hopefx` label. Steps 1–3 are not done. |
| `in_progress` then `completed success` | A machine took the job. Record the run id and the hostname here. |
| `completed failure` on the install step | The runner cannot reach `pypi.org`, or the lock is stale. |

Until the first row stops happening, every green number in this repository comes
from a local run and is labelled as such in `docs/ai/MASTER_OUTSTANDING.md` —
which is not the same claim as "CI passed", and is not written as one.

## If something goes wrong

- **Job queued forever.** The `hopefx` label is missing (step 3), or the runner is
  installed for a different repository.
- **`pip install` fails on the runner.** It has no proxy and no index; check
  outbound HTTPS to `pypi.org` before suspecting `requirements-ci.txt`.
- **The suite is slower than 90 minutes.** The timeout is deliberate — a partial
  suite that reports success is the failure mode this repository keeps finding.
  Raise the runner's CPU before raising the timeout.

## Local execution of the same steps — 2026-11-19, commit `9d02cf5`

The point of this section is the difference between *run* and *gated*. A runner still does not exist on
this account, so nothing here is a CI pass; it is the same commands, executed locally, with the results
written down so the next reader knows what a machine would find. Commands and order are copied from
`.github/workflows/ci.yml` (`frontend` job: `npm ci` → `npm run typecheck` → `npm run test`).

| Step | Command | Result at `9d02cf5` |
|---|---|---|
| Install | `npm ci` (758 packages) | ok — previously measured at 14 s; re-run per session, not cached |
| Type check | `npm run typecheck` (`tsc --noEmit`) | **1 error, now fixed**: `src/test/affiliate_balance_is_never_a_fabricated_zero.test.tsx` built a `User` literal without the required `role` field. Clean on re-run (exit 0) |
| Unit tests | `npm run test` (vitest, whole project) | **329 files, 4,971 tests passed** in 616 s |
| Production build | `npm run build` | ok — `✓ built in 4.56s`, PWA `generateSW`, 261 precached entries; two `INEFFECTIVE_DYNAMIC_IMPORT` notices (`pages/NotFound.tsx`, `hub/handRuntime.ts`) are bundle-shape observations, not failures — the files are both statically and dynamically imported, so the dynamic import buys nothing |
| Python lint | `ruff check` + `ruff format --check` over the scope `ci.yml` lists, at the pinned `ruff==0.17.0` | **fails**: 210 errors / 122 unformatted files, 161 of the errors in `ai/`. Tracked as `CI-LINT-SCOPE-DECLARES-CLEANLINESS-IT-DOES-NOT-HAVE` |
| Gates | `python scripts/ci/gate_sweep.py` | 20/21; the only failure is `gate_d_model_accuracy`, red by design (no `trade_evidence.json` ships) |

Two things that section is doing, stated plainly:

**A scoped check is not the CI check.** The typecheck error above was introduced by a commit whose author
had run `tsc --noEmit -p tsconfig.json` and read the output for *their* file, rather than the exit code of
the whole project. `npm run typecheck` is one command and one exit code; reading a subset of its output is
how a broken step reaches `main` in a repository where the machine that would have caught it never starts.

**The trigger, not just the runner, was broken.** Until 2026-11-19 `gates-self-hosted.yml` — the gate of
record — fired on `main`, `develop` and `arena/d4139f7a-hopefx-ai-trading`, a branch that no longer carries
commits, so work on any later session branch was never gated at all, and nothing reported that: an
uncreated job is silent in a way an unrun job is not. It now uses `arena/**` / `agent/**`, and
`tests/unit/test_ci_workflow_parity.py` fails if a workflow hard-codes a session branch again.

## Provisioning the machine — `scripts/ci/provision_self_hosted_runner.sh`

Added 2026-11-19 after the owner chose "write the runner bootstrap for me to run". Nothing here was
executed against GitHub: this sandbox cannot reach the registration endpoint with its token (403
`Resource not accessible by integration`, re-measured), so the script was tested the only way it can be
tested from here — `--dry-run` end to end, plus `bash -n`, plus the rendered `jq` program executed
against a sample payload to prove the verification line the operator copy-pastes actually runs.

```bash
# on the machine that will become the runner, from a clone of this repository
HOPEFX_RUNNER_TOKEN=*** sudo -E bash scripts/ci/provision_self_hosted_runner.sh --dry-run
sudo -E bash scripts/ci/provision_self_hosted_runner.sh
```

Design decisions worth having written down, because they are the parts a later editor is tempted to
"improve":

- **The minimums are not duplicated.** The script runs `scripts/ci/runner_preflight.py` and aborts on
  its answer. CPU/RAM/disk live there, in one place; a second copy of a number is a second copy that
  can disagree.
- **The runner version is pinned** (`2.321.1`, overridable with `HOPEFX_RUNNER_VERSION`) and the
  download is checked against the published `.sha`. The checksum is served by the same host over the
  same TLS session, so it is not a defence against a compromised `github.com` — it is a defence against
  a truncated download, a substituting proxy, and a pin that quietly stopped matching. Absent
  verification is a refusal (`exit 2`), not a warning.
- **The token comes from the environment, never argv**, and is written to a 0600 file that is unlinked
  before `config.sh` returns. It still reaches `config.sh` as an argument, because that is the only
  interface the runner offers; a registration token is single-use with an hour-long life, so the
  residual `ps` exposure is documented rather than claimed away. Do not paste a long-lived PAT here.
- **The last thing it prints is not "done".** It prints the two commands that tell you whether GitHub
  sees a machine, because `config.sh` exiting 0 only means a directory was configured. The job-level
  check is the one that matters: `runner_name` empty in
  `gh api repos/HACKLOVE340/HOPEFX-AI-TRADING/actions/jobs/<id> --jq .runner_name` means no machine ran
  it — which is the state of every "green" recorded in this repository so far.

## Running the tiers that skip for want of a server

`tests/integration/_postgres_server.py` prefers a configured URL, then a `pgserver` instance, then skips
with `UNPROVEN` in the reason. That last branch is where a laptop — and this sandbox — spends its life,
and it is 98 tests wide: they were skipping here this morning not for want of a dependency but for want
of one exported variable while the dependency sat installed in `.venv`. The hand-off is now a script:

```bash
.venv/bin/python scripts/dev/start_local_datastores.py     # starts both, prints the exports, stays resident
eval "$(.venv/bin/python scripts/dev/start_local_datastores.py | grep '^export')"
.venv/bin/python -m pytest tests/integration tests/unit -q -rs   # the UNPROVEN skips are gone
.venv/bin/python scripts/dev/start_local_datastores.py --stop
```

Measured at `e22b3c0`, same four files, same command, only the exports differing:

| Files | without the servers | with them |
|---|---|---|
| `test_redis.py`, `test_jobs_shared_worker_ownership.py`, `test_ledger_guards_on_real_postgres.py`, `test_trade_side_is_one_vocabulary.py` | 76 passed, **16 skipped** | **92 passed, 0 skipped** |
| `test_schema_constraints_enforced_on_real_postgres.py` | skipped | 45 passed, incl. its falsification control |
| `test_migration_chain_runs_on_postgres.py`, `test_failed_migration_refuses_to_start.py`, `test_tick_data_timestamp_is_utc_aware.py` | 9 skipped | 35 passed |

Two properties the script has that a hand-rolled `export` does not: it refuses to start if
`DATABASE_URL` names a remote host (a scratch instance and the ledger must never share a socket), and
it holds the servers in a detached process, because `redislite` terminates its server when the process
that started it exits — a script that printed exports from a short-lived process would hand out URLs to
a dead port, and a test would report that as a connection error in the code under test.

`pgserver==0.1.4` and `redislite==6.2.912183` are pinned in `requirements-dev.txt` and the `dev` extra,
and deliberately **not** in `requirements.txt`: production does not get its database from a wheel, and
CI's `test` job already runs `postgres:16` as a service. Installed sizes are 33 MB and 7.8 MB — the
earlier register note guessing "about 10 MB" was wrong by 3×, which is why the number is now measured in
the comment instead of estimated in prose.
