from __future__ import annotations

from typing import Any

import numpy as np
from loguru import logger

try:
    from textblob import TextBlob
    TEXTBLOB_AVAILABLE = True
except ImportError:
    TEXTBLOB_AVAILABLE = False

try:
    from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
    VADER_AVAILABLE = True
except ImportError:
    VADER_AVAILABLE = False


class SentimentAnalyzer:
    def __init__(self):
        self.vader = None
        if VADER_AVAILABLE:
            try:
                self.vader = SentimentIntensityAnalyzer()
            except Exception as e:
                logger.warning(f"Failed to initialize VADER sentiment analyzer: {e}")
                self.vader = None

    async def analyze_text(self, text: str) -> dict[str, Any]:
        if not text:
            return {"score": 0.0, "label": "neutral", "confidence": 0.0}

        scores = []

        if TEXTBLOB_AVAILABLE:
            try:
                blob = TextBlob(text)
                tb_score = blob.sentiment.polarity
                tb_confidence = abs(tb_score)
                scores.append(("textblob", tb_score, tb_confidence))
            except Exception as e:
                logger.debug(f"TextBlob sentiment analysis failed: {e}")

        if self.vader:
            try:
                vs = self.vader.polarity_scores(text)
                vader_score = vs["compound"]
                vader_confidence = abs(vader_score)
                scores.append(("vader", vader_score, vader_confidence))
            except Exception as e:
                logger.debug(f"VADER sentiment analysis failed: {e}")

        if not scores:
            return {"score": 0.0, "label": "neutral", "confidence": 0.0}

        avg_score = np.mean([s[1] for s in scores])
        avg_confidence = np.mean([s[2] for s in scores])

        label = self._classify_sentiment(avg_score)

        return {
            "score": float(avg_score),
            "label": label,
            "confidence": float(min(1.0, avg_confidence)),
            "sources": [s[0] for s in scores],
            "individual_scores": {s[0]: s[1] for s in scores},
        }

    def _classify_sentiment(self, score: float) -> str:
        if score >= 0.35:
            return "positive"
        elif score >= 0.15:
            return "slightly_positive"
        elif score <= -0.35:
            return "negative"
        elif score <= -0.15:
            return "slightly_negative"
        return "neutral"

    async def analyze_symbol(
        self, symbol: str, context: str | None = None
    ) -> dict[str, Any] | None:
        try:
            from forex_ai_system.news_analysis.news_collector import NewsCollector
            collector = NewsCollector()
            articles = await collector.collect(symbol, max_articles=10)

            if not articles:
                return None

            sentiments = []
            for article in articles:
                text = f"{article.get('title', '')} {article.get('summary', '')}"
                result = await self.analyze_text(text)
                sentiments.append(result["score"])

            if not sentiments:
                return None

            weighted_sentiment = np.average(
                sentiments,
                weights=[1.0 / (i + 1) for i in range(len(sentiments))],
            )

            return {
                "symbol": symbol,
                "score": float(weighted_sentiment),
                "label": self._classify_sentiment(weighted_sentiment),
                "confidence": float(min(1.0, len(sentiments) / 10)),
                "article_count": len(sentiments),
                "positive_pct": float(np.sum(np.array(sentiments) > 0.1) / len(sentiments)) * 100,
                "negative_pct": float(np.sum(np.array(sentiments) < -0.1) / len(sentiments)) * 100,
                "neutral_pct": float(np.sum(np.abs(np.array(sentiments)) <= 0.1) / len(sentiments)) * 100,
            }

        except Exception as e:
            logger.error(f"Symbol sentiment analysis error: {e}")
            return None

    async def analyze_market_sentiment(self, pairs: list[str]) -> dict[str, Any]:
        results = {}
        for pair in pairs:
            result = await self.analyze_symbol(pair)
            if result:
                results[pair] = result

        overall_scores = [r["score"] for r in results.values() if r]
        overall_sentiment = np.mean(overall_scores) if overall_scores else 0.0

        return {
            "overall_sentiment": float(overall_sentiment),
            "label": self._classify_sentiment(overall_sentiment),
            "pairs_analyzed": len(results),
            "pair_sentiments": results,
            "timestamp": str(np.datetime64("now")),
        }
