# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Durable knowledge registry on the tables `e7k1r2g3s4t5` creates.

Same public behaviour as :class:`ai.knowledge.registry.KnowledgeRegistry`. Rows
are rebuilt into the same `Source`/`Asset` dataclasses, so validation, the
transition table and `can_retrieve`/`can_train` are reused rather than copied.

* Content-hash dedup is the database's UNIQUE constraint; the Python lookup is
  only the clean-error fast path.
* A transition or flag change and its audit row commit in one transaction.
"""

from __future__ import annotations

from dataclasses import fields
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.exc import IntegrityError

from ai.knowledge.lifecycle import AssetState, Transition
from ai.knowledge.registry import Asset, DuplicateAsset
from ai.knowledge.sources import FlagChange, LicenceReview, Source, SourceType, TrustStatus, apply_flag_changes

_SOURCE_FIELDS = tuple(f.name for f in fields(Source))


def _aware(value: datetime | None) -> datetime | None:
    """SQLite drops tzinfo; every stored value was written as UTC-aware."""
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=UTC)


class SqlKnowledgeRegistry:
    def __init__(self, session_factory: Any) -> None:
        self._session_factory = session_factory

    # ── sources ──────────────────────────────────────────────────────────
    def add_source(self, source: Source) -> Source:
        from database.models import KnowledgeSourceRow

        values: dict[str, Any] = {}
        for name in _SOURCE_FIELDS:
            v = getattr(source, name)
            values[name] = v.value if isinstance(v, SourceType | TrustStatus | LicenceReview) else v
        with self._session_factory() as session:
            if session.get(KnowledgeSourceRow, source.id) is not None:
                raise ValueError(f"source {source.id} already registered")
            session.add(KnowledgeSourceRow(**values, created_at=datetime.now(UTC)))
            try:
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                raise ValueError(f"source {source.id} already registered") from exc
        return source

    @staticmethod
    def _source_from_row(row: Any) -> Source:
        return Source(**{name: getattr(row, name) for name in _SOURCE_FIELDS})

    def get_source(self, source_id: str) -> Source:
        from database.models import KnowledgeSourceRow

        with self._session_factory() as session:
            row = session.get(KnowledgeSourceRow, source_id)
            if row is None:
                raise KeyError(source_id)
            return self._source_from_row(row)

    def update_source_flags(self, source_id: str, actor: str, reason: str, **flags: object) -> list[FlagChange]:
        """Change flags and write one audit row per changed field, atomically."""
        from database.models import KnowledgeSourceFlagChangeRow, KnowledgeSourceRow

        with self._session_factory() as session:
            row = session.get(KnowledgeSourceRow, source_id)
            if row is None:
                raise KeyError(source_id)
            source = self._source_from_row(row)
            entries = apply_flag_changes(source, actor=actor, reason=reason, **flags)  # type: ignore[arg-type]
            for e in entries:
                v = getattr(source, e.field)
                setattr(row, e.field, v.value if isinstance(v, TrustStatus | LicenceReview) else v)
                session.add(
                    KnowledgeSourceFlagChangeRow(
                        source_id=source_id,
                        field=e.field,
                        old_value=e.old,
                        new_value=e.new,
                        actor=e.actor,
                        reason=e.reason,
                        at=e.at,
                    )
                )
            session.commit()
        return entries

    def flag_history(self, source_id: str) -> list[FlagChange]:
        from database.models import KnowledgeSourceFlagChangeRow as R

        with self._session_factory() as session:
            rows = session.query(R).filter(R.source_id == source_id).order_by(R.id).all()
            return [
                FlagChange(
                    r.source_id, r.field, r.old_value, r.new_value, r.actor, r.reason, _aware(r.at) or datetime.now(UTC)
                )
                for r in rows
            ]

    # ── assets ───────────────────────────────────────────────────────────
    def add_asset(self, asset: Asset) -> Asset:
        from database.models import KnowledgeAssetRow, KnowledgeSourceRow

        with self._session_factory() as session:
            if session.get(KnowledgeSourceRow, asset.source.id) is None:
                raise ValueError(f"unknown source {asset.source.id}")
            if session.get(KnowledgeAssetRow, asset.id) is not None:
                raise ValueError(f"asset {asset.id} already registered")
            existing = self.find_by_hash(asset.sha256)
            if existing is not None:
                raise DuplicateAsset(f"content hash already registered as {existing.id}")
            session.add(
                KnowledgeAssetRow(
                    id=asset.id,
                    source_id=asset.source.id,
                    sha256=asset.sha256,
                    state=asset.state.value,
                    event_time=asset.event_time,
                    published_time=asset.published_time,
                    ingested_time=asset.ingested_time,
                    available_time=asset.available_time,
                    revision_time=asset.revision_time,
                )
            )
            try:
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                raise DuplicateAsset(f"content hash {asset.sha256} already registered") from exc
        return asset

    def _asset_from_row(self, session: Any, row: Any) -> Asset:
        from database.models import KnowledgeAssetTransitionRow as T
        from database.models import KnowledgeSourceRow

        source = self._source_from_row(session.get(KnowledgeSourceRow, row.source_id))
        asset = Asset(
            id=row.id,
            source=source,
            sha256=row.sha256,
            event_time=_aware(row.event_time),
            published_time=_aware(row.published_time),
            ingested_time=_aware(row.ingested_time) or datetime.now(UTC),
            available_time=_aware(row.available_time),
            revision_time=_aware(row.revision_time),
            state=AssetState(row.state),
        )
        trs = session.query(T).filter(T.asset_id == row.id).order_by(T.id).all()
        asset.audit = [
            Transition(
                AssetState(t.from_state), AssetState(t.to_state), t.reason, t.actor, _aware(t.at) or datetime.now(UTC)
            )
            for t in trs
        ]
        return asset

    def get_asset(self, asset_id: str) -> Asset:
        from database.models import KnowledgeAssetRow

        with self._session_factory() as session:
            row = session.get(KnowledgeAssetRow, asset_id)
            if row is None:
                raise KeyError(asset_id)
            return self._asset_from_row(session, row)

    def find_by_hash(self, sha256: str) -> Asset | None:
        from database.models import KnowledgeAssetRow

        with self._session_factory() as session:
            row = session.query(KnowledgeAssetRow).filter(KnowledgeAssetRow.sha256 == sha256).one_or_none()
            return self._asset_from_row(session, row) if row is not None else None

    def transition(
        self, asset_id: str, to: AssetState, *, reason: str, actor: str, at: datetime | None = None
    ) -> Transition:
        """Advance an asset; legality is `Asset.transition`'s, state and audit row commit together."""
        from database.models import KnowledgeAssetRow, KnowledgeAssetTransitionRow

        with self._session_factory() as session:
            row = session.get(KnowledgeAssetRow, asset_id)
            if row is None:
                raise KeyError(asset_id)
            asset = self._asset_from_row(session, row)
            entry = asset.transition(to, reason=reason, actor=actor, at=at)
            # Compare-and-set on the state we read, so a concurrent writer
            # cannot apply a transition from a state that no longer holds.
            updated = (
                session.query(KnowledgeAssetRow)
                .filter(KnowledgeAssetRow.id == asset_id, KnowledgeAssetRow.state == entry.from_state.value)
                .update({"state": entry.to_state.value}, synchronize_session=False)
            )
            if updated != 1:
                session.rollback()
                raise ValueError(f"asset {asset_id} changed state concurrently")
            session.add(
                KnowledgeAssetTransitionRow(
                    asset_id=asset_id,
                    from_state=entry.from_state.value,
                    to_state=entry.to_state.value,
                    reason=entry.reason,
                    actor=entry.actor,
                    at=entry.at,
                )
            )
            session.commit()
        return entry


__all__ = ["SqlKnowledgeRegistry"]
