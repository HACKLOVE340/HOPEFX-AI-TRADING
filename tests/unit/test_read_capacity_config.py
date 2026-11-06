# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Capacity parsing and opt-in role selection, without provider dependencies."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from ai.gateway.task_routing import select_generation_role
from ai.jobs.runner import configured_max_concurrent


class CapacityConfigTests(unittest.TestCase):
    def test_default_and_bounded_operator_configuration(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(configured_max_concurrent(), 4)
        for raw, expected in [("1", 1), ("24", 24), ("0", 4), ("25", 4), ("bad", 4), ("", 4)]:
            with self.subTest(value=raw), patch.dict(os.environ, {"HOPEFX_AI_MAX_CONCURRENT": raw}):
                self.assertEqual(configured_max_concurrent(), expected)

    def test_auto_is_conservative_and_explicit_roles_are_preserved(self):
        for prompt, expected in [
            ("Rewrite this paragraph", "fast"),
            ("Please correct grammar in this note", "fast"),
            ("Rewrite this trade risk report", "reasoning"),
            ("Explain the evidence", "reasoning"),
            ("", "reasoning"),
        ]:
            with self.subTest(prompt=prompt):
                self.assertEqual(select_generation_role("auto", prompt), expected)
        for role in ("fast", "reasoning", "vision"):
            self.assertEqual(select_generation_role(role, "trade risk"), role)
        with self.assertRaises(ValueError):
            select_generation_role("unknown", "Rewrite this paragraph")
