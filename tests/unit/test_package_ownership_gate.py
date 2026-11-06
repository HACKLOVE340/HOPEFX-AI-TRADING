"""A forbidden architecture edge must fail a real scan, not just a fixture lookup."""

from __future__ import annotations

import textwrap
from pathlib import Path

from scripts.ci.gate_package_ownership import check_repository


def _fixture(tmp_path: Path) -> Path:
    for name in ("api", "risk", "backtest"):
        directory = tmp_path / name
        directory.mkdir()
        (directory / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "package_register.toml").write_text(
        textwrap.dedent(
            """\
            [package.api]
            domain = "api"
            status = "canonical"
            tier = "core"
            imports = ["risk"]
            forbidden_importers = []

            [package.risk]
            domain = "risk"
            status = "canonical"
            tier = "core"
            imports = []
            forbidden_importers = []

            [package.backtest]
            domain = "backtesting"
            status = "shim"
            tier = "deprecated"
            canonical = "risk"
            imports = []
            forbidden_importers = ["api"]
            """
        ),
        encoding="utf-8",
    )
    return tmp_path


def test_declared_edge_is_accepted(tmp_path: Path) -> None:
    root = _fixture(tmp_path)
    (root / "api" / "handler.py").write_text("from risk.manager import check\n", encoding="utf-8")
    assert check_repository(root) == []


def test_forbidden_import_fails_with_source_and_target(tmp_path: Path) -> None:
    root = _fixture(tmp_path)
    (root / "api" / "handler.py").write_text("import backtest.old\n", encoding="utf-8")
    errors = check_repository(root)
    assert len(errors) == 1
    assert "api/handler.py:1" in errors[0]
    assert "api -> backtest" in errors[0]


def test_unlisted_new_edge_fails(tmp_path: Path) -> None:
    root = _fixture(tmp_path)
    (root / "risk" / "manager.py").write_text("import api.trading\n", encoding="utf-8")
    assert "risk -> api" in " ".join(check_repository(root))


def test_new_package_fails_and_docstring_is_not_an_import(tmp_path: Path) -> None:
    root = _fixture(tmp_path)
    extra = root / "unexpected"
    extra.mkdir()
    (extra / "__init__.py").write_text('"""import backtest.old"""\n', encoding="utf-8")
    assert any("unregistered package unexpected" in error for error in check_repository(root))


def test_unknown_edge_allowlist_is_rejected(tmp_path: Path) -> None:
    root = _fixture(tmp_path)
    with (root / "package_register.toml").open("a", encoding="utf-8") as handle:
        handle.write(
            "\n[package.api_typo]\ndomain = 'typo'\nstatus = 'canonical'\n"
            "tier = 'core'\nimports = []\nforbidden_importers = []\n"
        )
    assert any("missing package api_typo" in error for error in check_repository(root))


def test_misspelled_allowed_edge_is_rejected(tmp_path: Path) -> None:
    root = _fixture(tmp_path)
    register = root / "package_register.toml"
    register.write_text(register.read_text(encoding="utf-8").replace('["risk"]', '["riks"]'), encoding="utf-8")
    assert any("unknown import target riks" in error for error in check_repository(root))


def test_core_never_imports_persistence_in_the_real_repository() -> None:
    """Approval storage is injected into core, never imported by it.

    `core` owns the ApprovalStore contract; `persistence` implements it. A
    `core -> persistence` import would make the contract depend on its own
    implementation, so this is pinned against the real register and source tree.
    """
    import ast
    import tomllib

    root = Path(__file__).resolve().parents[2]
    assert check_repository(root) == []

    register = tomllib.loads((root / "package_register.toml").read_text(encoding="utf-8"))
    assert "persistence" not in register["package"]["core"]["imports"]

    offenders: list[str] = []
    for path in (root / "core").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            for name in names:
                if name.split(".")[0] == "persistence" and isinstance(
                    node, (ast.Import, ast.ImportFrom)
                ):
                    offenders.append(f"{path.relative_to(root).as_posix()}:{node.lineno}")
    assert offenders == [], f"core imports persistence: {offenders}"
