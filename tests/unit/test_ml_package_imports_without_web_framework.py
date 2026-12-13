"""``import ml`` must not need the web framework.

``ml/__init__.py`` used to import ``api.error_details`` at module level, which ran
``api/__init__.py`` and pulled in the whole FastAPI app surface.  The stdlib-only
lineage tooling (``scripts/experiment_lineage.py``, run by the ``ML experiment
lineage`` workflow on a bare interpreter) therefore died with
``ModuleNotFoundError: No module named 'fastapi'``.  ``safe_error`` now comes
from its stdlib-only home, ``core.error_details`` (``api.error_details`` re-exports
the same function), so ``ml/__init__.py`` imports it at module level without
touching ``api`` — which ``tests/unit/test_exception_info_exposure.py`` requires.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

_BLOCK_FASTAPI = textwrap.dedent(
    """
    import sys
    # A None entry makes ``import fastapi`` / ``from fastapi import x`` raise ImportError.
    for _name in ("fastapi", "starlette"):
        sys.modules[_name] = None
    """
)


def _run(code: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", _BLOCK_FASTAPI + textwrap.dedent(code)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def test_ml_experiment_lineage_imports_without_fastapi() -> None:
    proc = _run(
        """
        import ml.experiment_lineage as m
        assert sys.modules["fastapi"] is None
        assert "api" not in sys.modules, "ml import executed api/__init__"
        print("ok", hasattr(m, "ExperimentStore"))
        """
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert proc.stdout.strip() == "ok True"


def test_lineage_script_help_runs_without_fastapi() -> None:
    proc = _run(
        """
        import runpy
        sys.argv = ["scripts/experiment_lineage.py", "--help"]
        try:
            runpy.run_path("scripts/experiment_lineage.py", run_name="__main__")
        except SystemExit as exc:
            assert exc.code in (0, None), exc.code
        print("ok")
        """
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert proc.stdout.strip().endswith("ok")


def test_rl_status_route_still_reports_a_safe_error() -> None:
    """The module-level helper still reports a safe error from the handler's except arm."""
    import asyncio
    from pathlib import Path
    from unittest import mock

    import ml

    router = ml.create_ml_router(mock.MagicMock())
    handler = next(r.endpoint for r in router.routes if getattr(r, "path", "").endswith("/rl/status"))
    with mock.patch.object(Path, "exists", side_effect=PermissionError("secret /etc/path")):
        out = asyncio.run(handler())
    assert out["status"] == "unavailable"
    assert out["error"].startswith("PermissionError [ref:")
    assert "secret" not in out["error"]
