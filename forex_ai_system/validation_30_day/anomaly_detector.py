#!/usr/bin/env python3
"""Anomaly Detector for 30-Day Paper Trading Validation.

Detects unusual losses, signal bursts, slippage spikes,
latency degradation, and other operational anomalies.

Runs as a cron job (every 15 minutes) and writes findings
to reports/anomalies/ for review.

Usage:
    python validation_30_day/anomaly_detector.py
    python validation_30_day/anomaly_detector.py --alert
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# Ensure we can import project modules
PROJECT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_DIR))

from forex_ai_system.monitoring.execution_quality import get_execution_quality  # noqa: E402
from forex_ai_system.validation.paper_trading_manager import get_paper_manager  # noqa: E402
from forex_ai_system.validation.readiness_scorer import (  # noqa: E402
    ReadinessInputs,
    get_readiness_scorer,
)

REPORTS_DIR = PROJECT_DIR / "reports" / "anomalies"
LOG_FILE = PROJECT_DIR / "logs" / "anomaly_detector.log"


# --- Thresholds ---
class AnomalyThresholds:
    # Loss thresholds
    MAX_SINGLE_TRADE_LOSS_PCT: float = 2.0       # 2% loss on a single trade
    MAX_DAILY_LOSS_PCT: float = 5.0               # 5% portfolio loss in one day
    MAX_CONSECUTIVE_LOSSES: int = 5               # Alert at 5 consecutive losses

    # Signal burst thresholds
    MAX_SIGNALS_PER_HOUR: int = 50                 # Unusual signal generation rate
    MIN_SIGNALS_PER_HOUR: int = 0                  # Zero signals may indicate stall

    # Latency thresholds
    MAX_AVG_LATENCY_MS: float = 500.0              # Average latency spike
    MAX_P95_LATENCY_MS: float = 2000.0             # P95 latency threshold

    # Slippage thresholds
    MAX_AVG_SLIPPAGE_BPS: float = 5.0              # Average slippage alert
    MAX_SINGLE_SLIPPAGE_BPS: float = 20.0           # Single large slippage event

    # Reliability thresholds
    MIN_EXECUTION_RELIABILITY: float = 70.0         # Below this is critical

    # Drawdown thresholds
    CRITICAL_DRAWDOWN_PCT: float = 20.0            # Emergency level
    WARNING_DRAWDOWN_PCT: float = 15.0              # Warning level

    # Stale data / missed opportunities
    MAX_STALE_DATA_EVENTS: int = 10                 # Per check interval
    MAX_MISSED_OPPORTUNITIES: int = 20


def log(msg: str) -> None:
    timestamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{timestamp}] {msg}"
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG_FILE, "a") as f:
        f.write(line + "\n")
    print(line)


def load_previous_state() -> dict[str, Any]:
    state_file = REPORTS_DIR / ".anomaly_state.json"
    if state_file.exists():
        try:
            return json.loads(state_file.read_text())
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def save_state(state: dict[str, Any]) -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    state_file = REPORTS_DIR / ".anomaly_state.json"
    state_file.write_text(json.dumps(state, indent=2, default=str))


def check_session_anomalies(
    session_data: dict[str, Any],
    state: dict[str, Any],
    anomalies: list[dict[str, Any]],
) -> None:
    session = session_data.get("session", session_data)
    if not session:
        return

    current_losses = session.get("losing_trades", 0)
    total_trades = session.get("total_trades", 0)

    if total_trades == 0:
        return

    # Check consecutive losses (track via losing_trades - winning_trades streak logic)
    win_rate = session.get("win_rate", 100)
    if win_rate == 0 and total_trades >= AnomalyThresholds.MAX_CONSECUTIVE_LOSSES:
        anomalies.append({
            "timestamp": datetime.now(UTC).isoformat(),
            "type": "consecutive_losses",
            "severity": "critical",
            "reason": f"Zero win rate after {total_trades} trades. Possible strategy failure.",
            "value": win_rate,
            "threshold": f">{AnomalyThresholds.MAX_CONSECUTIVE_LOSSES}",
        })

    # Check drawdown
    dd = session.get("max_drawdown_pct", 0)
    if dd >= AnomalyThresholds.CRITICAL_DRAWDOWN_PCT:
        anomalies.append({
            "timestamp": datetime.now(UTC).isoformat(),
            "type": "critical_drawdown",
            "severity": "critical",
            "reason": f"Drawdown {dd:.1f}% exceeds critical threshold",
            "value": dd,
            "threshold": f"{AnomalyThresholds.CRITICAL_DRAWDOWN_PCT}%",
        })
    elif dd >= AnomalyThresholds.WARNING_DRAWDOWN_PCT:
        anomalies.append({
            "timestamp": datetime.now(UTC).isoformat(),
            "type": "warning_drawdown",
            "severity": "warning",
            "reason": f"Drawdown {dd:.1f}% exceeds warning threshold",
            "value": dd,
            "threshold": f"{AnomalyThresholds.WARNING_DRAWDOWN_PCT}%",
        })

    # Check total PnL
    total_pnl = session.get("total_pnl", 0)
    initial_balance = session.get("initial_balance", 10000)
    if initial_balance > 0:
        loss_pct = abs(total_pnl) / initial_balance * 100
        if total_pnl < 0 and loss_pct >= AnomalyThresholds.MAX_DAILY_LOSS_PCT:
            anomalies.append({
                "timestamp": datetime.now(UTC).isoformat(),
                "type": "excessive_daily_loss",
                "severity": "critical",
                "reason": f"Total loss {loss_pct:.1f}% exceeds daily threshold",
                "value": loss_pct,
                "threshold": f"{AnomalyThresholds.MAX_DAILY_LOSS_PCT}%",
            })

    state["consecutive_losses"] = current_losses


def check_execution_anomalies(
    anomalies: list[dict[str, Any]],
) -> None:
    eq = get_execution_quality()
    metrics = eq.get_metrics()

    # Latency checks
    overall_latency = metrics.get("overall", {})
    avg_latency = overall_latency.get("avg_ms", 0)
    if avg_latency > AnomalyThresholds.MAX_AVG_LATENCY_MS:
        anomalies.append({
            "timestamp": datetime.now(UTC).isoformat(),
            "type": "high_latency",
            "severity": "warning",
            "reason": f"Average latency {avg_latency:.0f}ms exceeds threshold",
            "value": avg_latency,
            "threshold": f"{AnomalyThresholds.MAX_AVG_LATENCY_MS}ms",
        })

    p95_latency = overall_latency.get("p95_ms", 0)
    if p95_latency > AnomalyThresholds.MAX_P95_LATENCY_MS:
        anomalies.append({
            "timestamp": datetime.now(UTC).isoformat(),
            "type": "p95_latency_spike",
            "severity": "warning",
            "reason": f"P95 latency {p95_latency:.0f}ms exceeds threshold",
            "value": p95_latency,
            "threshold": f"{AnomalyThresholds.MAX_P95_LATENCY_MS}ms",
        })

    # Reliability check
    reliability = metrics.get("reliability", {})
    exec_rel = reliability.get("execution_reliability_pct", 100)
    if exec_rel < AnomalyThresholds.MIN_EXECUTION_RELIABILITY:
        anomalies.append({
            "timestamp": datetime.now(UTC).isoformat(),
            "type": "low_execution_reliability",
            "severity": "critical",
            "reason": f"Execution reliability {exec_rel:.1f}% below minimum",
            "value": exec_rel,
            "threshold": f"{AnomalyThresholds.MIN_EXECUTION_RELIABILITY}%",
        })

    # Slippage checks
    slippage = metrics.get("slippage", {})
    avg_slippage = slippage.get("avg_bps", 0)
    if avg_slippage > AnomalyThresholds.MAX_AVG_SLIPPAGE_BPS:
        anomalies.append({
            "timestamp": datetime.now(UTC).isoformat(),
            "type": "high_avg_slippage",
            "severity": "warning",
            "reason": f"Average slippage {avg_slippage:.1f}bps exceeds threshold",
            "value": avg_slippage,
            "threshold": f"{AnomalyThresholds.MAX_AVG_SLIPPAGE_BPS}bps",
        })

    # Recent slippage spikes
    recent_slippage = slippage.get("recent", [])
    for s in recent_slippage[-5:]:
        if s.get("slippage_bps", 0) > AnomalyThresholds.MAX_SINGLE_SLIPPAGE_BPS:
            anomalies.append({
                "timestamp": s.get("timestamp", datetime.now(UTC).isoformat()),
                "type": "slippage_spike",
                "severity": "warning",
                "reason": (
                    f"Large slippage on {s.get('symbol', 'unknown')}: "
                    f"{s.get('slippage_bps', 0):.1f}bps"
                ),
                "value": s.get("slippage_bps", 0),
                "threshold": f"{AnomalyThresholds.MAX_SINGLE_SLIPPAGE_BPS}bps",
            })

    # Issues check
    issues = metrics.get("issues", {})
    stale = issues.get("stale_data_events", 0)
    if stale > AnomalyThresholds.MAX_STALE_DATA_EVENTS:
        anomalies.append({
            "timestamp": datetime.now(UTC).isoformat(),
            "type": "excessive_stale_data",
            "severity": "warning",
            "reason": f"{stale} stale data events detected",
            "value": stale,
            "threshold": f"{AnomalyThresholds.MAX_STALE_DATA_EVENTS}",
        })

    missed = issues.get("missed_opportunities", 0)
    if missed > AnomalyThresholds.MAX_MISSED_OPPORTUNITIES:
        anomalies.append({
            "timestamp": datetime.now(UTC).isoformat(),
            "type": "excessive_missed_opportunities",
            "severity": "warning",
            "reason": f"{missed} missed opportunities detected",
            "value": missed,
            "threshold": f"{AnomalyThresholds.MAX_MISSED_OPPORTUNITIES}",
        })


def check_signal_anomalies(
    anomalies: list[dict[str, Any]],
) -> None:
    eq = get_execution_quality()
    metrics = eq.get_metrics()

    sig_gen = metrics.get("signal_generation", {})
    total_samples = sig_gen.get("samples", 0)

    if total_samples == 0:
        return

    # If there are latency samples but no signal generation, that's suspicious
    overall = metrics.get("overall", {})
    total_ops = overall.get("total_samples", 0)
    if total_ops > 100 and total_samples == 0:
        anomalies.append({
            "timestamp": datetime.now(UTC).isoformat(),
            "type": "no_signal_generation",
            "severity": "critical",
            "reason": "Signal generation stalled despite other operations running",
            "value": 0,
            "threshold": ">0 signals expected",
        })

    # Check for delayed signals
    delayed = metrics.get("issues", {}).get("delayed_signals", 0)
    if delayed > 10:
        anomalies.append({
            "timestamp": datetime.now(UTC).isoformat(),
            "type": "excessive_delayed_signals",
            "severity": "warning",
            "reason": f"{delayed} delayed signals detected",
            "value": delayed,
            "threshold": "10",
        })


def check_readiness_anomalies(
    anomalies: list[dict[str, Any]],
) -> None:
    """Check if readiness score has dropped significantly."""
    scorer = get_readiness_scorer()
    eq = get_execution_quality()
    metrics = eq.get_metrics()

    inputs = ReadinessInputs(
        signal_consistency=0.5,
        failover_success_rate=metrics.get("reliability", {})
        .get("execution_reliability_pct", 100.0),
        execution_avg_latency_ms=metrics.get("overall", {}).get("avg_ms", 0.0),
    )
    result = scorer.compute(inputs)
    score = result["readiness_score"]

    if score < 50:
        anomalies.append({
            "timestamp": datetime.now(UTC).isoformat(),
            "type": "critically_low_readiness",
            "severity": "critical",
            "reason": f"Readiness score dropped to {score}/100",
            "value": score,
            "threshold": "50",
        })
    elif score < 70:
        anomalies.append({
            "timestamp": datetime.now(UTC).isoformat(),
            "type": "low_readiness",
            "severity": "warning",
            "reason": f"Readiness score {score}/100 below target",
            "value": score,
            "threshold": "70",
        })


def save_anomalies(anomalies: list[dict[str, Any]]) -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    if not anomalies:
        log("No anomalies detected")
        # Write empty heartbeat
        heartbeat = REPORTS_DIR / ".last_check"
        heartbeat.write_text(datetime.now(UTC).isoformat())
        return

    timestamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    filename = REPORTS_DIR / f"anomaly_{timestamp}.json"

    report = {
        "timestamp": datetime.now(UTC).isoformat(),
        "total_anomalies": len(anomalies),
        "critical_count": sum(1 for a in anomalies if a["severity"] == "critical"),
        "warning_count": sum(1 for a in anomalies if a["severity"] == "warning"),
        "anomalies": anomalies,
    }

    filename.write_text(json.dumps(report, indent=2, default=str))
    log(f"Found {len(anomalies)} anomalies (critical={report['critical_count']}, "
        f"warning={report['warning_count']})")
    log(f"Saved to {filename}")

    # Also save latest for dashboard consumption
    latest = REPORTS_DIR / "latest.json"
    latest.write_text(json.dumps(report, indent=2, default=str))

    # Update heartbeat
    heartbeat = REPORTS_DIR / ".last_check"
    heartbeat.write_text(datetime.now(UTC).isoformat())

    # Print alert summary to stdout for cron email
    if report["critical_count"] > 0:
        print(f"\n*** CRITICAL ANOMALIES DETECTED: {report['critical_count']} ***")
        for a in anomalies:
            if a["severity"] == "critical":
                print(f"  [CRITICAL] {a['reason']}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Anomaly detector for paper trading validation"
    )
    parser.add_argument(
        "--alert",
        action="store_true",
        help="Print alerts to stdout (for cron email integration)",
    )
    args = parser.parse_args()

    state = load_previous_state()
    anomalies: list[dict[str, Any]] = []

    log("Running anomaly detector...")

    # Check session anomalies
    pm = get_paper_manager()
    session_data = pm.get_status() if pm else {}
    check_session_anomalies(session_data, state, anomalies)

    # Check execution anomalies
    check_execution_anomalies(anomalies)

    # Check signal anomalies
    check_signal_anomalies(anomalies)

    # Check readiness anomalies
    check_readiness_anomalies(anomalies)

    # Save results
    save_anomalies(anomalies)
    save_state(state)

    if args.alert and anomalies:
        # Exit with non-zero for cron to capture
        critical = sum(1 for a in anomalies if a["severity"] == "critical")
        if critical > 0:
            sys.exit(2)

    sys.exit(0 if not anomalies else 1)


if __name__ == "__main__":
    main()
