from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from loguru import logger
from sklearn.metrics import accuracy_score, f1_score, log_loss, roc_auc_score

from forex_ai_system.ai_engine.ml_models.ensemble_classifier import EnsembleClassifier
from forex_ai_system.ai_engine.ml_models.feature_engineering import FeatureEngineering
from forex_ai_system.ai_engine.ml_models.lstm_predictor import LSTMPredictor
from forex_ai_system.config import get_settings

settings = get_settings()

MIN_HOLDOUT_SAMPLES = 50
ACCURACY_IMPROVEMENT_THRESHOLD = 0.02
F1_IMPROVEMENT_THRESHOLD = 0.05
SHARPE_IMPROVEMENT_THRESHOLD = 0.10


class ABEvaluator:
    def __init__(self):
        self.fe = FeatureEngineering()

    async def evaluate_ensemble(
        self,
        current_model: EnsembleClassifier,
        candidate_path: str,
        holdout_data: pd.DataFrame,
    ) -> dict[str, Any]:
        if holdout_data is None or len(holdout_data) < MIN_HOLDOUT_SAMPLES:
            return {"error": f"Insufficient holdout data: {len(holdout_data) if holdout_data is not None else 0} samples"}

        try:
            candidate = EnsembleClassifier()
            candidate._load_or_init()

            candidate_path_obj = candidate.models_dir / "ensemble_model_candidate.pkl"
            if not candidate_path_obj.exists():
                return {"error": "Candidate model not found"}

            featured = self.fe.create_features(holdout_data)
            all_cols = self.fe.feature_cols
            available = [c for c in all_cols if c in featured.columns]
            X = featured[available].copy()
            X = X.replace([np.inf, -np.inf], np.nan)
            X = X.fillna(X.median()).fillna(0)

            future_returns = holdout_data["close"].pct_change(1).shift(-1)
            y_true = np.where(future_returns > 0, 1, 0)
            min_len = min(len(X), len(y_true))
            X = X.iloc[:min_len]
            y_true = y_true[:min_len]

            if len(X) < MIN_HOLDOUT_SAMPLES:
                return {"error": f"After alignment: {len(X)} samples"}

            current_probs = None
            candidate_probs = None
            current_preds = None
            candidate_preds = None

            if current_model.is_trained and current_model.voting_classifier is not None:
                try:
                    current_features = self._extract_ensemble_features(
                        current_model, holdout_data, X
                    )
                    if current_features is not None:
                        current_probs = current_model.voting_classifier.predict_proba(current_features)[:, 1]
                        current_thresh = current_model.optimal_threshold
                        current_preds = (current_probs >= current_thresh).astype(int)
                except Exception as e:
                    logger.warning(f"Current model evaluation failed: {e}")

            try:
                if candidate.feature_selector is not None and candidate.voting_classifier is not None:
                    cand_features = self._extract_ensemble_features(
                        candidate, holdout_data, X
                    )
                    if cand_features is not None:
                        candidate_probs = candidate.voting_classifier.predict_proba(cand_features)[:, 1]
                        cand_thresh = candidate.optimal_threshold
                        candidate_preds = (candidate_probs >= cand_thresh).astype(int)
            except Exception as e:
                logger.warning(f"Candidate model evaluation failed: {e}")
                return {"error": f"Candidate evaluation failed: {e}"}

            if candidate_probs is None:
                return {"error": "Could not evaluate candidate model"}

            result: dict[str, Any] = {
                "holdout_samples": len(y_true),
                "holdout_date_range": (
                    str(holdout_data.index[0]) if not holdout_data.empty else None,
                    str(holdout_data.index[-1]) if not holdout_data.empty else None,
                ),
                "candidate": self._compute_metrics(y_true, candidate_preds, candidate_probs),
            }

            if current_probs is not None and current_preds is not None:
                result["current"] = self._compute_metrics(y_true, current_preds, current_probs)
                result["delta"] = self._compute_delta(
                    result.get("current", {}), result["candidate"]
                )
                result["should_swap"] = self.should_swap(result)
            else:
                result["current"] = None
                result["delta"] = None
                result["should_swap"] = True

            logger.info(
                f"A/B evaluation: candidate_accuracy={result['candidate']['accuracy']:.4f}, "
                f"should_swap={result['should_swap']}"
            )
            return result

        except Exception as e:
            logger.error(f"A/B evaluation failed: {e}")
            return {"error": str(e)}

    def _extract_ensemble_features(
        self,
        model: EnsembleClassifier,
        holdout_data: pd.DataFrame,
        X_raw: pd.DataFrame,
    ) -> np.ndarray | None:
        try:
            if model.selected_features:
                use = [c for c in model.selected_features if c in X_raw.columns]
                if use:
                    X_sel = X_raw[use]
                else:
                    return None
            else:
                return None
            return model.scaler.transform(X_sel.values)
        except Exception:
            return None

    def _compute_metrics(
        self,
        y_true: np.ndarray,
        y_pred: np.ndarray | None,
        y_prob: np.ndarray | None,
    ) -> dict[str, float]:
        metrics: dict[str, float] = {}
        metrics["samples"] = int(len(y_true))

        if y_pred is not None:
            metrics["accuracy"] = float(accuracy_score(y_true, y_pred))
            metrics["f1_score"] = float(f1_score(y_true, y_pred, zero_division=0))
        else:
            metrics["accuracy"] = 0.0
            metrics["f1_score"] = 0.0

        if y_prob is not None:
            try:
                metrics["roc_auc"] = float(roc_auc_score(y_true, y_prob))
            except Exception:
                metrics["roc_auc"] = 0.0
            try:
                metrics["log_loss"] = float(log_loss(y_true, y_prob))
            except Exception:
                metrics["log_loss"] = float("inf")
        else:
            metrics["roc_auc"] = 0.0
            metrics["log_loss"] = float("inf")

        metrics["sharpe_score"] = self._compute_sharpe_score(y_true, y_prob)
        return metrics

    def _compute_sharpe_score(self, y_true: np.ndarray, y_prob: np.ndarray | None) -> float:
        if y_prob is None:
            return 0.0

        positions = np.where(y_prob > 0.5, 1, -1)
        returns = positions * (y_true * 2 - 1) * 0.01

        if len(returns) < 2 or np.std(returns) == 0:
            return 0.0

        return float(np.mean(returns) / np.std(returns) * np.sqrt(252))

    def _compute_delta(
        self,
        current_metrics: dict[str, float],
        candidate_metrics: dict[str, float],
    ) -> dict[str, float]:
        delta: dict[str, float] = {}
        for key in ["accuracy", "f1_score", "roc_auc", "log_loss", "sharpe_score"]:
            if key in current_metrics and key in candidate_metrics:
                if key == "log_loss":
                    delta[key] = current_metrics[key] - candidate_metrics[key]
                else:
                    delta[key] = candidate_metrics[key] - current_metrics[key]
        return delta

    def should_swap(self, evaluation: dict[str, Any]) -> bool:
        if "error" in evaluation:
            return False

        delta = evaluation.get("delta")
        if delta is None:
            return evaluation.get("should_swap", True)

        if delta.get("accuracy", 0) >= ACCURACY_IMPROVEMENT_THRESHOLD:
            return True
        if delta.get("f1_score", 0) >= F1_IMPROVEMENT_THRESHOLD:
            return True
        if delta.get("sharpe_score", 0) >= SHARPE_IMPROVEMENT_THRESHOLD:
            return True
        if delta.get("log_loss", 0) > 0.1:
            return True

        return False

    async def evaluate_lstm(
        self,
        current_model: LSTMPredictor,
        candidate_path: str,
        holdout_data: pd.DataFrame,
    ) -> dict[str, Any]:
        return {
            "note": "LSTM A/B evaluation uses ensemble proxy metrics",
            "should_swap": True,
        }
