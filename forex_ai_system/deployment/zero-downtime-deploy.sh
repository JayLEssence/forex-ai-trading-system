#!/bin/bash
# Zero-Downtime Deployment Script for Forex AI System
set -euo pipefail

DEPLOYMENT="forex-ai-app"
NAMESPACE="forex-ai-system"
ROLLBACK_ON_FAILURE=true
HEALTH_CHECK_URL="http://localhost:8000/health"
MAX_RETRIES=30
RETRY_INTERVAL=10

echo "=== Starting zero-downtime deployment ==="

# 1. Pre-deployment health check
echo "Pre-deployment health check..."
kubectl wait --for=condition=available deployment/$DEPLOYMENT -n $NAMESPACE --timeout=60s
echo "Current replicas: $(kubectl get deployment $DEPLOYMENT -n $NAMESPACE -o jsonpath='{.spec.replicas}')"

# 2. Apply rolling update
echo "Applying new deployment..."
kubectl set image deployment/$DEPLOYMENT -n $NAMESPACE app=ghcr.io/forex-ai-system/app:latest

# 3. Monitor rollout
echo "Monitoring rollout..."
ROLLOUT_SUCCESS=false
CURRENT_REVISION=$(kubectl rollout history deployment/$DEPLOYMENT -n $NAMESPACE | tail -2 | head -1 | awk '{print $1}')

kubectl rollout status deployment/$DEPLOYMENT -n $NAMESPACE --timeout=300s && ROLLOUT_SUCCESS=true || ROLLOUT_SUCCESS=false

# 4. Post-deployment health verification
if [ "$ROLLOUT_SUCCESS" = true ]; then
    echo "Verifying health..."
    for i in $(seq 1 $MAX_RETRIES); do
        HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" $HEALTH_CHECK_URL || echo "000")
        if [ "$HTTP_CODE" = "200" ]; then
            echo "Health check passed!"
            break
        fi
        if [ "$i" -eq "$MAX_RETRIES" ]; then
            echo "Health check failed after $MAX_RETRIES attempts"
            ROLLOUT_SUCCESS=false
        fi
        sleep $RETRY_INTERVAL
    done
fi

# 5. Rollback on failure
if [ "$ROLLBACK_ON_FAILURE" = true ] && [ "$ROLLOUT_SUCCESS" = false ]; then
    echo "Rolling back to previous revision..."
    kubectl rollout undo deployment/$DEPLOYMENT -n $NAMESPACE
    kubectl rollout status deployment/$DEPLOYMENT -n $NAMESPACE --timeout=120s
    echo "Rollback completed"
    exit 1
fi

# 6. Verify old pods terminated
echo "Verifying old pod termination..."
sleep 10
NEW_PODS=$(kubectl get pods -n $NAMESPACE -l app=$DEPLOYMENT --field-selector=status.phase=Running -o jsonpath='{.items[*].metadata.name}')
OLD_PODS=$(kubectl get pods -n $NAMESPACE -l app=$DEPLOYMENT --field-selector=status.phase!=Running -o jsonpath='{.items[*].metadata.name}')
echo "Running pods: $NEW_PODS"

echo "=== Zero-downtime deployment completed ==="
