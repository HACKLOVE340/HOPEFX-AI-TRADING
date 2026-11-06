# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""One declaration for "the sha256 of the active model artifact".

Measured 2026-10-13, on the shipped artifact: the sidecar carries

    "artifact_sha256": "dc7454d8b0cae44e34d2d6b2f2882021e24a01062500cf30792447b546c87ed4"  # alias

which is **exactly** the artifact's recomputed digest and exactly the active
registry entry's ``sha256`` — and two of the four readers asked for a different
key, ``model_sha256``. So `python -m ml.verify_model` failed with

    [1] advanced_oos_meta.json model_sha256 is missing or mismatches active artifact
    [2] advanced_oos_meta.json model_sha256 is missing or disagrees with active artifact

while every other promotion check — Sharpe gate, trade count, state, horizon,
oos_accuracy — passed. **Gate D could not be passed by an artifact produced by the
path that wrote this sidecar**, which is the mirror image of a control that cannot
fail: a control that cannot pass. The same read sat in
``portfolio/strategy_allocator``, which is why every start-up logged *"Production
pod not seeded: active model artifact mismatch"* — not a mismatch, a lookup miss.
Meanwhile ``ml/inference_engine`` read ``artifact_sha256`` (and skipped the check
entirely when the key was absent), and ``ml/train_advanced`` wrote ``model_sha256``.

This module is the single declaration of the field set and the single reader.

**Which name is canonical, and why.** ``model_sha256``: it is what the only writer
in the tree produces (``ml/train_advanced.py``, computed from the artifact's bytes
at save time), so it is the name the *next* artifact will carry.
``artifact_sha256`` is the alias, and it is not hypothetical — the **shipped**
sidecar carries it (and matches byte-for-byte), and ``ml/inference_engine`` reads
it. Both are read everywhere now; nothing writes the alias.

A sidecar that carries both, disagreeing, is treated as no digest at all — a
contradiction between two records of the same fact is not a fact, and the repo's
rule is that an unmeasured value is absent, never a guess.
"""

from __future__ import annotations

from typing import Any, Mapping

#: Canonical first (what the trainer writes), alias second (what the shipped
#: sidecar and the serving path use). Both are read; only the first is written.
SIDECAR_DIGEST_FIELDS: tuple[str, ...] = ("model_sha256", "artifact_sha256")

CANONICAL_DIGEST_FIELD = SIDECAR_DIGEST_FIELDS[0]


def sidecar_digest(metadata: Any) -> tuple[str | None, str]:
    """The digest a model sidecar records, and why if it records none.

    Returns ``(digest, "")`` when exactly one value is recorded under a known
    field name and ``(None, reason)`` otherwise — including when two known fields
    are present and disagree, which is reported rather than resolved by picking
    one.
    """
    if not isinstance(metadata, Mapping):
        return None, "the sidecar is not a mapping"

    recorded: list[tuple[str, str]] = []
    for field in SIDECAR_DIGEST_FIELDS:
        value = metadata.get(field)
        if value is None:
            continue
        if not isinstance(value, str) or not value.strip():
            return None, f"the sidecar's {field} is not a non-empty string"
        recorded.append((field, value.strip()))

    if not recorded:
        return None, "the sidecar records no artifact digest (looked for " + " / ".join(SIDECAR_DIGEST_FIELDS) + ")"

    values = {value for _, value in recorded}
    if len(values) > 1:
        names = ", ".join(f"{field}={value[:12]}…" for field, value in recorded)
        return None, f"the sidecar records two different digests ({names})"

    return recorded[0][1], ""


def recorded_digest_fields(metadata: Any) -> tuple[str, ...]:
    """Which known field names carry a digest, whether or not they agree.

    Needed by the one caller whose policy allows a sidecar to record *no* digest:
    "no digest" and "two digests that contradict each other" both make
    :func:`sidecar_digest` return ``None``, and a control must not treat a
    contradiction as an absence.
    """
    if not isinstance(metadata, Mapping):
        return ()
    return tuple(
        field for field in SIDECAR_DIGEST_FIELDS if isinstance(metadata.get(field), str) and metadata[field].strip()
    )


def digest_matches(metadata: Any, actual_digest: str) -> tuple[bool, str]:
    """Does the sidecar's recorded digest equal *actual_digest*?

    The one place a caller should ask, so a field rename cannot silently disable
    the check in one reader and not another.
    """
    recorded, why = sidecar_digest(metadata)
    if recorded is None:
        return False, why
    if recorded != actual_digest:
        return False, (f"the sidecar records {recorded[:12]}… but the artifact's digest is {str(actual_digest)[:12]}…")
    return True, ""


__all__ = [
    "CANONICAL_DIGEST_FIELD",
    "SIDECAR_DIGEST_FIELDS",
    "digest_matches",
    "recorded_digest_fields",
    "sidecar_digest",
]
