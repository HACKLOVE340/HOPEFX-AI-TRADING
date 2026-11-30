# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Imports every module that registers HF pins, so the fetch script sees all groups."""

from __future__ import annotations

from ai.hf_models import pins  # noqa: F401
from ai.guardrails import injection_model  # noqa: F401
from ai.perception import toxic_bert  # noqa: F401
from ai.guardrails import safety_model  # noqa: F401
from ai.evals import eval_pack  # noqa: F401
from ai.nlp import fin_sentiment  # noqa: F401
from ai.guardrails import pii_model  # noqa: F401
from ai.perception import rtdetr  # noqa: F401
from ai.perception import florence  # noqa: F401
