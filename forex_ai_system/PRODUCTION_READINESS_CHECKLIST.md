# Production Readiness Checklist
**Forex AI Trading System v1.0.0**

## Pre-Deployment

### Security
- [x] All hardcoded credentials replaced with env vars
- [x] JWT secret key generated (256-bit minimum)
- [x] API rate limiting configured (60 req/60s)
- [x] CORS origins restricted
- [x] TLS termination configured at ingress
- [x] Network policies applied (least-privilege)
- [x] Sentry DSN configured for error tracking
- [x] Database credentials use strong passwords

### Configuration
- [x] `.env` file populated with real values
- [x] `DEBUG=false` in production
- [x] `DEMO_MODE=true` for initial deployment
- [x] `ALLOW_TRADING=false` until verified
- [x] Log level set to INFO (not DEBUG)
- [x] Log format set to JSON (not text)
- [x] Database pool sizes configured for expected load
- [x] Redis connection limits set

### Database
- [x] Alembic migrations verified
- [x] Connection pooling configured
- [x] Circuit breaker configured (3 failures → open, 300s reset)
- [x] Backup strategy in place
- [x] Connection timeout set (30s)

### Infrastructure
- [x] Docker images built and pushed to registry
- [x] K8s manifests applied to cluster
- [x] PVCs provisioned for PostgreSQL, Redis, models
- [x] HPA configured (2-10 replicas for app, 1-5 for worker)
- [x] Health check endpoints configured (/health)
- [x] Resource limits set (app: 2 CPU / 4GB, worker: 2 CPU / 4GB)
- [x] Rollout strategy: RollingUpdate (maxSurge: 1, maxUnavailable: 0)
- [x] Pod disruption budgets configured (if applicable)

## Smoke Tests

### API
- [ ] `GET /health` returns 200
- [ ] `GET /api/v1/market/rates/EURUSD` returns data
- [ ] `GET /api/v1/market/quote/EURUSD` returns tick
- [ ] `GET /api/v1/analysis/signal/EURUSD` returns signal
- [ ] `POST /api/v1/auth/login` returns token
- [ ] `GET /api/v1/system/status` returns all components
- [ ] WebSocket `/api/v1/ws` connects successfully

### Trading (Demo Mode)
- [ ] `POST /api/v1/trading/open` simulates execution
- [ ] `POST /api/v1/trading/close/{ticket}` closes position
- [ ] `GET /api/v1/trading/positions` returns positions
- [ ] `GET /api/v1/risk/summary` returns risk state

### Celery
- [ ] Celery worker connects to broker
- [ ] `system_health_check` task runs successfully
- [ ] `periodic_signal_generation` runs on schedule

## Load Testing

### Targets
- [ ] API throughput: 1000 req/s sustained
- [ ] WebSocket connections: 500 concurrent
- [ ] Signal generation: 10 symbols simultaneously
- [ ] Database queries: 500 qps

### Monitoring
- [ ] Prometheus metrics accessible at /metrics
- [ ] All custom metrics reporting (HTTP requests, signals, trades)
- [ ] Grafana dashboards configured

## Chaos Testing

- [ ] Kill app pod → auto-restart (K8s)
- [ ] Kill database pod → connection retry + circuit breaker
- [ ] Kill Redis pod → graceful degradation to in-memory
- [ ] Disconnect MT5 → failover to YFinance
- [ ] Inject network latency → broker latency watchdog triggers
- [ ] Corrupt market data → data quality checks catch it

## Go-Live Checklist

- [ ] DNS records configured (api.forex-ai-system.com)
- [ ] SSL certificate issued (Let's Encrypt)
- [ ] Prometheus + Grafana deployed
- [ ] Alert channels configured (PagerDuty/Slack/Email)
- [ ] On-call rotation established
- [ ] Runbook printed and accessible
- [ ] Database backup verified (restore tested)
- [ ] Rollback procedure tested
- [ ] Stakeholders notified
- [ ] Release tag created in Git
