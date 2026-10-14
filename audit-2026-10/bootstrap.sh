#!/usr/bin/env bash
# audit-2026-10/bootstrap.sh
# ---------------------------------------------------------------------------
# Rebuild the three things a recycled sandbox drops, in one command.
#
# Why this file exists: `.venv`, `frontend/node_modules`,
# `audit-2026-10/browser/node_modules` and `~/.cache` are all excluded from
# workspace snapshots. After the sandbox that ran the 2026-10-13 session was
# recycled, nothing in this repository could be executed — no pytest, no tsc, no
# vitest, no headless browser — and the audit's own rule applies: a claim about
# code that could not be run is not evidence. Those directories are also far too
# large to commit, so the fix is not to preserve them but to make restoring them
# a single reproducible command rather than a session's worth of memory.
#
# Usage:
#   bash audit-2026-10/bootstrap.sh          # full rebuild, idempotent
#   bash audit-2026-10/bootstrap.sh --python # python only (fastest)
#
# The Python set is CI's (`requirements-ci.txt`), not `requirements.txt`: the
# latter pulls torch (via sentence-transformers and stable-baselines3), numba and
# quickfix — the packages .github/workflows/ci.yml excludes for the same reason
# they are excluded here. Nothing in the audit's verification path imports them,
# and including them turns a few minutes into twenty with C-extension builds.
# ---------------------------------------------------------------------------
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
ONLY="${1:-all}"

say() { printf '\n\033[1m== %s\033[0m\n' "$1"; }

# ── 1. Python: the API, the unit suites, the doc gates ──────────────────────
say "python environment (.venv)"
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
  echo "created .venv from $(python3 --version)"
else
  echo ".venv already present: $(.venv/bin/python --version)"
fi
.venv/bin/python -m pip install --quiet --upgrade pip

# requirements-dev.txt begins with `-r requirements.txt`; the heavy set is
# stripped here on purpose (see the header), and the CI set is installed instead.
grep -v '^-r requirements.txt' requirements-dev.txt > /tmp/requirements-dev-ci.txt
# `hdwallet` pulls `ed25519-blake2b`, which builds a C extension and needs
# Python.h — unavailable here (no system headers, no apt). Nothing in the audit
# path imports it, and leaving it in makes this script fail identically to v1,
# which is why the filter is explicit and the fallback is stated rather than
# hoped for.
grep -vE '^(hdwallet|ed25519-blake2b)' requirements-ci.txt > /tmp/req-local.txt
echo "filtered out: $(grep -cE '^(hdwallet|ed25519-blake2b)' requirements-ci.txt || true) package(s) that cannot build here"
.venv/bin/python -m pip install --quiet -r /tmp/req-local.txt -r /tmp/requirements-dev-ci.txt
.venv/bin/python - <<'PY'
import importlib
missing = []
# `jwt` (PyJWT), not `jose`: the repository migrated off python-jose, and
# tests/unit/test_jwt_pyjwt.py asserts that `from jose` does not reappear. This
# check previously demanded `jose`, so it failed on a correct environment and
# stopped the script before npm ci — a stale guard blocking a good build.
for mod in ("fastapi", "pytest", "fakeredis", "redis", "httpx", "pydantic", "jwt", "passlib"):
    try:
        importlib.import_module(mod)
    except Exception as exc:  # noqa: BLE001 — reported below, not swallowed
        missing.append(f"{mod} ({type(exc).__name__})")
print("import check:", "OK — all present" if not missing else "MISSING " + ", ".join(missing))
raise SystemExit(1 if missing else 0)
PY

if [ "$ONLY" = "--python" ]; then
  say "done (python only)"
  exit 0
fi

# ── 2. Frontend: tsc + the vitest suites ────────────────────────────────────
say "frontend dependencies (tsc, vitest)"
if [ -d frontend/node_modules ]; then
  echo "frontend/node_modules already present"
elif [ -f frontend/package-lock.json ]; then
  (cd frontend && npm ci --no-audit --no-fund)
else
  (cd frontend && npm install --no-audit --no-fund)
fi

# ── 3. The audit's own browser harness (puppeteer + headless chromium) ──────
say "browser harness (audit-2026-10/browser)"
if [ -d audit-2026-10/browser/node_modules ]; then
  echo "browser/node_modules already present"
