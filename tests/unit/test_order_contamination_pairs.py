"""Order contamination: a test must not fail because of which test ran before it.

Hosted run 47319785208 (2026-12-04) failed 19 tests in shards 2, 5, 6 and 7 on both
Python 3.11 and 3.12 that pass in isolation. Each pair below is a polluter and a
victim reproduced locally on 2026-12-04, run in that order in a fresh process —
the only faithful reproduction, because the defect is the state the first file
leaves in the process (or in the shared Redis) for the second.

Measured causes, one per pair:

* ``test_authority_ladder_routes.py`` boots the app in a MODULE-scoped
  ``TestClient``. Its lifespan shutdown closes the AI gateway's shared HTTP
  transport pool (``ai.gateway.adapters._HTTP_CLIENT_POOL``) for the rest of the
  process, so every later gateway call raised "AI provider HTTP transports are
  shutting down" and surfaced as ``ollama=adapter_error`` / HTTP 502; and its
  startup left ``app_state.db_session_factory`` bound to the database, so the
  calibration record and the device operation ledger became durable across
  tests and read back other tests' rows. The function-scoped restore fixtures
  in ``tests/conftest.py`` could not catch either: a module-scoped fixture is set
  up before them and torn down after them.
* ``test_broker_connectors.py::TestBrokerFactory::test_register_custom_broker``
  registered ``CustomBroker`` in the process-wide ``BrokerFactory._brokers`` and
  never removed it, so the hedge-orchestrator pin saw an adapter that accepts
  the hedge call.
* ``test_broker_order_state_and_serialisation.py::TestOHLCVStore`` pushed
  current-time XAUUSD H1 bars into the shared Redis (7-day TTL) and left them, so
  a later ``OHLCVStore`` read two foreign bars instead of its own five.

Each case asserts the victim passes AFTER its polluter. None changes an
assertion in a victim or a production limit.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]

PAIRS = {
    "lifespan_closes_gateway_pool_and_leaves_db_factory": (
        "tests/integration/test_authority_ladder_routes.py",
        [
            "tests/unit/test_gateway_egress_policy.py::test_local_prompt_never_reaches_environment_proxy",
            "tests/unit/test_brain_llm_runtime.py::TestCompleteAnthropicBranch",
            "tests/unit/test_every_ai_surface_routes_through_the_chain.py::test_end_to_end_over_http_to_a_local_model",
            "tests/unit/test_calibration_gaps.py",
            "tests/unit/test_devices_operative_api.py::test_the_ledger_says_that_its_rates_do_not_authorize_a_run",
        ],
    ),
    "custom_broker_stays_registered": (
        "tests/unit/test_broker_connectors.py::TestBrokerFactory::test_register_custom_broker",
        [
            "tests/unit/test_hedge_orchestrator_refuses_an_adapter_that_cannot_take_the_order.py"
            "::test_no_shipped_adapter_accepts_the_hedge_call",
        ],
    ),
    "ohlcv_bars_left_in_shared_redis": (
        "tests/unit/test_broker_order_state_and_serialisation.py::TestOHLCVStore",
        ["tests/unit/test_slippage_models.py::TestOHLCVStore"],
    ),
}


@pytest.mark.parametrize("name", sorted(PAIRS))
def test_the_victim_passes_after_its_polluter(name: str) -> None:
    polluter, victims = PAIRS[name]
    env = dict(os.environ)
    # The child must not append to this run's coverage data or junit file.
    for key in list(env):
        if key.startswith(("COV_CORE_", "COVERAGE_")):
            env.pop(key)
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        "-o",
        "addopts=",
        "-m",
        "not slow and not e2e",
        "--timeout=120",
        "-rf",
        polluter,
        *victims,
    ]
    result = subprocess.run(cmd, check=False, cwd=REPO, env=env, capture_output=True, text=True, timeout=600)
    tail = "\n".join(result.stdout.splitlines()[-25:])
    # The polluter must have run, or the pair proves nothing.
    assert " passed" in tail, f"nothing ran:\n{tail}\n{result.stderr[-2000:]}"
    assert result.returncode == 0, f"{name}: a victim failed after its polluter:\n{tail}"
