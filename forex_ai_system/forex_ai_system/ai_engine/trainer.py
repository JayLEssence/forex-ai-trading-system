from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from loguru import logger

from forex_ai_system.ai_engine.ml_models.ensemble_classifier import EnsembleClassifier
from forex_ai_system.ai_engine.ml_models.feature_engineering import FeatureEngineering
from forex_ai_system.ai_engine.ml_models.lstm_predictor import LSTMPredictor
from forex_ai_system.config import get_settings
from forex_ai_system.market_data import DataProviderFactory

settings = get_settings()

TRAINING_SYMBOLS = [
    "EURUSD", "GBPUSD", "USDJPY", "USDCHF", "USDCAD",
    "AUDUSD", "NZDUSD", "XAUUSD", "BTCUSD",
]

TRAINING_TIMEFRAMES = ["1h", "4h", "1d"]

TRAINING_BARS = 2000


class TrainingMetrics:
    def __init__(self):
        self.start_time: datetime | None = None
        self.end_time: datetime | None = None
        self.symbols_trained: list[str] = []
        self.lstm_metrics: dict[str, Any] = {}
        self.ensemble_metrics: dict[str, Any] = {}
        self.feature_importance: dict[str, float] = {}
        self.errors: list[str] = []

    @property
    def duration_seconds(self) -> float:
        if self.start_time and self.end_time:
            return (self.end_time - self.start_time).total_seconds()
        return 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "start_time": self.start_time.isoformat() if self.start_time else None,
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "duration_seconds": self.duration_seconds,
            "symbols_trained": self.symbols_trained,
            "lstm": self.lstm_metrics,
            "ensemble": self.ensemble_metrics,
            "top_features": dict(list(self.feature_importance.items())[:20]),
            "errors": self.errors,
        }


