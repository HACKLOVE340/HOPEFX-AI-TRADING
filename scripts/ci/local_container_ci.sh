#!/usr/bin/env bash
# Local pre-merge gate: CI's test shards and gates, in clean containers.
#
#   scripts/ci/local_container_ci.sh                 # HEAD, Python 3.12, 8 shards, 2 at a time
#   scripts/ci/local_container_ci.sh --ref origin/main --parallel 4
#   scripts/ci/local_container_ci.sh --python 3.11 --frontend
#   scripts/ci/local_container_ci.sh --only gates    # gates job only (fast)
#   scripts/ci/local_container_ci.sh --shard 5       # one shard only
#   scripts/ci/local_container_ci.sh --host-network  # no bridge networks (see below)
#
# --host-network: some sandboxed Docker hosts (no iptables `raw` table, so
# Docker runs with iptables off) start containers but cannot route between
# them on a user bridge network; the shards then time out reaching Postgres.
# With this flag every container uses the host network instead and shard N's
# Postgres and Redis listen on 127.0.0.1 ports 15432+N and 16379+N.
#
# Why containers: a developer machine already has Redis, Postgres, a venv and
# node_modules, so a local pass can hide exactly the setup breakage CI then
# finds. Here every run starts from a fresh `git clone` of one commit (tracked
# files only), installs nothing from the working tree, and gives each test
# shard its own postgres:16 and redis:7, as each CI shard has.
#
# The commands are copied from .github/workflows/ci.yml (test, coverage and
# pre-commit jobs) and the register/ratchet checks CI runs. When ci.yml
# changes, change this file in the same commit. A local pass predicts CI; CI
# stays the final check before merge. What this does NOT run is listed in
# docs/LOCAL_CI.md ("Clean-container pre-merge gate").
#
# Exit status: 0 if every job PASSED, 1 if any FAILED, 2 if a job could not
# run (UNMEASURED) and none failed. Logs: .local_ci/container/<commit>/.
set -uo pipefail

REPO="$(git rev-parse --show-toplevel)"
REF="HEAD"
PY="3.12"
SHARDS=8
PARALLEL=2
ONLY="all"          # all | shards | gates | frontend
ONE_SHARD=""
FRONTEND=0
KEEP=0
HOST_NET=0

usage() { sed -n '2,/^set -uo/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'; }
while [ $# -gt 0 ]; do
  case "$1" in
    --ref) REF="$2"; shift 2 ;;
    --python) PY="$2"; shift 2 ;;
    --parallel) PARALLEL="$2"; shift 2 ;;
    --only) ONLY="$2"; shift 2 ;;
    --shard) ONE_SHARD="$2"; ONLY="shards"; shift 2 ;;
    --frontend) FRONTEND=1; shift ;;
    --keep) KEEP=1; shift ;;
    --host-network) HOST_NET=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done
case "$ONLY" in all|shards|gates|frontend) ;; *) echo "--only must be all, shards, gates or frontend" >&2; exit 2 ;; esac
[ "$ONLY" = "frontend" ] && FRONTEND=1

command -v docker >/dev/null || { echo "UNMEASURED: docker is not installed" >&2; exit 2; }
docker info >/dev/null 2>&1 || { echo "UNMEASURED: the docker daemon is not reachable" >&2; exit 2; }

COMMIT="$(git -C "$REPO" rev-parse --verify "${REF}^{commit}")" || { echo "unknown ref: $REF" >&2; exit 2; }
SHORT="${COMMIT:0:8}"
# LOCAL_CONTAINER_CI_OUT moves the results (the tests point it at a temporary
# directory, so a test run never writes a clone into the working tree).
OUT="${LOCAL_CONTAINER_CI_OUT:-$REPO/.local_ci/container}/$SHORT-py$PY"
SRC="$OUT/src"
TAG="hopefx-local-ci:py$PY-$(sha256sum "$REPO/requirements-ci.lock.txt" | cut -c1-12)"
RUN_ID="hlci-$SHORT-$$"
rm -rf "$OUT"; mkdir -p "$OUT/logs" "$OUT/coverage-data"

cleanup() {
  [ "$KEEP" = 1 ] && return
  docker ps -aq --filter "label=hopefx-local-ci=$RUN_ID" | xargs -r docker rm -f >/dev/null 2>&1
  docker network ls -q --filter "label=hopefx-local-ci=$RUN_ID" | xargs -r docker network rm >/dev/null 2>&1
}
trap cleanup EXIT INT TERM

