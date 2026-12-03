# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Hugging Face Storage Bucket adapter for the knowledge vault (no network, no token).

A Storage Bucket is S3-like object storage that is NON-versioned and mutable:
an overwrite or a delete is final. This module adapts one to the ``HfClient``
interface that ``HfPrivateRepoBackend`` expects, on top of an INJECTED
``BucketApi``. It imports no hub library, makes no network call and never sees
a token: whoever builds the ``BucketApi`` owns the credentials.

Safety rules enforced here (and proved by tests with a fake bucket that already
holds unrelated "existing project" objects):

* every key is forced under one configured prefix; a key that would resolve
  outside it (traversal, absolute, empty, NUL, backslash, symlink-like or
  non-whitelisted segment) is refused, so objects under other prefixes are
  never read, listed, overwritten or deleted;
* keys are content-addressed (the last segment is the sha256 of the bytes). A
  write never replaces an existing key with different bytes, and a key
  collision with a different hash is refused;
* ``delete_file`` is refused unless it runs inside ``armed_delete(audit_ref)``,
  which ``HfPrivateRepoBackend.delete`` opens only on the audited two-person
  path;
* which data may be written at all is decided by ``Placement``'s boundary guard,
  not here.
"""

from __future__ import annotations

import contextlib
import hashlib
import re
from collections.abc import Iterator
from typing import Protocol

from ai.data_platform.placement import CorruptObject, UnsafePath

_SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_SHA = re.compile(r"[0-9a-f]{64}")


class KeyCollision(RuntimeError):
    """The key already holds different bytes; a non-versioned bucket would lose them."""


class DeleteNotAuthorized(PermissionError):
    """A delete was attempted outside the audited two-person path."""


class BucketApi(Protocol):
    """What the adapter needs from an injected bucket client (keys are full bucket keys)."""

    def put_object(self, key: str, data: bytes) -> None: ...
    def get_object(self, key: str) -> bytes: ...
    def list_objects(self, prefix: str) -> list[str]: ...
    def delete_object(self, key: str) -> None: ...
    def usage(self, prefix: str) -> int:
        """Bytes stored under ``prefix`` only (never the whole bucket)."""
        ...


def _clean_segments(path: str, *, what: str) -> list[str]:
    if not isinstance(path, str) or not path:
        raise UnsafePath(f"empty {what}")
    if path.startswith("/") or path.endswith("/"):
        raise UnsafePath(f"absolute or directory-like {what}")
    parts = path.split("/")
    for seg in parts:
        if not _SEGMENT.fullmatch(seg) or set(seg) == {"."} or ".." in seg:
            raise UnsafePath(f"unsafe segment in {what}")
    return parts


class HfBucketClient:
    """``HfClient`` over a ``BucketApi``, confined to ``prefix`` (e.g. ``vault``)."""

    def __init__(self, api: BucketApi, *, prefix: str) -> None:
        self._api = api
        self._prefix = "/".join(_clean_segments(prefix, what="prefix")) + "/"
        self._armed: str | None = None

    # -- key handling --------------------------------------------------------
    def _key(self, path: str) -> str:
        parts = _clean_segments(path, what="path")
        if not _SHA.fullmatch(parts[-1]):
            raise UnsafePath("keys are content-addressed: the last segment must be a sha256")
        key = self._prefix + "/".join(parts)
        if not key.startswith(self._prefix):  # defensive; segments are whitelisted
            raise UnsafePath("key resolves outside the prefix")
        return key

    # -- HfClient ------------------------------------------------------------
    def upload_file(self, path_in_repo: str, data: bytes) -> None:
        key = self._key(path_in_repo)
        name = key.rsplit("/", 1)[-1]
        if hashlib.sha256(data).hexdigest() != name:
            raise CorruptObject("bytes do not hash to the key's sha256")
        if key in set(self._own_keys()):
            existing = self._api.get_object(key)
            if hashlib.sha256(existing).hexdigest() != name:
                raise KeyCollision("key holds different bytes; refusing to overwrite on a non-versioned bucket")
            return  # same bytes: no write at all
        self._api.put_object(key, data)

    def download_file(self, path_in_repo: str) -> bytes:
        return self._api.get_object(self._key(path_in_repo))

    def list_files(self) -> list[str]:
        """Paths relative to the prefix; anything the API returns outside it is dropped."""
        return [k[len(self._prefix) :] for k in self._own_keys()]

    def repo_size(self) -> int:
        return int(self._api.usage(self._prefix))

    def delete_file(self, path_in_repo: str) -> None:
        key = self._key(path_in_repo)
        if self._armed is None:
            raise DeleteNotAuthorized("delete is only allowed on the audited two-person path")
        self._api.delete_object(key)

    @contextlib.contextmanager
    def armed_delete(self, audit_ref: str) -> Iterator[None]:
        """Allow ``delete_file`` for the duration of one audited delete."""
        if not isinstance(audit_ref, str) or not audit_ref.strip():
            raise DeleteNotAuthorized("an audit reference is required")
        self._armed = audit_ref
        try:
            yield
        finally:
            self._armed = None

    def _own_keys(self) -> list[str]:
        return [k for k in self._api.list_objects(self._prefix) if isinstance(k, str) and k.startswith(self._prefix)]
