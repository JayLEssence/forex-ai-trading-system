from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

logger = logging.getLogger(__name__)


class CapitalBucket(StrEnum):
    CORE = "CORE"
    GROWTH = "GROWTH"
    EXPERIMENTAL = "EXPERIMENTAL"


@dataclass
class AllocationDecision:
    bucket: CapitalBucket
    allocated_pct: float
    allocated_amount: float
    max_risk_per_trade_pct: float
    max_drawdown_pct: float
    is_active: bool
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "bucket": self.bucket.value,
            "allocated_pct": round(self.allocated_pct, 4),
            "allocated_amount": round(self.allocated_amount, 2),
            "max_risk_per_trade_pct": self.max_risk_per_trade_pct,
            "max_drawdown_pct": self.max_drawdown_pct,
            "is_active": self.is_active,
            "reason": self.reason,
        }


class CapitalAllocationEngine:
    def __init__(self, total_capital: float = 10000.0):
        self._total_capital = total_capital
        self._allocation: dict[CapitalBucket, dict[str, Any]] = {
            CapitalBucket.CORE: {
                "pct": 0.70,
                "max_risk_per_trade": 1.0,
                "max_drawdown": 15.0,
                "active": True,
                "strategies": ["SMA_CROSSOVER", "AI_SIGNAL_ENGINE"],
            },
            CapitalBucket.GROWTH: {
                "pct": 0.20,
                "max_risk_per_trade": 1.5,
                "max_drawdown": 10.0,
                "active": True,
                "strategies": ["AI_SIGNAL_ENGINE", "BOLLINGER_REVERSION"],
            },
            CapitalBucket.EXPERIMENTAL: {
                "pct": 0.10,
                "max_risk_per_trade": 2.0,
                "max_drawdown": 5.0,
                "active": True,
                "strategies": ["RSI_STRATEGY"],
            },
        }
        self._overrides_active: dict[str, Any] = {}
        self._history: list[dict[str, Any]] = []

    @property
    def core_capital(self) -> float:
        return self._total_capital * self._allocation[CapitalBucket.CORE]["pct"]

    @property
    def growth_capital(self) -> float:
        return self._total_capital * self._allocation[CapitalBucket.GROWTH]["pct"]

    @property
    def experimental_capital(self) -> float:
        return self._total_capital * self._allocation[CapitalBucket.EXPERIMENTAL]["pct"]

    def get_allocation(self, bucket: CapitalBucket) -> AllocationDecision:
        cfg = self._allocation[bucket]
        return AllocationDecision(
            bucket=bucket,
            allocated_pct=cfg["pct"] * 100.0,
            allocated_amount=self._total_capital * cfg["pct"],
            max_risk_per_trade_pct=cfg["max_risk_per_trade"],
            max_drawdown_pct=cfg["max_drawdown"],
            is_active=cfg["active"],
            reason=f"Standard allocation for {bucket.value}",
        )

    def get_all_allocations(self) -> list[AllocationDecision]:
        return [self.get_allocation(b) for b in CapitalBucket]

    def set_total_capital(self, capital: float) -> None:
        self._total_capital = capital
        logger.info("Total capital updated: %.2f", capital)

    def activate_bucket(self, bucket: CapitalBucket, active: bool) -> None:
        self._allocation[bucket]["active"] = active
        logger.info("Bucket %s active=%s", bucket.value, active)

    def set_bucket_pct(self, bucket: CapitalBucket, pct: float) -> None:
        total_other = sum(
            self._allocation[b]["pct"]
            for b in CapitalBucket if b != bucket
        )
        if total_other + pct > 1.0:
            scale = (1.0 - pct) / total_other if total_other > 0 else 0
            for b in CapitalBucket:
                if b != bucket:
                    self._allocation[b]["pct"] *= scale
        self._allocation[bucket]["pct"] = pct
        self._normalize()
        logger.info("Bucket %s allocation set to %.1f%%", bucket.value, pct * 100.0)

    def apply_emergency_reduction(self, reduction_pct: float = 0.5) -> None:
        for bucket in CapitalBucket:
            current = self._allocation[bucket]["pct"]
            self._allocation[bucket]["pct"] = current * (1.0 - reduction_pct)
            self._allocation[bucket]["max_risk_per_trade"] *= 0.5
        self._normalize()
        self._overrides_active["emergency_reduction"] = {
            "timestamp": time.time(),
            "reduction_pct": reduction_pct,
        }
        logger.warning("Emergency reduction applied: %.0f%%", reduction_pct * 100.0)

    def restore_normal(self) -> None:
        self._allocation = {
            CapitalBucket.CORE: {
                "pct": 0.70, "max_risk_per_trade": 1.0, "max_drawdown": 15.0,
                "active": True, "strategies": ["SMA_CROSSOVER", "AI_SIGNAL_ENGINE"],
            },
            CapitalBucket.GROWTH: {
                "pct": 0.20, "max_risk_per_trade": 1.5, "max_drawdown": 10.0,
                "active": True, "strategies": ["AI_SIGNAL_ENGINE", "BOLLINGER_REVERSION"],
            },
            CapitalBucket.EXPERIMENTAL: {
                "pct": 0.10, "max_risk_per_trade": 2.0, "max_drawdown": 5.0,
                "active": True, "strategies": ["RSI_STRATEGY"],
            },
        }
        self._overrides_active.clear()
        logger.info("Allocation restored to normal")

    def get_bucket_for_strategy(self, strategy_name: str) -> CapitalBucket | None:
        for bucket, cfg in self._allocation.items():
            if strategy_name in cfg["strategies"]:
                return bucket
        return None

    def get_summary(self) -> dict[str, Any]:
        return {
            "total_capital": round(self._total_capital, 2),
            "core": {
                "pct": self._allocation[CapitalBucket.CORE]["pct"] * 100.0,
                "amount": round(self.core_capital, 2),
                "active": self._allocation[CapitalBucket.CORE]["active"],
                "max_risk": self._allocation[CapitalBucket.CORE]["max_risk_per_trade"],
            },
            "growth": {
                "pct": self._allocation[CapitalBucket.GROWTH]["pct"] * 100.0,
                "amount": round(self.growth_capital, 2),
                "active": self._allocation[CapitalBucket.GROWTH]["active"],
                "max_risk": self._allocation[CapitalBucket.GROWTH]["max_risk_per_trade"],
            },
            "experimental": {
                "pct": self._allocation[CapitalBucket.EXPERIMENTAL]["pct"] * 100.0,
                "amount": round(self.experimental_capital, 2),
                "active": self._allocation[CapitalBucket.EXPERIMENTAL]["active"],
                "max_risk": self._allocation[CapitalBucket.EXPERIMENTAL]["max_risk_per_trade"],
            },
            "overrides_active": bool(self._overrides_active),
        }

    def _normalize(self) -> None:
        total = sum(self._allocation[b]["pct"] for b in CapitalBucket)
        if total > 0:
            for bucket in CapitalBucket:
                self._allocation[bucket]["pct"] /= total
