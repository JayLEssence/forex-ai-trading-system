from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from typing import Any

from forex_ai_system.ai_engine.signal_generator import SignalGenerator
from forex_ai_system.backtesting import BacktestEngine
from forex_ai_system.config import get_settings
from forex_ai_system.market_data import DataProviderFactory
from forex_ai_system.risk_management import RiskManager
from forex_ai_system.trading_engine import TradeExecutor

settings = get_settings()

SUPPORTED_PAIRS = {
    "EURUSD", "GBPUSD", "USDJPY", "USDCHF", "USDCAD",
    "AUDUSD", "NZDUSD", "EURGBP", "EURJPY", "GBPJPY",
    "EURCHF", "AUDJPY", "CHFJPY", "NZDJPY", "XAUUSD", "BTCUSD",
}

TIMEFRAMES = {"1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w"}

PAIR_ALIASES = {
    "eur/usd": "EURUSD", "gbp/usd": "GBPUSD", "usd/jpy": "USDJPY",
    "usd/chf": "USDCHF", "usd/cad": "USDCAD", "aud/usd": "AUDUSD",
    "nzd/usd": "NZDUSD", "eur/gbp": "EURGBP", "eur/jpy": "EURJPY",
    "gbp/jpy": "GBPJPY", "xau/usd": "XAUUSD", "btc/usd": "BTCUSD",
    "gold": "XAUUSD", "bitcoin": "BTCUSD", "cable": "GBPUSD",
    "fibre": "EURUSD", "ninja": "USDJPY", "loonie": "USDCAD",
    "aussie": "AUDUSD", "kiwi": "NZDUSD",
}

SENTIMENT_KEYWORDS = {
    "keywords": {
        "bullish", "bearish", "rally", "dump", "pump", "crash", "surge",
        "plunge", "soar", "tumble", "gain", "loss", "uptrend", "downtrend",
        "support", "resistance", "breakout", "breakdown",
    },
}


def normalize_pair(text: str) -> str | None:
    cleaned = re.sub(r"[^a-zA-Z0-9/]", "", text).upper()
    if cleaned in SUPPORTED_PAIRS:
        return cleaned
    if cleaned in PAIR_ALIASES:
        return PAIR_ALIASES[cleaned]
    if "/" in cleaned:
        normalized = cleaned.replace("/", "")
        if normalized in SUPPORTED_PAIRS:
            return normalized
    return None


def extract_timeframe(text: str) -> str | None:
    for tf in TIMEFRAMES:
        if tf in text.lower():
            return tf
    tf_map = {
        r"\b(\d+)\s*m(?:in(?:ute)?)?s?\b": lambda m: f"{m.group(1)}m",
        r"\b(\d+)\s*h(?:ou)?r?s?\b": lambda m: f"{m.group(1)}h",
        r"\b(\d+)\s*d(?:ay)?s?\b": lambda m: f"{m.group(1)}d",
    }
    for pat, fmt in tf_map.items():
        match = re.search(pat, text.lower())
        if match:
            val = fmt(match)
            if val in TIMEFRAMES:
                return val
    return None


def extract_volume(text: str) -> float | None:
    match = re.search(r"(?:volume|lot|size)\s*(?::|=|of)?\s*(\d+(?:\.\d+)?)", text.lower())
    if match:
        return float(match.group(1))
    match = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:lot|volume)\b", text.lower())
    if match:
        return float(match.group(1))
    return None


def extract_percent(text: str) -> float | None:
    match = re.search(r"(\d+(?:\.\d+)?)\s*%", text)
    if match:
        return float(match.group(1))
    return None


