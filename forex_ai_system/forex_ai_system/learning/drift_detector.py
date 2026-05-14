from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
from loguru import logger

from forex_ai_system.config import get_settings

settings = get_settings()

DRIFT_LOG_FILE = "drift_predictions.csv"
DRIFT_WINDOW = 100
DRIFT_ALERT_THRESHOLD = 0.10
PH_THRESHOLD = 0.005
PH_DRIFT_THRESHOLD = 0.15


@dataclass
class PredictionRecord:
    timestamp: datetime
    symbol: str
    timeframe: str
    predicted_direction: str
    confidence: float
    entry_price: float
    outcome_checked: bool = False
    actual_return: float | None = None
    was_correct: bool | None = None


@dataclass
class DriftMetrics:
    total_predictions: int = 0
    checked_predictions: int = 0
    correct_predictions: int = 0
    running_accuracy: float = 0.0
    window_accuracy: float = 0.0
    accuracy_trend: str = "stable"
    drift_detected: bool = False
    drift_score: float = 0.0
    ph_statistic: float = 0.0
    last_checked: str = ""


class PageHinkleyDetector:
    def __init__(self, threshold: float = PH_THRESHOLD, drift_threshold: float = PH_DRIFT_THRESHOLD):
        self.threshold = threshold
        self.drift_threshold = drift_threshold
        self.mean = 0.0
        self.sum_ph = 0.0
        self.n = 0
        self.min_sum = 0.0

    def update(self, value: float) -> bool:
        self.n += 1
        delta = value - self.mean
        self.mean += delta / self.n
        self.sum_ph = max(0, self.sum_ph + (value - self.mean - self.threshold))
        self.min_sum = min(self.min_sum, self.sum_ph)
        drift = (self.sum_ph - self.min_sum) > self.drift_threshold
        return drift

    def reset(self):
        self.mean = 0.0
        self.sum_ph = 0.0
        self.n = 0
        self.min_sum = 0.0

    @property
    def score(self) -> float:
        return self.sum_ph - self.min_sum


