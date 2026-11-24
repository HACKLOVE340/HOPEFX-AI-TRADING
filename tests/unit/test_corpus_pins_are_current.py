# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A file the assistant quotes may not change without its pin changing.

The pins (``ai/assistant/corpus_pins.toml``) are committed, so an edit to
platform_facts.md, the page catalogue, an allow-listed guide or a T0/T1 entry
of docs/REGISTRY.toml must regenerate them in the SAME commit; otherwise that
source silently drops out of chat in production.
"""

from __future__ import annotations

from ai.assistant import corpus_sources as cs

_FIX = (
    "Re-approve deliberately, in the same commit as the edit:\n"
    '    python scripts/corpus_pins.py --reapprove --actor <you> --reason "<why this text is fine to quote>"'
)


def test_no_covered_file_changed_without_its_pin():
    status = cs.pin_status()
    assert not status["drifted"] and not status["unpinned"], (
        f"covered text changed since it was approved: drifted={status['drifted']} unpinned={status['unpinned']}. {_FIX}"
    )


def test_no_pin_names_a_source_the_manifest_does_not():
    manifest = {s.source_id for s in cs.MANIFEST}
    assert set(cs.load_pins()) <= manifest, "a pin names a source that is not in the manifest"


def test_every_pin_records_who_approved_it_and_why():
    for sid, entry in cs.load_pins_detail().items():
        assert entry["approved_by"].strip() and entry["reason"].strip() and entry["approved_at"], sid
