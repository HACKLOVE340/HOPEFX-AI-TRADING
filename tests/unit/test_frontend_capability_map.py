"""The capability map binds a frontend call to the route it actually calls.

`scripts/frontend_capability_map.py` is how the owner's complaint — the UI
shows too little of the backend — becomes a list. A matcher that over-claims
turns a gap into a false "owned", which is the one error that list cannot
afford, so its rules are pinned here on fixtures rather than on the live tree.
"""

from __future__ import annotations

from scripts import frontend_capability_map as m


def _caps(*keys: str) -> list[dict[str, str]]:
    out = []
    for k in keys:
        method, path = k.split(" ", 1)
        out.append({"kind": "http", "method": method, "path": path, "min_role": ""})
    return out


def test_a_runtime_segment_binds_to_the_parameter_not_to_a_literal_sibling() -> None:
    caps = _caps("GET /api/trading/orders/{order_id}", "GET /api/trading/orders/export")
    assert [caps[i]["path"] for i in m.best_matches("GET", "/api/trading/orders/{}", caps)] == [
        "/api/trading/orders/{order_id}"
    ]


def test_a_literal_call_binds_to_the_literal_route() -> None:
    caps = _caps("GET /api/trading/orders/{order_id}", "GET /api/trading/orders/export")
    assert [caps[i]["path"] for i in m.best_matches("GET", "/api/trading/orders/export", caps)] == [
        "/api/trading/orders/export"
    ]


def test_the_method_must_match() -> None:
    caps = _caps("DELETE /api/trading/positions", "GET /api/trading/positions")
    assert [caps[i]["method"] for i in m.best_matches("GET", "/api/trading/positions", caps)] == ["GET"]


def test_a_different_length_never_matches() -> None:
    assert m._seg_score("/api/trading", "/api/trading/positions") == -1


def test_client_paths_are_normalised_onto_the_api_prefix() -> None:
    assert m._norm_client("/trading/positions?x=1") == "/api/trading/positions"
    assert m._norm_client("`${BASE}/trading/x`".strip("`")) == "/api/trading/x"
    assert m._norm_client("/ws/live") == "/ws/live"
    assert m._norm_client("https://example.com/x") is None


def test_calls_are_read_from_literals_fetch_and_websockets() -> None:
    code = """
      api.get<Record<string, { a: number; b: number }>>('/trading/prices');
      fetch(BASE_URL + '/chat/stream', { method: 'POST' });
      openAuthenticatedWebSocket(`/ws/chat/${room}`, token);
    """
    calls = set(m._calls_in(code))
    assert ("GET", "/api/trading/prices") in calls
    assert ("POST", "/api/chat/stream") in calls
    assert ("WS", "/ws/chat/{}") in calls


def test_the_v1_alias_is_counted_once() -> None:
    caps = m.backend_capabilities()
    paths = {(c["method"], c["path"]) for c in caps}
    assert not any(p.startswith("/api/v1/") and (meth, "/api/" + p[8:]) in paths for meth, p in paths)


def test_multiline_and_guard_wrapped_real_pages_are_in_the_route_census() -> None:
    routes = {route for route, _ in m._routed_pages()}
    # These page routes were omitted because the route matcher stopped at the
    # newline after `element={` and selected AuthGuard rather than its child.
    assert "/ai-workspace" in routes
    assert "/assistant" in routes


def test_assistant_role_wrapper_resolves_to_its_real_page_entry() -> None:
    entries = dict(m._routed_pages())
    assert entries["/assistant"].name == "AIAssistant.tsx"
