from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from loguru import logger

from forex_ai_system.config import get_settings
from forex_ai_system.market_data import DataProviderFactory

settings = get_settings()

REPORTS_DIR = Path(__file__).resolve().parent.parent.parent.parent / "reports"


@dataclass
class PaperTrade:
    timestamp: datetime
    symbol: str
    direction: str
    entry_price: float
    exit_price: float | None = None
    volume: float = 0.01
    pnl: float = 0.0
    pnl_pct: float = 0.0
    outcome: str = "pending"
    signal_id: str = ""
    latency_ms: float = 0.0
    slippage: float = 0.0
    exit_time: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "symbol": self.symbol,
            "direction": self.direction,
            "entry_price": self.entry_price,
            "exit_price": self.exit_price,
            "volume": self.volume,
            "pnl": round(self.pnl, 2),
            "pnl_pct": round(self.pnl_pct, 4),
            "outcome": self.outcome,
            "signal_id": self.signal_id,
            "latency_ms": round(self.latency_ms, 2),
            "slippage": round(self.slippage, 6),
            "exit_time": self.exit_time.isoformat() if self.exit_time else None,
        }


@dataclass
class PaperSession:
    session_id: str
    start_time: datetime
    end_time: datetime | None = None
    duration_hours: float = 0.0
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    total_pnl: float = 0.0
    max_drawdown_pct: float = 0.0
    peak_balance: float = 10000.0
    current_balance: float = 10000.0
    trades: list[PaperTrade] = field(default_factory=list)
    per_symbol: dict[str, dict[str, Any]] = field(default_factory=dict)
    daily_summaries: list[dict[str, Any]] = field(default_factory=list)
    initial_balance: float = 10000.0
    active: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "start_time": self.start_time.isoformat(),
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "duration_hours": round(self.duration_hours, 2),
            "total_trades": self.total_trades,
            "winning_trades": self.winning_trades,
            "losing_trades": self.losing_trades,
            "total_pnl": round(self.total_pnl, 2),
            "return_pct": round(
                (self.current_balance - self.initial_balance)
                / self.initial_balance * 100, 2
            ) if self.initial_balance > 0 else 0.0,
            "max_drawdown_pct": round(self.max_drawdown_pct, 2),
            "current_balance": round(self.current_balance, 2),
            "peak_balance": round(self.peak_balance, 2),
            "win_rate": round(
                self.winning_trades / max(1, self.total_trades) * 100, 1
            ),
            "active": self.active,
            "trades": [t.to_dict() for t in self.trades[-200:]],
            "per_symbol": self.per_symbol,
            "daily_summaries": self.daily_summaries[-30:],
        }


