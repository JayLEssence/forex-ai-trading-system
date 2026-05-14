# ruff: noqa: N806  X, y, X_train etc are standard ML naming
from __future__ import annotations

from typing import Any

import joblib
import numpy as np
import pandas as pd
from loguru import logger

try:
    from tensorflow.keras.callbacks import EarlyStopping, ReduceLROnPlateau
    from tensorflow.keras.layers import LSTM, BatchNormalization, Dense, Dropout, Input
    from tensorflow.keras.models import Sequential, load_model
    from tensorflow.keras.optimizers import Adam
    TENSORFLOW_AVAILABLE = True
except ImportError:
    TENSORFLOW_AVAILABLE = False

from forex_ai_system.ai_engine.ml_models.feature_engineering import FeatureEngineering
from forex_ai_system.config import get_settings

settings = get_settings()


LSTM_MAX_FEATURES = 40


class LSTMPredictor:
    def __init__(self, symbol: str = "default"):
        self.model = None
        self.scaler = None
        self.feature_selector = None
        self.selected_features: list[str] = []
        self.sequence_length = 30
        self.n_features = None
        self.symbol = symbol
        self.fe = FeatureEngineering()
        if symbol != "default":
            self.model_path = settings.models_dir / f"lstm_model_{symbol}.h5"
            self.scaler_path = settings.models_dir / f"lstm_scaler_{symbol}.pkl"
            self.selector_path = settings.models_dir / f"lstm_selector_{symbol}.pkl"
        else:
            self.model_path = settings.models_dir / "lstm_model.h5"
            self.scaler_path = settings.models_dir / "lstm_scaler.pkl"
            self.selector_path = settings.models_dir / "lstm_selector.pkl"

        if TENSORFLOW_AVAILABLE:
            self._load_or_init_model()

    def _load_or_init_model(self):
        if self.model_path.exists():
            try:
                self.model = load_model(str(self.model_path))
                self.n_features = self.model.input_shape[-1]
                logger.info(
                    f"Loaded LSTM model: {self.model_path.name} "
                    f"(n_features={self.n_features})"
                )
                if self.scaler_path.exists():
                    self.scaler = joblib.load(str(self.scaler_path))
                if self.selector_path.exists():
                    sel = joblib.load(str(self.selector_path))
                    if hasattr(sel, "get_support"):
                        self.feature_selector = sel
            except Exception as e:
                logger.warning(f"Failed to load LSTM: {e}")
                self.model = None

    def _build_model(self, n_features: int) -> Sequential | None:
        if not TENSORFLOW_AVAILABLE:
            return None
        self.n_features = n_features

        model = Sequential([
            Input(shape=(self.sequence_length, n_features)),
            LSTM(64, return_sequences=True),
            BatchNormalization(),
            Dropout(0.2),
            LSTM(32, return_sequences=True),
            BatchNormalization(),
            Dropout(0.2),
            LSTM(16, return_sequences=False),
            BatchNormalization(),
            Dropout(0.15),
            Dense(16, activation="relu"),
            Dropout(0.1),
            Dense(1, activation="linear"),
        ])

        model.compile(
            optimizer=Adam(learning_rate=0.001),
            loss="huber",
            metrics=["mae", "mse"],
        )
        return model

    def _ensure_model(self, n_features: int):
        if self.model is None or self.n_features != n_features:
            logger.info(f"Building LSTM model for n_features={n_features}")
            self.model = self._build_model(n_features)

    def _prepare_features(self, df: pd.DataFrame) -> np.ndarray:
        featured = self.fe.create_features(df)
        all_cols = self.fe.feature_cols
        available = [c for c in all_cols if c in featured.columns]
        data = featured[available].copy()

        data = data.replace([np.inf, -np.inf], np.nan)
        data = data.fillna(data.median())

        if self.feature_selector is not None:
            try:
                mask = self.feature_selector.get_support()
                if len(mask) == len(data.columns):
                    selected = data.columns[mask].tolist()
                else:
                    selected = data.columns.tolist()
                data = data[selected]
            except Exception:
                pass

        if self.scaler is None:
            from sklearn.preprocessing import StandardScaler
            self.scaler = StandardScaler()

        features = self.scaler.fit_transform(data.values)
        return features

    def _calculate_rsi(self, prices: pd.Series, period: int = 14) -> pd.Series:
        delta = prices.diff()
        gain = delta.where(delta > 0, 0.0)
        loss = (-delta.where(delta < 0, 0.0))
        avg_gain = gain.rolling(period).mean()
        avg_loss = loss.rolling(period).mean()
        rs = avg_gain / avg_loss.replace(0, np.nan)
        rsi = 100 - (100 / (1 + rs))
        return rsi

    def predict(
        self, df: pd.DataFrame, horizon: int = 5
    ) -> dict[str, Any] | None:
        if not TENSORFLOW_AVAILABLE:
            return self._fallback_predict(df, horizon)

        try:
            features = self._prepare_features(df)
            nf = features.shape[1]

            if self.model is None or self.model.input_shape[-1] != nf:
                self._ensure_model(nf)

            if self.model is None or len(features) < self.sequence_length:
                return self._fallback_predict(df, horizon)

            X = []
            for i in range(self.sequence_length, len(features)):
                X.append(features[i - self.sequence_length:i])
            X = np.array(X)

            if len(X) == 0:
                return self._fallback_predict(df, horizon)

            predictions = []
            current_batch = X[-1:].copy()

            for _ in range(horizon):
                pred = self.model.predict(current_batch, verbose=0)
                predictions.append(pred[0, 0])
                new_row = np.zeros((1, 1, nf))
                new_row[0, 0, 0] = pred[0, 0]
                current_batch = np.concatenate([
                    current_batch[:, 1:, :], new_row
                ], axis=1)

            current_price = df["close"].iloc[-1]
            mean_pred_return = np.mean(predictions)
            predicted_price = current_price * (1 + mean_pred_return)
            price_change = (predicted_price - current_price) / current_price

            volatility = df["close"].pct_change().tail(20).std() or 0.001
            confidence = min(0.85, abs(price_change) * 5 + 0.2 + volatility)

            return {
                "predicted_price": float(predicted_price),
                "price_change_pct": float(price_change * 100),
                "confidence": float(confidence),
                "direction": "up" if price_change > 0 else "down",
                "horizon": horizon,
            }

        except Exception as e:
            logger.error(f"LSTM prediction error: {e}")
            return self._fallback_predict(df, horizon)

    def _fallback_predict(self, df: pd.DataFrame, horizon: int = 5) -> dict[str, Any] | None:
        if len(df) < 20:
            return None

        recent_returns = df["close"].pct_change().tail(20).dropna()
        mean_return = recent_returns.mean()

        current_price = df["close"].iloc[-1]
        predicted_change = mean_return * horizon

        predicted_price = current_price * (1 + predicted_change)
        confidence = min(0.5, abs(mean_return) * 5 + 0.2)

        return {
            "predicted_price": float(predicted_price),
            "price_change_pct": float(predicted_change * 100),
            "confidence": float(confidence),
            "direction": "up" if predicted_change > 0 else "down",
            "horizon": horizon,
            "method": "fallback",
        }

    def save(self):
        if self.model is not None and TENSORFLOW_AVAILABLE:
            self.model.save(str(self.model_path))
        if self.scaler is not None:
            joblib.dump(self.scaler, str(self.scaler_path))
        if self.feature_selector is not None:
            joblib.dump(self.feature_selector, str(self.selector_path))
        logger.info(f"LSTM model saved: {self.model_path.name}")

    def train(self, df: pd.DataFrame, epochs: int = 50) -> dict[str, float]:
        if not TENSORFLOW_AVAILABLE:
            return {"error": "TensorFlow not available"}

        featured = self.fe.create_features(df)
        all_cols = self.fe.feature_cols
        available = [c for c in all_cols if c in featured.columns]
        data = featured[available].copy()

        data = data.replace([np.inf, -np.inf], np.nan)
        data = data.fillna(data.median())

        from sklearn.feature_selection import SelectKBest, f_classif
        n_features = min(LSTM_MAX_FEATURES, data.shape[1], len(data) - 1)
        self.feature_selector = SelectKBest(
            score_func=f_classif, k=n_features
        )
        dummy_labels = np.where(df["close"].pct_change().shift(-1).values[:len(data)] > 0, 1, 0)
        self.feature_selector.fit(data.values, dummy_labels[:len(data)])
        mask = self.feature_selector.get_support()
        selected_cols = data.columns[mask].tolist()
        self.selected_features = selected_cols
        data = data[selected_cols]

        if self.scaler is None:
            from sklearn.preprocessing import StandardScaler
            self.scaler = StandardScaler()

        features = self.scaler.fit_transform(data.values)
        nf = features.shape[1]
        self.model = self._build_model(nf)

        if self.model is None:
            return {"error": "Failed to build model"}

        if len(features) < self.sequence_length + 10:
            need = self.sequence_length + 10
            return {"error": f"Insufficient data: {len(features)} rows, need {need}"}

        X, y = [], []
        for i in range(self.sequence_length, len(features)):
            X.append(features[i - self.sequence_length:i])
            y.append(features[i, 0])

        X = np.array(X)
        y = np.array(y)

        split = int(len(X) * 0.85)
        X_train, X_val = X[:split], X[split:]
        y_train, y_val = y[:split], y[split:]

        callbacks = [
            EarlyStopping(monitor="val_loss", patience=15, restore_best_weights=True),
            ReduceLROnPlateau(monitor="val_loss", factor=0.5, patience=7, min_lr=0.00001),
        ]

        history = self.model.fit(
            X_train, y_train,
            validation_data=(X_val, y_val),
            epochs=epochs,
            batch_size=32,
            callbacks=callbacks,
            verbose=0,
        )

        self.save()

        return {
            "final_loss": float(history.history["loss"][-1]),
            "final_val_loss": float(history.history["val_loss"][-1]),
            "epochs_trained": len(history.history["loss"]),
        }
