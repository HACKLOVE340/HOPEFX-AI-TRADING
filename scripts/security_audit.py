# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
# scripts/security_audit.py
"""
Security audit script to check for secrets and vulnerabilities.
Run before every deployment.

Scope — read this before trusting a green run
---------------------------------------------
This scans **tracked production Python files** for a small set of
credential-shaped string literals. It walks `git ls-files` through
`scripts.repo_scan.iter_tracked_files`, so an untracked or vendored file is
never seen, and it skips `tests/` (whose fixtures contain intentional
lookalikes) and `.claude/` (vendored, per `.claude/skills/README.md`).
A line carrying `# nosec` or `# noqa` is skipped, which is the marker the
bandit and `security/code_analyzer` gates in this repository already honour.

It does **not** replace, and is not a substitute for:

* `scripts/check_secrets.sh` — the pre-commit hook that runs on every commit;
* `scripts/scan_git_history_for_secrets.py` — history, which this file cannot see;
* `scripts/ci/gate_a_auth_coverage.py` and the `security/` package — auth and
  runtime protections;
* pip-audit / Trivy — dependency CVEs.

The pattern set is deliberately narrow. It was previously wide enough to be
unusable: three patterns matched ordinary code — a quoted `'admin'`, any
`Field(default="personal")`, any `os.getenv(...) or ""` — and produced 276
findings in production files alone, 227 of them from the single-quoted-word
pattern. A scanner reporting hundreds of false positives is one nobody reads,
which is the same failure as reporting none. The three were narrowed to
credential-shaped uses, and the commit that changed them records the measured
count before and after.

This file was also walking `Path("src").rglob("*.py")` — a directory that does
not exist in this repository — so it inspected **no file at all** while still
printing an audit summary. The walk now uses the same tracked-file source as
the rest of the repository's scanners.

A missing `.env` is reported CRITICAL by design: on a deployment host that file
must exist. A development checkout with no `.env` will therefore always fail
this script, and that is the intended verdict rather than a defect.
"""

#!/usr/bin/env python3
import re
import sys
from pathlib import Path

import logging

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[1]
# `scripts.repo_scan` is the repository's single answer to "which files does this
# repo actually contain" — it reads `git ls-files`, so agent worktrees under
# `.claude/`, untracked scratch files and vendored trees are excluded by
# construction rather than by a hand-maintained skip list. Needs the root on
# sys.path because this file is normally run as `python scripts/security_audit.py`.
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

#: Markers this scanner honours. Chosen to match what `security/code_analyzer.py`
#: and the bandit / `scripts/check_secrets.sh` gates already accept, so one
#: annotation silences every secret-and-lint scanner rather than only some.
_SUPPRESSION_MARKERS = ("# nosec", "# noqa", "# healer: ignore")


def _is_suppressed(line: str) -> bool:
    """Read suppression markers from the raw line, as `code_analyzer` does."""
    return any(marker in line for marker in _SUPPRESSION_MARKERS)