echo "== local container CI: $SHORT (Python $PY), results in ${OUT#$REPO/}"

# 1. A fresh clone of exactly this commit: tracked files only. CI checks out
#    with full history and an origin/main ref (doc metrics and pre-commit's
#    base read them), so the clone gets both.
git clone --quiet --no-local --no-checkout "$REPO" "$SRC" \
  && git -C "$SRC" checkout --quiet --detach "$COMMIT" \
  && { main="$(git -C "$REPO" rev-parse --verify -q refs/remotes/origin/main || true)";
       [ -n "$main" ] && git -C "$SRC" update-ref refs/remotes/origin/main "$main"; true; } \
  || { echo "UNMEASURED: could not clone $COMMIT" >&2; exit 2; }

# 2. The dependency image, rebuilt only when the lockfile changes.
if ! docker image inspect "$TAG" >/dev/null 2>&1; then
  echo "== building $TAG (first run for this lockfile; slow)"
  docker build -q -f "$REPO/scripts/ci/local_container_ci.Dockerfile" \
    --build-arg PYTHON_VERSION="$PY" -t "$TAG" "$SRC" > "$OUT/logs/image-build.log" 2>&1 \
    || { echo "UNMEASURED: image build failed, see ${OUT#$REPO/}/logs/image-build.log" >&2; exit 2; }
fi

# 3. Install the frontend's npm dependencies once (CI does this in every test
#    shard: some Python tests drive frontend tooling). Same flags as CI.
docker run --rm --label "hopefx-local-ci=$RUN_ID" -v "$SRC:/work" -w /work/frontend "$TAG" \
  npm ci --legacy-peer-deps > "$OUT/logs/npm-ci.log" 2>&1 \
  || echo "   npm ci failed; tests that need frontend tooling will fail (see logs/npm-ci.log)"

# CI's test-shard environment (ci.yml, "Run tests with coverage").
ci_env=(
  -e "CONFIG_ENCRYPTION_KEY=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"  # pragma: allowlist secret
  -e "CONFIG_SALT=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"  # pragma: allowlist secret
  -e "SECURITY_JWT_SECRET=ci-test-secret-key-minimum-32-characters-long"  # pragma: allowlist secret
  -e ENVIRONMENT=testing -e OANDA_API_KEY=ci-placeholder -e OANDA_ACCOUNT_ID=ci-placeholder
  -e OANDA_PRACTICE=true -e INITIAL_BALANCE=100000 -e ML_MIN_TRADE_PROB=0.58
  -e STRATEGY_MIN_BARS=100 -e STRATEGY_TICKS_PER_BAR=10 -e FIX_CONFIG_FILE=fix.cfg
  -e HOPEFX_REQUIRE_POSTGRES=1 -e CI=true
)

declare -A RESULT
record() { RESULT["$1"]="$2"; printf '   %-22s %s\n' "$1" "$2"; }

