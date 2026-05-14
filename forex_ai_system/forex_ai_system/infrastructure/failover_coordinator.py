from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from enum import Enum, StrEnum
from typing import Any

logger = logging.getLogger(__name__)


class NodeRole(StrEnum):
    PRIMARY = "PRIMARY"
    STANDBY = "STANDBY"
    EMERGENCY = "EMERGENCY"
    OBSERVER = "OBSERVER"


class NodeStatus(StrEnum):
    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    FAILING = "FAILING"
    DOWN = "DOWN"
    RECOVERING = "RECOVERING"


class FailoverAction(StrEnum):
    PROMOTE_STANDBY = "PROMOTE_STANDBY"
    ACTIVATE_EMERGENCY = "ACTIVATE_EMERGENCY"
    RESTORE_PRIMARY = "RESTORE_PRIMARY"
    HEALTH_CHECK_FAILED = "HEALTH_CHECK_FAILED"
    MANUAL_FAILOVER = "MANUAL_FAILOVER"


@dataclass
class FailoverPlan:
    plan_id: str
    target_service: str
    primary_node: str
    standby_node: str
    emergency_node: str
    action: FailoverAction
    reason: str
    health_score_before: float
    health_score_after: float = 0.0
    state_synced: bool = False
    timestamp: float = 0.0
    completed: bool = False
    duration_ms: float = 0.0

    def __post_init__(self):
        if not self.timestamp:
            self.timestamp = time.time()

    def to_dict(self) -> dict[str, Any]:
        return {k: v.value if isinstance(v, Enum) else v for k, v in asdict(self).items()}


@dataclass
class NodeRegistration:
    node_id: str
    node_type: str
    service_name: str
    role: NodeRole
    host: str
    port: int
    health_endpoint: str = "/health"
    last_heartbeat: float = 0.0
    status: NodeStatus = NodeStatus.HEALTHY
    failover_count: int = 0
    state_version: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "node_type": self.node_type,
            "service_name": self.service_name,
            "role": self.role.value,
            "host": self.host,
            "port": self.port,
            "health_endpoint": self.health_endpoint,
            "last_heartbeat": self.last_heartbeat,
            "status": self.status.value,
            "failover_count": self.failover_count,
            "state_version": self.state_version,
        }