INTENT_PATTERNS: dict[str, list[str]] = {
    "analyze": [
        r"\banaly(?:ze|sis)\b", r"\bcheck\b", r"\blook\s+(?:at|into)\b",
        r"\bhow\s+(?:is|are)\b", r"\bwhat'?s?\s+(?:the\s+)?(?:price|rate|status)\s+of\b",
        r"\b(?:price|rate|chart)\s+(?:of\s+)?\w+",
    ],
    "signal": [
        r"\bsignal\b", r"\btrade\s+(?:idea|suggestion|recommendation)\b",
        r"\bshould\s+(?:i\s+)?(?:buy|sell|trade)\b", r"\bwhat'?s?\s+the\s+(?:best|current)\s+signal\b",
        r"\brecommend(?:ation)?\b",
    ],
    "price": [
        r"\bprice\b", r"\bquote\b", r"\brate\b", r"\bhow\s+much\b",
        r"\bcurrent\s+(?:price|rate|value)\b", r"\bwhat'?s?\s+\w+\s+(?:at|trading|costing)\b",
    ],
    "portfolio": [
        r"\bportfolio\b", r"\bsummary\b", r"\boverview\b", r"\baccount\s+(?:info|summary|status)\b",
        r"\bhow\s+(?:am|are)\s+(?:i|we)\s+(?:doing|performing)\b",
    ],
    "positions": [
        r"\bposition(?:s)?\b", r"\bopen\s+(?:trade|position|order)s?\b",
        r"\bwhat'?s?\s+open\b", r"\bcurrent\s+trades?\b",
    ],
    "risk": [
        r"\brisk\b", r"\bdrawdown\b", r"\bexposure\b", r"\bmargin\b",
        r"\bhow\s+much\s+(?:risk|exposure)\b",
    ],
    "trade": [
        r"\b(?:open|place|enter|start|execute)\s+(?:a\s+)?trade\b",
        r"\bbuy\s+\w+\b", r"\bsell\s+\w+\b",
        r"\bgonna\s+(?:buy|sell|trade)\b",
    ],
    "close": [
        r"\bclose\s+(?:trade|position|order)\b", r"\bexit\b",
        r"\b(?:close|remove)\s+(?:#?\d+|all)\b",
    ],
    "news": [
        r"\bnews\b", r"\bsentiment\b", r"\bheadline\b",
        r"\bwhat'?s?\s+(?:happening|new|going\s+on)\b",
    ],
    "backtest": [
        r"\bbacktest\b", r"\btest\s+(?:strategy|history|historical)\b",
        r"\bhow\s+would\s+(?:have|this)\b", r"\bsimulate\b",
    ],
    "performance": [
        r"\bperformance\b", r"\bpnl\b", r"\bprofit\b", r"\bloss(?:es)?\b",
        r"\bhow\s+(?:did|have)\s+(?:i|we)\b",
    ],
    "help": [
        r"\bhelp\b", r"\bcommands?\b", r"\bwhat\s+can\s+(?:you|i)\b",
        r"\bhow\s+(?:to|do|does)\b", r"\bguide\b", r"\btutorial\b",
    ],
    "greeting": [
        r"\bhi(?:ello)?\b", r"\bhey\b", r"\bgood\s+(?:morning|afternoon|evening)\b",
        r"\bwhat'?s?\s+up\b", r"\byo\b",
    ],
}


