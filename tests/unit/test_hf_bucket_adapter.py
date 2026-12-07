"""HfBucketClient: prefix confinement, content-addressed writes, audited delete (fake bucket only).

Run with: pytest --noconftest tests/unit/test_hf_bucket_adapter.py
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from ai.data_platform.hf_bucket import DeleteNotAuthorized, HfBucketClient, KeyCollision
from ai.data_platform.placement import (
    BoundaryApproval,
    CorruptObject,
    HfPrivateRepoBackend,
    LocalVolumeBackend,
    Placement,
    UnsafePath,
    default_zones,
)

PROJECT = {
    "multimodal-knowledge-agent-data/shard-0001.bin": b"P" * 100,
    "multimodal-knowledge-agent-data/index.json": b"{}",
    "vault-old/ab/" + "0" * 64: b"older vault-like object outside the prefix",
    "vaultx/objects/ab/" + "1" * 64: b"sibling prefix that merely starts with the same letters",
}


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class FakeBucket:
    """Non-versioned mutable bucket pre-populated with 'existing project' objects. Records every touch."""

    def __init__(self, existing: dict[str, bytes], *, ignore_prefix: bool = False) -> None:
        self.objects = dict(existing)
        self.ignore_prefix = ignore_prefix
        self.touched: list[tuple[str, str]] = []

    def put_object(self, key: str, data: bytes) -> None:
        self.touched.append(("put", key))
        self.objects[key] = data

    def get_object(self, key: str) -> bytes:
        self.touched.append(("get", key))
        return self.objects[key]

    def list_objects(self, prefix: str) -> list[str]:
        self.touched.append(("list", prefix))
        return list(self.objects) if self.ignore_prefix else [k for k in self.objects if k.startswith(prefix)]

    def delete_object(self, key: str) -> None:
        self.touched.append(("delete", key))
        del self.objects[key]

    def usage(self, prefix: str) -> int:
        return sum(len(v) for k, v in self.objects.items() if k.startswith(prefix))


def client(bucket: FakeBucket, prefix: str = "vault") -> HfBucketClient:
    return HfBucketClient(bucket, prefix=prefix)


def key_for(data: bytes, area: str = "objects") -> str:
    return f"{area}/{sha(data)[:2]}/{sha(data)}"


def untouched(bucket: FakeBucket) -> bool:
    return all(bucket.objects[k] == v for k, v in PROJECT.items())


# ------------------------------------------------------------------ happy path
def test_roundtrip_lands_only_under_the_prefix():
    b = FakeBucket(PROJECT)
    c = client(b)
    data = b"hello bucket"
    c.upload_file(key_for(data), data)
    assert c.download_file(key_for(data)) == data
    assert c.list_files() == [key_for(data)]
    assert f"vault/{key_for(data)}" in b.objects
    assert c.repo_size() == len(data)  # usage counts the prefix only, not the 1.11 GB of existing project data
    assert untouched(b)


# ------------------------------------------------------------ prefix confinement
@pytest.mark.parametrize(
    "bad",
    [
        "",
        "/etc/" + "a" * 64,
        "../multimodal-knowledge-agent-data/" + "a" * 64,
        "objects/../../vault-old/ab/" + "0" * 64,
        "objects/./ab/" + "a" * 64,
        "objects//ab/" + "a" * 64,
        "objects/ab/" + "a" * 64 + "/",
        "objects\\ab\\" + "a" * 64,
        "objects/ab/" + "a" * 63 + "\x00",
        "objects/~root/" + "a" * 64,
        "objects/%2e%2e/" + "a" * 64,
        "objects/ab/..hidden",
        "objects/ab/not-a-sha",
        "objects/ab/" + "A" * 64,
        "vault/objects/ab/" + "a" * 64 + "\n",
    ],
)
def test_unsafe_keys_are_refused_on_every_operation(bad):
    b = FakeBucket(PROJECT)
    c = client(b)
    for op in (
        lambda: c.upload_file(bad, b"x"),
        lambda: c.download_file(bad),
        lambda: c.delete_file(bad),
    ):
        with pytest.raises(UnsafePath):
            op()
    assert b.touched == [] and untouched(b)


@pytest.mark.parametrize("bad", ["", "/", "/abs", "../x", "vault/..", "a//b", "a\x00b", "a/./b", "vault/"])
def test_unsafe_prefix_refused_at_construction(bad):
    with pytest.raises(UnsafePath):
        HfBucketClient(FakeBucket(PROJECT), prefix=bad)


@pytest.mark.parametrize("ignore_prefix", [False, True])
def test_list_never_exposes_objects_outside_the_prefix(ignore_prefix):
    b = FakeBucket(PROJECT, ignore_prefix=ignore_prefix)  # a sloppy API that returns everything
    c = client(b)
    data = b"mine"
    c.upload_file(key_for(data), data)
    assert c.list_files() == [key_for(data)]
    assert all("multimodal" not in f and "vault-old" not in f and "vaultx" not in f for f in c.list_files())
    assert untouched(b)


def test_sibling_prefix_with_same_letters_is_not_inside_the_prefix():
    b = FakeBucket(PROJECT, ignore_prefix=True)
    c = client(b)
    assert c.list_files() == []  # "vaultx/..." and "vault-old/..." do not start with "vault/"
    with pytest.raises(UnsafePath):
        c.download_file("../vaultx/objects/ab/" + "1" * 64)


def test_through_placement_nothing_outside_the_prefix_is_read_listed_overwritten_or_deleted(tmp_path):
    b = FakeBucket(PROJECT)
    ap = BoundaryApproval("run-9", "agent", "owner", "approved", 1e12, max_uses=None, byte_budget=10_000)
    p = Placement(
        {
            "local": LocalVolumeBackend(tmp_path / "v", capacity_bytes=10_000),
            "hf": HfPrivateRepoBackend(client(b), 10_000),
        },
        default_zones({}),
        now=lambda: 0.0,
    )
    loc = p.put(
        b"doc", zone="raw_documents", kind="document", actor="a", boundary_class="public_reference", approval=ap
    )
    assert loc.backend == "hf" and p.get(loc.sha256) == b"doc"
    pid = p.propose_delete(loc.sha256, proposer="a", reason="cleanup")
    p.approve_delete(pid, approver="b")  # the existing two-person audited path
    assert not any(k.startswith("vault/objects/") for k in b.objects)
    outside = [(op, k) for op, k in b.touched if op != "list" and not k.startswith("vault/")]
    assert outside == []
    assert all(pref.startswith("vault/") for op, pref in b.touched if op == "list")
    assert untouched(b)


# ----------------------------------------------- non-versioned: never overwrite
def test_key_collision_with_different_bytes_is_refused_and_bucket_unchanged():
    data = b"the real bytes"
    k = f"vault/{key_for(data)}"
    b = FakeBucket({**PROJECT, k: b"tampered or foreign bytes"})
    c = client(b)
    with pytest.raises(KeyCollision):
        c.upload_file(key_for(data), data)
    assert b.objects[k] == b"tampered or foreign bytes"
    assert ("put", k) not in b.touched


def test_same_bytes_again_writes_nothing():
    data = b"idempotent"
    b = FakeBucket(PROJECT)
    c = client(b)
    c.upload_file(key_for(data), data)
    n = sum(1 for op, _ in b.touched if op == "put")
    c.upload_file(key_for(data), data)
    assert sum(1 for op, _ in b.touched if op == "put") == n


def test_bytes_must_hash_to_the_key():
    b = FakeBucket(PROJECT)
    with pytest.raises(CorruptObject):
        client(b).upload_file(key_for(b"claimed"), b"different")
    assert not any(op == "put" for op, _ in b.touched)


# ----------------------------------------------------------------------- delete
def test_delete_requires_the_audited_path():
    data = b"final"
    b = FakeBucket(PROJECT)
    c = client(b)
    c.upload_file(key_for(data), data)
    with pytest.raises(DeleteNotAuthorized):
        c.delete_file(key_for(data))
    assert f"vault/{key_for(data)}" in b.objects
    with pytest.raises(DeleteNotAuthorized):
        with c.armed_delete("  "):
            pass
    with c.armed_delete("audit-ref-1"):
        c.delete_file(key_for(data))
    assert f"vault/{key_for(data)}" not in b.objects
    with pytest.raises(DeleteNotAuthorized):  # disarmed again afterwards
        c.delete_file(key_for(data))
    assert untouched(b)


def test_backend_delete_arms_the_client_only_with_an_audit_ref():
    data = b"bye"
    b = FakeBucket(PROJECT)
    backend = HfPrivateRepoBackend(client(b), 10_000)
    backend.put(sha(data), data)
    with pytest.raises(ValueError):
        backend.delete(sha(data), audit_ref="")
    assert backend.exists(sha(data))
    backend.delete(sha(data), audit_ref="intent-1")
    assert not backend.exists(sha(data)) and untouched(b)


def test_adapter_has_no_hub_import_network_or_token_handling():
    import ast

    src = Path("ai/data_platform/hf_bucket.py").read_text()
    tree = ast.parse(src)
    mods = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    mods |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert not mods & {"huggingface_hub", "requests", "urllib", "socket", "httpx", "os", "sys", "subprocess"}
    names = {n.id.lower() for n in ast.walk(tree) if isinstance(n, ast.Name)}
    names |= {n.attr.lower() for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not names & {"environ", "getenv"} and not any("token" in n for n in names)
    assert "HF_TOKEN" not in src
