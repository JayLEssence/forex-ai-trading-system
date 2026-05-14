# AGENTS.md - Forex AI Trading System

## Commands

### Development
- **Run app**: `python -m forex_ai_system.main`
- **Run tests**: `pytest tests/ -v`
- **Run lint**: `ruff check .`
- **Type check**: `mypy forex_ai_system --ignore-missing-imports`
- **Install**: `pip install -e ".[dev]"`

### Docker
- **Build & start**: `docker-compose up -d`
- **Stop**: `docker-compose down`
- **Logs**: `docker-compose logs -f app`
- **Deploy production**: `./deployment/scripts/deploy.sh production`

### Database
- **Migrate**: `alembic upgrade head`
- **New migration**: `alembic revision --autogenerate -m "description"`
- **Rollback**: `alembic downgrade -1`

### Telegram Bot
- **Start polling**: Bot starts automatically with the application
- **Set webhook**: Set `TELEGRAM_WEBHOOK_URL` in `.env`

## Architecture Notes
- Async/await throughout
- Repository pattern for DB access
- Service layer for business logic
- Factory pattern for data providers
- Strategy pattern for trading strategies
- Middleware for cross-cutting concerns
- WebSocket for real-time updates
- Prometheus for metrics
- Structured JSON logging with Loguru
