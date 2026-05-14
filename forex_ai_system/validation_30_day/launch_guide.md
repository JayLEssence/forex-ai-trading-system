# 30-Day Paper Trading Launch Guide

## Prerequisites

| Requirement | Check |
|-------------|-------|
| Python 3.12+ installed | `python3 --version` |
| Virtual environment created | `.venv/bin/python3 --version` |
| Dependencies installed | `pip install -e ".[dev]"` |
| `.env` file with valid keys | See `.env.example` |
| PostgreSQL running (or SQLite) | `pg_isready` or sqlite3 available |
| Redis running (optional, for Celery) | `redis-cli ping` |

## Step 1: Verify the System

```bash
cd forex_ai_system

# Run all tests
.venv/bin/python3 -m pytest tests/ -v --tb=short

# Run lint check
.venv/bin/python3 -m ruff check forex_ai_system/

# Verify validation modules load
.venv/bin/python3 -c "
from forex_ai_system.validation.paper_trading_manager import PaperTradingManager
from forex_ai_system.validation.readiness_scorer import ReadinessScorer
from forex_ai_system.validation.go_no_go import GoNoGoEngine
from forex_ai_system.validation.reporter import DailyValidationReporter
from forex_ai_system.monitoring.execution_quality import ExecutionQualityMonitor
print('All modules OK')
"
```

## Step 2: Set Up the Environment

```bash
# Copy and edit the .env file
cp .env.example .env

# Edit .env with your settings:
# - SECRET_KEY: generate with `python -c "import secrets; print(secrets.token_hex(32))"`
# - JWT_SECRET_KEY: same
# - ENVIRONMENT=development (or staging, NOT production)
# - ALLOW_TRADING=false
# - DEMO_MODE=true
# - DATABASE_URL=sqlite+aiosqlite:///./data/paper_trading.db
```

## Step 3: Install Crontab Entries

Run this to install all scheduled jobs:

```bash
./validation_30_day/install_crontab.sh
```

This sets up:
- **Every 15 min**: Anomaly detector
- **Hourly**: Health check
- **Daily (23:45 UTC)**: Daily archive + report
- **Weekly (Monday 06:00 UTC)**: Weekly summary

## Step 4: Start Services Manually (First Launch)

```bash
# Start the API and paper trading session
./validation_30_day/start.sh
```

## Step 5: Start the Supervisor

```bash
# In a separate terminal or tmux/screen session
./validation_30_day/supervisor.sh
```

Or use a terminal multiplexer:

```bash
# Using tmux
tmux new-session -s supervisor -d './validation_30_day/supervisor.sh'
tmux new-session -s app -d './validation_30_day/start.sh'
```

## Step 6: Verify Everything is Running

```bash
# Check health
curl http://localhost:8000/health

# Check paper trading status
curl http://localhost:8000/api/v1/validation/paper/status

# Check readiness
curl http://localhost:8000/api/v1/validation/readiness

# Check go/no-go
curl http://localhost:8000/api/v1/validation/go-no-go

# Open dashboard in browser
open http://localhost:8000/static/paper_validation.html
```

## Step 7: Daily Operations

Follow the checklist at `validation_30_day/checklist.md`.

**Quick daily check:**
```bash
# Every morning
curl http://localhost:8000/health
curl http://localhost:8000/api/v1/validation/readiness
curl http://localhost:8000/api/v1/validation/go-no-go
cat reports/daily/$(date +%Y-%m-%d)_report.md 2>/dev/null || echo "No report yet"
```

## Step 8: Stopping the System

```bash
# Graceful stop
curl -X POST http://localhost:8000/api/v1/validation/paper/stop

# Stop supervisor
pkill -f supervisor.sh

# Stop API
kill $(cat logs/uvicorn.pid 2>/dev/null) 2>/dev/null || pkill -f uvicorn
```

## Step 9: Post-30-Day Wrap-Up

```bash
# Export all data
tar -czf reports/30day_export_$(date +%Y%m%d).tar.gz \
    reports/daily/ \
    reports/weekly/ \
    reports/archives/ \
    reports/paper_sessions/ \
    logs/

# Generate final summary
python -c "
from forex_ai_system.validation.paper_trading_manager import get_paper_manager
from forex_ai_system.validation.readiness_scorer import get_readiness_scorer
from forex_ai_system.validation.go_no_go import get_go_no_go
mgr = get_paper_manager()
if mgr and mgr.session:
    s = mgr.session
    print('=== 30-Day Summary ===')
    print(f'Session: {s.session_id}')
    print(f'Duration: {s.duration_hours:.1f}h')
    print(f'Trades: {s.total_trades}')
    print(f'Win Rate: {s.win_rate:.1f}%')
    print(f'PnL: \${s.total_pnl:.2f}')
    print(f'Return: {((s.current_balance-s.initial_balance)/s.initial_balance*100):.2f}%')
    print(f'Max Drawdown: {s.max_drawdown_pct:.2f}%')
"
```

## Troubleshooting

### API won't start
```
Check: .env has valid SECRET_KEY (32+ chars)
Check: PostgreSQL is running
Check: Port 8000 is not in use: lsof -i :8000
Check: logs/uvicorn.log for error details
```

### Paper trading session won't start
```
Check: API is healthy: curl http://localhost:8000/health
Check: Previous session was stopped
Check: logs/system.log for paper_trading_manager errors
```

### Supervisor keeps restarting
```
Check: logs/supervisor.log for restart reason
Check: logs/uvicorn.log for crash details
Check: System resources: free -m, df -h
```

### Anomaly detector false positives
```
Edit thresholds in validation_30_day/anomaly_detector.py
Review AnomalyThresholds class and adjust for your environment
```

## Service Architecture

```
┌─────────────────────────────────────────────────┐
│                  Supervisor                      │
│  (auto-restart, health check every 30s)         │
├─────────────────────────────────────────────────┤
│                                                   │
│  ┌────────────────────┐  ┌────────────────────┐  │
│  │  uvicorn (FastAPI) │  │  Celery Worker     │  │
│  │  Port 8000         │  │  (background tasks)│  │
│  │  - API endpoints   │  │  - signal gen      │  │
│  │  - Paper trading   │  │  - health checks   │  │
│  │  - Validation      │  │  - data collection │  │
│  │  - Dashboard       │  │                     │  │
│  └────────────────────┘  └────────────────────┘  │
│                                                   │
│  ┌────────────────────┐  ┌────────────────────┐  │
│  │  PostgreSQL/SQLite │  │  Redis (optional)  │  │
│  │  - Trade data      │  │  - Celery broker   │  │
│  │  - Sessions        │  │  - Cache           │  │
│  │  - Config          │  │                     │  │
│  └────────────────────┘  └────────────────────┘  │
│                                                   │
│  ┌──────────────────────────────────────────┐    │
│  │  Cron Jobs                               │    │
│  │  ──────────────────────────────────────  │    │
│  │  */15 * * * *  anomaly_detector.py       │    │
│  │  45 23 * * *   daily_archive.sh          │    │
│  │  0 6 * * 1    weekly_summary.sh          │    │
│  └──────────────────────────────────────────┘    │
└─────────────────────────────────────────────────┘
```