else
  (cd audit-2026-10/browser && npm install --no-audit --no-fund)
fi

# The chromium build in @sparticuz/chromium is linked against Amazon Linux 2023
# libraries that this host does not have, so it exits 127 with
# "libnspr4.so: cannot open shared object file" — and the library set that fixes
# it ships *inside the package*, as a brotli-compressed tarball. Extracting it is
# the step that a recycled sandbox loses and that the traversal commands below
# assume; without it every `node *-traverse.mjs` line fails on a library, which
# looks like a broken harness rather than a missing prerequisite. Decompressed
# with node's own zlib because this host has no `brotli` binary and no Python
# brotli module — the same reason the commands were undiscoverable in the first
# place.
if [ -d audit-2026-10/browser/node_modules ] && [ ! -d /tmp/al2023/lib ]; then
  say "chromium shared libraries (into /tmp/al2023, not tracked)"
  node -e "const z=require('zlib'),f=require('fs');const p='audit-2026-10/browser/node_modules/@sparticuz/chromium/bin/al2023.tar.br';if(!f.existsSync(p)){console.error('missing '+p);process.exit(1)};f.writeFileSync('/tmp/al2023.tar',z.brotliDecompressSync(f.readFileSync(p)))"
  mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023
  echo "extracted $(ls /tmp/al2023/lib | wc -l) libraries to /tmp/al2023/lib"
fi

# ── 4. The deployment's own state, and the server that serves it ────────────
# Section 3 rebuilt the *tools*. This section rebuilds the *deployment*, and it
# exists because the 2026-10-13 recycle dropped neither of the two things the
# verification blocks below assume: `.env` and `hopefx.db` are not tracked (one
# holds every secret, the other is mutated by every run), and the step-up
# surface additionally needs an enrolled reference, a second superadmin for
# dual control, and a process on :8000 with the emulated path enabled. Losing
# the deployment did not lose the *evidence* — every artifact is committed — but
# it made the evidence irreproducible until a session rebuilt it from memory.
# These steps are what that session did, written down. All of it is idempotent,
# and nothing here is a secret: passwords are generated into `.env`, and the TOTP
# secrets the checks read live in `/tmp` (a scratch path, never a tracked one).
if [ "$ONLY" = "--env" ] || [ "$ONLY" = "all" ]; then
  say "deployment state (.env, schema, seeded users)"
  if [ -f .env ]; then
    echo ".env already present (kept — re-running never rotates a working deployment's secrets)"
  else
    APP_ENV=development .venv/bin/python scripts/bootstrap_dev.py
    echo "generated .env and seeded superadmin/admin/trader"
  fi

  # Each operator's second factor, so the checks can answer a challenge. The
  # secret is stored encrypted at rest; the plaintext the checks need goes to a
  # scratch path and nowhere else. `enrol_operator_2fa.py` recovers the existing
  # factor when it can and only re-enrols when it cannot — a bootstrap that
  # rotated a working deployment's second factor on every run would make the
  # step-up evidence irreproducible in a different way.
  say "operator second factors (TOTP), for the checks that must answer a challenge"
  # `enrol_operator_2fa.py` signs in over HTTP to prove the account can answer a
  # challenge, so it needs the server from the block below — and this block runs
  # first. In a recycled sandbox that made it print "login refused (0)" and leave
  # no secret, which reads as a broken script rather than a missing prerequisite:
  # the step is skipped BY NAME when nothing is listening, and the same command
  # is printed to run once the server is up.
  _api_up() {
    .venv/bin/python - <<'PYUP' >/dev/null 2>&1
import socket, sys
sock = socket.socket()
sock.settimeout(1.0)
try:
    sock.connect(("127.0.0.1", 8000))
except OSError:
    sys.exit(1)
finally:
    sock.close()
PYUP
  }
  if [ ! -f /tmp/superadmin_totp_secret ]; then
    if _api_up; then
      .venv/bin/python audit-2026-10/enrol_operator_2fa.py \
        --email superadmin@hopefx.io --secret-out /tmp/superadmin_totp_secret
    else
      echo "SKIPPED: nothing is listening on :8000, and enrolment signs in to prove the account"
      echo "         holds a factor. Start the server (block 3 below), then run:"
      echo "         .venv/bin/python audit-2026-10/enrol_operator_2fa.py \\"
      echo "           --email superadmin@hopefx.io --secret-out /tmp/superadmin_totp_secret"
    fi
  else
    echo "superadmin already has /tmp/superadmin_totp_secret"
  fi

  # Dual control refuses the requester's own approval, so the F-84 live run needs
  # two superadmins. The second one is created with a random password written to
  # /tmp (never printed, never tracked) — the same shape as the first seed.
  if [ ! -f /tmp/review2_password ]; then
    say "a second superadmin, because dual control refuses self-approval"
    APP_ENV=development .venv/bin/python - <<'PY'
