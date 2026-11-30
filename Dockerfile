# ─────────────────────────────────────────────────────────────────────────────
# Stage 1 — Build the React frontend
# ─────────────────────────────────────────────────────────────────────────────
FROM node:20-alpine AS frontend-builder

WORKDIR /build/frontend

# Install deps first (layer-cached unless package.json changes)
COPY frontend/package.json frontend/package-lock.json ./
# `--legacy-peer-deps` is a WORKAROUND for an npm crash, not a preference.
#
# npm's arborist loads the OPTIONAL peer sets of packages named in the lockfile
# even for `ci`, which resolves nothing and should need no registry at all. On
# 2026-09-18 that walk reached `@vitest/browser-playwright@5.0.1` — an optional
# peer of the locked `vitest@4.1.11` — which peers on `vitest@*`, resolving to
# the newly published vitest 5, whose own `@vitejs/devtools-*@^0.7.5` peers sent
# it into a recursion that dereferences null:
#
#     npm error Cannot read properties of null (reading 'edgesOut')
#     at #loadPeerSet (@npmcli/arborist/lib/arborist/build-ideal-tree.js:1289)
#
# Reproduced on npm 10.9.7 and on npm 10.8.2 — the version node:20-alpine above
# ships — so this stage could not build at all, and nothing in this repository
# had changed. The lockfile is sound: with this flag `npm ci` installs 738
# packages at 0 version mismatches and 0 packages absent from the lock, which is
# exactly the locked tree.
#
# Remove the flag once npm ships the fix, and let
# tests/unit/test_frontend_lockfile_installs_cleanly.py prove it is safe to.
RUN npm ci --legacy-peer-deps

# Frontend base URLs. Vite inlines VITE_* at build time, so these have to be
# present here — setting them in .env only affects the running container, which
# never sees them. `.env.example` documented VITE_API_URL / VITE_WS_URL as the
# way to point the UI at a separate API domain, but nothing passed them into
# this stage, so setting them had no effect at all.
#
# Left empty they stay empty, and lib/utils.ts treats empty as "not configured"
# and falls back to same-origin — which is what the bundled deployment wants.
ARG VITE_API_URL=""
ARG VITE_WS_URL=""
ARG VITE_NUCLEAR_WS_URL=""
ENV VITE_API_URL=$VITE_API_URL \
    VITE_WS_URL=$VITE_WS_URL \
    VITE_NUCLEAR_WS_URL=$VITE_NUCLEAR_WS_URL

# Copy source and build — output lands in /build/static (vite outDir: '../static')
COPY frontend/ ./

# The presence character (Rose, CC0 VRM, ADR 0066) is not committed: 2.4 MB is
# over the large-file limit, and frontend/public/presence/rose.vrm is gitignored.
# Owner approval 2026-11-30: fetch it here, after the source copy and before the
# build, so Vite copies it into the bundle. The script writes nothing unless the
# bytes match its sha256 pin and exits 1 otherwise; `test -s` then proves the
# file is there. No fallback: a failed fetch fails the image build.
# tests/unit/test_dockerfile_fetches_the_presence_character.py holds this.
RUN apk add --no-cache python3
COPY scripts/fetch_presence_character.py /build/scripts/fetch_presence_character.py
RUN python3 /build/scripts/fetch_presence_character.py && test -s /build/frontend/public/presence/rose.vrm

RUN npm run build


# ─────────────────────────────────────────────────────────────────────────────
# Stage 2 — Python runtime
# ─────────────────────────────────────────────────────────────────────────────
FROM python:3.12-slim

WORKDIR /app

# System deps:
#   gcc/g++         — compile C-extension wheels (e.g. quickfix, psycopg2)
#   libquickfix-dev — FIX protocol C-extension
#   libpq-dev       — psycopg2 PostgreSQL driver
#   curl            — HEALTHCHECK
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    g++ \
    libquickfix-dev \
    libpq-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies from requirements.lock, the pin set pip-audit and
# Trivy certify (owner decision 2026-11-30). requirements.txt holds ranges, so
# installing it gave whatever PyPI resolved on build day.
#
# The lock is compiled on Linux, so it pins the CUDA build of torch plus ~5 GB of
# nvidia-*/cuda-*/triton wheels. This container runs on CPU-only VPS hosts, so
# LOCK_GPU_ONLY drops exactly those lines and torch comes from the CPU index at
# the lock's own version. Two nvidia-* lines stay: nvidia-ml-py (a CPU-safe
# library) and nvidia-nccl-cu13, which xgboost's Linux wheel requires.
# pip-compile leaves setuptools out of the lock as "unsafe", python:3.12-slim
# does not ship it, and ccxt, tensorboard and torch require it, so it is pinned
# to the CI lock's version (IMAGE_SETUPTOOLS; the test keeps the two equal).
# `--no-deps` means nothing is resolved here; `pip check` proves the result is
# consistent. tests/unit/test_image_installs_the_audited_lock.py pins the filter.
ARG IMAGE_SETUPTOOLS=84.2.1
ARG LOCK_GPU_ONLY='^(torch|triton|cuda-(bindings|pathfinder|toolkit)|nvidia-(cublas|cuda-[a-z]+|cudnn-cu13|cufft|cufile|cusolver|cusparse|cusparselt-cu13|nvjitlink|nvshmem-cu13|nvtx))=='
COPY requirements-cpu.txt requirements.lock ./
RUN TORCH_VERSION="$(sed -n 's/^torch==\([^ ;]*\).*/\1/p' requirements.lock)" \
    && test -n "$TORCH_VERSION" \
    && pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu "torch==${TORCH_VERSION}" \
    && grep -vE "$LOCK_GPU_ONLY" requirements.lock > /tmp/requirements.image.txt \
    && pip install --no-cache-dir --no-deps -r /tmp/requirements.image.txt "setuptools==${IMAGE_SETUPTOOLS}" \
    && pip check \
    && rm -f /tmp/requirements.image.txt \
    # Verify critical runtime deps are present — fail the build if missing
    && python -c "import uvicorn; import aiohttp; print('uvicorn', uvicorn.__version__, '| aiohttp', aiohttp.__version__)"

# Copy application source
COPY . .

# Copy the compiled frontend bundle from stage 1
COPY --from=frontend-builder /build/static ./static
# The owner's presence world page (api/presence_world_page.py) loads three@0.186.1;
# its service worker answers those imports from this local copy, never from unpkg.
COPY --from=frontend-builder /build/frontend/node_modules/three/build ./frontend/node_modules/three/build
COPY --from=frontend-builder /build/frontend/node_modules/three/examples/jsm ./frontend/node_modules/three/examples/jsm

# Create runtime directories and a non-root user
RUN mkdir -p logs data credentials state fix_store fix_logs \
    && useradd -m -u 1001 hopefx \
    && chown -R hopefx:hopefx /app \
    && chmod +x scripts/preflight.sh

# Drop root before the process starts
USER hopefx

EXPOSE 8000

ENV PYTHONUNBUFFERED=1
ENV APP_ENV=production
ENV API_PORT=8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD curl -f http://localhost:${API_PORT}/api/health/live || exit 1

# Run pre-flight checks then start the API server.
# Set SKIP_TESTS=true or SKIP_MIGRATIONS=true in .env to speed up restarts.
CMD ["bash", "-c", "scripts/preflight.sh && python app.py"]
