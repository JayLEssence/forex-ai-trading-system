#!/bin/bash
set -euo pipefail

NAMESPACE="forex-ai-system"
ACTIVE_COLOR=$(kubectl get svc gateway -n "$NAMESPACE" -o jsonpath='{.spec.selector.color}')
echo "Current active color: $ACTIVE_COLOR"

if [ "$ACTIVE_COLOR" = "blue" ]; then
  NEW_COLOR="green"
else
  NEW_COLOR="blue"
fi

echo "Switching to $NEW_COLOR..."

echo "Checking $NEW_COLOR deployment readiness..."
kubectl rollout status deployment/gateway-$NEW_COLOR -n "$NAMESPACE" --timeout=120s

echo "Pre-warming $NEW_COLOR service connections..."
for i in $(seq 1 5); do
  kubectl run warmup-$i --image=curlimages/curl:latest -n "$NAMESPACE" \
    --rm --restart=Never --command -- curl -sf http://gateway-$NEW_COLOR:8000/health \
    --connect-timeout 5 --max-time 10 2>/dev/null || true
done

echo "Updating active service selector to $NEW_COLOR..."
kubectl patch svc gateway -n "$NAMESPACE" -p "{\"spec\":{\"selector\":{\"app\":\"gateway\",\"color\":\"$NEW_COLOR\"}}}"

echo "Verifying traffic routes to $NEW_COLOR..."
sleep 3
kubectl run verify-route --image=curlimages/curl:latest -n "$NAMESPACE" \
  --rm --restart=Never --command -- curl -sf http://gateway:8000/health \
  --connect-timeout 5 --max-time 10

echo "Scaling down old $ACTIVE_COLOR deployment..."
kubectl scale deployment/gateway-$ACTIVE_COLOR -n "$NAMESPACE" --replicas=0

echo "Blue-green switch complete: $ACTIVE_COLOR -> $NEW_COLOR"
echo "Old deployment gateway-$ACTIVE_COLOR scaled to 0. To decommission:"
echo "  kubectl delete deployment gateway-$ACTIVE_COLOR -n $NAMESPACE"
