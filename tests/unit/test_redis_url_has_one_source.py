# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Redis has one source of truth, and the F-33 debt may only shrink.

## What this guards

F-33's mechanism is that a dependency outage presents as a working system: with
`REDIS_URL` unset, thirty-six call sites wrote

    os.getenv("REDIS_URL", "redis://localhost:6379/0")

and silently talked to loopback, while the canonical module
(`cache/redis_client.py`) treats an unset `REDIS_URL` as *no Redis configured*. A client
built from a bare `os.getenv` also bypassed that module's TLS rule and password
injection, so a deployment whose credential lives in `REDIS_PASSWORD` connected
unauthenticated and logged an auth error as if the server were down.

The register asks for two things, and this file is both:

  * `cache.redis_client.redis_url_for_clients()` — the one way to get a URL, which never
    invents a host and applies the TLS rule and the password exactly as `get_redis` does;
  * a grep/lint test that no module reads `REDIS_URL` with a hardcoded default outside
    the shared client — `scripts/redis_url_ratchet.py`, whose baseline may only decrease.

## The controls

A test that asserts "the count is 36" passes when the scanner is broken and finding
nothing, so three things are checked that a broken scanner would fail: the scanner finds
a synthetic site, it ignores the same text inside a docstring (the first version counted
its own docstring and the canonical module's — 38 instead of 36), and it reports a file
whose count *rose* above the baseline.

**Closed 2026-10-14:** 36 sites → 0, in two slices (the pool/health/status set, then
the remaining 26 across 23 files). `docs/REDIS_URL_DEBT.json` is empty on purpose — the
gate is now zero-tolerance, so the next `os.getenv("REDIS_URL", "redis://localhost…")`
blocks on arrival instead of being recorded.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ratchet = _load("redis_url_ratchet", "scripts/redis_url_ratchet.py")
from cache import redis_client  # noqa: E402


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch):
    for var in ("REDIS_URL", "REDIS_PASSWORD", "IS_FORCE_TLS", "REDIS_FORCE_TLS", "APP_ENV"):
        monkeypatch.delenv(var, raising=False)
    yield


