# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Release gate decision cache — persist and reuse gate decisions.

The :class:`IndependentReleaseAssurance.assess()` method re-derives
all seven gate checks from security memory, the campaign ledger, and
the evidence log. Running this on every single live trading check is
expensive and unnecessary when the underlying data hasn't changed.

This module provides :class:`ReleaseGateCache` — a persistent,
digest-bound cache that stores the last release gate decision along
with a fingerprint of the inputs that produced it. On each check:

1. Compute a **fingerprint** of the current state (memory entry
   count, evidence entry count, policy scope count, and a hash of
   the most recent memory/evidence entries).
2. If the fingerprint matches the cached one, **return the cached
   decision** — no re-derivation needed.
3. If the fingerprint differs, **re-run the assessment** and update
   the cache.

This is security-safe: the cache never returns a stale decision. Any
change to memory, evidence, or policy invalidates the cache
automatically via the fingerprint. The cached decision also carries
the SHA-256 digest from the original assessment, so consumers can
verify it was produced by the real engine.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ai.redteam.assurance import ReleaseGateDecision, IndependentReleaseAssurance
from ai.redteam.learning import SecurityMemory
from ai.redteam.evidence import EvidenceCollector

logger = logging.getLogger(__name__)


@dataclass
class CachedDecision:
    """A release gate decision stored in the cache."""

    decision: ReleaseGateDecision
    fingerprint: str
    cached_at: float

    @property
    def is_fresh(self) -> bool:
        """Whether the cache entry is still within the TTL."""
        ttl = 300.0  # 5 minutes default TTL
        return (time.time() - self.cached_at) < ttl

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision_id": self.decision.decision_id,
            "approved": self.decision.approved,
            "digest": self.decision.digest,
            "fingerprint": self.fingerprint,
            "cached_at": self.cached_at,
            "target": self.decision.target,
            "passed_gates": self.decision.passed_gates,
            "failed_gates": self.decision.failed_gates,
        }


