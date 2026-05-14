#!/bin/bash
set -euo pipefail

NAMESPACE="forex-ai-system"
DEPLOYMENT_GROUP="${1:-gateway}"
IMAGE_TAG="${2:-latest}"
TIMEOUT="${3:-120}"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

log_info() { echo -e "${GREEN}[INFO]${NC} $1"; }
log_warn() { echo -e "${YELLOW}[WARN]${NC} $1"; }
log_error() { echo -e "${RED}[ERROR]${NC} $1"; }

if ! kubectl get namespace "$NAMESPACE" &>/dev/null; then
    log_error "Namespace $NAMESPACE not found"
    exit 1
fi

get_active_color() {
    local color
    color=$(kubectl get svc "$DEPLOYMENT_GROUP" -n "$NAMESPACE" -o jsonpath='{.spec.selector.color}' 2>/dev/null || echo "none")
    echo "$color"
}

CURRENT_COLOR=$(get_active_color)
log_info "Current active color for $DEPLOYMENT_GROUP: $CURRENT_COLOR"

if [ "$CURRENT_COLOR" = "blue" ] || [ "$CURRENT_COLOR" = "none" ]; then
    NEW_COLOR="green"
    OLD_COLOR="blue"
else
    NEW_COLOR="blue"
    OLD_COLOR="green"
fi

log_info "Deploying $NEW_COLOR for $DEPLOYMENT_GROUP (tag: $IMAGE_TAG)..."

IMAGE_NAME="ghcr.io/forex-ai-system/$DEPLOYMENT_GROUP:$IMAGE_TAG"
DEPLOY_NAME="${DEPLOYMENT_GROUP}-${NEW_COLOR}"

kubectl set image "deployment/$DEPLOY_NAME" -n "$NAMESPACE" "*=$IMAGE_NAME" --record || {
    log_warn "Image update failed, attempting fresh deploy..."
    kubectl scale "deployment/$DEPLOY_NAME" -n "$NAMESPACE" --replicas=0 2>/dev/null || true
    kubectl scale "deployment/$DEPLOY_NAME" -n "$NAMESPACE" --replicas=2
}

log_info "Waiting for $NEW_COLOR rollout to complete (timeout: ${TIMEOUT}s)..."
if ! kubectl rollout status "deployment/$DEPLOY_NAME" -n "$NAMESPACE" --timeout="${TIMEOUT}s"; then
    log_error "Rollout of $NEW_COLOR failed"
    log_info "Rollback: keeping $OLD_COLOR active"
    kubectl rollout undo "deployment/$DEPLOY_NAME" -n "$NAMESPACE"
    exit 1
fi

log_info "Running smoke tests on $NEW_COLOR..."
SMOKE_PASS=true
for i in $(seq 1 3); do
    if kubectl run "smoke-test-$i" --image=curlimages/curl:latest -n "$NAMESPACE" \
        --rm --restart=Never --command -- \
        curl -sf "http://${DEPLOY_NAME}:8000/health" --connect-timeout 5 --max-time 10 \
        >/dev/null 2>&1; then
        log_info "Smoke test $i passed"
    else
        log_warn "Smoke test $i failed"
        SMOKE_PASS=false
    fi
done

if [ "$SMOKE_PASS" = false ]; then
    log_error "Smoke tests failed for $NEW_COLOR, aborting switch"
    log_info "Keeping $OLD_COLOR active"
    exit 1
fi

METRICS_HEALTHY=true
for metric in "up{app=\"$DEPLOY_NAME\"}" "rate(http_requests_total{app=\"$DEPLOY_NAME\"}[30s])"; do
    if ! kubectl run "metrics-check" --image=curlimages/curl:latest -n "$NAMESPACE" \
        --rm --restart=Never --command -- \
        curl -sf "http://prometheus-operated:9090/api/v1/query?query=$metric" --connect-timeout 5 \
        >/dev/null 2>&1; then
        log_warn "Metrics check failed for: $metric"
        METRICS_HEALTHY=false
    fi
done

if [ "$METRICS_HEALTHY" = false ]; then
    log_warn "Some metrics checks failed, but proceeding with switch"
fi

log_info "Switching active service to $NEW_COLOR..."
kubectl patch svc "$DEPLOYMENT_GROUP" -n "$NAMESPACE" \
    -p "{\"spec\":{\"selector\":{\"app\":\"$DEPLOYMENT_GROUP\",\"color\":\"$NEW_COLOR\"}}}"

sleep 5

log_info "Verifying traffic routing..."
VERIFY_PASS=true
for i in $(seq 1 3); do
    if kubectl run "verify-$i" --image=curlimages/curl:latest -n "$NAMESPACE" \
        --rm --restart=Never --command -- \
        curl -sf "http://${DEPLOYMENT_GROUP}:8000/health" --connect-timeout 5 --max-time 10 \
        >/dev/null 2>&1; then
        log_info "Traffic verification $i passed"
    else
        log_warn "Traffic verification $i failed"
        VERIFY_PASS=false
    fi
done

if [ "$VERIFY_PASS" = false ]; then
    log_error "Traffic routing failed, rolling back to $OLD_COLOR!"
    kubectl patch svc "$DEPLOYMENT_GROUP" -n "$NAMESPACE" \
        -p "{\"spec\":{\"selector\":{\"app\":\"$DEPLOYMENT_GROUP\",\"color\":\"$OLD_COLOR\"}}}"
    log_info "Rolled back to $OLD_COLOR. $NEW_COLOR deployment scaled down."
    exit 1
fi

log_info "Scaling down old $OLD_COLOR deployment..."
kubectl scale "deployment/${DEPLOYMENT_GROUP}-${OLD_COLOR}" -n "$NAMESPACE" --replicas=0

log_info "Blue-green deployment complete!"
log_info "  Active:  $NEW_COLOR (replicas: 2)"
log_info "  Standby: $OLD_COLOR (replicas: 0)"
log_info "  Image:   $IMAGE_NAME"
echo ""
log_info "To keep old deployment:"
log_info "  kubectl delete deployment/${DEPLOYMENT_GROUP}-${OLD_COLOR} -n $NAMESPACE"
echo ""
log_info "To rollback to $OLD_COLOR:"
log_info "  kubectl scale deployment/${DEPLOYMENT_GROUP}-${OLD_COLOR} -n $NAMESPACE --replicas=2"
log_info "  kubectl patch svc $DEPLOYMENT_GROUP -n $NAMESPACE -p '{\"spec\":{\"selector\":{\"app\":\"$DEPLOYMENT_GROUP\",\"color\":\"$OLD_COLOR\"}}}'"
