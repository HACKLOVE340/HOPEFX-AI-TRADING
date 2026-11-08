# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Annotation project: items, labels, agreement and adjudication."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime


class AnnotationError(ValueError):
    pass


@dataclass
class _Item:
    item_id: str
    payload: str
    labels: dict[str, str] = field(default_factory=dict)
    prelabels: dict[str, str] = field(default_factory=dict)
    adjudicated: tuple[str, str, str] | None = None  # (label, adjudicator, reason)


@dataclass(frozen=True)
class LabelEvent:
    item_id: str
    annotator: str
    label: str
    at: str


class AnnotationProject:
    def __init__(
        self, name: str, labels: tuple[str, ...], *, min_annotators: int = 2, allow_model_prelabels: bool = False
    ):
        if len(set(labels)) < 2:  # noqa: PLR2004
            raise AnnotationError("a label set needs at least two distinct labels")
        if min_annotators < 1:
            raise AnnotationError("min_annotators must be >= 1")
        self.name = name
        self.labels = tuple(labels)
        self.min_annotators = min_annotators
        self.allow_model_prelabels = allow_model_prelabels
        self._items: dict[str, _Item] = {}
        self.history: list[LabelEvent] = []

    def add_item(self, item_id: str, payload: str) -> None:
        if item_id in self._items:
            raise AnnotationError(f"duplicate item {item_id!r}")
        self._items[item_id] = _Item(item_id, payload)

    def label(self, item_id: str, annotator: str, label: str) -> None:
        item = self._items.get(item_id)
        if item is None:
            raise AnnotationError(f"unknown item {item_id!r}")
        if label not in self.labels:
            raise AnnotationError(f"label {label!r} not in label set")
        if not annotator.strip():
            raise AnnotationError("annotator id required")
        if annotator.startswith("model:"):
            if not self.allow_model_prelabels:
                raise AnnotationError("model annotators are not permitted in this project")
            item.prelabels[annotator] = label
        else:
            item.labels[annotator] = label
        self.history.append(LabelEvent(item_id, annotator, label, datetime.now(UTC).isoformat()))

    def status(self, item_id: str) -> str:
        item = self._items[item_id]
        if item.adjudicated:
            return "adjudicated"
        if len(item.labels) < self.min_annotators:
            return "needs_labels"
        return "agreed" if len(set(item.labels.values())) == 1 else "disputed"

    def adjudicate(self, item_id: str, adjudicator: str, label: str, reason: str) -> None:
        item = self._items[item_id]
        if self.status(item_id) != "disputed":
            raise AnnotationError("only disputed items are adjudicated")
        if adjudicator in item.labels:
            raise AnnotationError("an adjudicator may not have labelled the item")
        if adjudicator.startswith("model:"):
            raise AnnotationError("a model may not adjudicate")
        if label not in self.labels or not reason.strip():
            raise AnnotationError("adjudication needs a valid label and a reason")
        item.adjudicated = (label, adjudicator, reason)

    def gold(self) -> dict[str, str]:
        """Final human labels: unanimous, or adjudicated. Disputed/unlabelled items are absent."""
        out: dict[str, str] = {}
        for iid, item in self._items.items():
            st = self.status(iid)
            if st == "agreed":
                out[iid] = next(iter(item.labels.values()))
            elif st == "adjudicated" and item.adjudicated:
                out[iid] = item.adjudicated[0]
        return out

    def label_distribution(self) -> Counter[str]:
        return Counter(self.gold().values())

    def pair_labels(self, a: str, b: str) -> tuple[list[str], list[str]]:
        both = [i for i in self._items.values() if a in i.labels and b in i.labels]
        return [i.labels[a] for i in both], [i.labels[b] for i in both]