class ModelTrainer:
    def __init__(self, symbols: list[str] | None = None, timeframes: list[str] | None = None):
        self.symbols = symbols or TRAINING_SYMBOLS
        self.timeframes = timeframes or TRAINING_TIMEFRAMES
        self.data_provider = DataProviderFactory.create_provider()
        self.feature_engineering = FeatureEngineering()
        self.metrics = TrainingMetrics()

    async def train_all(
        self,
        lstm_epochs: int = 30,
        ensemble_horizon: int = 1,
        force_retrain: bool = False,
    ) -> TrainingMetrics:
        self.metrics.start_time = datetime.now(UTC)
        tfs = ", ".join(self.timeframes)
        logger.info(f"Starting model training: {len(self.symbols)} symbols, timeframes=[{tfs}]")

        lstm_data = pd.DataFrame()
        ensemble_data = pd.DataFrame()

        for symbol in self.symbols:
            for tf in self.timeframes:
                try:
                    df = await self.data_provider.get_rates(symbol, tf, bars=TRAINING_BARS)
                    if df is not None and len(df) > 200:
                        if tf == "1h":
                            lstm_data = pd.concat([lstm_data, df])
                        ensemble_data = pd.concat([ensemble_data, df])
                        self.metrics.symbols_trained.append(f"{symbol}_{tf}")
                        logger.info(f"Fetched {len(df)} bars for {symbol} {tf}")
                except Exception as e:
                    msg = f"Failed to fetch {symbol} {tf}: {e}"
                    logger.warning(msg)
                    self.metrics.errors.append(msg)

        feature_df = ensemble_data.copy()

        if not lstm_data.empty:
            self.metrics.lstm_metrics = await self._train_lstm(
                lstm_data, epochs=lstm_epochs, force=force_retrain
            )
        else:
            logger.warning("No data collected for LSTM training — using simulated data")
            sim_lstm = await self.data_provider.get_rates("EURUSD", "1h", bars=5000)
            if sim_lstm is not None:
                self.metrics.lstm_metrics = await self._train_lstm(
                    sim_lstm, epochs=lstm_epochs // 2, force=force_retrain
                )
                feature_df = sim_lstm.copy()

        if not ensemble_data.empty:
            self.metrics.ensemble_metrics = await self._train_ensemble(
                ensemble_data, horizon=ensemble_horizon, force=force_retrain
            )
        else:
            logger.warning("No data collected for Ensemble training — using simulated data")
            sim_ens = await self.data_provider.get_rates("EURUSD", "1h", bars=5000)
            if sim_ens is not None:
                self.metrics.ensemble_metrics = await self._train_ensemble(
                    sim_ens, horizon=ensemble_horizon, force=force_retrain
                )
                if feature_df.empty:
                    feature_df = sim_ens.copy()

        if not feature_df.empty:
            try:
                self.metrics.feature_importance = self._compute_feature_importance(feature_df)
            except Exception as e:
                logger.warning(f"Feature importance computation skipped: {e}")

        self.metrics.end_time = datetime.now(UTC)
        self._log_summary()
        return self.metrics

    async def _train_lstm(
        self, df: pd.DataFrame, epochs: int = 30, force: bool = False
    ) -> dict[str, Any]:
        model_path: Path = settings.models_dir / "lstm_model.h5"
        if model_path.exists() and not force:
            logger.info("LSTM model already exists (use force_retrain=True to retrain)")
            return {"status": "skipped", "reason": "existing model found"}

        lstm = LSTMPredictor()
        logger.info(f"Training LSTM on {len(df)} bars, {epochs} max epochs")
        result = lstm.train(df, epochs=epochs)
        lstm.save()

        if "error" in result:
            logger.error(f"LSTM training failed: {result['error']}")
        else:
            logger.info(f"LSTM trained: loss={result.get('final_loss', 'N/A'):.6f}, "
                        f"val_loss={result.get('final_val_loss', 'N/A'):.6f}, "
                        f"epochs={result.get('epochs_trained', 'N/A')}")
        return result

    async def _train_ensemble(
        self, df: pd.DataFrame, horizon: int = 1, force: bool = False
    ) -> dict[str, Any]:
        model_path: Path = settings.models_dir / "ensemble_model.pkl"
        if model_path.exists() and not force:
            logger.info("Ensemble model already exists (use force_retrain=True to retrain)")
            return {"status": "skipped", "reason": "existing model found"}

        ensemble = EnsembleClassifier()
        logger.info(f"Training Ensemble on {len(df)} bars, horizon={horizon}")
        result = ensemble.train(df, horizon=horizon)

        if "error" in result:
            logger.error(f"Ensemble training failed: {result['error']}")
        else:
            logger.info(f"Ensemble trained: accuracy={result.get('accuracy', 'N/A'):.4f}, "
                        f"F1={result.get('f1_score', 'N/A'):.4f}, "
                        f"ROC-AUC={result.get('roc_auc', 'N/A'):.4f}, "
                        f"samples={result.get('train_samples', 'N/A')}")
        return result

    def _compute_feature_importance(self, df: pd.DataFrame) -> dict[str, float]:
        if df.empty or len(df) < 100:
            return {}

        try:
            fe = FeatureEngineering()
            featured = fe.create_features(df)
            labels = fe.get_target(featured, horizon=1, method="binary")

            feature_cols = fe.feature_cols
            clean = featured[feature_cols].replace(
                [float("inf"), float("-inf")], float("nan")
            ).dropna()
            min_len = min(len(clean), len(labels))
            clean = clean.iloc[:min_len]
            y = labels[:min_len]

            if len(clean) < 50 or clean.shape[1] == 0:
                return {}

            from sklearn.ensemble import RandomForestClassifier
            rf = RandomForestClassifier(n_estimators=100, max_depth=8, n_jobs=-1, random_state=42)
            rf.fit(clean.values, y)

            importance = dict(zip(clean.columns, rf.feature_importances_))
            return dict(sorted(importance.items(), key=lambda x: x[1], reverse=True))
        except Exception as e:
            logger.warning(f"Feature importance computation error: {e}")
            return {}

    def _log_summary(self):
        logger.info("=" * 60)
        logger.info("TRAINING SUMMARY")
        logger.info("=" * 60)
        logger.info(f"Duration: {self.metrics.duration_seconds:.1f}s")
        logger.info(f"Symbols: {len(self.metrics.symbols_trained)}")

        lstm = self.metrics.lstm_metrics
        if "final_val_loss" in lstm:
            logger.info(
                f"LSTM: val_loss={lstm['final_val_loss']:.6f}, "
                f"epochs={lstm.get('epochs_trained', '?')}"
            )

        ens = self.metrics.ensemble_metrics
        if "accuracy" in ens:
            logger.info(
                f"Ensemble: accuracy={ens['accuracy']:.4f}, "
                f"F1={ens['f1_score']:.4f}, "
                f"AUC={ens.get('roc_auc', '?'):.4f}, "
                f"threshold={ens.get('optimal_threshold', '?'):.2f}, "
                f"neutral_zone={ens.get('neutral_zone_pct', '?'):.0f}%"
            )

        if self.metrics.feature_importance:
            top5 = dict(list(self.metrics.feature_importance.items())[:5])
            logger.info(f"Top features: {top5}")

        if self.metrics.errors:
            logger.warning(f"Errors: {len(self.metrics.errors)}")
            for e in self.metrics.errors[:5]:
                logger.warning(f"  {e}")
        logger.info("=" * 60)


async def async_train(symbols: list[str] | None = None, force: bool = False) -> TrainingMetrics:
    trainer = ModelTrainer(symbols=symbols)
    return await trainer.train_all(force_retrain=force)


def train(symbols: list[str] | None = None, force: bool = False) -> TrainingMetrics:
    return asyncio.run(async_train(symbols=symbols, force=force))
