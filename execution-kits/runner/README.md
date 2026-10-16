# The bounded AI job runner

The only component in this platform allowed to execute code on behalf of a job. It
lives outside the application's import roots on purpose: `api/`, `ai/` and `core/`
must not be able to import it, and it must not import them. The two sides meet over
HTTP, behind a shared secret and an HMAC-signed body, in exactly one place on each
side — `ai/job_runner_client.py` (the caller) and `hopefx_runner/service.py` (the
callee).

```bash
# what this runner implements, and whether the bytes match the review
python -m hopefx_runner catalog

# serve it (needs a secret; it refuses to start without one)
python -m hopefx_runner serve --secret-file /run/secrets/hopefx-runner \
    --datasets-root /srv/hopefx/datasets --state-dir /var/lib/hopefx-runner \
    --host 127.0.0.1 --port 8770
```

The package is importable by putting `execution-kits/runner` on `PYTHONPATH`. It is
deliberately not installed, so no application module can `import hopefx_runner` by
accident.

## Wiring the control plane to it

The application reaches the runner through two environment variables, which are
blank by default and which `api/ai_core_jobs.py` reports by name when unset:

| Setting | Meaning |
| --- | --- |
| `AI_JOB_RUNNER_URL` | the runner's base URL, `http://` or `https://`, no credentials |
| `AI_JOB_RUNNER_SECRET` | the shared secret; the same value the runner is given |

`tests/unit/test_external_runner_remains_disabled.py` pins three properties of that
wiring and this change does not relax any of them: the canonical
`docker-compose.yml` still declares no runner service, image or network; `.env.example`
still ships the setting empty; and no application module outside
`ai/job_runner_client.py` reads that variable. Adding a runner to the shipped
compose file remains a separate deployment decision, not a side effect of the
runner existing.

## What the runner refuses

Every refusal names a reason from a closed vocabulary (`hopefx_runner/contracts.py`,
`REFUSAL_REASONS`). All of them happen **before a child process exists**:

| Reason | When |
| --- | --- |
| `signature_invalid` | the body does not match its HMAC, or was edited after signing |
| `request_malformed` | the body is not the pinned identity shape |
| `request_expired` | `expires_at` has passed — a queued dispatch is not executed against a moved world |
| `network_not_disabled` | the manifest asks for anything but `disabled` |
| `environment_stronger_than_paper` | the manifest asks for anything above `paper` |
| `kit_not_in_runner_catalog` | this runner does not implement that kit or version |
| `kit_revoked` | the release was revoked |
| `security_review_pending` | the release is not `reviewed`, or records no test evidence |
| `handler_digest_mismatch` | the handler bytes are not the reviewed bytes |
| `handler_absent` | the catalogue names a handler that is not in the tree |
| `dataset_not_resolvable` / `dataset_absent` | the pinned snapshot is not one this runner holds |
| `dataset_digest_mismatch` | the bytes it was about to read are not the pinned bytes |

A refusal is also **recorded**, not just returned: it leaves a `job.json` in the
store with `state: "refused"` and the reason, so an operator who was not watching
the response can still see what was attempted.

## Bounds on execution

A handler runs in a child process started by `sandbox.run_child`:

* **wall-clock deadline** from the manifest, capped at 900 s, enforced with
  `SIGKILL` on the child's whole process group — `SIGTERM` is catchable, and a bound
  that a handler can decline to honour is not a bound;
* **`RLIMIT_CPU`, `RLIMIT_AS`, `RLIMIT_FSIZE`, `RLIMIT_NPROC`**, each reported back
  in the job record including the ones that could not be applied;
* **an output ceiling** on what the runner will read from the child;
* **artifact name, count and byte ceilings**, checked by the runner, not the child.

Inside the child, and before the handler is imported, `socket.*` and process
creation (`subprocess`, `os.system`/`exec*`/`fork`/`posix_spawn`) raise.

### What these bounds are not

They are **not a container, not seccomp, and not a jail**. A handler is imported
into the child, meaning it *is* the child. What actually contains the risk is that
only reviewed bytes are ever loaded — digest re-measured in the parent *and* again
in the child, review state checked, test evidence required — and that in a
deployment the runner is already the isolated process. The process boundary is what
holds the *deadline* and the *resource ceilings*. Saying which mechanism is
load-bearing matters, because "it runs in a sandbox" is the sentence that lets a
reviewer stop thinking.

## The store is the console's source of truth

One directory per job under `--state-dir`:

```
jobs/<job_id>/job.json          # the record: state, identity, progress, artifact digests
jobs/<job_id>/work/             # the child's working area, including the cancel flag
jobs/<job_id>/artifacts/        # the bytes, written and hashed by the runner
```

Progress is an **append-only ledger**, persisted on every event, with no percentage:
the runner cannot know what fraction of a handler's work is done, and a progress bar
that invents one is worse than no bar. A job outlives the process that ran it, so
the console is not a view of the runner's uptime.

## Adding a kit

1. Write the handler under `execution-kits/releases/<kit>/<version>/handler.py`.
   Standard library only; it returns artifact *content* and never writes the store.
2. Write the tests, and a `REVIEW.md` that states what was checked and what the
   release does **not** do.
3. Write `release.json` with `security_review: "reviewed"` and the test node ids.
4. Run `python scripts/build_kit_catalog.py`. It computes the handler digest, writes
   both catalogues, and **refuses to write anything** if a release claims a review
   without handler bytes in the tree or cites a test file that does not exist.

Step 4 is the gate that keeps a release record from being a place a capability can
be declared into existence.
