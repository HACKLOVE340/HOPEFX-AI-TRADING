"""The multi-timeframe fetcher must never put an API key into an error message.

Polygon and Twelve Data send the key in the query string. urllib's HTTPError and
URLError text include the request URL, so a failure would otherwise write the
key into logs. These tests inject failures with a secret-bearing URL and check
the raised error, and its chained context, do not contain the secret.
"""

from __future__ import annotations

import importlib.util
import io
import json
from email.message import Message
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "fetch_multitimeframe_data.py"
SECRET = "SECRET-KEY-DO-NOT-LEAK-12345"  # pragma: allowlist secret  (dummy test value)


@pytest.fixture()
def fetcher():
    spec = importlib.util.spec_from_file_location("fetch_multitimeframe_data", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _http_error(url: str, code: int) -> HTTPError:
    return HTTPError(url, code, "Forbidden", hdrs=Message(), fp=io.BytesIO(b""))


def _chain_text(exc: BaseException) -> str:
    parts = []
    cur: BaseException | None = exc
    while cur is not None:
        parts.append(repr(cur))
        parts.append(str(cur))
        cur = cur.__context__ or cur.__cause__
    return "\n".join(parts)


def test_polygon_http_error_does_not_carry_the_key(fetcher, monkeypatch) -> None:
    def boom(req, timeout=None):
        raise _http_error(req.full_url, 403)

    monkeypatch.setattr(fetcher, "urlopen", boom)
    with pytest.raises(fetcher.ProviderHTTPError) as info:
        fetcher.fetch_polygon("XAU_USD", "H1", SECRET)
    assert info.value.code == 403
    assert SECRET not in _chain_text(info.value)


def test_unreachable_provider_does_not_carry_the_key(fetcher, monkeypatch) -> None:
    def boom(req, timeout=None):
        raise URLError(f"connection to {req.full_url} refused")

    monkeypatch.setattr(fetcher, "urlopen", boom)
    with pytest.raises(RuntimeError) as info:
        fetcher.fetch("XAU/USD", "1h", SECRET)
    assert SECRET not in _chain_text(info.value)
    assert "provider unreachable" in str(info.value)


def test_twelvedata_429_is_still_retried_then_raised(fetcher, monkeypatch) -> None:
    calls = {"n": 0}

    def rate_limited(req, timeout=None):
        calls["n"] += 1
        raise _http_error(req.full_url, 429)

    monkeypatch.setattr(fetcher, "urlopen", rate_limited)
    monkeypatch.setattr(fetcher.time, "sleep", lambda s: None)
    with pytest.raises(fetcher.ProviderHTTPError) as info:
        fetcher.fetch("XAU/USD", "1h", SECRET)
    assert info.value.code == 429
    assert calls["n"] == 5
    assert SECRET not in _chain_text(info.value)


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_success_path_still_returns_rows(fetcher, monkeypatch) -> None:
    body = {
        "values": [
            {"datetime": "2026-01-02 01:00:00", "open": "1", "high": "2", "low": "0.5", "close": "1.5", "volume": "10"},
            {"datetime": "2026-01-02 00:00:00", "open": "1", "high": "2", "low": "0.5", "close": "1.2", "volume": "9"},
        ]
    }
    monkeypatch.setattr(fetcher, "urlopen", lambda req, timeout=None: _Resp(json.dumps(body).encode()))
    df = fetcher.fetch("XAU/USD", "1h", SECRET)
    assert len(df) == 2
