#!/usr/bin/env bash
set -euo pipefail

# ============================================================
# Auto-Restart Supervisor for Paper Trading
# Monitors uvicorn and restarts on crash. Logs all events.
# ============================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_DIR"

PYTHON="$PROJECT_DIR/.venv/bin/python3"
SUPERVISOR_LOG="$PROJECT_DIR/logs/supervisor.log"
PID_FILE="$PROJECT_DIR/logs/uvicorn.pid"
HEARTBEAT_FILE="$PROJECT_DIR/logs/.heartbeat"

mkdir -p logs

log() {
    local level="$1"
    local msg="$2"
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] [$level] $msg" >> "$SUPERVISOR_LOG"
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] [$level] $msg"
}

is_api_healthy() {
    curl -sf http://localhost:8000/health > /dev/null 2>&1
}

start_service() {
    log "INFO" "Starting uvicorn..."
    nohup "$PYTHON" -m uvicorn forex_ai_system.main:app \
        --host 0.0.0.0 \
        --port 8000 \
        --log-level info \
        --no-reload \
        >> logs/uvicorn.log 2>&1 &
    local pid=$!
    echo $pid > "$PID_FILE"
    log "INFO" "uvicorn started with PID $pid"

    # Wait for it to become healthy
    for i in $(seq 1 30); do
        sleep 1
        if is_api_healthy; then
            log "INFO" "API is healthy after restart"
            return 0
        fi
    done

    log "WARN" "API did not become healthy within 30s, but process is running"
    return 0
}

stop_service() {
    if [ -f "$PID_FILE" ]; then
        local pid
        pid=$(cat "$PID_FILE" 2>/dev/null || echo "")
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            log "INFO" "Stopping uvicorn (PID $pid)..."
            kill "$pid" 2>/dev/null || true
            sleep 2
            # Force kill if still alive
            if kill -0 "$pid" 2>/dev/null; then
                kill -9 "$pid" 2>/dev/null || true
                log "WARN" "Force killed uvicorn (PID $pid)"
            fi
        fi
        rm -f "$PID_FILE"
    fi
}

# Check if we need to start fresh
if is_api_healthy; then
    log "INFO" "API is already running. Monitoring only."
else
    log "INFO" "API is not running. Starting..."
    start_service
fi

# Main monitoring loop
RESTART_COUNT=0
MAX_RESTARTS_PER_HOUR=5
RESTART_WINDOW_START=$(date +%s)
HEARTBEAT_INTERVAL=30

log "INFO" "Supervisor started. Monitoring every ${HEARTBEAT_INTERVAL}s."

while true; do
    sleep "$HEARTBEAT_INTERVAL"

    # Health check
    if ! is_api_healthy; then
        now=$(date +%s)

        # Rate-limit restarts
        if [ $((now - RESTART_WINDOW_START)) -gt 3600 ]; then
            RESTART_COUNT=0
            RESTART_WINDOW_START=$now
        fi

        if [ "$RESTART_COUNT" -ge "$MAX_RESTARTS_PER_HOUR" ]; then
            log "ERROR" "Max restarts per hour ($MAX_RESTARTS_PER_HOUR) exceeded."
            log "ERROR" "Giving up. Manual intervention required."
            echo "Supervisor gave up at $(date)" >> logs/supervisor.fatal
            exit 1
        fi

        log "WARN" "API health check FAILED. Restarting..."
        stop_service
        sleep 2
        start_service
        RESTART_COUNT=$((RESTART_COUNT + 1))
    else
        # Touch heartbeat file
        date +%s > "$HEARTBEAT_FILE"

        # Periodic paper session check (every 5 minutes)
        if [ $(( $(date +%s) % 300 )) -lt "$HEARTBEAT_INTERVAL" ]; then
            session_status=$(curl -sf http://localhost:8000/api/v1/validation/paper/status 2>/dev/null || echo '{"status":"error"}')
            active=$(echo "$session_status" | $PYTHON -c "import sys,json; print(json.load(sys.stdin).get('data',{}).get('active','false'))" 2>/dev/null || echo "false")
            if [ "$active" != "True" ]; then
                log "WARN" "Paper trading session is not active. Attempting restart..."
                curl -sf -X POST "http://localhost:8000/api/v1/validation/paper/start?duration_days=30&initial_balance=10000" > /dev/null 2>&1 || true
            fi
        fi
    fi
done