class TestTheOneWayToGetAUrl:
    """`redis_url_for_clients()` never invents a host and never skips the module's rules."""

    def test_unset_returns_empty_rather_than_loopback(self, monkeypatch: pytest.MonkeyPatch) -> None:
        assert redis_client.redis_url_for_clients() == ""

    def test_blank_is_treated_as_unset(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("REDIS_URL", "   ")
        assert redis_client.redis_url_for_clients() == ""

    def test_configured_url_is_returned(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("REDIS_URL", "redis://cache.internal:6379/2")
        assert redis_client.redis_url_for_clients() == "redis://cache.internal:6379/2"

    def test_password_is_injected_once(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("REDIS_URL", "redis://cache.internal:6379/2")
        monkeypatch.setenv("REDIS_PASSWORD", "s3cr3t")
        assert redis_client.redis_url_for_clients() == "redis://:s3cr3t@cache.internal:6379/2"

    def test_an_embedded_credential_is_left_alone(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("REDIS_URL", "redis://:already@cache.internal:6379/2")
        monkeypatch.setenv("REDIS_PASSWORD", "s3cr3t")
        assert redis_client.redis_url_for_clients() == "redis://:already@cache.internal:6379/2"

    def test_force_tls_upgrades_the_scheme(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("REDIS_URL", "redis://cache.internal:6379/2")
        monkeypatch.setenv("IS_FORCE_TLS", "true")
        assert redis_client.redis_url_for_clients() == "rediss://cache.internal:6379/2"

    def test_production_refuses_a_plaintext_routable_url(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The rule the thirty-six bare `os.getenv` clients bypassed."""
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("REDIS_URL", "redis://cache.internal:6379/2")
        with pytest.raises(RuntimeError, match="TLS required in production"):
            redis_client.redis_url_for_clients()

    def test_production_allows_a_private_destination(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("REDIS_URL", "redis://redis:6379/0")
        assert redis_client.redis_url_for_clients() == "redis://redis:6379/0"

    def test_cluster_and_sentinel_are_not_faked_into_a_url(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A URL cannot express cluster/sentinel; the helper must not pretend otherwise."""
        monkeypatch.setenv("REDIS_CLUSTER_HOSTS", "n1:6379,n2:6379")
        assert redis_client.redis_url_for_clients() == ""


class TestTheRatchet:
    """The debt is counted, recorded, and may only shrink."""

    def test_the_tree_is_at_or_below_the_baseline(self) -> None:
        assert ratchet.check(REPO.resolve()) == 0

    def test_the_scanner_sees_a_site_and_ignores_prose(self) -> None:
        site = 'redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")\n'
        assert len(ratchet.PATTERN.findall(ratchet.strip_prose(site))) == 1
        prose = '"""We used os.getenv("REDIS_URL", "redis://localhost:6379/0") before the fix."""\n'
        assert len(ratchet.PATTERN.findall(ratchet.strip_prose(prose))) == 0
        commented = '# os.getenv("REDIS_URL", "redis://localhost:6379/0")\n'
        assert len(ratchet.PATTERN.findall(ratchet.strip_prose(commented))) == 0

    def test_a_growing_file_blocks(self, tmp_path: Path) -> None:
        """A ratchet that cannot fail is not a ratchet."""
        (tmp_path / "docs").mkdir()
        (tmp_path / "svc").mkdir()
        (tmp_path / "svc" / "worker.py").write_text(
            'url = os.getenv("REDIS_URL", "redis://localhost:6379/0")\n', encoding="utf-8"
        )
        ratchet.write_baseline(tmp_path, ratchet.count_sites(tmp_path))
        assert ratchet.check(tmp_path) == 0
        (tmp_path / "svc" / "worker.py").write_text(
            'a = os.getenv("REDIS_URL", "redis://localhost:6379/0")\n'
            'b = os.getenv("REDIS_URL", "redis://localhost:6379/0")\n',
            encoding="utf-8",
        )
        assert ratchet.check(tmp_path) == 1, "a second site in a recorded file must block"

    def test_a_new_file_blocks(self, tmp_path: Path) -> None:
        (tmp_path / "docs").mkdir()
        ratchet.write_baseline(tmp_path, {})
        (tmp_path / "svc").mkdir()
        (tmp_path / "svc" / "new.py").write_text(
            'url = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")\n', encoding="utf-8"
        )
        assert ratchet.check(tmp_path) == 1, "a new file is where new debt arrives"

    def test_a_cleared_file_must_leave_the_record(self, tmp_path: Path) -> None:
        (tmp_path / "docs").mkdir()
        (tmp_path / "svc").mkdir()
        target = tmp_path / "svc" / "was_bad.py"
        target.write_text('url = os.getenv("REDIS_URL", "redis://localhost:6379/0")\n', encoding="utf-8")
        ratchet.write_baseline(tmp_path, ratchet.count_sites(tmp_path))
        target.write_text('from cache.redis_client import redis_url_for_clients\n', encoding="utf-8")
        assert ratchet.check(tmp_path) == 1, "an entry that no longer describes anything must be deleted"

class TestThePoolRefusesRatherThanGuessing:
    """`cache/redis_pool` builds its own `ConnectionPool`; it must not invent a URL."""

    def test_pool_raises_when_nothing_is_configured(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import cache.redis_pool as pool

        # monkeypatch, not assignment: a leaked module global would make every test that
        # runs afterwards see an unconfigured pool and fail somewhere else entirely
        monkeypatch.setattr(pool, "_REDIS_URL", "")
        with pytest.raises(RuntimeError, match="REDIS_URL is not configured"):
            pool.get_redis_pool()

    def test_pool_resolves_through_the_canonical_module(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import cache.redis_pool as pool

        monkeypatch.setenv("REDIS_URL", "redis://cache.internal:6379/2")
        monkeypatch.setenv("IS_FORCE_TLS", "true")
        assert pool._resolve_redis_url() == "rediss://cache.internal:6379/2"

    def test_pool_resolves_empty_when_unconfigured(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import cache.redis_pool as pool

        assert pool._resolve_redis_url() == ""


class TestTheStatusProbeReportsInsteadOfDialling:
    """`/status` must say "not configured" rather than ping whatever answers on loopback."""

    def test_get_redis_returns_none_when_unconfigured(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import api.status as status

        monkeypatch.delenv("REDIS_URL", raising=False)
        assert status._get_redis() is None

    def test_a_probe_never_connects_to_loopback_when_unconfigured(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The injected defect: a client built for a URL the deployment never chose."""
        import inspect

        source = inspect.getsource(sys.modules["api.status"])
        assert 'redis_url_for_clients()' in source
        assert 'os.getenv("REDIS_URL", "redis://localhost' not in source

class TestTheRatchetAtZero:
    """F-33 reached zero on 2026-10-14, and the gate became zero-tolerance.

    An empty baseline and an absent one mean different things: absent owes an `--adopt`,
    empty means any site at all is a new one. A ratchet that cannot tell those apart is
    one that gets quietly re-adopted.
    """

    def test_the_debt_reached_zero(self) -> None:
        counts = ratchet.count_sites(REPO.resolve())
        assert counts == {}, f"F-33 is closed; these files went back to inventing a host: {counts}"

    def test_the_baseline_is_present_and_empty(self) -> None:
        debt = json.loads((REPO / "docs" / "REDIS_URL_DEBT.json").read_text(encoding="utf-8"))
        assert debt["count"] == 0, f"F-33 was closed at zero; the baseline records {debt['count']}"
        assert debt["files"] == {}

    def test_an_empty_baseline_blocks_a_site_without_asking_for_an_adopt(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        (tmp_path / "docs").mkdir()
        ratchet.write_baseline(tmp_path, {})
        (tmp_path / "svc").mkdir()
        (tmp_path / "svc" / "reintroduced.py").write_text(
            'url = os.getenv("REDIS_URL", "redis://localhost:6379/0")\n', encoding="utf-8"
        )
        assert ratchet.check(tmp_path) == 1
        out = capsys.readouterr().out
        assert "no baseline entry" in out, "the site must be blocked as new debt"
        assert "no baseline — run --adopt" not in out, "an empty baseline is not a missing one"
