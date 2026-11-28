# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
"""Operational job execution.

Today this is the training job runner. It is a package rather than a module so
that later operational jobs — reconciliation cycles, dataset freezes, evidence
campaigns — have one reviewed home, and so `package_register.toml` can state its
boundary: `imports = []`. A job runner that imports the domain packages would be a
second, unaudited path into `ml` or `finance`; this one shells out to the same
script an operator would run.
"""

from ops.training_job_runner import (
    Job,
    JobSpec,
    create_job,
    get_job,
    list_jobs,
    reconcile_orphans,
    run_job,
    start_job_thread,
)

__all__ = [
    "Job",
    "JobSpec",
    "create_job",
    "get_job",
    "list_jobs",
    "reconcile_orphans",
    "run_job",
    "start_job_thread",
]
