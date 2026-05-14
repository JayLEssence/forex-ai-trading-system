# Forex AI Trading System

Institutional-grade AI-powered forex trading platform with real-time market data, ML predictions, backtesting, and a web dashboard.

## Quick Start

```bash
# Start PostgreSQL
podman run -d --name forex-postgres -e POSTGRES_USER=forex_user -e POSTGRES_PASSWORD=forex_pass -e POSTGRES_DB=forex_ai_db -p 5432:5432 docker.io/library/postgres:16-alpine

# Copy env and edit
cp .env.example .env

# Install and run
pip install -e ".[dev]"
python -m forex_ai_system.main
```

## Services

| Service | URL | Description |
|---------|-----|-------------|
| API | http://localhost:8000 | FastAPI backend |
| Dashboard | http://localhost:3000 | Next.js web UI |
| Grafana | http://localhost:3001 | Metrics (admin/admin) |
| Adminer | http://localhost:8080 | DB GUI |
| PostgreSQL | localhost:5432 | Database |

## Tech Stack

- **Backend**: Python, FastAPI, SQLAlchemy, PostgreSQL
- **Frontend**: Next.js 14, TypeScript, Tailwind CSS
- **AI/ML**: TensorFlow, scikit-learn, technical indicators
- **Monitoring**: Prometheus, Grafana
- **Deployment**: Docker, Podman
