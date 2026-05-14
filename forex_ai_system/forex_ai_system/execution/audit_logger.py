from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from loguru import logger

from forex_ai_system.config import get_settings

settings = get_settings()


@dataclass
class AuditEntry:
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))
    event_type: str = ""
    symbol: str = ""
    direction: str = ""
    strategy_source: str = ""
    confidence_score: float = 0.0
    edge_score: int = 0
    lot_size: float = 0.0
    entry_price: float | None = None
    slippage: float = 0.0
    broker_response: str = ""
    execution_latency_ms: float = 0.0
    risk_checks_passed: bool = True
    risk_checks_failed: list[str] = field(default_factory=list)
    ticket: int | None = None
    success: bool = False
    error: str | None = None
    broker: str = ""
    mode: str = "paper"
    previous_hash: str = ""
    hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "event_type": self.event_type,
            "symbol": self.symbol,
            "direction": self.direction,
            "strategy_source": self.strategy_source,
            "confidence_score": self.confidence_score,
            "edge_score": self.edge_score,
            "lot_size": self.lot_size,
            "entry_price": self.entry_price,
            "slippage": self.slippage,
            "broker_response": self.broker_response,
            "execution_latency_ms": self.execution_latency_ms,
            "risk_checks_passed": self.risk_checks_passed,
            "risk_checks_failed": self.risk_checks_failed,
            "ticket": self.ticket,
            "success": self.success,
            "error": self.error,
            "broker": self.broker,
            "mode": self.mode,
            "previous_hash": self.previous_hash,
            "hash": self.hash,
        }


class AuditLogger:
    def __init__(self, log_dir: str | Path | None = None):
        self._log_dir = Path(log_dir or settings.logs_dir) / "audit"
        self._log_dir.mkdir(parents=True, exist_ok=True)
        self._entries: list[AuditEntry] = []
        self._last_hash: str = self._genesis_hash()
        self._current_file: Path = self._log_dir / f"audit_{datetime.now(UTC).strftime('%Y%m')}.log"
        self._total_entries: int = 0
        self._failed_entries: int = 0

    @property
    def total_entries(self) -> int:
        return self._total_entries

    @property
    def failed_entries(self) -> int:
        return self._failed_entries

    def log(self, **kwargs: Any) -> AuditEntry:
        field_names = set(AuditEntry.__dataclass_fields__)
        entry = AuditEntry(
            previous_hash=self._last_hash,
            **{k: v for k, v in kwargs.items() if k in field_names and v is not None},
        )
        entry.hash = self._compute_hash(entry)
        self._last_hash = entry.hash
        self._entries.append(entry)
        self._total_entries += 1

        self._write_entry(entry)

        if not entry.success:
            self._failed_entries += 1
            logger.warning(
                f"Audit: failed trade | {entry.symbol} {entry.direction} | {entry.error}"
            )

        return entry

    def log_trade(
        self,
        *,
        symbol: str,
        direction: str,
        strategy_source: str,
        lot_size: float,
        entry_price: float | None = None,
        success: bool,
        ticket: int | None = None,
        slippage: float = 0.0,
        execution_latency_ms: float = 0.0,
        broker: str = "",
        mode: str = "paper",
        confidence_score: float = 0.0,
        edge_score: int = 0,
        error: str | None = None,
        risk_checks_passed: bool = True,
        risk_checks_failed: list[str] | None = None,
        broker_response: str = "",
        event_type: str = "trade",
    ) -> AuditEntry:
        return self.log(
            event_type=event_type,
            symbol=symbol,
            direction=direction,
            strategy_source=strategy_source,
            confidence_score=confidence_score,
            edge_score=edge_score,
            lot_size=lot_size,
            entry_price=entry_price,
            slippage=slippage,
            broker_response=broker_response,
            execution_latency_ms=execution_latency_ms,
            risk_checks_passed=risk_checks_passed,
            risk_checks_failed=risk_checks_failed or [],
            ticket=ticket,
            success=success,
            error=error,
            broker=broker,
            mode=mode,
        )

    def get_recent(self, limit: int = 50) -> list[dict[str, Any]]:
        return [e.to_dict() for e in self._entries[-limit:]]

    def get_chain_integrity(self) -> dict[str, Any]:
        if len(self._entries) < 2:
            return {"valid": True, "entries_checked": len(self._entries), "errors": []}
        errors: list[str] = []
        for i in range(1, len(self._entries)):
            prev = self._entries[i - 1]
            curr = self._entries[i]
            if curr.previous_hash != prev.hash:
                errors.append(
                    f"Hash chain broken at entry {i}: "
                    f"entry {i} prev_hash={curr.previous_hash[:16]}... "
                    f"!= entry {i - 1} hash={prev.hash[:16]}..."
                )
        return {
            "valid": len(errors) == 0,
            "entries_checked": len(self._entries),
            "errors": errors,
        }

    def get_stats(self) -> dict[str, Any]:
        return {
            "total_entries": self._total_entries,
            "failed_entries": self._failed_entries,
            "chain_valid": self.get_chain_integrity()["valid"],
            "last_hash": self._last_hash[:16] + "...",
            "log_file": str(self._current_file),
        }

    def _genesis_hash(self) -> str:
        return hashlib.sha256(b"forex-ai-audit-genesis-2026").hexdigest()

    def _compute_hash(self, entry: AuditEntry) -> str:
        content = json.dumps(entry.to_dict(), sort_keys=True, default=str).encode()
        return hashlib.sha256(content).hexdigest()

    def _write_entry(self, entry: AuditEntry) -> None:
        try:
            with open(self._current_file, "a") as f:
                f.write(json.dumps(entry.to_dict()) + "\n")
        except OSError as e:
            logger.error(f"Failed to write audit entry: {e}")
