"""Causal-inference toolkit (domain 19): graphs, effect estimates, refutation.

Vocabulary note: ``ml/causal_ensemble.py`` uses "causal" in the *temporal* sense
(no feature may be observed after ``decision_time``). This package is about
*interventional* causal inference on a declared DAG. It is research tooling only;
nothing here is wired into signal generation, sizing or order routing.

Every number produced here is an **estimate** conditional on stated assumptions
(the graph, the adjustment set, no unmeasured confounding), never a fact.
"""

from ai.causal.estimate import (
    CausalEstimate,
    bootstrap_ci,
    estimate_ate_ipw,
    estimate_ate_regression,
    fit_logistic,
    naive_difference,
)
from ai.causal.graph import (
    AdjustmentRefused,
    BackdoorResult,
    CausalGraph,
    GraphCycleError,
)
from ai.causal.refute import (
    RefutationResult,
    e_value,
    refute_data_subset,
    refute_placebo_treatment,
    refute_random_common_cause,
)

__all__ = [
    "AdjustmentRefused",
    "BackdoorResult",
    "CausalEstimate",
    "CausalGraph",
    "GraphCycleError",
    "RefutationResult",
    "bootstrap_ci",
    "e_value",
    "estimate_ate_ipw",
    "estimate_ate_regression",
    "fit_logistic",
    "naive_difference",
    "refute_data_subset",
    "refute_placebo_treatment",
    "refute_random_common_cause",
]
