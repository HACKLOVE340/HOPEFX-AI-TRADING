"""G2-16: the SBOM generator writes a CycloneDX document and measures coverage.

The check must fail when a declared package is absent, so that an SBOM which
silently omits a dependency cannot pass.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import scripts.generate_sbom as sbom

pytestmark = pytest.mark.unit


def test_document_is_cyclonedx_1_5_and_lists_an_installed_package(tmp_path):
    out = tmp_path / "sbom.json"
    assert sbom.main(["--out", str(out)]) == 0
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["bomFormat"] == "CycloneDX"
    assert doc["specVersion"] == "1.5"
    names = {c["name"].lower() for c in doc["components"]}
    assert "pytest" in names  # installed in every test environment
    for component in doc["components"]:
        assert component["purl"].startswith("pkg:pypi/")


def test_declared_packages_that_are_installed_pass(tmp_path):
    req = tmp_path / "req.txt"
    req.write_text("pytest>=7\n", encoding="utf-8")
    assert sbom.main(["--out", str(tmp_path / "s.json"), "--check-requirements", str(req)]) == 0


def test_a_declared_package_absent_from_the_sbom_fails(tmp_path):
    req = tmp_path / "req.txt"
    req.write_text("pytest>=7\nno-such-package-anywhere-hopefx==1.0\n", encoding="utf-8")
    assert sbom.main(["--out", str(tmp_path / "s.json"), "--check-requirements", str(req)]) == 1


def test_an_explicitly_allowed_absence_passes_and_is_named(tmp_path, capsys):
    req = tmp_path / "req.txt"
    req.write_text("no-such-package-anywhere-hopefx==1.0\n", encoding="utf-8")
    code = sbom.main(
        [
            "--out",
            str(tmp_path / "s.json"),
            "--check-requirements",
            str(req),
            "--allow-missing",
            "no-such-package-anywhere-hopefx",
        ]
    )
    assert code == 0
    assert "allowed to be absent" in capsys.readouterr().out


def test_requirement_parsing_ignores_comments_extras_markers_and_urls(tmp_path):
    req = tmp_path / "req.txt"
    req.write_text(
        "\n".join(
            [
                "# a comment",
                "-r other.txt",
                "fastapi[all]>=0.100; python_version >= '3.11'  # trailing",
                "Some_Package.Name==2.0",
                "git+https://example.invalid/x.git",
                "",
            ]
        ),
        encoding="utf-8",
    )
    assert sbom.declared_names(req) == {"fastapi", "some-package-name"}


def test_the_check_names_every_missing_package(tmp_path, capsys):
    req = Path(tmp_path / "req.txt")
    req.write_text("missing-one-hopefx\nmissing-two-hopefx\n", encoding="utf-8")
    assert sbom.main(["--out", str(tmp_path / "s.json"), "--check-requirements", str(req)]) == 1
    out = capsys.readouterr().out
    assert "missing-one-hopefx" in out and "missing-two-hopefx" in out