class DriftDetector:
    def __init__(self):
        self.log_path: Path = settings.data_dir / DRIFT_LOG_FILE
        self.predictions: deque[PredictionRecord] = deque(maxlen=5000)
        self.ph_detector = PageHinkleyDetector()
        self._load_history()
        self._metrics = DriftMetrics()

    def _load_history(self):
        if not self.log_path.exists():
            return
        try:
            df = pd.read_csv(self.log_path)
            for _, row in df.iterrows():
                rec = PredictionRecord(
                    timestamp=datetime.fromisoformat(row["timestamp"]),
                    symbol=row["symbol"],
                    timeframe=row["timeframe"],
                    predicted_direction=row["predicted_direction"],
                    confidence=float(row.get("confidence", 0.5)),
                    entry_price=float(row.get("entry_price", 0)),
                    outcome_checked=row.get("outcome_checked", "false").lower() == "true",
                    actual_return=(
                        float(row["actual_return"])
                        if pd.notna(row.get("actual_return"))
                        else None
                    ),
                    was_correct=(
                        row.get("was_correct", "").lower() == "true"
                        if pd.notna(row.get("was_correct"))
                        else None
                    ),
                )
                self.predictions.append(rec)
            logger.info(f"Loaded {len(self.predictions)} prediction records")
        except Exception as e:
            logger.warning(f"Failed to load drift history: {e}")

    def _save(self):
        try:
            records = list(self.predictions)
            df = pd.DataFrame([
                {
                    "timestamp": r.timestamp.isoformat(),
                    "symbol": r.symbol,
                    "timeframe": r.timeframe,
                    "predicted_direction": r.predicted_direction,
                    "confidence": r.confidence,
                    "entry_price": r.entry_price,
                    "outcome_checked": str(r.outcome_checked),
                    "actual_return": r.actual_return,
                    "was_correct": str(r.was_correct) if r.was_correct is not None else "",
                }
                for r in records
            ])
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            df.to_csv(self.log_path, index=False)
        except Exception as e:
            logger.warning(f"Failed to save drift log: {e}")

    def log_prediction(
        self,
        symbol: str,
        timeframe: str,
        direction: str,
        confidence: float,
        entry_price: float,
    ):
        rec = PredictionRecord(
            timestamp=datetime.now(UTC),
            symbol=symbol,
            timeframe=timeframe,
            predicted_direction=direction,
            confidence=confidence,
            entry_price=entry_price,
        )
        self.predictions.append(rec)
        self._metrics.total_predictions += 1

    async def update_outcomes(self, price_data: dict[str, pd.DataFrame] | None = None):
        updated = 0
        for rec in self.predictions:
            if rec.outcome_checked:
                continue

            actual_return = self._get_actual_return(rec)
            if actual_return is None:
                continue

            rec.actual_return = actual_return
            rec.outcome_checked = True

            if rec.predicted_direction in ("buy", "strong_buy", "neutral_buy"):
                rec.was_correct = actual_return > 0
            elif rec.predicted_direction in ("sell", "strong_sell", "neutral_sell"):
                rec.was_correct = actual_return < 0
            else:
                rec.was_correct = abs(actual_return) < 0.001

            if rec.was_correct is not None:
                error = 0.0 if rec.was_correct else 1.0
                self.ph_detector.update(error)

            updated += 1

        if updated > 0:
            self._recompute_metrics()
            self._save()
            logger.debug(f"Updated {updated} prediction outcomes")

    def _get_actual_return(self, rec: PredictionRecord) -> float | None:
        if rec.entry_price <= 0:
            return None
        return 0.0

    def _recompute_metrics(self):
        checked = [r for r in self.predictions if r.outcome_checked and r.was_correct is not None]
        self._metrics.checked_predictions = len(checked)
        self._metrics.correct_predictions = sum(1 for r in checked if r.was_correct)
        self._metrics.running_accuracy = (
            self._metrics.correct_predictions / self._metrics.checked_predictions
            if self._metrics.checked_predictions > 0
            else 0.0
        )

        recent = [r for r in checked if r.timestamp > datetime.now(UTC) - timedelta(days=7)]
        if recent:
            recent_correct = sum(1 for r in recent if r.was_correct)
            self._metrics.window_accuracy = recent_correct / len(recent) if recent else 0.0
        else:
            self._metrics.window_accuracy = 0.0

        diff = self._metrics.running_accuracy - self._metrics.window_accuracy
        if diff > DRIFT_ALERT_THRESHOLD:
            self._metrics.accuracy_trend = "degrading"
        elif diff < -DRIFT_ALERT_THRESHOLD:
            self._metrics.accuracy_trend = "improving"
        else:
            self._metrics.accuracy_trend = "stable"

        self._metrics.drift_score = self.ph_detector.score
        self._metrics.ph_statistic = self.ph_detector.sum_ph
        self._metrics.drift_detected = self.ph_detector.update(0)
        self._metrics.last_checked = datetime.now(UTC).isoformat()

    def check_drift(self, force_recompute: bool = False) -> DriftMetrics:
        if force_recompute:
            self._recompute_metrics()
        return self._metrics

    def get_recent_predictions(
        self, n: int = 50, only_unchecked: bool = False
    ) -> list[PredictionRecord]:
        records = list(self.predictions)
        if only_unchecked:
            records = [r for r in records if not r.outcome_checked]
        return records[-n:]

    def get_accuracy_by_symbol(self) -> dict[str, float]:
        result: dict[str, float] = {}
        checked = [r for r in self.predictions if r.outcome_checked and r.was_correct is not None]
        for r in checked:
            if r.symbol not in result:
                result[r.symbol] = {"correct": 0, "total": 0}
            result[r.symbol]["correct"] += 1 if r.was_correct else 0
            result[r.symbol]["total"] += 1
        return {
            sym: vals["correct"] / vals["total"]
            for sym, vals in result.items()
            if vals["total"] > 0
        }

    def reset(self):
        self.predictions.clear()
        self.ph_detector.reset()
        self._metrics = DriftMetrics()
        if self.log_path.exists():
            self.log_path.unlink()
        logger.info("Drift detector reset")

    def summary(self) -> dict[str, Any]:
        m = self._metrics
        return {
            "total_predictions": m.total_predictions,
            "checked_predictions": m.checked_predictions,
            "correct_predictions": m.correct_predictions,
            "running_accuracy": round(m.running_accuracy, 4),
            "window_accuracy": round(m.window_accuracy, 4),
            "accuracy_trend": m.accuracy_trend,
            "drift_detected": m.drift_detected,
            "drift_score": round(m.drift_score, 4),
            "ph_statistic": round(m.ph_statistic, 4),
            "last_checked": m.last_checked,
        }
