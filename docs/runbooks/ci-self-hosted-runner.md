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
