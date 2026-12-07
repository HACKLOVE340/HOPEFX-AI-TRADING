#!/usr/bin/env bash
# HOPEFX-AI-TRADING — reproducible CPU AI environment (idempotent).
#
#   scripts/setup_ai_env.sh                 # base + perception models
#   scripts/setup_ai_env.sh --heavy         # also try torch (CPU) if disk allows
#
# Env: VENV (default ~/.venvs/hopefx312), PYTHON (default python3.12 or python3),
#      HOPEFX_MODEL_CACHE (default ~/.cache/hopefx-models).
#
# Everything comes from PyPI or GitHub release assets. Hugging Face, download.pytorch.org
# and ollama.com are NOT used. Weights land in the model cache, never in git, and are
# verified against the sha256 pins in ai/perception/weights.py.
set -euo pipefail

HEAVY=0
[[ "${1:-}" == "--heavy" ]] && HEAVY=1

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="${VENV:-$HOME/.venvs/hopefx312}"
PYTHON="${PYTHON:-$(command -v python3.12 || command -v python3)}"
PIP_FLAGS=(--no-cache-dir --disable-pip-version-check -q)

if [[ ! -x "$VENV/bin/python" ]]; then
  "$PYTHON" -m venv "$VENV"
fi
PY="$VENV/bin/python"
"$PY" -m pip install "${PIP_FLAGS[@]}" --upgrade pip

# requirements.txt minus the two packages that pull PyPI's CUDA torch (+~5 GB of
# nvidia-* wheels) on Linux. They come back only in --heavy, after torch-CPU.
REQ_TMP="$(mktemp)"
trap 'rm -f "$REQ_TMP"' EXIT
grep -vE '^(stable-baselines3|sentence-transformers)' "$ROOT/requirements.txt" >"$REQ_TMP"
"$PY" -m pip install "${PIP_FLAGS[@]}" -r "$REQ_TMP" -r "$ROOT/requirements-dev.txt"

# Packages the test suite imports that requirements.txt does not name.
"$PY" -m pip install "${PIP_FLAGS[@]}" -r "$ROOT/requirements-perception.txt"

# Pinned, hash-verified weights / datasets (ONNX + CSV; nothing is unpickled).
"$PY" "$ROOT/scripts/fetch_perception_weights.py"

if [[ "$HEAVY" == 1 ]]; then
  FREE_GB=$(df -Pk "$VENV" | awk 'NR==2 {print int($4/1048576)}')
  if (( FREE_GB < 12 )); then
    echo "heavy extras skipped: ${FREE_GB} GB free; PyPI's Linux torch is the CUDA build (~1 GB + ~5 GB nvidia wheels)"
    echo "and download.pytorch.org (the CPU index) is not reachable from this host."
  else
    "$PY" -m pip install "${PIP_FLAGS[@]}" torch stable-baselines3 sentence-transformers
  fi
fi

"$PY" - <<'PY'
from ai.perception.providers import available_providers
print("perception providers available:", [p.name for p in available_providers()])
PY
