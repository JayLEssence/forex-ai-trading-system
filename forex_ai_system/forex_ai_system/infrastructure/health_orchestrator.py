from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from enum import Enum, StrEnum
from typing import Any

logger = logging.getLogger(__name__)


class SystemMode(StrEnum):
    NORMAL = "NORMAL"
    CAUTIOUS = "CAUTIOUS"
    REDUCED = "REDUCED"
    SAFE_MODE = "SAFE_MODE"
    EMERGENCY = "EMERGENCY"


class HealthThreshold(float, Enum):
    EXCELLENT = 90.0
    GOOD = 70.0
    DEGRADED = 50.0
    CRITICAL = 30.0


@dataclass
class NodeHealthReport:
    node_id: str
    node_type: str
    status: str
    score: float
    latency_ms: float
    error_rate: float
    memory_pct: float
    cpu_pct: float
    uptime_seconds: float
    last_seen: float
    component_scores: dict[str, float] = field(default_factory=dict)
    active_alerts: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> NodeHealthReport:
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class SystemHealthScore:
    overall_score: float
    mode: SystemMode
    node_reports: list[NodeHealthReport]
    component_scores: dict[str, float]
    weighted_breakdown: dict[str, float]
    timestamp: float
    latency_p95_ms: float = 0.0
    execution_success_rate: float = 100.0
    signal_accuracy_drift: float = 0.0
    active_risk_exposure: float = 0.0