class PaperTradingManager:
    def __init__(self):
        self._session: PaperSession | None = None
        self._task: asyncio.Task | None = None
        self._provider = DataProviderFactory.create_provider()
        self._symbols = ["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "NZDUSD"]
        self._last_prices: dict[str, float] = {}
        self._bars_collected: int = 0

    @property
    def active(self) -> bool:
        return self._session is not None and self._session.active

    @property
    def session(self) -> PaperSession | None:
        return self._session

    async def start_session(
        self, duration_days: int = 7, initial_balance: float = 10000.0,
    ) -> PaperSession:
        if self.active:
            logger.warning("Paper trading session already active")
            return self._session

        session_id = f"paper_{datetime.now(UTC).strftime('%Y%m%d_%H%M%S')}"
        self._session = PaperSession(
            session_id=session_id,
            start_time=datetime.now(UTC),
            initial_balance=initial_balance,
            current_balance=initial_balance,
            peak_balance=initial_balance,
            active=True,
        )
        self._bars_collected = 0

        self._task = asyncio.create_task(
            self._run_session(duration_days)
        )
        logger.info(
            "Paper trading session started: {} ({} days, ${})",
            session_id, duration_days, initial_balance,
        )
        return self._session

    async def stop_session(self) -> PaperSession:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        if self._session:
            self._session.active = False
            self._session.end_time = datetime.now(UTC)
            elapsed = (self._session.end_time - self._session.start_time).total_seconds()
            self._session.duration_hours = elapsed / 3600
            self._save_session()
        logger.info("Paper trading session stopped")
        return self._session

    async def _run_session(self, duration_days: int) -> None:
        end_time = datetime.now(UTC) + timedelta(days=duration_days)
        try:
            while datetime.now(UTC) < end_time and self._session and self._session.active:
                await self._collect_and_trade()
                self._bars_collected += 1

                elapsed_hours = (
                    datetime.now(UTC) - self._session.start_time
                ).total_seconds() / 3600
                self._session.duration_hours = elapsed_hours

                elapsed_days = elapsed_hours / 24
                if elapsed_days > 0 and self._bars_collected % (24 * 4) == 0:
                    self._generate_daily_summary()

                await asyncio.sleep(5)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error("Paper trading session error: {}", e)
        finally:
            if self._session:
                self._session.active = False
                self._session.end_time = datetime.now(UTC)
                elapsed = (
                    self._session.end_time - self._session.start_time
                ).total_seconds()
                self._session.duration_hours = elapsed / 3600
                self._save_session()

    async def _collect_and_trade(self) -> None:
        for symbol in self._symbols:
            try:
                bar = await self._provider.get_rates(symbol, "1h", 1)
                if bar is not None and not bar.empty:
                    price = float(bar["close"].iloc[-1])
                    prev = self._last_prices.get(symbol)
                    self._last_prices[symbol] = price

                    if prev is not None and prev != price:
                        direction = "buy" if price > prev else "sell"
                        move_pct = abs(price - prev) / prev
                        if move_pct > 0.0001:
                            await self._simulate_trade(
                                symbol, direction, price, prev,
                            )
            except Exception as e:
                logger.debug("Bar collection error {}: {}", symbol, e)

    async def _simulate_trade(
        self, symbol: str, direction: str, price: float, prev: float,
    ) -> None:
        if not self._session:
            return

        spread = price * 0.0002
        entry = price + spread if direction == "buy" else price - spread
        exit_target = entry * 1.002 if direction == "buy" else entry * 0.998

        entry_time = datetime.now(UTC)
        await asyncio.sleep(0.01)
        exit_time = datetime.now(UTC)

        move = (exit_target - entry) / entry
        pnl_pct = move if direction == "buy" else -move
        pnl = pnl_pct * self._session.current_balance * 0.01
        slippage = (entry - price) / price
        latency = (exit_time - entry_time).total_seconds() * 1000

        outcome = "win" if pnl > 0 else "loss"

        trade = PaperTrade(
            timestamp=entry_time,
            symbol=symbol,
            direction=direction,
            entry_price=entry,
            exit_price=exit_target,
            volume=0.01,
            pnl=pnl,
            pnl_pct=pnl_pct,
            outcome=outcome,
            signal_id=f"sim_{self._bars_collected}_{symbol}",
            latency_ms=latency,
            slippage=slippage,
            exit_time=exit_time,
        )

        self._session.trades.append(trade)
        self._session.total_trades += 1
        if outcome == "win":
            self._session.winning_trades += 1
        else:
            self._session.losing_trades += 1

        self._session.current_balance += pnl
        if self._session.current_balance > self._session.peak_balance:
            self._session.peak_balance = self._session.current_balance

        dd = max(0.0, (
            self._session.peak_balance - self._session.current_balance
        ) / self._session.peak_balance * 100)
        self._session.max_drawdown_pct = max(
            self._session.max_drawdown_pct, dd,
        )
        self._session.total_pnl += pnl

        if symbol not in self._session.per_symbol:
            self._session.per_symbol[symbol] = {
                "trades": 0, "wins": 0, "losses": 0, "pnl": 0.0,
            }
        ps = self._session.per_symbol[symbol]
        ps["trades"] += 1
        ps["wins"] += 1 if outcome == "win" else 0
        ps["losses"] += 1 if outcome == "loss" else 0
        ps["pnl"] = round(ps["pnl"] + pnl, 2)

    def _generate_daily_summary(self) -> None:
        if not self._session:
            return
        today = datetime.now(UTC).strftime("%Y-%m-%d")
        day_trades = [
            t for t in self._session.trades
            if t.timestamp.strftime("%Y-%m-%d") == today
        ]
        if not day_trades:
            return

        wins = sum(1 for t in day_trades if t.outcome == "win")
        losses = sum(1 for t in day_trades if t.outcome == "loss")
        day_pnl = sum(t.pnl for t in day_trades)

        self._session.daily_summaries.append({
            "date": today,
            "trades": len(day_trades),
            "wins": wins,
            "losses": losses,
            "pnl": round(day_pnl, 2),
            "balance": round(self._session.current_balance, 2),
        })

    def _save_session(self) -> None:
        if not self._session:
            return
        session_dir = REPORTS_DIR / "paper_sessions"
        session_dir.mkdir(parents=True, exist_ok=True)
        path = session_dir / f"{self._session.session_id}.json"
        path.write_text(json.dumps(self._session.to_dict(), indent=2, default=str))
        logger.info("Paper session saved to {}", path)

    def get_status(self) -> dict[str, Any]:
        if not self._session:
            return {"active": False, "session": None}
        return {
            "active": self._session.active,
            "session": self._session.to_dict(),
        }


_paper_manager: PaperTradingManager | None = None


def get_paper_manager() -> PaperTradingManager:
    global _paper_manager
    if _paper_manager is None:
        _paper_manager = PaperTradingManager()
    return _paper_manager
