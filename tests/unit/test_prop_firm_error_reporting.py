# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""What a refused prop-firm trade says, and what a bad direction does before the request.

The connectors had one line for both cases, in five copies:
`raise RuntimeError(await resp.json())` on any non-2xx, and `"side": side` forwarded
without a check. Each test here is written against the shape of the failure, not the
shape of the fix — an HTML 502, an empty 401, a `"LONG"`.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from brokers.prop_firms.http_errors import require_side, venue_error

pytestmark = pytest.mark.unit

CONNECTORS = {
    "brokers/prop_firms/all_brokers.py": ["FTMOBroker", "The5ersBroker", "MyForexFundsBroker", "TopStepBroker"],
    "brokers/prop_firms/ftmo.py": ["FTMOBroker"],
}


class FakeResp:
    """The parts of `aiohttp.ClientResponse` the guard reads."""

    def __init__(
        self, status: int, body: str, *, url: str = "https://api.firm.test/v1/orders", method: str = "POST"
    ) -> None:
        self.status = status
        self._body = body
        self.url = url
        self.request_info = SimpleNamespace(method=method)

    async def text(self) -> str:
        return self._body


async def test_json_refusal_keeps_the_venue_message_and_the_status() -> None:
    resp = FakeResp(400, json.dumps({"message": "insufficient free margin", "code": 4221}))
    err = await venue_error(resp)
    text = str(err)
    assert "HTTP 400" in text
    assert "insufficient free margin" in text
    assert "POST" in text and "/v1/orders" in text, text


async def test_html_error_page_does_not_become_a_decode_error() -> None:
    """The bug: `resp.json()` on an nginx 502 raises ContentTypeError, hiding the 502."""
    html = "<html><head><title>502 Bad Gateway</title></head><body>nginx</body></html>"
    err = await venue_error(FakeResp(502, html))
    text = str(err)
    assert "HTTP 502" in text, text
    assert "502 Bad Gateway" in text, text


async def test_empty_body_is_reported_as_empty_not_as_a_crash() -> None:
    err = await venue_error(FakeResp(401, ""))
    assert "HTTP 401" in str(err)
    assert "<empty response body>" in str(err)


async def test_a_list_payload_is_not_a_type_error() -> None:
    body = json.dumps([{"error": "account paused"}])
    err = await venue_error(FakeResp(403, body))
    assert "account paused" in str(err)
    assert "HTTP 403" in str(err)


async def test_the_guard_never_raises_on_weird_bodies() -> None:
    """It runs while another failure is being reported; a throw here is a new bug."""
    for body in ['{"message": {"nested": 1}}', "[1,2,3]", '"just a string"', "{not json", "null"]:
        err = await venue_error(FakeResp(500, body))
        assert "HTTP 500" in str(err)


@pytest.mark.parametrize("raw,want", [("BUY", "BUY"), ("SELL", "SELL"), ("buy", "BUY"), ("  Sell  ", "SELL")])
def test_accepted_sides(raw: str, want: str) -> None:
    assert require_side(raw, venue="TestFirm") == want


@pytest.mark.parametrize("bad", ["LONG", "SHORT", "", "   ", "buy sell", "buy.", None, 1, ["BUY"]])
def test_anything_else_is_refused_before_the_request(bad: object) -> None:
    """A venue that defaults an unknown direction to BUY turns a SELL into a BUY."""
    with pytest.raises(ValueError, match="must be 'BUY' or 'SELL'"):
        require_side(bad, venue="TestFirm")


def _place_order(cls: ast.ClassDef, name: str = "place_order") -> ast.AsyncFunctionDef | None:
    for fn in cls.body:
        if isinstance(fn, ast.AsyncFunctionDef) and fn.name == name:
            return fn
    return None


@pytest.mark.parametrize("rel,classes", list(CONNECTORS.items()))
def test_every_placement_path_validates_side_first(rel: str, classes: list[str]) -> None:
    """Not one placement method may forward an unchecked direction.

    Checked by parse tree: `require_side` must appear in the body of every
    `place_order`, at or before the line that builds the request payload.
    """
    tree = ast.parse((Path(__file__).resolve().parents[2] / rel).read_text())
    by_name = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}
    for cls_name in classes:
        cls = by_name.get(cls_name)
        assert cls is not None, f"{rel}: class {cls_name} moved or renamed"
        fn = _place_order(cls)
        assert fn is not None, f"{rel}.{cls_name} has no place_order to guard"
        guard_lines = [
            n.lineno
            for n in ast.walk(fn)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "require_side"
        ]
        assert guard_lines, f"{rel}.{cls_name}.place_order forwards `side` without require_side()"
        payload_lines = [
            t.lineno
            for t in ast.walk(fn)
            if isinstance(t, ast.Assign) and any(isinstance(tg, ast.Name) and tg.id == "payload" for tg in t.targets)
        ]
        if payload_lines:
            assert min(guard_lines) < min(payload_lines), (
                f"{rel}.{cls_name}: the side check must happen before the payload is built"
            )


