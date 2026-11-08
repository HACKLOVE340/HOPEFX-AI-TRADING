# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Small-scale numpy research methods, run on SYNTHETIC data only.

Crosswalk rows: 3.1.08 diffusion (``diffusion``), 3.1.10 mixture-of-experts
(``moe``), 3.1.11 world models (``world_model``), 3.2.04 self-supervised
(``self_supervised``), 3.2.09 transfer (``transfer``), 3.2.10 federated
(``federated``), 3.2.14 meta-learning (``meta_learning``), 3.7.14 adversarial
training (``adversarial``), 3.7.17 architecture search (``nas``).

Each method genuinely trains and is measured against a baseline in tests. None
is a production model: nothing here reads market data, registers or activates
an artifact, or is imported by trading, risk, execution or broker code (an AST
test enforces the last). Every result carries ``data="synthetic"``.
"""

SYNTHETIC = "synthetic"