import os, pathlib, secrets, string, subprocess, sys
pw = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(20)) + "Aa9!"
raw = [l.split("=", 1)[1].strip() for l in open(".env") if l.startswith("DATABASE_URL=")][0]
out = subprocess.run([sys.executable, "scripts/create_superadmin.py", "--email", "review.operator@hopefx.io",
                      "--username", "review-operator", "--password", pw],
                     capture_output=True, text=True, env={**os.environ, "APP_ENV": "development", "DATABASE_URL": raw})
if out.returncode != 0:
    print(out.stdout[-400:], out.stderr[-400:]); raise SystemExit(1)
pathlib.Path("/tmp/review2_password").write_text(pw)
for stray in ("superadmin_credentials.txt",):
    pathlib.Path(stray).unlink(missing_ok=True)
print("created review.operator@hopefx.io (superadmin); password in /tmp/review2_password")
PY
  fi

  # The second operator needs its own factor: dual control signs in as them, and
  # the F-84 live run's cross-operator refusal is checked against their session.
  if [ ! -f /tmp/review2_totp_secret ]; then
    .venv/bin/python audit-2026-10/enrol_operator_2fa.py \
      --email review.operator@hopefx.io --secret-out /tmp/review2_totp_secret || true
  else
    echo "review operator already has /tmp/review2_totp_secret"
  fi
fi

if [ "$ONLY" = "--serve" ] || [ "$ONLY" = "all" ]; then
  say "the running platform (0.0.0.0:8000, emulated step-up path labelled)"
  cat <<'EOS'
Start it (the emulated matcher is enabled on purpose, and every proof it mints
carries kind='emulated'):

  STARTUP_GATE=false APP_ENV=development RATE_LIMIT_DEFAULT_ENABLED=false \
  REDIS_URL=redis://127.0.0.1:6379/0 HOPEFX_STEP_UP=either HOPEFX_STEP_UP_EMULATED=1 \
  .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8000

Then the two F-84 evidence runs:

  SUPERADMIN_TOTP_SECRET_PATH=/tmp/superadmin_totp_secret \
  REVIEW_OPERATOR_TOTP_SECRET_PATH=/tmp/review2_totp_secret \
    .venv/bin/python audit-2026-10/f84_live_dual_control.py
  SUPERADMIN_TOTP_SECRET=$(cat /tmp/superadmin_totp_secret) \
  STEP_UP_EVIDENCE=audit-2026-10/design/f84-browser-end-to-end.json \
    node audit-2026-10/browser/step-up-page-render.mjs
EOS
fi