class FailoverCoordinator:
    def __init__(
        self,
        coordinator_id: str = "failover-coordinator-0",
        heartbeat_interval: float = 10.0,
        failure_threshold: int = 3,
        recovery_check_interval: float = 30.0,
    ):
        self._coordinator_id = coordinator_id
        self._heartbeat_interval = heartbeat_interval
        self._failure_threshold = failure_threshold
        self._recovery_check_interval = recovery_check_interval
        self._running = False
        self._nodes: dict[str, NodeRegistration] = {}
        self._failover_history: list[FailoverPlan] = []
        self._heartbeat_task: asyncio.Task | None = None
        self._health_task: asyncio.Task | None = None
        self._failover_callback = None
        self._state_manager = None

    def set_failover_callback(self, callback: Callable[[FailoverPlan], Awaitable[None]]) -> None:
        self._failover_callback = callback

    def set_state_manager(self, state_manager) -> None:
        self._state_manager = state_manager

    async def start(self) -> None:
        self._running = True
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())
        self._health_task = asyncio.create_task(self._health_monitor_loop())
        logger.info("FailoverCoordinator started on %s", self._coordinator_id)

    async def stop(self) -> None:
        self._running = False
        if self._heartbeat_task:
            self._heartbeat_task.cancel()
            try:
                await self._heartbeat_task
            except asyncio.CancelledError:
                pass
        if self._health_task:
            self._health_task.cancel()
            try:
                await self._health_task
            except asyncio.CancelledError:
                pass
        logger.info("FailoverCoordinator stopped")

    def register_node(
        self,
        node_id: str,
        node_type: str,
        service_name: str,
        host: str,
        port: int,
        role: NodeRole = NodeRole.STANDBY,
        health_endpoint: str = "/health",
    ) -> NodeRegistration:
        existing = self._nodes.get(node_id)
        if existing:
            existing.role = role
            existing.host = host
            existing.port = port
            existing.status = NodeStatus.HEALTHY
            logger.info("Updated node %s (role=%s)", node_id, role.value)
            return existing

        registration = NodeRegistration(
            node_id=node_id,
            node_type=node_type,
            service_name=service_name,
            role=role,
            host=host,
            port=port,
            health_endpoint=health_endpoint,
        )
        self._nodes[node_id] = registration
        logger.info(
            "Registered node %s (type=%s, service=%s, role=%s)",
            node_id,
            node_type,
            service_name,
            role.value,
        )
        return registration

    def unregister_node(self, node_id: str) -> None:
        self._nodes.pop(node_id, None)
        logger.info("Unregistered node %s", node_id)

    def receive_heartbeat(
        self, node_id: str, status: NodeStatus | None = None, state_version: int = 0
    ) -> None:
        node = self._nodes.get(node_id)
        if node:
            node.last_heartbeat = time.time()
            if status:
                node.status = status
            if state_version > node.state_version:
                node.state_version = state_version

    def get_node(self, node_id: str) -> NodeRegistration | None:
        return self._nodes.get(node_id)

    def get_nodes_by_service(self, service_name: str) -> list[NodeRegistration]:
        return [n for n in self._nodes.values() if n.service_name == service_name]

    def get_nodes_by_role(self, role: NodeRole) -> list[NodeRegistration]:
        return [n for n in self._nodes.values() if n.role == role]

    def get_primary_node(self, service_name: str) -> NodeRegistration | None:
        for n in self._nodes.values():
            if n.service_name == service_name and n.role == NodeRole.PRIMARY:
                return n
        return None

    async def execute_failover(self, service_name: str, reason: str) -> FailoverPlan | None:
        service_nodes = self.get_nodes_by_service(service_name)
        if not service_nodes:
            logger.error("No nodes found for service %s", service_name)
            return None

        primary = next((n for n in service_nodes if n.role == NodeRole.PRIMARY), None)
        standby = next((n for n in service_nodes if n.role == NodeRole.STANDBY), None)
        emergency = next((n for n in service_nodes if n.role == NodeRole.EMERGENCY), None)

        if not primary:
            logger.warning("No primary node for service %s", service_name)
            if standby:
                return await self._promote_standby(service_name, standby, "No primary available")
            if emergency:
                return await self._activate_emergency(
                    service_name, emergency, "No primary available"
                )
            return None

        health_before = 100.0 - (primary.failover_count * 10)

        if standby and standby.status in (NodeStatus.HEALTHY, NodeStatus.DEGRADED):
            return await self._promote_standby(
                service_name, standby, reason, primary.node_id, health_before
            )

        if emergency and emergency.status != NodeStatus.DOWN:
            return await self._activate_emergency(
                service_name, emergency, reason, primary.node_id, health_before
            )

        logger.critical("No failover target available for service %s!", service_name)
        plan = FailoverPlan(
            plan_id=str(uuid.uuid4()),
            target_service=service_name,
            primary_node=primary.node_id,
            standby_node=standby.node_id if standby else "none",
            emergency_node=emergency.node_id if emergency else "none",
            action=FailoverAction.HEALTH_CHECK_FAILED,
            reason=f"No failover target: {reason}",
            health_score_before=0.0,
        )
        self._failover_history.append(plan)
        return plan

    async def _promote_standby(
        self,
        service_name: str,
        standby: NodeRegistration,
        reason: str,
        failed_primary: str = "",
        health_before: float = 100.0,
    ) -> FailoverPlan:
        start = time.time()
        logger.warning(
            "Failover: promoting %s (standby) for service %s. Reason: %s",
            standby.node_id,
            service_name,
            reason,
        )

        current_primary = self.get_primary_node(service_name)
        if current_primary and current_primary.node_id != standby.node_id:
            current_primary.role = NodeRole.STANDBY
            logger.info(
                "Demoted %s from PRIMARY to STANDBY",
                current_primary.node_id,
            )

        if self._state_manager:
            try:
                await self._state_manager.replicate_to_node(standby.node_id)
            except Exception:
                logger.warning("State replication to %s failed during failover", standby.node_id)

        old_role = standby.role
        standby.role = NodeRole.PRIMARY
        standby.failover_count += 1

        plan = FailoverPlan(
            plan_id=str(uuid.uuid4()),
            target_service=service_name,
            primary_node=failed_primary or standby.node_id,
            standby_node=standby.node_id,
            emergency_node="",
            action=FailoverAction.PROMOTE_STANDBY,
            reason=reason,
            health_score_before=health_before,
            health_score_after=80.0,
            state_synced=True,
            duration_ms=(time.time() - start) * 1000,
            completed=True,
        )
        self._failover_history.append(plan)

        if self._failover_callback:
            try:
                await self._failover_callback(plan)
            except Exception:
                logger.exception("Failover callback failed")

        logger.info(
            "Failover complete: %s (%s -> PRIMARY) in %.0fms",
            standby.node_id,
            old_role.value,
            plan.duration_ms,
        )
        return plan

    async def _activate_emergency(
        self,
        service_name: str,
        emergency: NodeRegistration,
        reason: str,
        failed_primary: str = "",
        health_before: float = 100.0,
    ) -> FailoverPlan:
        start = time.time()
        logger.warning(
            "Emergency failover: activating %s for service %s. Reason: %s",
            emergency.node_id,
            service_name,
            reason,
        )

        current_primary = self.get_primary_node(service_name)
        if current_primary and current_primary.node_id != emergency.node_id:
            current_primary.role = NodeRole.OBSERVER
            logger.info("Demoted %s from PRIMARY to OBSERVER", current_primary.node_id)

        emergency.role = NodeRole.PRIMARY
        emergency.failover_count += 1

        plan = FailoverPlan(
            plan_id=str(uuid.uuid4()),
            target_service=service_name,
            primary_node=failed_primary or emergency.node_id,
            standby_node="",
            emergency_node=emergency.node_id,
            action=FailoverAction.ACTIVATE_EMERGENCY,
            reason=reason,
            health_score_before=health_before,
            health_score_after=50.0,
            state_synced=False,
            duration_ms=(time.time() - start) * 1000,
            completed=True,
        )
        self._failover_history.append(plan)

        if self._failover_callback:
            try:
                await self._failover_callback(plan)
            except Exception:
                logger.exception("Failover callback failed")

        logger.info(
            "Emergency failover complete: %s active for %s in %.0fms",
            emergency.node_id,
            service_name,
            plan.duration_ms,
        )
        return plan

    async def attempt_recovery(self, node_id: str) -> bool:
        node = self._nodes.get(node_id)
        if not node:
            logger.warning("Cannot recover unknown node %s", node_id)
            return False

        logger.info("Attempting recovery of node %s (%s)", node_id, node.service_name)
        node.status = NodeStatus.RECOVERING

        await asyncio.sleep(5)

        if self._state_manager:
            try:
                point = await self._state_manager.restore_latest_recovery_point()
                if point:
                    logger.info(
                        "Node %s state restored from recovery point %s", node_id, point.point_id
                    )
            except Exception:
                logger.warning("State restoration failed for node %s", node_id)

        node.status = NodeStatus.HEALTHY

        plan = FailoverPlan(
            plan_id=str(uuid.uuid4()),
            target_service=node.service_name,
            primary_node=node_id,
            standby_node="",
            emergency_node="",
            action=FailoverAction.RESTORE_PRIMARY,
            reason=f"Node {node_id} recovered",
            health_score_before=30.0,
            health_score_after=80.0,
            state_synced=True,
            completed=True,
        )
        self._failover_history.append(plan)
        logger.info("Node %s recovered and restored", node_id)
        return True

    def get_failover_history(self, limit: int = 50) -> list[dict[str, Any]]:
        return [p.to_dict() for p in self._failover_history[-limit:]]

    def get_cluster_status(self) -> dict[str, Any]:
        now = time.time()
        total = len(self._nodes)
        healthy = sum(1 for n in self._nodes.values() if n.status == NodeStatus.HEALTHY)
        degraded = sum(1 for n in self._nodes.values() if n.status == NodeStatus.DEGRADED)
        down = sum(1 for n in self._nodes.values() if n.status == NodeStatus.DOWN)
        stale = sum(
            1 for n in self._nodes.values() if now - n.last_heartbeat > self._heartbeat_interval * 3
        )

        services = {}
        for node in self._nodes.values():
            if node.service_name not in services:
                services[node.service_name] = {
                    "primary": "",
                    "standby": "",
                    "emergency": "",
                    "status": "unknown",
                }
            services[node.service_name][node.role.value.lower()] = node.node_id
            services[node.service_name]["status"] = (
                "healthy" if node.status == NodeStatus.HEALTHY else "degraded"
            )

        return {
            "coordinator_id": self._coordinator_id,
            "total_nodes": total,
            "healthy": healthy,
            "degraded": degraded,
            "down": down,
            "stale": stale,
            "services": services,
            "total_failovers": len(self._failover_history),
            "last_failover": self._failover_history[-1].to_dict()
            if self._failover_history
            else None,
        }

    async def _heartbeat_loop(self) -> None:
        while self._running:
            try:
                await asyncio.sleep(self._heartbeat_interval)
            except asyncio.CancelledError:
                break

    async def _health_monitor_loop(self) -> None:
        while self._running:
            try:
                now = time.time()
                for node in list(self._nodes.values()):
                    time_since_heartbeat = now - node.last_heartbeat
                    if (
                        node.last_heartbeat > 0
                        and time_since_heartbeat
                        > self._heartbeat_interval * self._failure_threshold
                    ):
                        if node.status != NodeStatus.DOWN:
                            logger.warning(
                                "Node %s (%s) considered DOWN (%.0fs since heartbeat)",
                                node.node_id,
                                node.service_name,
                                time_since_heartbeat,
                            )
                            old_status = node.status
                            node.status = NodeStatus.DOWN

                            if old_status != NodeStatus.DOWN and node.role == NodeRole.PRIMARY:
                                await self.execute_failover(
                                    node.service_name,
                                    f"Primary {node.node_id} down ({time_since_heartbeat:.0f}s no heartbeat)",  # noqa: E501
                                )

                await asyncio.sleep(self._heartbeat_interval)
            except asyncio.CancelledError:
                break
            except Exception:
                logger.exception("Health monitor loop error")
                await asyncio.sleep(self._heartbeat_interval * 2)
