"""The image must carry Rose, fetched and sha256-verified in the frontend build stage.

Owner approval 2026-11-30: ``rose.vrm`` is not committed (2.4 MB, over the
large-file limit), so without a build step the deployed presence silently falls
back to the built-in figure. This reads the Dockerfile rather than trusting a
comment: the step must be in the ``frontend-builder`` stage, after the frontend
source is copied (``COPY frontend/`` would otherwise be free to overwrite it)
and before ``npm run build`` (Vite copies ``public/`` into the bundle then), and
it must not swallow a failure.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCKERFILE = ROOT / "Dockerfile"
SCRIPT = "scripts/fetch_presence_character.py"


def _frontend_stage() -> list[str]:
    lines = DOCKERFILE.read_text(encoding="utf-8").splitlines()
    start = next(i for i, ln in enumerate(lines) if re.match(r"^FROM\s+\S+\s+AS\s+frontend-builder\b", ln, re.I))
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("FROM ")), len(lines))
    # Instructions only; comments cannot satisfy the rule.
    return [ln.strip() for ln in lines[start:end] if ln.strip() and not ln.strip().startswith("#")]


def _index(stage: list[str], pred) -> int:
    hits = [i for i, ln in enumerate(stage) if pred(ln)]
    assert hits, "instruction not found in the frontend-builder stage"
    return hits[0]


def test_the_fetch_runs_in_the_frontend_stage_between_copy_and_build():
    stage = _frontend_stage()
    copy_src = _index(stage, lambda ln: ln.startswith("COPY frontend/ "))
    fetch = _index(stage, lambda ln: ln.startswith("RUN") and SCRIPT in ln)
    build = _index(stage, lambda ln: ln.startswith("RUN") and "npm run build" in ln)
    assert copy_src < fetch < build


def test_the_script_is_copied_into_the_stage_where_it_resolves_its_destination():
    # The script writes to <its parent's parent>/frontend/public/presence/rose.vrm,
    # and the stage's WORKDIR is /build/frontend, so it must live at /build/scripts/.
    stage = _frontend_stage()
    assert any(re.match(rf"^COPY\s+{re.escape(SCRIPT)}\s+/build/{re.escape(SCRIPT)}$", ln) for ln in stage)


def test_a_failed_fetch_fails_the_build():
    stage = _frontend_stage()
    fetch = next(ln for ln in stage if ln.startswith("RUN") and SCRIPT in ln)
    for swallow in ("|| true", "|| :", "|| exit 0", "; true", "set +e"):
        assert swallow not in fetch, f"the fetch step swallows failure with {swallow!r}"
    # And the result is checked, not assumed.
    assert "test -s" in fetch and "public/presence/rose.vrm" in fetch


def test_the_script_itself_exits_nonzero_on_a_mismatch(monkeypatch, capsys):
    import importlib.util

    spec = importlib.util.spec_from_file_location("fetch_presence_character", ROOT / SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(__import__("sys").modules, spec.name, mod)  # dataclasses resolve their module
    spec.loader.exec_module(mod)

    def bad(*_a, **_k):
        raise mod.PinMismatch("wrong bytes")

    monkeypatch.setattr(mod, "fetch", bad)
    assert mod.main() == 1
