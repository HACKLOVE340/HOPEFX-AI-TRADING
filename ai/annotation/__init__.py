# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Data annotation with multiple annotators (crosswalk 3.15.08).

``AnnotationProject`` holds items, a fixed label set and per-annotator labels.
An item is ``agreed`` when enough independent annotators concur, otherwise it
needs adjudication -- by someone who did NOT label it, with a reason. Gold
labels never come from a model: ``annotator`` ids starting with ``model:`` are
refused unless the project explicitly allows machine pre-labels, and those are
kept separate and never count toward agreement.

``agreement`` provides Cohen's kappa (two raters) and Fleiss' kappa (many).
In memory; no production caller.
"""

from ai.annotation.agreement import cohen_kappa, fleiss_kappa, percent_agreement
from ai.annotation.project import AnnotationError, AnnotationProject

__all__ = ["AnnotationError", "AnnotationProject", "cohen_kappa", "fleiss_kappa", "percent_agreement"]
