from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from loguru import logger

from forex_ai_system.config import get_settings

settings = get_settings()


class TradeAuditLogger:
    def __init__(self):
        self.log_path: Path = settings.data_dir / "trade_audit"
        self.log_path.mkdir(parents=True, exist_ok=True)
        self.current_file: Path = self.log_path / f"trades_{datetime.now(UTC).strftime('%Y%m')}.csv"
        self._init_file()

    def _init_file(self):
        if not self.current_file.exists():
            header = (
                "timestamp,symbol,direction,volume,entry_price,stop_loss,"
                "take_profit,confidence,signal_strength,market_regime,"
                "volatility_state,ml_method,ml_probability,sentiment_score,"
                "decision_reason,session,exit_price,exit_time,pnl,pips,"
                "pnl_pct,exit_reason,risk_rules_passed,correlation_risk,"
                "spread_at_entry,atr_at_entry,adx_at_entry,regime"
            )
            self.current_file.write_text(header + "\n")

    def log_entry(self, trade_data: dict[str, Any]):
        self._init_file()
        try:
            row = {
                "timestamp": datetime.now(UTC).isoformat(),
                "symbol": trade_data.get("symbol", ""),
                "direction": trade_data.get("direction", ""),
                "volume": trade_data.get("volume", 0),
                "entry_price": trade_data.get("entry_price", 0),
                "stop_loss": trade_data.get("stop_loss", 0),
                "take_profit": trade_data.get("take_profit", 0),
                "confidence": trade_data.get("confidence", 0),
                "signal_strength": trade_data.get("strength", ""),
                "market_regime": trade_data.get("market_regime", ""),
                "volatility_state": trade_data.get("volatility_state", ""),
                "ml_method": trade_data.get("ml_method", ""),
                "ml_probability": trade_data.get("ml_probability", 0),
                "sentiment_score": trade_data.get("sentiment_score", 0),
                "decision_reason": trade_data.get("reason", ""),
                "session": trade_data.get("session", ""),
                "exit_price": "",
                "exit_time": "",
                "pnl": "",
                "pips": "",
                "pnl_pct": "",
                "exit_reason": "",
                "risk_rules_passed": trade_data.get("risk_approved", False),
                "correlation_risk": trade_data.get("correlation_risk", 0),
                "spread_at_entry": trade_data.get("spread", 0),
                "atr_at_entry": trade_data.get("atr", 0),
                "adx_at_entry": trade_data.get("adx", 0),
                "regime": trade_data.get("regime", ""),
            }
            df = pd.DataFrame([row])
            df.to_csv(self.current_file, mode="a", header=False, index=False)
        except Exception as e:
            logger.error(f"Trade audit log error: {e}")

    def log_exit(self, ticket: int, exit_price: float, pnl: float, pips: float, reason: str = ""):
        try:
            df = pd.read_csv(self.current_file)
            mask = df["timestamp"] == "" if "timestamp" in df.columns else pd.Series([False] * len(df))
            if not mask.any():
                df.loc[df.index[-1], "exit_price"] = exit_price
                df.loc[df.index[-1], "exit_time"] = datetime.now(UTC).isoformat()
                df.loc[df.index[-1], "pnl"] = pnl
                df.loc[df.index[-1], "pips"] = pips
                df.loc[df.index[-1], "pnl_pct"] = (pnl / 10000) * 100 if pnl else 0
                df.loc[df.index[-1], "exit_reason"] = reason
            df.to_csv(self.current_file, index=False)
        except Exception as e:
            logger.error(f"Trade exit log error: {e}")

    def get_trade_history(self, days: int = 30) -> pd.DataFrame:
        try:
            df = pd.read_csv(self.current_file)
            cutoff = datetime.now(UTC).timestamp() - days * 86400
            df["ts"] = pd.to_datetime(df["timestamp"]).apply(lambda x: x.timestamp())
            return df[df["ts"] > cutoff].drop(columns=["ts"])
        except Exception:
            return pd.DataFrame()

    def get_statistics(self, days: int = 30) -> dict[str, Any]:
        df = self.get_trade_history(days)
        if df.empty:
            return {"error": "No trade history"}

        completed = df[df["pnl"].notna() & (df["pnl"] != "")]
        if completed.empty:
            return {"total_trades": len(df), "completed_trades": 0}

        completed["pnl"] = pd.to_numeric(completed["pnl"], errors="coerce")

        wins = completed[completed["pnl"] > 0]
        losses = completed[completed["pnl"] < 0]

        stats = {
            "total_trades": len(df),
            "completed_trades": len(completed),
            "winning_trades": len(wins),
            "losing_trades": len(losses),
            "win_rate": len(wins) / len(completed) * 100 if len(completed) > 0 else 0,
            "total_pnl": float(completed["pnl"].sum()),
            "avg_win": float(wins["pnl"].mean()) if len(wins) > 0 else 0,
            "avg_loss": float(losses["pnl"].mean()) if len(losses) > 0 else 0,
            "profit_factor": abs(wins["pnl"].sum() / losses["pnl"].sum()) if len(losses) > 0 and losses["pnl"].sum() != 0 else float("inf"),
            "largest_win": float(wins["pnl"].max()) if len(wins) > 0 else 0,
            "largest_loss": float(losses["pnl"].min()) if len(losses) > 0 else 0,
            "avg_confidence": float(completed["confidence"].mean()) if "confidence" in completed.columns else 0,
        }
        return stats

    def get_performance_by_session(self, days: int = 30) -> dict[str, Any]:
        df = self.get_trade_history(days)
        if df.empty or "session" not in df.columns:
            return {}
        completed = df[df["pnl"].notna() & (df["pnl"] != "")].copy()
        if completed.empty:
            return {}
        completed["pnl"] = pd.to_numeric(completed["pnl"], errors="coerce")
        return completed.groupby("session")["pnl"].agg(["count", "sum", "mean"]).to_dict()
