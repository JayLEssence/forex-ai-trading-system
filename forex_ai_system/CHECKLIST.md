# Production Deployment Checklist — Forex AI System

## Environment: Production
## Version: \_\_\_\_\_\_\_\_\_
## Date: \_\_\_\_\_\_\_\_\_
## Deployed By: \_\_\_\_\_\_\_\_\_
## Approved By: \_\_\_\_\_\_\_\_\_

---

## ☐ PRE-DEPLOYMENT VERIFICATION

### Code Quality
- [ ] All unit tests pass: `pytest tests/ -v --cov=forex_ai_system --cov-report=term`
- [ ] Test coverage ≥ 80%
- [ ] Lint clean: `ruff check .`
- [ ] Type check passes: `mypy forex_ai_system --ignore-missing-imports`
- [ ] Pre-commit hooks pass
- [ ] No known regressions since last deploy
- [ ] All CI pipeline stages green (lint → test → build)

### Backtest Validation
- [ ] Full backtest suite passes
- [ ] No Sharpe ratio regression vs baseline
- [ ] Attribution report reviewed
- [ ] Meta-strategy selection validated on recent data
- [ ] Strategy optimizer weights reviewed

### Security Scan
- [ ] Docker image vulnerability scan: `docker scout quicktext`
- [ ] No critical CVEs in dependencies
- [ ] `.env` checked for hardcoded secrets (none should exist)
- [ ] Git history checked for leaked secrets

---

## ☐ INFRASTRUCTURE VERIFICATION

### Kubernetes (if applicable)
- [ ] Cluster nodes healthy: `kubectl get nodes`
- [ ] Namespace exists: `kubectl get ns forex-ai-system`
- [ ] ConfigMap applied: `kubectl apply -f k8s/configmap.yaml`
- [ ] Secrets applied: `kubectl apply -f k8s/secrets.yaml`
- [ ] Network policies applied: `kubectl apply -f k8s/network-policy.yaml`
- [ ] Storage classes configured
- [ ] Ingress controller installed
- [ ] cert-manager installed and configured

### Docker Compose (if applicable)
- [ ] All services defined in docker-compose.yml
- [ ] Microservice overlay ready: docker-compose.microservices.yml
- [ ] Production overlay ready: docker-compose.prod.yml
- [ ] Resource limits configured per service
- [ ] Health checks configured per service

### Database
- [ ] PostgreSQL 16 running and healthy
- [ ] Connection pool configured (20/40)
- [ ] Migrations run: `alembic upgrade head`
- [ ] WAL archiving enabled
- [ ] pg_hba.conf restricts access to app network
- [ ] Backups configured (WAL + daily + weekly)
- [ ] Backup cron job installed
- [ ] Restore procedure tested in staging

### Redis
- [ ] Redis 7 running and healthy
- [ ] Persistence configured (RDB + AOF)
- [ ] Max memory policy set: `allkeys-lru`
- [ ] Connection limit configured
- [ ] Redis Sentinel configured for HA (production)

---

## ☐ BROKER CONFIGURATION

### MT5 Adapter
- [ ] MT5 server URL configured
- [ ] MT5 credentials correct (tested)
- [ ] MT5_DEMO=true for demo trading
- [ ] Timeout configured (60s)
- [ ] Max retries configured (3)
- [ ] Fallback adapter configured
- [ ] Broker health check interval set (15s)

### Simulated Adapter (Fallback)
- [ ] Slippage configured
- [ ] Fill probability set
- [ ] Position hedging enabled
- [ ] Initial balance set

### Production Safety
- [ ] ALLOW_TRADING explicitly set to false (unless approved)
- [ ] DEMO_MODE=true (first 30 days)
- [ ] CAPITAL_PROTECTION=strict
- [ ] Max daily risk configured
- [ ] Max drawdown configured
- [ ] Max open trades configured
- [ ] Max risk per trade configured
- [ ] Broker abstraction config validated: deployment/broker/broker-abstraction.yml

---

## ☐ MONITORING & OBSERVABILITY

### Prometheus
- [ ] Prometheus 2.53+ running
- [ ] All scrape targets healthy
- [ ] Alert rules loaded
- [ ] Retention configured (30 days)
- [ ] Storage size adequate
- [ ] Remote write configured (if applicable)

### Alertmanager
- [ ] Alertmanager running
- [ ] Slack webhook configured
- [ ] PagerDuty integration configured (if applicable)
- [ ] Routing rules verified
- [ ] Inhibit rules configured
- [ ] Test alert sent and received

### Grafana
- [ ] Grafana 11+ running
- [ ] Datasources configured (Prometheus, Loki, PostgreSQL)
- [ ] Dashboards imported:
  - [ ] System Health
  - [ ] Trading Performance
  - [ ] Risk Exposure
