#!/usr/bin/env bash
set -euo pipefail

# Forex AI System - Health Check Service
# Probes all services, computes health score, triggers failover modes
# Runs as a cron job every 30 seconds

API_BASE=${API_BASE:-http://localhost:8000}
ALERT_WEBHOOK=${ALERT_WEBHOOK:-""}
STATE_FILE=${STATE_FILE:-/tmp/forex-health-state.json}
LOG_FILE=${LOG_FILE:-/var/log/forex-ai/health-check.log}

log() { echo "[$(date +%H:%M:%S)] $*" >> "$LOG_FILE"; }
log_stdout() { echo "[$(date +%H:%M:%S)] $*"; }

# Service health check
check_service() {
    local name=$1
    local url=$2
    local timeout=${3:-5}

    local start
    start=$(date +%s%N)
    local http_code
    http_code=$(curl -s -o /dev/null -w "%{http_code}" --max-time "$timeout" "$url" 2>/dev/null || echo "000")
    local end
    end=$(date +%s%N)
    local latency=$(( (end - start) / 1000000 ))

    if [ "$http_code" = "200" ]; then
        echo "{\"name\":\"$name\",\"status\":\"up\",\"latency_ms\":$latency,\"http_code\":$http_code}"
    else
        echo "{\"name\":\"$name\",\"status\":\"down\",\"latency_ms\":$latency,\"http_code\":$http_code}"
    fi
}

# Query Prometheus for a metric
query_prometheus() {
    local query=$1
    local result
    result=$(curl -s "http://localhost:9090/api/v1/query?query=${query}" --max-time 5 2>/dev/null)
    echo "$result" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d['data']['result'][0]['value'][1])" 2>/dev/null || echo "0"
}

# Compute System Health Score (0-100)
compute_health_score() {
    local services_json=$1

    # Service availability weight: 20%
    local total_services
    total_services=$(echo "$services_json" | python3 -c "import sys,json; data=json.load(sys.stdin); print(len(data))")
    local up_services
    up_services=$(echo "$services_json" | python3 -c "import sys,json; data=json.load(sys.stdin); print(sum(1 for s in data if s['status']=='up'))")
    local service_score=0
    [ "$total_services" -gt 0 ] && service_score=$(( up_services * 100 / total_services ))

    # Broker latency weight: 15%
    local broker_latency
    broker_latency=$(query_prometheus "broker_latency_ms" 2>/dev/null || echo "0")
    local broker_score=100
    if [ "$(echo "$broker_latency > 0" | bc -l 2>/dev/null)" = "1" ]; then
        if [ "$(echo "$broker_latency > 5000" | bc -l)" = "1" ]; then
            broker_score=0
        elif [ "$(echo "$broker_latency > 1000" | bc -l)" = "1" ]; then
            broker_score=30
        elif [ "$(echo "$broker_latency > 500" | bc -l)" = "1" ]; then
            broker_score=50
        elif [ "$(echo "$broker_latency > 100" | bc -l)" = "1" ]; then
            broker_score=80
        fi
    fi

    # Error rate weight: 15%
    local error_rate
    error_rate=$(query_prometheus "rate(http_requests_total{status=~'5..'}[5m])/rate(http_requests_total[5m])*100" 2>/dev/null || echo "0")
    local error_score=100
    if [ "$(echo "$error_rate > 5" | bc -l)" = "1" ]; then
        error_score=0
    elif [ "$(echo "$error_rate > 2" | bc -l)" = "1" ]; then
        error_score=40
    elif [ "$(echo "$error_rate > 1" | bc -l)" = "1" ]; then
        error_score=70
    fi

    # Trade execution delay weight: 15%
    local exec_latency
    exec_latency=$(query_prometheus "trade_execution_latency" 2>/dev/null || echo "0")
    local exec_score=100
    if [ "$(echo "$exec_latency > 5000" | bc -l)" = "1" ]; then
        exec_score=20
    elif [ "$(echo "$exec_latency > 2000" | bc -l)" = "1" ]; then
        exec_score=50
    elif [ "$(echo "$exec_latency > 1000" | bc -l)" = "1" ]; then
        exec_score=80
    fi

    # Memory usage weight: 10%
    local mem_pct
    mem_pct=$(free | awk '/Mem:/ {printf "%.0f", $3/$2 * 100}' 2>/dev/null || echo "50")
    local mem_score=100
    [ "$mem_pct" -gt 90 ] && mem_score=10
    [ "$mem_pct" -gt 80 ] && mem_score=40
    [ "$mem_pct" -gt 70 ] && mem_score=70

    # CPU usage weight: 10%
    local cpu_pct
    cpu_pct=$(top -bn1 | grep "Cpu(s)" | awk '{print $2}' | cut -d. -f1 2>/dev/null || echo "50")
    local cpu_score=100
    [ "$cpu_pct" -gt 90 ] && cpu_score=10
    [ "$cpu_pct" -gt 80 ] && cpu_score=40
    [ "$cpu_pct" -gt 70 ] && cpu_score=70

    # Data feed stability weight: 10%
    local data_feed_stale
    data_feed_stale=$(query_prometheus "data_feed_stale_seconds" 2>/dev/null || echo "0")
    local data_score=100
    if [ "$(echo "$data_feed_stale > 120" | bc -l)" = "1" ]; then
        data_score=0
    elif [ "$(echo "$data_feed_stale > 60" | bc -l)" = "1" ]; then
        data_score=30
    elif [ "$(echo "$data_feed_stale > 30" | bc -l)" = "1" ]; then
        data_score=60
    fi

    # Signal delay weight: 5%
    local signal_delay
    signal_delay=$(query_prometheus "signal_generation_time_bucket" 2>/dev/null || echo "0")
    local signal_score=100
    local no_signal=0
    [ "$signal_delay" = "0" ] && no_signal=1

    # Weighted average
    local health_score
    health_score=$(
        echo "scale=2;
            $service_score * 0.20 +
            $broker_score * 0.15 +
            $error_score * 0.15 +
            $exec_score * 0.15 +
            $mem_score * 0.10 +
            $cpu_score * 0.10 +
            $data_score * 0.10 +
            $signal_score * 0.05" | bc -l
    )
    health_score=$(printf "%.0f" "$health_score")

    echo "{
        \"score\": $health_score,
        \"components\": {
            \"service_availability\": $service_score,
            \"broker_latency\": $broker_score,
            \"error_rate\": $error_score,
            \"execution_latency\": $exec_score,
            \"memory_usage\": $mem_score,
            \"cpu_usage\": $cpu_score,
            \"data_freshness\": $data_score,
            \"signal_delay\": $signal_score
        },
        \"raw\": {
            \"broker_latency_ms\": $broker_latency,
            \"error_rate_pct\": $error_rate,
            \"exec_latency_ms\": $exec_latency,
            \"memory_pct\": $mem_pct,
            \"cpu_pct\": $cpu_pct,
            \"data_stale_seconds\": $data_feed_stale
        }
    }"
}

