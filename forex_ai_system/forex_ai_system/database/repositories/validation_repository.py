from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from loguru import logger
from sqlalchemy import and_, desc, func, select

from forex_ai_system.database.models.validation import (
    SignalOutcome,
    ValidationMetricsSnapshot,
    ValidationResult,
    ValidationSignal,
)
from forex_ai_system.database.session import get_async_session


class ValidationRepository:
    async def save_signal(self, signal_data: dict[str, Any]) -> int | None:
        async for session in get_async_session():
            try:
                signal = ValidationSignal(**signal_data)
                session.add(signal)
                await session.commit()
                await session.refresh(signal)
                logger.debug(f"Saved validation signal {signal.id} for {signal_data.get('symbol')}")
                return signal.id
            except Exception as e:
                await session.rollback()
                logger.error(f"Failed to save validation signal: {e}")
                return None

    async def get_signal_by_uuid(self, signal_uuid: str) -> dict[str, Any] | None:
        async for session in get_async_session():
            result = await session.execute(
                select(ValidationSignal).where(ValidationSignal.signal_uuid == signal_uuid)
            )
            signal = result.scalar_one_or_none()
            if signal is None:
                return None
            return self._signal_to_dict(signal)

    async def get_pending_signals(self, min_age_minutes: int = 5) -> list[dict[str, Any]]:
        async for session in get_async_session():
            cutoff = datetime.now(UTC) - timedelta(minutes=min_age_minutes)
            result = await session.execute(
                select(ValidationSignal)
                .where(ValidationSignal.generated_at <= cutoff)
                .order_by(desc(ValidationSignal.generated_at))
                .limit(500)
            )
            return [self._signal_to_dict(s) for s in result.scalars().all()]

    async def get_signals_needing_evaluation(
        self, interval_minutes: int
    ) -> list[dict[str, Any]]:
        async for session in get_async_session():
            now = datetime.now(UTC)
            earliest = now - timedelta(hours=4)
            subq = (
                select(ValidationResult.signal_id)
                .where(
                    and_(
                        ValidationResult.interval == _interval_name(interval_minutes),
                        ValidationResult.is_latest.is_(True),
                    )
                )
            )
            result = await session.execute(
                select(ValidationSignal)
                .where(
                    and_(
                        ValidationSignal.generated_at >= earliest,
                        ValidationSignal.generated_at <= now - timedelta(minutes=interval_minutes),
                        ValidationSignal.id.notin_(subq),
                    )
                )
                .order_by(ValidationSignal.generated_at)
                .limit(200)
            )
            return [self._signal_to_dict(s) for s in result.scalars().all()]

    async def save_result(self, result_data: dict[str, Any]) -> int | None:
        async for session in get_async_session():
            try:
                result = ValidationResult(**result_data)
                session.add(result)
                await session.commit()
                await session.refresh(result)
                return result.id
            except Exception as e:
                await session.rollback()
                logger.error(f"Failed to save validation result: {e}")
                return None

    async def get_results_for_signal(self, signal_id: int) -> list[dict[str, Any]]:
        async for session in get_async_session():
            result = await session.execute(
                select(ValidationResult)
                .where(ValidationResult.signal_id == signal_id)
                .order_by(ValidationResult.interval)
            )
            return [self._result_to_dict(r) for r in result.scalars().all()]

    async def get_signals(
        self,
        symbol: str | None = None,
        direction: str | None = None,
        outcome: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        async for session in get_async_session():
            query = select(ValidationSignal).order_by(desc(ValidationSignal.generated_at))
            count_query = select(func.count(ValidationSignal.id))

            if symbol:
                query = query.where(ValidationSignal.symbol == symbol)
                count_query = count_query.where(ValidationSignal.symbol == symbol)
            if direction:
                query = query.where(ValidationSignal.direction == direction)
                count_query = count_query.where(ValidationSignal.direction == direction)

            total = (await session.execute(count_query)).scalar() or 0
            query = query.offset(offset).limit(limit)
            result = await session.execute(query)
            signals = [self._signal_to_dict(s) for s in result.scalars().all()]

            signals_with_outcomes = []
            for sig in signals:
                outcomes = await self.get_results_for_signal(sig["id"])
                sig["outcomes"] = outcomes
                sig["overall_outcome"] = self._compute_overall_outcome(outcomes)
                signals_with_outcomes.append(sig)

            if outcome:
                signals_with_outcomes = [s for s in signals_with_outcomes if s.get("overall_outcome") == outcome]

            return signals_with_outcomes, total

    async def get_metrics_snapshot(
        self, symbol: str | None = None, hours: int = 24
    ) -> dict[str, Any] | None:
        async for session in get_async_session():
            cutoff = datetime.now(UTC) - timedelta(hours=hours)
            query = (
                select(ValidationMetricsSnapshot)
                .where(ValidationMetricsSnapshot.snapshot_at >= cutoff)
                .order_by(desc(ValidationMetricsSnapshot.snapshot_at))
            )
            if symbol:
                query = query.where(ValidationMetricsSnapshot.symbol == symbol)
            result = await session.execute(query.limit(1))
            snap = result.scalar_one_or_none()
            if snap is None:
                return None
            return self._snapshot_to_dict(snap)

    async def save_metrics_snapshot(self, data: dict[str, Any]) -> int | None:
        async for session in get_async_session():
            try:
                snap = ValidationMetricsSnapshot(**data)
                session.add(snap)
                await session.commit()
                await session.refresh(snap)
                return snap.id
            except Exception as e:
                await session.rollback()
                logger.error(f"Failed to save metrics snapshot: {e}")
                return None

    async def get_all_symbols(self) -> list[str]:
        async for session in get_async_session():
            result = await session.execute(
                select(ValidationSignal.symbol).distinct().order_by(ValidationSignal.symbol)
            )
            return [r[0] for r in result.all()]

    async def get_edge_score_analysis(self) -> dict[str, Any]:
        async for session in get_async_session():
            result = await session.execute(
                select(ValidationSignal, ValidationResult)
                .join(ValidationResult, ValidationSignal.id == ValidationResult.signal_id)
                .where(
                    and_(
                        ValidationResult.outcome != SignalOutcome.PENDING.value,
                        ValidationResult.interval == "1h",
                    )
                )
                .limit(5000)
            )
            rows = result.all()
            buckets: dict[str, dict[str, int]] = {}
            for signal, res in rows:
                edge = signal.edge_strength_score
                bucket = _edge_bucket(edge)
                if bucket not in buckets:
                    buckets[bucket] = {"total": 0, "correct": 0, "incorrect": 0, "neutral": 0}
                buckets[bucket]["total"] += 1
                if res.outcome == SignalOutcome.CORRECT.value:
                    buckets[bucket]["correct"] += 1
                elif res.outcome == SignalOutcome.INCORRECT.value:
                    buckets[bucket]["incorrect"] += 1
                else:
                    buckets[bucket]["neutral"] += 1

            analysis = {}
            for bucket, counts in sorted(buckets.items()):
                win_rate = counts["correct"] / counts["total"] if counts["total"] > 0 else 0
                analysis[bucket] = {
                    **counts,
                    "win_rate": round(win_rate, 4),
                }
            return analysis

    def _signal_to_dict(self, signal: ValidationSignal) -> dict[str, Any]:
        return {c.name: getattr(signal, c.name) for c in signal.__table__.columns}

    def _result_to_dict(self, result: ValidationResult) -> dict[str, Any]:
        return {c.name: getattr(result, c.name) for c in result.__table__.columns}

    def _snapshot_to_dict(self, snap: ValidationMetricsSnapshot) -> dict[str, Any]:
        data = {c.name: getattr(snap, c.name) for c in snap.__table__.columns}
        for key in ("session_data", "symbol_data"):
            if data.get(key) and isinstance(data[key], str):
                try:
                    data[key] = json.loads(data[key])
                except (json.JSONDecodeError, TypeError):
                    pass
        return data

    def _compute_overall_outcome(self, outcomes: list[dict[str, Any]]) -> str:
        if not outcomes:
            return SignalOutcome.PENDING.value
        correct = sum(1 for o in outcomes if o["outcome"] == SignalOutcome.CORRECT.value)
        incorrect = sum(1 for o in outcomes if o["outcome"] == SignalOutcome.INCORRECT.value)
        if correct > incorrect:
            return SignalOutcome.CORRECT.value
        if incorrect > correct:
            return SignalOutcome.INCORRECT.value
        return SignalOutcome.NEUTRAL.value


def _interval_name(minutes: int) -> str:
    return {15: "15m", 30: "30m", 60: "1h", 240: "4h"}.get(minutes, f"{minutes}m")


def _edge_bucket(edge: int) -> str:
    if edge >= 80:
        return "80-100"
    if edge >= 60:
        return "60-79"
    if edge >= 40:
        return "40-59"
    if edge >= 20:
        return "20-39"
    return "0-19"
