# Forex AI System — Institutional-Grade Architecture

## Table of Contents
1. [Architecture Overview](#1-architecture-overview)
2. [Microservice Breakdown](#2-microservice-breakdown)
3. [Infrastructure Stack](#3-infrastructure-stack)
4. [Data Flow Architecture](#4-data-flow-architecture)
5. [Deployment Strategy](#5-deployment-strategy)
6. [High Availability & Scaling](#6-high-availability--scaling)
7. [Failover & Disaster Recovery](#7-failover--disaster-recovery)
8. [Monitoring & Observability](#8-monitoring--observability)
9. [Security Architecture](#9-security-architecture)
10. [Broker Integration Layer](#10-broker-integration-layer)
11. [CI/CD Pipeline](#11-cicd-pipeline)
12. [System Health Score](#12-system-health-score)
13. [Production Deployment Checklist](#13-production-deployment-checklist)

---

## 1. Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                            INTERNET / USERS                                │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                              ┌───────▼────────┐
                              │   Nginx (LB)    │
                              │  TLS + RateLimit│
                              └───────┬────────┘
                                      │
                    ┌─────────────────┼──────────────────┐
                    │                 │                   │
            ┌───────▼────────┐ ┌─────▼───────┐ ┌────────▼────────┐
            │  API Gateway   │ │  Dashboard  │ │  WebSocket      │
            │  (FastAPI)     │ │  (Next.js)  │ │  (Real-time)    │
            └───────┬────────┘ └─────────────┘ └─────────────────┘
                    │
      ┌─────────────┼─────────────┬──────────────┬──────────────┐
      │             │             │              │              │
┌─────▼────┐ ┌──────▼──────┐ ┌──▼──────┐ ┌───▼──────┐ ┌────▼──────┐
│   AI     │ │  Strategy   │ │  Risk   │ │Execution │ │   Data    │
│  Core    │ │  Service    │ │  Mgmt   │ │ Service  │ │  Service  │
│(LSTM+Ens)│ │(Meta+Opt)   │ │(13 Rules)│ │(Broker)  │ │(Market)   │
└─────┬────┘ └──────┬──────┘ └──┬──────┘ └───┬──────┘ └────┬──────┘
      │             │           │            │             │
      └─────────────┴───────────┴────────────┴─────────────┘
                                │
                    ┌───────────┴───────────┐
                    │    Message Queue      │
                    │  (Redis / RabbitMQ)   │
                    └───────────┬───────────┘
                                │
          ┌─────────────────────┼─────────────────────┐
          │                     │                     │
    ┌─────▼──────┐       ┌─────▼──────┐       ┌──────▼──────┐
    │ PostgreSQL │       │   Redis    │       │ Object Store│
    │ (Trades)   │       │ (Cache/Q)  │       │ (Backups)   │
    └────────────┘       └────────────┘       └─────────────┘
```

### Traffic Flow
```
User → Nginx (TLS) → API Gateway → [AuthN/AuthZ] → Service Router
  ├── /api/v1/ai/*        → AI Core Service
  ├── /api/v1/strategy/*  → Strategy Service
  ├── /api/v1/risk/*      → Risk Management Service
  ├── /api/v1/execute/*   → Execution Service
  ├── /api/v1/data/*      → Data Service
  └── /api/v1/backtest/*  → Evaluation Service
```

---

## 2. Microservice Breakdown

### 2.1 AI Core Service
- **Purpose**: ML inference, signal generation
- **Components**: LSTM model, Ensemble model, Online Learner
- **Scaling**: Horizontal (CPU-bound inference)
- **Persistence**: Loads models from object store at startup
- **Dependencies**: Data Service (for market input)
- **Health**: `/health/ai` — model loaded, prediction latency < 500ms

### 2.2 Strategy Service
- **Purpose**: Strategy selection, weight optimization, attribution
- **Components**: MetaStrategy Engine, Live Strategy Optimizer, Baseline Comparator
- **Scaling**: 1 replica (stateful — weight matrix in memory)
- **Persistence**: Weight history persisted to PostgreSQL
- **Dependencies**: AI Core (for signal), Risk Mgmt (for constraints)
- **Health**: `/health/strategy` — weights valid, optimizer running

### 2.3 Risk Management Service
- **Purpose**: Capital protection, circuit breakers, rule enforcement
- **Components**: 13 risk rules, capital protection engine, execution gate
- **Scaling**: 2+ replicas (stateless)
- **Persistence**: Reads account state from DB, writes risk events
- **Dependencies**: Execution Service (for position data)
- **Health**: `/health/risk` — all rules loaded, gate status

### 2.4 Execution Service
- **Purpose**: Order routing, broker abstraction, position management
- **Components**: BrokerInterface, MT5 adapter, simulated adapter, order manager
- **Scaling**: 1 replica (sequential execution guarantee)
- **Persistence**: Writes every order/execution to PostgreSQL
- **Dependencies**: Risk Management (pre-trade check)
- **Health**: `/health/execute` — broker connected, latency OK

### 2.5 Data Service
- **Purpose**: Market data ingestion, normalization, caching
- **Components**: Data provider factory, normalization pipeline, Redis cache
- **Scaling**: 2+ replicas (I/O bound)
- **Persistence**: Caches in Redis, archives to Parquet
- **Dependencies**: External data providers (MT5, Alpha Vantage, Polygon)
- **Health**: `/health/data` — feed latency, data freshness

### 2.6 Evaluation Service
- **Purpose**: Backtesting, attribution reports, live validation
- **Components**: BacktestingEngine, AttributionAnalyzer, live validator
- **Scaling**: 2+ replicas (compute-heavy, queue-based)
- **Persistence**: Backtest results in PostgreSQL
- **Dependencies**: Data Service (historical data)
- **Health**: `/health/eval` — backtest queue depth

### 2.7 API Gateway
- **Purpose**: Unified entry point, auth, rate limiting, routing
- **Components**: FastAPI app, JWT middleware, rate limiter, router
- **Scaling**: 3+ replicas (stateless)
- **Dependencies**: All services
- **Health**: `/health` — upstream service statuses aggregated

---

## 3. Infrastructure Stack

| Component        | Technology              | Purpose                         |
|------------------|-------------------------|---------------------------------|
| Container        | Docker                  | Runtime packaging               |
| Orchestration    | Kubernetes / Compose    | Scheduling / dev                 |
| API Gateway      | FastAPI + Nginx         | REST + WebSocket                |
| Dashboard        | Next.js                 | Analytics UI                    |
| Database         | PostgreSQL 16           | Trade history, signals, state   |
| Cache            | Redis 7                 | Real-time data, queues, rate lim |
| Monitoring       | Prometheus + Grafana    | Metrics + dashboards            |
| Logging          | Loki + Promtail         | Centralized log aggregation     |
| Alerting         | Alertmanager            | Notification routing            |
| Secrets          | K8s Secrets / Vault     | Encrypted credentials           |
| Backup           | pg_dump + S3            | Point-in-time recovery          |
| CI/CD            | GitHub Actions          | Automated pipeline              |
| Reverse Proxy    | Nginx                   | TLS termination, load balancing |

---

## 4. Data Flow Architecture

### 4.1 Trade Lifecycle
```
Market Data → Data Service → Redis Cache
                                  ↓
                        AI Core Service (signal)
                                  ↓
                        Strategy Service (select strategy)
                                  ↓
                        Risk Management (validate)
                                  ↓
                        Execution Service (place order)
                                  ↓
                        PostgreSQL (record trade)
                                  ↓
                        Evaluate → Attribution → Optimizer → MetaStrategy
```

### 4.2 Data Pipeline
```
┌──────────┐   ┌──────────┐   ┌───────────┐   ┌──────────┐
│ External │──▶│ Data     │──▶│ Normalize │──▶│ Redis    │
│ Provider │   │ Ingestion│   │ & Validate │   │ Cache    │
└──────────┘   └──────────┘   └───────────┘   └────┬─────┘
                                                    │
                                           ┌────────▼──────┐
                                           │ AI Core /     │
                                           │ Strategy /    │
                                           │ Risk          │
                                           └───────────────┘
```

### 4.3 Queue Architecture
```
Producer (Data/Strategy) → Redis Queue → Consumer (Execution/Risk)
                                   ↓
                         Dead Letter Queue (failures)
```

---

## 5. Deployment Strategy

### Environment Matrix

| Aspect           | Development           | Staging                | Production             |
|------------------|----------------------|------------------------|------------------------|
| Orchestration    | Docker Compose       | K8s (minikube)         | K8s (managed)          |
| Replicas         | 1                    | 2                      | 3+                     |
| Broker           | Simulated            | MT5 Demo               | MT5 Live               |
| Trading          | Disabled             | Paper only             | ALLOW_TRADING=true     |
| Monitoring       | Basic                | Full stack             | Full + Alerting        |
| Backups          | None                 | Daily                  | Continuous WAL         |
| TLS              | Self-signed          | Let's Encrypt          | Let's Encrypt + EV     |
| Secrets          | .env file            | K8s Secrets            | Vault (sealed)         |
| Logging          | Console              | Loki                   | Loki + Audit           |

### Rollout Strategy
```
Day 1:  Demo mode with simulated broker (ALLOW_TRADING=false, DEMO_MODE=true)
Day 30: Paper trading with MT5 Demo (ALLOW_TRADING=false, PAPER_MODE=true)
Day 60: Shadow mode — signals logged, no live orders
Day 90: Live with 1% max risk per trade (ALLOW_TRADING=true, CAPITAL_PROTECTION=strict)
```

---

## 6. High Availability & Scaling

### 6.1 Service Replicas
| Service         | Min | Max | Strategy              |
|-----------------|-----|-----|-----------------------|
| AI Core         | 2   | 10  | CPU > 70%             |
| Strategy        | 1   | 2   | Memory > 80%          |
| Risk Mgmt       | 2   | 5   | Request rate          |
| Execution       | 1   | 1   | Stateful (no scale)   |
| Data            | 2   | 8   | Memory/CPU            |
| Evaluation      | 2   | 5   | Queue depth           |
| API Gateway     | 3   | 10  | CPU > 70%             |

### 6.2 Database HA
- **PostgreSQL**: Streaming replication (1 primary + 2 replicas)
- **Redis**: Sentinel cluster (3 nodes) for HA + auto-failover
- **Failover**: Automatic via K8s StatefulSet + readiness probes

### 6.3 Load Balancing
- **Layer 7**: Ngress (K8s) / Nginx — round-robin between API Gateway pods
- **Layer 4**: K8s Service — ClusterIP for internal, LoadBalancer for external
- **Session affinity**: Required only for WebSocket (sticky sessions via ip_hash)

---

## 7. Failover & Disaster Recovery

### 7.1 Failover Modes

| Mode        | ML | Optimizer | Auto-Trade | Fallback Strategy | Condition                      |
|-------------|----|-----------|------------|-------------------|--------------------------------|
| NORMAL      | ✅ | ✅        | ✅         | None              | HealthScore ≥ 70               |
| DEGRADED    | ❌ | ✅        | ✅ (capped)| SMA Crossover     | 50 ≤ HealthScore < 70          |
| SAFE_MODE   | ❌ | ❌        | ❌         | SMA Crossover     | 30 ≤ HealthScore < 50          |
| EMERGENCY   | ❌ | ❌        | ❌         | None (no trades)  | HealthScore < 30               |

### 7.2 Service-Level Failover
```
AI Core fails    → Route signals through fallback strategy (SMA)   → DEGRADED
Data Service     → Switch to secondary provider (Polygon → Alpha)  → DEGRADED
Execution fails  → Queue orders, retry with exponential backoff    → SAFE_MODE
PostgreSQL fails → Read from replica, queue writes                 → DEGRADED
Redis fails      → In-memory cache, disable rate limiting          → DEGRADED
Entire region    → Route to DR region via DNS failover             → EMERGENCY
```

### 7.3 Disaster Recovery Plan
- **RPO**: 5 minutes (WAL streaming to S3)
- **RTO**: 30 minutes (automated recovery)
- **DR region**: Secondary K8s cluster in different availability zone
- **Recovery steps**:
  1. Promote PostgreSQL standby to primary
  2. Scale up services in DR cluster
  3. Fail DNS to DR cluster
  4. Validate health score ≥ 70 before resuming live trading

---

## 8. Monitoring & Observability

### 8.1 Metrics (Prometheus)

| Metric                         | Type      | Labels                                     | Purpose                    |
|-------------------------------|-----------|--------------------------------------------|----------------------------|
| `http_requests_total`          | Counter   | method, endpoint, status                   | Request volume             |
| `http_request_duration_seconds`| Histogram | method, endpoint                           | Latency tracking           |
| `trade_execution_latency`      | Gauge     | symbol, strategy                           | Execution speed            |
| `signal_generation_time`       | Histogram | symbol, model                              | Inference perf             |
| `win_rate`                     | Gauge     | strategy, timeframe                        | Trading performance        |
| `drawdown_percent`             | Gauge     | symbol                                     | Risk exposure              |
| `system_health_score`          | Gauge     | None                                       | Overall health             |
| `open_positions`               | Gauge     | symbol                                     | Position exposure          |
| `account_balance`              | Gauge     | currency                                   | Account equity             |
| `broker_latency_ms`            | Gauge     | broker                                     | Broker connectivity        |
| `data_feed_stale_seconds`      | Gauge     | symbol, provider                           | Data freshness             |
| `error_rate`                   | Counter   | service, error_type                        | Error tracking             |
| `circuit_breaker_state`        | Gauge     | breaker_name                               | Breaker status (0/1)       |
| `memory_usage_bytes`           | Gauge     | service                                    | Resource usage             |
| `cpu_usage_percent`            | Gauge     | service                                    | Resource usage             |

### 8.2 Logging (Loki)

| Log Stream        | Source              | Retention | Sampling Rate |
|-------------------|---------------------|-----------|---------------|
| `app_trading`     | All trade events    | 90 days   | 100%          |
| `app_errors`      | Error-level logs    | 180 days  | 100%          |
| `app_debug`       | Debug/info logs     | 7 days    | 10%           |
| `app_audit`       | Immutable audit log | 365 days  | 100%          |
| `broker_events`   | Broker interactions | 90 days   | 100%          |
| `risk_alerts`     | Risk rule triggers  | 90 days   | 100%          |
| `system_health`   | Health check events | 30 days   | 100%          |

### 8.3 Dashboards (Grafana)

1. **System Health Dashboard**
   - Health score gauge + history
   - Service status table (up/down)
   - Resource usage per service (CPU, memory)
   - API latency heatmaps
   - Error rate timeline
   - Circuit breaker states

2. **Trading Performance Dashboard**
   - Win rate (overall + per strategy)
   - Equity curve (realized + unrealized P&L)
   - Drawdown chart
   - Trade volume over time
   - Strategy attribution breakdown
   - Sharpe ratio, Calmar ratio

3. **Risk Exposure Dashboard**
   - Open positions per symbol
   - Risk per trade vs limit
   - Daily P&L vs max daily loss
   - Consecutive losses counter
   - VaR estimate
   - Capital utilization ratio

### 8.4 Alerting Rules

**Critical (PagerDuty/Slack)**:
- SystemHealthScore < 50 for 60s → `EMERGENCY_CALL`
- Error rate > 5% for 5m → `HIGH_ERROR_RATE`
- Broker disconnected > 30s → `BROKER_DOWN`
- Drawdown > 15% → `MAX_DRAWDOWN_WARNING`
- Database replication lag > 60s → `DB_REPLICATION_LAG`

**Warning (Slack/Email)**:
- CPU > 80% for 10m
- Memory > 85% for 10m
- Trade execution latency > 5s
- Data feed stale > 30s
- Open positions > 80% of limit
- Prometheus target down

---

## 9. Security Architecture

### 9.1 Network Security
```
Internet → Cloudflare (DDoS protection)
              ↓
         Nginx (TLS 1.3, HSTS)
              ↓
         API Gateway (JWT validation)
              ↓
         K8s NetworkPolicy (micro-segmentation)
              ↓
         Service mesh (mTLS between pods)
```

### 9.2 Authentication & Authorization
- **API**: JWT (RS256) with 30-minute expiry + refresh tokens
- **Service-to-service**: mTLS certificates (mutual TLS)
- **Admin endpoints**: JWT + IP allowlist + rate limiting
- **WebSocket**: JWT in query string, validated on connect

### 9.3 Secrets Management
- **At rest**: Encrypted K8s Secrets or HashiCorp Vault
- **In transit**: TLS everywhere (internal + external)
- **Rotation**: Automated every 90 days via cron job
- **Audit**: All secret access logged to immutable audit trail

### 9.4 Broker Credential Isolation
- MT5 credentials stored in separate encrypted secrets
- Only Execution Service has access (network policy)
- Credentials never logged or exposed in error messages
- Paper trading uses read-only API keys

### 9.5 Audit Logging
```json
{
  "timestamp": "2026-05-13T10:00:00Z",
  "actor": "system|user_id|service",
  "action": "trade_executed|config_changed|secret_accessed",
  "resource": "trade_id|config_key|secret_name",
  "result": "success|denied|error",
  "details": {}
}
```
- Written to append-only log (immutable)
- Tamper-evident via hash chain
- Retention: 12 months
- Access: Read-only API for compliance team

---

## 10. Broker Integration Layer

### 10.1 Architecture
```
┌──────────────────────────────────────────┐
│           Execution Service               │
│  ┌────────────────────────────────────┐  │
│  │        BrokerInterface             │  │
│  │  ┌──────────┐ ┌──────────┐ ┌─────┐ │  │
│  │  │ MT5      │ │Simulated │ │ API │ │  │
│  │  │ Adapter  │ │ Adapter  │ │Adapt│ │  │
│  │  └──────────┘ └──────────┘ └─────┘ │  │
│  └────────────────────────────────────┘  │
└──────────────────────────────────────────┘
```

### 10.2 Broker Abstraction
```yaml
brokers:
  mt5:
    type: mt5
    priority: 1
    config:
      server: ICMarkets-Demo
      timeout_ms: 60000
      max_retries: 3
    fallback: simulated
    health_check:
      interval_seconds: 15
      latency_threshold_ms: 500

  simulated:
    type: simulated
    priority: 2
    config:
      slippage_pips: 1.0
      latency_ms: 50
      fill_probability: 0.95
      max_position_hedging: true

  api_generic:
    type: rest_api
    priority: 3
    config:
      base_url: ""
      api_key: ${BROKER_API_KEY}
      secret: ${BROKER_SECRET}
```

### 10.3 Failover Logic
```
request → MT5 adapter
   ├── success → return result
   └── failure (3 retries) → log error
       └── fallback to simulated adapter
           ├── success → return result (degraded)
           └── failure → circuit breaker opens
               └── alert on-call engineer
```

---

## 11. CI/CD Pipeline

```yaml
Pipeline Stages:
  ├── [1] Code Quality
  │   ├── lint (ruff)
  │   ├── typecheck (mypy)
  │   └── pre-commit hooks
  │
  ├── [2] Unit Tests
  │   ├── pytest with coverage ≥ 80%
  │   └── parallel test execution
  │
  ├── [3] Integration Tests
  │   ├── PostgreSQL + Redis containers
  │   ├── API contract tests
  │   └── Database migration test
  │
  ├── [4] Backtest Validation
  │   ├── Run full backtest suite
  │   ├── Compare against baseline
  │   └── Fail if Sharpe < 1.0 regression
  │
  ├── [5] Docker Build
  │   ├── Multi-stage build
  │   ├── Container vulnerability scan
  │   └── Push to GHCR
  │
  ├── [6] Staging Deploy
  │   ├── Auto-deploy to staging
  │   ├── Run smoke tests
  │   └── Health check suite
  │
  ├── [7] Production Gate
  │   ├── Manual approval required
  │   ├── Validate staging results
  │   └── Check deployment window
  │
  └── [8] Production Deploy
      ├── Rolling update (zero-downtime)
      ├── Canary analysis (10% traffic, 5m)
      ├── Full rollout
      └── Post-deploy health monitoring
```

### Branch Strategy
```
main ──────────────────────────────────────────────► (production)
   \                                              /
    develop ─────────────────────────────────────
       \                                        /
        feature/* ──► PR ──► lint+test+build ──
```

---

## 12. System Health Score

### Computation
```
Score = Σ(weight_i × score_i) for i in 1..8

Inputs (weight):
  - API uptime           (0.20)
  - Broker latency       (0.15)
  - Error rate           (0.15)
  - Trade execution delay(0.15)
  - Memory usage         (0.10)
  - Data feed stability  (0.10)
  - CPU usage            (0.10)
  - Signal delay         (0.05)
```

### Thresholds
```
≥ 90  ── EXCELLENT    (all systems nominal)
≥ 70  ── GOOD         (normal operation)
≥ 50  ── DEGRADED     (ML disabled, fallback enabled)
≥ 30  ── CRITICAL     (stop trading, safe mode)
< 30  ── EMERGENCY    (all trading halted)
```

### Probe Schedule
- Every 15s: API uptime, broker latency
- Every 30s: Error rate, trade execution delay
- Every 60s: Memory, CPU, data feed stability
- Every 120s: Signal delay (end-to-end)

---

## 13. Production Deployment Checklist

### Pre-Deployment
- [ ] All tests pass (pytest --cov ≥ 80%)
- [ ] Lint clean (ruff check .)
- [ ] Type check passes (mypy)
- [ ] Backtest validation passes (no Sharpe regression)
- [ ] Security scan passes (no critical CVEs)
- [ ] Staging deployment successful
- [ ] Staging smoke tests pass
- [ ] Approved by team lead
- [ ] Deployed during maintenance window
- [ ] Backup taken before deploy

### Broker Configuration
- [ ] MT5 credentials configured and verified
- [ ] Fallback broker configured
- [ ] Latency threshold set
- [ ] Rate limits configured
- [ ] Slippage tolerance set
- [ ] Demo<->live credentials isolated

### Risk Configuration
- [ ] Max daily loss set (e.g., 5%)
- [ ] Max drawdown set (e.g., 20%)
- [ ] Max open trades set (e.g., 10)
- [ ] Max risk per trade set (e.g., 1%)
- [ ] Circuit breaker thresholds configured
- [ ] ALLOW_TRADING explicitly set
- [ ] CAPITAL_PROTECTION=strict

### Monitoring
- [ ] Prometheus targets healthy
- [ ] Grafana dashboards rendering
- [ ] Loki log ingestion working
- [ ] Alertmanager routes configured
- [ ] Alert notifications tested
- [ ] Health check endpoints responding
- [ ] Metrics flowing correctly

### Security
- [ ] TLS certificates valid
- [ ] JWT secrets rotated
- [ ] Database passwords rotated
- [ ] API keys valid
- [ ] Network policies applied
- [ ] Audit logging enabled
- [ ] Rate limiting configured

### Operations
- [ ] Backup cron job running
- [ ] Disaster recovery plan documented
- [ ] On-call engineer notified
- [ ] Runbook accessible
- [ ] Log retention configured
- [ ] Incident response plan ready
- [ ] Rollback procedure tested

### Post-Deployment
- [ ] Health score ≥ 90 after 1 hour
- [ ] No error rate spikes
- [ ] Broker connectivity stable
- [ ] All dashboards show data
- [ ] Alert channels operational
- [ ] Team notified of deployment
- [ ] Post-mortem scheduled (if needed)

---

## 14. Multi-Node Distributed Architecture

The system is decomposed into 6 independent node clusters (A-F), each running in its own K8s Deployment with dedicated HPA, NetworkPolicy, and resource profiles. No single node is a SPOF — each service has at least one standby.

### Node Layout
```
┌──────────────────────────────────────────────────────────────────────────┐
│                        Kubernetes Cluster                                │
│                                                                          │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐ │
│  │ Node A   │  │ Node B   │  │ Node C   │  │ Node D   │  │ Node E   │ │
│  │ Signal   │  │ Strategy │  │ Risk     │  │ Execution│  │ Data     │ │
│  │ Gen.     │  │ Decision │  │ & Safety │  │ Cluster  │  │& Analytics│ │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘ │
│       │              │             │             │              │       │
│       └──────────────┴─────────────┴─────────────┴──────────────┘       │
│                                  │                                      │
│                         ┌────────▼────────┐                             │
│                         │  Node F         │                             │
│                         │  Monitoring     │                             │
│                         │  + Orchestration │                            │
│                         └─────────────────┘                             │
└──────────────────────────────────────────────────────────────────────────┘
```

### Node A — Signal Generation Cluster
| Property | Value |
|----------|-------|
| Purpose | ML inference, signal generation, edge strength |
| Components | LSTM predictor, Ensemble classifier, Online learner, Feature engineering |
| Replicas | 3 (min) — 10 (max) |
| HPA Trigger | CPU > 70%, Memory > 75% |
| Resources | Request: 2 CPU / 4Gi — Limit: 8 CPU / 16Gi |
| Failover | Primary → Standby → Emergency |
| Dependencies | Kafka (event bus), Redis (state), Data Cluster (input) |

### Node B — Strategy Decision Cluster
| Property | Value |
|----------|-------|
| Purpose | MetaStrategy selection, live optimization, autonomous brain |
| Components | MetaStrategy Engine, Live Strategy Optimizer, Autonomous Brain |
| Replicas | 2 (min) — 6 (max) |
| HPA Trigger | CPU > 70% |
| Resources | Request: 500m / 1Gi — Limit: 2 CPU / 4Gi |
| Failover | Primary → Standby |
| Dependencies | Signal Cluster (input), Risk Cluster (constraints), Kafka |

### Node C — Risk & Safety Cluster
| Property | Value |
|----------|-------|
| Purpose | 13 risk rules, capital protection, production guard |
| Components | Risk Engine, RiskSandboxManager, CapitalScalingController |
| Replicas | 2 (min) — 5 (max) |
| HPA Trigger | CPU > 65% |
| Resources | Request: 500m / 1Gi — Limit: 2 CPU / 2Gi |
| Failover | Primary → Standby |
| Dependencies | Strategy Cluster, Execution Cluster, Kafka |

### Node D — Execution Cluster
| Property | Value |
|----------|-------|
| Purpose | Order routing, broker abstraction, position management |
| Components | MT5 adapter, Simulated adapter, API adapter, Circuit breakers |
| Replicas | 2 (min) — 8 (max) |
| HPA Trigger | CPU > 60%, Memory > 70% |
| Resources | Request: 250m / 512Mi — Limit: 1 CPU / 1Gi |
| Failover | Primary → Standby → Emergency safe mode |
| Dependencies | Risk Cluster (pre-trade check), Kafka, Redis |

### Node E — Data & Analytics Cluster
| Property | Value |
|----------|-------|
| Purpose | Market data ingestion, attribution, backtesting |
| Components | Data provider factory, AttributionAnalyzer, BacktestingEngine |
| Replicas | 2 (min) — 6 (max) |
| HPA Trigger | CPU > 70% |
| Resources | Request: 500m / 1Gi — Limit: 2 CPU / 4Gi |
| Failover | Primary → Standby |
| Dependencies | Signal Cluster, external data providers, Kafka |

### Node F — Monitoring & Orchestration Cluster
| Property | Value |
|----------|-------|
| Purpose | Health scoring, failover coordination, capital scaling |
| Components | HealthOrchestrator, FailoverCoordinator, CapitalScalingController |
| Replicas | 1-2 |
| Resources | Request: 200m / 256Mi — Limit: 1 CPU / 1Gi |
| Failover | FailoverCoordinator runs 2 replicas with anti-affinity |
| Dependencies | All nodes, Prometheus, Kafka, Redis |

---

## 15. Event-Driven Communication Layer

All inter-node communication uses Kafka as the central event bus. Events are published with at-least-once delivery guarantees and 3x replication.

### Event Types
```
Event Types:
  signal_generated    → Signal → Strategy pipeline
  strategy_selected   → Strategy → Risk pipeline
  trade_executed      → Execution → Audit pipeline
  risk_triggered      → Risk → Safety pipeline
  system_health_update → All nodes (health score broadcast)
  broker_failure      → Broker → Failover coordinator
  node_failure        → Failover → All nodes
  node_health_change  → Each node → Orchestrator
  node_failover       → Coordinator → All nodes
  capital_scale_change → Scaler → Execution
  market_data_update  → Data → Signal pipeline
  order_status_change → Execution → Risk/Audit
  position_update     → Execution → Risk
  emergency_stop      → Risk/Manual → All nodes
  deployment_started/completed → CI/CD → All nodes
  recovery_started/completed → DR → All nodes
  audit_event         → Any → Audit log
```

### Kafka Topic Layout
```
Topics (14 total, all 3x replicated):
  forex-signals    (6 partitions, 7d retention)
  forex-trades     (6 partitions, 30d, compacted)
  forex-risk       (3 partitions, 30d, compacted)
  forex-nodes      (3 partitions, 7d)
  forex-health     (3 partitions, 7d)
  forex-marketdata (10 partitions, 1h retention)
  forex-emergency  (3 partitions, 30d, compacted)
  forex-positions  (6 partitions, 30d)
  forex-orders     (6 partitions, 7d, compacted)
  forex-capital    (3 partitions, 30d, compacted)
  forex-audit      (3 partitions, 30d, compacted)
  forex-deploy     (3 partitions, 7d)
  forex-recovery   (3 partitions, 7d)
  forex-system     (3 partitions, 7d)
```

### Event Bus Abstraction
```python
# Three implementations available:
EventBus (ABC)
  ├── KafkaEventBus    → Production (at-least-once, persistent)
  ├── RedisEventBus    → Staging (pub/sub, fast, non-persistent)
  └── InMemoryEventBus → Dev/Testing (in-process, no deps)
```

### Subscription Model
Services subscribe to event types (not topics). The EventBus handles topic routing:
```python
bus = get_event_bus()
await bus.subscribe(EventType.TRADE_EXECUTED, my_handler)
await bus.publish(EventMessage(
    event_type=EventType.SIGNAL_GENERATED,
    source_node="signal-0",
    source_service="signal",
    payload={"symbol": "EURUSD", "signal": "BUY", "confidence": 0.85},
))
```

---

## 16. Distributed State Management

State is managed across two tiers: PostgreSQL for permanent storage and Redis for live state. The `DistributedStateManager` provides recovery, snapshots, and cross-node replication.

### Tier Architecture
```
┌─────────────────────────────────────────────────────┐
│              DistributedStateManager                 │
│  ┌────────────────┐  ┌──────────────────────────┐   │
│  │  Redis Tier    │  │  PostgreSQL Tier          │   │
│  │  (Live State)  │  │  (Permanent Storage)      │   │
│  ├────────────────┤  ├──────────────────────────┤   │
│  │ positions      │  │ trade_history             │   │
│  │ signals        │  │ audit_log                 │   │
│  │ decisions      │  │ risk_events               │   │
│  │ health scores  │  │ backtest_results          │   │
│  │ snapshots      │  │ strategy_weights          │   │
│  └────────────────┘  └──────────────────────────┘   │
└─────────────────────────────────────────────────────┘
```

### State Recovery Flow
```
Node Failure
    ↓
FailoverCoordinator detects missing heartbeat
    ↓
Standby promoted to PRIMARY
    ↓
Standby calls StateManager.restore_latest_recovery_point()
    ↓
Recovery point loaded from Redis (last 100 snapshots)
    ↓
State restored: positions, signals, decisions
    ↓
Standby resumes normal operation as PRIMARY
```

### Snapshot Schedule
| Type | Interval | Retention | Storage |
|------|----------|-----------|---------|
| Periodic | Every 60s | 100 entries | Redis |
| Recovery | On request | 7 days | Redis |
| Replication | On failover | 1 hour | Redis |
| Checkpoint | Every 100 trades | 30 days | PostgreSQL |

### Replay Mechanism
```python
# Replay events from a specific version for catch-up
await state_manager.replay_events(event_log, from_version=42)
```

---

## 17. Hot Failover Architecture

### Failover Hierarchy
Every service follows a three-tier failover chain:
```
PRIMARY → STANDBY → EMERGENCY SAFE MODE
```

### FailoverCoordinator
The `FailoverCoordinator` runs as a 2-replica deployment with pod anti-affinity (never co-located). It:

1. **Registers** every node with role (PRIMARY/STANDBY/EMERGENCY/OBSERVER)
2. **Monitors** heartbeats every 10s (configurable interval)
3. **Detects** failures after N missed heartbeats (configurable threshold)
4. **Executes** failover: demotes PRIMARY → STANDBY, promotes STANDBY → PRIMARY
5. **Broadcasts** failover event on Kafka for all nodes to react
6. **Logs** every failover in the audit chain

### Heartbeat Protocol
```
Each node → FailoverCoordinator via Kafka (forex-nodes topic):
{
  "node_id": "signal-0",
  "service": "signal-cluster",
  "status": "HEALTHY|DEGRADED|FAILING|DOWN",
  "state_version": 142,
  "timestamp": 1712345678.123
}

FailoverCoordinator detects:
  - No heartbeat for > N intervals → NodeStatus.DOWN
  - Heartbeat with DEGRADED status → Warm standby
  - PRIMARY DOWN → Execute failover plan
```

### Failover Plan
```python
FailoverPlan(
    target_service="execution-cluster",
    primary_node="exec-0",
    standby_node="exec-1",
    action=FailoverAction.PROMOTE_STANDBY,
    reason="Primary down (30s no heartbeat)",
    health_score_before=92.0,
    health_score_after=78.0,  # degradation expected during failover
    state_synced=True,
    duration_ms=2450,  # 2.45s failover time
)
```

### Recovery
After failover, the system attempts to recover the failed node:
```
Failed node comes back online
    ↓
FailoverCoordinator detects heartbeat
    ↓
Calls attempt_recovery(node_id)
    ↓
StateManager.restore_latest_recovery_point()
    ↓
Node joins as STANDBY (ready for next failover)
```

---

## 18. Capital Scaling System

### Scaling Rules
```
Performance Improving (5+ consecutive wins, positive trend):
  → Increase position size by +5% (max 1 increase per day)
  → Cap at 3x base position size

Drawdown > 10%:
  → Reduce position size by 20-50% (proportional to drawdown)

Drawdown > 15%:
  → Freeze scaling for 2 hours

Drawdown > 20%:
  → Revert to minimum position size (0.1x base)
  → Freeze scaling

Instability Detected (high volatility):
  → Freeze scaling
  → All increases disabled until volatility normalizes
```

### CapitalScalingController
```python
CapitalScalingState:
  base_position_size_pct: 2.0      # 2% of capital per trade
  current_multiplier: 1.0           # Starts at 1x
  min_multiplier: 0.1               # Cannot go below 10%
  max_multiplier: 3.0               # Cannot exceed 300%
  increase_step: 0.05               # +5% per increase
  decrease_step: 0.20               # -20% per decrease
  freeze_duration: 7200s            # 2 hour freeze
  consecutive_wins_for_increase: 5  # Need 5 wins to increase
  max_daily_increases: 2            # Max 2 increases per day
```

### Integration
```python
# Record every trade outcome for scaling decisions
scaler.record_trade_outcome(profit_pct)

# Evaluate before next trade
decision = scaler.evaluate_scaling(current_drawdown)
if decision.direction == ScalingDirection.INCREASE:
    position_size = scaler.effective_position_size_pct
```

---

## 19. Risk Isolation Sandboxes

### Per-Strategy Isolation
Each strategy runs in its own `RiskSandbox` with independent limits:
| Strategy | Max Exposure | Max Drawdown | Max Daily Losses | Max Consecutive Losses |
|----------|-------------|--------------|------------------|----------------------|
| LSTM     | 5%          | 15%          | 3                | 5                    |
| Ensemble | 4%          | 12%          | 3                | 4                    |
| SMA/RSI  | 3%          | 10%          | 2                | 3                    |

### Sandbox Enforcement
```python
sandbox = RiskSandboxManager()
lstm_box = sandbox.register_strategy("LSTM", SandboxConfig(max_exposure_pct=5.0))

allowed, reason = lstm_box.check_trade_allowed(
    proposed_exposure_pct=2.0,
    correlation_matrix={
        "LSTM": {"Ensemble": 0.45, "SMA_RSI": 0.20},
        "Ensemble": {"LSTM": 0.45, "SMA_RSI": 0.30},
    },
)
```

### Global Risk Layer
```
Global Risk Limits (enforced by RiskSandboxManager):
  - Total exposure cap: 30%
  - Correlation risk cap: 80%
  - Portfolio drawdown limit: 25%

If ANY sandbox breaches its limits:
  → Auto-lock the sandbox for 1 hour
  → Log breach to audit
  → Notify via Kafka (forex-risk topic)
  → Block all trades from that strategy
```

---

## 20. Blue/Green Deployment Strategy

### Deployment Model
Every service has two parallel deployments (blue and green) with a shared service selector that switches traffic:

```
                 ┌──────────────────┐
                 │  Active Service  │
                 │  selector: color │
                 └────────┬─────────┘
                          │
          ┌───────────────┼───────────────┐
          │               │               │
   ┌──────▼──────┐ ┌──────▼──────┐
   │  Blue       │ │  Green      │
   │  (replicas) │ │  (replicas) │
   └─────────────┘ └─────────────┘
```

### Blue/Green Switch Procedure
```
1. Deploy new image to inactive color (green if blue is active)
2. Wait for rollout health (readiness probes pass)
3. Run smoke tests on inactive color
4. Switch service selector to inactive color
5. Verify traffic routing on new color
6. Scale down old color to 0 replicas
```

### Deployment Script
```bash
# Deploy gateway with new image
./deployment/scripts/deploy-bluegreen.sh gateway v2.1.0

# Output:
#   Active:  green (replicas: 2)
#   Standby: blue (replicas: 0)
#   Image:   ghcr.io/forex-ai-system/gateway:v2.1.0
```

### Rollback
```bash
# Immediate rollback in case of issues:
kubectl scale deployment/gateway-blue -n forex-ai-system --replicas=2
kubectl patch svc gateway -n forex-ai-system \
  -p '{"spec":{"selector":{"app":"gateway","color":"blue"}}}'
```

---

## 21. Enhanced Disaster Recovery Architecture

### Recovery Tiers
| Tier | RPO | RTO | Trigger | Action |
|------|-----|-----|---------|--------|
| 1 — Node failover | 0 (state synced) | < 5s | Node down | Promote standby |
| 2 — Service failover | < 1min | < 30s | All replicas down | Route to backup |
| 3 — Cluster failover | < 5min | < 15min | K8s cluster down | DR cluster |
| 4 — Regional DR | < 15min | < 30min | Region outage | DNS failover |

### Recovery Point Verification
```python
# Verify hash chain integrity of all recovery points
audit_logger.verify_chain_integrity()

# Restore from latest recovery point
point = await state_manager.restore_latest_recovery_point()

# Verify restored state
health = await state_manager.health()
assert health["cache_entries"] > 0
```

### Post-Recovery Validation
```
After ANY recovery event, the system MUST:
1. Verify state integrity (snapshot hash matches)
2. Replay any missed events from Kafka
3. Reconcile positions with broker
4. Validate health score > 70 before resuming live trading
5. Log recovery event to immutable audit chain
```

---

## 22. Security Layer (Multi-Node)

### Network Segmentation
```
Internet → Ingress Nginx (TLS 1.3)
             ↓
         Gateway Service
             ↓
    ┌────────┴────────┐
    │ NetworkPolicies  │
    │ (micro-segment)  │
    └────────┬────────┘
             │
    ┌────────┼────────┬──────────┐
    │        │        │          │
  Node A   Node B   Node C   Node D
  (signal) (strat)  (risk)   (exec)
  
  Egress rules:
  - Signal → Strategy, Data  ONLY
  - Strategy → Risk  ONLY
  - Risk → All (read-only)  ONLY
  - Execution → Risk  ONLY
  - Monitoring → All (metrics scrape)  ONLY
  - Kafka → All services  ONLY
```

### RBAC Model
```
ServiceAccounts:
  forex-ai-app:           Read pods, configmaps, secrets
  forex-ai-orchestrator:  Read/write pods, deployments, statefulsets

ClusterRoles:
  forex-ai-orchestrator-role: Get/Watch/List deployments, pods, HPA

RoleBindings:
  forex-ai-app → forex-ai-app-role (namespaced)
  forex-ai-orchestrator → forex-ai-orchestrator-role (cluster)
```

### Broker Credential Isolation
```
MT5 credentials stored in separate K8s Secret (forex-ai-secrets)
  → Only execution-cluster pods have access via envFrom
  → network-policy blocks ALL other pods from reading
  → Credentials never logged or exposed in error messages
```

---

## 23. Environment Layout

### Development
```
Single machine, Docker Compose
Components:
  - InMemoryEventBus or local Redis
  - Simulated broker only
  - Single node (all services in one container)
  - Console logging
  - No backups
```

### Staging
```
Multi-service Docker Compose (docker-compose.staging.yml)
Components:
  - Kafka event bus (1 broker)
  - Full 7-node cluster simulation
  - Paper trading enabled (ALLOW_TRADING=false, DEMO_MODE=true)
  - Full analytics active
  - Prometheus + Grafana + Loki
  - Daily backups
```

### Production
```
Kubernetes cluster (managed K8s, e.g., EKS/GKE/AKS)
Components:
  - Kafka cluster (3 brokers, KRaft mode)
  - 6 independent node clusters with HPA
  - Blue/green deployment for zero-downtime
  - Live trading enabled (ALLOW_TRADING=true)
  - Strict safety enforcement
  - Full monitoring + alerting
  - Continuous WAL backups to S3
  - Disaster recovery plan verified quarterly
```
