# 30-Day Paper Trading Validation Plan

## Objective

Run the Forex AI Trading System in continuous paper-trading mode for 30 calendar days to collect operational evidence, measure system readiness, and make a data-driven GO / HOLD / NO-GO decision before any live-money deployment.

**No new models, no new strategies, no architectural changes.** This is a validation exercise for the existing system as-is.

---

## Scope

### What We Are Validating

| Area | What We Measure | Passing Criteria |
|------|----------------|------------------|
| **Paper Trading Engine** | Continuous session execution, trade simulation accuracy, P&L tracking | Session runs 30 days without crash; trades recorded with valid entry/exit/slippage |
| **Readiness Scoring** | Composite readiness from execution quality, drawdown, latency, signal consistency | Score consistently >= 70/100 by week 3 |
| **Go/No-Go Decision** | Multi-factor decision combining readiness, drawdown, reliability, losses, system health | GO or HOLD by day 30 (not NO-GO) |
| **Execution Quality** | Latency (p50/p95/p99), slippage, missed opportunities, stale data | Avg latency < 200ms; reliability >= 95%; slippage < 2bps avg |
| **Daily Reporting** | Auto-generated daily validation reports with trade summary, failure analysis | Reports generated every day; data is internally consistent |
| **Anomaly Detection** | Detection of unusual losses, signal bursts, latency spikes | Anomalies detected within 15 minutes; false positive rate < 20% |
| **Supervisor Resilience** | Auto-restart on crash; session resume | Recovery within 60 seconds; zero data loss on restart |
| **System Stability** | Memory, CPU, disk usage over 30 days | No OOM; disk usage < 80%; CPU < 70% sustained |

### What We Are NOT Validating

- ML model accuracy (models are frozen)
- Strategy profitability (strategies are unchanged)
- Live broker connectivity (paper mode only)
- Multi-node scalability (single-node validation)
- New feature performance (no new features added)

---

## Timeline

### Week 1: Baseline & Stabilization

| Day | Activity | Verification |
|-----|----------|-------------|
| 1 | Launch system. Start paper session ($10,000). Install crontabs. | All services healthy; paper session active |
| 2 | Verify daily report generated. Check readiness score. | Report exists; score baseline recorded |
| 3 | Monitor anomaly detector. Tune thresholds if needed. | No false positives; all alerts valid |
| 4 | Check log rotation and disk usage. | Logs rotating properly; disk < 50% |
| 5 | Review first 5 days of trades. Check win rate. | Trade data consistent; win rate recorded |
| 6 | Validate supervisor resilience (manual crash test). | Recovery < 60s; no data loss |
| 7 | Generate week 1 summary. Review readiness trend. | Weekly report complete; score stable |

**Week 1 GOAL:** System runs stable for 7 continuous days with valid data.

### Week 2: Data Collection & Early Analysis

| Day | Activity | Verification |
|-----|----------|-------------|
| 8 | Review daily reports for consistency. | Reports consistent; no gaps |
| 9 | Check execution quality metrics (latency, slippage). | Latency < 200ms avg; slippage < 2bps avg |
| 10 | Analyze top failure reasons from reports. | Failure analysis data available |
| 11 | Check anomaly log for the period. | Anomalies identified and reviewed |
| 12 | Session should have 50+ trades by now. | Trade volume adequate for analysis |
| 13 | Review drawdown trend. | Max drawdown recorded and understood |
| 14 | Generate week 2 summary. Compare vs week 1. | Trend direction established |

**Week 2 GOAL:** Sufficient data to establish baselines for all metrics.

### Week 3: Pattern Recognition & Adjustment

| Day | Activity | Verification |
|-----|----------|-------------|
| 15 | Mid-point readiness assessment. | Readiness score >= 70 target |
| 16 | Session performance by trading session (Asian/London/NY). | Performance by session analyzed |
| 17 | Review per-symbol performance. | Best/worst symbols identified |
| 18 | Check for any systematic failure patterns. | Failure modes documented |
| 19 | Verify paper session is still on track for 30 days. | Remaining days confirmed |
| 20 | Compare readiness vs week 2. | Trend shows improvement or stability |
| 21 | Generate week 3 summary. | Weekly report complete |

**Week 3 GOAL:** System readiness score consistently >= 70.

### Week 4: Final Assessment & Decision

