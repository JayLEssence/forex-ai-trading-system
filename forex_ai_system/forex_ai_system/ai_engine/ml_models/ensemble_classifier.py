# ruff: noqa: N806  X, y, X_train etc are standard ML naming
from __future__ import annotations

from typing import Any

import joblib
import numpy as np
import pandas as pd
from loguru import logger
from sklearn.ensemble import (
    AdaBoostClassifier,
    GradientBoostingClassifier,
    RandomForestClassifier,
    VotingClassifier,
)
from sklearn.feature_selection import SelectKBest, f_classif
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler

from forex_ai_system.ai_engine.ml_models.feature_engineering import FeatureEngineering
from forex_ai_system.config import get_settings

settings = get_settings()

NEUTRAL_MARGIN = 0.05
MAX_FEATURES = 60


def find_optimal_threshold(y_true: np.ndarray, y_prob: np.ndarray) -> tuple[float, float]:
    best_thresh = 0.5
    best_f1 = 0.0
    for thresh in np.arange(0.3, 0.7, 0.01):
        pred = (y_prob >= thresh).astype(int)
        f1 = f1_score(y_true, pred, zero_division=0)
        if f1 > best_f1:
            best_f1 = f1
            best_thresh = thresh
    return best_thresh, best_f1


class EnsembleClassifier:
    def __init__(self, symbol: str = "default"):
        self.models: dict[str, Any] = {}
        self.voting_classifier: Any = None
        self.scaler = StandardScaler()
        self.feature_selector: Any = None
        self.selected_features: list[str] = []
        self.is_trained = False
        self.models_dir = settings.models_dir
        self.symbol = symbol
        self.optimal_threshold = 0.5
        self.fe = FeatureEngineering()
        self._load_or_init()

    def _model_suffix(self) -> str:
        return f"_{self.symbol}" if self.symbol != "default" else ""

    def _load_or_init(self):
        suffix = self._model_suffix()
        model_path = self.models_dir / f"ensemble_model{suffix}.pkl"
        scaler_path = self.models_dir / f"ensemble_scaler{suffix}.pkl"
        meta_path = self.models_dir / f"ensemble_meta{suffix}.pkl"
        selector_path = self.models_dir / f"ensemble_selector{suffix}.pkl"

        if model_path.exists():
            try:
                self.voting_classifier = joblib.load(str(model_path))
                if scaler_path.exists():
                    self.scaler = joblib.load(str(scaler_path))
                if meta_path.exists():
                    meta = joblib.load(str(meta_path))
                    self.optimal_threshold = meta.get("threshold", 0.5)
                    self.selected_features = meta.get("features", [])
                if selector_path.exists():
                    self.feature_selector = joblib.load(str(selector_path))
                self.is_trained = True
                logger.info(f"Loaded ensemble model{suffix}")
            except Exception as e:
                logger.warning(f"Failed to load ensemble model{suffix}: {e}")

    def _clean_features(self, data: pd.DataFrame) -> pd.DataFrame:
        X = data.replace([np.inf, -np.inf], np.nan)
        X = X.fillna(X.median())
        X = X.fillna(0)
        return X

    def _prepare_features(self, df: pd.DataFrame) -> np.ndarray:
        featured = self.fe.create_features(df)
        all_cols = self.fe.feature_cols

        available = [c for c in all_cols if c in featured.columns]
        X = featured[available]

        if self.selected_features:
            use = [c for c in self.selected_features if c in X.columns]
            if use:
                X = X[use]

        X = self._clean_features(X)
        return X.values

    def _prepare_labels(self, df: pd.DataFrame, horizon: int = 1) -> np.ndarray:
        future_returns = df["close"].pct_change(horizon).shift(-horizon)
        labels = np.where(future_returns > 0, 1, 0)
        return labels[:-horizon]

    def train(self, df: pd.DataFrame, horizon: int = 1) -> dict[str, float]:
        try:
            featured = self.fe.create_features(df)
            all_cols = self.fe.feature_cols
            available = [c for c in all_cols if c in featured.columns]
            X_raw = featured[available]
            X_raw = self._clean_features(X_raw)
            labels = self._prepare_labels(df, horizon)

            min_len = min(len(X_raw), len(labels))
            X_raw = X_raw.iloc[:min_len]
            labels = labels[:min_len]

            if len(X_raw) < 200:
                return {"error": f"Insufficient data: {len(X_raw)} samples"}

            self.feature_selector = SelectKBest(
                score_func=f_classif, k=min(MAX_FEATURES, X_raw.shape[1])
            )
            self.feature_selector.fit(X_raw, labels)
            selected_mask = self.feature_selector.get_support()
            self.selected_features = X_raw.columns[selected_mask].tolist()
            X_sel = X_raw[self.selected_features]

            X_scaled = self.scaler.fit_transform(X_sel.values)
            X_train, X_val, y_train, y_val = train_test_split(
                X_scaled, labels, test_size=0.2, random_state=42, shuffle=False
            )

            rf = RandomForestClassifier(
                n_estimators=300,
                max_depth=12,
                min_samples_leaf=5,
                min_samples_split=20,
                n_jobs=-1,
                random_state=42,
            )
            gb = GradientBoostingClassifier(
                n_estimators=300,
                max_depth=6,
                learning_rate=0.03,
                subsample=0.8,
                min_samples_leaf=10,
                random_state=42,
            )
            ab = AdaBoostClassifier(
                n_estimators=150,
                learning_rate=0.1,
                random_state=42,
            )

            voting = VotingClassifier(
                estimators=[("rf", rf), ("gb", gb), ("ab", ab)],
                voting="soft",
            )
            voting.fit(X_train, y_train)
            self.voting_classifier = voting

            val_prob = voting.predict_proba(X_val)[:, 1]
            self.optimal_threshold, best_f1 = find_optimal_threshold(y_val, val_prob)

            y_pred = (val_prob >= self.optimal_threshold).astype(int)

            metrics = {
                "accuracy": float(accuracy_score(y_val, y_pred)),
                "precision": float(precision_score(y_val, y_pred, zero_division=0)),
                "recall": float(recall_score(y_val, y_pred, zero_division=0)),
                "f1_score": float(f1_score(y_val, y_pred, zero_division=0)),
                "roc_auc": float(roc_auc_score(y_val, val_prob)),
                "optimal_threshold": float(self.optimal_threshold),
                "best_val_f1": float(best_f1),
                "selected_features": len(self.selected_features),
                "train_samples": len(X_train),
                "val_samples": len(X_val),
            }

            neutral_preds = ((val_prob > self.optimal_threshold - NEUTRAL_MARGIN) &
                             (val_prob < self.optimal_threshold + NEUTRAL_MARGIN)).sum()
            metrics["neutral_zone_pct"] = float(neutral_preds / len(val_prob) * 100)

            self.is_trained = True
            self.save()
            logger.info(f"Ensemble training{self.suffix}: {metrics}")
            return metrics

        except Exception as e:
            logger.error(f"Ensemble training failed: {e}")
            return {"error": str(e)}

    @property
    def suffix(self) -> str:
        return self._model_suffix()

    def _sma_alternative(self, df: pd.DataFrame) -> dict[str, Any]:
        """Alternative strategy: SMA trend + RSI mean reversion hybrid."""
        if len(df) < 20:
            return {"direction": "buy", "probability": 0.51, "prediction": 1}

        sma20 = df["close"].rolling(20).mean().iloc[-1]
        sma50 = df["close"].rolling(50).mean().iloc[-1] if len(df) >= 50 else sma20
        current = df["close"].iloc[-1]

        delta = df["close"].diff()
        gain = delta.where(delta > 0, 0.0)
        loss = (-delta.where(delta < 0, 0.0))
        avg_gain = gain.rolling(14).mean().iloc[-1]
        avg_loss = loss.rolling(14).mean().iloc[-1]
        rsi = 100 - (100 / (1 + avg_gain / avg_loss)) if avg_loss != 0 else 50

        bb_mid = df["close"].rolling(20).mean().iloc[-1]
        bb_std = df["close"].rolling(20).std().iloc[-1]
        bb_pos = (current - (bb_mid - 2 * bb_std)) / (4 * bb_std) if bb_std > 0 else 0.5

        sma_trend = 0
        if current > sma20 > sma50:
            sma_trend = 1
        elif current < sma20 < sma50:
            sma_trend = -1

        rsi_signal = 0
        if rsi < 30:
            rsi_signal = 1
        elif rsi > 70:
            rsi_signal = -1

        bb_signal = 0
        if bb_pos < 0.05:
            bb_signal = 1
        elif bb_pos > 0.95:
            bb_signal = -1

        combined = sma_trend * 0.5 + rsi_signal * 0.25 + bb_signal * 0.25

        if combined > 0.1:
            direction = "buy"
            prob = 0.5 + abs(combined) * 0.15
        elif combined < -0.1:
            direction = "sell"
            prob = 0.5 + abs(combined) * 0.15
        else:
            direction = "buy" if df["close"].iloc[-1] > df["close"].iloc[-2] else "sell"
            prob = 0.52

        prob = min(prob, 0.7)
        return {
            "direction": direction,
            "probability": prob,
            "prediction": 1 if direction == "buy" else 0,
            "confidence_level": (
                "high" if prob > 0.75
                else "medium" if prob > 0.6
                else "low"
            ),
        }

    def predict(self, df: pd.DataFrame) -> dict[str, Any] | None:
        if not self.is_trained or self.voting_classifier is None:
            return self._fallback_predict(df)

        try:
            features = self._prepare_features(df)
            if len(features) == 0:
                return self._fallback_predict(df)

            latest = features[-1:].reshape(1, -1)
            latest_scaled = self.scaler.transform(latest)

            proba = self.voting_classifier.predict_proba(latest_scaled)[0]

            prob_up = float(proba[1])
            thresh = self.optimal_threshold
            in_uncertain_zone = abs(prob_up - thresh) < NEUTRAL_MARGIN

            if in_uncertain_zone:
                alt = self._sma_alternative(df)
                direction = alt["direction"]
                confidence = alt["probability"]
                pred = alt["prediction"]
                method = "ml_uncertain_sma"
            elif prob_up >= thresh:
                direction = "buy"
                confidence = prob_up
                pred = 1
                method = "ml_primary"
            else:
                direction = "sell"
                confidence = 1 - prob_up
                pred = 0
                method = "ml_primary"

            return {
                "direction": direction,
                "probability": confidence,
                "raw_probability": prob_up,
                "prediction": pred,
                "threshold": thresh,
                "decision_method": method,
                "confidence_level": (
                    "high" if confidence > 0.75
                    else "medium" if confidence > 0.6
                    else "low"
                ),
            }

        except Exception as e:
            logger.error(f"Ensemble prediction failed: {e}")
            return self._fallback_predict(df)

    def _fallback_predict(self, df: pd.DataFrame) -> dict[str, Any]:
        """Final fallback when ML model is unavailable."""
        alt = self._sma_alternative(df)
        prob = alt["probability"]
        return {
            "direction": alt["direction"],
            "probability": prob,
            "prediction": alt["prediction"],
            "decision_method": "fallback_sma",
            "confidence_level": (
                "high" if prob > 0.75
                else "medium" if prob > 0.6
                else "low"
            ),
        }

    def save(self):
        suffix = self._model_suffix()
        if self.voting_classifier is not None:
            model_file = self.models_dir / f"ensemble_model{suffix}.pkl"
            joblib.dump(self.voting_classifier, str(model_file))
        if self.scaler is not None:
            scaler_file = self.models_dir / f"ensemble_scaler{suffix}.pkl"
            joblib.dump(self.scaler, str(scaler_file))
        meta = {
            "threshold": self.optimal_threshold,
            "features": self.selected_features,
            "symbol": self.symbol,
        }
        meta_file = self.models_dir / f"ensemble_meta{suffix}.pkl"
        joblib.dump(meta, str(meta_file))
        if self.feature_selector is not None:
            selector_file = self.models_dir / f"ensemble_selector{suffix}.pkl"
            joblib.dump(self.feature_selector, str(selector_file))
        logger.info(f"Ensemble model{suffix} saved")
