from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class RiskOfRuinConfig:
    win_rate: float = 0.55
    risk_per_trade_pct: float = 1.0
    reward_to_risk: float = 1.5
    max_consecutive_losses: int = 10
    account_balance: float = 10000.0
    min_balance_for_ruin: float = 5000.0
    lookback_trades: int = 100


@dataclass
class RiskOfRuinResult:
    probability_pct: float
    risk_level: str
    recommended_action: str
    max_acceptable_risk_pct: float
    survival_probability_pct: float
    expected_time_to_ruin_trades: float
    components: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "probability_pct": round(self.probability_pct, 4),
            "risk_level": self.risk_level,
            "recommended_action": self.recommended_action,
            "max_acceptable_risk_pct": round(self.max_acceptable_risk_pct, 4),
            "survival_probability_pct": round(self.survival_probability_pct, 4),
            "expected_time_to_ruin_trades": round(self.expected_time_to_ruin_trades, 2),
            "components": {k: round(v, 6) for k, v in self.components.items()},
        }


class RiskOfRuinModel:
    def __init__(self, config: RiskOfRuinConfig | None = None):
        self._config = config or RiskOfRuinConfig()
        self._trade_results: list[float] = []
        self._max_trades = config.lookback_trades if config else 100

    def record_trade(self, profit_pct: float) -> None:
        self._trade_results.append(profit_pct)
        if len(self._trade_results) > self._max_trades * 2:
            self._trade_results = self._trade_results[-self._max_trades:]

    @property
    def win_rate(self) -> float:
        if not self._trade_results:
            return self._config.win_rate
        wins = sum(1 for r in self._trade_results if r > 0)
        return wins / len(self._trade_results) if self._trade_results else self._config.win_rate

    @property
    def avg_win(self) -> float:
        wins = [r for r in self._trade_results if r > 0]
        return sum(wins) / len(wins) if wins else 0.0

    @property
    def avg_loss(self) -> float:
        losses = [r for r in self._trade_results if r < 0]
        return abs(sum(losses) / len(losses)) if losses else 0.0

    @property
    def reward_to_risk(self) -> float:
        if self.avg_loss == 0:
            return self._config.reward_to_risk
        return self.avg_win / self.avg_loss if self.avg_loss > 0 else self._config.reward_to_risk

    @property
    def consecutive_loss_probability(self) -> float:
        p_loss = 1.0 - self.win_rate
        if p_loss <= 0:
            return 0.0
        return p_loss ** self._config.max_consecutive_losses

    def compute_ruin(self, balance: float | None = None) -> RiskOfRuinResult:
        bal = balance if balance is not None else self._config.account_balance
        wr = self.win_rate
        rr = self.reward_to_risk
        risk_pct = self._config.risk_per_trade_pct / 100.0
        min_bal = self._config.min_balance_for_ruin

        p_loss = 1.0 - wr
        if p_loss <= 0 or wr >= 1.0:
            return RiskOfRuinResult(
                probability_pct=0.0,
                risk_level="NONE",
                recommended_action="No action needed",
                max_acceptable_risk_pct=self._config.risk_per_trade_pct,
                survival_probability_pct=100.0,
                expected_time_to_ruin_trades=float("inf"),
                components={"win_rate": 1.0, "p_loss": 0.0},
            )

        edge = wr * rr - p_loss
        if edge <= 0:
            base_prob = 1.0 - (edge + p_loss) / (rr + 1) if rr > 0 else 0.5
        else:
            a = (1.0 - p_loss / wr) / (1.0 + p_loss / wr * rr) if wr > 0 else 0.5
            base_prob = a ** (bal / (risk_pct * bal)) if risk_pct * bal > 0 else 0.0

        drawdown_factor = self._compute_drawdown_factor(bal, min_bal)
        cons_loss_factor = self.consecutive_loss_probability

        prob = min(100.0, base_prob * 100.0 * (1.0 + drawdown_factor) * (1.0 + cons_loss_factor))
        prob = max(0.0, prob)

        if prob > 60:
            risk_level = "CRITICAL"
            action = "Stop trading immediately"
            max_risk = 0.0
        elif prob > 40:
            risk_level = "HIGH"
            action = "Force SAFE MODE, reduce all exposure"
            max_risk = 0.25
        elif prob > 20:
            risk_level = "ELEVATED"
            action = "Reduce exposure by 50%"
            max_risk = 0.5
        elif prob > 10:
            risk_level = "MODERATE"
            action = "Reduce exposure by 25%"
            max_risk = 0.75
        else:
            risk_level = "LOW"
            action = "Normal operations"
            max_risk = 1.0

        survival = max(0.0, 100.0 - prob)
        edge_per_trade = wr * self.avg_win - p_loss * self.avg_loss if self._trade_results else 0
        expected_trades = float("inf")
        if edge_per_trade < 0 and prob > 0:
            capital_at_risk = bal - min_bal
            if capital_at_risk > 0 and abs(edge_per_trade) > 0:
                expected_trades = capital_at_risk / (abs(edge_per_trade) * bal / 100.0)

        return RiskOfRuinResult(
            probability_pct=prob,
            risk_level=risk_level,
            recommended_action=action,
            max_acceptable_risk_pct=self._config.risk_per_trade_pct * max_risk,
            survival_probability_pct=survival,
            expected_time_to_ruin_trades=expected_trades,
            components={
                "win_rate": wr,
                "p_loss": p_loss,
                "reward_to_risk": rr,
                "edge": edge,
                "drawdown_factor": drawdown_factor,
                "consecutive_loss_prob": cons_loss_factor,
                "base_ruin_probability": base_prob * 100.0,
            },
        )

    def compute_max_safe_risk(self, target_ruin_prob: float = 5.0) -> float:
        wr = self.win_rate
        rr = self.reward_to_risk
        p_loss = 1.0 - wr

        if p_loss <= 0:
            return self._config.risk_per_trade_pct

        trials = 100
        low, high = 0.01, self._config.risk_per_trade_pct
        best_risk = low

        for _ in range(trials):
            mid = (low + high) / 2.0
            test_config = RiskOfRuinConfig(
                win_rate=wr,
                risk_per_trade_pct=mid,
                reward_to_risk=rr,
                max_consecutive_losses=self._config.max_consecutive_losses,
                account_balance=self._config.account_balance,
                min_balance_for_ruin=self._config.min_balance_for_ruin,
            )
            test_model = RiskOfRuinModel(test_config)
            test_model._trade_results = list(self._trade_results)
            result = test_model.compute_ruin()

            if result.probability_pct <= target_ruin_prob:
                best_risk = mid
                low = mid
            else:
                high = mid

        return best_risk

    def _compute_drawdown_factor(self, balance: float, min_balance: float) -> float:
        if balance <= min_balance:
            return 2.0
        pct_from_min = (balance - min_balance) / min_balance
        return max(0.0, 1.0 - pct_from_min)

    def update_config(self, **kwargs: Any) -> None:
        for key, value in kwargs.items():
            if hasattr(self._config, key):
                setattr(self._config, key, value)

    def reset(self) -> None:
        self._trade_results.clear()
        logger.info("RiskOfRuinModel reset")