class HealthOrchestrator:
    def __init__(
        self,
        node_id: str = "orchestrator-0",
        check_interval: float = 15.0,
        health_score_window: int = 60,
        node_timeout_seconds: float = 30.0,
    ):
        self._node_id = node_id
        self._check_interval = check_interval
        self._health_score_window = health_score_window
        self._node_timeout = node_timeout_seconds
        self._running = False
        self._node_health: dict[str, NodeHealthReport] = {}
        self._history: list[SystemHealthScore] = []
        self._check_task: asyncio.Task | None = None
        self._mode_change_callback = None

        self._weight_config: dict[str, float] = {
            "service_availability": 0.20,
            "broker_latency": 0.15,
            "error_rate": 0.15,
            "execution_latency": 0.15,
            "memory_usage": 0.10,
            "cpu_usage": 0.10,
            "data_freshness": 0.10,
            "signal_delay": 0.05,
        }

    def set_mode_change_callback(self, callback) -> None:
        self._mode_change_callback = callback

    async def start(self) -> None:
        self._running = True
        self._check_task = asyncio.create_task(self._health_loop())
        logger.info("HealthOrchestrator started (interval=%ds)", self._check_interval)

    async def stop(self) -> None:
        self._running = False
        if self._check_task:
            self._check_task.cancel()
            try:
                await self._check_task
            except asyncio.CancelledError:
                pass
        logger.info("HealthOrchestrator stopped")

    def register_node(self, node_id: str, node_type: str) -> None:
        if node_id not in self._node_health:
            report = NodeHealthReport(
                node_id=node_id,
                node_type=node_type,
                status="unknown",
                score=100.0,
                latency_ms=0.0,
                error_rate=0.0,
                memory_pct=0.0,
                cpu_pct=0.0,
                uptime_seconds=0.0,
                last_seen=time.time(),
            )
            self._node_health[node_id] = report
            logger.info("Registered node %s (type=%s)", node_id, node_type)

    def unregister_node(self, node_id: str) -> None:
        self._node_health.pop(node_id, None)
        logger.info("Unregistered node %s", node_id)

    def update_node_health(self, report: NodeHealthReport) -> None:
        report.last_seen = time.time()
        self._node_health[report.node_id] = report

    def update_node_health_raw(
        self,
        node_id: str,
        node_type: str,
        score: float,
        latency_ms: float = 0.0,
        error_rate: float = 0.0,
        memory_pct: float = 0.0,
        cpu_pct: float = 0.0,
        uptime_seconds: float = 0.0,
        component_scores: dict[str, float] | None = None,
        active_alerts: list[str] | None = None,
    ) -> None:
        status = "healthy" if score >= 70 else "degraded" if score >= 30 else "critical"
        report = NodeHealthReport(
            node_id=node_id,
            node_type=node_type,
            status=status,
            score=score,
            latency_ms=latency_ms,
            error_rate=error_rate,
            memory_pct=memory_pct,
            cpu_pct=cpu_pct,
            uptime_seconds=uptime_seconds,
            last_seen=time.time(),
            component_scores=component_scores or {},
            active_alerts=active_alerts or [],
        )
        self._node_health[node_id] = report

    def get_node_report(self, node_id: str) -> NodeHealthReport | None:
        return self._node_health.get(node_id)

    def get_all_reports(self) -> list[NodeHealthReport]:
        return [
            r
            for r in self._node_health.values()
            if (time.time() - r.last_seen) < self._node_timeout
        ]

    def get_stale_nodes(self) -> list[str]:
        now = time.time()
        return [
            nid for nid, r in self._node_health.items() if (now - r.last_seen) >= self._node_timeout
        ]

    def compute_health_score(self) -> SystemHealthScore:
        active_nodes = self.get_all_reports()
        stale = self.get_stale_nodes()

        if not active_nodes and not self._node_health:
            return SystemHealthScore(
                overall_score=0.0,
                mode=SystemMode.EMERGENCY,
                node_reports=[],
                component_scores={},
                weighted_breakdown={},
                timestamp=time.time(),
            )

        if stale:
            for nid in stale:
                logger.warning(
                    "Stale node detected (no report for >%ds): %s", self._node_timeout, nid
                )

        component_totals: dict[str, float] = {
            "service_availability": 0.0,
            "broker_latency": 0.0,
            "error_rate": 0.0,
            "execution_latency": 0.0,
            "memory_usage": 0.0,
            "cpu_usage": 0.0,
            "data_freshness": 0.0,
            "signal_delay": 0.0,
        }

        for report in active_nodes:
            component_totals["service_availability"] += report.score
            latency_score = max(0, 100 - (report.latency_ms / 10))
            component_totals["broker_latency"] += latency_score
            error_score = max(0, 100 - (report.error_rate * 100))
            component_totals["error_rate"] += error_score
            mem_score = max(0, 100 - report.memory_pct)
            component_totals["memory_usage"] += mem_score
            cpu_score = max(0, 100 - report.cpu_pct)
            component_totals["cpu_usage"] += cpu_score

        num_nodes = len(active_nodes) if active_nodes else 1

        component_scores = {key: round(val / num_nodes, 2) for key, val in component_totals.items()}

        weighted_breakdown = {
            key: round(val * self._weight_config.get(key, 0.1), 2)
            for key, val in component_scores.items()
        }

        overall = round(sum(weighted_breakdown.values()), 2)
        overall = max(0, min(100, overall))

        mode = self._determine_mode(overall)

        score = SystemHealthScore(
            overall_score=overall,
            mode=mode,
            node_reports=active_nodes,
            component_scores=component_scores,
            weighted_breakdown=weighted_breakdown,
            timestamp=time.time(),
            execution_success_rate=self._estimate_execution_success_rate(active_nodes),
        )

        self._history.append(score)
        if len(self._history) > self._health_score_window:
            self._history.pop(0)

        return score

    def get_current_mode(self) -> SystemMode:
        if not self._history:
            return SystemMode.NORMAL
        return self._history[-1].mode

    def get_current_score(self) -> float:
        if not self._history:
            return 100.0
        return self._history[-1].overall_score

    def get_mode_history(self) -> list[dict[str, Any]]:
        return [
            {
                "score": h.overall_score,
                "mode": h.mode.value,
                "timestamp": h.timestamp,
            }
            for h in self._history[-100:]
        ]

    def get_health_summary(self) -> dict[str, Any]:
        score = self.compute_health_score()
        return {
            "overall_score": score.overall_score,
            "mode": score.mode.value,
            "active_nodes": len(score.node_reports),
            "stale_nodes": self.get_stale_nodes(),
            "component_scores": score.component_scores,
            "weighted_breakdown": score.weighted_breakdown,
            "execution_success_rate": score.execution_success_rate,
            "latency_p95_ms": score.latency_p95_ms,
            "signal_accuracy_drift": score.signal_accuracy_drift,
            "active_risk_exposure": score.active_risk_exposure,
            "timestamp": score.timestamp,
        }

    def _determine_mode(self, score: float) -> SystemMode:
        if score >= HealthThreshold.EXCELLENT:
            return SystemMode.NORMAL
        if score >= HealthThreshold.GOOD:
            return SystemMode.CAUTIOUS
        if score >= HealthThreshold.DEGRADED:
            return SystemMode.REDUCED
        if score >= HealthThreshold.CRITICAL:
            return SystemMode.SAFE_MODE
        return SystemMode.EMERGENCY

    def _estimate_execution_success_rate(self, reports: list[NodeHealthReport]) -> float:
        if not reports:
            return 100.0
        rates = [r.score / 100.0 for r in reports if r.node_type in ("execution", "broker")]
        if not rates:
            return 100.0
        return round((sum(rates) / len(rates)) * 100, 2)

    async def _health_loop(self) -> None:
        previous_mode: SystemMode | None = None
        while self._running:
            try:
                score = self.compute_health_score()

                if self._mode_change_callback and score.mode != previous_mode:
                    try:
                        await self._mode_change_callback(
                            previous_mode, score.mode, score.overall_score
                        )
                    except Exception:
                        logger.exception("Mode change callback failed")
                    previous_mode = score.mode

                logger.debug(
                    "Health score: %.1f, mode: %s, nodes: %d",
                    score.overall_score,
                    score.mode.value,
                    len(score.node_reports),
                )

                await asyncio.sleep(self._check_interval)
            except asyncio.CancelledError:
                break
            except Exception:
                logger.exception("Health check loop error")
                await asyncio.sleep(self._check_interval * 2)
