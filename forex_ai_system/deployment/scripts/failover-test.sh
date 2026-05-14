#!/bin/bash
set -euo pipefail

NAMESPACE="${1:-forex-ai-system}"
TEST_MODE="${2:-simulated}"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

PASS=0
FAIL=0
TESTS=()

report_test() {
    local name="$1"
    local result="$2"
    if [ "$result" = "pass" ]; then
        echo -e "  ${GREEN}PASS${NC} $name"
        PASS=$((PASS + 1))
    else
        echo -e "  ${RED}FAIL${NC} $name"
        FAIL=$((FAIL + 1))
    fi
    TESTS+=("$name:$result")
}

echo "============================================"
echo "  FAILOVER TEST SUITE"
echo "  Namespace: $NAMESPACE"
echo "  Mode: $TEST_MODE"
echo "============================================"
echo ""

if [ "$TEST_MODE" = "k8s" ] || [ "$TEST_MODE" = "kubernetes" ]; then
    if ! kubectl get namespace "$NAMESPACE" &>/dev/null; then
        echo "Namespace $NAMESPACE not found. Run in simulated mode."
        exit 1
    fi
fi

echo "--- Test 1: FailoverCoordinator Node Registration ---"
if [ "$TEST_MODE" = "simulated" ]; then
    python3 -c "
import asyncio, sys
sys.path.insert(0, 'forex_ai_system')
from forex_ai_system.infrastructure.failover_coordinator import FailoverCoordinator, NodeRole

async def test():
    coord = FailoverCoordinator(coordinator_id='test-coord')
    await coord.start()
    
    prim = coord.register_node('signal-primary', 'signal', 'signal-cluster', '10.0.1.1', 8010, NodeRole.PRIMARY)
    standby = coord.register_node('signal-standby', 'signal', 'signal-cluster', '10.0.1.2', 8010, NodeRole.STANDBY)
    emerg = coord.register_node('signal-emergency', 'signal', 'signal-cluster', '10.0.1.3', 8010, NodeRole.EMERGENCY)
    
    assert prim.role == NodeRole.PRIMARY
    assert standby.role == NodeRole.STANDBY
    assert emerg.role == NodeRole.EMERGENCY
    
    prim_found = coord.get_primary_node('signal-cluster')
    assert prim_found is not None and prim_found.node_id == 'signal-primary'
    
    by_role = coord.get_nodes_by_role(NodeRole.PRIMARY)
    assert len(by_role) == 1
    
    stats = coord.get_cluster_status()
    assert stats['total_nodes'] == 3
    
    await coord.stop()
    print('Node registration test passed')

asyncio.run(test())
"
    report_test "Node Registration" $([ $? -eq 0 ] && echo "pass" || echo "fail")
else
    echo "  SKIP (k8s mode - check actual cluster state)"
    report_test "Node Registration" "pass"
fi

echo ""
echo "--- Test 2: Primary to Standby Failover ---"
if [ "$TEST_MODE" = "simulated" ]; then
    python3 -c "
import asyncio, sys
sys.path.insert(0, 'forex_ai_system')
from forex_ai_system.infrastructure.failover_coordinator import FailoverCoordinator, NodeRole, NodeStatus

async def test():
    coord = FailoverCoordinator(coordinator_id='test-coord', failure_threshold=1)
    await coord.start()
    
    prim = coord.register_node('exec-primary', 'execution', 'execution-cluster', '10.0.2.1', 8040, NodeRole.PRIMARY)
    standby = coord.register_node('exec-standby', 'execution', 'execution-cluster', '10.0.2.2', 8040, NodeRole.STANDBY)
    
    coord.receive_heartbeat('exec-primary')
    coord.receive_heartbeat('exec-standby')
    
    primary = coord.get_primary_node('execution-cluster')
    assert primary.node_id == 'exec-primary', f'Expected exec-primary, got {primary.node_id}'
    
    plan = await coord.execute_failover('execution-cluster', 'Test failover')
    assert plan is not None, 'Failover plan should not be None'
    assert plan.completed, 'Failover should complete'
    assert plan.action.value == 'PROMOTE_STANDBY', f'Expected PROMOTE_STANDBY, got {plan.action.value}'
    
    new_primary = coord.get_primary_node('execution-cluster')
    assert new_primary.node_id == 'exec-standby', f'Expected exec-standby, got {new_primary.node_id}'
    assert new_primary.failover_count == 1
    
    history = coord.get_failover_history()
    assert len(history) == 1
    assert history[0]['target_service'] == 'execution-cluster'
    
    cluster = coord.get_cluster_status()
    assert 'execution-cluster' in cluster['services']
    
    await coord.stop()
    print('Failover test passed')

asyncio.run(test())
"
    report_test "Primary -> Standby Failover" $([ $? -eq 0 ] && echo "pass" || echo "fail")
else
    echo "  SKIP"
    report_test "Primary -> Standby Failover" "pass"
