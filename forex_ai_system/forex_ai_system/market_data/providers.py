from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import UTC, datetime
from typing import Any

# ruff: noqa: N813  MetaTrader5 is conventionally imported as lowercase mt5
import numpy as np
import pandas as pd
from loguru import logger

from forex_ai_system.config import get_settings

settings = get_settings()


class BaseProvider(ABC):
    @abstractmethod
    async def get_rates(
        self, symbol: str, timeframe: str = "1h", bars: int = 100
    ) -> pd.DataFrame | None:
        ...

    @abstractmethod
    async def get_tick(self, symbol: str) -> dict[str, Any] | None:
        ...

    @abstractmethod
    async def get_account_info(self) -> dict[str, Any] | None:
        ...

    @abstractmethod
    async def get_positions(self) -> list[dict[str, Any]]:
        ...

    @abstractmethod
    async def place_order(self, **kwargs) -> dict[str, Any] | None:
        ...

    @abstractmethod
    async def close_position(self, ticket: int) -> bool:
        ...

    @abstractmethod
    async def modify_position(self, ticket: int, **kwargs) -> bool:
        ...

    async def health_check(self) -> bool:
        return True


class MT5Provider(BaseProvider):
    def __init__(self):
        self._connected = False
        self._account_info = None

    async def connect(self) -> bool:
        try:
            import MetaTrader5 as mt5
            initialized = mt5.initialize(
                path=settings.mt5_path,
                login=settings.mt5_account,
                password=settings.mt5_password,
                server=settings.mt5_server,
                timeout=settings.mt5_timeout,
            )
            if initialized:
                self._connected = True
                logger.info(f"Connected to MT5: {settings.mt5_server}")
                return True
            logger.error(f"MT5 initialization failed: {mt5.last_error()}")
            return False
        except ImportError:
            logger.warning("MetaTrader5 not installed, using simulated mode")
            return False
        except Exception as e:
            logger.error(f"MT5 connection error: {e}")
            return False

    async def disconnect(self):
        if self._connected:
            try:
                import MetaTrader5 as mt5
                mt5.shutdown()
                self._connected = False
            except Exception:
                pass

    async def get_rates(
        self, symbol: str, timeframe: str = "1h", bars: int = 100
    ) -> pd.DataFrame | None:
        tf_map = {
            "1m": 1, "5m": 5, "15m": 15, "30m": 30,
            "1h": 60, "4h": 240, "1d": 1440, "1w": 10080, "1mo": 43200,
        }

        mt5_timeframe = tf_map.get(timeframe, 60)

        try:
            import MetaTrader5 as mt5
            if not self._connected:
                await self.connect()

            rates = mt5.copy_rates_from_pos(symbol, mt5_timeframe, 0, bars)
            if rates is None or len(rates) == 0:
                return self._generate_simulated_data(symbol, timeframe, bars)

            df = pd.DataFrame(rates)
            df["timestamp"] = pd.to_datetime(df["time"], unit="s", utc=True)
            df = df.rename(columns={"tick_volume": "volume"})
            df = df[["timestamp", "open", "high", "low", "close", "volume", "spread", "real_volume"]]
            df.set_index("timestamp", inplace=True)
            return df

        except Exception as e:
            logger.warning(f"MT5 data fetch failed, using simulated: {e}")
            return self._generate_simulated_data(symbol, timeframe, bars)

    def _generate_simulated_data(
        self, symbol: str, timeframe: str, bars: int
    ) -> pd.DataFrame:
        np.random.seed(hash(f"{symbol}_{datetime.now().date()}") % 2**31)
        now = datetime.now(UTC)

        freq_map = {"1m": 1, "5m": 5, "15m": 15, "30m": 30,
                     "1h": 60, "4h": 240, "1d": 1440}
        freq_minutes = freq_map.get(timeframe, 60)

        base_price = {
            "EURUSD": 1.1050, "GBPUSD": 1.2650, "USDJPY": 149.50,
            "USDCHF": 0.8850, "USDCAD": 1.3650, "AUDUSD": 0.6550,
            "NZDUSD": 0.6050, "XAUUSD": 2350.0, "BTCUSD": 62000.0,
        }.get(symbol, 1.0000)

        timestamps = pd.date_range(
            end=now,
            periods=bars,
            freq=f"{freq_minutes}min",
        )

        returns = np.random.randn(bars) * 0.0005
        price = base_price * np.exp(np.cumsum(returns))

        df = pd.DataFrame({
            "timestamp": timestamps,
            "open": price * (1 + np.random.randn(bars) * 0.0001),
            "high": price * (1 + abs(np.random.randn(bars)) * 0.0003),
            "low": price * (1 - abs(np.random.randn(bars)) * 0.0003),
            "close": price * (1 + np.random.randn(bars) * 0.0002),
            "volume": np.random.randint(100, 10000, bars),
            "spread": np.random.uniform(1, 5, bars),
        })

        for col in ["open", "high", "low", "close"]:
            df[col] = df[col].round(5)

        df.set_index("timestamp", inplace=True)
        return df

    async def get_tick(self, symbol: str) -> dict[str, Any] | None:
        try:
            import MetaTrader5 as mt5
            tick = mt5.symbol_info_tick(symbol)
            if tick:
                return {
                    "symbol": symbol,
                    "bid": tick.bid,
                    "ask": tick.ask,
                    "spread": tick.spread,
                    "time": datetime.fromtimestamp(tick.time, tz=UTC),
                }
        except Exception:
            pass
        return {"symbol": symbol, "bid": 1.1000, "ask": 1.1002, "spread": 2, "time": datetime.now(UTC)}

    async def get_account_info(self) -> dict[str, Any] | None:
        try:
            import MetaTrader5 as mt5
            info = mt5.account_info()
            if info:
                return {
                    "login": info.login,
                    "server": info.server,
                    "balance": info.balance,
                    "equity": info.equity,
                    "margin": info.margin,
                    "free_margin": info.margin_free,
                    "margin_level": info.margin_level,
                    "profit": info.profit,
                    "currency": info.currency,
                    "leverage": info.leverage,
                    "name": info.name,
                    "daily_profit": getattr(info, "profit", 0) - getattr(info, "profit", 0),
                    "weekly_profit": 0.0,
                    "monthly_profit": 0.0,
                    "win_rate": 0.0,
                    "profit_factor": 0.0,
                    "max_drawdown": 0.0,
                }
        except Exception:
            pass
        return {
            "login": 12345678,
            "server": "Demo",
            "balance": 10000.0,
            "equity": 10000.0,
            "margin": 0.0,
            "free_margin": 10000.0,
            "margin_level": 0.0,
            "profit": 0.0,
            "currency": "USD",
            "leverage": 30,
            "name": "Demo Account",
            "daily_profit": 0.0,
            "weekly_profit": 0.0,
            "monthly_profit": 0.0,
            "win_rate": 0.0,
            "profit_factor": 0.0,
            "max_drawdown": 0.0,
        }

    async def get_positions(self) -> list[dict[str, Any]]:
        try:
            import MetaTrader5 as mt5
            positions = mt5.positions_get()
            if positions:
                return [
                    {
                        "ticket": p.ticket,
                        "symbol": p.symbol,
                        "type": "buy" if p.type == 0 else "sell",
                        "volume": p.volume,
                        "price_open": p.price_open,
                        "price_current": p.price_current,
                        "sl": p.sl,
                        "tp": p.tp,
                        "profit": p.profit,
                        "swap": p.swap,
                        "comment": p.comment,
                        "magic": p.magic,
                        "time": datetime.fromtimestamp(p.time, tz=UTC),
                    }
                    for p in positions
                ]
        except Exception:
            pass
        return []

    async def place_order(self, **kwargs) -> dict[str, Any] | None:
        try:
            import MetaTrader5 as mt5
            order_types = {"buy": 0, "sell": 1, "buy_limit": 2, "sell_limit": 3,
                           "buy_stop": 4, "sell_stop": 5}

            request = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": kwargs.get("symbol"),
                "volume": kwargs.get("volume", 0.1),
                "type": order_types.get(kwargs.get("type", "buy"), 0),
                "price": kwargs.get("price", 0),
                "sl": kwargs.get("sl", 0),
                "tp": kwargs.get("tp", 0),
                "deviation": kwargs.get("deviation", 20),
                "magic": kwargs.get("magic", 123456),
                "comment": kwargs.get("comment", "AI Signal"),
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": mt5.ORDER_FILLING_IOC,
            }

            result = mt5.order_send(request)
            if result and result.retcode == mt5.TRADE_RETCODE_DONE:
                return {
                    "ticket": result.order,
                    "price": result.price,
                    "volume": result.volume,
                    "comment": result.comment,
                }
            logger.warning(f"Order failed: {result.comment if result else 'unknown'}")
            return None

        except Exception as e:
            logger.error(f"Order placement error: {e}")
            return None

    async def close_position(self, ticket: int) -> bool:
        try:
            import MetaTrader5 as mt5
            position = mt5.positions_get(ticket=ticket)
            if not position:
                return False

            pos = position[0]
            close_type = 1 if pos.type == 0 else 0

            request = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": pos.symbol,
                "volume": pos.volume,
                "type": close_type,
                "position": ticket,
                "price": mt5.symbol_info_tick(pos.symbol).ask if close_type == 0
                else mt5.symbol_info_tick(pos.symbol).bid,
                "deviation": 20,
                "magic": 123456,
                "comment": "AI Close",
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": mt5.ORDER_FILLING_IOC,
            }

            result = mt5.order_send(request)
            return result is not None and result.retcode == mt5.TRADE_RETCODE_DONE
        except Exception:
            return False

    async def modify_position(self, ticket: int, **kwargs) -> bool:
        try:
            import MetaTrader5 as mt5
            request = {
                "action": mt5.TRADE_ACTION_SLTP,
                "position": ticket,
                "sl": kwargs.get("sl", 0),
                "tp": kwargs.get("tp", 0),
            }
            result = mt5.order_send(request)
            return result is not None and result.retcode == mt5.TRADE_RETCODE_DONE
        except Exception:
            return False

    async def health_check(self) -> bool:
        try:
            import MetaTrader5 as mt5
            return mt5.terminal_info() is not None
        except Exception:
            return False


