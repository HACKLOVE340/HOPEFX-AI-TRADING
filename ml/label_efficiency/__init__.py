# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Learning with fewer labels (crosswalk 3.2.03, 3.2.06, 3.2.12, 3.7.13).

* ``active``      -- uncertainty / margin / entropy query selection.
* ``self_training`` -- semi-supervised pseudo-labelling with a confidence floor
                     and a record of which labels are pseudo.
* ``curriculum``  -- easy-to-hard ordering and staged pacing.
* ``preference``  -- Bradley-Terry reward model from pairwise human preferences
                     (the reward-modelling half of RLHF; no policy optimisation).

Research utilities on numpy arrays. Nothing here trains or replaces a
production model, and no module imports trading, risk or execution.
"""
