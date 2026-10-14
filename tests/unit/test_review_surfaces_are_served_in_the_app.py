"""The audit's review surfaces must be reachable, in-app, and derived from the artifacts.

The complaint this work answers was that the platform showed *"the same work
exactly the same thing"*: every review surface, captured frame and evidence file
lived under ``docs/`` and ``audit-2026-10/`` with nothing in the running app
linking to any of it. A file on disk is not a delivered surface.

So the controls here are about the difference between *existing* and *reachable*,
and between *rendering* and *reporting*:

* the assembled app serves ``/review/`` itself — not the SPA's ``index.html``,
  which is what a path claimed by nothing would return;
* every number the page shows is read from the artifact it describes, proven by
  changing the artifact in a throwaway copy and watching the number follow;
* every link the page renders resolves to a real file, so a moved artifact breaks
  a link rather than leaving a control that looks like it does something;
* the guard against reading outside the repository holds for encoded traversals;
* the review documents carry their **own** policy, and the application's own CSP
  is unchanged for every other path — a review page must not be the reason the
  platform's headers loosen.

Floors are asserted rather than "greater than zero": a page that renders one row
because the reader silently returned one row is the failure this is here to catch.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

# The platform's default rate limit (120 requests/minute per caller) is
# Redis-backed, so its counter outlives this process and is **shared with any
# browser pass that ran before it** — which made this suite answer `429 == 404`
# on one run and pass on the next. The limiter is a real control and has its own
# tests (`test_default_rate_limit_and_ai_quota.py`,
# `test_the_rate_limit_meters_work_not_bytes.py`); here it would be measuring the
# limiter instead of the review surfaces, so it is disabled explicitly rather
# than left to whichever state the previous run left behind.
os.environ["RATE_LIMIT_DEFAULT_ENABLED"] = "false"

REPO_ROOT = Path(__file__).resolve().parents[2]
FINDINGS = REPO_ROOT / "audit-2026-10" / "FINDINGS.md"
PROTOTYPES = REPO_ROOT / "docs" / "audit" / "prototypes"
DESIGN = REPO_ROOT / "audit-2026-10" / "design"

#: Floors. Measured on 2026-10-13: 29 register rows, 3 prototype documents,
#: 3 injected-defect harnesses, 10 captured frames, 20 evidence files. The floors
#: are below the measurements on purpose — they exist to catch a reader that has
#: stopped reading, not to freeze today's count.
MINIMUM_FINDINGS = 25
MINIMUM_SURFACES = 3
MINIMUM_FRAMES = 5
MINIMUM_LINKS_CHECKED = 8
#: Floors for the evidence-path control: measured 2026-10-13 as 30 artifacts
#: naming ~40 in-tree paths. The floor exists to catch a reader that stopped
#: finding things, not to freeze today's count.
MINIMUM_NAMED_PATHS = 15


def register_rows() -> list[str]:
    """The register's index rows, counted a different way from the reader's.

    Deliberately not the module's own parser: a test that counts rows with the
    code under test proves only that the code agrees with itself.

    An **index** row is a numbered row with at least four columns, that is **not
    preserved inside an HTML comment**. Both exclusions are measured, not stylistic:

    * the register keeps four rows of the F-109/F-110/F-111 comparison table inside
      `<!-- ... -->` as provenance, and the page's reader skips them (its own note records
      the same numbers twice: "62 rows / 43 done while the register held 58 / 40");
    * F-46's four-step refresh-race table (`| 1 | login -> 200 ...`) is live prose with
      **three** columns, and every index row has five.

    This helper had neither rule, so it counted **87** against a register of **79** at
    HEAD: the control was already red before the rows that made it red again today, and a
    red control nobody can read is worse than a wrong one. Criteria tried and rejected
    first: bare `^\| \d+ \|` (counts both stray tables), and requiring a bold id
    (`| \d+ | **F-...` — still counts three commented rows, which name the finding they
    discuss).
    """
    rows: list[str] = []
    in_comment = False
    for line in FINDINGS.read_text(encoding="utf-8").splitlines():
        if "<!--" in line:
            in_comment = True
        if in_comment:
            if "-->" in line:
                in_comment = False
            continue
        if not re.match(r"^\| \d+ \|", line):
            continue
        if len(line.strip().strip("|").split("|")) >= 4:
            rows.append(line)
    return rows


@pytest.fixture(scope="module")
def client():
    """The assembled application — the one that ships, not a bare FastAPI()."""
    import os

    os.environ.setdefault("STARTUP_GATE", "false")
    from fastapi.testclient import TestClient

    from app import app

    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


# ── Reachability in the app that ships ───────────────────────────────────────


def test_the_progress_page_is_served_by_the_assembled_app(client):
    """200 with the audit's own content — not the SPA shell standing in for it.

    If the review routes were registered after the SPA catch-all, this path would
    answer 200 with ``static/index.html``: a real status code, a real HTML body,
    and nothing this test is about. Hence the content assertion.
    """
    response = client.get("/review/")
    assert response.status_code == 200, response.text[:300]
    assert "text/html" in response.headers.get("content-type", "")
    body = response.text
    assert "Audit review surfaces" in body
    assert 'id="root"' not in body, "the SPA shell answered instead of the review page"
    # It shows the register it read, by finding id.
    assert re.search(r"F-\d+", body), "no finding id on the page"


def test_the_summary_is_json_and_its_count_is_the_register_s_row_count(client):
    response = client.get("/review/summary.json")
    assert response.status_code == 200, response.text[:300]
    assert "application/json" in response.headers.get("content-type", "")
    payload = json.loads(response.text)

    rows = register_rows()
    assert len(rows) >= MINIMUM_FINDINGS, f"only {len(rows)} index rows parsed from the register"
    assert payload["counts"]["findings"] == len(rows), (
        f"the page says {payload['counts']['findings']} findings; the register has {len(rows)} rows"
    )
    assert len(payload["findings"]) == len(rows)


def test_every_link_the_page_renders_resolves(client):
    """A link is a promise. Broken ones are how a review surface rots."""
    payload = json.loads(client.get("/review/summary.json").text)
    hrefs = [row["href"] for row in payload["surfaces"]]
    hrefs += [row["href"] for row in payload["harnesses"]]
    hrefs += [row["href"] for row in payload["frames"]]
    hrefs += [row["href"] for row in payload["evidence"]]
    hrefs += [row["href"] for row in payload["documents"]]

    assert len(hrefs) >= MINIMUM_LINKS_CHECKED, f"only {len(hrefs)} links were checked"
    broken = []
    for href in hrefs:
        response = client.get(href)
        if response.status_code != 200:
            broken.append(f"{href} → {response.status_code}")
    assert broken == [], "these links do not resolve: " + "; ".join(broken)


def test_every_path_an_evidence_artifact_names_still_exists():
    """An artifact that points at a file is a claim that the file is there.

    The register's evidence files name the prototype they traversed, the harness
    that produced them and the control script that proved the harness able to
    fail. Nothing checked those paths resolved — so when the WP-12 prototype
    directory was deleted by a later commit, every artifact naming it became an
    orphan and no control noticed: `wp12-prototype-traverse.json` still said
    `"loaded": true` about a document that no longer existed, and the traversal
    round could not be re-run at all. This is the check that would have failed.
    """
    import re

    named: list[tuple[str, str]] = []
    for path in sorted(DESIGN.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(payload, dict):
            continue
        for key in ("prototype", "harness", "control_script", "suite", "evidence", "script"):
            value = payload.get(key)
            if isinstance(value, list):
                values = [v for v in value if isinstance(v, str)]
            elif isinstance(value, str):
                values = [value]
            else:
                continue
            for raw in values:
                candidate = raw.split("::")[0].split("#")[0].strip()
                if not candidate or candidate.startswith("/tmp") or candidate.startswith("/"):
                    continue
                # a path with a suffix, naming a file in the tree
                if not re.search(r"\.(html|mjs|js|py|json|md|tsx|ts)$", candidate):
                    continue
                named.append((path.name, candidate))

    assert len(named) >= MINIMUM_NAMED_PATHS, f"only {len(named)} path(s) were read out of the evidence"
    missing = [f"{artifact} names {target}" for artifact, target in named if not (REPO_ROOT / target).exists()]
    assert missing == [], "these evidence artifacts point at files that are gone: " + "; ".join(sorted(set(missing)))


def test_every_prototype_document_on_disk_is_offered(client):
    """Neither direction of drift: nothing offered that is absent, nothing absent that exists."""
    payload = json.loads(client.get("/review/summary.json").text)
    on_disk = {path.relative_to(PROTOTYPES).as_posix() for path in PROTOTYPES.rglob("*.html")}
    offered = {row["href"].removeprefix("/review/surface/") for row in payload["surfaces"]}
    assert len(on_disk) >= MINIMUM_SURFACES, f"only {len(on_disk)} prototype documents on disk"
    assert offered == on_disk, f"missing from the page: {sorted(on_disk - offered)}"


def test_the_captured_frames_are_offered_as_images(client):
    payload = json.loads(client.get("/review/summary.json").text)
    frames = [row for row in payload["frames"] if row["href"].endswith(".png")]
    assert len(frames) >= MINIMUM_FRAMES, f"only {len(frames)} captured frames were offered"
    first = client.get(frames[0]["href"])
    assert first.status_code == 200
    assert first.headers.get("content-type") == "image/png"
    # Byte-identical to the file on disk: this serves the artifact, not a stand-in.
    on_disk = DESIGN / Path(frames[0]["href"]).name
    assert first.content == on_disk.read_bytes()


# ── Derived, not retyped ─────────────────────────────────────────────────────


def test_the_numbers_follow_the_artifact(tmp_path):
    """Change the register in a throwaway copy and the page's count must follow.

    This is the control against the defect the page exists to avoid: a number
    typed into a page. If the reader ever stops reading, this fails.
    """
    from core.review_surfaces import _summary

    (tmp_path / "audit-2026-10").mkdir()
    original = register_rows()
    (tmp_path / "audit-2026-10" / "FINDINGS.md").write_text(
        "\n".join(original)
        + "\n| 999 | **F-999** a finding that exists only in this copy | confirmed | synthetic |\n",
        encoding="utf-8",
    )
    summary = _summary(tmp_path)
    assert summary["counts"]["findings"] == len(original) + 1, (
        "the page's count did not follow the file it claims to read"
    )
    assert any(row["id"] == "F-999" for row in summary["findings"])


def test_a_missing_checkout_renders_an_empty_page_rather_than_crashing(tmp_path):
    """Absent artifacts are absent, not zero-of-nothing."""
    from core.review_surfaces import _render_index, _summary

    summary = _summary(tmp_path)
    assert summary["counts"]["findings"] == 0
    assert summary["surfaces"] == []
    page = _render_index(tmp_path)
    assert "Audit review surfaces" in page, "the page must still state what it is"
    assert "0" in page


def test_the_evidence_json_is_served_parsable(client):
    payload = json.loads(client.get("/review/summary.json").text)
    targets = [row["href"] for row in payload["evidence"] if row["href"].endswith(".json")]
    assert targets, "no JSON evidence is offered at all"
    for href in targets:
        response = client.get(href)
        assert response.status_code == 200, href
        json.loads(response.text)  # a raw link that cannot be parsed is not evidence


# ── Every value the page renders is text, whatever the artifact states ──────


def test_a_verdict_stated_as_a_mapping_is_served_as_readable_text(client):
    """The defect this control exists for, found live on 2026-10-13.

    `audit-2026-10/design/f33-readiness-live.json` states
    ``verdict: {"url_live": {...}, "url_dead": {...}}``. Read as if it were a
    string, that mapping reached two readers: the server-rendered table printed
    it as one 2 216 px unbroken word (sideways scroll at 1440), and the React
    page replaced the whole register with its error boundary —
    ``Minified React error #31 … object with keys {url_live, url_dead}``.

    So the assertion is on the **file that caused it**, not on a fixture: the
    artifact is on disk, the reader must have normalised it.
    """
    payload = json.loads(client.get("/review/summary.json").text)
    row = next((r for r in payload["runs"] if r["name"] == "f33-readiness-live.json"), None)
    assert row is not None, "the artifact this control was written for is no longer read"

    assert isinstance(row["verdict"], str) and row["verdict"]
    # The normalisation must keep what the file states, not discard it.
    assert "url_live" in row["verdict"] and "url_dead" in row["verdict"]
    assert row["verdict_state"] in {"pass", "fail", "mixed", "unstated"}


def test_no_value_the_page_renders_is_a_mapping(client):
    """The structural rule, so the next unusual artifact cannot do this either.

    Every field the template or the React page puts on screen — subject, kind,
    measurement, verdict, the register's own columns — must be a scalar. A dict
    or a list there is a render crash waiting for the artifact that produces it,
    and the page cannot tell a reader which artifact it was.
    """
    payload = json.loads(client.get("/review/summary.json").text)
    offenders: list[str] = []

    def walk(node, path):
        if isinstance(node, dict):
            for key, value in node.items():
                walk(value, f"{path}.{key}")
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, f"{path}[{index}]")
        elif node is not None and not isinstance(node, (str, int, float, bool)):
            offenders.append(f"{path} ({type(node).__name__})")

    for section in ("findings", "awaiting", "surfaces", "harnesses", "runs", "frames", "evidence"):
        walk(payload[section], section)

    assert not offenders, f"the page would receive a non-scalar in: {offenders[:5]}"
    assert payload["runs"], "no runs are read at all — this control would pass vacuously"


def test_an_unstated_verdict_is_never_a_pass():
    """A mapping that states no check is unstated, not a pass.

    The rule the whole register runs on: an unmeasured value is absent, never
    zero — and a pill that reads "pass" for a file that judged nothing is the
    same mistake in a colour.
    """
    from core.review_surfaces import _verdict_state, _verdict_text

    assert _verdict_state({"url_live": {"note": "ok"}}) == "unstated"
    assert _verdict_state({}) == "unstated"
    assert _verdict_state(None) == "unstated"
    # A word the file did not state is not a verdict: the pill summarises its
    # wording, and "unknown" is a file saying it has none. Case is not meaning —
    # "pass" is what "PASS" says — so the test that matters is the unknown word.
    assert _verdict_state("unknown") == "unstated"
    assert _verdict_state("pass") == "pass"

    assert _verdict_state({"a": {"ok": True, "b": True}, "c": {"ok": True}}) == "pass"
    assert _verdict_state({"a": {"ok": True}, "b": {"ok": False}}) == "mixed"
    assert _verdict_state({"a": {"ok": False}}) == "fail"

    # And the text stays a short, wrappable line rather than a dumped object.
    text = _verdict_text({"url_live": {"a": True, "b": True}})
    assert text == "url_live: 2/2 stated checks true"
    assert "{" not in text and "}" not in text


def test_only_a_stated_accounting_makes_a_run_a_control(tmp_path):
    """A control is a run that says what it injected and what survived.

    The label was going to be available to any artifact whose *name* looked like a
    defective copy, which would have let a genuine failing traversal be softened
    into "the control working" by its own file name — and, worse, would have let a
    round where a defect survived still read as a pass. A name is not evidence.
    The three states have to be told apart: stated accounting (a control, pass or
    fail on its own numbers), stated accounting with survivors (a failure of the
    instrument), and no accounting at all (unstated, never a pass).
    """
    from core.review_surfaces import _summary

    design = tmp_path / "audit-2026-10" / "design"
    design.mkdir(parents=True)
    (tmp_path / "audit-2026-10" / "FINDINGS.md").write_text("", encoding="utf-8")

    def artifact(name: str, **fields):
        payload = {
            "prototype": f"docs/audit/prototypes/{name}/{name}.html",
            "at": "2026-10-14T00:00:00Z",
            "scenes": [{"scene": "one"}],
            "console_errors": [],
            "page_errors": [],
            "off_file_requests": [],
        }
        payload.update(fields)
        (design / name).write_text(json.dumps(payload), encoding="utf-8")

    artifact("wp12-prototype-traverse-injected.json", injected=7, survived=[], verdict="PASS")
    artifact(
        "wp10-prototype-traverse-injected.json",
        injected=15,
        survived=["an unmeasured value leaks into the DOM"],
        verdict="PASS",
    )
    artifact("wp09-prototype-traverse-injected.json", verdict="FAIL", failures=["a", "b"])

    rows = {row["name"]: row for row in _summary(tmp_path)["runs"]}

    honest = rows["wp12-prototype-traverse-injected.json"]
    assert honest["kind"] == "injected control"
    assert honest["verdict_state"] == "pass" and honest["caught"] == 7

    survived = rows["wp10-prototype-traverse-injected.json"]
    assert survived["kind"] == "injected control"
    assert survived["verdict_state"] == "fail", "a control with a survivor read as a pass"
    assert survived["survived"] == ["an unmeasured value leaks into the DOM"]

    unstated = rows["wp09-prototype-traverse-injected.json"]
    assert unstated["verdict_state"] == "unstated", "a file name decided a verdict"
    assert "injected control" not in unstated["kind"]
    assert "does not identify as a control" in unstated["measurement"]


def test_a_harness_that_runs_two_files_is_named_not_printed(tmp_path):
    """A list is data; a Python repr on the page is a leak of the reader's shape.

    The media-depth control runs two suites and says so with a list. The page read
    that field straight into the name and rendered `['src/test/a.tsx', ...]`.
    """
    from core.review_surfaces import _harnesses

    design = tmp_path / "audit-2026-10" / "design"
    design.mkdir(parents=True)
    (design / "media-injected-defects.json").write_text(
        json.dumps(
            {
                "suite": ["src/test/hub_media_depth.test.tsx", "src/test/hub_media_workflow.test.tsx"],
                "harness": "audit-2026-10/browser/media-injection-control.py",
                "injected": 7,
                "survived": [],
                "verdict": "PASS",
            }
        ),
        encoding="utf-8",
    )
    (design / "other-injected-defects.json").write_text(
        json.dumps({"suite": 42, "injected": 1, "survived": [], "verdict": "PASS"}), encoding="utf-8"
    )

    rows = {row["name"]: row for row in _harnesses(tmp_path)}

    media = next(row for name, row in rows.items() if "hub_media_depth" in name)
    assert media["name"] == "src/test/hub_media_depth.test.tsx, src/test/hub_media_workflow.test.tsx"
    assert "[" not in media["name"] and "'" not in media["name"]
    assert media["verdict_state"] == "pass"

    odd = next(row for name, row in rows.items() if name == "other-injected-defects.json")
    assert odd["name"] == "other-injected-defects.json", "a non-string suite became the name"


def test_a_short_line_is_what_the_table_needs():
    """The overflow half of the same defect, as a property of the text.

    A single unbroken token wider than the column is what produced the sideways
    scroll; the normalised line has to be several words so the table can wrap it.
    """
    from core.review_surfaces import _verdict_text

    artifact = {
        "url_live": {
            "readiness_is_200": True,
            "token_revocation_healthy": True,
            "login_succeeds": True,
            "me_is_ok": True,
        },
        "url_dead": {
            "harness_premise_holds": True,
            "readiness_is_503": True,
            "token_revocation_in_failed_critical": True,
            "login_still_succeeds": True,
            "me_is_503": True,
            "refusal_names_the_dependency": True,
        },
    }
    text = _verdict_text(artifact)
    longest = max(len(token) for token in text.split(" "))
    assert longest < 40, f"one unbreakable token of {longest} chars is what overflowed the column"
    assert "url_live: 4/4" in text and "url_dead: 6/6" in text


# ── The guard, and the headers ───────────────────────────────────────────────


@pytest.mark.parametrize(
    "path",
    [
        "/review/surface/..%2f..%2fREADME.md",
        "/review/surface/..%2f..%2f..%2fetc%2fpasswd",
        "/review/evidence/..%2f..%2fpytest.ini",
        "/review/evidence/..%2f..%2faudit-2026-10%2fFINDINGS.md",
        "/review/doc/..%2f..%2fetc%2fpasswd",
    ],
)
def test_a_traversal_out_of_the_review_directories_is_refused(client, path):
    """Encoded, because a normalised ``..`` never reaches the handler.

    The refusal is the *absence of the content*, not any particular status: for
    these five the guard must answer 404 rather than a document from outside the
    directory it serves.
    """
    response = client.get(path)
    assert response.status_code == 404, f"{path} answered {response.status_code}"
    assert b"root:" not in response.content, "a file from outside the review directories was served"


@pytest.mark.parametrize(
    ("directory", "climbing", "legal"),
    [
        (PROTOTYPES, "WP-10-saved-views/../WP-10-saved-views/saved-views.html",
         "WP-10-saved-views/saved-views.html"),
        (DESIGN, "../design/reachability-injected-defects.json", "reachability-injected-defects.json"),
    ],
)
def test_a_dot_segment_is_refused_even_when_it_resolves_inside(directory, climbing, legal):
    """The allowlist is a guard in its own right, and it needs a test of its own.

    Found by injection: with the allowlist removed, the encoded-traversal tests
    above still passed — the *confinement* check caught them, so nothing in the
    suite noticed the allowlist had gone. The two guards are independent, and a
    property that no test can fail is not a control.
    """
    from fastapi import HTTPException

    from core.review_surfaces import _confine

    legal_path = _confine(REPO_ROOT, directory, legal)
    assert legal_path.is_file(), "the legal path must resolve, or this test proves nothing"

    with pytest.raises(HTTPException) as refusal:
        _confine(REPO_ROOT, directory, climbing)
    assert refusal.value.status_code == 404, "a dot segment is refused, not resolved"


def test_an_unknown_document_name_is_refused(client):
    assert client.get("/review/doc/settings").status_code == 404
    assert client.get("/review/surface/no-such-file.html").status_code == 404


def test_the_review_pages_bring_their_own_policy(client):
    """Their own CSP, and the application's CSP unchanged everywhere else."""
    review = client.get("/review/")
    policy = review.headers.get("content-security-policy", "")
    assert policy.startswith("default-src 'none'"), f"the review page's CSP is not its own: {policy}"
    assert "connect-src 'none'" in policy
    assert review.headers.get("cache-control") == "no-store"

    # Control: a path outside /review/ must NOT carry the review policy. If this
    # ever passes with the review policy, the middleware exception is too wide.
    control = client.get("/api/v1/health")
    control_policy = control.headers.get("content-security-policy", "")
    # Presence first. Asserting only that the review policy is *absent* passes when
    # the exception has removed the application's own header — which is what the
    # injection found: an empty header is not an unchanged header.
    assert control_policy, "the application's own CSP is missing from a non-review path"
    assert not control_policy.startswith("default-src 'none'"), (
        "the review policy leaked onto a non-review path: the application's headers changed"
    )
