"""A registered version name is an immutable artifact identity."""

import pytest

from ml.model_registry import ModelRegistry


@pytest.mark.parametrize("active", [False, True])
def test_register_refuses_existing_version_without_changing_manifest(tmp_path, active):
    registry = ModelRegistry(tmp_path / "registry.json")
    first = tmp_path / "first.pkl"
    second = tmp_path / "second.pkl"
    first.write_bytes(b"original artifact")
    second.write_bytes(b"replacement artifact")
    registry.register("version-1", first)
    if active:
        manifest = registry._load()
        manifest["active_version"] = "version-1"
        manifest["versions"]["version-1"]["state"] = "active"
        registry._save(manifest)
    before = registry._path.read_bytes()

    with pytest.raises(ValueError, match="already registered"):
        registry.register("version-1", second)

    assert registry._path.read_bytes() == before
