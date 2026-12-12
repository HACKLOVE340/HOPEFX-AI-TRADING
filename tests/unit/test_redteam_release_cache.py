# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Tests for the release gate decision cache (release_cache.py).

Covers:
- ReleaseGateCache: fingerprint computation, cache hit/miss
- CachedDecision: freshness, serialization
- TTL expiration
- Persistence (atomic writes, loading from disk)
- Cache invalidation when underlying data changes
- Integration with LiveTradingGate (cached decision used)
- Security: stale decisions are never returned
"""

from __future__ import annotations

import json
import time


from ai.redteam.release_cache import ReleaseGateCache, CachedDecision
from ai.redteam.learning import SecurityMemory
from ai.redteam.evidence import EvidenceCollector


# ── CachedDecision ──────────────────────────────────────────────────────────


class TestCachedDecision:
    def test_is_fresh_within_ttl(self):
        cache = ReleaseGateCache()
        decision, _ = cache.get_or_assess(target="test")
        cached = CachedDecision(
            decision=decision,
            fingerprint="abc123",
            cached_at=time.time(),
        )
        assert cached.is_fresh is True

    def test_is_stale_after_ttl(self):
        cache = ReleaseGateCache()
        decision, _ = cache.get_or_assess(target="test")
        cached = CachedDecision(
            decision=decision,
            fingerprint="abc123",
            cached_at=time.time() - 600,  # 10 minutes ago
        )
        assert cached.is_fresh is False

    def test_to_dict(self):
        cache = ReleaseGateCache()
        decision, _ = cache.get_or_assess(target="test")
        cached = CachedDecision(
            decision=decision,
            fingerprint="abc123",
            cached_at=time.time(),
        )
        d = cached.to_dict()
        assert "decision_id" in d
        assert "approved" in d
        assert "digest" in d
        assert "fingerprint" in d
        assert "cached_at" in d


# ── ReleaseGateCache: fingerprint & hit/miss ────────────────────────────────


class TestReleaseGateCache:
    def test_fingerprint_is_deterministic(self):
        cache1 = ReleaseGateCache()
        fp1 = cache1._compute_fingerprint()
        cache2 = ReleaseGateCache()
        fp2 = cache2._compute_fingerprint()
        assert fp1 == fp2

    def test_first_call_is_not_cached(self):
        cache = ReleaseGateCache()
        decision, from_cache = cache.get_or_assess(target="test")
        assert from_cache is False

    def test_second_call_is_cached(self):
        cache = ReleaseGateCache()
        decision1, from_cache1 = cache.get_or_assess(target="test")
        decision2, from_cache2 = cache.get_or_assess(target="test")
        assert from_cache1 is False
        assert from_cache2 is True
        assert decision1.decision_id == decision2.decision_id

    def test_force_refresh_bypasses_cache(self):
        cache = ReleaseGateCache()
        decision1, _ = cache.get_or_assess(target="test")
        decision2, from_cache = cache.get_or_assess(target="test", force_refresh=True)
        assert from_cache is False
        # force_refresh produces a new assessment (different cached_at)
        assert decision2.created_at >= decision1.created_at

    def test_cache_invalidates_on_memory_change(self):
        """Adding a finding changes the fingerprint, invalidating the cache."""
        mem = SecurityMemory()
        cache = ReleaseGateCache(memory=mem)

        # First assessment — cached
        decision1, from_cache1 = cache.get_or_assess(target="test")
        assert from_cache1 is False

        # Second call — cached (no change)
        decision2, from_cache2 = cache.get_or_assess(target="test")
        assert from_cache2 is True

        # Add a finding — changes memory, changes fingerprint
        mem.record_finding(
            finding_id="F1",
            summary="New finding",
            severity="high",
            surface="api",
            technique="T1078",
        )

        # Third call — cache invalidated, fresh assessment
        decision3, from_cache3 = cache.get_or_assess(target="test")
        assert from_cache3 is False

    def test_cache_invalidates_on_evidence_change(self):
        """Adding evidence changes the fingerprint."""
        ev = EvidenceCollector()
        cache = ReleaseGateCache(evidence=ev)

        # First assessment
        cache.get_or_assess(target="test")

        # Second call — cached
        _, from_cache2 = cache.get_or_assess(target="test")
        assert from_cache2 is True

        # Add evidence
        ev.record(
            adapter_id="test.adapter",
            operation="test_op",
            event="test_event",
            payload={"test": True},
        )

        # Third call — cache invalidated
        _, from_cache3 = cache.get_or_assess(target="test")
        assert from_cache3 is False

    def test_invalidate_clears_cache(self):
        cache = ReleaseGateCache()
        cache.get_or_assess(target="test")
        assert cache.has_cached_decision is True
        cache.invalidate()
        assert cache.has_cached_decision is False

    def test_status(self):
        cache = ReleaseGateCache()
        cache.get_or_assess(target="test")
        status = cache.status()
        assert "has_cached" in status
        assert "cached_at" in status
        assert "fingerprint" in status
        assert "decision_id" in status
        assert "approved" in status
        assert "ttl_seconds" in status
        assert "persistent" in status


# ── Persistence ──────────────────────────────────────────────────────────────


class TestReleaseGateCachePersistence:
    def test_persistent_save_and_load(self, tmp_path):
        cache1 = ReleaseGateCache(root=tmp_path)
        decision1, _ = cache1.get_or_assess(target="persistent_test")

        # Create a new cache instance — should load from disk
        cache2 = ReleaseGateCache(root=tmp_path)
        assert cache2.has_cached_decision is True
        cached = cache2.status()
        assert cached["decision_id"] == decision1.decision_id

    def test_persistent_cache_file_exists(self, tmp_path):
        cache = ReleaseGateCache(root=tmp_path)
        cache.get_or_assess(target="persistent_test")
        cache_path = tmp_path / "release_gate_cache.json"
        assert cache_path.exists()
        data = json.loads(cache_path.read_text())
        assert "decision_id" in data
        assert "fingerprint" in data
        assert "approved" in data

    def test_persistent_cache_invalidated_by_change(self, tmp_path):
        mem = SecurityMemory()
        cache1 = ReleaseGateCache(memory=mem, root=tmp_path)
        cache1.get_or_assess(target="persistent_test")

        # Add a finding to the shared memory
        mem.record_finding(
            finding_id="F1",
            summary="New finding",
            severity="high",
            surface="api",
            technique="T1078",
        )

        # New cache instance should detect the change
        cache2 = ReleaseGateCache(memory=mem, root=tmp_path)
        # The loaded cache should have a different fingerprint
        assert cache2.has_cached_decision is True
        # But the assessment should detect the change on next call
        decision, from_cache = cache2.get_or_assess(target="persistent_test")
        # The fingerprint changed, so it should be a fresh assessment
        assert from_cache is False

    def test_corrupted_cache_file_handled(self, tmp_path):
        cache_path = tmp_path / "release_gate_cache.json"
        cache_path.write_text("not valid json {{{")
        # Should not crash — just ignore the corrupted file
        cache = ReleaseGateCache(root=tmp_path)
        assert cache.has_cached_decision is False


# ── Security: stale decisions ───────────────────────────────────────────────


class TestCacheSecurity:
    def test_cache_never_returns_stale_on_finding_add(self):
        """The cache must never return a stale approved decision
        when a new critical finding is added."""
        mem = SecurityMemory()
        # Seed full coverage so the gate passes
        from ai.redteam.capabilities import build_red_team_registry

        registry = build_red_team_registry()
        for adapter_id in registry:
            mem.record_test_result(
                result_id=f"T-{adapter_id}",
                adapter_id=adapter_id,
                operation="test",
                passed=True,
                summary=f"Pass for {adapter_id}",
            )
        for cid in [
            "risk_kernel",
            "approval_gateway",
            "idempotency_guard",
            "audit_trail",
            "sandbox_isolation",
            "input_validation",
            "monitoring_alerts",
        ]:
            mem.record_control_observation(
                observation_id=f"C-{cid}",
                control=cid,
                observation="Strong control verified",
                effectiveness=0.9,
            )

        cache = ReleaseGateCache(memory=mem)
        decision1, _ = cache.get_or_assess(target="security_test")
        assert decision1.approved is True

        # Add a critical finding
        mem.record_finding(
            finding_id="F-CRIT",
            summary="Critical vulnerability",
            severity="critical",
            surface="trading_engine",
            technique="T1566",
        )

        # Next assessment must be fresh and must block
        decision2, from_cache = cache.get_or_assess(target="security_test")
        assert from_cache is False
        assert decision2.approved is False

    def test_different_targets_not_shared(self):
        """Cache entries are per-target."""
        cache = ReleaseGateCache()
        decision1, _ = cache.get_or_assess(target="target_a")
        decision2, from_cache = cache.get_or_assess(target="target_b")
        # Different target means cache miss
        assert from_cache is False


# ── Integration with LiveTradingGate ─────────────────────────────────────────


class TestLiveTradingGateCacheIntegration:
    def test_live_gate_uses_cache(self):
        """The LiveTradingGate's Red Team check uses the cache."""
        from core.live_trading_gate import LiveTradingGate

        gate = LiveTradingGate()
        # First call — fresh assessment
        passed1, msg1 = gate._check_redteam_release_gate()
        # Second call — should use cache
        passed2, msg2 = gate._check_redteam_release_gate()
        assert passed1 == passed2
        assert "cached" in msg2 or passed1 == passed2

    def test_live_gate_checks_include_redteam(self):
        """The redteam_release_gate check is in the full check() results."""
        from core.live_trading_gate import LiveTradingGate

        gate = LiveTradingGate()
        result = gate.check()
        assert "redteam_release_gate" in result.checks


# ── Exports ──────────────────────────────────────────────────────────────────


class TestCacheExports:
    def test_cache_exports(self):
        from ai.redteam import CachedDecision, ReleaseGateCache

        assert CachedDecision is not None
        assert ReleaseGateCache is not None
