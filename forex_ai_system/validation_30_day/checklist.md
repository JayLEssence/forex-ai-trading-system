# 30-Day Paper Trading Deployment Checklist

## Pre-Launch Verification

### Environment
- [ ] `.env` file exists at project root with valid `SECRET_KEY` (32+ chars) and `JWT_SECRET_KEY` (32+ chars)
- [ ] `ENVIRONMENT=development` or `ENVIRONMENT=staging` (NOT production)
- [ ] `ALLOW_TRADING=false` (paper trading only)
- [ ] `DEMO_MODE=true`
- [ ] `DATABASE_URL` points to a reachable PostgreSQL or SQLite instance
- [ ] `DATABASE_URL_SYNC` matches `DATABASE_URL` driver
- [ ] `REDIS_URL` / `CELERY_BROKER_URL` / `CELERY_RESULT_BACKEND` are reachable (or commented out if not using Celery)

### Database
- [ ] Database server is running
- [ ] Alembic migrations applied: `alembic upgrade head`
- [ ] Test DB connection: `python -c "from forex_ai_system.database.session import init_db; import asyncio; asyncio.run(init_db())"`

### Dependencies
- [ ] Virtual environment activated: `.venv/bin/python3`
- [ ] All dependencies installed: `pip install -e ".[dev]"`
- [ ] `aiosqlite` available: `python -c "import aiosqlite"`
- [ ] Ruff available: `ruff --version`

### Validation Modules
- [ ] Paper trading manager imports without error: `python -c "from forex_ai_system.validation.paper_trading_manager import PaperTradingManager"`
- [ ] Readiness scorer imports without error: `python -c "from forex_ai_system.validation.readiness_scorer import ReadinessScorer"`
- [ ] Go/no-go engine imports without error: `python -c "from forex_ai_system.validation.go_no_go import GoNoGoEngine"`
- [ ] Daily reporter imports without error: `python -c "from forex_ai_system.validation.reporter import DailyValidationReporter"`
- [ ] Execution quality monitor imports without error: `python -c "from forex_ai_system.monitoring.execution_quality import ExecutionQualityMonitor"`

### Tests
- [ ] All tests pass: `pytest tests/ -v --tb=short`
- [ ] No unexpected test failures
- [ ] All validation-specific tests pass: `pytest tests/validation/ -v`

### Lint
- [ ] No new lint errors: `ruff check forex_ai_system/`
- [ ] Only pre-existing E501 / N806 errors remain (excluded modules)

## Launch Day

### Infrastructure
- [ ] Supervisor script is running: `./validation_30_day/supervisor.sh`
- [ ] API service is responding: `curl http://localhost:8000/health`
- [ ] Paper trading session started: `curl -X POST "http://localhost:8000/api/v1/validation/paper/start?duration_days=30&initial_balance=10000"`
- [ ] Validation scheduler is active: `curl http://localhost:8000/api/v1/validation/status`
- [ ] Daily archival cron is installed: `crontab -l | grep daily_archive`
- [ ] Weekly summary cron is installed: `crontab -l | grep weekly_summary`
- [ ] Anomaly detector cron is installed: `crontab -l | grep anomaly_detector`

### Monitoring
- [ ] Health check endpoint returns 200
- [ ] Readiness score API responds: `curl http://localhost:8000/api/v1/validation/readiness`
- [ ] Go/no-go API responds: `curl http://localhost:8000/api/v1/validation/go-no-go`
- [ ] Dashboard is accessible: `curl http://localhost:8000/static/paper_validation.html`
- [ ] Logs directory writable: `touch logs/.write_test && rm logs/.write_test`
- [ ] Reports directory writable: `touch reports/.write_test && rm reports/.write_test`

### Alerts
- [ ] Telegram bot token is configured (optional)
- [ ] Administrator IDs configured for alerts (optional)
- [ ] Anomaly detector thresholds reviewed
- [ ] Emergency stop procedure documented and accessible

## Daily Operations

### Morning (09:00 UTC)
- [ ] Check system health: `curl http://localhost:8000/health`
- [ ] Review previous day's report: `cat reports/daily/<YYYY-MM-DD>_report.md`
- [ ] Check readiness score: `curl http://localhost:8000/api/v1/validation/readiness`
- [ ] Check go/no-go decision: `curl http://localhost:8000/api/v1/validation/go-no-go`
- [ ] Verify paper trading is still running: `curl http://localhost:8000/api/v1/validation/paper/status`
- [ ] Check for anomalies: `cat reports/anomalies/latest.json 2>/dev/null || echo "No anomalies"`
- [ ] Verify logs are rotating: `ls -la logs/system.log* | wc -l`

### Evening (21:00 UTC)
- [ ] Check today's P&L: `curl http://localhost:8000/api/v1/validation/paper/status`
- [ ] Verify daily archive completed: `ls reports/daily/<YYYY-MM-DD>*`
- [ ] Confirm supervisor is still running: `ps aux | grep supervisor.sh`
- [ ] Check for any error spikes: `tail -50 logs/errors.log | grep -c ERROR`
- [ ] Record daily observations in validation journal

## Weekly Operations

### Every Monday
- [ ] Read weekly summary report: `cat reports/weekly/week_<N>_summary.md`
- [ ] Review win rate trend over past 7 days
- [ ] Review drawdown trend
- [ ] Readiness score 7-day trend
- [ ] Check anomaly log for the week
- [ ] Review execution quality metrics (latency, slippage)
- [ ] Verify disk usage: `df -h | grep -E '(data|logs|reports)'`
- [ ] Plan any adjustments for the coming week

### Incident Response
- [ ] Paper trading manager stopped unexpectedly: Restart via `./validation_30_day/start.sh`
- [ ] Readiness score drops below 50: Investigate cause, trigger intervention if needed
- [ ] Drawdown exceeds 20%: Trigger emergency stop, review strategy
- [ ] Anomaly detected: Investigate signal burst or unusual loss pattern
- [ ] API unreachable: Check supervisor status, restart services
- [ ] Database connection lost: Restart PostgreSQL, re-run migrations

## Post-30-Day Wrap-Up

- [ ] Stop paper trading session: `curl -X POST http://localhost:8000/api/v1/validation/paper/stop`
- [ ] Export all reports: `tar -czf reports/30day_export_<DATE>.tar.gz reports/daily/ reports/weekly/ reports/anomalies/`
- [ ] Export logs: `tar -czf logs/30day_logs_<DATE>.tar.gz logs/`
- [ ] Generate final readiness summary
- [ ] Compile 30-day performance report
- [ ] Decision: GO / HOLD / NO-GO for live deployment

## Emergency Stop Procedure

1. Stop paper session gently:
   ```bash
   curl -X POST http://localhost:8000/api/v1/validation/paper/stop
   ```

2. Force-kill supervisor if needed:
   ```bash
   pkill -f supervisor.sh
   pkill -f uvicorn
   ```

3. Export all data before restart:
   ```bash
   tar -czf reports/pre_restart_$(date +%Y%m%d_%H%M%S).tar.gz reports/daily/ reports/paper_sessions/
   ```

4. Restart services:
   ```bash
   ./validation_30_day/start.sh
   ```

5. Start new paper session if appropriate:
   ```bash
   curl -X POST "http://localhost:8000/api/v1/validation/paper/start?duration_days=30&initial_balance=10000"
   ```
