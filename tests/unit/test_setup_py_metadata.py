"""setup.py is measured by the coverage gate, not omitted from it.

`.coveragerc` used to omit `*/setup.py`. The gate cannot measure an omitted
module, so the omission hid the packaging metadata from coverage. The
exclusion is lifted and these tests run the real file, with
`setuptools.setup` captured, so its declarations are checked on every run:

* the distribution name and version agree with pyproject.toml;
* the Python range agrees with pyproject.toml's requires-python;
* every console script resolves to a real top-level function in a real file;
* the install requirements are the non-comment lines of requirements.txt;
* the long description is the README.
"""

from __future__ import annotations

import ast
import re
import runpy
import tomllib
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def setup_kwargs() -> dict:
    captured: dict = {}

    def _capture(**kwargs):  # stands in for setuptools.setup
        captured.update(kwargs)

    with mock.patch("setuptools.setup", _capture):
        runpy.run_path(str(ROOT / "setup.py"), run_name="__setup_under_test__")
    assert captured, "setup.py did not call setup()"
    return captured


@pytest.fixture(scope="module")
def pyproject() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_name_and_version_agree_with_pyproject(setup_kwargs: dict, pyproject: dict) -> None:
    assert setup_kwargs["name"] == pyproject["project"]["name"]
    assert setup_kwargs["version"] == pyproject["project"]["version"]


def test_python_range_agrees_with_pyproject(setup_kwargs: dict, pyproject: dict) -> None:
    assert setup_kwargs["python_requires"] == pyproject["project"]["requires-python"]


def test_console_scripts_resolve_to_real_functions(setup_kwargs: dict) -> None:
    scripts = setup_kwargs["entry_points"]["console_scripts"]
    assert scripts, "no console scripts declared"
    for entry in scripts:
        name, target = (part.strip() for part in entry.split("=", 1))
        assert name, entry
        module_path, _, func = target.partition(":")
        source_file = ROOT / (module_path.replace(".", "/") + ".py")
        assert source_file.is_file(), f"{entry}: {source_file} does not exist"
        tree = ast.parse(source_file.read_text(encoding="utf-8"))
        top_level_functions = {
            node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        assert func in top_level_functions, f"{entry}: {func} is not a top-level function in {module_path}"


def test_install_requires_are_the_requirements_file(setup_kwargs: dict) -> None:
    expected = [
        line.strip()
        for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]
    assert expected, "requirements.txt is empty"
    assert setup_kwargs["install_requires"] == expected


def test_long_description_is_the_readme(setup_kwargs: dict) -> None:
    assert setup_kwargs["long_description"] == (ROOT / "README.md").read_text(encoding="utf-8")
    assert setup_kwargs["long_description_content_type"] == "text/markdown"


def test_packages_include_the_production_packages(setup_kwargs: dict) -> None:
    packages = set(setup_kwargs["packages"])
    for pkg in ("api", "core", "data", "execution", "risk"):
        assert pkg in packages, f"{pkg} missing from find_packages()"
    assert all(re.fullmatch(r"[A-Za-z_][\w.]*", p) for p in packages)
