#!/usr/bin/env bash
# Rebuild the test interpreter outside the repository. Kept as a tracked file because the sandbox
# does not persist /home/user/venvs: two verification passes this week died on `No module named
# pytest`, and the recipe has three traps that are not obvious from `requirements-dev.txt`:
#   1. `requirements-dev.txt` contains `-r requirements.txt`, resolved RELATIVE TO THE INCLUDING
#      FILE, so the filtered copies must be created at the repo ROOT, not in a scratch directory.
#   2. `quickfix` and `ed25519-blake2b` are sdist-only and need Python.h, which this box lacks.
#      They are filtered OUT, which makes every test importing them UNMEASURED rather than green.
#   3. `hdwallet` pulls ed25519-blake2b transitively and `api/billing.py` only mentions it in a
#      comment, so it goes too. `--prefer-binary` because building the rest from sdists stalls.
set -u
cd /home/user/HOPEFX-AI-TRADING
L=venv_rebuild.log
: > "$L"
mkdir -p /home/user/venvs
/usr/bin/python3 -m venv /home/user/venvs/hopefx || { echo "VENV_CREATE_FAILED" >> "$L"; exit 1; }
V=/home/user/venvs/hopefx/bin
grep -viE '^[[:space:]]*(quickfix|ed25519[-_]blake2b|hdwallet)[ =<>!]' requirements.txt > requirements.txt.tmp
sed 's|^-r requirements\.txt$|-r requirements.txt.tmp|' requirements-dev.txt > requirements-dev.txt.tmp
"$V/pip" install -q --upgrade pip setuptools wheel >> "$L" 2>&1; echo "TOOLS_RC=$?" >> "$L"
"$V/pip" install -q --prefer-binary -r requirements.txt.tmp >> "$L" 2>&1; echo "MAIN_RC=$?" >> "$L"
"$V/pip" install -q --prefer-binary -r requirements-dev.txt.tmp >> "$L" 2>&1; echo "DEV_RC=$?" >> "$L"
"$V/python" -c "import fastapi,pytest,sqlalchemy,httpx,starlette,anyio,redis,coverage,pytest_asyncio,pytest_cov,pytest_timeout;print('IMPORTS_OK')" >> "$L" 2>&1
echo "DONE_RC=$?" >> "$L"
