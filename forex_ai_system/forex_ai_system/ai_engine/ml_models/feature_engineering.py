from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


class FeatureEngineering:
    def __init__(self):
        self.feature_cols = []

    def create_features(self, df: pd.DataFrame) -> pd.DataFrame:
        data = df.copy()

        data = self._add_price_features(data)
        data = self._add_technical_features(data)
        data = self._add_statistical_features(data)
        data = self._add_lagged_features(data)
        data = self._add_rolling_features(data)

        self.feature_cols = [
            col for col in data.columns
            if col not in ["open", "high", "low", "close", "volume", "timestamp"]
        ]

        return data

    def _add_price_features(self, data: pd.DataFrame) -> pd.DataFrame:
        close = data["close"]
        open_ = data["open"]
        high = data["high"]
        low = data["low"]
        candle_range = high - low
        oc_max = data[["open", "close"]].max(axis=1)
        oc_min = data[["open", "close"]].min(axis=1)
        body_size = abs(close - open_)

        new_cols = {
            "returns": close.pct_change(),
            "log_returns": np.log(close / close.shift(1)),
            "high_low": candle_range,
            "high_low_pct": candle_range / close,
            "close_open": close - open_,
            "close_open_pct": (close - open_) / open_,
            "body_size": body_size,
            "upper_wick": high - oc_max,
            "lower_wick": oc_min - low,
            "candle_range": candle_range,
            "body_to_range": body_size / candle_range.replace(0, np.nan),
            "position_in_range": (close - low) / candle_range.replace(0, np.nan),
        }
        return pd.concat([data, pd.DataFrame(new_cols, index=data.index)], axis=1)

    def _add_technical_features(self, data: pd.DataFrame) -> pd.DataFrame:
        close = data["close"]
        high = data["high"]
        low = data["low"]
        periods = [5, 10, 20, 50, 100, 200]
        new_cols: dict[str, pd.Series] = {}

        for period in periods:
            sma = close.rolling(period).mean()
            ema = close.ewm(span=period).mean()
            new_cols[f"sma_{period}"] = sma
            new_cols[f"ema_{period}"] = ema
            new_cols[f"close_to_sma_{period}"] = (close - sma) / sma

        ema_12 = close.ewm(span=12).mean()
        ema_26 = close.ewm(span=26).mean()
        macd = ema_12 - ema_26
        macd_signal = macd.ewm(span=9).mean()
        macd_hist = macd - macd_signal
        new_cols["ema_12"] = ema_12
        new_cols["ema_26"] = ema_26
        new_cols["macd"] = macd
        new_cols["macd_signal"] = macd_signal
        new_cols["macd_hist"] = macd_hist
        new_cols["macd_hist_pct"] = macd_hist / macd_signal.abs().replace(0, np.nan)

        delta = close.diff()
        gain = delta.where(delta > 0, 0.0)
        loss = (-delta.where(delta < 0, 0.0))
        avg_gain = gain.rolling(14).mean()
        avg_loss = loss.rolling(14).mean()
        rs = avg_gain / avg_loss.replace(0, np.nan)
        rsi = 100 - (100 / (1 + rs))
        new_cols["rsi"] = rsi
        new_cols["rsi_ma"] = rsi.ewm(span=5).mean()

        bb_mid = close.rolling(20).mean()
        bb_std = close.rolling(20).std()
        bb_upper = bb_mid + 2 * bb_std
        bb_lower = bb_mid - 2 * bb_std
        bb_width = (bb_upper - bb_lower) / bb_mid
        bb_denom = bb_upper - bb_lower + 1e-10
        new_cols["bb_mid"] = bb_mid
        new_cols["bb_std"] = bb_std
        new_cols["bb_upper"] = bb_upper
        new_cols["bb_lower"] = bb_lower
        new_cols["bb_width"] = bb_width
        new_cols["bb_position"] = (close - bb_lower) / bb_denom
        new_cols["bb_pct_b"] = (close - bb_lower) / (2 * bb_std)

        tr = pd.concat([
            high - low,
            abs(high - close.shift(1)),
            abs(low - close.shift(1)),
        ], axis=1).max(axis=1)
        atr = tr.rolling(14).mean()
        new_cols["atr"] = atr
        new_cols["atr_pct"] = atr / close

        return pd.concat([data, pd.DataFrame(new_cols, index=data.index)], axis=1)

    def _add_statistical_features(self, data: pd.DataFrame) -> pd.DataFrame:
        returns = data["returns"]
        new_cols: dict[str, pd.Series] = {}

        vol_5 = returns.rolling(5).std()
        vol_10 = returns.rolling(10).std()
        vol_20 = returns.rolling(20).std()
        new_cols["volatility_5"] = vol_5
        new_cols["volatility_10"] = vol_10
        new_cols["volatility_20"] = vol_20
        new_cols["volatility_ratio"] = vol_5 / vol_20.replace(0, np.nan)

        new_cols["skew_10"] = returns.rolling(10).skew()
        new_cols["kurt_10"] = returns.rolling(10).kurt()
        new_cols["skew_20"] = returns.rolling(20).skew()
        new_cols["kurt_20"] = returns.rolling(20).kurt()

        new_cols["autocorr_1"] = returns.rolling(20).apply(
            lambda x: x.autocorr(lag=1) if len(x) > 1 else 0, raw=False
        )
        new_cols["autocorr_5"] = returns.rolling(20).apply(
            lambda x: x.autocorr(lag=5) if len(x) > 5 else 0, raw=False
        )

        return pd.concat([data, pd.DataFrame(new_cols, index=data.index)], axis=1)

    def _add_lagged_features(self, data: pd.DataFrame) -> pd.DataFrame:
        new_cols: dict[str, pd.Series] = {}
        for col in ["returns", "log_returns", "rsi", "bb_position", "macd", "atr_pct",
                     "volatility_5", "high_low_pct", "close_open_pct"]:
            if col in data.columns:
                for lag in [1, 2, 3, 5, 10]:
                    new_cols[f"{col}_lag{lag}"] = data[col].shift(lag)
        return pd.concat([data, pd.DataFrame(new_cols, index=data.index)], axis=1)

    def _add_rolling_features(self, data: pd.DataFrame) -> pd.DataFrame:
        returns = data["returns"]
        volume = data["volume"]
        new_cols: dict[str, pd.Series] = {}
        for period in [5, 10, 20]:
            new_cols[f"returns_mean_{period}"] = returns.rolling(period).mean()
            new_cols[f"returns_std_{period}"] = returns.rolling(period).std()
            new_cols[f"returns_min_{period}"] = returns.rolling(period).min()
            new_cols[f"returns_max_{period}"] = returns.rolling(period).max()
            new_cols[f"volume_mean_{period}"] = volume.rolling(period).mean()
            new_cols[f"volume_std_{period}"] = volume.rolling(period).std()
        return pd.concat([data, pd.DataFrame(new_cols, index=data.index)], axis=1)

    def get_target(self, df: pd.DataFrame, horizon: int = 1, method: str = "binary") -> np.ndarray:
        if method == "binary":
            future_returns = df["close"].pct_change(horizon).shift(-horizon)
            return np.where(future_returns > 0, 1, 0)[:-horizon]
        elif method == "regression":
            future_returns = df["close"].pct_change(horizon).shift(-horizon)
            return future_returns.values[:-horizon]
        elif method == "multi_class":
            future_returns = df["close"].pct_change(horizon).shift(-horizon)
            bins = [-np.inf, -0.005, -0.001, 0.001, 0.005, np.inf]
            return np.digitize(future_returns.values[:-horizon], bins) - 1

        return np.array([])

    def get_feature_importance(
        self, model: Any, feature_names: list[str] | None = None
    ) -> dict[str, float]:
        if hasattr(model, "feature_importances_"):
            names = feature_names or self.feature_cols[:len(model.feature_importances_)]
            importance = dict(zip(names, model.feature_importances_))
            return dict(sorted(importance.items(), key=lambda x: x[1], reverse=True))
        return {}

    def select_features(
        self, X: pd.DataFrame, y: np.ndarray, k: int = 30
    ) -> pd.DataFrame:
        from sklearn.feature_selection import SelectKBest, f_classif

        X_clean = X.replace([np.inf, -np.inf], np.nan).dropna()
        align_len = min(len(X_clean), len(y))
        X_clean = X_clean.iloc[:align_len]
        y_aligned = y[:align_len]

        if X_clean.shape[1] == 0 or len(X_clean) < 10:
            return X

        selector = SelectKBest(score_func=f_classif, k=min(k, X_clean.shape[1]))
        selector.fit(X_clean, y_aligned)
        selected_mask = selector.get_support()
        selected_cols = X_clean.columns[selected_mask].tolist()

        return X_clean[selected_cols]
