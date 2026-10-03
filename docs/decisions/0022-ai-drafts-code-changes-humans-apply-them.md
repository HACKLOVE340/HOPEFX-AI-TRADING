# 0022. AI drafts code changes, humans apply them

- Status: accepted
- Date: 2026-10-02

## Context

The owner wants the platform's own AI — whatever model `ai/gateway` routes the
`reasoning` role to — to help improve the platform's code. This is a
money-moving system: a code change can open, size or route a position against
intent. A model's output is untrusted text: it can be wrong, it can be steered
by prompt injection in anything it was shown, and it can contain a payload
(`rm -rf /`, an exfiltration call, a weakened risk gate) that reads as a helpful
patch. Threat-modelled against two boundaries — the **AI control plane** (an
agent acting outside its scope) and **operator surfaces** (a privileged action
taken, or taken unattributably).

`api/admin_jobs.py` (commit b97ce28) already gives a 2FA superadmin a fixed set
of heavy jobs with an audit trail, and is the natural trigger.

## Options considered

- **Draft only: the model's answer is written to `drafts/<run_id>.md` and
  returned; a human does everything else.** Costs: every improvement needs a
  human to read, apply, test and merge it — the pipeline is no faster than its
  reviewer.
- **Auto-branch and open a PR from the model's diff, merge after CI.** Costs: the
  platform gains a write path to its own source driven by untrusted text; CI has
  had no runner since F95, so "after CI" is a gate that does not run; and a PR
  opened by the platform is reviewed less carefully than one a human assembled.
- **Auto-apply and run the tests in-process.** Costs: executes model output
  inside the API process that holds broker keys and the database — rejected
  outright, for the same reason notebook cells were moved out (9d03b56).

## Decision

Draft only. The intended pipeline, every step after the first human:

1. A 2FA superadmin starts the `draft_improvement` admin job with a `prompt`.
   The model is sent the prompt, fixed instructions and a bounded list of file
   **paths** — no file contents, no environment, no secrets.
2. The model's reply is written verbatim to `drafts/<run_id>.md` under a
   `NOT APPLIED` header and returned in the run's `output_tail` / `draft_path`.
   Start and finish are written to the superadmin audit chain.
3. A human reads the draft.
4. A human applies it, locally or by handing it to a real coding session.
5. Normal tests, pre-commit, CI and code review.
6. A human merges.

**This is NOT implemented as auto-merge, auto-commit, auto-branch, auto-PR or
auto-run, and must never become one without a new, explicit ADR superseding this
one.** The job's code section contains no process, VCS or apply path, and
`tests/unit/test_admin_draft_improvement.py` fails if one is added.

`drafts/` is gitignored: a draft is untrusted model output, not a reviewed
artefact, and committing it would put unreviewed text into history. The file is
on the server's disk; the API returns its content so the operator can copy it.

## Consequences

Easy: an operator can ask the platform for a proposal and get a reviewable text
file with an audit record, at no risk to the running system beyond the model
call's cost. Hard, deliberately: nothing gets faster than human review. Drafts
accumulate on disk in `drafts/` and are never pruned automatically. Run state is
in-process memory like every admin job, so a restart forgets the run (the file
remains). Hosted vendors stay blocked until the egress policy is saved (§A22),
in which case the job fails with the gateway's reason.

## Evidence

`pytest tests/unit/test_admin_draft_improvement.py` — 403 for trader, admin and
superadmin-without-2FA; a mocked model reply containing `rm -rf /` and an
`os.system` diff is written to the draft file while `subprocess.*`, `os.system`
and the job spawner are patched to raise, and none is reached; `git rev-parse
HEAD`, `git branch` and `git status` are identical before and after; the job's
source section contains no `subprocess`, `exec(`, `eval(`, `os.system` or `git `.
All of these failed on the pre-change tree.
