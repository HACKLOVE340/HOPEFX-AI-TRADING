# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Offline evaluation: temporal split, hit-rate@k, nDCG@k, coverage, vs popularity."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import numpy as np

from ai.recommend.catalogue import Item, load_catalogue
from ai.recommend.model import Interaction, Recommender

_P_COMMON = 0.25  # synthetic: share of events on pages everyone visits
_P_PERSONA = 0.90  # cumulative: persona pages; the rest is noise


def temporal_split(events: Sequence[Interaction], t: datetime) -> tuple[list[Interaction], list[Interaction]]:
    """train = strictly before t, test = at or after t. Disjoint and exhaustive."""
    cut = Interaction("", "", "", t).ts
    train = [e for e in events if e.ts < cut]
    test = [e for e in events if e.ts >= cut]
    return train, test


def hit_rate_at_k(ranked: Sequence[Sequence[str]], relevant: Sequence[Collection[str]], k: int) -> float:
    """Share of users with at least one relevant item in their top k."""
    if not ranked:
        return 0.0
    return sum(1 for r, rel in zip(ranked, relevant, strict=True) if any(i in rel for i in r[:k])) / len(ranked)


def ndcg_at_k(ranked: Sequence[Sequence[str]], relevant: Sequence[Collection[str]], k: int) -> float:
    """Mean binary-relevance nDCG@k; ideal DCG places min(|rel|, k) hits first."""
    if not ranked:
        return 0.0
    total = 0.0
    for r, rel in zip(ranked, relevant, strict=True):
        dcg = sum(1.0 / math.log2(i + 2) for i, it in enumerate(r[:k]) if it in rel)
        idcg = sum(1.0 / math.log2(i + 2) for i in range(min(len(rel), k)))
        total += dcg / idcg if idcg > 0 else 0.0
    return total / len(ranked)


def coverage(ranked: Sequence[Sequence[str]], n_recommendable: int, k: int) -> float:
    """Distinct items appearing in any top-k list / items that could be recommended."""
    if n_recommendable <= 0:
        return 0.0
    return len({i for r in ranked for i in r[:k]}) / n_recommendable


@dataclass(frozen=True)
class EvalReport:
    k: int
    n_users: int
    n_train: int
    n_test: int
    model_hit_rate: float
    model_ndcg: float
    model_coverage: float
    baseline_hit_rate: float
    baseline_ndcg: float
    baseline_coverage: float
    ranker_trained: bool

    def lines(self) -> list[str]:
        return [
            f"users={self.n_users} train={self.n_train} test={self.n_test} k={self.k} ranker_trained={self.ranker_trained}",
            f"model     hit@k={self.model_hit_rate:.3f} ndcg@k={self.model_ndcg:.3f} coverage={self.model_coverage:.3f}",
            f"popularity hit@k={self.baseline_hit_rate:.3f} ndcg@k={self.baseline_ndcg:.3f} coverage={self.baseline_coverage:.3f}",
        ]


def evaluate(
    events: Sequence[Interaction],
    consent: Collection[tuple[str, str]],
    t: datetime,
    *,
    k: int = 5,
    catalogue: dict[str, Item] | None = None,
    seed: int = 0,
) -> EvalReport:
    """Train on events before ``t``; score on what each user newly used at/after ``t``.

    Relevant items are test-period pages the user had NOT used in training (we
    recommend pages to discover, not pages already open in the sidebar). Users
    are evaluated only if they consented and have training history, because
    otherwise the model is popularity by construction.
    """
    train, test = temporal_split(events, t)
    rec = Recommender(catalogue, seed=seed).fit(train, consent, as_of=t)
    consent_set = set(consent)
    truth: dict[tuple[str, str], set[str]] = defaultdict(set)
    for e in test:
        if (e.tenant_id, e.user_id) in consent_set and e.item_id in rec.idx:
            truth[(e.tenant_id, e.user_id)].add(e.item_id)
    ranked_m: list[list[str]] = []
    ranked_b: list[list[str]] = []
    rel: list[set[str]] = []
    for (tenant, user), items in sorted(truth.items()):
        st = rec._states.get(tenant)
        if st is None or user not in st.v:
            continue
        seen = {rec.items[j].item_id for j in st.seen[user]}
        new = items - seen
        if not new:
            continue
        ranked_m.append([r.item_id for r in rec.recommend(tenant, user, k)])
        ranked_b.append([r.item_id for r in rec._popularity(st, k, exclude=seen)])
        rel.append(new)
    n_rec = int(rec.allowed.sum())
    return EvalReport(
        k=k,
        n_users=len(rel),
        n_train=len(train),
        n_test=len(test),
        model_hit_rate=hit_rate_at_k(ranked_m, rel, k),
        model_ndcg=ndcg_at_k(ranked_m, rel, k),
        model_coverage=coverage(ranked_m, n_rec, k),
        baseline_hit_rate=hit_rate_at_k(ranked_b, rel, k),
        baseline_ndcg=ndcg_at_k(ranked_b, rel, k),
        baseline_coverage=coverage(ranked_b, n_rec, k),
        ranker_trained=rec.ranker.trained,
    )


def synthetic_events(
    *,
    seed: int = 0,
    tenants: Sequence[str] = ("tenant-a", "tenant-b"),
    users_per_tenant: int = 120,
    days: int = 60,
    events_per_user: int = 40,
    n_personas: int = 6,
    persona_size: int = 6,
    consent_rate: float = 0.85,
    catalogue: dict[str, Item] | None = None,
    start: datetime | None = None,
) -> tuple[list[Interaction], set[tuple[str, str]]]:
    """Seeded synthetic usage. Each user has a persona (a cluster of related pages),
    plus a few pages everyone visits. SYNTHETIC: it shows the machinery works, and
    says nothing about how real users behave."""
    cat = catalogue or load_catalogue()
    pool = sorted(k for k, it in cat.items() if it.access == "user")
    rng = np.random.default_rng(seed)
    perm = [pool[i] for i in rng.permutation(len(pool))]
    common = perm[:3]
    personas = [perm[3 + i * persona_size : 3 + (i + 1) * persona_size] for i in range(n_personas)]
    t0 = start or datetime(2026, 1, 1, tzinfo=UTC)
    events: list[Interaction] = []
    consent: set[tuple[str, str]] = set()
    for tenant in tenants:
        for u in range(users_per_tenant):
            uid = f"u{u}"
            if rng.random() < consent_rate:
                consent.add((tenant, uid))
            persona = personas[int(rng.integers(n_personas))]
            for _ in range(events_per_user):
                r = rng.random()
                item = (
                    common[int(rng.integers(len(common)))]
                    if r < _P_COMMON
                    else persona[int(rng.integers(len(persona)))]
                    if r < _P_PERSONA
                    else pool[int(rng.integers(len(pool)))]
                )
                ts = t0 + timedelta(seconds=float(rng.random()) * days * 86400)
                events.append(Interaction(tenant, uid, item, ts, 1.0))
    events.sort(key=lambda e: e.ts)
    return events, consent
