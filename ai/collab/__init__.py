# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Real-time human + AI collaboration on a shared text (crosswalk 3.14.16).

``CollabSession`` is a server-authoritative shared document using operational
transformation (insert/delete on characters): a client sends an op against the
revision it last saw, the server transforms it over every op committed since,
applies it, and broadcasts it with a new revision. All clients converge.

AI participants are second-class by design: their ops are held as PROPOSALS and
reach the document only when a HUMAN participant accepts them (the proposal is
transformed to the current revision at acceptance). Every op is recorded in an
append-only log with author and revision. Sessions are per tenant; a participant
from another tenant is refused. In-process only; no socket is wired.
"""

from __future__ import annotations

import itertools
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Op:
    kind: str  # "ins" | "del"
    pos: int
    text: str = ""  # for ins
    length: int = 0  # for del

    def __post_init__(self) -> None:
        if self.kind not in {"ins", "del"} or self.pos < 0:
            raise ValueError("bad op")
        if self.kind == "ins" and not self.text:
            raise ValueError("insert needs text")
        if self.kind == "del" and self.length <= 0:
            raise ValueError("delete needs a positive length")


def apply(doc: str, op: Op) -> str:
    if op.pos > len(doc) or (op.kind == "del" and op.pos + op.length > len(doc)):
        raise ValueError("op out of range")
    if op.kind == "ins":
        return doc[: op.pos] + op.text + doc[op.pos :]
    return doc[: op.pos] + doc[op.pos + op.length :]


def transform(a: Op, b: Op, *, a_wins_ties: bool) -> Op | None:
    """Rewrite ``a`` so it applies after ``b`` (both made against the same doc).

    Returns None when ``a`` is a delete entirely swallowed by ``b``.
    """
    if b.kind == "ins":
        if a.kind == "ins":
            if a.pos < b.pos or (a.pos == b.pos and a_wins_ties):
                return a
            return replace(a, pos=a.pos + len(b.text))
        # a is delete
        if b.pos <= a.pos:
            return replace(a, pos=a.pos + len(b.text))
        if b.pos >= a.pos + a.length:
            return a
        return replace(a, length=a.length + len(b.text))  # insert landed inside: delete around it is kept simple
    # b is delete [b.pos, b_end)
    b_end = b.pos + b.length
    if a.kind == "ins":
        if a.pos <= b.pos:
            return a
        if a.pos >= b_end:
            return replace(a, pos=a.pos - b.length)
        return replace(a, pos=b.pos)
    a_end = a.pos + a.length
    if a_end <= b.pos:
        return a
    if a.pos >= b_end:
        return replace(a, pos=a.pos - b.length)
    overlap = min(a_end, b_end) - max(a.pos, b.pos)
    remaining = a.length - overlap
    if remaining <= 0:
        return None
    return Op("del", min(a.pos, b.pos), length=remaining)


@dataclass(frozen=True)
class Participant:
    pid: str
    tenant: str
    is_ai: bool = False


@dataclass(frozen=True)
class Committed:
    revision: int
    author: str
    op: Op


@dataclass(frozen=True)
class Proposal:
    proposal_id: int
    author: str
    base_revision: int
    op: Op


class CollabSession:
    def __init__(self, session_id: str, tenant: str, initial: str = "") -> None:
        self.session_id = session_id
        self.tenant = tenant
        self._doc = initial
        self._log: list[Committed] = []
        self._participants: dict[str, Participant] = {}
        self._subscribers: dict[str, Callable[[Committed], None]] = {}
        self._proposals: dict[int, Proposal] = {}
        self._ids = itertools.count(1)
        self._lock = threading.Lock()

    @property
    def text(self) -> str:
        return self._doc

    @property
    def revision(self) -> int:
        return len(self._log)

    def log(self) -> tuple[Committed, ...]:
        return tuple(self._log)

    def join(self, p: Participant, on_commit: Callable[[Committed], None] | None = None) -> tuple[str, int]:
        if p.tenant != self.tenant:
            raise PermissionError("participant belongs to another tenant")
        with self._lock:
            self._participants[p.pid] = p
            if on_commit:
                self._subscribers[p.pid] = on_commit
            return self._doc, self.revision

    def presence(self) -> list[str]:
        return sorted(self._participants)

    def _member(self, pid: str) -> Participant:
        p = self._participants.get(pid)
        if p is None:
            raise PermissionError(f"{pid} has not joined")
        return p

    def _rebase(self, op: Op, base: int, author: str) -> Op | None:
        if not 0 <= base <= self.revision:
            raise ValueError("unknown base revision")
        cur: Op | None = op
        for c in self._log[base:]:
            if cur is None:
                return None
            cur = transform(cur, c.op, a_wins_ties=author < c.author)
        return cur

    def _commit(self, author: str, op: Op | None) -> Committed | None:
        if op is None:
            return None
        self._doc = apply(self._doc, op)
        c = Committed(self.revision + 1, author, op)
        self._log.append(c)
        for cb in list(self._subscribers.values()):
            cb(c)
        return c

    def submit(self, pid: str, op: Op, base_revision: int) -> Committed | Proposal | None:
        with self._lock:
            p = self._member(pid)
            if p.is_ai:
                prop = Proposal(next(self._ids), pid, base_revision, op)
                self._rebase(op, base_revision, pid)  # validates the base now
                self._proposals[prop.proposal_id] = prop
                return prop
            return self._commit(pid, self._rebase(op, base_revision, pid))

    def proposals(self) -> list[Proposal]:
        return sorted(self._proposals.values(), key=lambda x: x.proposal_id)

    def accept(self, proposal_id: int, *, by: str) -> Committed | None:
        with self._lock:
            if self._member(by).is_ai:
                raise PermissionError("only a human participant can accept an AI proposal")
            prop = self._proposals.pop(proposal_id)
            return self._commit(prop.author, self._rebase(prop.op, prop.base_revision, prop.author))

    def reject(self, proposal_id: int, *, by: str) -> None:
        with self._lock:
            if self._member(by).is_ai:
                raise PermissionError("only a human participant can reject an AI proposal")
            self._proposals.pop(proposal_id)
