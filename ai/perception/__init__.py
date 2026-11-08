# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Perception contracts (crosswalk 3.8.05, 3.8.11, 3.8.12, 3.8.16, 3.8.17, 3.8.18, 3.10.15).

``contract`` -- typed requests/results and a provider protocol for video
understanding, gesture, facial expression, object detection, OCR and
toxicity. No model ships: with no provider registered every task raises
``PerceptionUnavailable``. Outputs are validated (confidence in [0, 1],
boxes inside the frame). Facial expression requires an explicit consent
flag and refuses any output carrying identity fields.

``tracking`` -- a real IoU + constant-velocity Kalman multi-object tracker
over boxes a detector (or a caller) supplies.

Not wired into trading, risk, execution or brokers.
"""
