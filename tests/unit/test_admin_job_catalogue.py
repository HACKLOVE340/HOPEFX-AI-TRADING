"""The institutional job catalogue: read-only / measure / verify jobs only.

Every job added here is a constant argv from the fixed table: a script that
reads the repository and prints a verdict. None may write tracked files
(``--write``, ``--sync``, ``--adopt``, ``--generate``), reach a database, a
broker or the network, or pass an environment variable through the scrub.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from api import admin_jobs
from api.admin_jobs import JOBS, REPO_ROOT, build_argv, child_env

# job id -> exact argv tail (after the interpreter), as the table must say.
_NEW: dict[str, tuple[str, ...]] = {
    "statistical_evidence": ("scripts/statistical_evidence_report.py",),
    "component_skill_check": ("scripts/measure_component_skill.py", "--check"),
    "experiment_lineage_check": ("scripts/experiment_lineage.py", "check"),
    "ai_domain_check": ("scripts/ai_domain_capabilities.py", "--check"),
    "ai_crosswalk_check": ("scripts/ai_capability_crosswalk.py", "--check"),
    "correction_register_check": ("scripts/correction_register.py", "--check"),
    "gate_evidence_check": ("scripts/gate_evidence.py", "--check"),
    "aos_conformance_check": ("scripts/aos_conformance.py", "--check"),
    "spatial_capabilities_check": ("scripts/spatial_capabilities.py", "--check"),
    "local_ci_verify": ("scripts/local_ci.py", "--verify"),
}
_FORBIDDEN_FLAGS = {"--write", "--sync", "--adopt", "--generate", "--apply", "--out", "--setup", "--install-hook"}


@pytest.mark.parametrize("job_id", sorted(_NEW))
def test_argv_is_exactly_what_the_table_says(job_id):
    job = JOBS[job_id]
    expected = [sys.executable, *[str(REPO_ROOT / _NEW[job_id][0]), *_NEW[job_id][1:]]]
    options = {name: next(iter(vals)) for name, vals in job.option_argv.items()}
    assert build_argv(job, options) == expected
    assert build_argv(job, None) == expected  # the default is the same constant argv
    assert Path(expected[1]).is_file()
    assert not (set(expected) & _FORBIDDEN_FLAGS)


@pytest.mark.parametrize("job_id", sorted(_NEW))
def test_no_user_string_reaches_argv(job_id):
    from fastapi import HTTPException

    job = JOBS[job_id]
    for payload in ({"x": "; rm -rf /"}, {"mode": "--write"}, {"mode": "check --write"}, {"mode": "../../etc/passwd"}):
        with pytest.raises(HTTPException) as exc:
            build_argv(job, payload)
        assert exc.value.status_code == 422
    # every value an option could ever add is a constant already in the table
    for vals in job.option_argv.values():
        for frag in vals.values():
            assert not (set(frag) & _FORBIDDEN_FLAGS)


def test_new_jobs_pass_nothing_through_the_scrub(monkeypatch):
    scheme = "postgresql" + "://"
    monkeypatch.setenv("DATABASE_URL", scheme + "user:pw@host/db")
    monkeypatch.setenv("HTTPS_PROXY", "proxy.invalid:3128")
    for job_id in _NEW:
        assert JOBS[job_id].extra_env_passthrough == ()
        env = child_env(JOBS[job_id])
        assert "DATABASE_URL" not in env and "HTTPS_PROXY" not in env
    assert sorted(j for j in JOBS if JOBS[j].extra_env_passthrough) == ["audio_retention_purge", "learning_resolve"]


def test_new_jobs_have_a_bounded_timeout_and_are_listed():
    for job_id in _NEW:
        assert 0 < JOBS[job_id].timeout_s <= 900
        assert JOBS[job_id].title and JOBS[job_id].description
    assert len(admin_jobs.JOBS) == 8 + len(_NEW)  # + audio_retention_purge (2026-11-30)
