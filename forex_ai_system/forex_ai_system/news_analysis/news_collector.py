from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import aiohttp
from loguru import logger

from forex_ai_system.config import get_settings

settings = get_settings()


class NewsCollector:
    def __init__(self):
        self.sources = [
            self._fetch_alpha_vantage,
            self._fetch_fxstreet,
            self._fetch_forexfactory,
        ]

    async def collect(self, query: str, max_articles: int = 20) -> list[dict[str, Any]]:
        articles = []
        for source in self.sources:
            try:
                result = await source(query, max_articles)
                if result:
                    articles.extend(result)
            except Exception as e:
                logger.debug(f"News source error: {e}")

        articles.sort(key=lambda x: x.get("published_at", datetime.min), reverse=True)
        return articles[:max_articles]

    async def _fetch_alpha_vantage(self, query: str, max_articles: int) -> list[dict[str, Any]]:
        if not settings.alpha_vantage_api_key:
            return []

        url = "https://www.alphavantage.co/query"
        params = {
            "function": "NEWS_SENTIMENT",
            "tickers": query,
            "apikey": settings.alpha_vantage_api_key,
            "limit": min(max_articles, 50),
        }

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, params=params, timeout=10) as response:
                    if response.status == 200:
                        data = await response.json()
                        articles = data.get("feed", [])
                        return [
                            {
                                "title": a.get("title", ""),
                                "summary": a.get("summary", ""),
                                "url": a.get("url", ""),
                                "source": a.get("source", "Alpha Vantage"),
                                "published_at": a.get("time_published", datetime.now(UTC).isoformat()),
                                "sentiment": self._parse_sentiment(a.get("overall_sentiment_score", 0)),
                                "sentiment_label": a.get("overall_sentiment_label", "neutral"),
                                "topics": [t.get("topic", "") for t in a.get("topics", [])],
                            }
                            for a in articles
                        ]
        except Exception as e:
            logger.warning(f"Alpha Vantage news error: {e}")
        return []

    async def _fetch_fxstreet(self, query: str, max_articles: int) -> list[dict[str, Any]]:
        fx_pairs_map = {
            "USD": "us-dollar", "EUR": "euro", "GBP": "pound-sterling",
            "JPY": "japanese-yen", "CHF": "swiss-franc", "CAD": "canadian-dollar",
            "AUD": "australian-dollar", "NZD": "new-zealand-dollar",
            "EURUSD": "eur-usd", "GBPUSD": "gbp-usd", "USDJPY": "usd-jpy",
        }

        fx_url = fx_pairs_map.get(query)
        if not fx_url:
            return []

        url = f"https://www.fxstreet.com/api/news?pair={fx_url}&limit={max_articles}"
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=10) as response:
                    if response.status == 200:
                        data = await response.json()
                        articles = data if isinstance(data, list) else data.get("news", [])
                        return [
                            {
                                "title": a.get("title", ""),
                                "summary": a.get("content", ""),
                                "url": a.get("link", ""),
                                "source": "FXStreet",
                                "published_at": a.get("date", datetime.now(UTC).isoformat()),
                                "sentiment": 0.0,
                                "sentiment_label": "neutral",
                            }
                            for a in articles[:max_articles]
                        ]
        except Exception as e:
            logger.debug(f"FXStreet error: {e}")
        return []

    async def _fetch_forexfactory(self, query: str, max_articles: int) -> list[dict[str, Any]]:
        return []

    def _parse_sentiment(self, score) -> float:
        try:
            return float(score)
        except (TypeError, ValueError):
            return 0.0


class NewsAnalyzer:
    def __init__(self):
        self.collector = NewsCollector()
        self.sentiment_analyzer = None

    async def get_latest_news(self, query: str, max_articles: int = 10) -> list[dict[str, Any]]:
        articles = await self.collector.collect(query, max_articles)

        from forex_ai_system.news_analysis.sentiment_analyzer import SentimentAnalyzer
        self.sentiment_analyzer = SentimentAnalyzer()

        for article in articles:
            if article.get("sentiment") == 0.0 or article.get("sentiment") is None:
                sentiment = await self.sentiment_analyzer.analyze_text(
                    f"{article.get('title', '')} {article.get('summary', '')}"
                )
                article["sentiment"] = sentiment.get("score", 0)
                article["sentiment_label"] = sentiment.get("label", "neutral")

        return articles
