"""HubBucketApi: the real Storage Buckets calls, exercised against a fake hub (no network, no token).

The fake mirrors the huggingface_hub v2.5 bucket functions the adapter calls
(read at source, https://huggingface.co/docs/huggingface_hub/guides/buckets):
``batch_bucket_files(bucket_id, add=[(bytes, path)], delete=[path])``,
``download_bucket_files(bucket_id, files=[(path, local_path)])`` and
``list_bucket_tree(bucket_id, prefix=..., recursive=True)`` yielding items with
``.path``, ``.size`` and ``.type``. Nothing here is verified against the live API.

Run with: pytest --noconftest tests/unit/test_hf_bucket_hub_api.py
"""

from __future__ import annotations

import ast
import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from ai.data_platform.hf_bucket import HfBucketClient
from ai.data_platform.hf_bucket_hub import HubBucketApi, ProtectedBucket, WriteNotApproved
from ai.data_platform.placement import (
    BoundaryApproval,
    BoundaryViolation,
    HfPrivateRepoBackend,
    LocalVolumeBackend,
    Placement,
    default_zones,
)

BUCKET = "owner/vault-bucket"
EXISTING = {
    "multimodal-knowledge-agent-data/shard-0001.bin": b"P" * 100,
    "other/readme.md": b"# kept",
}


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class FakeHub:
    """Records every call; holds one bucket's objects."""

    def __init__(self, objects: dict[str, bytes] | None = None) -> None:
        self.objects = dict(EXISTING if objects is None else objects)
        self.calls: list[tuple] = []

    def batch_bucket_files(self, bucket_id, *, add=None, delete=None, copy=None):
        self.calls.append(("batch", bucket_id, [p for _, p in (add or [])], list(delete or [])))
        assert copy is None
        for data, path in add or []:
            assert isinstance(data, bytes)
            self.objects[path] = data
        for path in delete or []:
            self.objects.pop(path, None)

    def download_bucket_files(self, bucket_id, *, files):
        self.calls.append(("download", bucket_id, [p for p, _ in files]))
        for path, local in files:
            Path(local).write_bytes(self.objects[path])

    def list_bucket_tree(self, bucket_id, *, prefix=None, recursive=True):
        self.calls.append(("tree", bucket_id, prefix, recursive))
        dirs = set()
        for path, data in sorted(self.objects.items()):
            if prefix and not path.startswith(prefix):
                continue
            parts = path.split("/")
            for i in range(1, len(parts)):
                dirs.add("/".join(parts[:i]))
            yield SimpleNamespace(type="file", path=path, size=len(data))
        for d in sorted(dirs):
            yield SimpleNamespace(type="directory", path=d, size=None)


def approval(**kw) -> BoundaryApproval:
    base = dict(
        run_id="run-1",
        proposer="agent",
        approver="owner",
        reason="vault backup",
        expires_at=1e12,
        max_uses=None,
        byte_budget=10_000,
    )
    base.update(kw)
    return BoundaryApproval(**base)


def api(hub: FakeHub, **kw) -> HubBucketApi:
    return HubBucketApi(hub, BUCKET, now=lambda: 0.0, **kw)


def writes(hub: FakeHub) -> list[tuple]:
    return [c for c in hub.calls if c[0] == "batch"]


# ---------------------------------------------------------------- reads


def test_get_list_usage_use_the_real_call_shapes_and_clean_up(tmp_path):
    hub = FakeHub({**EXISTING, "vault/objects/aa/" + "a" * 64: b"x" * 7})
    a = api(hub, scratch_dir=tmp_path)
    assert a.get_object("vault/objects/aa/" + "a" * 64) == b"x" * 7
    assert list(tmp_path.iterdir()) == []  # the temporary download is removed
    assert a.list_objects("vault/") == ["vault/objects/aa/" + "a" * 64]  # files only, prefix only
    assert a.usage("vault/") == 7  # the prefix, never the whole bucket
    assert ("tree", BUCKET, "vault/", True) in hub.calls


def test_reads_need_no_approval_and_write_nothing():
    hub = FakeHub()
    a = api(hub)
    a.list_objects("vault/")
    a.usage("vault/")
    assert writes(hub) == []


def test_list_drops_entries_the_server_returns_outside_the_prefix():
    class Sloppy(FakeHub):
        def list_bucket_tree(self, bucket_id, *, prefix=None, recursive=True):
            yield from super().list_bucket_tree(bucket_id, prefix=None, recursive=recursive)

    a = api(Sloppy({**EXISTING, "vault/x/" + "b" * 64: b"1"}))
    assert a.list_objects("vault/") == ["vault/x/" + "b" * 64]
    assert a.usage("vault/") == 1


# ---------------------------------------------------------------- writes need a per-run approval


def test_no_approval_means_no_write_and_no_delete():
    hub = FakeHub()
    a = api(hub)
    with pytest.raises(WriteNotApproved):
        a.put_object("vault/k", b"data")
    with pytest.raises(WriteNotApproved):
        a.delete_object("multimodal-knowledge-agent-data/shard-0001.bin")
    assert writes(hub) == [] and hub.objects == EXISTING


@pytest.mark.parametrize(
    "bad",
    [
        dict(approver="agent"),  # proposer == approver
        dict(expires_at=-1.0),  # expired
        dict(max_uses=None, byte_budget=None),  # unbounded
        dict(reason=""),
    ],
)
def test_an_invalid_approval_is_refused_at_construction(bad):
    with pytest.raises(WriteNotApproved):
        api(FakeHub(), write_approval=approval(**bad))