run_shard() {  # $1 = shard index
  local i="$1" net="$RUN_ID-s$1" pg="$RUN_ID-pg$1" rd="$RUN_ID-rd$1" log="$OUT/logs/shard-$1.log"
  local pghost pgport=5432 rdhost rdport=6379 netarg pgargs=() rdargs=()
  if [ "$HOST_NET" = 1 ]; then
    netarg="host"; pghost=127.0.0.1; rdhost=127.0.0.1
    pgport=$((15432 + i)); rdport=$((16379 + i))
    pgargs=(-c "port=$pgport" -c listen_addresses=127.0.0.1); rdargs=(redis-server --port "$rdport" --bind 127.0.0.1)
  else
    netarg="$net"; pghost="$pg"; rdhost="$rd"
    docker network create --label "hopefx-local-ci=$RUN_ID" "$net" >/dev/null
  fi
  docker run -d --label "hopefx-local-ci=$RUN_ID" --network "$netarg" --name "$pg" \
    -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=hopefx postgres:16 "${pgargs[@]}" >/dev/null  # pragma: allowlist secret
  docker run -d --label "hopefx-local-ci=$RUN_ID" --network "$netarg" --name "$rd" redis:7 "${rdargs[@]}" >/dev/null
  local ok=0
  for _ in $(seq 1 60); do
    docker exec "$pg" pg_isready -h 127.0.0.1 -p "$pgport" -U postgres -d hopefx >/dev/null 2>&1 \
      && docker exec "$rd" redis-cli -p "$rdport" ping >/dev/null 2>&1 && { ok=1; break; }
    sleep 2
  done
  if [ "$ok" != 1 ]; then echo "services did not become ready" > "$log"; echo UNMEASURED > "$OUT/logs/shard-$i.status"; return; fi
  local db="postgres:postgres@$pghost:$pgport/hopefx"  # pragma: allowlist secret
  docker run --rm --label "hopefx-local-ci=$RUN_ID" --network "$netarg" -v "$SRC:/src:ro" \
    -v "$OUT/coverage-data:/coverage-out" "${ci_env[@]}" \
    -e PGHOST="$pghost" -e PGPORT="$pgport" -e PGPASSWORD=postgres \
    -e "DATABASE_URL=postgresql+asyncpg://$db" -e "DB_URL=postgresql+asyncpg://$db" \
    -e "REDIS_URL=redis://$rdhost:$rdport/0" -e "HOPEFX_TEST_REDIS_URL=redis://$rdhost:$rdport/9" \
    -e "TEST_POSTGRES_URL=postgresql://$db" -e "SHARD=$i" -e "SHARDS=$SHARDS" \
    -e "COVERAGE_FILE=/work/coverage-data/.coverage.shard-$i" \
    "$TAG" bash -c '
      set -o pipefail
      cp -a /src/. /work/ && cd /work && mkdir -p coverage-data
      echo "== alembic upgrade head"
      DATABASE_URL="${DATABASE_URL/+asyncpg/+psycopg2}" alembic upgrade head || exit 10
      echo "== pytest shard $SHARD/$SHARDS"
      python -m pytest tests/ -p scripts.ci.shard_tests \
        --shard-count "$SHARDS" --shard-index "$SHARD" \
        --shard-manifest "coverage-data/shard-manifest-$SHARD.json" \
        -m "not slow and not e2e" --cov --cov-config=.coveragerc \
        --cov-report= --cov-fail-under=0 --asyncio-mode=auto --timeout=120 -q
      code=$?
      cp -a coverage-data/. /coverage-out/ 2>/dev/null
      exit $code' > "$log" 2>&1
  local code=$?
  if [ $code = 0 ]; then echo PASSED; elif [ $code = 10 ]; then echo "FAILED (alembic)"; else echo FAILED; fi > "$OUT/logs/shard-$i.status"
  docker rm -f "$pg" "$rd" >/dev/null 2>&1
  [ "$HOST_NET" = 1 ] || docker network rm "$net" >/dev/null 2>&1
}

if [ "$ONLY" = all ] || [ "$ONLY" = shards ]; then
  echo "== test shards ($PARALLEL at a time; each with its own postgres:16 + redis:7)"
  shards=$(seq 0 $((SHARDS - 1))); [ -n "$ONE_SHARD" ] && shards="$ONE_SHARD"
  running=0
  for i in $shards; do
    run_shard "$i" &
    running=$((running + 1))
    if [ "$running" -ge "$PARALLEL" ]; then wait -n; running=$((running - 1)); fi
  done
  wait
  for i in $shards; do record "test shard $i" "$(cat "$OUT/logs/shard-$i.status" 2>/dev/null || echo UNMEASURED)"; done

  if [ -z "$ONE_SHARD" ]; then
    # The coverage job: refuse unless every shard reported, then the 70% gate
    # and the per-package floors, exactly as ci.yml's coverage job.
    docker run --rm --label "hopefx-local-ci=$RUN_ID" -v "$SRC:/src:ro" -v "$OUT/coverage-data:/cov:ro" "$TAG" bash -c '
      cp -a /src/. /work/ && cd /work && mkdir -p coverage-data && cp -a /cov/. coverage-data/
      set -e
      python scripts/ci/shard_tests.py --shards '"$SHARDS"' --verify coverage-data
      coverage combine --rcfile=.coveragerc --keep coverage-data/
      coverage report --rcfile=.coveragerc --fail-under=70 | tail -3
      for spec in "risk/*:80" "execution/*:80" "kill_switch.py:80" "brokers/*:80" "compliance/*:80" "brain/*:70" "ml/*:70" "news/*:70" "core/*:80"; do
        coverage report --rcfile=.coveragerc --include="${spec%:*}" --fail-under="${spec##*:}" | tail -1
      done' > "$OUT/logs/coverage.log" 2>&1
    [ $? = 0 ] && record coverage PASSED || record coverage FAILED
  fi