# Patterns that indicate hardcoded secrets
#
# Narrowed 2026-10-08. Three patterns here matched ordinary code rather than a
# credential, and between them produced 276 findings in production files alone:
#
#   ["']admin["']          matched any quoted word — role names, route paths,
#                          enum values. 227 of those 276 findings.
#   Field(default=...8+)   matched any Pydantic default, e.g.
#                          `Field(default="personal", pattern="...")`.
#   os.getenv(...) or ""   matched the idiom for coerce-empty-to-empty.
#
# They are now credential-shaped: the first requires the word to be *assigned
# to* a credential field, the second requires a credential-ish field name, and
# the third is dropped in its old form because `os.getenv(X) or ""` is not a
# secret and never indicated one. The remaining patterns are unchanged — this
# narrows false positives, not the classes of secret it looks for.
#
# Restored 2026-10-08 (narrowed, not as they were). Reviewing the narrowing
# against the commit that made it showed that *four* patterns had left the
# table, not three: `["']password123["']` and
# `os.getenv(...) or "..."` went with no replacement while the two above were
# narrowed. "The table still looks right" is not evidence that no row left it,
# so both are back in credential-shaped form:
#
#   Weak credential literal   the credential word must be the field name AND
#                             the value must be weak — now including
#                             `password123`, which was the literal that
#                             vanished.
#   Credential fallback       the variable must be *named* like a credential
#                             (SECRET/TOKEN/KEY/PASSWORD/SALT) and the fallback
#                             must be a non-empty literal. `os.getenv(X) or ""`
#                             is still ignored, which is the reason the old form
#                             was noisy; `os.getenv("SECRET_KEY") or "abc123"`  # nosec - the pattern's own documentation, not a secret
#                             is a hardcoded key and is not.
#
# Both were measured against the whole tree before being written: zero findings
# on production files, so the classes return without the noise that motivated
# their removal.
DANGEROUS_PATTERNS = [
    (r'password\s*=\s*["\'][^"\']+["\']', "Hardcoded password"),
    (r'api_key\s*=\s*["\'][^"\']+["\']', "Hardcoded API key"),
    (r'secret\s*=\s*["\'][^"\']+["\']', "Hardcoded secret"),
    (r'token\s*=\s*["\'][^"\']+["\']', "Hardcoded token"),
    (r'default.*key.*=.*["\'][^"\']+["\']', "Default key fallback"),  # nosec - the pattern table itself, not a secret
    (r'["\']dev-key[^"\']*["\']', "Development key"),
    (r'["\']test-key[^"\']*["\']', "Test key"),
    (
        r'(?:password|passwd|pwd|secret|token|api_key)\s*[:=]\s*["\'](?:admin|123456|password123)["\']',
        "Weak credential literal",
    ),
    (
        # Restored narrowed (see the note above the table): the old form was
        # `os.getenv(...) or "` — any environment read falling back to any
        # string, including the empty one, which is why it was noisy. Requiring
        # a credential-shaped variable name and a non-empty literal keeps the
        # class it was there for: a hardcoded key standing in for a missing env.
        r'os\.(?:getenv|environ\.get)\(\s*["\']'
        r"[A-Z_]*(?:SECRET|PASSWORD|PASSWD|TOKEN|API_KEY|APIKEY|PRIVATE_KEY|ACCESS_KEY|SALT|ENCRYPTION_KEY)[A-Z_]*"
        r'["\']\s*\)\s+or\s+["\'][^"\']+["\']',
        "Credential fallback to a string literal",
    ),
    (
        # The credential word must BE the field name, immediately followed by its
        # annotation or assignment. An earlier form allowed `\w*` between the two,
        # so `url: SecretStr = Field(default="postgresql+asyncpg://localhost/hopefx")`
        # matched on "secret" inside the *type* name and the `=` of the assignment
        # — two of the four findings the repaired scanner reported. Dropping `\w*`
        # requires `secret:`/`secret=` and leaves the type name alone.
        r"(?:password|passwd|pwd|secret|token|api_key|access_key|private_key)"
        r'\s*[:=]\s*(?:SecretStr\s*=\s*)?Field\(default\s*=\s*["\'][^"\']{8,}["\']',
        "Pydantic default credential",
    ),
]

# Files to skip
SKIP_FILES = {".git", "__pycache__", ".venv", "venv", "node_modules"}


def scan_file(filepath: Path) -> list[tuple[int, str, str]]:
    """Scan single file for secrets."""
    issues: list[tuple[int, str, str]] = []

    try:
        with Path(filepath).open(encoding="utf-8") as f:
            content = f.read()
            lines = content.split("\n")
    except (OSError, UnicodeDecodeError):
        return issues

    for line_num, line in enumerate(lines, 1):
        for pattern, description in DANGEROUS_PATTERNS:
            if re.search(pattern, line, re.IGNORECASE):
                # Skip comments explaining the pattern
                if line.strip().startswith("#") and "security" in line.lower():
                    continue
                # Skip docstrings
                if line.strip().startswith('"""') or line.strip().startswith("'''"):
                    continue
                # Honour the suppression markers the rest of the repository's
                # gates use. Two call sites carry `# nosec B105` / `# nosec B106`
                # with a stated reason, and this scanner — the one named for
                # secrets — ignored them.
                if _is_suppressed(line):
                    continue
                issues.append((line_num, description, line.strip()))

    return issues


