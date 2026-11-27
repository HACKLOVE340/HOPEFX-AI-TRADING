"""The pinned owner account (ADR 0062 item 6, ADR 0065 section 2, directive 35).

Self-approval and clearing the terminal kill switch belong to ONE named account,
pinned in protected configuration: not a request field, not an admin-editable
database row, not an environment variable. Unset means nobody: the code must never
fall back to the first or the only superadmin. The repository carries no value;
the owner writes `Hopefx` (UNVERIFIED as a subject id) on the deployment host.
"""

from __future__ import annotations

import ast
import os
from pathlib import Path

import pytest

from security import owner_account as oa


@pytest.fixture(autouse=True)
def _pins_are_owned_by_whoever_runs_the_test(monkeypatch):
    """Production requires root; the test files belong to the user running pytest."""
    monkeypatch.setattr(oa, "_REQUIRED_UID", os.geteuid())


def _pin(tmp_path: Path, text: str, mode: int = 0o600) -> Path:
    path = tmp_path / "owner_account"
    path.write_text(text)
    path.chmod(mode)
    return path


def test_unset_means_nobody_not_any_superadmin(tmp_path):
    missing = tmp_path / "absent"
    assert oa.pinned_owner_subject(missing) is None
    for subject in ("Hopefx", "superadmin", "admin", "", None):
        assert oa.is_pinned_owner(subject, path=missing) is False


def test_only_the_exact_pinned_subject_matches(tmp_path):
    path = _pin(tmp_path, "Hopefx\n")
    assert oa.pinned_owner_subject(path) == "Hopefx"
    assert oa.is_pinned_owner("Hopefx", path=path) is True
    for other in ("hopefx", "HOPEFX", "Hopefx ", " Hopefx", "Hopefx2", "", None):
        assert oa.is_pinned_owner(other, path=path) is False


@pytest.mark.parametrize("text", ["", "   \n", "two words", "a\nb", "x" * 300])
def test_a_malformed_pin_fails_closed(tmp_path, text):
    path = _pin(tmp_path, text)
    assert oa.pinned_owner_subject(path) is None
    assert oa.is_pinned_owner("two", path=path) is False


@pytest.mark.skipif(os.name != "posix", reason="file modes are POSIX")
def test_a_pin_others_can_write_fails_closed(tmp_path):
    path = _pin(tmp_path, "Hopefx", mode=0o666)
    assert oa.pinned_owner_subject(path) is None


def test_the_location_is_fixed_in_code_and_nothing_reads_the_environment():
    source = Path(oa.__file__).read_text()
    tree = ast.parse(source)
    names = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)} | {
        n.id for n in ast.walk(tree) if isinstance(n, ast.Name)
    }
    assert "environ" not in names and "getenv" not in names
    assert str(oa.OWNER_ACCOUNT_FILE) == "/etc/hopefx/owner_account"
    assert "Hopefx" not in source, "the repository must carry no owner value, not even as a default"


@pytest.mark.skipif(os.name != "posix" or os.geteuid() != 0, reason="needs root to chown the pin")
def test_a_pin_not_owned_by_root_fails_closed(tmp_path):
    path = _pin(tmp_path, "Hopefx")
    os.chown(path, 65534, 65534)
    assert oa.pinned_owner_subject(path) is None
