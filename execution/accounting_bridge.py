# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Execution's entry point to the fill-posting spec.

The postings themselves live in `finance/posting_spec.py`, because `finance` owns
the books and `execution -> finance` is an allowed edge while `finance ->
execution` is not. This module exists so `execution` importers keep one obvious
name to reach for, and it re-exports rather than reimplements.

**Do not add posting logic here.** A second copy is how the executor and the REST
route end up describing different books, which is the defect this work removed.
"""

from __future__ import annotations

from finance.posting_spec import (
    ACCOUNTING_POSTED,
    ACCOUNTING_UNCONFIRMED,
    post_fill,
)

__all__ = ["ACCOUNTING_POSTED", "ACCOUNTING_UNCONFIRMED", "post_fill"]
