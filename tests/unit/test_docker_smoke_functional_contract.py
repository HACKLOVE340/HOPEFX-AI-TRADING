"""Regressions for the Docker smoke job's functional assertions."""

import json
import subprocess
import sys
from pathlib import Path

import pytest


WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/docker-smoke.yml"


def _section(start: str, end: str) -> str:
    text = WORKFLOW.read_text(encoding="utf-8")
    return text.split(start, 1)[1].split(end, 1)[0]


def test_login_response_is_not_printed():
    login = _section("# ── 4. Login", "# ── 5. Authenticated profile")
    assert "login response body withheld" in login
    assert "body: ${BODY" not in login
    assert 'echo "$BODY" | python3' in login  # still parses the token


@pytest.mark.parametrize(
    ("body", "expected_returncode"),
    [
        ({"phase2_ready": False, "phase3_ready": False}, 0),
        ({"phase2_ready": True, "phase3_ready": True}, 0),
        ({"error": "Gate unavailable", "phase2_ready": False, "phase3_ready": False}, 1),
        ({"phase2_ready": False}, 1),
        ({"phase2_ready": "false", "phase3_ready": False}, 1),
    ],
)
def test_paper_gate_smoke_rejects_unavailable_or_invalid_status(body, expected_returncode):
    gate = _section("# ── 6. Paper-trading gate", "# ── 7. Signals endpoint")
    script = gate.split('echo "$BODY" | python3 -c "\n', 1)[1].split('\n          " || FAIL=1', 1)[0]
    # YAML's block indentation is stripped before the shell executes it.
    script = "\n".join(line.removeprefix("          ") for line in script.splitlines())
    script = script.replace('\\"', '"')  # shell unescapes quotes inside -c
    result = subprocess.run(
        [sys.executable, "-c", script], input=json.dumps(body), text=True, capture_output=True, check=False
    )
    assert result.returncode == expected_returncode, result.stderr
