# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The coverage gate must pair a test file with a module only when the file
names THAT module, not a longer name that ends with it.

`scripts/pre_commit_coverage.py::_imports_module` decides which test files are
"paired" with a production module; the gate then measures that module from
those files under a time cap of ``max(60, min(180, 10 x paired files))``.

Its dotted forms were bare substrings. The ``f"{dotted}."`` form, for the
package ``finance``, matched inside ``yfinance.download(...)``, so ten test files
that import no ``finance`` module at all (``test_yfinance_source.py``,
``test_ml_train_with_macro.py``, ``test_price_engine_resolution_order.py``, ...)
were charged to the finance package's ``__init__``: about 145 s of unrelated
model training in that module's run, which then timed out and produced no
number. The same looseness reaches any module whose dotted name is the tail of
another one (``meta`` + ``data``), and the ``import {dotted}`` form had no
right-hand boundary, so importing ``finance_tools`` counted as importing the
finance package.

Owner decision 2026-12-07: a dotted module name matches only where it starts at
a boundary that is neither an identifier character nor a dot, and ``import
{dotted}`` matches only where the name ends at a non-identifier character.
Every form that legitimately paired a test before still pairs, and
``importlib.import_module("<name>")`` now pairs on its own merits.

The synthetic texts use a fictional package, ``acct``, so that this file does
not itself become a paired test of real modules through its own literals.
"""

from __future__ import annotations

import importlib.util
import pathlib
import sys

import pytest

pytestmark = pytest.mark.unit

REPO = pathlib.Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def hook():
    spec = importlib.util.spec_from_file_location(
        "pre_commit_coverage_pairing", REPO / "scripts" / "pre_commit_coverage.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


PKG = pathlib.Path("acct/__init__.py")
BOOKS = pathlib.Path("acct/books.py")
REAL_FINANCE = pathlib.Path("finance") / "__init__.py"


class TestALongerNameThatEndsWithTheModuleDoesNotPair:
    def test_a_longer_attribute_name_is_not_the_package(self, hook) -> None:
        assert not hook._imports_module("df = yacct.download('GC=F')\n", PKG)

    def test_a_dotted_path_ending_in_the_name_is_not_the_package(self, hook) -> None:
        text = 'monkeypatch.setattr("vendor.sources.yacct.Ticker", Fake)\n'
        assert not hook._imports_module(text, PKG)

    def test_a_parent_package_prefix_is_not_the_module(self, hook) -> None:
        """`legacy.acct.books.` names a different module than `acct/books.py`."""
        assert not hook._imports_module("x = legacy.acct.books.post\n", BOOKS)

    def test_a_prefix_glued_to_the_package_is_not_the_package(self, hook) -> None:
        """`metaacct.books.x` is not `acct.books.x` (the `metadata` / `data` case)."""
        assert not hook._imports_module("value = metaacct.books.run\n", BOOKS)

    def test_import_of_a_longer_name_is_not_the_module(self, hook) -> None:
        assert not hook._imports_module("import acct_tools\n", PKG)
        assert not hook._imports_module("import acct.books_v2\n", BOOKS)

    def test_import_module_of_a_longer_name_is_not_the_module(self, hook) -> None:
        assert not hook._imports_module('importlib.import_module("acct_tools")\n', PKG)
        assert not hook._imports_module('importlib.import_module("yacct")\n', PKG)

    def test_the_real_yfinance_test_files_are_not_charged_to_finance(self, hook) -> None:
        """Asserted against the files on disk, which is where the 145 s came from."""
        offenders = [
            "tests/unit/test_yfinance_source.py",
            "tests/unit/test_ml_train_with_macro.py",
            "tests/unit/test_price_engine_resolution_order.py",
        ]
        for rel in offenders:
            text = (REPO / rel).read_text(encoding="utf-8")
            assert not hook._imports_module(text, REAL_FINANCE), rel


class TestEveryLegitimateFormStillPairs:
    """Positive controls: the fix must narrow false pairs and nothing else."""

    @pytest.mark.parametrize(
        "text",
        [
            "from acct.books import post\n",
            "from acct import books\n",
            "from acct import (\n    outbox,\n    books as bk,\n)\n",
            "import acct.books\n",
            "import acct.books as bk\n",
            "x = acct.books.post\n",
            'monkeypatch.setattr("acct.books.post", fake)\n',
            "mock.patch('acct.books.post')\n",
            "    acct.books.post(1)\n",
            "(acct.books.post)\n",
            "[acct.books.post]\n",
            "f(acct.books.post)\n",
            'importlib.import_module("acct.books")\n',
            "importlib.import_module( 'acct.books' )\n",
        ],
    )
    def test_the_module_is_paired(self, hook, text: str) -> None:
        assert hook._imports_module(text, BOOKS), text

    @pytest.mark.parametrize(
        "text",
        [
            "from acct import LedgerError\n",
            "import acct\n",
            "import acct as fin\n",
            "import acct, os\n",
            "import acct.books\n",
            "from acct.books import post\n",
            "x = acct.something\n",
            'monkeypatch.setattr("acct.LEDGER", 1)\n',
            'mod = importlib.import_module("acct")\n',
            'mod = __import__("acct")\n',
            'importlib.import_module("acct.books")\n',
        ],
    )
    def test_the_package_init_is_paired(self, hook, text: str) -> None:
        """Importing a package, or anything inside it, executes its __init__.py."""
        assert hook._imports_module(text, PKG), text

    def test_the_real_finance_tests_still_pair(self, hook) -> None:
        paired = {str(p) for p in hook._find_test_files(REAL_FINANCE)}
        assert "tests/unit/test_finance_foundation.py" in paired, sorted(paired)

    def test_a_test_that_loads_the_module_by_import_module_is_paired(self, hook) -> None:
        """The old rule paired this file with the repository's `redis` shim only
        by accident, through `fakeredis.`; it loads the shim with
        `importlib.import_module`, and must stay paired for that reason."""
        paired = {str(p) for p in hook._find_test_files(pathlib.Path("redis") / "__init__.py")}
        assert "tests/unit/test_jobs_shared_worker_ownership.py" in paired

    def test_a_sibling_module_is_still_not_paired(self, hook) -> None:
        assert not hook._imports_module("from acct import outbox\n", BOOKS)