def check_env_file() -> list[str]:
    """Check .env file exists and is not committed."""
    issues = []

    env_file = Path(".env")
    # A template for the file above. This was a bare `Path(".env.example")` —
    # an expression evaluated and discarded, the fossil of a check that was
    # never finished — for the life of the script. It is now what it looks
    # like it was meant to be: the operator's copy-me file is verified to exist
    # and to have content, so "copy the example" is advice that works.
    example_file = Path(".env.example")
    if not example_file.exists():
        issues.append("WARNING: .env.example is missing — there is no template to copy")
    elif not example_file.read_text(encoding="utf-8").strip():
        issues.append("WARNING: .env.example is empty — there is nothing to copy")

    if not env_file.exists():
        issues.append("CRITICAL: .env file not found")

    if env_file.exists():
        # Check if .env is in .gitignore
        gitignore = Path(".gitignore")
        if gitignore.exists():
            with Path(gitignore).open(encoding="utf-8") as f:
                if ".env" not in f.read():
                    issues.append("CRITICAL: .env not in .gitignore")

        # Check for default/example values
        with Path(env_file).open(encoding="utf-8") as f:
            content = f.read()
            if "your-" in content or "example" in content.lower():
                issues.append("WARNING: .env contains placeholder values")
            if "dev-key" in content or "test-key" in content:  # nosec - this line detects the marker it names
                issues.append("CRITICAL: .env contains development keys")

    return issues


#: Files whose CORS middleware decides who may call this API.
#:
#: Named rather than guessed. The previous version of this probe read
#: `src/hopefx/api/main.py`, a path this repository has never contained, so it
#: matched nothing, reported nothing, and every run read as green — the same
#: defect class as the `[1/3]` walk repaired in `e9c5fdc`. A probe whose only
#: failure mode is silence is worse than no probe, so a surface that cannot be
#: found is now itself a finding.
CORS_SURFACES = ("api/server.py", "core/middleware.py", "api/gateway.py")

#: Where the debug default actually lives.
DEBUG_SURFACES = ("config/settings.py",)

_WILDCARD_ORIGINS = re.compile(r"""allow_origins\s*=\s*\[\s*["']\*["']\s*\]""")
_WILDCARD_METHODS = re.compile(r"""allow_methods\s*=\s*\[\s*["']\*["']\s*\]""")
_ENV_ORIGIN_DEFAULT = re.compile(r"""["']ALLOWED_ORIGINS["']\s*,\s*["']([^"']*)["']""")
_DEBUG_TRUE = re.compile(r"""debug\s*:\s*bool\s*=\s*True\b""")


