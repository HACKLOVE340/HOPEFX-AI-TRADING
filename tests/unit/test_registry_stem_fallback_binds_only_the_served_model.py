# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A tracker name must not bind to a candidate that only shares its file stem.

``ModelRegistry.entry_for_model`` falls back to matching a tracker name against
artifact stems. Its docstring says that fallback is for the ACTIVE entry, but it
matched any entry. When the clean feature-set-2 candidate was registered as
``candidates/xgb_horizon5_clean_20261102/advanced_oos.pkl`` (state ``staging``),
the drift detector's ``advanced_oos`` tracker resolved to that candidate: it
then refused the served model's reference ("reference measured dc7454d8… but
the model serves 77ef685e…") and drift for the served model went unmeasured.
``core/startup_factories.py`` reads the same lookup to attribute a drift verdict
to an order's symbol, so the candidate's declared symbols would have been used
for a model that serves nothing.
"""

from __future__ import annotations

import json
from pathlib import Path

from ml.model_registry import ModelRegistry


def _registry(tmp_path: Path, versions: dict) -> ModelRegistry:
    path = tmp_path / "registry.json"
    path.write_text(json.dumps({"versions": versions, "active_version": None}))
    return ModelRegistry(registry_path=path)


def test_a_staging_candidate_is_not_bound_by_its_file_stem(tmp_path):
    registry = _registry(
        tmp_path,
        {
            "served_v3": {"file": "ml/saved_models/advanced_oos.dc7454d8b0ca.pkl", "state": "quarantined"},
            "clean_candidate": {
                "file": "ml/saved_models/candidates/run/advanced_oos.pkl",
                "state": "staging",
            },
        },
    )

    assert registry.entry_for_model("advanced_oos") is None


def test_the_active_entry_is_still_bound_by_its_file_stem(tmp_path):
    registry = _registry(
        tmp_path,
        {
            "candidate": {"file": "ml/saved_models/candidates/run/signal.pkl", "state": "staging"},
            "live": {"file": "ml/saved_models/signal.pkl", "state": "active"},
        },
    )

    entry = registry.entry_for_model("signal")

    assert entry is not None
    assert entry["file"] == "ml/saved_models/signal.pkl"


def test_an_exact_version_name_still_resolves_whatever_its_state(tmp_path):
    registry = _registry(
        tmp_path,
        {"clean_candidate": {"file": "ml/saved_models/candidates/run/advanced_oos.pkl", "state": "staging"}},
    )

    assert registry.entry_for_model("clean_candidate")["state"] == "staging"
