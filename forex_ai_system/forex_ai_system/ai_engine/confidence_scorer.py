from __future__ import annotations

from typing import Any

import numpy as np


class ConfidenceScorer:
    def __init__(self):
        self.weights = {
            "indicator_alignment": 0.25,
            "pattern_reliability": 0.15,
            "regime_clarity": 0.20,
            "ml_confidence": 0.15,
            "sentiment_alignment": 0.10,
            "multi_tf_alignment": 0.15,
        }

    def score(
        self,
        signal: dict[str, Any],
        indicators: dict[str, Any],
        patterns: list[dict[str, Any]],
        regime: dict[str, Any],
        ml_confidence: float = 0.0,
        sentiment: float | None = None,
    ) -> float:
        scores = []

        indicator_score = self._score_indicator_alignment(signal["direction"], indicators)
        scores.append(("indicator_alignment", indicator_score))

        pattern_score = self._score_pattern_reliability(signal["direction"], patterns)
        scores.append(("pattern_reliability", pattern_score))

        regime_score = self._score_regime_clarity(signal["direction"], regime)
        scores.append(("regime_clarity", regime_score))

        if ml_confidence > 0:
            ml_score = self._score_ml_alignment(signal["direction"], ml_confidence)
            scores.append(("ml_confidence", ml_score))

        if sentiment is not None:
            sentiment_score = self._score_sentiment_alignment(signal["direction"], sentiment)
            scores.append(("sentiment_alignment", sentiment_score))

        multi_tf_score = self._score_multi_tf_alignment(signal.get("multi_timeframe_alignment", {}))
        scores.append(("multi_tf_alignment", multi_tf_score))

        total_confidence = 0.0
        total_weight = 0.0

        for component, score in scores:
            weight = self.weights.get(component, 0.1)
            total_confidence += score * weight
            total_weight += weight

        if total_weight == 0:
            return 0.5

        final_confidence = total_confidence / total_weight
        return float(np.clip(final_confidence, 0, 1))

    def _score_indicator_alignment(self, direction: str, indicators: dict[str, Any]) -> float:
        if direction == "neutral":
            return 0.3

        aligned = 0
        total = 0

        for indicator_name, signal in indicators.items():
            if isinstance(signal, str) and "_signal" in indicator_name:
                total += 1
                if signal == direction:
                    aligned += 1

        if total == 0:
            return 0.5
        return aligned / total

    def _score_pattern_reliability(self, direction: str, patterns: list[dict[str, Any]]) -> float:
        if not patterns or direction == "neutral":
            return 0.3

        aligned_patterns = [
            p for p in patterns
            if p.get("direction") == direction or p.get("direction") == "neutral"
        ]

        if not aligned_patterns:
            return 0.0

        avg_reliability = np.mean([p.get("reliability", 0.5) for p in aligned_patterns])
        avg_strength = np.mean([p.get("strength", 0.5) for p in aligned_patterns])

        return float(avg_reliability * 0.6 + avg_strength * 0.4)

    def _score_regime_clarity(self, direction: str, regime: dict[str, Any]) -> float:
        regime_type = regime.get("regime", "ranging")
        confidence = regime.get("confidence", 0.5)

        if "trend" in regime_type:
            if direction == "neutral":
                return 0.2
            if ("up" in regime_type and direction == "buy") or \
               ("down" in regime_type and direction == "sell"):
                return min(1.0, confidence * 1.2)
            return 0.2

        if regime_type == "ranging":
            return 0.5

        return confidence

    def _score_ml_alignment(self, direction: str, ml_confidence: float) -> float:
        if direction == "neutral":
            return 1.0 - ml_confidence
        if ml_confidence > 0.6:
            return ml_confidence
        return ml_confidence * 0.5

    def _score_sentiment_alignment(self, direction: str, sentiment: float) -> float:
        if direction == "neutral":
            return 1.0 - abs(sentiment)
        if direction == "buy" and sentiment > 0:
            return abs(sentiment)
        if direction == "sell" and sentiment < 0:
            return abs(sentiment)
        return 0.1

    def _score_multi_tf_alignment(self, multi_tf: dict[str, str]) -> float:
        if not multi_tf:
            return 0.5

        bullish = sum(1 for v in multi_tf.values() if v == "bullish")
        bearish = sum(1 for v in multi_tf.values() if v == "bearish")
        total = len(multi_tf)

        if total == 0:
            return 0.5

        alignment = abs(bullish - bearish) / total
        return float(alignment)