| Day | Activity | Verification |
|-----|----------|-------------|
| 22 | Final readiness trend analysis. | 30-day readiness chart |
| 23 | Final go/no-go evaluation data collection. | All data points collected |
| 24 | Pre-stop data export planning. | Export procedures confirmed |
| 25 | Prepare final decision criteria. | Decision matrix populated |
| 26 | Verify all reports are archived. | Archive completeness check |
| 27 | Final system health check. | All systems nominal |
| 28 | Stop paper trading session. Export all data. | Session closed; data exported |
| 29 | Generate 30-day final report. | Comprehensive report complete |
| 30 | GO / HOLD / NO-GO decision meeting. | Decision documented |

**Week 4 GOAL:** Data-driven decision on live deployment readiness.

---

## Decision Criteria

### GO — Proceed to Live Paper Trading

All of the following must be true:
- [ ] Readiness score >= 85/100 at day 30
- [ ] Max drawdown < 15% throughout
- [ ] Win rate >= 45%
- [ ] Execution reliability >= 95%
- [ ] Avg latency < 200ms
- [ ] Avg slippage < 2bps
- [ ] No critical anomalies in week 3-4
- [ ] Supervisor recovery tested and passing
- [ ] 30 days of continuous data collected

### HOLD — Extend Validation

Any of the following:
- [ ] 70 <= readiness score < 85
- [ ] Drawdown 15-20%
- [ ] Win rate 35-45%
- [ ] Execution reliability 80-95%
- [ ] Correctable anomalies detected

### NO-GO — Do Not Deploy

Any of the following:
- [ ] Readiness score < 60
- [ ] Drawdown > 25%
- [ ] Win rate < 30%
- [ ] Execution reliability < 70%
- [ ] Critical anomalies unresolved
- [ ] Data collection gaps > 72 hours
- [ ] Multiple unplanned restarts

---

## Monitoring Infrastructure

### Automated Checks

| Check | Frequency | Tool |
|-------|-----------|------|
| System health | 30s | Supervisor |
| Anomaly detection | 15 min | `anomaly_detector.py` |
| Daily report generation | 23:45 UTC | `daily_archive.sh` |
| Weekly summary | Monday 06:00 | `weekly_summary.sh` |
| Log rotation | Continuous | Loguru (100MB rotation) |

### Manual Checks (Daily)

See `validation_30_day/checklist.md` for the complete daily checklist.

### Key URLs (when system is running)

| Resource | URL |
|----------|-----|
| Health check | `http://localhost:8000/health` |
| API docs | `http://localhost:8000/docs` |
| Validation dashboard | `http://localhost:8000/static/paper_validation.html` |
| Readiness score | `http://localhost:8000/api/v1/validation/readiness` |
| Go/No-Go decision | `http://localhost:8000/api/v1/validation/go-no-go` |
| Paper session status | `http://localhost:8000/api/v1/validation/paper/status` |
| Daily report | `http://localhost:8000/api/v1/validation/report/today` |

---

## Risk Mitigation

| Risk | Mitigation | Owner |
|------|-----------|-------|
| System crash | Supervisor auto-restarts within 30s | Operations |
| Database corruption | Daily archives + periodic snapshots | Operations |
| Paper session stall | Supervisor checks session every 5 minutes; restarts if stopped | Operations |
| Anomaly detector false positives | Threshold tuning in week 1 | Engineering |
| Disk full | 45-day archive retention; log rotation | Operations |
| Memory leak | Supervisor monitors; alert on high usage | Operations |
| Missing daily report | `daily_archive.sh` generates report if API is up | Operations |
| Power loss | Manual restart via `start.sh` after recovery | Operations |

---

## Deliverables

At the end of 30 days, the following must be produced:

1. **30-Day Performance Report** — full P&L, win rate, drawdown, Sharpe-like metrics
2. **Readiness Score Trend** — daily readiness scores over 30 days (chart)
3. **Execution Quality Report** — latency, slippage, reliability trends
4. **Anomaly Log** — all anomalies detected, actions taken, outcomes
5. **Go/No-Go Decision Document** — data-driven recommendation with supporting evidence
6. **Archived Data** — all reports, logs, session data in compressed archives
7. **Lessons Learned** — what worked, what didn't, what needs improvement

---

## Quick-Start Commands

```bash
# Start everything
cd forex_ai_system && ./validation_30_day/start.sh

# Start supervisor
./validation_30_day/supervisor.sh &

# Install crontabs
./validation_30_day/install_crontab.sh

# Check status
curl http://localhost:8000/health
curl http://localhost:8000/api/v1/validation/paper/status

# Stop
curl -X POST http://localhost:8000/api/v1/validation/paper/stop
pkill -f uvicorn
pkill -f supervisor.sh
```

---

*Plan prepared for 30-day paper trading validation of Forex AI Trading System v1.0.0*
