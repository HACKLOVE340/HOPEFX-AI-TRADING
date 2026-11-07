"""The density control reaches numeric spacing now, and nothing moved to get there.

`DENSITY-CANNOT-REACH`: `data-density` is stamped on every route, `index.css`
specifies three tiers, and the control changed almost nothing — because `p-4`
compiled to a fixed `1rem` and a literal pixel is not in the cascade.

The closing move is in the Tailwind config, not in a thousand call sites: every
numeric spacing key the application uses is bound to `var(--dsp-*)`, so `p-4`
compiles to `padding: var(--dsp-4)` and the tiers can move it. Three properties
make that safe, and each is asserted here rather than assumed:

* **the anchor** — at the default (`promax`) tier every step equals the rem it
  replaced, so adopting it moved no pixel for anybody;
* **the tiers** — every bound step is declared in all three tiers, so a tier that
  forgets one falls back to the default rather than to nothing, and the order is
  `comfortable > promax > ultra` (a "dense" tier that is looser than the default
  is the control inverted);
* **the ratchet** — a numeric utility the config does not bind is counted as
  unreachable, so adding `p-9` without a step blocks instead of quietly landing
  outside the cascade.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
CSS = ROOT / "frontend" / "src" / "index.css"
CONFIG = ROOT / "frontend" / "tailwind.config.ts"

_DECL = re.compile(r"--dsp-([0-9-]+):\s*([0-9.]+)px;")


def _block(css: str, header: str) -> str:
    """The body of the first `header` rule. Flat blocks only, which these are."""
    i = css.index(header)
    start = i + len(header)
    end = css.index("}", start)
    return css[start:end]


def _declared(body: str) -> dict[str, float]:
    return {key: float(value) for key, value in _DECL.findall(body)}


@pytest.fixture(scope="module")
def tiers() -> dict[str, dict[str, float]]:
    css = CSS.read_text(encoding="utf-8")
    return {
        "promax": _declared(css[: css.index("[data-density=")]),  # :root is the default tier
        "ultra": _declared(_block(css, '[data-density="ultra"] {')),
        "comfortable": _declared(_block(css, '[data-density="comfortable"] {')),
    }


def _bound_keys() -> list[str]:
    return re.findall(r"'([0-9]+(?:\.[0-9]+)?)':\s*'var\(--dsp-", CONFIG.read_text(encoding="utf-8"))


def test_the_config_binds_the_numeric_keys_the_application_uses():
    keys = set(_bound_keys())
    assert keys, "no numeric spacing key is bound to var(--dsp-*); the whole fix is absent"
    for required in {"0", "1", "2", "3", "4", "6"}:
        assert required in keys, f"p-{required} is used in the application and is not bound"


def test_every_bound_key_has_a_step_in_all_three_tiers(tiers):
    for key in _bound_keys():
        name = key.replace(".", "-")
        for tier, steps in tiers.items():
            assert name in steps, f"--dsp-{name} is bound in the config but missing from {tier}"


def test_the_default_tier_is_byte_identical_to_the_rem_it_replaced(tiers):
    """This is the anchor: at `promax`, `p-4` is 16px, exactly as it was before."""
    for key, value in tiers["promax"].items():
        expected = float(key.replace("-", ".")) * 4.0
        assert value == expected, f"--dsp-{key} is {value}px at promax, not the {expected}px anchor"


def test_the_tiers_move_in_the_right_direction(tiers):
    for key in tiers["promax"]:
        if key == "0":
            continue
        comfortable = tiers["comfortable"][key]
        promax = tiers["promax"][key]
        ultra = tiers["ultra"][key]
        assert comfortable > promax > ultra, (
            f"--dsp-{key}: comfortable={comfortable} promax={promax} ultra={ultra} — "
            "a denser tier must not be looser"
        )


def test_an_unbound_numeric_utility_is_counted_as_unreachable():
    """The ratchet's own rule, called directly so it cannot be asserted in prose."""
    from scripts.frontend_size_ratchet import _mapped_numeric_keys, _unreachable_space

    mapped = _mapped_numeric_keys(ROOT)
    assert "4" in mapped
    assert _unreachable_space('className="p-4 gap-2"', mapped) == 0
    assert _unreachable_space('className="p-9 gap-2"', mapped) == 1, (
        "a numeric utility the config does not bind was counted as reachable"
    )


def test_the_binding_check_fails_closed_without_a_config(tmp_path):
    """A missing config must not read as 'everything is bound'."""
    from scripts.frontend_size_ratchet import _mapped_numeric_keys

    assert _mapped_numeric_keys(tmp_path) == frozenset()
