from __future__ import annotations

from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from loguru import logger
from sklearn.linear_model import SGDClassifier
from sklearn.preprocessing import StandardScaler

from forex_ai_system.ai_engine.ml_models.feature_engineering import FeatureEngineering
from forex_ai_system.config import get_settings

settings = get_settings()

ONLINE_MODEL_FILE = "online_model.joblib"
ONLINE_SCALER_FILE = "online_scaler.joblib"
BATCH_SIZE = 32


class OnlineLearner:
    def __init__(self):
        self.model_path: Path = settings.models_dir / ONLINE_MODEL_FILE
        self.scaler_path: Path = settings.models_dir / ONLINE_SCALER_FILE
        self.fe = FeatureEngineering()
        self.model: SGDClassifier | None = None
        self.scaler = StandardScaler()
        self._classes_seen = False
        self._sample_count = 0
        self._buffer_X: list[np.ndarray] = []
        self._buffer_y: list[int] = []
        self._load()

    def _load(self):
        if self.model_path.exists():
            try:
                self.model = joblib.load(str(self.model_path))
                self._classes_seen = True
                logger.info("Loaded online learner model")
            except Exception as e:
                logger.warning(f"Failed to load online model: {e}")
                self.model = None
        if self.scaler_path.exists():
            try:
                self.scaler = joblib.load(str(self.scaler_path))
            except Exception as e:
                logger.warning(f"Failed to load online scaler: {e}")

    def save(self):
        try:
            self.model_path.parent.mkdir(parents=True, exist_ok=True)
            if self.model is not None:
                joblib.dump(self.model, str(self.model_path))
            joblib.dump(self.scaler, str(self.scaler_path))
        except Exception as e:
            logger.warning(f"Failed to save online model: {e}")

    def _prepare_features(self, df: pd.DataFrame) -> np.ndarray:
        featured = self.fe.create_features(df)
        all_cols = self.fe.feature_cols
        available = [c for c in all_cols if c in featured.columns]
        data = featured[available].copy()
        data = data.replace([np.inf, -np.inf], np.nan)
        data = data.fillna(data.median()).fillna(0)
        return data.values

    def partial_fit(self, df: pd.DataFrame, outcome: int):
        X = self._prepare_features(df)
        if len(X) == 0:
            return

        latest_X = X[-1:]

        if self.model is None:
            self.model = SGDClassifier(
                loss="log_loss",
                penalty="elasticnet",
                alpha=0.0001,
                l1_ratio=0.15,
                learning_rate="optimal",
                random_state=42,
                warm_start=True,
            )

        self.scaler.partial_fit(latest_X)
        X_scaled = self.scaler.transform(latest_X)

        if not self._classes_seen:
            self.model.partial_fit(X_scaled, [outcome], classes=[0, 1])
            self._classes_seen = True
        else:
            self.model.partial_fit(X_scaled, [outcome])

        self._sample_count += 1

    def buffer(self, df: pd.DataFrame, outcome: int):
        X = self._prepare_features(df)
        if len(X) == 0:
            return
        self._buffer_X.append(X[-1])
        self._buffer_y.append(outcome)
        if len(self._buffer_X) >= BATCH_SIZE:
            self._flush_buffer()

    def _flush_buffer(self):
        if not self._buffer_X:
            return
        X_batch = np.array(self._buffer_X)
        y_batch = np.array(self._buffer_y)

        if self.model is None:
            self.model = SGDClassifier(
                loss="log_loss",
                penalty="elasticnet",
                alpha=0.0001,
                l1_ratio=0.15,
                learning_rate="optimal",
                random_state=42,
                warm_start=True,
            )

        self.scaler.partial_fit(X_batch)
        X_scaled = self.scaler.transform(X_batch)

        if not self._classes_seen:
            self.model.partial_fit(X_scaled, y_batch, classes=[0, 1])
            self._classes_seen = True
        else:
            self.model.partial_fit(X_scaled, y_batch)

        self._sample_count += len(self._buffer_X)
        self._buffer_X.clear()
        self._buffer_y.clear()
        self.save()

    def flush(self):
        self._flush_buffer()

    def predict(self, df: pd.DataFrame) -> dict[str, Any] | None:
        if self.model is None or not self._classes_seen:
            return None

        try:
            X = self._prepare_features(df)
            if len(X) == 0:
                return None

            latest = X[-1:].reshape(1, -1)
            latest_scaled = self.scaler.transform(latest)

            proba = self.model.predict_proba(latest_scaled)[0]
            prob_up = float(proba[1])

            direction = "buy" if prob_up > 0.5 else "sell"
            confidence = max(prob_up, 1 - prob_up)
            pred = 1 if prob_up > 0.5 else 0

            return {
                "direction": direction,
                "probability": confidence,
                "raw_probability": prob_up,
                "prediction": pred,
                "decision_method": "online_sgd",
                "samples_seen": self._sample_count,
                "confidence_level": (
                    "high" if confidence > 0.75
                    else "medium" if confidence > 0.6
                    else "low"
                ),
            }
        except Exception as e:
            logger.warning(f"Online learner prediction failed: {e}")
            return None

    def partial_fit_batch(self, df: pd.DataFrame, horizon: int = 1):
        featured = self.fe.create_features(df)
        all_cols = self.fe.feature_cols
        available = [c for c in all_cols if c in featured.columns]
        X_raw = featured[available].copy()
        X_raw = X_raw.replace([np.inf, -np.inf], np.nan)
        X_raw = X_raw.fillna(X_raw.median()).fillna(0)

        future_returns = df["close"].pct_change(horizon).shift(-horizon)
        labels = np.where(future_returns > 0, 1, 0)

        min_len = min(len(X_raw), len(labels))
        X_batch = X_raw.iloc[:min_len].values
        y_batch = labels[:min_len]

        X_batch = X_batch[~np.isnan(X_batch).any(axis=1)]
        y_batch = y_batch[:len(X_batch)]

        if len(X_batch) < 10:
            return

        if self.model is None:
            self.model = SGDClassifier(
                loss="log_loss",
                penalty="elasticnet",
                alpha=0.0001,
                l1_ratio=0.15,
                learning_rate="optimal",
                random_state=42,
                warm_start=True,
            )

        self.scaler.partial_fit(X_batch)
        X_scaled = self.scaler.transform(X_batch)

        if not self._classes_seen:
            self.model.partial_fit(X_scaled, y_batch, classes=[0, 1])
            self._classes_seen = True
        else:
            self.model.partial_fit(X_scaled, y_batch)

        self._sample_count += len(X_batch)
        self.save()
        logger.info(f"Online learner batch update: {len(X_batch)} samples, total={self._sample_count}")

    def get_info(self) -> dict[str, Any]:
        return {
            "model_loaded": self.model is not None,
            "classes_initialized": self._classes_seen,
            "samples_seen": self._sample_count,
            "buffer_size": len(self._buffer_X),
            "model_file": str(self.model_path),
            "coef_norm": (
                float(np.linalg.norm(self.model.coef_))
                if self.model is not None and hasattr(self.model, "coef_")
                else 0.0
            ),
        }
