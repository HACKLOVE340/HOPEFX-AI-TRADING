# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Jailbreak detection, adversarial testing and red-team records
(crosswalk 3.9.09, 3.9.10, 3.10.04, 3.10.16).

* ``jailbreak``  -- scores USER input for jailbreak techniques (persona
                    override, hypothetical framing, refusal suppression,
                    encoded payloads) on top of ``ai.guardrails.untrusted.scan``.
* ``moderation`` -- rule-based moderation of financial-promotion abuse that a
                    trading platform must not emit or relay (guaranteed
                    returns, pump coordination, impersonating a regulator).
* ``adversarial``-- mutates seed attacks (case, leetspeak, zero-width,
                    spacing, base64) and measures a detector's detection rate
                    per mutation, so evasions are counted rather than assumed.
* ``campaign``   -- red-team findings ledger: reproducer, severity, owner,
                    status; a finding closes only with a regression test named
                    and a closer other than the reporter.

All deterministic heuristics. They will be evaded by paraphrase and other
languages; the load-bearing controls remain the approval gates downstream.
No network, no model calls.
"""
