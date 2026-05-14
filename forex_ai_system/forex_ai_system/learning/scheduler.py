from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

import joblib
import pandas as pd
from loguru import logger

from forex_ai_system.ai_engine.ml_models.ensemble_classifier import EnsembleClassifier
from forex_ai_system.config import get_settings
from forex_ai_system.learning.ab_evaluator import ABEvaluator
from forex_ai_system.learning.data_collector import (
    TRAINING_SYMBOLS,
    DataCollector,
)
from forex_ai_system.learning.drift_detector import DriftDetector
from forex_ai_system.learning.model_registry import ModelRegistry
from forex_ai_system.learning.online_learner import OnlineLearner

settings = get_settings()

RETRAIN_INTERVAL_HOURS = 24
WEEKLY_RETRAIN_DAY = 6
HOLDOUT_DAYS = 14
DAILY_CYCLE_INTERVAL = 3600


class LearningScheduler:
    def __init__(self):
        self.collector = DataCollector()
        self.drift = DriftDetector()
        self.online = OnlineLearner()
        self.registry = ModelRegistry()
        self.evaluator = ABEvaluator()
        self._task: asyncio.Task | None = None
        self._running = False
        self._last_full_retrain: datetime | None = None
        self._cycle_count = 0

    async def start(self):
        if self._running:
            logger.warning("Learning scheduler already running")
            return
        self._running = True
        self._task = asyncio.create_task(self._run_loop())
        logger.info("Learning scheduler started")

    async def stop(self):
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        self.online.flush()
        logger.info("Learning scheduler stopped")

    async def _run_loop(self):
        logger.info("Learning scheduler loop started")
        while self._running:
            try:
                await self._daily_cycle()
                self._cycle_count += 1
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Learning cycle failed: {e}")

            for _ in range(DAILY_CYCLE_INTERVAL):
                if not self._running:
                    break
                await asyncio.sleep(1)

        logger.info("Learning scheduler loop ended")

    async def _daily_cycle(self):
        logger.info(f"Starting learning cycle #{self._cycle_count + 1}")

        stats = await self.collector.collect_daily()
        total_new = sum(stats.values())
        logger.info(f"Data collection: {total_new} new rows")

        drift_metrics = self.drift.check_drift(force_recompute=False)
        drift_detected = drift_metrics.drift_detected
        window_acc = drift_metrics.window_accuracy

        should_retrain = await self._should_retrain(drift_detected or window_acc < 0.5)
        if should_retrain:
            await self._retrain_ensemble()

        online_updated = await self._update_online_learner()

        registry_summary = self.registry.get_summary()
        data_summary = self.collector.get_data_summary()

        logger.info(
            f"Learning cycle complete: "
            f"drift={drift_detected}, "
            f"retrain={'yes' if should_retrain else 'no'}, "
            f"online_updated={online_updated}, "
            f"total_bars={data_summary.get('total_bars', 0)}, "
            f"current_ensemble={registry_summary.get('ensemble', {}).get('current_version', 'none')}"
        )

    async def _should_retrain(self, drift_detected: bool) -> bool:
        if drift_detected:
            logger.info("Drift detected — triggering retrain")
            return True

        if self._last_full_retrain is None:
            return True

        hours_since = (datetime.now(UTC) - self._last_full_retrain).total_seconds() / 3600
        if hours_since >= RETRAIN_INTERVAL_HOURS:
            now = datetime.now(UTC)
            if now.weekday() == WEEKLY_RETRAIN_DAY and now.hour < 2:
                logger.info("Weekly scheduled retrain")
                return True

        return False

    async def _retrain_ensemble(self):
        logger.info("Starting ensemble retrain with A/B evaluation")

        try:
            all_data = self.collector.get_all_training_data(max_bars=3000)
            if not all_data:
                logger.warning("No training data available for retrain")
                return

            combined = []
            for key, df in all_data.items():
                if not df.empty:
                    combined.append(df)
            if not combined:
                logger.warning("No valid data frames for retrain")
                return

            full_df = combined[0]
            for df in combined[1:]:
                common_cols = [c for c in full_df.columns if c in df.columns]
                if common_cols:
                    full_df = full_df[common_cols]
                    df = df[common_cols]
                    full_df = pd.concat([full_df, df])

            full_df = full_df.sort_index()
            if len(full_df) < 200:
                logger.warning(f"Insufficient data for retrain: {len(full_df)} rows")
                return

            holdout_cutoff = full_df.index[-1] - pd.Timedelta(days=HOLDOUT_DAYS)
            train_df = full_df[full_df.index < holdout_cutoff]
            holdout_df = full_df[full_df.index >= holdout_cutoff]

            if len(train_df) < 200:
                logger.warning(f"Insufficient training data: {len(train_df)} rows")
                return

            logger.info(
                f"Training candidate on {len(train_df)} bars, "
                f"holdout: {len(holdout_df)} bars"
            )

            candidate = EnsembleClassifier()
            loop = asyncio.get_running_loop()
            candidate_metrics = await loop.run_in_executor(
                None, candidate.train, train_df, 1
            )

            if "error" in candidate_metrics:
                logger.error(f"Candidate training failed: {candidate_metrics['error']}")
                return

            candidate_path = settings.models_dir / "ensemble_model_candidate.pkl"
            candidate.voting_classifier is not None and joblib.dump(
                candidate.voting_classifier, str(candidate_path)
            )

            current = EnsembleClassifier()
            current._load_or_init()

            evaluation = await self.evaluator.evaluate_ensemble(
                current, str(candidate_path), holdout_df
            )

            if "error" in evaluation:
                logger.warning(f"A/B evaluation error: {evaluation['error']}")
                should_swap = True
            else:
                should_swap = evaluation.get("should_swap", False)

            if should_swap:
                candidate.save()
                new_version = f"v{len(self.registry.get_all_versions('ensemble')) + 1}"
                self.registry.register(
                    model_type="ensemble",
                    version=new_version,
                    metrics={
                        **candidate_metrics,
                        "evaluation": evaluation.get("candidate", {}),
                    },
                    path=str(settings.models_dir / "ensemble_model.pkl"),
                    metadata={
                        "training_samples": len(train_df),
                        "holdout_samples": len(holdout_df),
                        "symbols": TRAINING_SYMBOLS,
                    },
                )
                self._last_full_retrain = datetime.now(UTC)
                logger.info(f"New ensemble model deployed: {new_version}")

                if candidate_path.exists():
                    candidate_path.unlink()
            else:
                candidate_path.unlink()
                logger.info(
                    f"Candidate rejected: accuracy delta="
                    f"{evaluation.get('delta', {}).get('accuracy', 0):.4f}"
                )

        except Exception as e:
            logger.error(f"Ensemble retrain failed: {e}")
            import traceback
            logger.error(traceback.format_exc())

    async def _update_online_learner(self):
        try:
            all_data = self.collector.get_all_training_data(max_bars=500)
            if not all_data:
                return False

            for key, df in all_data.items():
                if df is not None and len(df) > 50:
                    self.online.partial_fit_batch(df, horizon=1)

            info = self.online.get_info()
            logger.debug(f"Online learner updated: {info['samples_seen']} total samples")
            return True
        except Exception as e:
            logger.warning(f"Online learner update failed: {e}")
            return False

    async def trigger_immediate_retrain(self):
        logger.info("Manual trigger: immediate ensemble retrain")
        await self._retrain_ensemble()

    async def get_status(self) -> dict[str, Any]:
        drift_metrics = self.drift.check_drift()
        registry_summary = self.registry.get_summary()
        online_info = self.online.get_info()
        data_summary = self.collector.get_data_summary()

        return {
            "running": self._running,
            "cycle_count": self._cycle_count,
            "last_full_retrain": (
                self._last_full_retrain.isoformat() if self._last_full_retrain else None
            ),
            "drift": {
                "detected": drift_metrics.drift_detected,
                "running_accuracy": drift_metrics.running_accuracy,
                "window_accuracy": drift_metrics.window_accuracy,
                "trend": drift_metrics.accuracy_trend,
                "total_predictions": drift_metrics.total_predictions,
                "checked": drift_metrics.checked_predictions,
            },
            "registry": registry_summary,
            "online_learner": online_info,
            "data_warehouse": {
                "total_bars": data_summary.get("total_bars", 0),
                "collections": len(data_summary.get("collections", {})),
            },
        }
