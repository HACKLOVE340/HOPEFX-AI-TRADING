"""Large modules get their own, longer coverage budget (owner decision 2026-11-30).

``auth/service.py`` pairs with 36 focused test files. Measured alone, they take
about 290 s and give 82.67%, but the gate capped every module at 180 s, so it
timed out and produced no number at all. The owner chose a named list of large
modules with a budget of up to 600 s. The 80% floor stays, nothing is skipped,
and every other module keeps the 180 s cap.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _gate():
    spec = importlib.util.spec_from_file_location("pre_commit_coverage", ROOT / "scripts" / "pre_commit_coverage.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["pre_commit_coverage"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_auth_service_gets_the_long_budget():
    g = _gate()
    assert g._module_timeout(Path("auth/service.py"), 36) == 600


def test_router_registry_gets_the_long_budget():
    # core/router_registry.py pairs with 23 test files and timed out at 180 s
    # (2026-12-01), the same defect as auth/service.py, under the same decision.
    g = _gate()
    assert g._module_timeout(Path("core/router_registry.py"), 23) == 600


def test_the_long_budget_never_exceeds_600_seconds():
    g = _gate()
    assert max(g._module_timeout(Path(m), 10_000) for m in g.LARGE_MODULES) <= 600


def test_every_other_module_keeps_the_180_second_cap():
    g = _gate()
    assert g._module_timeout(Path("ml/benchmark/harness.py"), 10_000) == 180
    assert g._module_timeout(Path("execution/oms.py"), 50) == 180


def test_the_modules_the_owner_added_on_2026_12_06_get_the_long_budget():
    # Hosted CI, 2026-12-06: this file still asserted risk/manager.py was capped
    # at 180 s after the owner approved it, auth/jwt.py and
    # brokers/paper_trading.py for the long budget (each timed out at 180 s
    # with its floor still enforced). The stale line failed shard 4.
    g = _gate()
    for module in ("risk/manager.py", "auth/jwt.py", "brokers/paper_trading.py"):
        assert module in g.LARGE_MODULES
        assert g._module_timeout(Path(module), 50) == 600


def test_a_small_pairing_keeps_the_base_budget():
    g = _gate()
    assert g._module_timeout(Path("ml/benchmark/harness.py"), 2) == g._MODULE_TIMEOUT_SECONDS


def test_the_floor_is_unchanged():
    assert _gate()._THRESHOLD == 80


def test_the_run_uses_the_module_budget():
    src = (ROOT / "scripts" / "pre_commit_coverage.py").read_text()
    assert "timeout=_module_timeout(module_path, len(test_paths))" in src


def test_community_chat_gets_the_long_budget():
    # 2026-12-07: api/community_chat.py pairs with 10 test files (a 100 s budget)
    # and measured 96 s for 85% alone; the commit before this one timed out with
    # its floor still enforced. Added at the coordinator's request in the third
    # independent review of PR #438. The 80% floor is unchanged.
    g = _gate()
    assert "api/community_chat.py" in g.LARGE_MODULES
    assert g._module_timeout(Path("api/community_chat.py"), 10) == 600


def test_the_superadmin_router_package_gets_the_long_budget():
    # 2026-12-14: api/superadmin/__init__.py pairs with 76 test files and timed
    # out at 180 s in PR #448's hosted pre-commit job, so no number was produced.
    # Added at the coordinator's request; the 80% floor is unchanged.
    g = _gate()
    assert "api/superadmin/__init__.py" in g.LARGE_MODULES
    assert g._module_timeout(Path("api/superadmin/__init__.py"), 76) == 600


def test_app_py_gets_the_long_budget():
    # 2026-12-17: app.py pairs with 308 test files and timed out at 180 s in the
    # hosted pre-commit job twice on PR #529 (and on main's d52f00b1), so no
    # commit touching it could get a number. The 80% floor is unchanged.
    g = _gate()
    assert "app.py" in g.LARGE_MODULES
    assert g._module_timeout(Path("app.py"), 308) == 600
