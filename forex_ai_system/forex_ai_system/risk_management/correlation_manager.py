from __future__ import annotations

from typing import Any

import pandas as pd
from loguru import logger

from forex_ai_system.config import get_settings

settings = get_settings()

CORRELATION_MATRIX: dict[str, dict[str, float]] = {
    "EURUSD": {"GBPUSD": 0.75, "USDCHF": -0.85, "USDJPY": -0.60, "EURJPY": 0.50, "EURGBP": 0.30},
    "GBPUSD": {"EURUSD": 0.75, "USDCHF": -0.65, "GBPJPY": 0.55, "GBPCHF": 0.70, "EURGBP": -0.30},
    "USDJPY": {"EURUSD": -0.60, "USDCHF": 0.50, "GBPJPY": 0.80, "EURJPY": 0.75, "USDCAD": 0.40},
    "USDCHF": {"EURUSD": -0.85, "GBPUSD": -0.65, "EURCHF": 0.70, "GBPCHF": 0.60, "USDJPY": 0.50},
    "USDCAD": {"EURUSD": -0.40, "AUDUSD": -0.50, "USDCAD": 1.0, "EURCAD": 0.55, "GBPCAD": 0.50},
    "AUDUSD": {"NZDUSD": 0.80, "USDCAD": -0.50, "AUDJPY": 0.70, "EURAUD": -0.40, "GBPAUD": -0.35},
    "NZDUSD": {"AUDUSD": 0.80, "NZDJPY": 0.65, "EURNZD": -0.35, "GBPNZD": -0.30},
    "XAUUSD": {"XAGUSD": 0.70, "USDJPY": -0.30, "EURUSD": 0.20},
    "BTCUSD": {},
}

MAX_CORRELATED_RISK = 0.15
HIGH_CORRELATION_THRESHOLD = 0.70


class CorrelationManager:
    def __init__(self):
        self.correlation_cache: dict[str, dict[str, float]] = {}
        self._load_cache()

    def _load_cache(self):
        cached_path = settings.data_dir / "correlation_cache.pkl"
        if cached_path.exists():
            try:
                import joblib
                self.correlation_cache = joblib.load(str(cached_path))
                logger.info(f"Loaded correlation cache ({len(self.correlation_cache)} pairs)")
            except Exception:
                self.correlation_cache = {}

    def get_correlation(self, pair_a: str, pair_b: str) -> float:
        if pair_a == pair_b:
            return 1.0
        if pair_a in CORRELATION_MATRIX and pair_b in CORRELATION_MATRIX[pair_a]:
            return CORRELATION_MATRIX[pair_a][pair_b]
        if pair_b in CORRELATION_MATRIX and pair_a in CORRELATION_MATRIX[pair_b]:
            return CORRELATION_MATRIX[pair_b][pair_a]
        return 0.0

    def compute_correlations(self, df_dict: dict[str, pd.DataFrame]) -> dict[str, dict[str, float]]:
        results: dict[str, dict[str, float]] = {}
        symbols = list(df_dict.keys())
        for i, sym_a in enumerate(symbols):
            results[sym_a] = {}
            if sym_a not in df_dict or df_dict[sym_a] is None or len(df_dict[sym_a]) < 20:
                continue
            for sym_b in symbols[i + 1:]:
                if sym_b not in df_dict or df_dict[sym_b] is None or len(df_dict[sym_b]) < 20:
                    continue
                try:
                    a_ret = df_dict[sym_a]["close"].pct_change().dropna()
                    b_ret = df_dict[sym_b]["close"].pct_change().dropna()
                    aligned = pd.concat([a_ret, b_ret], axis=1).dropna()
                    if len(aligned) > 20:
                        corr = aligned.iloc[:, 0].corr(aligned.iloc[:, 1])
                        results[sym_a][sym_b] = corr
                        results[sym_b][sym_a] = corr
                except Exception:
                    pass
        self.correlation_cache = results
        self._save_cache()
        return results

    def _save_cache(self):
        try:
            import joblib
            cached_path = settings.data_dir / "correlation_cache.pkl"
            cached_path.parent.mkdir(parents=True, exist_ok=True)
            joblib.dump(self.correlation_cache, str(cached_path))
        except Exception:
            pass

    def get_effective_exposure(
        self, symbol: str, positions: list[dict[str, Any]]
    ) -> float:
        total_exposure = 0.0
        for pos in positions:
            pos_sym = pos.get("symbol", "")
            pos_vol = abs(pos.get("volume", 0))
            pos_dir = 1 if pos.get("type", "buy") == "buy" else -1
            corr = self.get_correlation(symbol, pos_sym)
            total_exposure += pos_vol * abs(corr) * pos_dir
        return abs(total_exposure)

    def get_volume_adjustment(
        self, symbol: str, base_volume: float, positions: list[dict[str, Any]]
    ) -> float:
        if not positions:
            return base_volume

        effective = self.get_effective_exposure(symbol, positions)
        if effective <= 0:
            return base_volume

        if effective > base_volume * 2:
            return base_volume * 0.5
        if effective > base_volume * 1.5:
            return base_volume * 0.75

        return base_volume

    def get_correlation_risk(
        self, symbol: str, positions: list[dict[str, Any]]
    ) -> dict[str, Any]:
        high_corr_pairs = []
        total_risk = 0.0

        for pos in positions:
            pos_sym = pos.get("symbol", "")
            pos_vol = pos.get("volume", 0)
            corr = abs(self.get_correlation(symbol, pos_sym))
            if corr >= HIGH_CORRELATION_THRESHOLD:
                high_corr_pairs.append({
                    "symbol": pos_sym,
                    "correlation": corr,
                    "volume": pos_vol,
                    "risk_contribution": corr * pos_vol,
                })
            total_risk += corr * pos_vol

        return {
            "total_correlation_risk": total_risk,
            "high_correlation_pairs": high_corr_pairs,
            "is_overexposed": total_risk > MAX_CORRELATED_RISK,
            "recommended_reduction": max(0, total_risk - MAX_CORRELATED_RISK) if total_risk > MAX_CORRELATED_RISK else 0,
        }

    def suggest_hedge(self, symbol: str, direction: str) -> str | None:
        if direction == "buy":
            neg_corr = [
                (pair, corr) for pair, corr in CORRELATION_MATRIX.get(symbol, {}).items()
                if corr < -0.5
            ]
        else:
            neg_corr = [
                (pair, corr) for pair, corr in CORRELATION_MATRIX.get(symbol, {}).items()
                if corr > 0.5
            ]
        if neg_corr:
            return sorted(neg_corr, key=lambda x: abs(x[1]), reverse=True)[0][0]
        return None
