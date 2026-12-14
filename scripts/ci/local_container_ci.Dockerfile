# Dependency image for scripts/ci/local_container_ci.sh.
#
# It holds only what CI installs before it checks out the code: the Python
# interpreter, requirements-ci.lock.txt (with hashes, as CI installs it), git,
# ripgrep, a PostgreSQL 16 client that matches the postgres:16 service, and
# Node 20. The source is NOT copied in: the runner mounts a fresh clone of the
# commit under test at run time, so one image serves every commit with the same
# lockfile and nothing from the developer's working tree (a .env, a venv,
# node_modules, a local database) can reach the tests.
ARG PYTHON_VERSION=3.12
FROM python:${PYTHON_VERSION}-slim

ENV DEBIAN_FRONTEND=noninteractive \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONDONTWRITEBYTECODE=1

# git, ripgrep (CI installs it for the source-scanning tests), build tools for
# any wheel without a binary, and the PGDG repository so pg_dump is version 16:
# a newer pg_dump writes `SET transaction_timeout`, which a 16 server refuses.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates curl gnupg git ripgrep build-essential \
 && install -d /usr/share/keyrings \
 && curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc \
      | gpg --dearmor -o /usr/share/keyrings/pgdg.gpg \
 && . /etc/os-release \
 && echo "deb [signed-by=/usr/share/keyrings/pgdg.gpg] https://apt.postgresql.org/pub/repos/apt ${VERSION_CODENAME}-pgdg main" \
      > /etc/apt/sources.list.d/pgdg.list \
 && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
 && apt-get install -y --no-install-recommends postgresql-client-16 nodejs \
 && rm -rf /var/lib/apt/lists/*

COPY requirements-ci.lock.txt /tmp/requirements-ci.lock.txt
RUN python -m pip install --upgrade pip \
 && pip install --require-hashes -r /tmp/requirements-ci.lock.txt \
 && pip install "pre-commit>=4,<5" \
      "flake8>=7.0.0,<8.0.0" "flake8-bugbear>=24.0.0,<25.0.0"

# git refuses a repository owned by another uid (the mounted clone).
RUN git config --system --add safe.directory '*'

WORKDIR /work
