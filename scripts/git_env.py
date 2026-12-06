#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
scripts/git_env.py
==================
One place that removes git's *repository-locating* environment before a child
process runs git (or pytest, which runs git) somewhere other than the repository
git was started in.

Why this exists
---------------
When git runs a hook it exports ``GIT_DIR`` and ``GIT_INDEX_FILE`` (and, for some
hooks, ``GIT_WORK_TREE``, ``GIT_PREFIX`` ...) so that the hook acts on the
repository that invoked it. A test that creates a throwaway repository in a
temporary directory and runs ``git init`` / ``git add -A`` / ``git commit`` there
inherits those variables, and ``GIT_DIR`` wins over ``cwd``: the commands act on
the REAL repository. Measured against a throwaway sandbox repo: ``git add -A``
from an empty directory replaced the sandbox's index with the new file, and
``git commit`` wrote a commit and a ``user.name`` to the sandbox. In the real
tree that is a worktree index emptied during a commit hook.

The list is taken from ``git rev-parse --local-env-vars``, which prints exactly
the variables that are repository-local, so it follows the installed git rather
than a hand-kept list; ``_FALLBACK`` is only for a machine with no usable git.

Deliberately NOT removed: identity (``GIT_AUTHOR_*``, ``GIT_COMMITTER_*``),
``GIT_EXEC_PATH`` and ``GIT_CEILING_DIRECTORIES`` — the last is a protection
against discovering a parent repository, so removing it would widen what git can
find, not narrow it.
"""

from __future__ import annotations

import os
import re
import subprocess  # nosec B404 — fixed argv, asks git for its own variable list
from collections.abc import Mapping, MutableMapping

#: Used only if ``git rev-parse --local-env-vars`` cannot be run. Equal to its
#: output on git 2.43.
_FALLBACK: tuple[str, ...] = (
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_CONFIG",
    "GIT_CONFIG_PARAMETERS",
    "GIT_CONFIG_COUNT",
    "GIT_OBJECT_DIRECTORY",
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_IMPLICIT_WORK_TREE",
    "GIT_GRAFT_FILE",
    "GIT_INDEX_FILE",
    "GIT_NO_REPLACE_OBJECTS",
    "GIT_REPLACE_REF_BASE",
    "GIT_PREFIX",
    "GIT_SHALLOW_FILE",
    "GIT_COMMON_DIR",
)

#: Redirect git but are not in ``--local-env-vars``.
_EXTRA: tuple[str, ...] = ("GIT_NAMESPACE", "GIT_QUARANTINE_PATH")

#: ``GIT_CONFIG_KEY_<n>`` / ``GIT_CONFIG_VALUE_<n>`` pair with ``GIT_CONFIG_COUNT``.
_CONFIG_PAIR = re.compile(r"^GIT_CONFIG_(KEY|VALUE)_\d+$")

_cached: tuple[str, ...] | None = None


def local_env_vars() -> tuple[str, ...]:
    """Names of the variables that point git at a particular repository."""
    global _cached
    if _cached is not None:
        return _cached
    names: set[str] = set(_FALLBACK)
    try:
        done = subprocess.run(  # nosec B603 B607 — fixed argv, no shell
            ["git", "rev-parse", "--local-env-vars"],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
            # Asked with a clean environment: the answer is a list of names and
            # must not depend on which repository the caller is inside.
            env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
        )
        if done.returncode == 0:
            names.update(line.strip() for line in done.stdout.splitlines() if line.strip().startswith("GIT_"))
    except (OSError, subprocess.SubprocessError):  # healer: ignore: no usable git: the fallback list stands
        pass
    names.update(_EXTRA)
    _cached = tuple(sorted(names))
    return _cached


def is_repo_local(name: str) -> bool:
    return name in local_env_vars() or bool(_CONFIG_PAIR.match(name))


def present_in(env: Mapping[str, str]) -> list[str]:
    """Repository-local git variables currently set in ``env``."""
    return sorted(k for k in env if is_repo_local(k))


def scrubbed_env(base: Mapping[str, str] | None = None, extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """A copy of ``base`` (default ``os.environ``) with no repository-local git variable."""
    source = os.environ if base is None else base
    env = {k: v for k, v in source.items() if not is_repo_local(k)}
    if extra:
        env.update(extra)
    return env


def scrub_os_environ(environ: MutableMapping[str, str] | None = None) -> list[str]:
    """Remove the variables from the live environment; return the names removed."""
    target = os.environ if environ is None else environ
    removed = present_in(target)
    for name in removed:
        del target[name]
    return removed