say "bootstrap complete"
cat <<'EOF'
Verification commands this environment now supports (see IMPLEMENTATION-BACKLOG.md):

  .venv/bin/python -m pytest tests/unit/test_an_incident_is_not_an_empty_store.py \
                               tests/unit/test_an_unreachable_redis_is_not_replaced_outside_development.py \
                               tests/unit/test_token_revocation_survives_redis.py -q
  # The register's own gate, including the two model-provenance probes:
  .venv/bin/python -m pytest tests/unit/test_correction_register_gate.py -q
  .venv/bin/python scripts/correction_register.py --check
  # The trade journal (F-49) — the unit suite needs no server; the integration
  # route test needs the Redis protocol, which this host emulates:
  .venv/bin/python -m pytest tests/unit/test_the_journal_can_store_and_return_an_entry.py -q
  .venv/bin/python -m pytest tests/unit/test_no_module_uses_an_undefined_name.py \
                               tests/unit/test_a_verified_stamp_is_read_not_guessed.py -q
  .venv/bin/python -m pytest tests/unit/test_migrations_run_over_a_create_all_database.py -q
  # The store's event-loop contract (F-58), the audit-side binding (F-59), the one
  # declaration of the sidecar digest (F-60) and the bare-run candidate gate (F-61):
  .venv/bin/python -m pytest tests/unit/test_the_state_store_follows_the_event_loop.py \
                               tests/unit/test_capability_broker_audit.py \
                               tests/unit/test_the_sidecar_digest_is_read_by_name_not_by_habit.py \
                               tests/unit/test_gate_d_model_accuracy_injections.py \
                               tests/unit/test_candidate_model_gate.py \
                               tests/unit/test_tool_authorization_binding.py -q
  # Two gates refuse by design when invoked bare: Gate D has no live ledger to
  # verify, the candidate gate has no candidate. Both must refuse *with a reason* —
  # the exit status alone cannot tell a refusal from a traceback, which is exactly
  # the defect F-60/F-61 were. Written without a pipe: under `set -o pipefail` a
  # `| grep -q` can report success because the producer died of SIGPIPE.
  _d_log="$(mktemp)"
  if .venv/bin/python scripts/ci/gate_d_model_accuracy.py >"$_d_log" 2>&1; then
    echo "Gate D passed bare — this tree ships no live ledger, so a pass here means the gate is not checking"
    exit 1
  fi
  grep -q "trade evidence unavailable" "$_d_log" \
    || { echo "Gate D refused bare without naming the missing ledger:"; tail -3 "$_d_log"; exit 1; }
  if .venv/bin/python scripts/ci/gate_candidate_model.py --candidate-dir /nonexistent-candidate >"$_d_log" 2>&1; then
    echo "the candidate gate passed with no candidate"
    exit 1
  fi
  grep -q "candidate artifact missing or empty" "$_d_log" \
    || { echo "the candidate gate refused without naming the candidate:"; tail -3 "$_d_log"; exit 1; }
  rm -f "$_d_log"
  # The document registry's own gate: a file on disk with no registry entry is a
  # blocking finding, and `ca0ae70` shipped one (the WP-07 step-3 brief) because
  # nothing in this script ran the checker. A gate that is not run is not a gate.
  .venv/bin/python -m pytest tests/unit/test_docs_registry.py -q
  .venv/bin/python scripts/doc_metrics.py --check
  .venv/bin/python scripts/docs_freshness.py
  .venv/bin/python scripts/gate_evidence.py --check
  .venv/bin/python scripts/api_documentation_generator.py --check
  (cd frontend && npx tsc --noEmit)
  (cd frontend && npx vitest run src/test/)
  .venv/bin/python -m pytest tests/unit/test_operative_execution.py \
                               tests/unit/test_devices_operative_api.py \
                               tests/unit/test_device_*.py \
                               tests/unit/test_location_and_map_contracts.py \
                               tests/unit/test_geospatial_contracts.py \
                               tests/unit/test_geospatial_surface_api.py \
                               tests/unit/test_no_module_uses_an_undefined_name.py \
                               tests/unit/test_a_verified_stamp_is_read_not_guessed.py \
                               tests/unit/test_memory_provenance.py \
                               tests/unit/test_memory_governance_boundaries.py \
                               tests/unit/test_concurrent_ai_jobs.py \
                               tests/unit/test_capability_callers.py \
                               tests/unit/test_capability_screen_triage.py -q
  .venv/bin/python scripts/capability_callers.py | tail -20
  (cd frontend && npx vitest run src/test/operative_surface_contract.test.tsx src/test/hub_media_depth.test.tsx)
  .venv/bin/python scripts/ci/gate_package_ownership.py
  (cd audit-2026-10/browser && LD_LIBRARY_PATH=/tmp/al2023/lib node prototype-traverse.mjs)
  # WP-10's own surface, with its own checks (the counts rule read back from the
  # rendered DOM, the refusal copy, the review chrome's geometry) and its own
  # deliberate-defect control — a harness that has never gone red is not a control:
  (cd audit-2026-10/browser && LD_LIBRARY_PATH=/tmp/al2023/lib node wp10-traverse.mjs)
  (cd audit-2026-10/browser && python3 wp10-inject-ui-defects.py)
  # WP-07 step 3's inspector, with its own checks (the chain's hops and their states,
  # absent-vs-zero in every cell, provenance on every figure, the two refusals kept
  # distinct, route and drawer agreeing) and its own deliberate-defect control:
  (cd audit-2026-10/browser && LD_LIBRARY_PATH=/tmp/al2023/lib node wp07-traverse.mjs)
  (cd audit-2026-10/browser && python3 wp07-inject-ui-defects.py)
  # F-77's controls and their deliberate-defect round (a disposable worktree):
  .venv/bin/python -m pytest tests/unit/test_a_refused_order_leaves_a_record.py -q
  .venv/bin/python audit-2026-10/inject_f77_defects.py
  # F-78 (stepped-up authorization: face + the account's second factor, bound per
  # action) and its deliberate-defect round. `-p no:randomly`-style ordering is
  # not needed: the suite builds its own ledgers under tmp_path.
  .venv/bin/python -m pytest tests/unit/test_step_up_authorization_is_bound_per_action.py -q
  .venv/bin/python audit-2026-10/inject_step_up_defects.py
  # F-88 (the emulated Redis refused the deployment's own password): the stand-in
  # now enforces the password the deployment holds, and the divergence that
  # remains — fakeredis serves clients that never authenticate, a real server does
  # not — is asserted with its consequence rather than assumed away (MC-18).
  .venv/bin/python -m pytest tests/unit/test_the_emulated_redis_takes_the_deployments_password.py -q
  .venv/bin/python audit-2026-10/inject_redis_standin_defects.py
  # F-89 (a lost second factor had no way back in): the recovery path, run as a
  # process against a temporary database, plus its deliberate-defect round.
  # `--clear-2fa` removes a control by design, so every promise that keeps it from
  # becoming a bypass has an injection named after it.
  .venv/bin/python -m pytest tests/unit/test_a_lost_second_factor_can_be_cleared.py -q
  .venv/bin/python audit-2026-10/inject_second_factor_recovery_defects.py
  # F-84's spend path, against the running platform: a proof minted, a second
  # operator's approval, the proof spent through the intervention route, and the
  # replays that must still be refused. Needs the two operators' TOTP secrets
  # (bootstrap --env writes both to /tmp) and a server on :8000.
  SUPERADMIN_TOTP_SECRET_PATH=/tmp/superadmin_totp_secret \
  REVIEW_OPERATOR_TOTP_SECRET_PATH=/tmp/review2_totp_secret \
    .venv/bin/python audit-2026-10/f84_live_dual_control.py
  # F-33's repair, both halves: readiness must follow the auth store (the state that
  # refuses every authenticated request has to fail the probe that traffic routing
  # reads), the store's own probe must answer from a live round trip, the 503 must name
  # the dependency, and the revocation store must open the Redis the deployment
  # actually configured — failing closed rather than silently using another server.
  # One deliberate-defect round covers both suites, including the two failure modes
  # that matter most: the check failing *open*, and a broken REDIS_URL becoming a
  # second store. The injector refuses to read an aborted run as "not caught".
  .venv/bin/python -m pytest tests/unit/test_readiness_follows_the_auth_store.py \
    tests/unit/test_the_revocation_store_uses_the_deployments_redis.py -q
  .venv/bin/python audit-2026-10/inject_f33_defects.py
  # The two-instance live check needs running servers, so it is not part of this
  # offline sweep. Start the pair so each instance can only pass through one half of
  # the repair: REDIS_URL reachable + REDIS_HOST/PORT dead, and the reverse.
  #   .venv/bin/python audit-2026-10/f33_live_check.py --url-live URL --url-dead URL
  # F-81: the live WS broadcasters must stop when the application stops. Boots the
  # real lifespan and asserts nothing is left running after the context exits, so
  # removing the call from app.py fails here.
  .venv/bin/python -m pytest tests/unit/test_the_broadcasters_stop_when_the_app_stops.py -q
  # F-82: the default rate limit must meter work, not files — its own controls and
  # its own deliberate-defect round (the exemption removed, the exemption widened,
  # the refusal deleted, the rule made case-sensitive).
  .venv/bin/python -m pytest tests/unit/test_the_rate_limit_meters_work_not_bytes.py -q
  .venv/bin/python audit-2026-10/inject_rate_limit_defects.py
  # F-83: a brain the engine cannot count must be reported, not crashed on — its
  # own controls and a deliberate-defect round whose first entry is the original
  # defect verbatim.
  .venv/bin/python -m pytest tests/unit/test_the_engine_reports_a_brain_it_cannot_count.py -q
  .venv/bin/python audit-2026-10/inject_f83_defects.py
  # The write-route reachability measurement (F-79): which mutating routes can a
  # screen reach. Its own control suite, its self-test (the matcher must be able to
  # say no) and its deliberate-defect round. The artifact is compared to a live run
  # by the suite, so a stale number in the report fails here rather than shipping.
  .venv/bin/python -m pytest tests/unit/test_write_route_reachability_is_measured.py -q
  .venv/bin/python audit-2026-10/inject_reachability_defects.py
  # The in-app review surfaces (`core/review_surfaces.py`): the audit's own progress
  # served by the application, with every prototype, frame and evidence file it can
  # show. Its control suite asserts reachability in the ASSEMBLED app — not that the
  # routes resolve — because the failure mode is the SPA catch-all answering first,
  # and its deliberate-defect round includes that ordering trap.
  .venv/bin/python -m pytest tests/unit/test_review_surfaces_are_served_in_the_app.py -q
  .venv/bin/python audit-2026-10/inject_review_surface_defects.py
  # The geospatial surface and the screen that reaches it. The surface round is 13
  # defects on api/geospatial.py; the page round is separate on purpose, because a
  # page can pass every mock test and still swallow a refusal — so its round drives
  # the page's own catalogue control against the LIVE API (an impossible bounding
  # box must be refused out loud), checks the Operations hub links the page, and
  # rebuilds the served bundle from the restored sources at the end.
  .venv/bin/python -m pytest tests/unit/test_geospatial_surface_api.py -q
  .venv/bin/python audit-2026-10/inject_geospatial_defects.py
  (cd frontend && npx vitest run src/test/geospatial_surface_shows_and_refuses.test.tsx)
  (cd audit-2026-10/browser && LD_LIBRARY_PATH=/tmp/al2023/lib node geospatial-render.mjs)
  .venv/bin/python audit-2026-10/inject_geospatial_page_defects.py
  # F-93 (an advanced order nothing held was reported as submitted): the custodian
  # rule, the named refusal, the broker's own words recorded on the order, and the
  # manager the application actually started. Eight injections, each one the
  # plausible way this gets written wrong, the last being the original defect.
  .venv/bin/python -m pytest tests/unit/test_advanced_orders_report_custody.py -q
  .venv/bin/python audit-2026-10/inject_f93_defects.py

  # F-95 / F-96 / F-97 (the supervised-agent surface): the operator's half of
  # `api/safe_agent_platform.py`, where fifteen of its write routes had no caller
  # on any screen, the queue held two populations that were rendered alike, and
  # approving any machine-raised row answered 500 (the `expires_at` KeyError).
  # The backend suite drives the real router over ASGI; the page suite reads the
  # screen's own distinctions; the traversal drives the running platform in
  # headless chromium; and the injector mutates the page in twelve plausible
  # ways — including the three writes that had no screen at all — restoring it
  # and rebuilding the bundle afterwards.
  .venv/bin/python -m pytest tests/unit/test_ai_operations_surface_api.py -q
  (cd frontend && npx vitest run src/test/ai_operations_separates_approval_from_execution.test.tsx)
  (cd frontend && npx vite build)
  (cd audit-2026-10/browser && LD_LIBRARY_PATH=/tmp/al2023/lib node ai-operations-render.mjs)
  .venv/bin/python audit-2026-10/inject_ai_operations_page_defects.py

  # Module 3 of the write-route pass: the replay session's own transport. Six
  # writes (`play`, `pause`, `resume`, `stop`, `speed`, `orders`) had no caller on
  # any screen; the page had browser stepping and no engine control. The round
  # injects eight defects across both halves and requires both suites green again
  # afterwards.
  .venv/bin/python -m pytest tests/unit/test_replay_transport_controls.py -q
  (cd frontend && npx vitest run src/test/replay_transport_and_practice_orders.test.tsx)
  .venv/bin/python audit-2026-10/inject_replay_defects.py

  # F-94 (33 call sites naming a token declared nowhere). The rule reads the
  # callers, not just the stylesheet; the round proves it can fail and that it
  # stays quiet on prose and on a token name built at runtime.
  ( cd frontend && npx vitest run src/test/design_tokens.test.ts )
  .venv/bin/python audit-2026-10/inject_type_token_defects.py
  # Frontend halves that belong to the repairs above:
  (cd frontend && npx vitest run src/test/journal_absence_is_not_a_zero.test.tsx)
  (cd frontend && npx vitest run src/test/audit_progress_shows_the_artifacts.test.tsx)
  # F-84 (the step-up surface): the operator's side of the biometric authorization,
  # with the emulated path labelled and the frame source gated on the deployment's
  # own flag. Its deliberate-defect round mutates the page in a disposable worktree
  # and runs these same controls there — including the two that matter most (frames
  # substituted where the deployment disabled the emulated path, and the proof
  # presented as an approval_ref).
  (cd frontend && npx vitest run src/test/step_up_authorization_page.test.tsx)
  .venv/bin/python audit-2026-10/inject_f84_defects.py
  # F-86 (a refreshed superadmin token kept its second-factor claim): the evidence
  # moved from the access token — which a rotation replaces — to the session, and
  # the cheap derivation (`bool(user.totp_enabled)`) is refused by a control. The
  # migration that adds the column is guarded per column like its siblings.
  .venv/bin/python -m pytest tests/unit/test_a_refreshed_token_keeps_its_second_factor_claim.py -q
  .venv/bin/python -m pytest tests/unit/test_migrated_schema_matches_models.py -q
  .venv/bin/python audit-2026-10/inject_f86_defects.py
  # F-87 (a challenge with no scope crashed the route): found by driving the F-84
  # page end-to-end, fixed by naming the field, and the step-up suite's injector now
  # counts an injected ERROR as caught (MC-17) — so run the whole round.
  .venv/bin/python -m pytest tests/unit/test_step_up_authorization_is_bound_per_action.py -q
  .venv/bin/python audit-2026-10/inject_step_up_defects.py
  # The reachability measurement must be re-run when a screen starts calling new
  # routes: the artifact is compared to a live run by its suite, so a stale figure
  # fails rather than shipping. --write updates it; without it the run only reports.
  .venv/bin/python audit-2026-10/write_route_reachability.py --write
  .venv/bin/python -m pytest tests/unit/test_write_route_reachability_is_measured.py -q
  .venv/bin/python audit-2026-10/inject_reachability_defects.py