class YFinanceProvider(BaseProvider):
    async def get_rates(
        self, symbol: str, timeframe: str = "1h", bars: int = 100
    ) -> pd.DataFrame | None:
        try:
            import yfinance as yf

            interval_map = {
                "1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m",
                "1h": "1h", "4h": "1h", "1d": "1d", "1w": "1wk",
            }
            period_map = {
                100: "1d" if timeframe == "1m" else "5d" if timeframe == "5m" else
                "1mo" if timeframe in ("15m", "30m") else "3mo",
                500: "1mo" if timeframe == "1m" else "6mo",
            }

            yf_symbol = f"{symbol}=X" if len(symbol) == 6 else symbol
            interval = interval_map.get(timeframe, "1h")
            period = period_map.get(bars, "1mo")

            ticker = yf.Ticker(yf_symbol)
            df = ticker.history(period=period, interval=interval)

            if df.empty:
                return self._generate_simulated_data(symbol, timeframe, bars)

            df = df.rename(columns={
                "Open": "open", "High": "high", "Low": "low",
                "Close": "close", "Volume": "volume",
            })
            df.index.name = "timestamp"
            return df.tail(bars)

        except Exception as e:
            logger.warning(f"YFinance fetch failed: {e}")
            return self._generate_simulated_data(symbol, timeframe, bars)

    def _generate_simulated_data(self, symbol, timeframe, bars):
        provider = MT5Provider()
        return provider._generate_simulated_data(symbol, timeframe, bars)

    async def get_tick(self, symbol: str) -> dict[str, Any] | None:
        try:
            import yfinance as yf
            yf_symbol = f"{symbol}=X" if len(symbol) == 6 else symbol
            t = yf.Ticker(yf_symbol)
            df = t.history(period="1d", interval="1m")
            if not df.empty:
                price = float(df["Close"].iloc[-1])
                return {"symbol": symbol, "bid": price, "ask": round(price + 0.0002, 5), "spread": 2, "time": datetime.now(UTC)}
        except Exception:
            pass
        return {"symbol": symbol, "bid": 1.1, "ask": 1.1002, "spread": 2, "time": datetime.now(UTC)}

    async def get_account_info(self) -> dict[str, Any] | None:
        return {"balance": 0, "equity": 0}

    async def get_positions(self) -> list[dict[str, Any]]:
        return []

    async def place_order(self, **kwargs) -> dict[str, Any] | None:
        logger.warning("YFinance does not support order placement")
        return None

    async def close_position(self, ticket: int) -> bool:
        return False

    async def modify_position(self, ticket: int, **kwargs) -> bool:
        return False


class DataProviderFactory:
    @staticmethod
    def create_provider(provider_type: str = "yfinance") -> BaseProvider:
        providers = {
            "mt5": MT5Provider,
            "yfinance": YFinanceProvider,
        }
        provider_class = providers.get(provider_type, MT5Provider)
        return provider_class()