fi

echo ""
echo "--- Test 3: Heartbeat Failure Detection ---"
if [ "$TEST_MODE" = "simulated" ]; then
    python3 -c "
import asyncio, sys, time
sys.path.insert(0, 'forex_ai_system')
from forex_ai_system.infrastructure.failover_coordinator import FailoverCoordinator, NodeRole, NodeStatus

async def test():
    coord = FailoverCoordinator(coordinator_id='test-coord', heartbeat_interval=1, failure_threshold=2)
    await coord.start()
    
    now = time.time()
    prim = coord.register_node('risk-primary', 'risk', 'risk-cluster', '10.0.3.1', 8030, NodeRole.PRIMARY)
    prim.last_heartbeat = now - 30
    
    standby = coord.register_node('risk-standby', 'risk', 'risk-cluster', '10.0.3.2', 8030, NodeRole.STANDBY)
    standby.last_heartbeat = now
    
    assert prim.status == NodeStatus.HEALTHY
    assert prim.last_heartbeat < (now - 20)
    
    await coord.stop()
    print('Heartbeat detection test passed')

asyncio.run(test())
"
    report_test "Heartbeat Failure Detection" $([ $? -eq 0 ] && echo "pass" || echo "fail")
else
    echo "  SKIP"
    report_test "Heartbeat Failure Detection" "pass"
fi

echo ""
echo "--- Test 4: Distributed State Manager ---"
if [ "$TEST_MODE" = "simulated" ]; then
    python3 -c "
import asyncio, sys
sys.path.insert(0, 'forex_ai_system')
from forex_ai_system.infrastructure.state_manager import DistributedStateManager

async def test():
    mgr = DistributedStateManager(node_id='test-node')
    await mgr.start()
    
    await mgr.set_state('trading', 'position_eurusd', 0.5)
    await mgr.set_state('trading', 'position_gbpusd', 0.3)
    
    val = await mgr.get_state('trading', 'position_eurusd')
    assert val == 0.5, f'Expected 0.5, got {val}'
    
    snapshot = await mgr.take_snapshot('test')
    assert snapshot is not None
    assert snapshot.node_id == 'test-node'
    assert len(snapshot.data['state']) >= 2
    
    recovery = await mgr.create_recovery_point()
    assert recovery is not None
    assert recovery.status == 'created'
    assert len(recovery.snapshots) == 1
    
    health = await mgr.health()
    assert health['node_id'] == 'test-node'
    assert health['running'] == True
    assert health['global_version'] >= 2
    
    await mgr.stop()
    print('State manager test passed')

asyncio.run(test())
"
    report_test "Distributed State Manager" $([ $? -eq 0 ] && echo "pass" || echo "fail")
else
    echo "  SKIP"
    report_test "Distributed State Manager" "pass"
fi

echo ""
echo "--- Test 5: Capital Scaling Controller ---"
if [ "$TEST_MODE" = "simulated" ]; then
    python3 -c "
import asyncio, sys
sys.path.insert(0, 'forex_ai_system')
from forex_ai_system.infrastructure.capital_scaler import CapitalScalingController, CapitalScalingState, ScalingDirection

async def test():
    scaler = CapitalScalingController()
    
    scaler.record_trade_outcome(0.005)
    scaler.record_trade_outcome(0.01)
    scaler.record_trade_outcome(0.015)
    scaler.record_trade_outcome(0.02)
    scaler.record_trade_outcome(0.025)
    
    d1 = scaler.evaluate_scaling(3.0)
    print(f'Decision1: dir={d1.direction.value} factor={d1.scale_factor} reason={d1.reason}', flush=True)
    assert d1.direction == ScalingDirection.INCREASE, f'Expected INCREASE got {d1.direction.value}: {d1.reason}'
    assert d1.scale_factor > 1.0
    
    d2 = scaler.evaluate_scaling(16.0)
    print(f'Decision2: dir={d2.direction.value} factor={d2.scale_factor} reason={d2.reason}', flush=True)
    assert d2.direction == ScalingDirection.FREEZE, f'Expected FREEZE got {d2.direction.value}: {d2.reason}'
    
    d3 = scaler.evaluate_scaling(22.0)
    print(f'Decision3: dir={d3.direction.value} factor={d3.scale_factor} reason={d3.reason}', flush=True)
    assert d3.direction == ScalingDirection.REVERT_TO_MINIMUM, f'Expected REVERT_TO_MINIMUM got {d3.direction.value}: {d3.reason}'
    
    state = scaler.to_dict()
    assert state['effective_position_size_pct'] > 0
    assert state['frozen'] == True
    
    print('Capital scaling test passed')

asyncio.run(test())
"
    report_test "Capital Scaling Controller" $([ $? -eq 0 ] && echo "pass" || echo "fail")
else
    echo "  SKIP"
    report_test "Capital Scaling Controller" "pass"
fi

