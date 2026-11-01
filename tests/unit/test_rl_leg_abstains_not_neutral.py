"""The RL leg of the hybrid ensemble never votes 0.5 for an action it has no view on.

A HOLD carries no directional view, and an action outside the 3-action contract
is no view at all. Both must abstain (``None``) so the ensemble drops the leg.
Mapping them to 0.5 let a neutral placeholder count as a measured probability.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest import mock

import numpy as np
import pytest

from ml.advanced_predictor import HybridEnsemblePredictor


def _predictor_with_rl(action: int) -> tuple[HybridEnsemblePredictor, SimpleNamespace]:
    predictor = HybridEnsemblePredictor.__new__(HybridEnsemblePredictor)
    predictor._has_rl = True
    agent = SimpleNamespace(predict=lambda obs: (action, 0.9))
    return predictor, agent


@pytest.mark.parametrize(
    ("action", "expected"),
    [(1, 0.8), (2, 0.2)],
)
def test_directional_actions_map_to_their_probability(action, expected):
    predictor, agent = _predictor_with_rl(action)
    with mock.patch("ml.rl_agent.get_rl_agent", return_value=agent):
        assert predictor._rl_predict(np.zeros(38)) == pytest.approx(expected)


def test_hold_abstains_instead_of_voting_neutral():
    predictor, agent = _predictor_with_rl(0)
    with mock.patch("ml.rl_agent.get_rl_agent", return_value=agent):
        assert predictor._rl_predict(np.zeros(38)) is None


@pytest.mark.parametrize("action", [3, 7, -1])
def test_unknown_action_abstains_instead_of_voting_neutral(action):
    predictor, agent = _predictor_with_rl(action)
    with mock.patch("ml.rl_agent.get_rl_agent", return_value=agent):
        assert predictor._rl_predict(np.zeros(38)) is None


def test_missing_agent_abstains():
    predictor = HybridEnsemblePredictor.__new__(HybridEnsemblePredictor)
    predictor._has_rl = True
    with mock.patch("ml.rl_agent.get_rl_agent", return_value=None):
        assert predictor._rl_predict(np.zeros(38)) is None
