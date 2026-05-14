#!/usr/bin/env bash
set -euo pipefail

# ============================================================
# 30-Day Paper Trading Launch Script
# Starts all required services for continuous paper trading
# ============================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_DIR"

# Color output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
CYAN='\033[0;36m'
NC='\033[0m'

log_info()  { echo -e "${GREEN}[INFO]${NC}  $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC}  $*"; }
log_error() { echo -e "${RED}[ERROR]${NC} $*"; }
log_step()  { echo -e "\n${CYAN}==>${NC} $*"; }

# Ensure we're in the project venv
PYTHON="$PROJECT_DIR/.venv/bin/python3"
if [ ! -f "$PYTHON" ]; then
    log_error "Virtual environment not found at $PYTHON"
    log_error "Run: pip install -e ."
    exit 1
fi

# Source the .env file if it exists
if [ -f "$PROJECT_DIR/.env" ]; then
    set -a
    # shellcheck disable=SC1091
    source "$PROJECT_DIR/.env"
    set +a
    log_info "Loaded environment from .env"
fi

export PYTHONPATH="$PROJECT_DIR:$PYTHONPATH"

# Ensure required directories exist
mkdir -p logs reports/daily reports/weekly reports/paper_sessions reports/anomalies data

# ------- Dependency Checks -------
log_step "Checking dependencies"

$PYTHON -c "
import aiosqlite, fastapi, uvicorn, sqlalchemy, loguru, pydantic, httpx
print('All core dependencies OK')
" 2>&1 || {
    log_error "Missing dependencies. Run: pip install -e \".[dev]\""
    exit 1
}

# ------- Environment Checks -------
log_step "Checking environment"

if [ ! -f "$PROJECT_DIR/.env" ]; then
    log_warn "No .env file found. Using defaults (development mode)."
    log_warn "Create .env from .env.example for production-like settings."
fi

# ------- Database Initialization -------
log_step "Initializing database"

$PYTHON -c "
import asyncio
from forex_ai_system.database.session import init_db
asyncio.run(init_db())
print('Database initialized OK')
" 2>&1 || log_warn "Database init failed (may not be needed if using SQLite)"

# ------- Alembic Migrations -------
log_step "Checking database migrations"

if [ -f "$PROJECT_DIR/alembic.ini" ]; then
    $PYTHON -m alembic upgrade head 2>&1 || log_warn "Alembic migrations skipped"
else
    log_info "No alembic.ini found, skipping migrations"
fi

# ------- Verify Validation Modules -------
log_step "Verifying validation modules"

$PYTHON -c "
from forex_ai_system.validation.paper_trading_manager import PaperTradingManager
from forex_ai_system.validation.readiness_scorer import ReadinessScorer
from forex_ai_system.validation.go_no_go import GoNoGoEngine
from forex_ai_system.validation.reporter import DailyValidationReporter
from forex_ai_system.monitoring.execution_quality import ExecutionQualityMonitor
print('All validation modules load OK')
" 2>&1 || {
    log_error "Validation modules failed to load"
    exit 1
}

# ------- Run Tests -------
log_step "Running validation tests (quick smoke)"

$PYTHON -m pytest tests/validation/ --tb=short -q 2>&1 | tail -5 || {
    log_warn "Some validation tests failed, but continuing..."
}

log_step "Running core tests (quick smoke)"

$PYTHON -m pytest tests/ --tb=line -q 2>&1 | tail -3 || {
    log_warn "Some tests failed. Check output above."
}

# ------- Start Services -------
log_step "Starting services"

# Kill any existing processes on our ports
for port in 8000; do
    pid=$(lsof -ti :$port 2>/dev/null || true)
    if [ -n "$pid" ]; then
        log_warn "Port $port is in use (PID $pid). Stopping..."
        kill "$pid" 2>/dev/null || true
        sleep 1
    fi
done

# Start the main API service
log_info "Starting FastAPI (uvicorn) on port 8000..."
nohup "$PYTHON" -m uvicorn forex_ai_system.main:app \
    --host 0.0.0.0 \
    --port 8000 \
    --log-level info \
    --no-reload \
    > logs/uvicorn.log 2>&1 &
UVICORN_PID=$!
echo $UVICORN_PID > logs/uvicorn.pid
log_info "uvicorn PID: $UVICORN_PID"

# Wait for service to become healthy
log_info "Waiting for API to become healthy..."
for i in $(seq 1 30); do
    sleep 1
    if curl -sf http://localhost:8000/health > /dev/null 2>&1; then
        log_info "API is healthy!"
        break
    fi
    if [ "$i" -eq 30 ]; then
        log_error "API failed to start within 30 seconds"
        log_error "Check logs/uvicorn.log for details"
        exit 1
    fi
done

# Start the paper trading session
log_step "Starting paper trading session"

SESSION_RESPONSE=$(curl -sf -X POST \
    "http://localhost:8000/api/v1/validation/paper/start?duration_days=30&initial_balance=10000" \
    2>/dev/null || echo '{"error":"failed"}')

if echo "$SESSION_RESPONSE" | $PYTHON -c "import sys,json; d=json.load(sys.stdin); sys.exit(0 if d.get('status')=='ok' else 1)" 2>/dev/null; then
    SESSION_ID=$(echo "$SESSION_RESPONSE" | $PYTHON -c "import sys,json; print(json.load(sys.stdin)['data']['session_id'])")
    log_info "Paper trading session started: $SESSION_ID"
else
    log_warn "Failed to start paper trading session. Start manually:"
    log_warn "  curl -X POST 'http://localhost:8000/api/v1/validation/paper/start?duration_days=30&initial_balance=10000'"
fi

# ------- Summary -------
log_step "Launch complete"
echo ""
echo -e "  ${GREEN}API:${NC}           http://localhost:8000"
echo -e "  ${GREEN}Health:${NC}        http://localhost:8000/health"
echo -e "  ${GREEN}Docs:${NC}          http://localhost:8000/docs"
echo -e "  ${GREEN}Dashboard:${NC}     http://localhost:8000/static/paper_validation.html"
echo -e "  ${GREEN}Readiness:${NC}     http://localhost:8000/api/v1/validation/readiness"
echo -e "  ${GREEN}Go/No-Go:${NC}      http://localhost:8000/api/v1/validation/go-no-go"
echo -e "  ${GREEN}Logs:${NC}          $PROJECT_DIR/logs/"
echo -e "  ${GREEN}Reports:${NC}       $PROJECT_DIR/reports/"
echo -e "  ${GREEN}PID file:${NC}      logs/uvicorn.pid ($UVICORN_PID)"
echo ""
log_info "Paper trading validation cycle is running."
log_info "Start supervisor: ./validation_30_day/supervisor.sh"
log_info "Stop services:    kill \$(cat logs/uvicorn.pid)"
