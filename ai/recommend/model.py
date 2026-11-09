# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Implicit-feedback page recommender: decayed co-occurrence + popularity + LTR.

Privacy rules enforced here, not by convention:

* Tenant isolation: every statistic is built per tenant. Nothing computed from
  one tenant's events is ever read when serving another tenant.
* Consent: interactions from users without consent are DROPPED at fit time (not
  used for co-occurrence, history or popularity). A user without consent gets
  popularity-only recommendations, computed from consenting users' aggregate.
* Items are catalogue pages only; an interaction naming anything else is
  discarded, so no instrument, trade or position can enter or leave the model.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np

from ai.recommend.catalogue import Item, load_catalogue
from ai.recommend.ranker import FEATURES, PairwiseRanker

_DAY = 86400.0


@dataclass(frozen=True)
class Interaction:
    tenant_id: str
    user_id: str
    item_id: str
    timestamp: datetime
    weight: float = 1.0

    @property
    def ts(self) -> float:
        t = self.timestamp
        if t.tzinfo is None:
            t = t.replace(tzinfo=UTC)
        return t.timestamp()


@dataclass(frozen=True)
class Recommendation:
    item_id: str
    label: str
    score: float
    reason: str
    source: str  # "cooccurrence" | "group_affinity" | "popularity"


class _State:
    """Everything learned from ONE tenant's consenting events."""

    def __init__(
        self,
        idx: dict[str, int],
        items: list[Item],
        events: list[Interaction],
        now: float,
        half_life_days: float,
        pop_days: float,
    ):
        n = len(items)
        lam = math.log(2.0) / (half_life_days * _DAY)
        raw: dict[str, np.ndarray] = defaultdict(lambda: np.zeros(n))
        pop_raw: dict[str, np.ndarray] = defaultdict(lambda: np.zeros(n))
        self.seen: dict[str, set[int]] = defaultdict(set)
        self.observed = np.zeros(n, dtype=bool)  # pages this tenant's consenting users actually used
        self.latest: dict[str, tuple[float, int]] = {}
        for e in events:
            j = idx[e.item_id]
            raw[e.user_id][j] += e.weight * math.exp(-lam * (now - e.ts))
            self.seen[e.user_id].add(j)
            self.observed[j] = True
            if now - e.ts <= pop_days * _DAY:
                pop_raw[e.user_id][j] += e.weight
            if e.user_id not in self.latest or e.ts >= self.latest[e.user_id][0]:
                self.latest[e.user_id] = (e.ts, j)
        self.v = {u: np.minimum(1.0, x) for u, x in raw.items()}  # cap: one heavy user cannot dominate
        pop = np.zeros(n)
        for x in pop_raw.values():
            pop += np.minimum(1.0, x)
        self.pop = pop / pop.max() if pop.max() > 0 else pop
        # decayed co-occurrence: sum over users of min(v_ui, v_uj), cosine-normalised
        c = np.zeros((n, n))
        mass = np.zeros(n)
        for x in self.v.values():
            nz = np.flatnonzero(x)
            mass[nz] += x[nz]
            for a in nz:
                c[a, nz] += np.minimum(x[a], x[nz])
        np.fill_diagonal(c, 0.0)
        # mass >= 0 (weights > 0); zero handled by where=d > 0
        d = np.sqrt(np.outer(mass, mass))  # healer: ignore
        self.C = np.divide(c, d, out=np.zeros_like(c), where=d > 0)
        self.groups = [it.group for it in items]
        self.group_names = sorted(set(self.groups))
        self.group_of = np.array([self.group_names.index(g) for g in self.groups])

    def features(self, user: str) -> tuple[np.ndarray, np.ndarray]:
        """(n_items x 4 feature matrix, n_items x n_items per-seed contributions v_i*C[i,j])."""
        v = self.v[user]
        contrib = v[:, None] * self.C
        co = contrib.sum(axis=0)
        co = co / co.max() if co.max() > 0 else co
        gmass = np.bincount(self.group_of, weights=v, minlength=len(self.group_names))
        gmass = gmass / gmass.sum() if gmass.sum() > 0 else gmass
        ga = gmass[self.group_of]
        li = self.C[self.latest[user][1]].copy()
        li = li / li.max() if li.max() > 0 else li
        return np.column_stack([co, self.pop, ga, li]), contrib


