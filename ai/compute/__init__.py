# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Compute planning and inference optimisation (crosswalk 3.11.04, 3.11.09, 3.11.11).

* ``gpu_scheduler`` -- a bin-packing PLANNER for GPU jobs. It launches nothing;
  this repository has no GPU.
* ``inference_opt`` -- batching, result caching and early-exit cascades with
  measured latency/agreement reports.
* ``edge`` -- int8 edge packages with size/latency budgets; ONNX export
  refuses unless the ``onnx`` package is installed (it is not here).

Not wired into trading, risk, execution or brokers.
"""