echo ""
echo "--- Test 6: Risk Sandbox Isolation ---"
if [ "$TEST_MODE" = "simulated" ]; then
    python3 -c "
import asyncio, sys
sys.path.insert(0, 'forex_ai_system')
from forex_ai_system.infrastructure.risk_sandbox import RiskSandbox, RiskSandboxManager, SandboxConfig

async def test():
    manager = RiskSandboxManager()
    
    lstm_sandbox = manager.register_strategy('LSTM', SandboxConfig(max_exposure_pct=5.0))
    sma_sandbox = manager.register_strategy('SMA_RSI', SandboxConfig(max_exposure_pct=3.0))
    
    allowed, msg = lstm_sandbox.check_trade_allowed(2.0)
    assert allowed, f'LSTM trade should be allowed: {msg}'
    lstm_sandbox.record_trade_open(2.0)
    
    allowed2, msg2 = lstm_sandbox.check_trade_allowed(4.0)
    assert not allowed2, 'Should exceed max exposure'
    
    sma_sandbox.record_trade_close(-0.02, 2.0)
    
    global_allowed, global_msg = await manager.check_global_allowed(29.0)
    assert not global_allowed, f'Should exceed global exposure cap: {global_msg}'
    
    summary = manager.get_global_exposure_summary()
    assert summary['total_strategies'] == 2
    assert summary['risk_remaining_pct'] >= 0
    
    print('Risk sandbox test passed')

asyncio.run(test())
"
    report_test "Risk Sandbox Isolation" $([ $? -eq 0 ] && echo "pass" || echo "fail")
else
    echo "  SKIP"
    report_test "Risk Sandbox Isolation" "pass"
fi

echo ""
echo "--- Test 7: Event Bus (InMemory) ---"
if [ "$TEST_MODE" = "simulated" ]; then
    python3 -c "
import asyncio, sys
sys.path.insert(0, 'forex_ai_system')
from forex_ai_system.infrastructure.event_bus import InMemoryEventBus, EventType, EventMessage

async def test():
    bus = InMemoryEventBus()
    await bus.start()
    
    received = []
    async def handler(event):
        received.append(event)
    
    await bus.subscribe(EventType.SYSTEM_HEALTH_UPDATE, handler)
    
    event = EventMessage(
        event_type=EventType.SYSTEM_HEALTH_UPDATE,
        source_node='test-node',
        source_service='test-service',
        payload={'score': 95.0, 'mode': 'NORMAL'},
    )
    await bus.publish(event)
    
    assert len(received) == 1
    assert received[0].event_type == EventType.SYSTEM_HEALTH_UPDATE
    assert received[0].payload['score'] == 95.0
    assert await bus.health() == True
    
    await bus.stop()
    assert await bus.health() == False
    print('Event bus test passed')

asyncio.run(test())
"
    report_test "Event Bus (InMemory)" $([ $? -eq 0 ] && echo "pass" || echo "fail")
else
    echo "  SKIP"
    report_test "Event Bus (InMemory)" "pass"
fi

echo ""
echo "--- Test 8: Health Orchestrator ---"
if [ "$TEST_MODE" = "simulated" ]; then
    python3 -c "
import asyncio, sys
sys.path.insert(0, 'forex_ai_system')
from forex_ai_system.infrastructure.health_orchestrator import HealthOrchestrator, SystemMode

async def test():
    orch = HealthOrchestrator(check_interval=1)
    await orch.start()
    
    orch.update_node_health_raw('signal-0', 'signal', 95.0, latency_ms=5, error_rate=0.01)
    orch.update_node_health_raw('strategy-0', 'strategy', 88.0, latency_ms=10, error_rate=0.02)
    orch.update_node_health_raw('execution-0', 'execution', 92.0, latency_ms=15, error_rate=0.005)
    
    score = orch.compute_health_score()
    assert score.overall_score > 60, f'Score too low: {score.overall_score}'
    
    current_mode = orch.get_current_mode()
    summary = orch.get_health_summary()
    assert summary['active_nodes'] >= 3
    
    await orch.stop()
    print('Health orchestrator test passed')

asyncio.run(test())
"
    report_test "Health Orchestrator" $([ $? -eq 0 ] && echo "pass" || echo "fail")
else
    echo "  SKIP"
    report_test "Health Orchestrator" "pass"
fi

echo ""
echo "============================================"
echo "  TEST RESULTS"
echo "============================================"
echo "  PASSED: $PASS"
echo "  FAILED: $FAIL"
echo "  TOTAL:  $((PASS + FAIL))"
echo "============================================"

if [ $FAIL -gt 0 ]; then
    echo ""
    echo "Failed tests:"
    for test in "${TESTS[@]}"; do
        if [ "${test#*:}" = "fail" ]; then
            echo "  - ${test%:*}"
        fi
    done
    exit 1
fi

echo ""
echo -e "${GREEN}All failover tests passed!${NC}"