class Recommender:
    def __init__(
        self,
        catalogue: dict[str, Item] | None = None,
        *,
        half_life_days: float = 14.0,
        popularity_window_days: float = 7.0,
        allowed_access: Collection[str] = ("user",),
        seed: int = 0,
    ) -> None:
        cat = catalogue if catalogue is not None else load_catalogue()
        self.catalogue = cat
        self.items = [cat[k] for k in sorted(cat)]
        self.idx = {it.item_id: i for i, it in enumerate(self.items)}
        self.half_life_days = half_life_days
        self.pop_days = popularity_window_days
        self.allowed = np.array([it.access in set(allowed_access) for it in self.items])
        self.seed = seed
        self.ranker = PairwiseRanker()
        self._states: dict[str, _State] = {}
        self._consent: set[tuple[str, str]] = set()
        self.now: float = 0.0
        self.dropped_unknown_item = 0
        self.dropped_no_consent = 0

    # ---- fitting -------------------------------------------------------
    def _clean(self, events: Iterable[Interaction], consent: set[tuple[str, str]], as_of: float | None):
        out: list[Interaction] = []
        unknown = no_consent = 0
        for e in events:
            if not (math.isfinite(e.weight) and e.weight > 0):
                raise ValueError("interaction weight must be finite and > 0")
            if as_of is not None and e.ts > as_of:
                raise ValueError("interaction is after as_of: refusing to train on the future")
            if e.item_id not in self.idx:
                unknown += 1
            elif (e.tenant_id, e.user_id) not in consent:
                no_consent += 1
            else:
                out.append(e)
        return out, unknown, no_consent

    def _build(self, events: list[Interaction], now: float) -> dict[str, _State]:
        by_tenant: dict[str, list[Interaction]] = defaultdict(list)
        for e in events:
            by_tenant[e.tenant_id].append(e)
        return {
            t: _State(self.idx, self.items, ev, now, self.half_life_days, self.pop_days) for t, ev in by_tenant.items()
        }

    def fit(
        self,
        interactions: Iterable[Interaction],
        consent: Collection[tuple[str, str]],
        *,
        as_of: datetime | None = None,
        train_ranker: bool = True,
    ) -> Recommender:
        """Fit from events. ``consent`` is a collection of (tenant_id, user_id)."""
        self._consent = set(consent)
        cutoff = Interaction("", "", "", as_of).ts if as_of is not None else None
        events, self.dropped_unknown_item, self.dropped_no_consent = self._clean(
            list(interactions), self._consent, cutoff
        )
        self.now = cutoff if cutoff is not None else max((e.ts for e in events), default=0.0)
        self._states = self._build(events, self.now)
        self.ranker = PairwiseRanker()
        if train_ranker and events:
            self._train_ranker(events)
        return self

    def _train_ranker(self, events: list[Interaction], min_pairs: int = 20) -> None:
        """Inner temporal split: fit on the first 75% of the time span, label the rest."""
        t0 = min(e.ts for e in events)
        t_in = t0 + 0.75 * (self.now - t0)
        past = [e for e in events if e.ts <= t_in]
        future = [e for e in events if e.ts > t_in]
        states = self._build(past, t_in)
        rng = np.random.default_rng(self.seed)
        fut: dict[tuple[str, str], set[int]] = defaultdict(set)
        for e in future:
            fut[(e.tenant_id, e.user_id)].add(self.idx[e.item_id])
        pos_rows, neg_rows = [], []
        for (tenant, user), labels in sorted(fut.items()):
            st = states.get(tenant)
            if st is None or user not in st.v:
                continue
            x, _ = st.features(user)
            unseen = [
                j for j in range(len(self.items)) if j not in st.seen[user] and self.allowed[j] and st.observed[j]
            ]
            pos = [j for j in sorted(labels) if j in unseen]
            neg = [j for j in unseen if j not in labels]
            if not pos or not neg:
                continue
            for j in pos:
                pos_rows.append(x[j])
                neg_rows.append(x[neg[int(rng.integers(len(neg)))]])
        if len(pos_rows) >= min_pairs:
            self.ranker.fit(np.array(pos_rows), np.array(neg_rows))

    # ---- serving -------------------------------------------------------
    def recommend(self, tenant_id: str, user_id: str, k: int = 5) -> list[Recommendation]:
        st = self._states.get(tenant_id)
        if st is None or k <= 0:
            return []
        personalised = (tenant_id, user_id) in self._consent and user_id in st.v
        if not personalised:
            return self._popularity(st, k, exclude=set())
        x, contrib = st.features(user_id)
        scores = self.ranker.score(x)
        parts = x * self.ranker.w  # per-feature contribution to each item's score
        order = [
            j
            for j in np.argsort(-scores, kind="stable")
            if self.allowed[j] and st.observed[j] and j not in st.seen[user_id] and scores[j] > 0
        ]
        recs: list[Recommendation] = []
        for j in order[:k]:
            top = int(np.argmax(parts[j]))
            name = FEATURES[top]
            if name in ("cooccurrence", "latest_seed"):
                seed_i = int(np.argmax(contrib[:, j]))
                reason = f"people who used {self.items[seed_i].label} also used {self.items[j].label}"
                src = "cooccurrence"
            elif name == "group_affinity":
                reason = f"you often use {self.items[j].group} pages"
                src = "group_affinity"
            else:
                reason = f"popular in the last {self.pop_days:g} days"
                src = "popularity"
            recs.append(
                Recommendation(self.items[j].item_id, self.items[j].label, round(float(scores[j]), 6), reason, src)
            )
        if len(recs) < k:  # top up with popularity so a thin history still gets an answer
            have = {r.item_id for r in recs}
            recs += self._popularity(
                st, k - len(recs), exclude=have | {self.items[j].item_id for j in st.seen[user_id]}
            )
        return recs

    def _popularity(self, st: _State, k: int, exclude: set[str]) -> list[Recommendation]:
        order = [
            j
            for j in np.argsort(-st.pop, kind="stable")
            if self.allowed[j] and st.pop[j] > 0 and self.items[j].item_id not in exclude
        ]
        return [
            Recommendation(
                self.items[j].item_id,
                self.items[j].label,
                round(float(st.pop[j]), 6),
                f"popular in the last {self.pop_days:g} days",
                "popularity",
            )
            for j in order[:k]
        ]