def _read_surfaces(paths: tuple[str, ...], label: str) -> tuple[list[tuple[str, str]], list[str]]:
    """Read named surfaces, reporting any that could not be inspected.

    The second return value is the point of this function. A surface that is
    missing must produce a finding, not a quiet `continue`: that is exactly how
    this probe spent its whole life not running.
    """
    contents: list[tuple[str, str]] = []
    issues: list[str] = []
    for rel in paths:
        path = Path(rel)
        if not path.exists():
            issues.append(f"WARNING: {label} surface {rel} does not exist — this check inspected nothing there")
            continue
        try:
            contents.append((rel, path.read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError) as exc:
            issues.append(f"WARNING: {label} surface {rel} could not be read ({exc})")
    return contents, issues


def check_cors_surfaces() -> list[str]:
    """Wildcard CORS — the literal form, and the form that arrives by environment.

    In this tree the origins come from `ALLOWED_ORIGINS` (split at
    `api/server.py:158` and `core/middleware.py:151`), so a wildcard can be in
    force with no `allow_origins=["*"]` anywhere for a grep to find. A default
    value carrying `*` is the same hole one environment variable away, which is
    why it is checked and not just the literal.
    """
    contents, issues = _read_surfaces(CORS_SURFACES, "CORS")
    for rel, content in contents:
        for line_num, line in enumerate(content.split("\n"), 1):
            if _is_suppressed(line):
                continue
            if _WILDCARD_METHODS.search(line):
                issues.append(f"CRITICAL: CORS allows all methods at {rel}:{line_num}")
            if _WILDCARD_ORIGINS.search(line):
                issues.append(f"CRITICAL: CORS allows all origins at {rel}:{line_num}")
        for match in _ENV_ORIGIN_DEFAULT.finditer(content):
            if "*" in match.group(1):
                issues.append(f"CRITICAL: ALLOWED_ORIGINS defaults to a wildcard in {rel}")
    return issues


def check_debug_default() -> list[str]:
    """A debug default of True, which every environment that does not override it inherits.

    Escalated from warning to critical when the probe was revived: it reports
    CRITICAL now, where the never-executed original carried no such marker and
    so would have been counted as a warning. Debug mode on a trading API exposes
    internals and is the same class as the CORS wildcard above. Reversible in
    one word if that judgement is wrong, but it should not be silent either way.
    """
    contents, issues = _read_surfaces(DEBUG_SURFACES, "settings")
    for rel, content in contents:
        for line_num, line in enumerate(content.split("\n"), 1):
            if _is_suppressed(line):
                continue
            if _DEBUG_TRUE.search(line):
                issues.append(f"CRITICAL: debug mode defaults to True at {rel}:{line_num}")
    return issues


def main() -> int:
    """Run security audit."""
    logger.info("=" * 80)
    logger.info("HOPEFX SECURITY AUDIT")
    logger.info("=" * 80)

    all_issues = []

    # Scan Python files.
    #
    # This walked `Path("src").rglob("*.py")` until 2026-10-08. There is no `src/`
    # in this repository, so the loop body never executed once: the scanner
    # inspected zero files, reported the single `.env` finding below, and printed
    # an audit summary as though it had looked. The walk now asks `repo_scan`,
    # which reads `git ls-files`, and the counts are printed so a future silent
    # zero is visible in the output rather than inferred from a green summary.
    logger.info("\n[1/3] Scanning tracked production Python files for hardcoded secrets...")
    from scripts.repo_scan import iter_tracked_files

    scanned = 0
    files_with_findings = 0
    for py_file in iter_tracked_files(_REPO_ROOT, "*.py"):
        # `iter_tracked_files` returns paths relative to the root it was handed,
        # but resolve anyway: the first version of this filter compared an
        # absolute path against "tests/" and silently matched nothing, so the
        # suite's intentional lookalikes were reported as production secrets.
        try:
            rel = Path(py_file).resolve().relative_to(_REPO_ROOT).as_posix()
        except ValueError:
            rel = str(py_file).replace("\\", "/")
        if any(skip in rel.split("/") for skip in SKIP_FILES):
            continue
        # tests/ carries intentional lookalikes (`sk-abc...`, private-key blocks)
        # marked with suppression comments, and `.claude/` is vendored.
        if rel.startswith(("tests/", ".claude/")):
            continue

        scanned += 1
        issues = scan_file(py_file)
        if issues:
            files_with_findings += 1
        for line_num, desc, line in issues:
            all_issues.append(f"{rel}:{line_num}: {desc}")
            logger.error("  ❌ %s:%s: %s", rel, line_num, desc)
            logger.info("     %s...", line[:80])

    logger.info("  scanned %s file(s); %s carried a finding", scanned, files_with_findings)

    # Check environment files
    logger.info("\n[2/3] Checking environment files...")
    env_issues = check_env_file()
    for issue in env_issues:
        all_issues.append(issue)
        prefix = "❌" if "CRITICAL" in issue else "⚠️"
        logger.info("  %s %s", prefix, issue)

    # Check for common mistakes
    logger.info("\n[3/3] Checking for security anti-patterns...")

    # Check CORS
    for issue in check_cors_surfaces():
        all_issues.append(issue)
        prefix = "❌" if "CRITICAL" in issue else "⚠️"
        logger.info("  %s %s", prefix, issue)

    # Check for debug mode
    for issue in check_debug_default():
        all_issues.append(issue)
        prefix = "❌" if "CRITICAL" in issue else "⚠️"
        logger.info("  %s %s", prefix, issue)

    # Summary
    logger.info("\n" + "=" * 80)
    logger.info("AUDIT SUMMARY")
    logger.info("=" * 80)

    critical = [i for i in all_issues if "CRITICAL" in i or "dev-key" in i]  # nosec - this line detects the marker it names
    warnings = [i for i in all_issues if i not in critical]

    logger.error("\nCritical issues: %s", len(critical))
    logger.warning("Warnings: %s", len(warnings))

    if critical:
        logger.error("\n❌ AUDIT FAILED - Fix critical issues before deployment")
        return 1
    if warnings:
        logger.warning("\n⚠️  AUDIT PASSED WITH WARNINGS")
        return 0
    logger.info("\n✅ AUDIT PASSED - No security issues found")
    return 0


if __name__ == "__main__":
    # Without this the module runs at the root logger's default WARNING
    # level, so every logger.info line — including the "scanned N file(s)"
    # count that makes a silent zero visible — was swallowed. The summary
    # lines survived only because they are logged at error/warning.
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    sys.exit(main())
