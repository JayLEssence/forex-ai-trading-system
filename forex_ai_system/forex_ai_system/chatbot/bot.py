from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from loguru import logger
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from forex_ai_system.ai_engine.signal_generator import SignalGenerator
from forex_ai_system.backtesting import BacktestEngine
from forex_ai_system.config import get_settings
from forex_ai_system.market_data import DataProviderFactory
from forex_ai_system.risk_management import RiskManager
from forex_ai_system.trading_engine import TradeExecutor

settings = get_settings()


class ForexTradingBot:
    def __init__(self):
        self.application: Application | None = None
        self.signal_generator = SignalGenerator()
        self.trade_executor = TradeExecutor()
        self.risk_manager = RiskManager()
        self.data_provider = DataProviderFactory.create_provider()
        self.backtest_engine = BacktestEngine()
        self.user_sessions: dict[int, dict[str, Any]] = {}

    async def initialize(self):
        if not settings.telegram_bot_token or settings.telegram_bot_token == "your-bot-token-here":
            logger.warning("Telegram bot token not configured. Bot will not start.")
            return

        self.application = (
            ApplicationBuilder()
            .token(settings.telegram_bot_token)
            .connect_timeout(30)
            .read_timeout(30)
            .write_timeout(30)
            .build()
        )

        self._register_handlers()
        logger.info("Telegram bot initialized")

    def _register_handlers(self):
        self.application.add_handler(CommandHandler("start", self._cmd_start))
        self.application.add_handler(CommandHandler("help", self._cmd_help))
        self.application.add_handler(CommandHandler("analyze", self._cmd_analyze))
        self.application.add_handler(CommandHandler("signal", self._cmd_signal))
        self.application.add_handler(CommandHandler("risk", self._cmd_risk))
        self.application.add_handler(CommandHandler("portfolio", self._cmd_portfolio))
        self.application.add_handler(CommandHandler("open_trade", self._cmd_open_trade))
        self.application.add_handler(CommandHandler("close_trade", self._cmd_close_trade))
        self.application.add_handler(CommandHandler("backtest", self._cmd_backtest))
        self.application.add_handler(CommandHandler("news", self._cmd_news))
        self.application.add_handler(CommandHandler("status", self._cmd_status))
        self.application.add_handler(CommandHandler("account", self._cmd_account))
        self.application.add_handler(CommandHandler("performance", self._cmd_performance))
        self.application.add_handler(CommandHandler("positions", self._cmd_positions))
        self.application.add_handler(CommandHandler("price", self._cmd_price))

        self.application.add_handler(CallbackQueryHandler(self._handle_callback))
        self.application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self._handle_message))

    async def _cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        await update.message.reply_text(
            f" Welcome to *Forex AI Trading System*, {user.first_name}!\n\n"
            "I am your AI-powered forex trading assistant. I can:\n"
            "• Analyze currency pairs in real-time\n"
            "• Generate AI trading signals\n"
            "• Manage risk and positions\n"
            "• Execute trades (demo mode)\n"
            "• Run backtests\n"
            "• Monitor market news\n\n"
            "Type /help to see all available commands.\n"
            "Type /analyze EURUSD to start analyzing!\n\n"
            "⚠️ *Risk Warning*: Trading forex carries significant risk.\n"
            "This system is for educational purposes. Trade responsibly.",
            parse_mode="Markdown"
        )
        self._track_user(user.id)

    async def _cmd_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text(
            "*Forex AI Trading Bot Commands*\n\n"
            "*Analysis & Signals*\n"
            "/analyze `<pair>` - Full technical analysis\n"
            "/signal `<pair>` - AI trading signal\n"
            "/price `<pair>` - Current price\n"
            "/news `<currency>` - Latest news & sentiment\n\n"
            "*Risk Management*\n"
            "/risk `<percent>` - Set risk per trade\n"
            "/portfolio - Portfolio overview\n\n"
            "*Trading*\n"
            "/open_trade `<pair>` - Open a trade\n"
            "/close_trade `<ticket>` - Close a trade\n"
            "/positions - View open positions\n"
            "/account - Account info\n"
            "/status - System status\n"
            "/performance - Trading performance\n\n"
            "*Backtesting*\n"
            "/backtest `<pair>` - Run backtest\n\n"
            "*Supported Pairs:* EURUSD, GBPUSD, USDJPY, USDCHF,\n"
            "USDCAD, AUDUSD, NZDUSD, XAUUSD, BTCUSD\n\n"
            "💡 *Tip*: Add timeframe: `/analyze EURUSD 4h`",
            parse_mode="Markdown"
        )

    async def _cmd_analyze(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        args = context.args
        if not args:
            await update.message.reply_text("Usage: /analyze EURUSD [timeframe]\nExample: /analyze EURUSD 4h")
            return

        symbol = args[0].upper()
        timeframe = args[1] if len(args) > 1 else "1h"

        await update.message.reply_text(f"🔍 Analyzing {symbol} ({timeframe})...")

        try:
            signal = await self.signal_generator.generate_signal(symbol, timeframe)
            df = await self.data_provider.get_rates(symbol, timeframe, bars=5)

            current_price = df["close"].iloc[-1] if df is not None and not df.empty else 0

            msg = (
                f"📊 *Technical Analysis: {symbol}* ({timeframe})\n\n"
                f"💰 *Price:* `{current_price:.5f}`\n"
                f"📈 *Trend:* {signal.market_regime}\n"
                f"🌊 *Volatility:* {signal.volatility_state}\n\n"
                f"🎯 *Signal:* `{signal.direction.upper()}`\n"
                f"⚡ *Confidence:* `{signal.confidence:.0%}`\n"
                f"📊 *Strength:* `{signal.strength}`\n\n"
                f"🔹 *Entry:* `{signal.entry_price:.5f}`\n"
                f"🔹 *Stop Loss:* `{signal.stop_loss:.5f}`\n"
                f"🔹 *Take Profit:* `{signal.take_profit:.5f}`\n"
                f"📐 *R/R Ratio:* `1:{signal.risk_reward_ratio:.2f}`\n\n"
                f"📋 *Reason:* {signal.reason}\n"
            )

            if signal.ml_prediction:
                msg += f"\n🤖 *ML Prediction:* `{signal.ml_prediction:.5f}`\n"
            if signal.sentiment_score:
                msg += f"📰 *Sentiment:* `{signal.sentiment_score:.2f}`\n"

            keyboard = [
                [
                    InlineKeyboardButton("📈 Execute Trade", callback_data=f"trade_{symbol}"),
                    InlineKeyboardButton("📊 Full Report", callback_data=f"report_{symbol}_{timeframe}"),
                ],
                [InlineKeyboardButton("🔄 Refresh", callback_data=f"analyze_{symbol}_{timeframe}")],
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)

            await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=reply_markup)

        except Exception as e:
            logger.error(f"Analysis error: {e}")
            await update.message.reply_text(f"❌ Analysis failed: {str(e)}")

    async def _cmd_signal(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        args = context.args
        if not args:
            await update.message.reply_text("Usage: /signal EURUSD [timeframe]")
            return

        symbol = args[0].upper()
        timeframe = args[1] if len(args) > 1 else "1h"

        await update.message.reply_text(f"🤖 Generating AI signal for {symbol}...")

        try:
            signal = await self.signal_generator.generate_signal(symbol, timeframe)

            direction_emoji = {
                "strong_buy": "🟢", "buy": "🟢", "neutral_buy": "🟡",
                "neutral": "⚪", "neutral_sell": "🟠", "sell": "🔴", "strong_sell": "🔴",
            }

            msg = (
                f"{direction_emoji.get(signal.strength, '⚪')} *AI Trading Signal*\n\n"
                f"*Pair:* `{symbol}` ({timeframe})\n"
                f"*Direction:* `{signal.direction.upper()}`\n"
                f"*Confidence:* `{signal.confidence:.0%}`\n"
                f"*Strength:* `{signal.strength}`\n\n"
                f"*Entry:* `{signal.entry_price:.5f}`\n"
                f"*Stop Loss:* `{signal.stop_loss:.5f}`\n"
                f"*Take Profit:* `{signal.take_profit:.5f}`\n"
                f"*R/R Ratio:* `1:{signal.risk_reward_ratio:.2f}`\n\n"
                f"*Market Regime:* `{signal.market_regime}`\n"
                f"*Volatility:* `{signal.volatility_state}`\n\n"
                f"*Analysis:* {signal.reason}\n"
            )

            if signal.multi_timeframe_alignment:
                tf_lines = []
                for tf, trend in signal.multi_timeframe_alignment.items():
                    tf_emoji = "🟢" if trend == "bullish" else "🔴" if trend == "bearish" else "⚪"
                    tf_lines.append(f"{tf_emoji} `{tf}`: {trend}")
                msg += "\n*Multi-Timeframe:*\n" + "\n".join(tf_lines)

            msg += (
                f"\n\n⚠️ *Risk:* Trade at your own risk. "
                f"Recommended risk: {settings.default_risk_per_trade}%"
            )

            keyboard = [
                [InlineKeyboardButton("📈 Execute Now", callback_data=f"trade_{symbol}")],
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)

            await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=reply_markup)

        except Exception as e:
            await update.message.reply_text(f"❌ Signal generation failed: {str(e)}")

    async def _cmd_risk(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        args = context.args
        if not args:
            summary = await self.risk_manager.get_risk_summary(user_id=0, account_id=0)
            msg = (
                "*Risk Management Summary*\n\n"
                f"💵 *Balance:* `${summary['account_balance']:.2f}`\n"
                f"📊 *Equity:* `${summary['account_equity']:.2f}`\n"
                f"📉 *Drawdown:* `{summary['current_drawdown_pct']:.2f}%`\n"
                f"🛡️ *Max Drawdown:* `{summary['max_drawdown_limit']}%`\n"
                f"📈 *Open Positions:* `{summary['open_positions']}/{summary['max_positions']}`\n"
                f"🎯 *Risk per Trade:* `{summary['risk_per_trade']}%`\n"
                f"📊 *Daily Risk Used:* `{summary['daily_risk_used']:.2f}%`\n"
                f"📊 *Daily Risk Limit:* `{summary['daily_risk_limit']}%`\n"
                f"🧪 *Mode:* `{'DEMO' if summary['demo_mode'] else 'LIVE'}`\n"
            )
            await update.message.reply_text(msg, parse_mode="Markdown")
            return

        try:
            risk_pct = float(args[0].replace("%", ""))
            if risk_pct < 0.1 or risk_pct > settings.max_risk_per_trade:
                await update.message.reply_text(
                    f"❌ Risk must be between 0.1% and {settings.max_risk_per_trade}%"
                )
                return

            await update.message.reply_text(
                f"✅ Risk per trade set to `{risk_pct}%`\n\n"
                f"⚠️ Remember: Never risk more than you can afford to lose.",
                parse_mode="Markdown"
            )
        except ValueError:
            await update.message.reply_text("❌ Invalid percentage. Usage: /risk 2%")

    async def _cmd_portfolio(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        account = await self.data_provider.get_account_info()
        positions = await self.data_provider.get_positions()

        msg = (
            "*Portfolio Overview*\n\n"
            f"💵 *Balance:* `${account.get('balance', 0):.2f}`\n"
            f"📊 *Equity:* `${account.get('equity', 0):.2f}`\n"
            f"📉 *Margin:* `${account.get('margin', 0):.2f}`\n"
            f"💸 *Free Margin:* `${account.get('free_margin', 0):.2f}`\n"
            f"📈 *Profit:* `${account.get('profit', 0):.2f}`\n"
            f"⚖️ *Leverage:* `1:{account.get('leverage', 30)}`\n\n"
        )

        if positions:
            msg += "*Open Positions:*\n"
            for p in positions:
                emoji = "🟢" if p.get("profit", 0) >= 0 else "🔴"
                msg += (
                    f"{emoji} `{p.get('symbol')}` "
                    f"{'BUY' if p.get('type') == 'buy' else 'SELL'} "
                    f"Vol: `{p.get('volume')}` "
                    f"P&L: `${p.get('profit', 0):.2f}`\n"
                )
        else:
            msg += "📭 *No open positions*\n"

        await update.message.reply_text(msg, parse_mode="Markdown")

    async def _cmd_open_trade(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        args = context.args
        if not args:
            await update.message.reply_text(
                "Usage: /open_trade EURUSD [volume] [direction]\n"
                "Direction: buy/sell (default: based on AI signal)\n"
                "Example: /open_trade EURUSD 0.1 buy"
            )
            return

        symbol = args[0].upper()
        volume = float(args[1]) if len(args) > 1 else 0.1
        direction = args[2].lower() if len(args) > 2 else None

        await update.message.reply_text(f"📈 Opening trade for {symbol}...")

        try:
            signal = await self.signal_generator.generate_signal(symbol)

            trade_params = {
                "symbol": symbol,
                "direction": direction or signal.direction,
                "entry_price": signal.entry_price,
                "stop_loss": signal.stop_loss,
                "take_profit": signal.take_profit,
                "volume": volume,
                "strength": signal.strength,
            }

            result = await self.trade_executor.execute_signal(trade_params, user_id=0, account_id=0)

            if result.success:
                msg = (
                    f"✅ *Trade Executed!*\n\n"
                    f"*Symbol:* `{symbol}`\n"
                    f"*Direction:* `{trade_params['direction'].upper()}`\n"
                    f"*Volume:* `{result.volume}`\n"
                    f"*Entry:* `{result.price:.5f}`\n"
                    f"*SL:* `{trade_params['stop_loss']:.5f}`\n"
                    f"*TP:* `{trade_params['take_profit']:.5f}`\n"
                    f"*Ticket:* `{result.ticket}`\n"
                    f"*Mode:* `{'DEMO' if settings.demo_mode else 'LIVE'}`\n\n"
                    f"{'🧪 Simulated trade. Enable ALLOW_TRADING for live execution.' if settings.demo_mode else '⚠️ Live trade executed!'}"
                )
                await update.message.reply_text(msg, parse_mode="Markdown")
            else:
                await update.message.reply_text(
                    f"❌ Trade failed: {result.message}",
                    parse_mode="Markdown"
                )

        except Exception as e:
            await update.message.reply_text(f"❌ Trade execution error: {str(e)}")

    async def _cmd_close_trade(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not context.args:
            await update.message.reply_text("Usage: /close_trade <ticket_number>")
            return

        try:
            ticket = int(context.args[0])
            result = await self.trade_executor.close_trade(ticket)

            if result.success:
                await update.message.reply_text(
                    f"✅ Position `{ticket}` closed successfully.",
                    parse_mode="Markdown"
                )
            else:
                await update.message.reply_text(
                    f"❌ Failed to close position: {result.message}"
                )
        except ValueError:
            await update.message.reply_text("❌ Invalid ticket number")

    async def _cmd_backtest(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        args = context.args
        if not args:
            await update.message.reply_text(
                "Usage: /backtest EURUSD [timeframe] [days]\n"
                "Example: /backtest EURUSD 1h 30"
            )
            return

        symbol = args[0].upper()
        timeframe = args[1] if len(args) > 1 else "1h"
        days = int(args[2]) if len(args) > 2 else 30

        await update.message.reply_text(f"🔄 Running backtest for {symbol} ({timeframe}, {days} days)...")

        try:
            end = datetime.now(UTC)
            start = end - timedelta(days=days)

            def dummy_strategy(df, params=None):
                from forex_ai_system.indicators import TechnicalIndicatorCalculator
                calc = TechnicalIndicatorCalculator()
                indicators = calc.calculate_all(df)

                if indicators.get("ema_signal") == "buy" and indicators.get("rsi", 50) < 70:
                    return {
                        "action": "buy",
                        "stop_loss": df["close"].iloc[-1] * 0.99,
                        "take_profit": df["close"].iloc[-1] * 1.01,
                        "confidence": 0.6,
                    }
                elif indicators.get("ema_signal") == "sell" and indicators.get("rsi", 50) > 30:
                    return {
                        "action": "sell",
                        "stop_loss": df["close"].iloc[-1] * 1.01,
                        "take_profit": df["close"].iloc[-1] * 0.99,
                        "confidence": 0.6,
                    }
                return {"action": "hold"}

            result = await self.backtest_engine.run(
                strategy_func=dummy_strategy,
                symbol=symbol,
                timeframe=timeframe,
                start_date=start,
                end_date=end,
                initial_balance=10000.0,
            )

            msg = (
                f"📊 *Backtest Results: {symbol}*\n"
                f"📈 *Period:* {days} days ({timeframe})\n\n"
                f"📊 *Performance*\n"
                f"┣ Trades: `{result.total_trades}`\n"
                f"┣ Win Rate: `{result.win_rate:.1%}`\n"
                f"┣ Profit Factor: `{result.profit_factor:.2f}`\n"
                f"┣ Net Profit: `${result.net_profit:.2f}`\n"
                f"┣ Return: `{result.total_return_percent:.2f}%`\n"
                f"┗ Sharpe Ratio: `{result.sharpe_ratio:.2f}`\n\n"
                f"📉 *Risk Metrics*\n"
                f"┣ Max DD: `{result.max_drawdown_percent:.2f}%`\n"
                f"┣ Kelly %: `{result.kelly_criterion:.2%}`\n"
                f"┣ Avg Win: `${result.average_win:.2f}`\n"
                f"┗ Avg Loss: `${result.average_loss:.2f}`\n"
            )

            await update.message.reply_text(msg, parse_mode="Markdown")

        except Exception as e:
            await update.message.reply_text(f"❌ Backtest failed: {str(e)}")

    async def _cmd_news(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        args = context.args
        if not args:
            await update.message.reply_text("Usage: /news USD\nExample: /news EUR")
            return

        currency = args[0].upper()
        await update.message.reply_text(f"📰 Fetching news for {currency}...")

        try:
            from forex_ai_system.news_analysis import NewsAnalyzer
            analyzer = NewsAnalyzer()
            news = await analyzer.get_latest_news(currency)

            if not news or len(news) == 0:
                await update.message.reply_text(f"📰 No recent news found for {currency}")
                return

            msg = f"📰 *Latest News: {currency}*\n\n"
            for i, article in enumerate(news[:5], 1):
                sentiment_emoji = "🟢" if article.get("sentiment", 0) > 0.1 else "🔴" if article.get("sentiment", 0) < -0.1 else "⚪"
                msg += (
                    f"{i}. {sentiment_emoji} *{article.get('title', 'No title')[:80]}*\n"
                    f"   Sentiment: `{article.get('sentiment_label', 'neutral')}` "
                    f"(Score: {article.get('sentiment', 0):.2f})\n\n"
                )

            await update.message.reply_text(msg, parse_mode="Markdown")

        except Exception as e:
            await update.message.reply_text(f"❌ News fetch failed: {str(e)}")

    async def _cmd_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            mt5_status = await self.data_provider.health_check()
            account = await self.data_provider.get_account_info()
            positions = await self.data_provider.get_positions()

            msg = (
                "*System Status*\n\n"
                f"*Bot:* `🟢 Online`\n"
                f"*MT5:* `{'🟢 Connected' if mt5_status else '🔴 Disconnected'}`\n"
                f"*Mode:* `{'🧪 DEMO' if settings.demo_mode else '🔴 LIVE'}`\n"
                f"*Trading:* `{'✅ Enabled' if settings.allow_trading else '❌ Disabled'}`\n\n"
                f"*Account:* `{account.get('login', 'N/A')}`\n"
                f"*Server:* `{account.get('server', 'N/A')}`\n"
                f"*Balance:* `${account.get('balance', 0):.2f}`\n"
                f"*Open Positions:* `{len(positions)}`\n\n"
                f"*Version:* `{settings.app_version}`\n"
                f"*Environment:* `{settings.environment.value}`\n"
                f"*Uptime:* Calculating...\n"
            )

            await update.message.reply_text(msg, parse_mode="Markdown")

        except Exception as e:
            await update.message.reply_text(f"❌ Status check failed: {str(e)}")

    async def _cmd_account(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        account = await self.data_provider.get_account_info()

        msg = (
            "*Account Information*\n\n"
            f"👤 *Name:* `{account.get('name', 'N/A')}`\n"
            f"🆔 *Login:* `{account.get('login', 'N/A')}`\n"
            f"🏦 *Server:* `{account.get('server', 'N/A')}`\n"
            f"💰 *Currency:* `{account.get('currency', 'USD')}`\n"
            f"⚖️ *Leverage:* `1:{account.get('leverage', 30)}`\n\n"
            f"💵 *Balance:* `${account.get('balance', 0):.2f}`\n"
            f"📊 *Equity:* `${account.get('equity', 0):.2f}`\n"
            f"📉 *Margin:* `${account.get('margin', 0):.2f}`\n"
            f"💸 *Free Margin:* `${account.get('free_margin', 0):.2f}`\n"
            f"📈 *Profit:* `${account.get('profit', 0):.2f}`\n\n"
            f"🧪 *Mode:* `{'DEMO' if settings.demo_mode else 'LIVE'}`\n"
            f"🔒 *Trading:* `{'ENABLED' if settings.allow_trading else 'DISABLED'}`\n"
        )

        await update.message.reply_text(msg, parse_mode="Markdown")

    async def _cmd_performance(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        account = await self.data_provider.get_account_info()

        balance = account.get("balance", 0)
        profit = account.get("profit", 0)
        profit_pct = (profit / (balance - profit) * 100) if (balance - profit) > 0 else 0

        msg = (
            "*Trading Performance*\n\n"
            f"📈 *Total Profit:* `${profit:.2f}` (`{profit_pct:.2f}%`)\n"
            f"💰 *Balance:* `${balance:.2f}`\n"
            f"📊 *Equity:* `${account.get('equity', 0):.2f}`\n"
            f"📉 *Daily P&L:* `${account.get('daily_profit', 0):.2f}`\n"
            f"📅 *Weekly P&L:* `${account.get('weekly_profit', 0):.2f}`\n"
            f"📆 *Monthly P&L:* `${account.get('monthly_profit', 0):.2f}`\n"
            f"📊 *Win Rate:* `{account.get('win_rate', 0):.1f}%`\n"
            f"📊 *Profit Factor:* `{account.get('profit_factor', 0):.2f}`\n"
            f"📉 *Max Drawdown:* `{account.get('max_drawdown', 0):.2f}%`\n"
        )

        await update.message.reply_text(msg, parse_mode="Markdown")

    async def _cmd_positions(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        positions = await self.data_provider.get_positions()

        if not positions:
            await update.message.reply_text("📭 *No open positions*", parse_mode="Markdown")
            return

        msg = f"📊 *Open Positions ({len(positions)})*\n\n"
        for p in positions:
            emoji = "🟢" if p.get("profit", 0) >= 0 else "🔴"
            msg += (
                f"{emoji} `#{p.get('ticket')}` {p.get('symbol')}\n"
                f"   {p.get('type', 'N/A').upper()} "
                f"Vol: `{p.get('volume')}` "
                f"Entry: `{p.get('price_open', 0):.5f}`\n"
                f"   P&L: `${p.get('profit', 0):.2f}`\n\n"
            )

        await update.message.reply_text(msg, parse_mode="Markdown")

    async def _cmd_price(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not context.args:
            await update.message.reply_text("Usage: /price EURUSD")
            return

        symbol = context.args[0].upper()

        try:
            df = await self.data_provider.get_rates(symbol, "1m", bars=2)
            if df is None or df.empty:
                await update.message.reply_text(f"❌ No data for {symbol}")
                return

            current = df["close"].iloc[-1]
            change = df["close"].iloc[-1] - df["close"].iloc[-2] if len(df) > 1 else 0
            change_pct = (change / df["close"].iloc[-2] * 100) if len(df) > 1 else 0
            emoji = "🟢" if change >= 0 else "🔴"

            msg = (
                f"{emoji} *{symbol}*\n"
                f"💰 Price: `{current:.5f}`\n"
                f"📊 Change: `{change:.5f}` (`{change_pct:.3f}%`)\n"
                f"📈 High: `{df['high'].iloc[-1]:.5f}`\n"
                f"📉 Low: `{df['low'].iloc[-1]:.5f}`\n"
            )

            await update.message.reply_text(msg, parse_mode="Markdown")

        except Exception as e:
            await update.message.reply_text(f"❌ Price fetch failed: {str(e)}")

    async def _handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()

        data = query.data
        parts = data.split("_")

        if parts[0] == "trade" and len(parts) > 1:
            symbol = parts[1]
            await query.edit_message_text(f"📈 Opening trade for {symbol}...\nUse /open_trade {symbol}")

        elif parts[0] == "analyze" and len(parts) > 2:
            symbol = parts[1]
            timeframe = parts[2]
            context.args = [symbol, timeframe]
            await self._cmd_analyze(update, context)

    async def _handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        text = update.message.text.strip().upper()

        if text in ["EURUSD", "GBPUSD", "USDJPY", "USDCHF", "USDCAD",
                     "AUDUSD", "NZDUSD", "EURGBP", "EURJPY", "XAUUSD"]:
            context.args = [text]
            await self._cmd_analyze(update, context)
            return

        if text.startswith("ANALYZE"):
            parts = text.split()
            context.args = parts[1:] if len(parts) > 1 else ["EURUSD"]
            await self._cmd_analyze(update, context)
            return

        await update.message.reply_text(
            "I'm not sure how to respond to that.\n"
            "Try /help to see available commands, or just type a pair like EURUSD."
        )

    def _track_user(self, user_id: int):
        if user_id not in self.user_sessions:
            self.user_sessions[user_id] = {
                "first_seen": datetime.now(UTC),
                "message_count": 0,
            }
        self.user_sessions[user_id]["message_count"] += 1

    async def start_polling(self):
        if self.application:
            logger.info("Starting Telegram bot polling...")
            await self.application.run_polling(allowed_updates=Update.ALL_TYPES)

    async def set_webhook(self, url: str):
        if self.application:
            await self.application.bot.set_webhook(url=url)
            logger.info(f"Webhook set to {url}")

    async def stop(self):
        if self.application:
            await self.application.stop()
            logger.info("Telegram bot stopped")
