# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Model compression on numpy weights (crosswalk 3.7.08, 3.7.09, 3.7.10, 3.7.15, 3.7.19).

* ``quantize``  -- symmetric int8 quantisation, per-tensor or per-channel.
* ``prune``     -- global or per-tensor magnitude pruning.
* ``distill``   -- softmax-regression student fitted to a teacher's
                   temperature-softened probabilities.
* ``merge``     -- weighted averaging of same-architecture weight dicts.
* ``report``    -- size and reconstruction error of a compressed model.

These operate on plain ``dict[str, np.ndarray]`` weights. They do not touch the
committed production artifacts, register or activate anything, and report
measured error rather than asserting a compressed model is "as good": that
must be shown on held-out data through the normal evaluation and promotion
path (``ml.experiment_tracker.promotion_eligible``).
"""