fi

if [ "$ONLY" = all ] || [ "$ONLY" = gates ]; then
  echo "== gates"
  docker run --rm --label "hopefx-local-ci=$RUN_ID" -v "$SRC:/src:ro" -e ENVIRONMENT=testing -e ML_CI_MODE=true "$TAG" bash -c '
    cp -a /src/. /work/ && cd /work
    status=0
    gate() { name="$1"; shift; echo "### $name"; if "$@"; then echo "### $name: PASSED"; else echo "### $name: FAILED"; status=1; fi; }
    # pre-commit on the files this commit changes, as the CI pre-commit job:
    # against origin/main on a branch, against the parent commit on main.
    base="$(git merge-base origin/main HEAD 2>/dev/null || true)"
    [ -z "$base" ] || [ "$base" = "$(git rev-parse HEAD)" ] && base="$(git rev-parse HEAD~1)"
    gate pre-commit bash -c "git diff --name-only -z \"$base\"...HEAD | xargs -0 -r pre-commit run --show-diff-on-failure --files"
    gate gate-c-compose python scripts/ci/gate_c_docker_compose.py
    gate gate-d-quarantine python scripts/ci/gate_d_model_accuracy.py --ci-quarantine
    gate traceability python scripts/requirements_traceability.py --check
    gate correction-register python scripts/correction_register.py --check
    gate decision-reviews python scripts/adr.py --check
    gate doc-metrics python scripts/doc_metrics.py --check
    gate skill-claims python scripts/verify_skill_claims.py
    gate invariant-coverage python scripts/invariant_coverage.py
    gate flake8-bugbear flake8 api/ auth/ brokers/ cache/ celery_app.py config/ core/ data_feed/ execution/ kill_switch.py ml/ risk/ strategies/ utils/
    exit $status' > "$OUT/logs/gates.log" 2>&1
  while IFS= read -r line; do
    name="${line#\#\#\# }"; record "${name%%:*}" "${name##*: }"
  done < <(grep -E '^### .+: (PASSED|FAILED)$' "$OUT/logs/gates.log")
  grep -qE '^### .+: (PASSED|FAILED)$' "$OUT/logs/gates.log" || record gates UNMEASURED
fi

if [ "$FRONTEND" = 1 ]; then
  echo "== frontend"
  docker run --rm --label "hopefx-local-ci=$RUN_ID" -v "$SRC:/src:ro" -e CI=true "$TAG" bash -c '
    cp -a /src/. /work/ && cd /work
    status=0
    gate() { name="$1"; shift; echo "### $name"; if "$@"; then echo "### $name: PASSED"; else echo "### $name: FAILED"; status=1; fi; }
    gate frontend-typecheck bash -c "cd frontend && npm run typecheck"
    gate frontend-tests bash -c "cd frontend && npm test -- --run"
    gate frontend-build bash -c "cd frontend && npm run build"
    for r in colour drilldown emoji light_palette page_shell size; do gate "ratchet-$r" python "scripts/frontend_${r}_ratchet.py" --check; done
    exit $status' > "$OUT/logs/frontend.log" 2>&1
  while IFS= read -r line; do
    name="${line#\#\#\# }"; record "${name%%:*}" "${name##*: }"
  done < <(grep -E '^### .+: (PASSED|FAILED)$' "$OUT/logs/frontend.log")
fi

echo
echo "== summary for $SHORT (Python $PY)"
failed=0; unmeasured=0
while IFS= read -r k; do  # keys contain spaces ("test shard 0"): one key per line
  [ -n "$k" ] || continue
  v="${RESULT[$k]}"; printf '   %-22s %s\n' "$k" "$v"
  case "$v" in FAILED*) failed=1 ;; UNMEASURED*) unmeasured=1 ;; esac
done < <(printf '%s\n' "${!RESULT[@]}" | sort)
echo "   logs: ${OUT#$REPO/}/logs/"
[ "$failed" = 1 ] && exit 1
[ "$unmeasured" = 1 ] && exit 2
exit 0
