from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from loguru import logger

from forex_ai_system.ai_engine.confidence_scorer import ConfidenceScorer
from forex_ai_system.ai_engine.ml_models.ensemble_classifier import EnsembleClassifier
from forex_ai_system.ai_engine.ml_models.lstm_predictor import LSTMPredictor
from forex_ai_system.ai_engine.pattern_detector import PatternDetector
from forex_ai_system.ai_engine.regime_detector import RegimeDetector
from forex_ai_system.config import get_settings
from forex_ai_system.indicators import TechnicalIndicatorCalculator
from forex_ai_system.market_data import DataProviderFactory

settings = get_settings()


@dataclass
class SignalResult:
    symbol: str
    direction: str
    confidence: float
    entry_price: float
    stop_loss: float
    take_profit: float
    risk_reward_ratio: float
    timeframe: str
    reason: str
    indicators_used: list[str]
    market_regime: str
    volatility_state: str
    ml_prediction: float | None = None
    ml_probability: float | None = None
    sentiment_score: float | None = None
    multi_timeframe_alignment: dict[str, str] | None = None
    strength: str = "neutral"
    edge_strength_score: int = 50
    explanation: str = ""
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))


class SignalGenerator:
    def __init__(self):
        self.indicator_calculator = TechnicalIndicatorCalculator()
        self.pattern_detector = PatternDetector()
        self.regime_detector = RegimeDetector()
        self.confidence_scorer = ConfidenceScorer()
        self.lstm_predictor = LSTMPredictor()
        self.ensemble_classifier = EnsembleClassifier()
        self._online_learner = None
        self.data_provider = DataProviderFactory.create_provider()
        self._models_checked = False
        self._prev_direction: str | None = None
        self._smoothed_confidence: float | None = None
        self._confidence_ema_alpha = 0.3

    async def _ensure_models_trained(self):
        if self._models_checked:
            return
        self._models_checked = True

        lstm_path: Path = settings.models_dir / "lstm_model.h5"
        ensemble_path: Path = settings.models_dir / "ensemble_model.pkl"

        if lstm_path.exists() and ensemble_path.exists():
            logger.info("ML models found on disk, skipping auto-training")
            return

        logger.info("ML models not found — starting auto-training with simulated data")
        try:
            from forex_ai_system.ai_engine.trainer import ModelTrainer
            trainer = ModelTrainer(symbols=["EURUSD", "GBPUSD", "XAUUSD"])
            metrics = await trainer.train_all(force_retrain=True)
            logger.info(f"Auto-training complete: {metrics.duration_seconds:.1f}s")

            lstm = metrics.lstm_metrics
            if "error" in lstm:
                logger.warning(f"LSTM auto-training result: {lstm.get('error', 'unknown')}")

            ens = metrics.ensemble_metrics
            if "error" in ens:
                logger.warning(f"Ensemble auto-training result: {ens.get('error', 'unknown')}")
        except Exception as e:
            logger.warning(f"Auto-training failed, models will use fallback: {e}")

        self.lstm_predictor = LSTMPredictor()
        self.ensemble_classifier = EnsembleClassifier()

    async def generate_signal(
        self,
        symbol: str,
        timeframe: str = "1h",
        use_ml: bool = True,
        use_sentiment: bool = True,
    ) -> SignalResult:
        try:
            await self._ensure_models_trained()
            df = await self.data_provider.get_rates(symbol, timeframe, bars=500)
            if df is None or df.empty:
                raise ValueError(f"No data available for {symbol} {timeframe}")

            indicators = self._compute_indicators(df)
            patterns = self.pattern_detector.detect_all(df)
            regime = self.regime_detector.detect_regime(df, indicators)
            multi_tf = await self._analyze_multi_timeframe(symbol)

            ml_signal = None
            if use_ml and self._has_ml_models():
                ml_signal = await self._get_ml_prediction(df, symbol, timeframe)

            sentiment = None
            if use_sentiment:
                sentiment = await self._get_sentiment(symbol)

            signal = self._synthesize_signal(
                df=df,
                indicators=indicators,
                patterns=patterns,
                regime=regime,
                multi_tf=multi_tf,
                ml_signal=ml_signal,
                sentiment=sentiment,
                symbol=symbol,
                timeframe=timeframe,
            )

            return signal

        except Exception as e:
            logger.error(f"Signal generation failed for {symbol} {timeframe}: {e}")
            raise

    def _compute_indicators(self, df: pd.DataFrame) -> dict[str, Any]:
        return self.indicator_calculator.calculate_all(df)

    async def _analyze_multi_timeframe(self, symbol: str) -> dict[str, str]:
        timeframes = ["1m", "5m", "15m", "30m", "1h", "4h", "1d"]
        trends = {}
        for tf in timeframes:
            try:
                df = await self.data_provider.get_rates(symbol, tf, bars=100)
                if df is not None and not df.empty:
                    trend = self._detect_trend(df)
                    trends[tf] = trend
            except Exception:
                trends[tf] = "unknown"
        return trends

    def _detect_trend(self, df: pd.DataFrame) -> str:
        if len(df) < 20:
            return "unknown"
        ema_short = df["close"].ewm(span=9).mean().iloc[-1]
        ema_long = df["close"].ewm(span=21).mean().iloc[-1]
        if ema_short > ema_long:
            return "bullish"
        elif ema_short < ema_long:
            return "bearish"
        return "neutral"

    async def _get_ml_prediction(
        self, df: pd.DataFrame, symbol: str, timeframe: str
    ) -> dict[str, Any] | None:
        try:
            lstm_pred = self.lstm_predictor.predict(df, horizon=5)
            ensemble_pred = self.ensemble_classifier.predict(df)
            online_pred = self.online_learner.predict(df)

            if lstm_pred is not None and ensemble_pred is not None:
                lstm_dir = lstm_pred.get("direction", "neutral")
                lstm_conf = lstm_pred.get("confidence", 0)
                ensemble_dir = ensemble_pred.get("direction", "neutral")
                ensemble_prob = ensemble_pred.get("probability", 0)
                online_prob = online_pred.get("probability", 0) if online_pred else 0.5
                online_dir = "buy" if online_prob > 0.6 else "sell" if online_prob < 0.4 else "neutral"
                method = ensemble_pred.get("decision_method", "ml_primary")

                combined_conf = lstm_conf * 0.35 + ensemble_prob * 0.50 + online_prob * 0.15
                direction = (
                    "buy" if combined_conf > 0.6
                    else "sell" if combined_conf < 0.4
                    else "neutral"
                )

                directions = [lstm_dir, ensemble_dir, online_dir]
                agreement = sum(1 for d in directions if d == direction) / len(directions)

                return {
                    "direction": direction,
                    "confidence": combined_conf,
                    "predicted_price": lstm_pred.get("predicted_price"),
                    "probability": ensemble_prob,
                    "online_probability": online_prob,
                    "decision_method": method,
                    "model_agreement": agreement,
                    "model_details": {
                        "lstm": {"direction": lstm_dir, "confidence": lstm_conf},
                        "ensemble": {"direction": ensemble_dir, "probability": ensemble_prob},
                        "online": {"direction": online_dir, "probability": online_prob},
                    },
                }
            return None
        except Exception as e:
            logger.warning(f"ML prediction failed: {e}")
            return None

    async def _get_sentiment(self, symbol: str) -> float | None:
        try:
            from forex_ai_system.news_analysis.sentiment_analyzer import SentimentAnalyzer
            analyzer = SentimentAnalyzer()
            sentiment = await analyzer.analyze_symbol(symbol)
            return sentiment.get("score") if sentiment else None
        except Exception as e:
            logger.warning(f"Sentiment analysis failed: {e}")
            return None

    def _synthesize_signal(
        self,
        df: pd.DataFrame,
        indicators: dict[str, Any],
        patterns: list[dict[str, Any]],
        regime: dict[str, Any],
        multi_tf: dict[str, str],
        ml_signal: dict[str, Any] | None = None,
        sentiment: float | None = None,
        symbol: str = "",
        timeframe: str = "1h",
    ) -> SignalResult:
        signals = []
        weights = []

        if indicators.get("rsi_signal"):
            signals.append(indicators["rsi_signal"])
            weights.append(0.10)

        if indicators.get("macd_signal"):
            signals.append(indicators["macd_signal"])
            weights.append(0.10)

        if indicators.get("ema_signal"):
            signals.append(indicators["ema_signal"])
            weights.append(0.10)

        if indicators.get("bb_signal"):
            signals.append(indicators["bb_signal"])
            weights.append(0.08)

        for pattern in patterns:
            if pattern.get("strength", 0) > 0.6:
                signals.append(pattern["direction"])
                weights.append(0.10)

        if regime.get("recommended_strategy"):
            regime_signal = self._regime_to_signal(regime)
            signals.append(regime_signal)
            weights.append(0.15)

        if ml_signal and ml_signal["direction"] in ("buy", "sell"):
            method = ml_signal.get("decision_method", "ml_primary")
            signals.append(ml_signal["direction"])
            weight = 0.10 if "uncertain" in method or "fallback" in method else 0.15
            weights.append(weight)

        if sentiment is not None:
            sentiment_signal = (
                "buy" if sentiment > 0.2
                else "sell" if sentiment < -0.2
                else "neutral"
            )
            signals.append(sentiment_signal)
            weights.append(0.07)

        tf_bullish = sum(1 for v in multi_tf.values() if v == "bullish")
        tf_bearish = sum(1 for v in multi_tf.values() if v == "bearish")
        if tf_bullish > tf_bearish:
            signals.append("buy")
            weights.append(0.10)
        elif tf_bearish > tf_bullish:
            signals.append("sell")
            weights.append(0.10)

        model_agreement = ml_signal.get("model_agreement", 0.5) if ml_signal else 0.5

        composite = self._compute_composite_signal(signals, weights, model_agreement)
        entry_price = df["close"].iloc[-1]
        stop_loss, take_profit = self._calculate_sl_tp(
            entry_price, composite["direction"], df, indicators
        )

        confidence = self.confidence_scorer.score(
            signal=composite,
            indicators=indicators,
            patterns=patterns,
            regime=regime,
            ml_confidence=ml_signal.get("confidence", 0) if ml_signal else 0,
            sentiment=sentiment,
        )

        if self._smoothed_confidence is not None:
            confidence = self._smoothed_confidence * (1 - self._confidence_ema_alpha) + confidence * self._confidence_ema_alpha
        self._smoothed_confidence = confidence

        edge = self._calculate_edge_strength(
            df=df,
            indicators=indicators,
            ml_signal=ml_signal,
            model_agreement=model_agreement,
            direction=composite["direction"],
            risk_reward=abs((take_profit - entry_price) / (stop_loss - entry_price))
            if stop_loss != entry_price else 0,
            multi_tf=multi_tf,
            regime=regime,
        )

        if ml_signal:
            method = ml_signal.get("decision_method", "ml_primary")
            if "fallback" in method:
                edge = max(0, edge - 12)
            elif "uncertain" in method:
                edge = max(0, edge - 8)

        strength = self._classify_strength(confidence, edge)
        explanation = self._generate_explanation(
            direction=composite["direction"],
            ml_signal=ml_signal,
            indicators=indicators,
            regime=regime,
            edge=edge,
            model_agreement=model_agreement,
            multi_tf=multi_tf,
        )

        return SignalResult(
            symbol=symbol,
            direction=composite["direction"],
            confidence=confidence,
            entry_price=entry_price,
            stop_loss=stop_loss,
            take_profit=take_profit,
            risk_reward_ratio=abs((take_profit - entry_price) / (stop_loss - entry_price))
            if stop_loss != entry_price else 0,
            timeframe=timeframe,
            reason=composite["reason"],
            indicators_used=list(indicators.keys()),
            market_regime=regime.get("regime", "unknown"),
            volatility_state=regime.get("volatility_state", "normal"),
            ml_prediction=ml_signal.get("predicted_price") if ml_signal else None,
            ml_probability=ml_signal.get("probability") if ml_signal else None,
            sentiment_score=sentiment,
            multi_timeframe_alignment=multi_tf,
            strength=strength,
            edge_strength_score=edge,
            explanation=explanation,
        )

    def _compute_composite_signal(
        self, signals: list[str], weights: list[float], model_agreement: float = 0.5
    ) -> dict[str, Any]:
        if not signals:
            return {"direction": "neutral", "reason": "Insufficient data for signal generation"}

        buy_score = sum(w for s, w in zip(signals, weights) if s == "buy")
        sell_score = sum(w for s, w in zip(signals, weights) if s == "sell")
        total = sum(weights)

        buy_ratio = buy_score / total if total > 0 else 0
        sell_ratio = sell_score / total if total > 0 else 0

        alignment_diff = abs(buy_ratio - sell_ratio)

        threshold = 0.55
        if model_agreement > 0.7:
            threshold = 0.50
        elif model_agreement < 0.3:
            threshold = 0.68

        prev = self._prev_direction
        if prev and prev != "neutral":
            if buy_ratio > threshold and prev == "sell":
                threshold += 0.10
            elif sell_ratio > threshold and prev == "buy":
                threshold += 0.10

        if alignment_diff < 0.08:
            return {
                "direction": "neutral",
                "reason": "Conflicting signals: nearly equal buy and sell pressure",
                "strength": 0.0,
            }

        if buy_ratio > threshold:
            direction = "buy"
            net = buy_ratio - sell_ratio
            if net > 0.55:
                reason = f"Strong bullish consensus: {buy_ratio:.0%} of weighted indicators aligned"
            elif net > 0.35:
                reason = f"Bullish signal: {buy_ratio:.0%} buy vs {sell_ratio:.0%} sell"
            else:
                reason = f"Lean bullish: {buy_ratio:.0%} buy vs {sell_ratio:.0%} sell (low conviction)"
        elif sell_ratio > threshold:
            direction = "sell"
            net = sell_ratio - buy_ratio
            if net > 0.55:
                reason = f"Strong bearish consensus: {sell_ratio:.0%} of weighted indicators aligned"
            elif net > 0.35:
                reason = f"Bearish signal: {sell_ratio:.0%} sell vs {buy_ratio:.0%} buy"
            else:
                reason = f"Lean bearish: {sell_ratio:.0%} sell vs {buy_ratio:.0%} buy (low conviction)"
        else:
            direction = "neutral"
            if model_agreement < 0.4:
                reason = f"Models disagree (agreement {model_agreement:.0%}), insufficient conviction"
            else:
                reason = f"No clear direction: buy={buy_ratio:.0%} sell={sell_ratio:.0%}"

        self._prev_direction = direction
        return {"direction": direction, "reason": reason, "strength": max(buy_ratio, sell_ratio)}

    def _calculate_edge_strength(
        self,
        df: pd.DataFrame,
        indicators: dict[str, Any],
        ml_signal: dict[str, Any] | None,
        model_agreement: float,
        direction: str,
        risk_reward: float,
        multi_tf: dict[str, str],
        regime: dict[str, Any],
    ) -> int:
        if direction == "neutral":
            base = 25.0
        else:
            base = 50.0

        agreement_score = model_agreement * 100 * 0.25
        base += agreement_score

        adx = indicators.get("adx", 0)
        if adx > 25:
            base += min((adx - 25) * 0.8, 10)
        elif adx < 20:
            base -= (20 - adx) * 0.5

        ema_signal = indicators.get("ema_signal", "neutral")
        if direction != "neutral" and ema_signal == direction:
            base += 8
        elif direction != "neutral" and ema_signal != "neutral" and ema_signal != direction:
            base -= 5

        atr = indicators.get("atr", 0)
        atr_pct = atr / df["close"].iloc[-1] if df["close"].iloc[-1] != 0 else 0
        if 0.001 < atr_pct < 0.02:
            base += 5
        elif atr_pct > 0.03:
            base -= 5
        elif atr_pct < 0.0005:
            base -= 8

        rsi = indicators.get("rsi", 50)
        if direction == "buy" and 30 <= rsi <= 50:
            base += 6
        elif direction == "sell" and 50 <= rsi <= 70:
            base += 6
        elif direction == "neutral" and 40 <= rsi <= 60:
            base += 4

        bb_signal = indicators.get("bb_signal", "neutral")
        if direction != "neutral" and bb_signal == direction:
            base += 5

        if risk_reward >= 2.0:
            base += 8
        elif risk_reward >= 1.5:
            base += 4
        elif risk_reward < 1.0:
            base -= 5

        spread = indicators.get("spread", 0)
        if spread < 2:
            base += 3
        elif spread > 5:
            base -= 3

        session = indicators.get("session", "")
        if session in ("london_ny_overlap",):
            base += 3
        elif session in ("asian", "off_hours"):
            base -= 3

        tf_alignment = 0
        if multi_tf:
            bullish = sum(1 for v in multi_tf.values() if v == "bullish")
            bearish = sum(1 for v in multi_tf.values() if v == "bearish")
            total_tf = len(multi_tf)
            if direction == "buy" and bullish > bearish:
                tf_alignment = (bullish / total_tf) * 10
            elif direction == "sell" and bearish > bullish:
                tf_alignment = (bearish / total_tf) * 10
        base += tf_alignment

        if ml_signal:
            method = ml_signal.get("decision_method", "ml_primary")
            if "uncertain" in method or "fallback" in method:
                base -= 10
            elif "ml_primary" in method:
                base += 5

        return max(0, min(100, int(round(base))))

    def _generate_explanation(
        self,
        direction: str,
        ml_signal: dict[str, Any] | None,
        indicators: dict[str, Any],
        regime: dict[str, Any],
        edge: int,
        model_agreement: float,
        multi_tf: dict[str, str],
    ) -> str:
        points: list[str] = []

        if direction == "buy":
            points.append("Direction: BUY")
        elif direction == "sell":
            points.append("Direction: SELL")
        else:
            points.append("Direction: NEUTRAL (no clear directional bias)")

        if direction != "neutral":
            edge_label = (
                "strong" if edge >= 70
                else "moderate" if edge >= 50
                else "weak"
            )
            points.append(f"Edge: {edge}/100 ({edge_label})")

        if ml_signal:
            ml_dir = ml_signal.get("direction", "neutral")
            method = ml_signal.get("decision_method", "ml_primary")
            lstm = ml_signal.get("model_details", {}).get("lstm", {})
            ensemble = ml_signal.get("model_details", {}).get("ensemble", {})

            if "fallback" in method:
                points.append("ML: fallback active (models unavailable or low confidence)")
            elif "uncertain" in method:
                points.append("ML: uncertain prediction, weighted lower in composite")
            else:
                ml_items = []
                if ensemble.get("direction"):
                    bias = "bullish" if ensemble.get("direction") == "buy" else "bearish"
                    ml_items.append(f"ensemble {bias} ({ensemble.get('probability', 0):.0%})")
                if lstm.get("direction"):
                    tag = "confirms" if lstm.get("direction") == ml_dir else "diverges"
                    ml_items.append(f"LSTM {tag} ({lstm.get('direction', '?')})")
                if ml_items:
                    points.append(f"ML: {', '.join(ml_items)}")

        ema = indicators.get("ema_signal")
        if ema and ema != "neutral":
            points.append(f"Trend: EMA {ema}")
        rsi = indicators.get("rsi", 50)
        if rsi > 70:
            points.append("RSI: overbought (risk of reversal)")
        elif rsi < 30:
            points.append("RSI: oversold (potential bounce)")
        else:
            points.append(f"RSI: {rsi:.0f} (neutral zone)")

        adx = indicators.get("adx", 0)
        if adx > 30:
            points.append(f"Trend strength: strong (ADX {adx:.0f})")
        elif adx < 20:
            points.append(f"Trend strength: weak (ADX {adx:.0f})")

        vol_state = regime.get("volatility_state", "normal")
        if vol_state == "high":
            points.append("Volatility: high (wider SL/TP recommended)")
        elif vol_state == "low":
            points.append("Volatility: low (tight ranges)")

        tf_bullish = sum(1 for v in multi_tf.values() if v == "bullish") if multi_tf else 0
        tf_bearish = sum(1 for v in multi_tf.values() if v == "bearish") if multi_tf else 0
        tf_total = len(multi_tf) if multi_tf else 1
        if tf_total > 1:
            if direction == "buy" and tf_bullish > tf_bearish:
                points.append(f"Multi-TF: {tf_bullish}/{tf_total} timeframes bullish")
            elif direction == "sell" and tf_bearish > tf_bullish:
                points.append(f"Multi-TF: {tf_bearish}/{tf_total} timeframes bearish")
            else:
                disagreement = min(tf_bullish, tf_bearish) / max(tf_bullish, 1)
                if disagreement > 0.3:
                    points.append(f"Multi-TF: mixed signals ({tf_bullish}B/{tf_bearish}S)")

        if edge >= 70:
            points.append("Setup quality: high (multiple confluent factors)")
        elif edge >= 50:
            points.append("Setup quality: moderate")
        elif direction == "neutral":
            points.append("Setup quality: poor (await clearer signal)")

        return " | ".join(points) + "."

    def _regime_to_signal(self, regime: dict[str, Any]) -> str:
        mapping = {
            "strong_uptrend": "buy",
            "weak_uptrend": "buy",
            "strong_downtrend": "sell",
            "weak_downtrend": "sell",
            "ranging": "neutral",
            "high_volatility": "neutral",
            "low_volatility": "neutral",
        }
        return mapping.get(regime.get("regime", "ranging"), "neutral")

    def _calculate_sl_tp(
        self,
        entry: float,
        direction: str,
        df: pd.DataFrame,
        indicators: dict[str, Any],
    ) -> tuple[float, float]:
        atr = indicators.get("atr", 0.001)
        atr_multiplier = 1.5

        if direction == "buy":
            sl = entry - (atr * atr_multiplier)
            tp = entry + (atr * atr_multiplier * 2)
        elif direction == "sell":
            sl = entry + (atr * atr_multiplier)
            tp = entry - (atr * atr_multiplier * 2)
        else:
            sl = entry - (atr * 0.5)
            tp = entry + (atr * 0.5)

        return round(sl, 5), round(tp, 5)

    def _classify_strength(self, confidence: float, edge: int = 50) -> str:
        if confidence >= 0.75 and edge >= 70:
            return "strong"
        if confidence >= 0.55 or edge >= 60:
            return "moderate"
        if confidence >= 0.35 and edge >= 40:
            return "weak"
        return "neutral"

    @property
    def online_learner(self):
        if self._online_learner is None:
            from forex_ai_system.learning.online_learner import OnlineLearner
            self._online_learner = OnlineLearner()
        return self._online_learner

    def _has_ml_models(self) -> bool:
        return True
