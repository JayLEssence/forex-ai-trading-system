# Forex AI Trading System

Institutional-Grade AI Forex Trading Chatbot Platform

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────┐
│                    Telegram Chatbot                          │
│            python-telegram-bot (async handlers)              │
└───────────────────────┬─────────────────────────────────────┘
                        │
┌───────────────────────┴─────────────────────────────────────┐
│                    FastAPI Web Server                        │
│            REST API + WebSocket (Async/Await)                │
├──────────────┬──────────────┬──────────────┬────────────────┤
│  AI Engine   │   Trading    │    Risk      │   Market Data  │
│  - LSTM      │   Engine     │  Management  │   - MT5        │
│  - Ensemble  │   - Orders   │  - Position  │   - YFinance   │
│  - Patterns  │   - Exec.    │    Sizing    │   - Alpha Van. │
│  - Regime    │   - Session  │  - Rules     │   - Cache      │
├──────────────┼──────────────┼──────────────┼────────────────┤
│  Indicators  │  Backtesting │ News/Sent.   │  Monitoring    │
│  - TA-Lib    │  - Engine    │  - VADER     │  - Prometheus  │
│  - SMC/ICT   │  - Analyzer  │  - TextBlob  │  - Sentry      │
│  - Fibonacci │  - Reporter  │  - Financial │  - Logging     │
├──────────────┴──────────────┴──────────────┴────────────────┤
│                    PostgreSQL Database                       │
│         SQLAlchemy ORM + Alembic Migrations                  │
├─────────────────────────────────────────────────────────────┤
│                    React Web Dashboard                       │
│         Next.js + TailwindCSS + Recharts + TradingView       │
└─────────────────────────────────────────────────────────────┘
```

## System Components

### AI/ML Engine
- **LSTM Predictor**: Deep learning price prediction using TensorFlow/Keras
- **Ensemble Classifier**: Random Forest + Gradient Boosting + AdaBoost
- **Pattern Detector**: 11 candlestick pattern recognition algorithms
- **Regime Detector**: Market regime classification (trending, ranging, volatile)
- **Confidence Scorer**: Multi-factor signal confidence calculation
- **Feature Engineering**: 100+ technical and statistical features

### Technical Indicators
- RSI, MACD, EMA/SMA, Bollinger Bands, ATR, Stochastic
- ADX, Ichimoku Cloud, Pivot Points, Support/Resistance
- Smart Money Concepts (Order Blocks, FVG, Liquidity Zones)
- Volume Analysis, Volatility Metrics, Market Structure

### Risk Management
- Position sizing (Fixed %, Kelly Criterion, Optimal F)
- Max drawdown protection
- Daily loss limits
- Correlation limits
- Spread and volatility filters
- Trading hour restrictions
- News event awareness

### Backtesting Engine
- Historical data simulation
- Strategy performance metrics
- Equity curve generation
- Sharpe/Sortino/Calmar ratios
- Win rate, profit factor, drawdown analysis
- Kelly criterion and risk of ruin calculation

### Trading Execution
- MetaTrader 5 integration
- Demo/Live mode switching
- Order management (market, limit, stop)
- Position tracking
- SL/TP management
- Trade history

### Chatbot (Telegram)
- `/analyze EURUSD` - Technical analysis
- `/signal GBPUSD` - AI trading signal
- `/risk 2%` - Set risk management
- `/portfolio` - Account overview
- `/open_trade EURUSD` - Execute trade
- `/close_trade 12345` - Close position
- `/backtest EURUSD` - Run backtest
- `/news USD` - Market news
- `/status` - System health
- Interactive inline keyboards

### Web Dashboard
- Real-time price charts (Recharts)
- AI signal display
- Account performance metrics
- Open positions
- System monitoring
- WebSocket live updates

## Quick Start

### Prerequisites
- Python 3.12+
- PostgreSQL 16+
- Redis 7+
- Node.js 20+ (for dashboard)
- Docker & Docker Compose (optional)

### Installation

```bash
# Clone repository
git clone https://github.com/your-org/forex-ai-system.git
cd forex-ai-system

# Create environment configuration
cp .env.example .env
# Edit .env with your settings (API keys, DB credentials, etc.)

# Install Python dependencies
pip install -e .

# Run database migrations
alembic upgrade head

# Start the application
python -m forex_ai_system.main
```

### Docker Deployment

```bash
# Build and start all services
docker-compose up -d

# For production deployment
./deployment/scripts/deploy.sh production

# Monitor logs
docker-compose logs -f app
```

### Development

```bash
# Install dev dependencies
pip install -e ".[dev]"