# Determine system mode based on health score
determine_mode() {
    local score=$1
    if [ "$score" -ge 90 ]; then echo "EXCELLENT"
    elif [ "$score" -ge 70 ]; then echo "GOOD"
    elif [ "$score" -ge 50 ]; then echo "DEGRADED"
    elif [ "$score" -ge 30 ]; then echo "CRITICAL"
    else echo "EMERGENCY"
    fi
}

# Trigger alert via webhook
send_alert() {
    local message=$1
    local severity=$2
    if [ -n "$ALERT_WEBHOOK" ]; then
        curl -s -X POST "$ALERT_WEBHOOK" \
            -H "Content-Type: application/json" \
            -d "{\"text\":\"[$severity] $message\"}" \
            --max-time 5 2>/dev/null || true
    fi
}

# Main health check loop
main() {
    log_stdout "Running health check..."

    # Check all services
    local services
    services=$(python3 -c "
import json
services = [
    ('api_gateway', '${API_BASE}/health'),
    ('ai_core', '${API_BASE}/health/ai'),
    ('strategy', '${API_BASE}/health/strategy'),
    ('risk', '${API_BASE}/health/risk'),
    ('execution', '${API_BASE}/health/execute'),
    ('data', '${API_BASE}/health/data'),
    ('evaluation', '${API_BASE}/health/eval'),
    ('postgres', '${API_BASE}/health/db'),
    ('redis', '${API_BASE}/health/cache'),
]
results = []
for name, url in services:
    import subprocess
    result = subprocess.run(
        ['curl', '-s', '-o', '/dev/null', '-w', '%{http_code}', '--max-time', '5', url],
        capture_output=True, text=True, timeout=10
    )
    code = result.stdout.strip() or '000'
    latency = '0'
    if code == '200':
        latency_result = subprocess.run(
            ['curl', '-s', '-o', '/dev/null', '-w', '%{time_total}', '--max-time', '5', url],
            capture_output=True, text=True, timeout=10
        )
        latency = latency_result.stdout.strip() or '0'
    results.append({'name': name, 'status': 'up' if code == '200' else 'down', 'latency_ms': latency, 'http_code': code})
print(json.dumps(results))
")

    # Compute health score
    local health_json
    health_json=$(compute_health_score "$services")
    local score
    score=$(echo "$health_json" | python3 -c "import sys,json; print(json.load(sys.stdin)['score'])")
    local mode
    mode=$(determine_mode "$score")

    # Write state file
    echo "{
        \"timestamp\": \"$(date -u +%Y-%m-%dT%H:%M:%SZ)\",
        \"health_score\": $score,
        \"mode\": \"$mode\",
        \"services\": $services,
        \"components\": $(echo "$health_json" | python3 -c "import sys,json; print(json.dumps(json.load(sys.stdin)['components']))")
    }" > "$STATE_FILE"

    log "Health Score: $score | Mode: $mode"

    # Alert on critical health
    if [ "$score" -lt 50 ]; then
        send_alert "Health score dropped to $score (mode: $mode)" "CRITICAL"
    elif [ "$score" -lt 70 ]; then
        send_alert "Health score at $score (mode: $mode)" "WARNING"
    fi

    # Optionally push to Prometheus Pushgateway
    if [ -n "${PUSHGATEWAY_URL:-}" ]; then
        cat <<EOF | curl -s --data-binary @- "${PUSHGATEWAY_URL}/metrics/job/health_check" --max-time 5 2>/dev/null || true
# HELP system_health_score Overall system health score
# TYPE system_health_score gauge
system_health_score $score
EOF
    fi

    log_stdout "Health Score: $score/100 — Mode: $mode"
}

main