def _status_branches_without_venue_error(src: str) -> list[int]:
    """Line numbers of `if resp.status …` branches that do not report via `venue_error`.

    Shape-specific on purpose. The first version of this rule looked only for
    `raise RuntimeError(await resp.json())`, and four branches survived it because they
    split the same defect over two statements — `error = await resp.json()` then
    `raise RuntimeError(f"…{error}")`. A checker written around one spelling of a bug
    finds one spelling of a bug; the branch is the unit that matters, because a branch
    that reads the body as JSON *only* is the failure, whatever it does with it next.
    """
    offenders: list[int] = []
    for node in ast.walk(ast.parse(src)):
        if not isinstance(node, ast.If) or not isinstance(node.test, ast.Compare):
            continue
        if getattr(node.test.left, "attr", "") != "status":
            continue
        body = ast.dump(node)
        reads_json = "'json'" in body or '"json"' in body
        reports = "venue_error" in body
        if reads_json and not reports:
            offenders.append(node.lineno)
    return offenders


@pytest.mark.parametrize("rel", sorted(CONNECTORS))
def test_every_status_branch_reports_through_venue_error(rel: str) -> None:
    """The general rule the two-statement shape slipped past. See the helper's docstring."""
    src = (Path(__file__).resolve().parents[2] / rel).read_text()
    offenders = _status_branches_without_venue_error(src)
    assert not offenders, f"{rel}: status branches that parse the error body as JSON only: {offenders}"


# The original defect, embedded so the proof does not depend on git history:
# `git show HEAD:<connector>` stopped containing it the moment the fix was committed.
# Both shapes the connectors had: the one-line raise, and the two-statement split.
_ORIGINAL_DEFECT_SRC = """\
async def place_order(session, url, payload):
    async with session.post(url, json=payload) as resp:
        if resp.status != 200:
            raise RuntimeError(await resp.json())
        return await resp.json()


async def close_position(session, url):
    async with session.delete(url) as resp:
        if resp.status >= 400:
            error = await resp.json()
            raise RuntimeError(f"close failed: {error}")
        return await resp.json()
"""

# The corrected shape: every status branch reports through venue_error.
_CORRECTED_SRC = """\
async def place_order(session, url, payload):
    async with session.post(url, json=payload) as resp:
        if resp.status != 200:
            raise await venue_error(resp)
        return await resp.json()


async def close_position(session, url):
    async with session.delete(url) as resp:
        if resp.status >= 400:
            raise await venue_error(resp)
        return await resp.json()
"""


def test_the_branch_rule_would_have_caught_the_original_defect() -> None:
    """Falsifiability: the rule flags both original shapes, and not the corrected one.

    Without this the rule above is a test that passes because the source got easier to
    read. It runs the checker against an embedded copy of the defect, so it does not
    rot when the fix reaches HEAD.
    """
    assert _status_branches_without_venue_error(_ORIGINAL_DEFECT_SRC) == [3, 10], (
        "the branch rule cannot see the defect — it is not a rule yet"
    )
    assert _status_branches_without_venue_error(_CORRECTED_SRC) == []


@pytest.mark.parametrize("rel", list(CONNECTORS))
def test_no_raw_json_error_raise_remains(rel: str) -> None:
    """`raise RuntimeError(await resp.json())` is gone: it died on non-JSON bodies.

    AST again, so the explanatory comments that quote the old line do not count.
    """
    src = (Path(__file__).resolve().parents[2] / rel).read_text()
    tree = ast.parse(src)
    offenders = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call)):
            continue
        func = node.exc.func
        if not (isinstance(func, ast.Name) and func.id == "RuntimeError"):
            continue
        call = node.exc.args[0] if node.exc.args else None
        if (
            isinstance(call, ast.Await)
            and isinstance(call.value, ast.Call)
            and isinstance(call.value.func, ast.Attribute)
            and call.value.func.attr == "json"
        ):
            offenders.append(node.lineno)
    assert not offenders, f"{rel}: lines {offenders} still parse the error body as JSON only"
