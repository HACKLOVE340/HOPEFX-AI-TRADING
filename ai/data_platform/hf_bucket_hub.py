# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""``BucketApi`` over the real Hugging Face Storage Buckets calls, on an INJECTED hub object.

``ai/data_platform/hf_bucket.py::HfBucketClient`` needs a ``BucketApi``
(``put_object``, ``get_object``, ``list_objects``, ``delete_object``,
``usage``). This module supplies one, mapped onto the huggingface_hub bucket
functions as documented for huggingface_hub v2.5 (read at source on
2026-12-04: https://huggingface.co/docs/huggingface_hub/guides/buckets and
https://huggingface.co/docs/hub/storage-buckets):

* write  -> ``batch_bucket_files(bucket_id, add=[(raw_bytes, path)])``
* delete -> ``batch_bucket_files(bucket_id, delete=[path])``
* read   -> ``download_bucket_files(bucket_id, files=[(path, local_path)])``
  into a private temporary directory that is removed afterwards
* list / usage -> ``list_bucket_tree(bucket_id, prefix=..., recursive=True)``,
  files only, filtered to the prefix again on our side; usage is the sum of
  file sizes under the prefix, never ``bucket_info().size`` (whole bucket).

**Unverified against the live API:** these shapes come from the documentation;
no call has been made to the Hub from this repository. huggingface_hub is not
installed here. ``from_huggingface_hub`` imports it lazily; the hub object it
builds finds its own credentials, which this module never reads, stores or logs.

Safety, on top of ``Placement``'s boundary guard (which still decides which
data classes may leave at all -- restricted classes never do):

* **writes and deletes need their own per-run ``BoundaryApproval``** given at
  construction (approver != proposer, unexpired, bounded); ``max_uses`` and
  ``byte_budget`` are spent per call, and an approval that expires mid-run
  stops further writes. Without one the adapter is read-only. The budget is
  counted PER ADAPTER INSTANCE: a second ``HubBucketApi`` built with the same
  approval starts a fresh count, so ``max_uses=1`` is not single-use across
  instances (``Placement`` keys its own spend on ``run_id``);
* the pre-existing project bucket (``*/multimodal-knowledge-agent*``) can never
  be opened for writing, whatever approval is offered;
* nothing in this module opens a socket: every network call goes through the
  injected object, so tests run a fake.
"""

from __future__ import annotations

import re
import tempfile
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, Protocol

from ai.data_platform.placement import BoundaryApproval

_BUCKET_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*")
#: The earlier project's bucket. Directive 63 and the owner: it stays untouched.
_PROTECTED = re.compile(r"^[^/]+/multimodal-knowledge-agent", re.IGNORECASE)


class WriteNotApproved(PermissionError):
    """A write or delete without a valid, unspent per-run approval."""


class ProtectedBucket(PermissionError):
    """The bucket may be read but never written or deleted from."""


class HubBuckets(Protocol):
    """The subset of the huggingface_hub bucket API this adapter calls."""

    def batch_bucket_files(self, bucket_id: str, *, add: Any = None, delete: Any = None) -> Any: ...
    def download_bucket_files(self, bucket_id: str, *, files: Any) -> Any: ...
    def list_bucket_tree(
        self, bucket_id: str, *, prefix: str | None = None, recursive: bool = True
    ) -> Iterable[Any]: ...


class HubBucketApi:
    """``BucketApi`` for one bucket; read-only unless built with a write approval."""

    def __init__(
        self,
        hub: HubBuckets,
        bucket_id: str,
        *,
        write_approval: BoundaryApproval | None = None,
        now: Callable[[], float] = time.time,
        scratch_dir: str | Path | None = None,
    ) -> None:
        if not isinstance(bucket_id, str) or not _BUCKET_ID.fullmatch(bucket_id) or ".." in bucket_id:
            raise ValueError("bucket_id must be '<namespace>/<name>'")
        if write_approval is not None:
            if _PROTECTED.match(bucket_id):
                raise ProtectedBucket(f"{bucket_id!r} is the existing project bucket; it is never written")
            if bad := write_approval.problems(float(now())):
                raise WriteNotApproved("invalid approval: " + "; ".join(bad))
        self._hub = hub
        self.bucket_id = bucket_id
        self._approval = write_approval
        self._now = now
        self._scratch = None if scratch_dir is None else Path(scratch_dir)
        self._uses = 0
        self._bytes = 0

    # -- write authorisation ----------------------------------------------------
    def _spend(self, size: int, op: str) -> None:
        ap = self._approval
        if ap is None:
            raise WriteNotApproved(f"{op} refused: this adapter was built without a write approval")
        if bad := ap.problems(float(self._now())):
            raise WriteNotApproved(f"{op} refused: " + "; ".join(bad))
        if ap.max_uses is not None and self._uses + 1 > ap.max_uses:
            raise WriteNotApproved(f"{op} refused: approval exhausted (max_uses)")
        if ap.byte_budget is not None and self._bytes + size > ap.byte_budget:
            raise WriteNotApproved(f"{op} refused: approval exhausted (byte_budget)")
        self._uses += 1
        self._bytes += size

    # -- BucketApi ----------------------------------------------------------------
    def put_object(self, key: str, data: bytes) -> None:
        if not isinstance(data, bytes):
            raise TypeError("data must be bytes")
        self._spend(len(data), "put")
        self._hub.batch_bucket_files(self.bucket_id, add=[(data, key)])

    def delete_object(self, key: str) -> None:
        self._spend(0, "delete")
        self._hub.batch_bucket_files(self.bucket_id, delete=[key])

    def get_object(self, key: str) -> bytes:
        with tempfile.TemporaryDirectory(dir=self._scratch) as tmp:
            local = Path(tmp) / "object"
            self._hub.download_bucket_files(self.bucket_id, files=[(key, str(local))])
            return local.read_bytes()

    def _files(self, prefix: str) -> list[tuple[str, int]]:
        out = []
        for item in self._hub.list_bucket_tree(self.bucket_id, prefix=prefix, recursive=True):
            path = getattr(item, "path", None)
            if getattr(item, "type", "file") != "file" or not isinstance(path, str) or not path.startswith(prefix):
                continue
            out.append((path, int(getattr(item, "size", 0) or 0)))
        return out

    def list_objects(self, prefix: str) -> list[str]:
        return [p for p, _ in self._files(prefix)]

    def usage(self, prefix: str) -> int:
        """Bytes stored under ``prefix`` only (never the whole bucket)."""
        return sum(size for _, size in self._files(prefix))


def from_huggingface_hub(
    bucket_id: str, *, write_approval: BoundaryApproval | None = None, now: Callable[[], float] = time.time
) -> HubBucketApi:
    """Build the adapter on a real ``huggingface_hub.HfApi`` (lazy import; needs the package installed).

    The ``HfApi`` object locates its own credentials; this function passes none
    and reads none. Making the call is a boundary crossing: under directive 63 a
    run that writes needs the owner's approval for that run.
    """
    from huggingface_hub import HfApi  # optional dependency, imported only on use

    return HubBucketApi(HfApi(), bucket_id, write_approval=write_approval, now=now)


__all__ = ["HubBucketApi", "HubBuckets", "ProtectedBucket", "WriteNotApproved", "from_huggingface_hub"]