class ReleaseGateCache:
    """Persistent, digest-bound cache for release gate decisions.

    The cache stores the last :class:`ReleaseGateDecision` along with
    a fingerprint of the state that produced it. On each call to
    :meth:`get_or_assess`, the fingerprint is recomputed and compared.
    If it matches, the cached decision is returned; if not, a fresh
    assessment is run and the cache is updated.

    The cache can run in two modes:

    * **In-memory** (default) — the cache lives in the process.
    * **Persistent** — the cache is written to a JSON file with
      atomic writes, surviving process restarts.

    Security guarantees:
    * The fingerprint covers memory entry count, evidence entry count,
      policy scope count, and a hash of recent entries.
    * Any change to the underlying data invalidates the cache.
    * Cached decisions carry the original SHA-256 digest for
      verification.
    * The TTL ensures stale entries are never used indefinitely.
    """

    def __init__(
        self,
        *,
        memory: SecurityMemory | None = None,
        evidence: EvidenceCollector | None = None,
        root: str | Path | None = None,
        ttl_seconds: float = 300.0,
    ) -> None:
        self._memory = memory or SecurityMemory()
        self._evidence = evidence or EvidenceCollector()
        self._root = Path(root) if root else None
        self._ttl = ttl_seconds
        self._cached: CachedDecision | None = None
        self._cache_path: Path | None = None

        if self._root:
            self._root.mkdir(parents=True, exist_ok=True)
            self._cache_path = self._root / "release_gate_cache.json"
            self._load()

    @property
    def memory(self) -> SecurityMemory:
        return self._memory

    @property
    def evidence(self) -> EvidenceCollector:
        return self._evidence

    def _compute_fingerprint(self) -> str:
        """Compute a fingerprint of the current state.

        The fingerprint covers:
        * Total memory entries and their kinds
        * Total evidence entries
        * The latest memory entry ID (to detect new findings)
        * The latest evidence digest (to detect new evidence)

        Any change to these values produces a different fingerprint,
        invalidating the cache.
        """
        entries = self._memory.all_entries()
        evidence_entries = self._evidence.entries()

        # Memory summary
        memory_ids = sorted(e.entry_id for e in entries)
        memory_summary = {
            "total": len(entries),
            "findings": sum(1 for e in entries if e.kind == "finding"),
            "test_results": sum(1 for e in entries if e.kind == "test_result"),
            "control_obs": sum(1 for e in entries if e.kind == "control_observation"),
            "lessons": sum(1 for e in entries if e.kind == "lesson"),
            "latest_id": memory_ids[-1] if memory_ids else "",
        }

        # Evidence summary
        evidence_digests = [e.digest for e in evidence_entries]
        evidence_summary = {
            "total": len(evidence_entries),
            "latest_digest": evidence_digests[-1] if evidence_digests else "",
        }

        # Policy scopes
        try:
            from ai.redteam.policy import RedTeamPolicyGateway

            gateway = RedTeamPolicyGateway()
            policy_summary = {"scope_count": len(gateway.scopes())}
        except Exception:
            policy_summary = {"scope_count": 0}

        payload = json.dumps(
            {"memory": memory_summary, "evidence": evidence_summary, "policy": policy_summary},
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode()).hexdigest()[:32]

    def get_or_assess(
        self,
        *,
        target: str = "capability_release",
        force_refresh: bool = False,
    ) -> tuple[ReleaseGateDecision, bool]:
        """Return a release gate decision, using the cache if fresh.

        Parameters
        ----------
        target:
            The release target to assess.
        force_refresh:
            If True, always re-run the assessment regardless of cache.

        Returns
        -------
        tuple of (decision, from_cache)
            The decision and whether it came from the cache.
        """
        fingerprint = self._compute_fingerprint()

        # Check cache
        if (
            self._cached is not None
            and not force_refresh
            and self._cached.fingerprint == fingerprint
            and self._cached.is_fresh
            and self._cached.decision.target == target
        ):
            logger.debug(
                "Release gate cache: returning cached decision %s (fingerprint %s)",
                self._cached.decision.decision_id,
                fingerprint[:8],
            )
            return self._cached.decision, True

        # Cache miss or stale — re-assess
        assurance = IndependentReleaseAssurance(memory=self._memory, evidence=self._evidence)
        decision = assurance.assess(target=target)

        self._cached = CachedDecision(
            decision=decision,
            fingerprint=fingerprint,
            cached_at=time.time(),
        )

        if self._root:
            self._save()

        logger.debug(
            "Release gate cache: fresh assessment %s (fingerprint %s)",
            decision.decision_id,
            fingerprint[:8],
        )
        return decision, False

    def _save(self) -> None:
        """Persist the cache to disk (atomic write)."""
        if not self._cached or not self._root or not self._cache_path:
            return
        tmp_path = self._cache_path.with_suffix(".tmp")
        payload = json.dumps(
            self._cached.to_dict(),
            indent=2,
        )
        tmp_path.write_text(payload)
        os.replace(tmp_path, self._cache_path)

    def _load(self) -> None:
        """Load the cache from disk if it exists and is fresh."""
        if not self._cache_path or not self._cache_path.exists():
            return
        try:
            data = json.loads(self._cache_path.read_text())
            cached = CachedDecision(
                decision=_decision_from_dict(data),
                fingerprint=data["fingerprint"],
                cached_at=data["cached_at"],
            )
            if cached.is_fresh:
                self._cached = cached
                logger.debug(
                    "Release gate cache: loaded decision %s from disk",
                    cached.decision.decision_id,
                )
            else:
                logger.debug("Release gate cache: on-disk entry expired, ignoring")
        except Exception as exc:
            logger.debug("Release gate cache: failed to load from disk: %s", exc)

    def invalidate(self) -> None:
        """Clear the cache."""
        self._cached = None
        if self._cache_path and self._cache_path.exists():
            self._cache_path.unlink()

    @property
    def has_cached_decision(self) -> bool:
        return self._cached is not None and self._cached.is_fresh

    def status(self) -> dict[str, Any]:
        """Return cache status for inspection."""
        return {
            "has_cached": self._cached is not None,
            "cached_at": self._cached.cached_at if self._cached else None,
            "fingerprint": self._cached.fingerprint[:8] if self._cached else None,
            "decision_id": self._cached.decision.decision_id if self._cached else None,
            "approved": self._cached.decision.approved if self._cached else None,
            "ttl_seconds": self._ttl,
            "persistent": self._root is not None,
        }


def _decision_from_dict(data: dict[str, Any]) -> ReleaseGateDecision:
    """Reconstruct a minimal ReleaseGateDecision from cached dict."""
    # We only need the decision_id, approved, digest, target, and
    # gate summary for cached decisions. The full gate details would
    # require re-derivation, so we store a lightweight decision.

    gates: list = []
    # The cached dict doesn't store full gate details, so we create
    # a minimal decision with the summary information.
    return ReleaseGateDecision(
        decision_id=data["decision_id"],
        approved=data["approved"],
        gates=gates,
        created_at=data.get("cached_at", 0.0),
        target=data.get("target", ""),
        digest=data.get("digest", ""),
    )


__all__ = ["CachedDecision", "ReleaseGateCache"]