- [ ] Dashboard permissions configured
- [ ] Admin password changed from default
- [ ] Anonymous access disabled

### Loki + Promtail
- [ ] Loki running and accepting logs
- [ ] Promtail configured on all nodes
- [ ] Log retention configured (30-180 days)
- [ ] Log streams categorized (app, trading, risk, etc.)
- [ ] Audit log stream configured (immutable, 365-day retention)

### System Health Check
- [ ] Health check cron installed (every 30s)
- [ ] Health score computed correctly
- [ ] Failover modes trigger at correct thresholds
- [ ] Pushgateway configured for health metric

---

## ☐ NETWORK & SECURITY

### TLS / SSL
- [ ] TLS certificates valid (not expired)
- [ ] Auto-renewal configured (cert-manager / Let's Encrypt)
- [ ] TLS 1.2+ only, TLS 1.0/1.1 disabled
- [ ] HSTS enabled (max-age=63072000)
- [ ] SSL stapling enabled

### Nginx / Ingress
- [ ] Rate limiting configured per endpoint
- [ ] Connection limiting configured
- [ ] CORS origins restricted
- [ ] Security headers set (X-Frame-Options, X-XSS-Protection, etc.)
- [ ] Sensitive paths blocked (.env, .git, etc.)
- [ ] Health/metrics endpoints internal-only

### API Security
- [ ] JWT authentication enabled
- [ ] JWT secret rotated (not default)
- [ ] Token expiry configured (30 min access, 7 day refresh)
- [ ] Rate limiting per endpoint
- [ ] CORS configured for dashboard origin only
- [ ] API key rotation scheduled

### Network Security
- [ ] Kubernetes NetworkPolicies applied
- [ ] PostgreSQL only accessible from app pods
- [ ] Redis only accessible from app pods
- [ ] No public database endpoints
- [ ] mTLS between services (if applicable)

### Secrets Management
- [ ] All secrets in K8s Secrets / Vault (not .env in production)
- [ ] MT5 credentials encrypted at rest
- [ ] Database password rotated
- [ ] JWT secret rotated
- [ ] API keys rotated
- [ ] Secret access audit logged

---

## ☐ BACKUP & DISASTER RECOVERY

### Backup Verification
- [ ] WAL archiving running
- [ ] Daily backup script tested: `./deployment/scripts/backup.sh daily`
- [ ] Weekly off-site backup configured
- [ ] Backup integrity verified
- [ ] Redis RDB snapshots enabled
- [ ] Backup retention configured (30d daily, 90d weekly)

### Disaster Recovery
- [ ] DR plan documented (see ARCHITECTURE.md §7)
- [ ] Recovery script tested: `./deployment/scripts/disaster-recovery.sh`
- [ ] RPO verified (< 5 minutes)
- [ ] RTO verified (< 30 minutes)
- [ ] DR runbook accessible to on-call team
- [ ] Failover to secondary region tested

---

## ☐ DEPLOYMENT EXECUTION

### Pre-Deploy
- [ ] Maintenance window confirmed
- [ ] On-call engineer notified
- [ ] Staging deployment successful
- [ ] Staging smoke tests passed
- [ ] Backup taken before deploy
- [ ] Manual approval obtained

### Deploy
- [ ] Images built and pushed to registry
- [ ] Rolling update initiated (zero-downtime)
- [ ] Canary phase: 10% traffic for 5 minutes
- [ ] Health check passes on new version
- [ ] Full rollout completed

### Post-Deploy Verification
- [ ] Health score ≥ 90 after 1 hour
- [ ] Broker connectivity stable
- [ ] No error rate spikes
- [ ] All dashboards showing live data
- [ ] Alert channels operational
- [ ] Test trade executed (paper mode)
- [ ] Rollback procedure ready if needed

---

## ☐ ROLLBACK PLAN

### If deployment fails:
1. Run: `./deployment/scripts/zero-downtime-deploy.sh rollback`
2. Or: `kubectl rollout undo deployment/forex-ai-app -n forex-ai-system`
3. Verify health: `curl -f http://localhost:8000/health`
4. Announce rollback to team

### Rollback triggers:
- Health score < 70 after 5 minutes
- Error rate > 5% after deploy
- Broker disconnected
- Any critical alert fires

---

## ☐ POST-DEPLOYMENT TASKS

### Day 1
- [ ] Monitor all dashboards hourly
- [ ] Check broker latency trend
- [ ] Verify no unexpected risk events
- [ ] Validate attribution data flowing correctly

### Day 2
- [ ] Review trade log for anomalies
- [ ] Check memory/cpu trends
- [ ] Verify backup ran successfully

### Day 7
- [ ] Performance review meeting
- [ ] Strategy optimizer weight review
- [ ] Update monitoring thresholds if needed
- [ ] Rotate any temporary credentials

---

## ☐ MULTI-NODE INFRASTRUCTURE VERIFICATION

### Event Bus (Kafka)
- [ ] Kafka cluster healthy: `kafka-topics --bootstrap-server localhost:9092 --list`
- [ ] All 14 topics created with correct partitions/replication
- [ ] Event producers publishing to correct topics
- [ ] Event consumers subscribed and processing
- [ ] At-least-once delivery verified (no message loss)
- [ ] Kafka UI accessible (port 8082 staging / 9092 production)

### Distributed State Manager
- [ ] Redis state replication active across all nodes
- [ ] Periodic snapshots being taken (every 60s)
- [ ] Recovery points being created
- [ ] State integrity verified (hash checksums match)
- [ ] Cross-node state replication tested
- [ ] State restoration from snapshot < 5s

### Failover Coordinator
- [ ] All nodes registered with correct roles (PRIMARY/STANDBY/EMERGENCY)
- [ ] Heartbeats flowing every 10s from every node
- [ ] Failover test passed: `bash deployment/scripts/failover-test.sh <ns> simulated`
- [ ] Standby promotion tested for each service
- [ ] Emergency safe mode activation tested
- [ ] Failed node recovery verified (auto-rejoin as STANDBY)
- [ ] FailoverCoordinator running 2 replicas (anti-affinity)

### Health Orchestrator
- [ ] HealthOrchestrator collecting metrics from all nodes
- [ ] System health score computing correctly
- [ ] Mode transitions working (NORMAL→CAUTIOUS→REDUCED→SAFE→EMERGENCY)
- [ ] Mode change callbacks firing
- [ ] Health score history being maintained

### Capital Scaling Controller
- [ ] Capital scaling enabled
- [ ] Position size multiplier tracking correctly
- [ ] Increase/Decrease/Freeze decisions verified
- [ ] Daily increase cap (2/day) working
- [ ] Freeze duration (2h) working
- [ ] Recovery to baseline after drawdown > 20%

### Risk Sandbox Isolation
- [ ] All strategies registered in separate sandboxes
- [ ] Per-strategy exposure limits enforced
- [ ] Auto-lock on breach working
- [ ] Global exposure cap (30%) enforced
- [ ] Correlation risk checks enabled
- [ ] Daily loss counters reset

### Blue/Green Deployment
- [ ] Blue and Green deployments exist for each service
- [ ] Service selector correctly switches color
- [ ] Smoke tests pass on inactive color before switch
- [ ] Rollback procedure documented and tested
- [ ] Zero-downtime verified during switch

### Enhanced Network Policies
- [ ] Micro-segmentation enforced per node type
- [ ] Kafka network policy restricts access to consumers only
- [ ] Monitoring network policy restricts metrics scrape
- [ ] Prometheus egress policy allows scrape targets
- [ ] RBAC roles and bindings applied correctly
- [ ] Service accounts configured (app + orchestrator)

### K8s Multi-Node Cluster
- [ ] Node A (Signal) — 3 replicas, HPA configured
- [ ] Node B (Strategy) — 2 replicas, HPA configured
- [ ] Node C (Risk) — 2 replicas, HPA configured
- [ ] Node D (Execution) — 2 replicas, HPA configured
- [ ] Node E (Data) — 2 replicas, HPA configured
- [ ] Node F (Monitoring) — 1 replica + failover coordinator 2 replicas
- [ ] Pod anti-affinity rules applied
- [ ] Resource requests/limits match expected profiles
- [ ] Health probes configured on all deployments

### Staging Environment
- [ ] Full multi-node simulation running (docker-compose.staging.yml)
- [ ] Kafka event bus connected
- [ ] Paper trading enabled (ALLOW_TRADING=false)
- [ ] All dashboards showing data
- [ ] Monitoring stack collecting metrics
- [ ] Failover test suite passed in staging

---

## ☐ SIGNATURES

| Role | Name | Date | Signature |
|------|------|------|-----------|
| Developer | | | |
| Reviewer | | | |
| DevOps | | | |
| Approver | | | |

---

## ☐ INCIDENT CONTACTS

| Role | Name | Phone | Slack |
|------|------|-------|-------|
| Primary On-Call | | | |
| Secondary On-Call | | | |
| DevOps Lead | | | |
| Trading Ops | | | |
| Emergency Escalation | | | |

---

*Last updated: 2026-05-13*
