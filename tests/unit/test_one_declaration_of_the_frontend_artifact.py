"""
WP-09 — one declaration of the built frontend, and proof the check bites.

F-32: `npm run build` run from `frontend/` writes `<repo>/static`, but
`frontend/production-artifact.json` said `frontend/dist/`, `app.py` published
`CANONICAL_FRONTEND_ARTIFACT = "frontend/dist"`, and
`deployments/docker/Dockerfile` copied `/frontend/dist` — a path that build never
creates, so an image built from it would ship with no web application at `/`.

The reason it went unnoticed is the interesting part, and it is why these tests
are shaped the way they are: **the guard required the wrong path.**
`deployments/verify_frontend_surfaces.py` asserted the literal string
`CANONICAL_FRONTEND_ARTIFACT = "frontend/dist"` and a regex matching
`COPY … /frontend/dist /app/static`, and
`tests/unit/test_frontend_canonical_artifact.py` pinned the same string as the
contract. Three controls, all enforcing the defect: a control that cannot fail is
not a control (repository rule 1).

So the checks here are **derived**: the expected directory comes from
`vite.config.ts`'s `outDir` resolved against the config's own directory, and from
the directory `core/page_routes.py` mounts. Every declaration is compared against
that pair. The injections below move each declaration in turn and assert the
violation is named — including one that moves the *config*, which is what makes
the difference between a derived check and two constants compared to each other.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from scripts import frontend_artifact
from tests.unit._frontend_build import skip_unless_real_frontend_build

REPO_ROOT = Path(__file__).resolve().parents[2]

#: Everything the derivation and the checks read. Kept explicit so an injection
#: cannot accidentally be "caught" because a file was missing.
_FIXTURE_FILES = (
    "frontend/vite.config.ts",
    "frontend/package.json",
    "frontend/production-artifact.json",
    "core/page_routes.py",
    "app.py",
    "Dockerfile",
    "deployments/docker/Dockerfile",
)


def _fixture(tmp_path: Path) -> Path:
    """A disposable copy of the declarations. Never the working tree."""
    root = tmp_path / "repo"
    for relative in _FIXTURE_FILES:
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / relative, target)
    return root


def _edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, f"injection anchor missing in {path.name}: {old!r}"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


@pytest.mark.unit
class TestTheRealRepositoryAgrees:
    def test_the_repository_has_one_declaration(self):
        assert frontend_artifact.check(REPO_ROOT) == []

    def test_the_derived_paths_come_from_the_config_and_the_server(self):
        """Derived, not restated — so this cannot drift into a second source of truth."""
        built = frontend_artifact.built_directory(REPO_ROOT)
        mounted = frontend_artifact.mounted_directory(REPO_ROOT)
        assert frontend_artifact.build_out_dir(REPO_ROOT) == "../static"
        assert built == "static"
        assert built == mounted

    def test_the_declared_artifact_is_the_one_the_build_wrote(self):
        """The empirical half: the real build output is in the derived directory.

        `npm run build` was run from `frontend/` before this package's gates; it
        reported `built in 4.74s` and wrote 97 files to `static/`, and
        `frontend/dist` exists neither before nor after. If the derivation were
        wrong in either direction, one of these disagreeing is how it shows.
        """
        built = REPO_ROOT / frontend_artifact.built_directory(REPO_ROOT)
        skip_unless_real_frontend_build(REPO_ROOT)
        assert (built / "index.html").is_file()
        assert (built / "assets").is_dir(), "the build's assets/ directory is not where the derivation says"
        assert not (REPO_ROOT / "frontend" / "dist").exists(), (
            "frontend/dist exists after all — the derivation needs re-measuring against a real build"
        )

    def test_the_build_command_is_an_entry_point_that_actually_builds(self):
        manifest = json.loads((REPO_ROOT / "frontend/production-artifact.json").read_text(encoding="utf-8"))
        package = json.loads((REPO_ROOT / "frontend/package.json").read_text(encoding="utf-8"))
        command = manifest["canonical"]["build_command"]
        assert command == "npm run build"
        assert "vite build" in package["scripts"]["build"], (
            "the script npm run build expands to no longer invokes vite build"
        )


@pytest.mark.unit
class TestEachDeclarationIsChecked:
    """One injection per declaration, one asserted violation each."""

    def test_the_manifest_build_output_is_checked(self, tmp_path: Path):
        root = _fixture(tmp_path)
        _edit(
            root / "frontend/production-artifact.json", '"build_output": "static/"', '"build_output": "frontend/dist/"'
        )
        errors = frontend_artifact.check(root)
        assert any("build_output is 'frontend/dist/'" in e and "writes 'static'" in e for e in errors), errors

    def test_the_manifest_runtime_artifact_is_checked(self, tmp_path: Path):
        root = _fixture(tmp_path)
        _edit(
            root / "frontend/production-artifact.json", '"runtime_artifact": "static/"', '"runtime_artifact": "dist/"'
        )
        errors = frontend_artifact.check(root)
        assert any("runtime_artifact is 'dist/'" in e for e in errors), errors

    def test_the_app_py_constant_is_checked(self, tmp_path: Path):
        """The value published to `app.state.frontend_surface_contract`."""
        root = _fixture(tmp_path)
        _edit(
            root / "app.py", 'CANONICAL_FRONTEND_ARTIFACT = "static"', 'CANONICAL_FRONTEND_ARTIFACT = "frontend/dist"'
        )
        errors = frontend_artifact.check(root)
        assert any("CANONICAL_FRONTEND_ARTIFACT is 'frontend/dist'" in e for e in errors), errors

    def test_the_deployment_dockerfile_copy_is_checked(self, tmp_path: Path):
        """The original F-32 defect, re-injected, with the resolved truth named."""
        root = _fixture(tmp_path)
        _edit(
            root / "deployments/docker/Dockerfile",
            "COPY --from=frontend-builder --chown=hopefx:hopefx /static /app/static",
            "COPY --from=frontend-builder --chown=hopefx:hopefx /frontend/dist /app/static",
        )
        errors = frontend_artifact.check(root)
        assert any(
            "names a path the build does not create" in e and "/frontend/dist" in e and "/static" in e for e in errors
        ), errors

    def test_the_root_dockerfile_copy_is_checked(self, tmp_path: Path):
        root = _fixture(tmp_path)
        _edit(
            root / "Dockerfile",
            "COPY --from=frontend-builder /build/static ./static",
            "COPY --from=frontend-builder /build/dist ./static",
        )
        errors = frontend_artifact.check(root)
        assert any("names a path the build does not create" in e and "/build/dist" in e for e in errors), errors

    def test_a_dockerfile_that_never_copies_the_artifact_is_checked(self, tmp_path: Path):
        root = _fixture(tmp_path)
        _edit(
            root / "Dockerfile",
            "COPY --from=frontend-builder /build/static ./static",
            "# the artifact is not copied anywhere",
        )
        errors = frontend_artifact.check(root)
        assert any("no later stage copies it out" in e for e in errors), errors

    def test_a_vendored_dependency_copy_is_not_read_as_the_artifact(self, tmp_path: Path):
        """`COPY --from=frontend-builder …/node_modules/three/…` ships a dependency, not the build.

        Hosted run 47319785208: the presence page's three.js copy (Dockerfile,
        2026-11-30) was read as a second, wrong artifact and failed the gate four
        ways. A copy from under the builder's `node_modules/` is exempt; any other
        copy from the builder is still held to the artifact path.
        """
        root = _fixture(tmp_path)
        assert frontend_artifact.check(root) == []
        # The same builder, a path that is neither the artifact nor a dependency.
        _edit(
            root / "Dockerfile",
            "COPY --from=frontend-builder /build/static ./static",
            "COPY --from=frontend-builder /build/static ./static\n"
            "COPY --from=frontend-builder /build/frontend/src ./static/src",
        )
        errors = frontend_artifact.check(root)
        assert any("/build/frontend/src" in e and "names a path the build does not create" in e for e in errors), errors

    def test_a_build_script_that_does_not_build_is_checked(self, tmp_path: Path):
        root = _fixture(tmp_path)
        _edit(root / "frontend/package.json", '"build": "tsc --noEmit && vite build"', '"build": "tsc --noEmit"')
        errors = frontend_artifact.check(root)
        assert any("never invokes `vite build`" in e for e in errors), errors

    def test_a_missing_build_script_is_checked(self, tmp_path: Path):
        root = _fixture(tmp_path)
        _edit(root / "frontend/package.json", '"build":', '"build:tsc":')
        errors = frontend_artifact.check(root)
        assert any("defines no 'build' script" in e for e in errors), errors

    def test_missing_build_output_is_checked_when_asked(self, tmp_path: Path):
        root = _fixture(tmp_path)
        assert frontend_artifact.check(root, require_build_output=True), (
            "an empty artifact directory must not pass --require-build-output"
        )
        assert any("no build output at 'static/index.html'" in e for e in frontend_artifact.check(root, True))


@pytest.mark.unit
class TestTheCheckIsDerivedRatherThanTwoConstants:
    """The injection that separates this from the guard it replaced.

    Moving `vite.config.ts`'s `outDir` moves the truth, and every declaration that
    did not move with it becomes a violation. A check that compared the manifest
    to a hard-coded string would keep reporting PASS here — which is exactly how
    three controls enforced `frontend/dist` for as long as they did.
    """

    def test_moving_the_vite_out_dir_moves_what_is_expected(self, tmp_path: Path):
        root = _fixture(tmp_path)
        assert frontend_artifact.built_directory(root) == "static"

        _edit(root / "frontend/vite.config.ts", "outDir: '../static'", "outDir: '../built-web'")

        assert frontend_artifact.built_directory(root) == "built-web"
        errors = frontend_artifact.check(root)
        assert any("build_output is 'static/'" in e and "writes 'built-web'" in e for e in errors), errors
        assert any("the build writes 'built-web' but the application serves 'static'" in e for e in errors), errors
        assert any("names a path the build does not create" in e for e in errors), errors

        # And `app.py` is deliberately NOT flagged here. It publishes the path the
        # server *serves*, not where the build *writes*, so when the two diverge it
        # is the pair that is wrong and that is what gets reported — once, by the
        # rule above, rather than repeated per declaration.
        assert not any("CANONICAL_FRONTEND_ARTIFACT" in e for e in errors), errors

    def test_moving_the_mounted_directory_moves_what_is_expected(self, tmp_path: Path):
        root = _fixture(tmp_path)
        _edit(root / "core/page_routes.py", '_root / "static"', '_root / "webroot"')
        assert frontend_artifact.mounted_directory(root) == "webroot"
        errors = frontend_artifact.check(root)
        assert any("the build writes 'static' but the application serves 'webroot'" in e for e in errors), errors

    def test_an_ambiguous_config_is_refused_rather_than_guessed(self, tmp_path: Path):
        """Two outDir candidates means a human decides; picking one is the old bug."""
        root = _fixture(tmp_path)
        _edit(
            root / "frontend/vite.config.ts",
            "outDir: '../static'",
            "outDir: '../static',\n    outDir: '../other'",
        )
        errors = frontend_artifact.check(root)
        assert any("expected exactly one outDir" in e for e in errors), errors


@pytest.mark.unit
class TestTheRepositoryGuardUsesTheSameDerivation:
    """No second copy of the reasoning: the deployment guard delegates here."""

    def test_the_deployment_guard_reports_the_same_injected_defect(self, tmp_path: Path):
        from deployments.verify_frontend_surfaces import check_repository

        root = _fixture(tmp_path)
        # The guard also walks frontend/src for flow wiring, so the fixture has to
        # be the whole tree — a partial copy fails for a missing symbol, which
        # would make the assertion below pass for the wrong reason.
        for tree in ("frontend/src", "dashboard", "mobile-app/src"):
            shutil.copytree(REPO_ROOT / tree, root / tree, dirs_exist_ok=True)

        assert check_repository(root) == [], "the copied repository does not pass its own guard"

        _edit(
            root / "app.py", 'CANONICAL_FRONTEND_ARTIFACT = "static"', 'CANONICAL_FRONTEND_ARTIFACT = "frontend/dist"'
        )
        errors = check_repository(root)
        assert any("CANONICAL_FRONTEND_ARTIFACT is 'frontend/dist'" in e for e in errors), errors

    def test_the_guard_fails_on_the_defect_it_used_to_enforce(self, tmp_path: Path):
        """The F-32 state, restored on a copy: the guard must reject it.

        This is the check that matters, and it is behavioural rather than textual.
        Before WP-09 the guard asserted `CANONICAL_FRONTEND_ARTIFACT =
        "frontend/dist"` and a `COPY … /frontend/dist /app/static` regex, so it
        *required* the broken state. Restoring that state must now produce errors.
        """
        from deployments.verify_frontend_surfaces import check_repository

        root = _fixture(tmp_path)
        for tree in ("frontend/src", "dashboard", "mobile-app/src"):
            shutil.copytree(REPO_ROOT / tree, root / tree, dirs_exist_ok=True)

        # The two declarations exactly as F-32 found them.
        _edit(
            root / "app.py", 'CANONICAL_FRONTEND_ARTIFACT = "static"', 'CANONICAL_FRONTEND_ARTIFACT = "frontend/dist"'
        )
        _edit(
            root / "deployments/docker/Dockerfile",
            "COPY --from=frontend-builder --chown=hopefx:hopefx /static /app/static",
            "COPY --from=frontend-builder --chown=hopefx:hopefx /frontend/dist /app/static",
        )
        _edit(
            root / "frontend/production-artifact.json", '"build_output": "static/"', '"build_output": "frontend/dist/"'
        )

        errors = check_repository(root)
        assert any("CANONICAL_FRONTEND_ARTIFACT is 'frontend/dist'" in e for e in errors), errors
        assert any("names a path the build does not create" in e for e in errors), errors
        assert any("build_output is 'frontend/dist/'" in e for e in errors), errors

        # The pre-fix guard reported PASS on exactly this input. Recorded so the
        # difference is explicit: three declarations disagreeing, three errors.
        assert len(errors) >= 3


@pytest.mark.unit
class TestTheGateItselfCanFail:
    """Rule 1 for the gate, not just for the code it calls.

    The ledger (`docs/GATE_EVIDENCE.toml`) wants a node that demonstrates the gate
    returning a negative result. Pointing at a test of `check()` would prove the
    function can fail while leaving the gate's own wiring — its CLI, its exit
    code, its message — unexercised, which is the gap Rule 1 exists to close. So
    these run the gate as a subprocess, against the real repository and against a
    fixture with a defect injected into it.
    """

    GATE = REPO_ROOT / "scripts" / "ci" / "gate_frontend_artifact.py"

    def _run(self, root: Path) -> subprocess.CompletedProcess[str]:
        import sys as _sys

        return subprocess.run(
            [_sys.executable, str(self.GATE), "--root", str(root)],
            capture_output=True,
            text=True,
            check=False,
            cwd=REPO_ROOT,
        )

    def test_the_gate_passes_on_the_real_repository(self):
        result = self._run(REPO_ROOT)
        assert result.returncode == 0, result.stdout + result.stderr
        assert "PASS" in result.stdout

    def test_the_gate_exits_nonzero_on_an_injected_defect(self, tmp_path: Path):
        root = _fixture(tmp_path)
        _edit(
            root / "frontend/production-artifact.json", '"build_output": "static/"', '"build_output": "frontend/dist/"'
        )

        result = self._run(root)
        assert result.returncode == 1, result.stdout + result.stderr
        assert "build_output is 'frontend/dist/'" in result.stderr, result.stderr
        assert "FAIL" in result.stderr

    def test_the_gate_exits_nonzero_on_the_original_deployment_defect(self, tmp_path: Path):
        """F-32 itself: the COPY naming a directory the build never creates."""
        root = _fixture(tmp_path)
        _edit(
            root / "deployments/docker/Dockerfile",
            "COPY --from=frontend-builder --chown=hopefx:hopefx /static /app/static",
            "COPY --from=frontend-builder --chown=hopefx:hopefx /frontend/dist /app/static",
        )

        result = self._run(root)
        assert result.returncode == 1, result.stdout + result.stderr
        assert "names a path the build does not create" in result.stderr, result.stderr
