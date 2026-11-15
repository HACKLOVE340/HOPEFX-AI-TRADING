# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""SEC-ROTATE closes from a record a probe can read, and reopens if one is needed.

The runbook's original close condition was "write the rotation into
MASTER_OUTSTANDING.md with the date, the credential, the location and the
verification". That is a record a person can read and a probe cannot, so the entry
could only ever be closed by an editor asserting it — which is the same defect as
a credential nobody checked, one step later.

`docs/security/CREDENTIAL_ROTATIONS.toml` is the same facts in a form the probe
reads. These cases pin the four ways it must fail:

* a credential missing from the record,
* a field left blank,
* a rotation dated in the future,
* a live-looking token still in the tree.

The last one outranks the others: a record claiming the values are gone while one
is still there is a live exposure, so the probe reports OPEN, not "documentation
gap".
"""

from __future__ import annotations

import importlib.util
import pathlib
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]


def _register_module():
    name = "correction_register_under_test"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / "correction_register.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def register():
    return _register_module()


RECORD = """
schema_version = 1

[[credential]]
id = "superadmin"
what = "The superadmin credential"
rotated_on = "{superadmin_date}"
location = "The deployment environment"
refusal_evidence = "the old value no longer authenticates"
repository_check = "no live value in the tree or history"

[[credential]]
id = "vercel_token"
what = "A Vercel token"
rotated_on = "2026-11-04"
location = "Chat transcript only"
refusal_evidence = "deleted in the vendor console"
repository_check = "no vck_-shaped value anywhere"
"""


def _tree(tmp_path: pathlib.Path, superadmin_date: str = "2026-11-04", **overrides: object) -> pathlib.Path:
    """A stand-in repository root with a rotation record and nothing else."""
    (tmp_path / "docs" / "security").mkdir(parents=True)
    text = RECORD.format(superadmin_date=superadmin_date)
    for _key, value in overrides.items():
        text = text.replace(value[0], value[1])  # type: ignore[index]
    (tmp_path / "docs" / "security" / "CREDENTIAL_ROTATIONS.toml").write_text(text, encoding="utf-8")
    return tmp_path


# --------------------------------------------------------------------------
# The real record
# --------------------------------------------------------------------------


def test_the_record_names_both_credentials(register):
    ids = [entry.get("id") for entry in register._rotation_entries()]

    assert ids == ["superadmin", "vercel_token"]


def test_the_probe_closes_the_finding_on_this_tree(register):
    status, measured = register._p_sec_rotate()()

    assert status == register.FIXED
    assert "CREDENTIAL_ROTATIONS.toml" in measured


def test_the_runbook_names_the_record_it_asks_for():
    """A runbook that asks for a record it does not name leaves the next reader guessing."""
    runbook = (REPO / "docs" / "runbooks" / "credential-rotation.md").read_text(encoding="utf-8")

    assert "CREDENTIAL_ROTATIONS.toml" in runbook


# --------------------------------------------------------------------------
# It can fail
# --------------------------------------------------------------------------


def test_no_record_reports_owner_rather_than_fixed(register, tmp_path):
    (tmp_path / "docs").mkdir()

    status, measured = register._p_sec_rotate(root=tmp_path)()

    assert status == register.OWNER
    assert "no rotation record" in measured


def test_a_missing_credential_is_partial_and_named(register, tmp_path):
    root = _tree(tmp_path)
    record = root / "docs" / "security" / "CREDENTIAL_ROTATIONS.toml"
    text = record.read_text(encoding="utf-8")
    record.write_text(text[: text.index('[[credential]]\nid = "vercel_token"')], encoding="utf-8")

    status, measured = register._p_sec_rotate(root=root)()

    assert status == register.PARTIAL
    assert "vercel_token" in measured


def test_a_blank_field_is_partial_and_names_the_field(register, tmp_path):
    root = _tree(tmp_path)
    record = root / "docs" / "security" / "CREDENTIAL_ROTATIONS.toml"
    record.write_text(
        record.read_text(encoding="utf-8").replace(
            'refusal_evidence = "deleted in the vendor console"', 'refusal_evidence = ""'
        ),
        encoding="utf-8",
    )

    status, measured = register._p_sec_rotate(root=root)()

    assert status == register.PARTIAL
    assert "refusal_evidence" in measured


def test_a_future_rotation_date_is_partial(register, tmp_path):
    root = _tree(tmp_path, superadmin_date="2099-01-01")

    status, measured = register._p_sec_rotate(root=root)()

    assert status == register.PARTIAL
    assert "has not happened yet" in measured


def test_a_value_that_is_not_a_date_is_partial(register, tmp_path):
    root = _tree(tmp_path, superadmin_date="last Tuesday")

    status, measured = register._p_sec_rotate(root=root)()

    assert status == register.PARTIAL
    assert "not a date" in measured


def test_a_live_looking_token_in_the_tree_reports_open(register, tmp_path):
    """The exposure outranks the record: this is not a documentation gap."""
    root = _tree(tmp_path)
    (root / "notes.md").write_text("token = 'vck_" + "a1b2c3d4e5f6g7h8i9j0k1l2'\n", encoding="utf-8")

    status, measured = register._p_sec_rotate(root=root)()

    assert status == register.OPEN
    assert "rotate it and remove it" in measured


def test_the_documentation_form_of_the_prefix_is_not_a_token(register):
    """`vck_…` in prose is a mention; the scan must not flag the docs that describe it."""
    assert register._LIVE_VERCEL_TOKEN.search("the token (`vck_…`) was pasted") is None
    assert register._LIVE_VERCEL_TOKEN.search("vck_" + "a1b2c3d4e5f6g7h8i9j0k1l2") is not None


def test_the_tree_is_clean_today(register):
    assert register.live_vercel_tokens() == []


def test_the_probe_checks_the_tree_before_believing_the_record(register, tmp_path):
    """Order matters, and the order is the assertion."""
    root = _tree(tmp_path)
    (root / "config.yaml").write_text("vercel: vck_" + "z" * 24 + "\n", encoding="utf-8")

    status, _ = register._p_sec_rotate(root=root)()

    assert status == register.OPEN, "a complete record must not hide a token that is still there"
