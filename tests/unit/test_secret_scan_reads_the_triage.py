"""The secret scan has to read the triage that is already in the baseline.

`.secrets.baseline` is not a list of suspected leaks. It is the record of a
triage: `is_secret: true` marks a match somebody looked at and confirmed, and
every other entry is a match somebody looked at and accepted. The council was
reading the file as a flat list and reporting all 1,474 entries as "candidate
secret matches, not confirmed" on every page load — a warning that cannot be
resolved by any action an operator can take, which is a warning an operator
learns to scroll past.

Measured on the committed baseline: 1,474 matches, 0 confirmed, 1,346 of them
content digests under a `sha256:`/`sha1:` key in audit evidence, 0 stale.

Two facts the flat count could not express, and this does:

* a confirmed secret is an incident, not triage;
* an accepted match whose line no longer exists means the baseline was not
  re-run, so the audit has stopped covering the files that moved. That is drift,
  and a permanent total is exactly what hides it.
"""

from __future__ import annotations

import json

import pytest


# ── the baseline's own triage state ───────────────────────────────────────────


def test_a_confirmed_entry_is_read_as_confirmed(tmp_path, monkeypatch):
    from ai.departments import platform_engineering as pe

    (tmp_path / ".secrets.baseline").write_text(
        json.dumps(
            {
                "results": {
                    "app.py": [
                        {"line_number": 1, "type": "Secret Keyword", "is_secret": True, "hashed_secret": "abc"},
                        {"line_number": 2, "type": "Hex High Entropy String", "is_secret": False, "hashed_secret": "d"},
                    ]
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    findings = pe._default_secret_scan()
    assert [f["confirmed"] for f in findings] == [True, False]
    # The value never travels: this answer goes into an audit log and a model's
    # context, and either would be a second leak.
    assert all("hashed_secret" not in f for f in findings)


def test_the_committed_baseline_has_no_confirmed_secret():
    """The claim the clear reading makes, checked against the real file, not a fake."""
    from ai.departments import platform_engineering as pe

    findings = pe._default_secret_scan(str(pe.ROOT / ".secrets.baseline"))
    assert findings, "the baseline parsed as empty"
    assert sum(1 for f in findings if f["confirmed"]) == 0


# ── digests are not credentials ──────────────────────────────────────────────


def test_a_sha256_field_is_classified_as_a_digest(tmp_path):
    from ai.departments import platform_engineering as pe

    (tmp_path / "evidence.json").write_text(
        '{\n  "sha256": "9f2c1d' + "a" * 58 + '",\n}\n',
        encoding="utf-8",
    )
    assert pe._classify_digest("evidence.json", 2, tmp_path) is True


def test_a_bare_hex_string_is_still_a_candidate(tmp_path):
    """Shape alone does not excuse it — a badly generated key is also 64 hex characters."""
    from ai.departments import platform_engineering as pe

    (tmp_path / "app.py").write_text('TOKEN = "' + "b" * 64 + '"\n', encoding="utf-8")
    assert pe._classify_digest("app.py", 1, tmp_path) is False


def test_a_missing_file_is_not_classified_as_a_digest(tmp_path):
    from ai.departments import platform_engineering as pe

    assert pe._classify_digest("gone.json", 1, tmp_path) is False


# ── drift ────────────────────────────────────────────────────────────────────


def test_an_entry_pointing_past_the_end_of_its_file_is_stale(tmp_path):
    from ai.departments import platform_engineering as pe

    (tmp_path / "app.py").write_text("line one\nline two\n", encoding="utf-8")
    assert pe._counts_as_stale("app.py", 2, tmp_path) is False
    assert pe._counts_as_stale("app.py", 3, tmp_path) is True
    assert pe._counts_as_stale("app.py", 99, tmp_path) is True


def test_an_entry_for_a_deleted_file_is_stale(tmp_path):
    from ai.departments import platform_engineering as pe

    assert pe._counts_as_stale("deleted.py", 1, tmp_path) is True


# ── the whole scan, over a small tree ────────────────────────────────────────


@pytest.fixture()
def tree(tmp_path, monkeypatch):
    from ai.departments import platform_engineering as pe

    (tmp_path / "app.py").write_text("import os\nprint(os.getcwd())\n", encoding="utf-8")
    (tmp_path / "evidence.json").write_text(
        '{\n  "sha256": "9f2c1d' + "a" * 58 + '",\n}\n', encoding="utf-8"
    )
    (tmp_path / "confirmed.py").write_text('TOKEN = "' + "c" * 64 + '"\n', encoding="utf-8")
    (tmp_path / ".secrets.baseline").write_text(
        json.dumps(
            {
                "results": {
                    "app.py": [
                        {"line_number": 1, "type": "Hex High Entropy String", "is_secret": False},
                        {"line_number": 99, "type": "Hex High Entropy String", "is_secret": False},
                    ],
                    "evidence.json": [
                        {"line_number": 2, "type": "Hex High Entropy String", "is_secret": False},
                    ],
                    "confirmed.py": [
                        {"line_number": 1, "type": "Secret Keyword", "is_secret": True},
                    ],
                    "deleted.py": [
                        {"line_number": 3, "type": "Hex High Entropy String", "is_secret": False},
                    ],
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SECRET_SCAN_ROOT", str(tmp_path))
    yield pe.scan_secrets()
    assert pe is not None


def test_the_scan_counts_confirmed_digests_and_drift_separately(tree):
    assert tree["available"] is True
    assert tree["finding_count"] == 5
    assert tree["confirmed"] == 1
    assert tree["baseline_accepted"] == 4
    assert tree["undetermined"] == 0
    assert tree["digest_matches"] == 1
    assert tree["stale_entries"] == 2, tree["stale_files"]
    assert {s["file"] for s in tree["stale_files"]} == {"app.py", "deleted.py"}


def test_the_findings_list_says_which_ones_are_confirmed(tree):
    confirmed = [f for f in tree["findings"] if f["confirmed"] is True]
    assert [f["file"] for f in confirmed] == ["confirmed.py"]


# ── what the council reads from it ───────────────────────────────────────────


def _interpret(value):
    from ai.council.session import interpret

    return interpret("platform_engineering", "scan_secrets", {"available": True, **value})


def test_a_confirmed_secret_is_a_critical_incident_not_a_triage_item():
    r = _interpret(
        {
            "finding_count": 5,
            "outside_fixtures": 5,
            "confirmed": 2,
            "undetermined": 0,
            "baseline_accepted": 3,
            "stale_entries": 0,
            "digest_matches": 1,
        }
    )
    assert (r.stance, r.severity) == ("concern", "critical")
    assert "2 of 5" in r.summary
    assert "rotated" in r.summary


def test_a_stale_baseline_is_a_warning_that_names_the_drift():
    r = _interpret(
        {
            "finding_count": 5,
            "outside_fixtures": 5,
            "confirmed": 0,
            "undetermined": 0,
            "baseline_accepted": 5,
            "stale_entries": 2,
            "digest_matches": 1,
        }
    )
    assert (r.stance, r.severity) == ("concern", "warning")
    assert "2 of 5" in r.summary
    assert "no longer point at a line" in r.summary
    assert "re-run detect-secrets" in r.summary


def test_a_fully_triaged_baseline_is_clear_and_names_the_digests():
    r = _interpret(
        {
            "finding_count": 1474,
            "outside_fixtures": 1438,
            "confirmed": 0,
            "undetermined": 0,
            "baseline_accepted": 1474,
            "stale_entries": 0,
            "digest_matches": 1346,
        }
    )
    assert (r.stance, r.severity) == ("clear", "info")
    assert "0 confirmed, 0 stale" in r.summary
    assert "1346 are content digests" in r.summary


def test_a_scanner_that_reports_no_triage_state_is_still_reviewed():
    """An absent field is not a clean bill: nobody has said these are safe."""
    r = _interpret(
        {
            "finding_count": 10,
            "outside_fixtures": 4,
            "top_files": [{"file": "docs/audit/evidence/a.json", "count": 7}],
        }
    )
    assert (r.stance, r.severity) == ("concern", "warning")
    assert "10 candidate secret matches, not confirmed" in r.summary


def test_findings_confined_to_fixtures_stay_clear():
    r = _interpret({"finding_count": 3, "outside_fixtures": 0})
    assert (r.stance, r.severity) == ("clear", "info")
    assert "all inside test fixtures" in r.summary


def test_the_live_council_reading_is_clear_and_not_a_permanent_warning():
    from ai.departments.platform_engineering import scan_secrets

    r = _interpret(scan_secrets())
    assert r.stance == "clear", r.summary
    assert "0 confirmed" in r.summary
