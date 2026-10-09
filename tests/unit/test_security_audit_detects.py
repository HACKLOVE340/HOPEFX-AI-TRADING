# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""What `scripts/security_audit.py` can see, and what it must never claim.

This scanner is the repository's secret detector, and until 2026-10-08 it had
never inspected a production file: its walk read `Path("src").rglob("*.py")`,
and this repository has no `src/`. It printed an audit summary over zero files.
Reviewing the repair found two more things wrong with it:

* **Two detection classes had left its pattern table.** Four were removed when
  the table was narrowed to stop 276 false positives; two were re-added in
  credential-shaped form and two simply went. "The table still looks right" is
  not evidence that no row left it, which is why the classes are pinned here.
* **Both anti-pattern probes read paths that do not exist** — the CORS probe
  `src/hopefx/api/main.py`, the debug probe `src/hopefx/config/settings.py` —
  and each was written as "read the file if it is there", so both returned
  quietly on every run. Silence read as green.

So this file tests in both directions. It pins what the scanner *can* see (a
check that cannot fire is not a check), it pins what it must stay quiet about
(the `os.getenv(X) or ""` idiom, which is the reason the pattern was noisy and
so the reason it was removed), and it pins the one property that would have
caught the probes: **a surface that cannot be found is reported, not skipped.**
"""

from __future__ import annotations

import functools
from pathlib import Path

import pytest

from scripts import security_audit as audit

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]


def _scan(tmp_path: Path, source: str) -> list[tuple[int, str, str]]:
    """Run the real scanner over one scratch file."""
    target = tmp_path / "lookalike.py"
    target.write_text(source, encoding="utf-8")
    return audit.scan_file(target)


def _descriptions(findings: list[tuple[int, str, str]]) -> set[str]:
    return {description for _, description, _ in findings}


class TestTheDetectionsSurvive:
    """Every class in the table, including the two that had silently vanished."""

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            ('password = "hunter2"\n', "Hardcoded password"),  # pragma: allowlist secret
            ('api_key = "abc"\n', "Hardcoded API key"),
            ('secret = "shhh"\n', "Hardcoded secret"),  # pragma: allowlist secret
            ('token = "abc"\n', "Hardcoded token"),
            ('DEV_KEY = "dev-key-abc"\n', "Development key"),
            ('TEST_KEY = "test-key-abc"\n', "Test key"),
            # Restored narrowly on 2026-10-08: these two had no successor at all.
            ('password = "password123"\n', "Weak credential literal"),  # pragma: allowlist secret
            ('password = "admin"\n', "Weak credential literal"),  # pragma: allowlist secret
            ('token = "123456"\n', "Weak credential literal"),
            ('SECRET_KEY = os.getenv("SECRET_KEY") or "abc123"\n', "Credential fallback to a string literal"),
            (
                'key = os.environ.get("ENCRYPTION_KEY") or "hardcoded-literal"\n',
                "Credential fallback to a string literal",
            ),
            ('secret: SecretStr = Field(default="a-long-enough-value")\n', "Pydantic default credential"),
        ],
    )
    def test_each_class_fires(self, tmp_path: Path, source: str, expected: str) -> None:
        assert expected in _descriptions(_scan(tmp_path, source)), f"{source!r} was not reported as {expected!r}"

    def test_the_scanner_really_reads_the_file(self, tmp_path: Path) -> None:
        """The positive control.

        Every parametrised case above passes if `scan_file` returns its findings,
        but they would also pass against a scanner that reported everything. This
        pins the other end: ordinary code is not a finding.
        """
        assert _scan(tmp_path, "threshold = 0.75\nsymbols = ['XAUUSD']\n") == []


class TestTheNoiseStaysGone:
    """The false positives that motivated the narrowing must not come back with it."""

    @pytest.mark.parametrize(
        "source",
        [
            'name = os.getenv("APP_NAME") or ""\n',  # coerce-empty-to-empty, not a secret
            'role = "admin"\n',  # a role name is not a credential
            'path = "/admin/users"\n',  # nor is a route
            'status = "personal"\n',
            'url: str = Field(default="postgresql+asyncpg://localhost/hopefx")\n',
            "password: str | None = None\n",
        ],
    )
    def test_ordinary_code_is_not_a_finding(self, tmp_path: Path, source: str) -> None:
        assert _scan(tmp_path, source) == [], f"{source!r} was reported as a secret"

    def test_the_empty_fallback_is_ignored_but_a_real_one_is_not(self, tmp_path: Path) -> None:
        """The restored pattern's boundary, stated as one test.

        `or ""` says "give me an empty string"; `or "abc123"` says "here is the
        key". Only the second is a secret, and it is the difference between the
        pattern that was deleted and the one that replaced it.
        """
        empty = _scan(tmp_path, 'token = os.getenv("API_TOKEN") or ""\n')
        literal = _scan(tmp_path, 'token = os.getenv("API_TOKEN") or "abc123"\n')
        assert empty == []
        assert "Credential fallback to a string literal" in _descriptions(literal)


class TestTheProbesCannotFailSilently:
    """The defect that let two probes never run for the life of the script."""

    def test_a_missing_cors_surface_is_a_finding(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        monkeypatch.setattr(audit, "CORS_SURFACES", (str(tmp_path / "no-such-file.py"),))
        findings = audit.check_cors_surfaces()
        assert findings, "a surface that does not exist must be reported, not skipped"
        assert any("does not exist" in f for f in findings)

    def test_a_missing_settings_surface_is_a_finding(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        monkeypatch.setattr(audit, "DEBUG_SURFACES", (str(tmp_path / "no-such-file.py"),))
        assert audit.check_debug_default(), "a settings file that is gone must not read as a clean default"

    def test_wildcard_origins_are_reported(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        surface = tmp_path / "server.py"
        surface.write_text('app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True)\n')
        monkeypatch.setattr(audit, "CORS_SURFACES", (str(surface),))
        assert any("all origins" in f for f in audit.check_cors_surfaces())

    def test_wildcard_methods_are_reported(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        surface = tmp_path / "server.py"
        surface.write_text('app.add_middleware(CORSMiddleware, allow_methods=["*"])\n')
        monkeypatch.setattr(audit, "CORS_SURFACES", (str(surface),))
        assert any("all methods" in f for f in audit.check_cors_surfaces())

    def test_a_wildcard_arriving_through_the_environment_is_reported(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """The hole with no literal to grep for.

        This tree's origins come from `ALLOWED_ORIGINS`, so a wildcard can be in
        force while `allow_origins=["*"]` appears nowhere. The default value is
        the only place it is visible in the source.
        """
        surface = tmp_path / "server.py"
        surface.write_text('_raw = os.getenv("ALLOWED_ORIGINS", "*")\n_origins = _raw.split(",")\n')
        monkeypatch.setattr(audit, "CORS_SURFACES", (str(surface),))
        assert any("ALLOWED_ORIGINS defaults to a wildcard" in f for f in audit.check_cors_surfaces())

    def test_a_real_origin_list_is_clean(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        """The positive control for the CORS probe."""
        surface = tmp_path / "server.py"
        surface.write_text('_raw = os.getenv("ALLOWED_ORIGINS", "http://localhost:3000")\n')
        monkeypatch.setattr(audit, "CORS_SURFACES", (str(surface),))
        assert audit.check_cors_surfaces() == []

    def test_a_debug_default_of_true_is_reported(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        surface = tmp_path / "settings.py"
        surface.write_text("    debug: bool = False\ndebug: bool = True\n")
        monkeypatch.setattr(audit, "DEBUG_SURFACES", (str(surface),))
        findings = audit.check_debug_default()
        assert any("debug mode defaults to True" in f for f in findings)

    def test_the_real_settings_default_is_clean(self) -> None:
        """Against the real tree: `config/settings.py` defaults debug to False."""
        assert audit.check_debug_default() == []


@functools.cache
def _production_findings() -> frozenset[tuple[str, str]]:
    """One walk of the production tree per session.

    Four tests read the same answer, and each walk parses every tracked file.
    The repository does not change during a run, so the answer is computed once.
    """
    from scripts.repo_scan import iter_tracked_files

    found: set[tuple[str, str]] = set()
    for path in iter_tracked_files(REPO, "*.py"):
        rel = Path(path).resolve().relative_to(REPO).as_posix()
        if rel.startswith(("tests/", ".claude/")) or any(skip in rel.split("/") for skip in audit.SKIP_FILES):
            continue
        for _line, description, _text in audit.scan_file(path):
            found.add((rel, description))
    return frozenset(found)


class TestTheRealTree:
    """The scanner's answer over this repository, pinned so a new finding is visible."""

    #: The only production findings, and why each is intentional. A superset is
    #: deliberate: fixing either site must not fail this test, while *adding* a
    #: third site must.
    KNOWN_GUARDED = {
        ("cli.py", "Development key"),  # a logged dev fallback behind a production refusal
        ("core/env_validator.py", "Development key"),  # the deny-list that rejects these
    }

    def _scan_production_files(self) -> set[tuple[str, str]]:
        return set(_production_findings())

    @pytest.mark.slow  # whole-tree scan; ~10 s under coverage
    def test_the_only_findings_are_the_two_documented_ones(self) -> None:
        unexpected = self._scan_production_files() - self.KNOWN_GUARDED
        assert unexpected == set(), f"new production findings, unreviewed: {sorted(unexpected)}"

    def test_it_scanned_the_whole_tree(self) -> None:
        """The positive control for the walk.

        The original walk found zero files and reported a summary anyway, so a
        scan that has quietly stopped finding files must fail here rather than
        pass as clean.
        """
        from scripts.repo_scan import iter_tracked_files

        scanned = [
            p
            for p in iter_tracked_files(REPO, "*.py")
            if not Path(p).resolve().relative_to(REPO).as_posix().startswith(("tests/", ".claude/"))
        ]
        assert len(scanned) > 500, f"only {len(scanned)} production files visible to the walk"

    def test_the_real_cors_surfaces_exist(self) -> None:
        """Each named surface is really there, so the revived probes are not silenced again."""
        for rel in audit.CORS_SURFACES + audit.DEBUG_SURFACES:
            assert (REPO / rel).exists(), f"{rel} is named as a surface but does not exist"

    @pytest.mark.slow  # repo-wide scan, shared with the marked tests above
    def test_the_real_tree_is_clean_apart_from_the_documented_sites(self) -> None:
        findings = self._scan_production_files()
        assert findings <= self.KNOWN_GUARDED