def test_approval_budget_is_enforced_by_uses_and_bytes():
    hub = FakeHub()
    a = api(hub, write_approval=approval(max_uses=2, byte_budget=None))
    a.put_object("vault/a", b"1")
    a.put_object("vault/b", b"2")
    with pytest.raises(WriteNotApproved, match="max_uses"):
        a.put_object("vault/c", b"3")
    hub2 = FakeHub()
    b = api(hub2, write_approval=approval(max_uses=None, byte_budget=5))
    b.put_object("vault/a", b"123")
    with pytest.raises(WriteNotApproved, match="byte_budget"):
        b.put_object("vault/b", b"123")
    assert "vault/b" not in hub2.objects


def test_an_approval_that_expires_mid_run_stops_writes():
    t = {"now": 0.0}
    hub = FakeHub()
    a = HubBucketApi(hub, BUCKET, now=lambda: t["now"], write_approval=approval(expires_at=10.0))
    a.put_object("vault/a", b"1")
    t["now"] = 11.0
    with pytest.raises(WriteNotApproved, match="expired"):
        a.put_object("vault/b", b"2")


def test_put_sends_raw_bytes_through_batch_bucket_files():
    hub = FakeHub()
    api(hub, write_approval=approval()).put_object("vault/k", b"payload")
    assert writes(hub) == [("batch", BUCKET, ["vault/k"], [])]
    assert hub.objects["vault/k"] == b"payload"


def test_the_existing_project_bucket_is_never_written_or_deleted():
    hub = FakeHub()
    for bid in ("Hopefx/multimodal-knowledge-agent-data", "hopefx/Multimodal-Knowledge-Agent-v2"):
        a = HubBucketApi(hub, bid, now=lambda: 0.0, write_approval=None)
        a.list_objects("vault/")  # reading is allowed
        with pytest.raises(ProtectedBucket):
            HubBucketApi(hub, bid, now=lambda: 0.0, write_approval=approval())
    assert writes(hub) == []


def test_bucket_id_is_validated():
    for bad in ("", "noslash", "a/b/c", "../x", "a/ b"):
        with pytest.raises(ValueError):
            HubBucketApi(FakeHub(), bad, now=lambda: 0.0)


# ---------------------------------------------------------------- end to end through Placement


def _placement(tmp_path, hub, ap):
    return Placement(
        {
            "local": LocalVolumeBackend(tmp_path / "v", capacity_bytes=10_000),
            "hf": HfPrivateRepoBackend(HfBucketClient(api(hub, write_approval=ap), prefix="vault"), 10_000),
        },
        default_zones({}),
        now=lambda: 0.0,
    )


@pytest.mark.parametrize("restricted", ["trading_data", "user_data", "credentials", "dukascopy", "candor"])
def test_restricted_classes_never_reach_the_hub_even_with_an_approval(tmp_path, restricted):
    hub = FakeHub()
    p = _placement(tmp_path, hub, approval())
    with pytest.raises(BoundaryViolation):
        p.put(b"x", zone="raw_documents", kind="document", actor="a", boundary_class=restricted,
              backend="hf", approval=approval())  # fmt: skip
    assert writes(hub) == [] and hub.objects == EXISTING


def test_exportable_class_with_approval_roundtrips_and_leaves_other_data_alone(tmp_path):
    hub = FakeHub()
    ap = approval()
    p = _placement(tmp_path, hub, ap)
    loc = p.put(b"doc", zone="raw_documents", kind="document", actor="a",
                boundary_class="public_reference", backend="hf", approval=ap)  # fmt: skip
    assert loc.backend == "hf" and p.get(loc.sha256) == b"doc"
    stored = [k for k in hub.objects if k.endswith(sha(b"doc"))]
    assert stored and all(k.startswith("vault/") for k in stored)  # under the client's prefix
    assert all(hub.objects[k] == v for k, v in EXISTING.items())
    assert all(path.startswith("vault/") for c in writes(hub) for path in c[2] + c[3])


def test_placement_approval_without_adapter_approval_still_writes_nothing(tmp_path):
    """Defence in depth: Placement's approval alone cannot make the adapter write."""
    hub = FakeHub()
    p = _placement(tmp_path, hub, None)
    with pytest.raises(WriteNotApproved):
        p.put(b"doc", zone="raw_documents", kind="document", actor="a",
              boundary_class="public_reference", backend="hf", approval=approval())  # fmt: skip
    assert writes(hub) == []


# ---------------------------------------------------------------- no network, no token


def test_module_imports_no_network_and_never_touches_a_token():
    src = Path("ai/data_platform/hf_bucket_hub.py").read_text()
    tree = ast.parse(src)
    top = {a.name.split(".")[0] for n in tree.body if isinstance(n, ast.Import) for a in n.names}
    top |= {n.module.split(".")[0] for n in tree.body if isinstance(n, ast.ImportFrom) and n.module}
    assert not top & {"huggingface_hub", "requests", "urllib", "socket", "httpx", "os", "subprocess"}
    names = {n.id.lower() for n in ast.walk(tree) if isinstance(n, ast.Name)}
    names |= {n.attr.lower() for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    names |= {a.arg.lower() for n in ast.walk(tree) if isinstance(n, ast.arguments) for a in n.args + n.kwonlyargs}
    assert not names & {"environ", "getenv"}
    assert not any("token" in n for n in names)
    assert "HF_TOKEN" not in src