The F-84 surface also has a **browser end-to-end check** — the page driven against a
running server, with a proof actually minted. It needs the superadmin's enrolled TOTP
secret and a live process serving the built SPA:
  .venv/bin/python -c "import pyotp,pathlib;print(pathlib.Path('/tmp/superadmin_totp_secret').read_text().strip())"  # or enrol one through /api/v1/auth/2fa/setup + /2fa/confirm
  SUPERADMIN_TOTP_SECRET=<that secret> \
    STEP_UP_EVIDENCE=audit-2026-10/design/f84-browser-end-to-end.json \
    node audit-2026-10/browser/step-up-page-render.mjs
22/22 checks, and the deployment it runs against is labelled (HOPEFX_STEP_UP_EMULATED=1
means every proof in the run is emulated evidence).

Integration tests need a Redis-protocol server. With a real one:
  redis-server --port 6379 --requirepass "$(grep -m1 '^REDIS_PASSWORD=' .env | cut -d= -f2-)"
On a host that has no server binary, this repository ships an EMULATED stand-in —
labelled as such, and so are any results that depend on it. Start it with the
deployment's own password: without one it answers `AUTH <that password>` with
WRONGPASS, and every Redis-backed control then fails closed on a healthy
deployment (F-88 — found exactly that way, and 503 out of /auth/2fa/setup was
the first symptom):
  .venv/bin/python audit-2026-10/redis_protocol_standin.py --check
  .venv/bin/python audit-2026-10/redis_protocol_standin.py \
      --requirepass "$(grep -m1 '^REDIS_PASSWORD=' .env | cut -d= -f2-)" &
  .venv/bin/python -m pytest tests/integration/test_record_routes_resolve.py -q
EOF