# Run tests
pytest tests/ -v

# Run linting
ruff check .

# Type checking
mypy forex_ai_system --ignore-missing-imports
```

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/health` | Health check |
| GET | `/api/v1/market/rates/{symbol}` | Get OHLCV data |
| GET | `/api/v1/market/quote/{symbol}` | Get current quote |
| GET | `/api/v1/analysis/signal/{symbol}` | AI trading signal |
| GET | `/api/v1/analysis/indicators/{symbol}` | Technical indicators |
| POST | `/api/v1/trading/open` | Open trade |
| POST | `/api/v1/trading/close/{ticket}` | Close trade |
| GET | `/api/v1/trading/positions` | Open positions |
| GET | `/api/v1/trading/account` | Account info |
| GET | `/api/v1/risk/summary` | Risk summary |
| POST | `/api/v1/risk/validate` | Validate trade |
| POST | `/api/v1/backtest/run` | Run backtest |
| POST | `/api/v1/news/analyze/{query}` | News analysis |
| GET | `/api/v1/system/status` | System status |
| WS | `/api/v1/ws` | WebSocket connection |
| GET | `/metrics` | Prometheus metrics |

## Telegram Bot Commands

```
/start        - Welcome message
/help         - Command list
/analyze      - Technical analysis
/signal       - AI trading signal
/price        - Current price
/risk         - Risk settings
/portfolio    - Portfolio overview
/open_trade   - Open position
/close_trade  - Close position
/positions    - View positions
/backtest     - Run backtest
/news         - Market news
/status       - System status
/account      - Account info
/performance  - Performance metrics
```

## Environment Variables

See `.env.example` for complete configuration. Key variables:

| Variable | Description | Default |
|----------|-------------|---------|
| `DATABASE_URL` | PostgreSQL async URL | `postgresql+asyncpg://...` |
| `TELEGRAM_BOT_TOKEN` | Telegram bot token | `your-bot-token-here` |
| `MT5_ACCOUNT` | MT5 account number | `0` |
| `MT5_PASSWORD` | MT5 password | `change-this` |
| `MT5_SERVER` | MT5 server | `ICMarkets-Demo` |
| `ALLOW_TRADING` | Enable live trading | `false` |
| `DEMO_MODE` | Demo mode | `true` |
| `JWT_SECRET_KEY` | JWT signing key | `change-this...` |
| `SECRET_KEY` | App secret key | `change-this...` |

## Security

- JWT-based authentication with token refresh
- Password hashing with bcrypt
- Rate limiting on all API endpoints
- CORS configuration
- Security headers (CSP, HSTS, XSS protection)
- Environment-based secrets management
- Input validation
- Audit logging
- HTTPS-ready configuration

## Monitoring

- **Prometheus** metrics endpoint (`/metrics`)
- **Grafana** dashboards for visualization
- **Sentry** error tracking
- Structured JSON logging with Loguru
- Health check endpoint
- WebSocket connection monitoring

## Trading Safety

- **Demo mode by default** - no real funds at risk
- Maximum drawdown protection
- Daily loss limits
- Position size limits
- Correlation filters
- Volatility filters
- News event awareness
- All trading disabled until explicitly enabled

## Project Structure

```
forex_ai_system/
├── ai_engine/           # AI/ML signal generation
│   └── ml_models/       # LSTM, Ensemble, Features
├── api/                 # FastAPI routes & middleware
├── authentication/      # User auth logic
├── backtesting/         # Backtest engine
├── brokers/             # Broker integrations
├── chatbot/             # Telegram bot
├── config/              # Settings & configuration
├── dashboard/           # React/Next.js frontend
├── database/            # Models, migrations, repositories
├── deployment/          # Scripts, nginx, CI/CD
├── docker/              # Docker configs
├── indicators/          # Technical indicators
├── logging/             # Logging setup
├── market_data/         # Data providers
├── ml_models/           # ML model storage
├── monitoring/          # Prometheus metrics
├── news_analysis/       # News & sentiment
├── risk_management/     # Risk rules & sizing
├── security/            # JWT, password, rate limiting
├── strategies/          # Trading strategies
├── tests/               # Test suites
├── trading_engine/      # Order execution
├── utils/               # Utilities
├── websocket/           # WebSocket manager
├── main.py              # Application entry point
└── config.py            # Settings
```

## License

Proprietary - All Rights Reserved

## Disclaimer

This software is for educational and research purposes only. Trading forex carries significant financial risk. Never trade with money you cannot afford to lose. The authors are not responsible for any financial losses incurred through the use of this software.
