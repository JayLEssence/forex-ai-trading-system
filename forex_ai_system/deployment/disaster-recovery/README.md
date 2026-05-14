# Disaster Recovery Plan

## Recovery Objectives
- **RPO (Recovery Point Objective)**: 5 minutes
- **RTO (Recovery Time Objective)**: 30 minutes

## Failure Scenarios & Response

### 1. Application Pod Crash
**Symptoms**: 5xx errors, health check failures, pod CrashLoopBackOff
**Response**:
1. Check pod logs: `kubectl logs -f pod/forex-ai-app-xxxxx -n forex-ai-system`
2. Verify resource limits not exceeded: `kubectl describe pod/forex-ai-app-xxxxx -n forex-ai-system`
3. Rolling restart: `kubectl rollout restart deployment/forex-ai-app -n forex-ai-system`
4. If persistent: rollback to previous version

### 2. Database Failure
**Symptoms**: Connection errors, degraded component status
**Response**:
1. Check PostgreSQL pod: `kubectl get pods -l app=postgres -n forex-ai-system`
2. Verify PVC is mounted: `kubectl describe pvc postgres-data-postgres-0 -n forex-ai-system`
3. If corrupt: restore from latest backup
   ```bash
   kubectl exec -it postgres-0 -n forex-ai-system -- pg_restore -U forex_user -d forex_ai_db /backup/latest.dump
   ```
4. If PVC lost: reattach or restore from off-site backup

### 3. Redis Failure
**Symptoms**: Cache misses, rate limiting disabled, Celery tasks fail
**Response**:
1. System auto-degrades to in-memory cache (graceful degradation)
2. Restart Redis: `kubectl rollout restart statefulset/redis -n forex-ai-system`
3. Verify connectivity: `kubectl exec -it deploy/forex-ai-app -n forex-ai-system -- redis-cli -h redis ping`

### 4. Complete Cluster Outage
**Response**:
1. Restore from backup to new cluster
2. Apply K8s manifests in order:
   ```bash
   kubectl apply -f k8s/namespace.yaml
   kubectl apply -f k8s/configmap.yaml
   kubectl apply -f k8s/secrets.yaml
   kubectl apply -f k8s/postgres-statefulset.yaml
   kubectl apply -f k8s/redis-statefulset.yaml
   kubectl apply -f k8s/deployment.yaml
   kubectl apply -f k8s/hpa.yaml
   kubectl apply -f k8s/ingress.yaml
   ```
3. Restore database from off-site backup
4. Verify health endpoint returns 200

### 5. Broker (MT5) Disconnect
**Symptoms**: Market data unavailable, trade execution failures
**Response**:
1. System auto-failover to YFinance provider
2. System auto-degrades to simulated execution
3. Monitor broker_failover health metrics
4. Manual intervention: restart MT5 terminal or check credentials

### 6. Data Corruption
**Symptoms**: Invalid signals, calculation errors, NaN values in market data
**Response**:
1. Isolate corrupted data source
2. Restore clean data from backup
3. Re-run backtests to validate fix
4. System auto-degrades affected components

## Monitoring & Alerts

### Critical Alerts (PagerDuty/Email/Slack)
- Pod CrashLoopBackOff
- Database connection failure > 5 minutes
- Redis connection failure > 5 minutes
- API error rate > 5% over 5 minutes
- ML model prediction failure rate > 50%

### Warning Alerts
- CPU > 80% for 10 minutes
- Memory > 85% for 10 minutes
- Database connection pool exhaustion
- Celery task queue backlog > 1000
- Broker latency > 1000ms

## Communication Plan
1. **Tier 1 (Automated)**: System auto-degrades, logs incident
2. **Tier 2 (DevOps)**: PagerDuty alert to on-call engineer
3. **Tier 3 (Escalation)**: Incident commander coordinates recovery
4. **Post-Mortem**: Root cause analysis within 48 hours