class ChatEngine:
    def __init__(self):
        self.signal_generator = SignalGenerator()
        self.trade_executor = TradeExecutor()
        self.risk_manager = RiskManager()
        self.data_provider = DataProviderFactory.create_provider()
        self.backtest_engine = BacktestEngine()
        self.conversations: dict[str, list[dict[str, Any]]] = {}

    def get_context(self, session_id: str) -> list[dict[str, Any]]:
        if session_id not in self.conversations:
            self.conversations[session_id] = []
        return self.conversations[session_id]

    def add_to_context(self, session_id: str, role: str, content: str):
        ctx = self.get_context(session_id)
        ctx.append({"role": role, "content": content, "timestamp": datetime.now(UTC).isoformat()})
        if len(ctx) > 50:
            ctx.pop(0)

    def get_last_context(self, session_id: str) -> dict[str, Any] | None:
        ctx = self.get_context(session_id)
        for msg in reversed(ctx):
            if msg["role"] == "assistant" or msg["role"] == "user":
                return msg
        return None

    def classify_intent(self, text: str) -> str:
        text_lower = text.lower().strip()
        for intent, patterns in INTENT_PATTERNS.items():
            for pat in patterns:
                if re.search(pat, text_lower):
                    return intent
        return "unknown"

    def extract_symbol(self, text: str) -> str | None:
        for pair in sorted(SUPPORTED_PAIRS, key=len, reverse=True):
            if pair.lower() in text.lower().replace("/", "").replace(" ", ""):
                return pair
        for alias, pair in sorted(PAIR_ALIASES.items(), key=lambda x: len(x[0]), reverse=True):
            if alias in text.lower():
                return pair
        return None

    async def process_message(self, session_id: str, message: str) -> AsyncGenerator[str, None]:
        self.add_to_context(session_id, "user", message)
        intent = self.classify_intent(message)
        symbol = self.extract_symbol(message)
        timeframe = extract_timeframe(message) or "1h"

        if intent == "greeting":
            yield "Hello! I'm your AI Forex Trading Assistant. I can help you analyze pairs, check prices, manage risk, and more.\n\nTry typing a pair like **EURUSD** or ask me to **analyze GBPUSD**!"
            self.add_to_context(session_id, "assistant", "greeting response")

        elif intent == "help":
            yield self._format_help()
            self.add_to_context(session_id, "assistant", "help response")

        elif intent == "analyze" and symbol:
            yield f"Analyzing **{symbol}** on **{timeframe}**...\n\n"
            try:
                signal_task = asyncio.create_task(self.signal_generator.generate_signal(symbol, timeframe))
                data_task = asyncio.create_task(self.data_provider.get_rates(symbol, timeframe, bars=5))
                signal, df = await asyncio.gather(signal_task, data_task)
                current_price = df["close"].iloc[-1] if df is not None and not df.empty else 0

                result = (
                    f"📊 *Technical Analysis: {symbol}* ({timeframe})\n"
                    f"━━━━━━━━━━━━━━━━━━━━━\n"
                    f"💵 **Price:** `{current_price:.5f}`\n"
                    f"📈 **Trend:** {signal.market_regime}\n"
                    f"🌊 **Volatility:** {signal.volatility_state}\n\n"
                    f"🎯 **Signal:** `{signal.direction.upper()}`\n"
                    f"⚡ **Confidence:** `{signal.confidence:.0%}`\n"
                    f"📊 **Strength:** `{signal.strength}`\n\n"
                    f"🔹 **Entry:** `{signal.entry_price:.5f}`\n"
                    f"🔹 **Stop Loss:** `{signal.stop_loss:.5f}`\n"
                    f"🔹 **Take Profit:** `{signal.take_profit:.5f}`\n"
                    f"📐 **R/R Ratio:** `1:{signal.risk_reward_ratio:.2f}`\n\n"
                    f"📋 **Reason:** {signal.reason}\n"
                )
                if signal.ml_prediction:
                    result += f"\n🤖 **ML Prediction:** `{signal.ml_prediction:.5f}`\n"
                if signal.sentiment_score:
                    result += f"📰 **Sentiment:** `{signal.sentiment_score:.2f}`\n"

                yield result
                self.add_to_context(session_id, "assistant", f"analysis of {symbol}")
            except Exception as e:
                yield f"❌ Analysis failed: {e}"

        elif intent == "price" and symbol:
            yield f"Fetching price for **{symbol}**...\n"
            try:
                df = await self.data_provider.get_rates(symbol, "1m", bars=2)
                if df is None or df.empty:
                    yield f"❌ No data for {symbol}"
                    return
                current = df["close"].iloc[-1]
                change = df["close"].iloc[-1] - df["close"].iloc[-2] if len(df) > 1 else 0
                change_pct = (change / df["close"].iloc[-2] * 100) if len(df) > 1 else 0
                emoji = "🟢" if change >= 0 else "🔴"
                result = (
                    f"{emoji} **{symbol}**\n"
                    f"━━━━━━━━━━━━\n"
                    f"💰 **Price:** `{current:.5f}`\n"
                    f"📊 **Change:** `{change:.5f}` (`{change_pct:.3f}%`)\n"
                    f"📈 **High:** `{df['high'].iloc[-1]:.5f}`\n"
                    f"📉 **Low:** `{df['low'].iloc[-1]:.5f}`\n"
                )
                yield result
                self.add_to_context(session_id, "assistant", f"price for {symbol}")
            except Exception as e:
                yield f"❌ Price fetch failed: {e}"

        elif intent == "signal" and symbol:
            yield f"🤖 Generating AI signal for **{symbol}**...\n\n"
            try:
                signal = await self.signal_generator.generate_signal(symbol, timeframe)
                direction_emoji = {
                    "strong_buy": "🟢", "buy": "🟢", "neutral_buy": "🟡",
                    "neutral": "⚪", "neutral_sell": "🟠", "sell": "🔴", "strong_sell": "🔴",
                }
                result = (
                    f"{direction_emoji.get(signal.strength, '⚪')} **AI Signal for {symbol}**\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"📊 **Direction:** `{signal.direction.upper()}`\n"
                    f"⚡ **Confidence:** `{signal.confidence:.0%}`\n"
                    f"📈 **Strength:** `{signal.strength}`\n\n"
                    f"🎯 **Entry:** `{signal.entry_price:.5f}`\n"
                    f"🛑 **Stop Loss:** `{signal.stop_loss:.5f}`\n"
                    f"✅ **Take Profit:** `{signal.take_profit:.5f}`\n"
                    f"📐 **R/R Ratio:** `1:{signal.risk_reward_ratio:.2f}`\n\n"
                    f"🌍 **Regime:** {signal.market_regime}\n"
                    f"🌊 **Volatility:** {signal.volatility_state}\n\n"
                    f"📋 **Reason:** {signal.reason}\n"
                )
                yield result
                self.add_to_context(session_id, "assistant", f"signal for {symbol}")
            except Exception as e:
                yield f"❌ Signal generation failed: {e}"

        elif intent == "portfolio":
            yield "📊 Fetching your portfolio...\n\n"
            try:
                account, positions = await asyncio.gather(
                    self.data_provider.get_account_info(),
                    self.data_provider.get_positions(),
                )
                result = (
                    "*📊 Portfolio Overview*\n"
                    "━━━━━━━━━━━━━━━━\n"
                    f"💵 **Balance:** `${account.get('balance', 0):.2f}`\n"
                    f"📊 **Equity:** `${account.get('equity', 0):.2f}`\n"
                    f"📉 **Margin:** `${account.get('margin', 0):.2f}`\n"
                    f"💸 **Free Margin:** `${account.get('free_margin', 0):.2f}`\n"
                    f"📈 **Profit:** `${account.get('profit', 0):.2f}`\n"
                    f"⚖️ **Leverage:** `1:{account.get('leverage', 30)}`\n\n"
                )
                if positions:
                    result += "*📌 Open Positions:*\n"
                    for p in positions:
                        emoji = "🟢" if p.get("profit", 0) >= 0 else "🔴"
                        result += (
                            f"{emoji} `{p.get('symbol')}` "
                            f"{'BUY' if p.get('type') == 'buy' else 'SELL'} "
                            f"Vol: `{p.get('volume')}` "
                            f"P&L: `${p.get('profit', 0):.2f}`\n"
                        )
                else:
                    result += "📭 *No open positions*\n"
                yield result
                self.add_to_context(session_id, "assistant", "portfolio overview")
            except Exception as e:
                yield f"❌ Portfolio fetch failed: {e}"

        elif intent == "risk":
            yield "🛡️ Checking risk status...\n\n"
            try:
                summary = await self.risk_manager.get_risk_summary(user_id=0, account_id=0)
                result = (
                    "*🛡️ Risk Management*\n"
                    "━━━━━━━━━━━━━━━\n"
                    f"💵 **Balance:** `${summary['account_balance']:.2f}`\n"
                    f"📊 **Equity:** `${summary['account_equity']:.2f}`\n"
                    f"📉 **Drawdown:** `{summary['current_drawdown_pct']:.2f}%`\n"
                    f"🛡️ **Max Drawdown:** `{summary['max_drawdown_limit']}%`\n"
                    f"📈 **Open:** `{summary['open_positions']}/{summary['max_positions']}`\n"
                    f"🎯 **Risk/Trade:** `{summary['risk_per_trade']}%`\n"
                    f"📊 **Daily Risk:** `{summary['daily_risk_used']:.2f}% / {summary['daily_risk_limit']}%`\n"
                    f"🧪 **Mode:** `{'DEMO' if summary['demo_mode'] else 'LIVE'}`\n"
                )
                yield result
                self.add_to_context(session_id, "assistant", "risk status")
            except Exception as e:
                yield f"❌ Risk check failed: {e}"

        elif intent == "news":
            currency = symbol or "EUR"
            yield f"📰 Fetching latest news for {currency}...\n\n"
            try:
                from forex_ai_system.news_analysis import NewsAnalyzer
                analyzer = NewsAnalyzer()
                news = await analyzer.get_latest_news(currency)
                if not news:
                    yield f"📰 No recent news for {currency}"
                    return
                result = f"📰 *Latest News: {currency}*\n━━━━━━━━━━━━━━\n\n"
                for article in news[:5]:
                    emoji = "🟢" if article.get("sentiment", 0) > 0.1 else "🔴" if article.get("sentiment", 0) < -0.1 else "⚪"
                    result += (
                        f"{emoji} **{article.get('title', 'No title')[:80]}**\n"
                        f"   Sentiment: `{article.get('sentiment_label', 'neutral')}` "
                        f"({article.get('sentiment', 0):.2f})\n\n"
                    )
                yield result
                self.add_to_context(session_id, "assistant", f"news for {currency}")
            except Exception as e:
                yield f"❌ News fetch failed: {e}"

        elif intent == "performance":
            yield "📈 Fetching performance data...\n\n"
            try:
                account = await self.data_provider.get_account_info()
                balance = account.get("balance", 0)
                profit = account.get("profit", 0)
                profit_pct = (profit / (balance - profit) * 100) if (balance - profit) > 0 else 0
                result = (
                    "*📈 Trading Performance*\n"
                    "━━━━━━━━━━━━━━━━\n"
                    f"📈 **Total P&L:** `${profit:.2f}` (`{profit_pct:.2f}%`)\n"
                    f"💰 **Balance:** `${balance:.2f}`\n"
                    f"📊 **Equity:** `${account.get('equity', 0):.2f}`\n"
                    f"📉 **Daily:** `${account.get('daily_profit', 0):.2f}`\n"
                    f"📅 **Weekly:** `${account.get('weekly_profit', 0):.2f}`\n"
                    f"📆 **Monthly:** `${account.get('monthly_profit', 0):.2f}`\n"
                    f"📊 **Win Rate:** `{account.get('win_rate', 0):.1f}%`\n"
                    f"📊 **Profit Factor:** `{account.get('profit_factor', 0):.2f}`\n"
                )
                yield result
                self.add_to_context(session_id, "assistant", "performance")
            except Exception as e:
                yield f"❌ Performance fetch failed: {e}"

        elif intent == "positions":
            yield "📊 Fetching open positions...\n\n"
            try:
                positions = await self.data_provider.get_positions()
                if not positions:
                    yield "📭 *No open positions*"
                    return
                result = f"📊 **Open Positions ({len(positions)})**\n━━━━━━━━━━━━━━\n\n"
                for p in positions:
                    emoji = "🟢" if p.get("profit", 0) >= 0 else "🔴"
                    result += (
                        f"{emoji} `#{p.get('ticket')}` {p.get('symbol')}\n"
                        f"   {p.get('type', 'N/A').upper()} "
                        f"Vol: `{p.get('volume')}` "
                        f"Entry: `{p.get('price_open', 0):.5f}`\n"
                        f"   P&L: `${p.get('profit', 0):.2f}`\n\n"
                    )
                yield result
                self.add_to_context(session_id, "assistant", "positions")
            except Exception as e:
                yield f"❌ Positions fetch failed: {e}"

        elif intent == "backtest" and symbol:
            yield f"🔄 Running backtest for **{symbol}** on **{timeframe}**...\n\n"
            try:
                end = datetime.now(UTC)
                start = end - timedelta(days=30)

                def dummy_strategy(df, params=None):
                    from forex_ai_system.indicators import TechnicalIndicatorCalculator
                    calc = TechnicalIndicatorCalculator()
                    indicators = calc.calculate_all(df)
                    if indicators.get("ema_signal") == "buy" and indicators.get("rsi", 50) < 70:
                        return {"action": "buy", "stop_loss": df["close"].iloc[-1] * 0.99,
                                "take_profit": df["close"].iloc[-1] * 1.01, "confidence": 0.6}
                    elif indicators.get("ema_signal") == "sell" and indicators.get("rsi", 50) > 30:
                        return {"action": "sell", "stop_loss": df["close"].iloc[-1] * 1.01,
                                "take_profit": df["close"].iloc[-1] * 0.99, "confidence": 0.6}
                    return {"action": "hold"}

                result = await self.backtest_engine.run(
                    strategy_func=dummy_strategy, symbol=symbol,
                    timeframe=timeframe, start_date=start, end_date=end, initial_balance=10000.0,
                )
                bt_msg = (
                    f"📊 **Backtest: {symbol}** (30d, {timeframe})\n"
                    f"━━━━━━━━━━━━━━━━━━━━━\n\n"
                    f"📊 **Performance**\n"
                    f"┣ Trades: `{result.total_trades}`\n"
                    f"┣ Win Rate: `{result.win_rate:.1%}`\n"
                    f"┣ Profit Factor: `{result.profit_factor:.2f}`\n"
                    f"┣ Net Profit: `${result.net_profit:.2f}`\n"
                    f"┣ Return: `{result.total_return_percent:.2f}%`\n"
                    f"┗ Sharpe: `{result.sharpe_ratio:.2f}`\n\n"
                    f"📉 **Risk**\n"
                    f"┣ Max DD: `{result.max_drawdown_percent:.2f}%`\n"
                    f"┣ Kelly: `{result.kelly_criterion:.2%}`\n"
                    f"┣ Avg Win: `${result.average_win:.2f}`\n"
                    f"┗ Avg Loss: `${result.average_loss:.2f}`\n"
                )
                yield bt_msg
                self.add_to_context(session_id, "assistant", f"backtest for {symbol}")
            except Exception as e:
                yield f"❌ Backtest failed: {e}"

        elif symbol and not intent == "signal":
            yield f"Let me analyze **{symbol}** for you...\n\n"
            try:
                signal = await self.signal_generator.generate_signal(symbol, timeframe)
                result = (
                    f"📊 **{symbol}** ({timeframe})\n"
                    f"━━━━━━━━━━━━\n"
                    f"🎯 **Signal:** `{signal.direction.upper()}`\n"
                    f"⚡ **Confidence:** `{signal.confidence:.0%}`\n"
                    f"🛑 **Entry/SL/TP:** `{signal.entry_price:.5f}` / "
                    f"`{signal.stop_loss:.5f}` / `{signal.take_profit:.5f}`\n"
                    f"📐 **R/R:** `1:{signal.risk_reward_ratio:.2f}`\n"
                    f"📋 {signal.reason}\n\n"
                    f"💡 Try `/analyze {symbol} 4h` for a deeper analysis"
                )
                yield result
                self.add_to_context(session_id, "assistant", f"quick analysis of {symbol}")
            except Exception as e:
                yield f"❌ Analysis failed: {e}"

        else:
            yield (
                "I'm not sure how to help with that. Here's what I can do:\n\n"
                "• **Analyze a pair** — just type a pair name like `EURUSD` or `analyze GBPUSD`\n"
                "• **Check prices** — `price BTCUSD` or `what's XAUUSD at?`\n"
                "• **Get signals** — `signal EURUSD` or `should I buy GBPUSD?`\n"
                "• **Portfolio** — `portfolio`, `positions`, `performance`\n"
                "• **Risk** — `risk`, `exposure`, `drawdown`\n"
                "• **News** — `news EUR`, `sentiment`\n\n"
                "Type **/help** for all commands, or just ask naturally!"
            )
            self.add_to_context(session_id, "assistant", "fallback/unknown")

    def _format_help(self) -> str:
        return (
            "*🤖 Forex AI Chatbot — Help*\n"
            "━━━━━━━━━━━━━━━━━━━\n\n"
            "*💬 Natural Language*\n"
            "Just type naturally:\n"
            "• `EURUSD` — quick analysis\n"
            "• `analyze GBPUSD 4h` — detailed analysis\n"
            "• `price BTCUSD` — current price\n"
            "• `signal EURUSD` — AI trading signal\n"
            "• `portfolio` — account overview\n"
            "• `risk` — risk status\n"
            "• `news EUR` — latest news\n"
            "• `positions` — open trades\n\n"
            "*⌨️ Commands*\n"
            "• `/analyze <pair> [tf]` — Full analysis\n"
            "• `/signal <pair> [tf]` — AI signal\n"
            "• `/price <pair>` — Live price\n"
            "• `/open_trade <pair>` — Open trade\n"
            "• `/close_trade <id>` — Close trade\n"
            "• `/positions` — Open positions\n"
            "• `/portfolio` — Account summary\n"
            "• `/risk [%]` — Risk management\n"
            "• `/performance` — P&L report\n"
            "• `/news <ccy>` — Market news\n"
            "• `/backtest <pair>` — Run backtest\n"
            "• `/status` — System status\n\n"
            "*📊 Supported Pairs*\n"
            "Major: EURUSD, GBPUSD, USDJPY, USDCHF, USDCAD, AUDUSD, NZDUSD\n"
            "Cross: EURGBP, EURJPY, GBPJPY, EURCHF\n"
            "Other: XAUUSD (Gold), BTCUSD (Bitcoin)\n\n"
            "*⏱ Timeframes*\n"
            "1m, 5m, 15m, 30m, 1h (default), 4h, 1d, 1w\n\n"
            "⚡ *Real-time updates enabled* — prices update automatically!"
        )
