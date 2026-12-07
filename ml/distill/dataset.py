# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Build a distillation dataset record by record, with provenance and guards.

Every record: source asset id (must be `can_train`), teacher id + pinned
revision, generation params, seed. Deduplicated by content hash. A prompt whose
hash is in the frozen held-out eval set is REFUSED (contamination guard; the
eval harness supplies hashes, this module does not import it). Every field is
scanned for credentials by an injected scanner (`ml` may not import `ai`; pass
`ai.guardrails.output.scan_output`, which raises on a credential).
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from typing import Any

from ml.distill.plan import check_teacher_source
from ml.training_clearance import can_train

_REVISION = re.compile(r"[0-9a-f]{7,64}")


class ContaminatedPrompt(ValueError):
    """The prompt's hash is in the held-out eval set."""


class SecretInRecord(ValueError):
    """The scanner found a credential; the record was not stored."""


class AssetNotTrainable(PermissionError):
    """The source asset is unknown or not `can_train`."""


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip().lower()


def prompt_hash(prompt: str) -> str:
    """sha256 of the NFC-normalised, whitespace-collapsed, lower-cased prompt."""
    return hashlib.sha256(_normalise(prompt).encode("utf-8")).hexdigest()


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class DistillRecord:
    content_hash: str
    prompt: str
    teacher_output: str
    source_asset_id: str
    source_asset_sha256: str
    teacher_id: str
    teacher_revision: str
    generation_params: Mapping[str, Any]
    seed: int


class DistillDatasetBuilder:
    def __init__(
        self,
        *,
        teacher_id: str,
        teacher_revision: str,
        teacher_source_kind: str,
        assets: Mapping[str, Any],
        held_out_hashes: Collection[str],
        secret_scanner: Callable[[str], None],
    ) -> None:
        if not teacher_id.strip():
            raise ValueError("teacher_id is required")
        check_teacher_source(teacher_id, teacher_source_kind)  # PlanError (a ValueError) for hosted APIs
        if not _REVISION.fullmatch(teacher_revision or ""):
            raise ValueError("teacher_revision must be a pinned hex commit")
        if not held_out_hashes:
            raise ValueError("a non-empty held-out eval hash set is required (fail closed)")
        if not callable(secret_scanner):
            raise TypeError("secret_scanner must be callable (e.g. ai.guardrails.output.scan_output)")
        self._teacher_id = teacher_id
        self._revision = teacher_revision
        self._assets = dict(assets)
        self._held_out = frozenset(held_out_hashes)
        self._scan = secret_scanner
        self._records: dict[str, DistillRecord] = {}
        self.duplicates = 0
        self.refusals: list[tuple[str, str]] = []

    def __len__(self) -> int:
        return len(self._records)

    def records(self) -> list[DistillRecord]:
        return sorted(self._records.values(), key=lambda r: r.content_hash)

    def sha256(self) -> str:
        """Order-independent hash of the dataset content."""
        return _sha("\n".join(sorted(self._records)))

    def _refuse(self, kind: str, exc: Exception) -> Exception:
        self.refusals.append((kind, str(exc)))
        return exc

    def _scan_all(self, prompt: str, output: str, params: Mapping[str, Any]) -> None:
        leaves = [prompt, output, json.dumps(dict(params), sort_keys=True, default=str)]
        leaves += [str(k) for k in params] + [str(v) for v in params.values()]
        for leaf in leaves:
            try:
                self._scan(leaf)
            except Exception as exc:  # the scanner's own error type is not ours to know
                raise SecretInRecord("a credential-shaped value was found; record refused") from exc

    def add(
        self,
        *,
        prompt: str,
        teacher_output: str,
        source_asset_id: str,
        generation_params: Mapping[str, Any],
        seed: int,
    ) -> DistillRecord | None:
        """Store one record; None means an identical record already exists. Refusals raise."""
        if not isinstance(prompt, str) or not prompt.strip() or not isinstance(teacher_output, str):
            raise ValueError("prompt must be non-empty text and teacher_output text")
        if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
            raise ValueError("seed must be a non-negative int")
        asset = self._assets.get(source_asset_id)
        if asset is None or not can_train(asset):
            raise self._refuse(
                "asset", AssetNotTrainable(f"source asset {source_asset_id!r} is unknown or not can_train")
            )
        ph = prompt_hash(prompt)
        if ph in self._held_out or _sha(prompt.strip()) in self._held_out or _sha(prompt) in self._held_out:
            raise self._refuse("contaminated", ContaminatedPrompt("prompt is in the held-out eval set"))
        try:
            self._scan_all(prompt, teacher_output, generation_params)
        except SecretInRecord as exc:
            raise self._refuse("secret", exc) from exc.__cause__
        content = _sha(json.dumps([ph, teacher_output, self._teacher_id, self._revision], ensure_ascii=False))
        if content in self._records:
            self.duplicates += 1
            return None
        rec = DistillRecord(
            content_hash=content,
            prompt=prompt,
            teacher_output=teacher_output,
            source_asset_id=source_asset_id,
            source_asset_sha256=str(getattr(asset, "sha256", "")),
            teacher_id=self._teacher_id,
            teacher_revision=self._revision,
            generation_params=dict(generation_params),
            seed=seed,
        )
        self._records[content] = rec
        return rec
