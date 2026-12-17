"""Measure every route and the page behind it — the instrument for the all-pages walk."""

from __future__ import annotations
import re
import tempfile
from pathlib import Path
from typing import TypedDict

FE = Path("/home/user/HOPEFX-AI-TRADING/frontend")
SRC = FE / "src"
APP = (SRC / "App.tsx").read_text(encoding="utf-8")


class Route(TypedDict):
    path: str
    component: str | None
    raw: str
    gated: bool
    auth: bool
    redirect: bool


class PageRow(Route):
    file: str
    lines: int
    api: int
    todo: int
    tested: bool


# 1. lazy imports: component name -> module path
lazy: dict[str, str] = {}
for m in re.finditer(r"const\s+(\w+)\s*=\s*React\.lazy\(\s*\(\)\s*=>\s*import\(['\"]([^'\"]+)['\"]\)\s*\)", APP):
    lazy[m.group(1)] = m.group(2)

# 2. routes: path -> component name (as written in JSX), and the guard style
routes: list[Route] = []
for m in re.finditer(r"<Route\s+path=\{?['\"]([^'\"]+)['\"]\}?\s+element=\{([^\n]*?)\}\s*/>", APP):
    path, element = m.group(1), m.group(2)
    component_match = re.search(r"<([A-Z]\w+)\s*/>", element)
    routes.append(
        {
            "path": path,
            "component": component_match.group(1) if component_match else None,
            "raw": element,
            "gated": bool(re.search(r"gated\(", element)),
            "auth": "AuthGuard" in element,
            "redirect": "Navigate" in element or "CanonicalRedirect" in element,
        }
    )

PLACEHOLDER = re.compile(
    r"coming soon|not implemented|TODO|FIXME|lorem ipsum|placeholder text|🚧|under construction|WIP\b", re.I
)
API_CALL = re.compile(
    r"\bapi\s*\.\s*(?:get|post|put|patch|delete)\b"
    r"|\b\w+Api\s*\.\s*\w+"
    r"|\bservices?\s*\.\s*\w+"
    r"|useQuery\(|useMutation\("
    r"|usePositions\(|usePricingPlans\(|useDataFreshness\("
    r"|getApiBase\(\)|fetch\("
)


def page_file(module: str) -> Path | None:
    for base in (SRC, SRC / "pages"):
        for cand in (base / (module.lstrip("./") + ".tsx"), base / (module.lstrip("./") + ".ts")):
            if cand.exists():
                return cand
    rel = module.lstrip("./")
    hits = list(SRC.rglob(Path(rel).name + ".tsx")) + list(SRC.rglob(Path(rel).name + ".ts"))
    return hits[0] if hits else None


tests_dir = SRC / "test"
test_text = "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in tests_dir.glob("*.test.*"))

rows: list[PageRow] = []
for r in routes:
    component_name = r["component"]
    f = page_file(lazy[component_name]) if component_name in lazy else None
    body = f.read_text(encoding="utf-8", errors="ignore") if f else ""
    rows.append(
        {
            **r,
            "file": str(f.relative_to(FE)) if f else "",
            "lines": body.count("\n") + 1 if body else 0,
            "api": len(API_CALL.findall(body)),
            "todo": len(PLACEHOLDER.findall(body)),
            "tested": (component_name in test_text) if component_name else False,
        }
    )

print(
    f"routes {len(rows)} · lazy components {len(lazy)} · distinct page files {len({r['file'] for r in rows if r['file']})}"
)
print(f"routes without a resolved page file: {[r['path'] for r in rows if not r['file']]}")
print(f"redirect-only routes: {[r['path'] for r in rows if r['redirect']]}")
suspicious = [r for r in rows if r["file"] and (r["api"] == 0 or r["todo"] or not r["tested"])]
print(f"\nroutes whose page has no data call, a TODO/placeholder, or no test: {len(suspicious)} of {len(rows)}")
print(f"{'path':34}{'lines':>6}{'api':>5}{'todo':>5}  tested  page")
for r in suspicious:
    flag = "no-api" if r["api"] == 0 else ""
    print(
        f"{r['path']:34}{r['lines']:>6}{r['api']:>5}{r['todo']:>5}  {'yes' if r['tested'] else 'NO ':>6}  {r['file']} {flag}"
    )

out = Path(tempfile.gettempdir()) / "pages.tsv"
out.write_text(
    "\n".join(
        f"{r['path']}\t{r['component']}\t{r['file']}\t{r['lines']}\t{r['api']}\t{r['todo']}\t{r['tested']}"
        for r in rows
    )
)
print(f"\nwritten {out}")
