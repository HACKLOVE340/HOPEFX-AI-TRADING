"""Who may frame the app — named, or nobody.

The deployment sent `X-Frame-Options: DENY` and CSP `frame-ancestors 'none'`, and
that is still the default. It cannot render inside a hosted preview — a review
tool's iframe, a cloud workspace — where a blank frame is the only symptom, so
`HOPEFX_FRAME_ANCESTORS` can name the ancestors instead.

Every escape from `'none'` has to be explicit and has to name a host: this is the
directive that stops another page putting our trading UI inside its own, and the
tests below are the boundary.
"""

from __future__ import annotations

import pytest

from core import middleware


@pytest.mark.parametrize(
    "value",
    [
        None,  # unset — the default
        "",
        "none",
        "NONE",
        "'none'",
        "*",  # a wildcard is not a name
        "'self'",  # self-framing is not the case this exists for
        "javascript:alert(1)",
        "data:text/html,<script>",
        "http://a.example http://b.example *",  # one wildcard inside a list
        "https://a.example/*/b",  # more than one wildcard
    ],
)
def test_anything_that_does_not_name_a_host_stays_none(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("HOPEFX_FRAME_ANCESTORS", raising=False)
    else:
        monkeypatch.setenv("HOPEFX_FRAME_ANCESTORS", value)
    assert middleware._frame_ancestors() == "'none'"


@pytest.mark.parametrize(
    "value, expected",
    [
        ("https://*.e2b.app", "https://*.e2b.app"),
        ("https://preview.example.com", "https://preview.example.com"),
        ("http://localhost:3000", "http://localhost:3000"),
        ("https://a.example https://b.example", "https://a.example https://b.example"),
    ],
)
def test_a_named_ancestor_is_permitted_exactly_as_named(monkeypatch, value, expected):
    monkeypatch.setenv("HOPEFX_FRAME_ANCESTORS", value)
    assert middleware._frame_ancestors() == expected


def test_the_policy_and_the_legacy_header_agree(monkeypatch):
    """XFO cannot express a wildcard or a list, so it is sent only when nothing
    may frame — sending `DENY` beside a permissive `frame-ancestors` would
    contradict it, and browsers honour XFO first."""
    monkeypatch.delenv("HOPEFX_FRAME_ANCESTORS", raising=False)
    assert "frame-ancestors 'none'" in middleware._build_csp([])
    assert middleware._frame_ancestors() == "'none'"

    monkeypatch.setenv("HOPEFX_FRAME_ANCESTORS", "https://*.e2b.app")
    csp = middleware._build_csp([])
    assert "frame-ancestors https://*.e2b.app;" in csp
    assert "frame-ancestors 'none'" not in csp
    # The rest of the policy is not widened by naming an ancestor.
    assert "object-src 'none'" in csp
    # frame-src is 'self' (AI Core frames the owner's presence page, 2026-12-01),
    # and naming an ancestor does not widen it further.
    assert "frame-src 'self';" in csp
