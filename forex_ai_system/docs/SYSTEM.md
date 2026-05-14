# Forex AI Trading System — Complete System Documentation

## Table of Contents
1. [Why Choose This System](#1-why-choose-this-system)
2. [Architecture Overview](#2-architecture-overview)
3. [System Components](#3-system-components)
4. [AI/ML Engine](#4-aiml-engine)
5. [Risk Management](#5-risk-management)
6. [Trading Engine](#6-trading-engine)
7. [Market Data](#7-market-data)
8. [Backtesting](#8-backtesting)
9. [Indicators](#9-indicators)
10. [Chatbot (Web + Telegram)](#10-chatbot-web--telegram)
11. [API & WebSocket](#11-api--websocket)
12. [Database](#12-database)
13. [Security](#13-security)
14. [Monitoring & Logging](#14-monitoring--logging)
15. [Deployment](#15-deployment)
16. [Quick Start Guide](#16-quick-start-guide)
17. [Operational Guide](#17-operational-guide)
18. [Supported Markets](#18-supported-markets)
19. [Configuration Reference](#19-configuration-reference)
20. [Tests](#20-tests)
21. [File Map](#21-file-map)

---

## 1. Why Choose This System

### Risk-First Architecture
Capital preservation is the primary design constraint. Every component — from the circuit breaker to the position sizer — is built to protect your account before generating returns. The system defaults to demo mode; real trading requires explicit opt-in (`ALLOW_TRADING=true`).

### Multi-Layer AI Signal Generation
- **LSTM neural network** for sequence-aware price prediction (30-bar windows, 40 engineered features)
- **Ensemble classifier** (Random Forest + Gradient Boosting + AdaBoost, 750 trees total, 60 selected features) for directional classification
- **Fallback chain**: ML primary → ML uncertain (SMA/RSI/BB hybrid) → pure technical fallback — the system never returns "no trade"
- **Concept drift detection** hooks for adaptive retraining

### Institutional-Grade Risk Management
Four guard layers protect every trade:
1. **Circuit Breaker**: Daily loss limits, consecutive loss auto-stop (5 losses → halt), session-aware volatility multipliers, news event avoidance
2. **Position Sizer**: ATR-based dynamic sizing (default), fixed percentage, Kelly Criterion, optimal F — all scaled by confidence and risk multiplier
3. **Rule Engine**: 8 rules including spread filter (per-symbol max spread table), ADX trend strength filter, session filter, correlation risk scoring (dynamic 15-pair correlation matrix)
4. **Correlation Manager**: Static correlation matrix for 15 forex pairs + dynamic computation from live price data, effective exposure caps, risk volume adjustment, hedge suggestions

### Full Stack, Production Ready
- **Backend**: Python 3.12+, FastAPI, async/await throughout, SQLAlchemy + Alembic
- **Frontend**: React/Next.js dashboard (generated directory), real-time WebSocket chat UI
- **Chatbots**: Telegram bot (16 commands + inline keyboards) + Web chat (12 intent NLP engine)
- **Deployment**: Docker, docker-compose (7 services), Nginx, GitHub Actions CI/CD
- **Monitoring**: Prometheus metrics, structured JSON logging (Loguru), Sentry error tracking

### Every ML Output Has a Fallback
The system is designed so that ML models never return "do nothing." When confidence is low or the ensemble detects an uncertain zone (~21% of predictions), signals automatically route to a hybrid SMA(20/50) + RSI(14) + Bollinger Band strategy labeled `ml_uncertain_sma` or `fallback_sma`. Every prediction includes a `decision_method` field so you know exactly what generated it.

---

## 2. Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                      Telegram Chatbot                            │
│              python-telegram-bot (async handlers)                 │
└─────────────────────────┬───────────────────────────────────────┘
                          │
┌─────────────────────────┴───────────────────────────────────────┐
│                       FastAPI Web Server                          │
│               REST API + WebSocket (Async/Await)                  │
├──────────────┬──────────────┬──────────────┬──────────────────────┤
│  AI Engine   │   Trading    │    Risk      │    Market Data       │
│  - LSTM      │   Engine     │  Management  │    - MT5             │
│  - Ensemble  │   - Orders   │  - Position  │    - YFinance        │
│  - Patterns  │   - Exec.    │    Sizing    │    - Simulated       │
│  - Regime    │   - Session  │  - Rules     │    (fallback)        │
├──────────────┼──────────────┼──────────────┼──────────────────────┤
│  Indicators  │  Backtesting │ News/Sent.   │   Monitoring         │
│  - TA        │  - Engine    │  - VADER     │   - Prometheus       │
│  - SMC/ICT   │  - Analyzer  │  - TextBlob  │   - Sentry           │
│  - Fibonacci │  - Reporter  │  - Financial │   - Loguru           │
├──────────────┴──────────────┴──────────────┴──────────────────────┤
│                     PostgreSQL Database                           │
│          SQLAlchemy ORM + Alembic Migrations (13 models)          │
├──────────────────────────────────────────────────────────────────┤
│                     React Web Dashboard                           │
│          Next.js + TailwindCSS + Recharts + TradingView           │
└──────────────────────────────────────────────────────────────────┘
```

### Data Flow

```
User (Telegram / Web / API)
  │
  ▼
SignalGenerator.generate_signal(symbol, timeframe)
  │
  ├── DataProvider.get_rates() → OHLCV DataFrame
  ├── TechnicalIndicatorCalculator.calculate_all() → 20+ indicators
  ├── PatternDetector.detect_all() → 11 candlestick patterns
  ├── RegimeDetector.detect_regime() → market regime classification
  ├── [ML] LSTMPredictor.predict() → price forecast
  ├── [ML] EnsembleClassifier.predict() → directional signal
  ├── [ML] FeatureEngineering (121 → 60 selected features)
  ├── SentimentAnalyzer.analyze_symbol() → news sentiment
  └── ConfidenceScorer.score() → final confidence
  │
  ▼
SignalResult → TradeExecutor.execute_signal()
  │
  ├── RiskManager.validate_trade() [4 guard layers]
  │   ├── CircuitBreaker.can_trade()
  │   ├── PositionSizer.calculate()
  │   ├── RiskRuleEngine.evaluate_rules()
  │   └── CorrelationManager
  │
  └── MT5Provider.place_order() / _simulate_execution()
```

---

## 3. System Components

### Module Map (79 Python files across 25 subdirectories)

| Module | Files | Purpose |
|--------|-------|---------|
| `ai_engine/` | 5 | Signal generation, pattern/regime detection, confidence scoring, training orchestration |
| `ai_engine/ml_models/` | 4 | LSTM predictor, ensemble classifier, feature engineering |
| `api/` | 5 | FastAPI app factory, routes (15+ endpoints), middleware, dependencies |
| `backtesting/` | 2 | Historical simulation with full metrics |
| `chatbot/` | 3 | Web chat engine (12 intents), Telegram bot (16 commands + inline keyboards) |
| `config/` | 2 | Pydantic Settings with .env loading |
| `database/` | 3 | Session management, base model |
| `database/models/` | 12 | SQLAlchemy ORM models (account, alert, analysis, backtest, chat, market_data, risk, signal, strategy, trade, user) |
| `database/repositories/` | 1 | Repository pattern stub |
| `database/migrations/` | 1 | Alembic env configuration |
| `indicators/` | 3 | Technical indicator calculator, SMC/ICT logic |
| `logging/` | 2 | Loguru structured logging setup |
| `market_data/` | 2 | MT5 + YFinance providers with simulated fallback |
| `monitoring/` | 1 | Prometheus metrics |
| `news_analysis/` | 3 | News collector, sentiment analyzer (VADER + TextBlob) |
| `risk_management/` | 7 | Circuit breaker, correlation manager, position sizer, rules engine, trade audit, manager facade |
| `scripts/` | 2 | CLI model training |
| `security/` | 4 | JWT, bcrypt password, rate limiter |
| `strategies/` | 2 | Strategy pattern foundation + EMA cross strategy |
| `trading_engine/` | 4 | Trade execution, order management, position tracking |
| `utils/` | 2 | Helpers |
| `websocket/` | 1 | WebSocket connection manager |
| `tests/` | 4 | conftest + 3 unit test files |

---

## 4. AI/ML Engine

### 4.1 LSTM Predictor (`ai_engine/ml_models/lstm_predictor.py`)

- **Architecture**: Sequential LSTM: 64 → 32 → 16 units, Dense(1) output
- **Input**: 40 engineered features, sequence length = 30 bars
- **Training**: 19 epochs (early stopped), val_loss ≈ 1.0
- **Output**: Predicted future price + confidence score
- **Model size**: ~585KB (`data/models/lstm_model.h5`)
- **Lazy build**: Model is built dynamically based on feature count from FeatureEngineering

### 4.2 Ensemble Classifier (`ai_engine/ml_models/ensemble_classifier.py`)

- **Architecture**: Random Forest (300 trees) + Gradient Boosting (300 estimators) + AdaBoost (150) → soft voting
- **Features**: 121 raw → 60 selected via SelectKBest (ANOVA F-test)
- **Threshold tuning**: Optimal threshold maximizes F1 on validation set (walk-forward 85/15 split)
- **Neutral zone**: ~21% of predictions → routed to SMA(20/50) + RSI(14) + BB hybrid fallback
- **Metrics**: accuracy 75.5%, F1 0.76, ROC-AUC 0.85
- **Model size**: ~18MB (`data/models/ensemble_model.pkl`)
- **Fallback chain**: `ml_primary` → `ml_uncertain_sma` → `fallback_sma`
- Every prediction includes `decision_method` field

### 4.3 Feature Engineering (`ai_engine/ml_models/feature_engineering.py`)

- **121 raw features** computed from OHLCV data:
  - Price-derived: returns (1, 5, 10, 20 periods), log returns, rolling min/max
  - Technical: RSI(14), MACD line/signal/histogram, BB width/%B, ATR(14), Stochastic %K/%D
  - Statistical: rolling mean/std/skew/kurtosis (5, 10, 20, 50 windows), z-scores
  - Volume: raw, relative, rolling averages
  - Interactions: close/volume ratios, crossovers
- **Feature selection**: SelectKBest(k=60 for ensemble, k=40 for LSTM)
- **Target**: Binary (1 = price up in next N periods) for classification; regression target for LSTM

### 4.4 Pattern Detector (`ai_engine/pattern_detector.py`)

Detects 11 candlestick patterns with configurable strength thresholds:
- Doji, Hammer, Shooting Star, Engulfing (bullish/bearish)
- Morning Star, Evening Star, Harami, Piercing Line
- Dark Cloud Cover, Three White Soldiers, Three Black Crows

### 4.5 Regime Detector (`ai_engine/regime_detector.py`)

Classifies market into 6 regimes using ADX, ATR%, and moving average slope:
- `strong_uptrend`, `weak_uptrend`, `ranging`, `weak_downtrend`, `strong_downtrend`, `high_volatility`
- Each regime has a recommended strategy mapping

### 4.6 Confidence Scorer (`ai_engine/confidence_scorer.py`)

Multi-factor confidence calculation from:
- Signal strength (composite indicator alignment)
- Pattern strength (strongest detected pattern)
- Regime clarity (trend strength vs ranging)
- ML confidence (LSTM + ensemble agreement)
- Sentiment polarity
- Output: float 0.0–1.0

### 4.7 Signal Generator (`ai_engine/signal_generator.py`)

Orchestrates the full signal pipeline:
1. Auto-trains ML models if not found on disk
2. Fetches live OHLCV data (500 bars)
3. Computes all indicators, patterns, regime
4. Runs ML predictions (LSTM + ensemble)
5. Fetches sentiment
6. Synthesizes composite signal via weighted voting:
   - RSI signal: 0.10
   - MACD signal: 0.10
   - EMA signal: 0.10
   - BB signal: 0.08
   - Patterns: 0.10 each
   - Regime: 0.15
   - ML: 0.10 (uncertain/fallback) or 0.15 (confident primary)
   - Sentiment: 0.07
   - Multi-timeframe alignment: 0.10
7. Calculates ATR-based SL/TP (1.5× ATR for SL, 3× for TP)
8. Returns `SignalResult` with full metadata

### 4.8 Model Trainer (`ai_engine/trainer.py`)

- **CLI**: `python -m forex_ai_system.scripts.train_models --force --symbols EURUSD,GBPUSD`
- Fetches 2000 bars × up to 9 symbols × 3 timeframes (1h, 4h, 1d)
- Walk-forward sequential validation (85/15 split, no shuffle — prevents lookahead bias)
- Training metrics logged: duration, LSTM loss, ensemble accuracy/F1/AUC, top 5 features
- Feature importance computed via Random Forest (100 trees)
- Auto-training on first `generate_signal()` call if models missing

### ML Weight Decision Logic

The ML weight in the composite signal is dynamic based on `decision_method`:
| decision_method | ML weight | Description |
|----------------|-----------|-------------|
| `ml_primary` | 0.15 | Ensemble confident (> threshold), no neutral zone |
| `ml_uncertain_sma` | 0.10 | Fell in neutral zone → routed to SMA/RSI/BB |
| `fallback_sma` | 0.10 | ML model unavailable → pure SMA/RSI/BB |

---

## 5. Risk Management

The risk subsystem uses a 4-layer architecture. Every trade passes through all layers before execution.

### Layer 1: Circuit Breaker (`risk_management/circuit_breaker.py`)

Tracks state via persisted pickle (`data/circuit_breaker_state.pkl`).

**Triggers** (trade halt for 4 hours):
- Daily loss exceeds `max_daily_risk`% of balance (default 10%)
- 5 consecutive losses

**Limits**:
- Max 20 trades/day
- Daily P&L tracking with automatic reset at UTC midnight

**Session Awareness**:
- Asian session: 0.7× volatility multiplier (low liquidity)
- London: 1.1×
- NY: 1.15×
- London/NY overlap: 1.3× (highest liquidity)
- Off-hours: 0.5×

**News Filter**: Checks for high-impact news events within ±1 hour (NFP on Fridays at 12:30/13:30 UTC).

**Dynamic Risk Multiplier** (`get_risk_multiplier(confidence) → 0.1–2.0`):
| Confidence | Base Multiplier |
|-----------|-----------------|
| < 0.5 | 0.30 |
| 0.5–0.6 | 0.50 |
| 0.6–0.7 | 0.75 |
| 0.7–0.8 | 1.00 |
| ≥ 0.8 | 1.20 |

Additional reductions:
- 3+ consecutive losses: ×0.5
- Near high-impact news: ×0.5
- Daily loss drawdown ratio: ×max(0.3, 1.0 - ratio)

### Layer 2: Position Sizer (`risk_management/position_sizing.py`)

**Methods**:
| Method | Formula | Use Case |
|--------|---------|----------|
| `fixed_percentage` (default) | risk_amount = balance × (risk%/100) | Simple, predictable |
| `atr_based` | position_size × confidence × (0.3–1.5) | Volatility-aware (recommended) |
| `kelly_criterion` | f = (p×R - q) / R | Maximum growth rate |
| `fixed_risk` | risk_amount = balance × (risk%/100) | Fixed $ risk |

**Flow**: `calculate()` → applies `risk_multiplier` from circuit breaker → calls selected method → rounds to valid lot size (0.01 min).

### Layer 3: Rule Engine (`risk_management/rules.py`)

8 rules evaluated by `RiskRuleEngine.evaluate_rules()`:

| Rule | Check | Action |
|------|-------|--------|
| Max Daily Loss | Cumulative daily loss > max_daily_risk% | Block trade |
| Consecutive Losses | 5+ losses in a row | Recommend reduced size |
| Correlation | Pair correlation > 0.70 with open position | Reduce size proportionally |
| News Filter | High-impact news within ±2 hours (NFP, FOMC, CPI) | Recommend size ×0.5 |
| Volatility | ATR% > 2× median ATR% | Recommend reduced size |
| Spread | Current spread > symbol max (e.g., EURUSD max=3, XAUUSD max=50) | Block trade or warn |
| Max Open Trades | Positions ≥ max_open_trades | Block trade |
| Volume Limits | Volume > balance/1000 | Block trade |

### Layer 4: Correlation Manager (`risk_management/correlation_manager.py`)

- **Static correlation matrix**: Pre-computed for 15 forex pairs (EURUSD, GBPUSD, USDJPY, USDCHF, USDCAD, AUDUSD, NZDUSD, EURGBP, EURJPY, GBPJPY, EURCHF, AUDJPY, CHFJPY, NZDJPY, XAUUSD)
- **Dynamic computation**: Pearson correlation from live price returns when data available
- **Effective exposure**: `sum(position_volume × correlation_matrix[pair][symbol])` across all open positions
- **Volume adjustment**: If effective exposure exceeds threshold (0.70), reduce volume by `min(reduction, max_reduction=0.50)`
- **Hedge suggestions**: Returns negatively correlated pairs when exposure too high

### Risk Manager Facade (`risk_management/manager.py`)

`RiskManager` orchestrates all sub-components:
- `validate_trade()` → runs all checks, returns `{"allowed": True/False, "reason": "...", "checks": [...]}`
- `calculate_position_size()` → delegates to PositionSizer
- `get_risk_summary()` → returns full risk snapshot

### Trade Audit (`risk_management/trade_audit.py`)

Every trade entry and exit is logged to a monthly CSV:
`data/trade_audit/trades_YYYYMM.csv`

**25+ fields per trade**: symbol, direction, entry/exit price/time, volume, SL/TP, P&L, P&L%, risk/RR ratio, exit reason, decision method, market regime, volatility state, confidence, spread, session, correlation score, tags, notes.

**Query methods**:
- `get_trade_history(days=30)`: Recent trades
- `get_session_performance(session_id)`: Performance breakdown by session
- `get_statistics()`: Win rate, profit factor, avg win/loss, largest win/loss, Sharpe-like score

---

## 6. Trading Engine

### Trade Executor (`trading_engine/execution.py`)

`TradeExecutor.execute_signal()`:
1. Check `ALLOW_TRADING` flag — reject immediately if disabled (except demo simulation)
2. Run risk validation via `RiskManager.validate_trade()`
3. If risk check fails → return `ExecutionResult(success=False, reason=...)`
4. If demo mode → `_simulate_execution()` (generates ticket via hash)
5. If live → `MT5Provider.place_order()` with SL/TP

### Order Management (`trading_engine/orders.py`)

- Market, limit, and stop order types
- Order state machine: pending → filled → partial → cancelled → rejected
- SL/TP attachment

### Position Management (`trading_engine/positions.py`)

- Position tracking by ticket
- P&L calculation
- Position modification (SL/TP adjustment)
- Bulk position close

---

## 7. Market Data

### Provider Architecture

Abstract `BaseProvider` interface → two implementations:

| Feature | MT5 Provider | YFinance Provider |
|---------|-------------|-------------------|
| Source | MetaTrader 5 terminal | Yahoo Finance API |
| OHLCV | Full (open/high/low/close/volume/spread/real_volume) | Basic (open/high/low/close/volume) |
| Tick data | Real-time bid/ask | Simulated |
| Account info | Real MT5 account | Demo stub |
| Order placement | Full MT5 order API | Not supported |
| Positions | MT5 positions | Empty |
| Connection | MT5 terminal | HTTP REST |

**Fallback**: If MT5 fails (not installed, not connected), both providers auto-generate simulated OHLCV data via `_generate_simulated_data()` using geometric Brownian motion with symbol-specific base prices.

### DataProviderFactory (`market_data/providers.py`)

```python
provider = DataProviderFactory.create_provider("mt5")  # default
provider = DataProviderFactory.create_provider("yfinance")
```

### Simulated Data Parameters

| Symbol | Base Price |
|--------|-----------|
| EURUSD | 1.1050 |
| GBPUSD | 1.2650 |
| USDJPY | 149.50 |
| XAUUSD | 2350.0 |
| BTCUSD | 62000.0 |

Returns: ~0.05% daily volatility with random walk.

---

## 8. Backtesting

### Backtest Engine (`backtesting/engine.py`)

**Input**: Strategy function, symbol, timeframe, date range, initial balance, risk per trade, commission, slippage.

**Strategy function signature**:
```python
def strategy(df: pd.DataFrame, params: dict | None) -> dict:
    return {
        "action": "buy" | "sell" | "hold",
        "stop_loss": float,
        "take_profit": float,
        "confidence": float,  # optional
    }
```

**Execution loop**:
1. Load historical data (auto-estimates bar count from date range)
2. Iterate bar by bar (starting from bar 50 for indicator warmup)
3. If no open trade: evaluate strategy → if signal, calculate position size and open trade
4. If open trade: check SL/TP hit → close if triggered

**Metrics calculated** (17 metrics):

| Metric | Formula | Description |
|--------|---------|-------------|
| Total Trades | Count | Total trades executed |
| Win Rate | winning_trades / total_trades | % of profitable trades |
| Net Profit | Σ profit_loss | Absolute P&L |
| Profit Factor | total_profit / total_loss | Ratio of wins to losses (∞ if no losses) |
| Sharpe Ratio | mean(returns) / std(returns) × √252 | Risk-adjusted return (annualized) |
| Sortino Ratio | mean(returns) / std(downside_returns) × √252 | Downside risk-adjusted return |
| Calmar Ratio | total_return% / max_drawdown% | Return vs maximum drawdown |
| Max Drawdown | max(peak - trough) / peak | Largest peak-to-trough decline |
| Kelly Criterion | p - (q / R) | Optimal fraction to bet |
| Risk of Ruin | ((1-p)/p)^(1/R) | Probability of losing entire account |
| Recovery Factor | net_profit / max_drawdown | Ability to recover from losses |
| Expected Payoff | net_profit / trades | Average P&L per trade |
| Average Win/Loss | By summing winning/losing trade P&L | Typical win and loss size |

### BacktestResult dataclass

Full result object with trades list, equity curve, drawdown curve — ready for plotting.

---

## 9. Indicators

### TechnicalIndicatorCalculator (`indicators/calculator.py`)

Calculates 20+ indicators from OHLCV DataFrame:

| Indicator | Parameters | Output |
|-----------|-----------|--------|
| RSI | 14 periods | Value + signal (overbought/oversold) |
| MACD | 12/26/9 | Line, signal, histogram + bullish/bearish crossover |
| EMAs | 9, 21, 50, 200 | Short/long cross signal |
| SMA | 20, 50, 200 | Trend direction |
| Bollinger Bands | 20, 2 std | %B, width, squeeze detection |
| ATR | 14 periods | Volatility measure |
| Stochastic | 14/3/3 | %K, %D, overbought/oversold |
| ADX | 14 periods | Trend strength, +DI, -DI |
| Ichimoku | 9/26/52/26 | Tenkan, Kijun, Senkou Span A/B, Chikou |
| Pivot Points | Daily | Classic pivots + S1-S3/R1-R3 |
| Support/Resistance | 20 periods | Rolling min/max levels |
| Volume Analysis | 20 periods | Relative volume, volume trend |

### SMC/ICT Module (`indicators/smc.py`)

Smart Money Concepts / Inner Circle Trader logic:
- Order blocks (bullish/bearish)
- Fair Value Gaps (FVG)
- Liquidity zones (buy-side / sell-side)
- Market structure breaks (MSB)
- Trend reversal signals

---

## 10. Chatbot (Web + Telegram)

### 10.1 Web Chat Engine (`chatbot/engine.py`)

**12 NLP intents** detected via regex pattern matching:

| Intent | Triggers | Action |
|--------|----------|--------|
| `greeting` | "hi", "hello", "hey" | Welcome + capability summary |
| `help` | "help", "commands", "guide" | Full command reference |
| `analyze` | "analyze", "check", "look at" | Full TA with SignalResult |
| `signal` | "signal", "should i buy/sell" | AI trading signal |
| `price` | "price", "quote", "how much" | Current price + change |
| `portfolio` | "portfolio", "summary", "overview" | Balance, equity, margin, free margin |
| `positions` | "positions", "open trades" | Open positions list |
| `risk` | "risk", "drawdown", "exposure" | Risk management summary |
| `news` | "news", "sentiment", "headlines" | Latest news with sentiment |
| `backtest` | "backtest", "test strategy", "simulate" | 30-day backtest |
| `performance` | "performance", "pnl", "profit" | P&L report |
| `unknown` | (no match) | Suggestion of capabilities |

**Supported pairs**: 16 pairs (EURUSD, GBPUSD, USDJPY, USDCHF, USDCAD, AUDUSD, NZDUSD, EURGBP, EURJPY, GBPJPY, EURCHF, AUDJPY, CHFJPY, NZDJPY, XAUUSD, BTCUSD)

**Pair aliases**: "gold" → XAUUSD, "bitcoin" → BTCUSD, "cable" → GBPUSD, "fibre" → EURUSD, "ninja" → USDJPY, "loonie" → USDCAD, "aussie" → AUDUSD, "kiwi" → NZDUSD

**Timeframes**: 1m, 5m, 15m, 30m, 1h (default), 4h, 1d, 1w

**Response**: SSE streaming (server-sent events) for real-time token-by-token output.

**Conversation memory**: Stores last 50 messages per session_id in memory.

### 10.2 Telegram Bot (`chatbot/bot.py`)

**16 commands**:
| Command | Description |
|---------|-------------|
| `/start` | Welcome + risk warning |
| `/help` | Command reference |
| `/analyze EURUSD [tf]` | Full technical analysis |
| `/signal EURUSD [tf]` | AI trading signal |
| `/price EURUSD` | Live price |
| `/risk [%]` | Risk settings |
| `/portfolio` | Account overview |
| `/open_trade EURUSD [vol] [dir]` | Open trade |
| `/close_trade <ticket>` | Close position |
| `/positions` | Open positions |
| `/backtest EURUSD [tf] [days]` | Run backtest |
| `/news EUR` | Market news |
| `/status` | System health |
| `/account` | Account info |
| `/performance` | P&L report |
| Text message (EURUSD) | Quick analysis |

**Inline keyboards**: Analyze → Execute Trade / Full Report / Refresh. Signal → Execute Now.

**Callback handlers**: For button interactions.

### 10.3 Web Chat UI (`static/chat.html`)

- Dark theme, terminal-style interface
- Real-time SSE streaming responses
- WebSocket connection for live updates
- Responsive design (mobile-friendly)
- Message history display

---

## 11. API & WebSocket

### 11.1 REST API Endpoints

All endpoints under `/api/v1/`:

| Method | Endpoint | Auth | Description |
|--------|----------|------|-------------|
| GET | `/market/rates/{symbol}` | No | OHLCV data (params: timeframe, bars) |
| GET | `/market/quote/{symbol}` | No | Current bid/ask tick |
| GET | `/analysis/signal/{symbol}` | No | AI trading signal (params: timeframe, use_ml, use_sentiment) |
| GET | `/analysis/indicators/{symbol}` | No | All technical indicators |
| POST | `/trading/open` | JWT | Open trade |
| POST | `/trading/close/{ticket}` | JWT | Close trade |
| GET | `/trading/positions` | No | Open positions |
| GET | `/trading/account` | No | Account info |
| GET | `/risk/summary` | JWT | Full risk summary |
| POST | `/risk/validate` | JWT | Pre-trade risk validation |
| POST | `/backtest/run` | No | Run backtest (params: symbol, timeframe, days, initial_balance) |
| POST | `/news/analyze/{query}` | No | News analysis |
| GET | `/system/status` | No | Full system status |
| GET | `/chat` | No | Web chat UI (HTML) |
| POST | `/chat/message` | No | SSE streaming chat |
| GET | `/chat/stream` | No | SSE chat (GET version) |
| GET | `/chat/history/{session_id}` | No | Chat history |
| GET | `/metrics` | No | Prometheus metrics |
| GET | `/health` | No | Health check |
| GET | `/docs` (dev) | No | Swagger UI |
| GET | `/redoc` (dev) | No | ReDoc UI |

### 11.2 WebSocket (`/api/v1/ws`)

**Message types**:
| Type | Direction | Description |
|------|-----------|-------------|
| `subscribe` | Client → Server | Subscribe to channel (e.g., "prices") |
| `ping` | Client → Server | Heartbeat |
| `get_price` | Client → Server | Request symbol price |
| `chat` | Client → Server | Chat message with SSE-style streaming response |
| `pong` | Server → Client | Heartbeat response |
| `price` | Server → Client | Price update |
| `subscribed` | Server → Client | Subscription confirmation |
| `chat_start/chunk/done` | Server → Client | Streaming chat response |

**Connection management**: Track connections, subscribe/unsubscribe channels, heartbeat interval (30s), max connections (1000).

---

## 12. Database

### 13 SQLAlchemy Models

| Model | Table | Fields |
|-------|-------|--------|
| `User` | `users` | id, username, email, hashed_password, is_active, is_superuser, created_at |
| `Account` | `accounts` | id, user_id, balance, equity, currency, leverage, created_at |
| `Trade` | `trades` | id, account_id, symbol, direction, volume, entry_price, exit_price, sl, tp, pnl, status, opened_at, closed_at |
| `Signal` | `signals` | id, symbol, timeframe, direction, confidence, strength, entry/sl/tp, ml_prediction, sentiment, created_at |
| `Analysis` | `analyses` | id, symbol, timeframe, regime, volatility, indicators JSON, patterns JSON, created_at |
| `MarketData` | `market_data` | id, symbol, timeframe, timestamp, open, high, low, close, volume |
| `Risk` | `risk_settings` | id, account_id, max_daily_risk, max_drawdown, max_open_trades, risk_per_trade, updated_at |
| `Backtest` | `backtests` | id, symbol, timeframe, start_date, end_date, initial_balance, metrics JSON, trades JSON, created_at |
| `Strategy` | `strategies` | id, name, type, parameters JSON, is_active, created_at |
| `Alert` | `alerts` | id, user_id, symbol, type, condition, threshold, is_triggered, created_at |
| `Chat` | `chat_messages` | id, session_id, role, content, timestamp |
| `Config` | (in `settings.py`) | Runtime configuration |
| `Migration` | (Alembic) | Database migration versions |

### Session Management

- Async session via `async_sessionmaker` + `AsyncSession`
- Engine: `create_async_engine` with connection pooling (pool_size=20, max_overflow=40)
- `init_db()` / `close_db()` for lifecycle management
- DB failure is non-fatal — system starts with warning in demo mode

---

## 13. Security

| Component | Module | Details |
|-----------|--------|---------|
| Password hashing | `security/password.py` | bcrypt via passlib |
| JWT | `security/jwt.py` | HS256, access token (30min) + refresh token (7 days), issuer validation |
| Rate limiting | `security/rate_limiter.py` | 60 requests per 60 seconds per IP (configurable) |
| CORS | `api/app.py` | Configurable origins, credentials support |
| Security headers | `api/middleware.py` | CSP, HSTS, X-Frame-Options, X-Content-Type-Options |
| Request logging | `api/middleware.py` | LoggingMiddleware for request/response audit |
| Auth dependency | `api/dependencies.py` | `get_current_active_user` for protected routes |
| Secret validation | `config/settings.py` | SECRET_KEY and JWT_SECRET_KEY min 32 chars |
| Environment isolation | `.env` | All secrets in environment, never in code |

---

## 14. Monitoring & Logging

### Logging (`logging/setup.py`)

- **Loguru**: Structured JSON logging with rotation (100MB per file, 30-day retention)
- **Log levels**: DEBUG (dev), INFO, WARNING, ERROR
- **Format**: JSON with timestamp, level, module, function, line, message
- **Output**: Console + file (`logs/system.log`)

### Prometheus Metrics (`monitoring/setup.py`)

- `/metrics` endpoint exposed on main server
- Metrics middleware tracks request count, latency, errors
- Ready for Grafana dashboard integration

### Sentry (optional)

- DSN configured via `SENTRY_DSN` env var
- Traces sample rate: 0.1 (10%)

---

## 15. Deployment

### Docker Services (`docker-compose.yml`)

| Service | Image | Ports | Depends On |
|---------|-------|-------|------------|
| `app` | forex-ai-system | 8000 | db, redis |
| `db` | postgres:16-alpine | 5432 | — |
| `redis` | redis:7-alpine | 6379 | — |
| `dashboard` | node:20 | 3000 | app |
| `nginx` | nginx:alpine | 80, 443 | app, dashboard |
| `prometheus` | prom/prometheus | 9090 | app |
| `grafana` | grafana/grafana | 3001 | prometheus |

### CI/CD (`.github/workflows/`)

- GitHub Actions pipeline:
  1. Lint (ruff)
  2. Type check (mypy)
  3. Test (pytest)
  4. Build Docker image
  5. Push to registry
  6. Deploy to production

### Production Deployment Script (`deployment/scripts/deploy.sh`)

```bash
./deployment/scripts/deploy.sh production
```

Creates directories, copies configs, deploys with docker-compose, runs health checks.

### Nginx (`deployment/nginx/`)

- Reverse proxy for app + dashboard
- SSL termination
- Security headers
- Static file serving
- WebSocket proxy support

---

## 16. Quick Start Guide

### Prerequisites
- Python 3.12+
- PostgreSQL 16+ (optional — demo mode works without)
- Docker & Docker Compose (optional, for production)

### Local Development

```bash
# 1. Clone the project
cd forex_ai_system

# 2. Install dependencies
pip install -e ".[dev]" --break-system-packages

# 3. Configure environment
cp .env.example .env
# Edit .env: set SECRET_KEY and JWT_SECRET_KEY (min 32 chars each)

# 4. Train ML models (downloads simulated data and trains)
python -m forex_ai_system.scripts.train_models --force

# 5. Run tests
pytest tests/ -v

# 6. Start the server
python -m forex_ai_system.main
# Server starts at http://localhost:8000

# 7. Open the web chat
# Visit http://localhost:8000/api/v1/chat

# 8. Get your first signal
# Visit http://localhost:8000/api/v1/analysis/signal/EURUSD
```

### Docker Deployment

```bash
# Build and start all services
docker-compose up -d

# Check logs
docker-compose logs -f app

# Stop all services
docker-compose down
```

### Model Training

```bash
# Train with default symbols (EURUSD, GBPUSD, USDJPY, etc.)
python -m forex_ai_system.scripts.train_models

# Force retrain
python -m forex_ai_system.scripts.train_models --force

# Specific symbols with timeframe override
python -m forex_ai_system.scripts.train_models --force --symbols EURUSD,GBPUSD,XAUUSD
```

Training fetches 2000 bars per symbol per timeframe (1h, 4h, 1d). On first system start without models, `SignalGenerator` auto-trains with simulated data.

### Running Tests

```bash
# All tests
pytest tests/ -v

# Specific test file
pytest tests/unit/test_indicators.py -v

# With coverage
pytest tests/ -v --cov=forex_ai_system
```

### Linting

```bash
# Full lint check
ruff check .

# Auto-fix
ruff check . --fix
```

Current lint status: 0 critical errors (F, E82, E74, E741 pass), ~82 cosmetic-only (E501 line length, N806 ML variable naming).

---

## 17. Operational Guide

### System States

| State | Condition | Behavior |
|-------|-----------|----------|
| **Demo** | `DEMO_MODE=true` (default) | All trades simulated, mock account data, DB optional |
| **Live** | `ALLOW_TRADING=true` | Real MT5 execution, risk checks enforced |
| **Circuit Broken** | 5 consecutive losses or daily loss > `max_daily_risk`% | Trade halted for 4 hours |
| **Training** | First start or `train_models --force` | ML models train on fetched/simulated data (30s–2min) |
| **DB Disconnected** | PostgreSQL unavailable | System starts with warning, all features degrade gracefully |

### Daily Operations

1. **Check system status**: `GET /api/v1/system/status`
2. **View risk summary**: `GET /api/v1/risk/summary`
3. **Check open positions**: `GET /api/v1/trading/positions`
4. **Get signals**: `GET /api/v1/analysis/signal/EURUSD`
5. **Monitor logs**: `tail -f logs/system.log` or `docker-compose logs -f app`
6. **Check Prometheus**: `GET /metrics`

### Understanding Signal Output

```json
{
  "symbol": "EURUSD",
  "direction": "buy",
  "confidence": 0.72,
  "strength": "buy",
  "entry_price": 1.10500,
  "stop_loss": 1.10250,
  "take_profit": 1.11000,
  "risk_reward_ratio": 1.80,
  "market_regime": "weak_uptrend",
  "volatility_state": "normal",
  "reason": "Bullish signal: 65% of weighted indicators aligned",
  "ml_prediction": 1.10650,
  "ml_probability": 0.68,
  "sentiment_score": 0.15,
  "decision_method": "ml_primary"
}
```

**Reading the output**:
- `direction`: buy/sell — the recommended trade direction
- `confidence`: 0.0–1.0 — how confident the system is (<0.5: weak, 0.5-0.7: moderate, 0.7+: strong)
- `strength`: strong_buy/buy/neutral_buy/neutral/neutral_sell/sell/strong_sell
- `market_regime`: strong_uptrend / weak_uptrend / ranging / weak_downtrend / strong_downtrend / high_volatility
- `ml_prediction`: LSTM's predicted future price
- `ml_probability`: Ensemble classifier's confidence in the direction
- `decision_method`: How the ML component arrived at its decision

### Understanding Risk Validation

```json
{
  "allowed": true,
  "reason": "All risk checks passed",
  "checks": [
    {"passed": true, "check": "max_open_trades", "current": 2, "limit": 10},
    {"passed": true, "check": "daily_risk", "current": 1.2, "limit": 10.0},
    {"passed": true, "check": "max_drawdown", "current": 5.2, "limit": 20.0},
    {"passed": true, "check": "position_size", "current": 1.5, "limit": 3.0},
    {"passed": true, "check": "symbol_risk", "symbol": "XAUUSD", "is_high_risk": true},
    {"passed": true, "check": "trading_hours"},
    {"passed": true, "check": "volume_limits", "current": 0.1, "limit": 10.0}
  ]
}
```

### Troubleshooting

**Server won't start**:
- Check `.env` has `SECRET_KEY` and `JWT_SECRET_KEY` (min 32 chars)
- Check PostgreSQL is running (or use demo mode without DB)
- Check port 8000 is free

**ML models not found**:
- The system auto-trains on first signal request
- Or: `python -m forex_ai_system.scripts.train_models --force`

**No data for symbol**:
- MT5 not connected → simulated data auto-generated
- Check MT5 credentials if live data needed

**Telegram bot not responding**:
- Check `TELEGRAM_BOT_TOKEN` in `.env`
- Bot starts automatically with the server
- Use webhook mode for production: set `TELEGRAM_WEBHOOK_URL`

**All tests fail**:
- Ensure dependencies installed: `pip install -e ".[dev]" --break-system-packages`
- TensorFlow may need separate pip install

---

## 18. Supported Markets

### 16 Supported Symbols

| Symbol | Type | Nickname |
|--------|------|----------|
| EURUSD | Major | Fibre |
| GBPUSD | Major | Cable |
| USDJPY | Major | Ninja |
| USDCHF | Major | Swissy |
| USDCAD | Major | Loonie |
| AUDUSD | Major | Aussie |
| NZDUSD | Major | Kiwi |
| EURGBP | Cross | — |
| EURJPY | Cross | — |
| GBPJPY | Cross | — |
| EURCHF | Cross | — |
| AUDJPY | Cross | — |
| CHFJPY | Cross | — |
| NZDJPY | Cross | — |
| XAUUSD | Commodity | Gold |
| BTCUSD | Crypto | Bitcoin |

### Pip Values

| Symbol Type | Pip Value |
|-------------|-----------|
| Forex (non-JPY) | 0.0001 |
| Forex (JPY) | 0.01 |
| XAU/XAG | 0.10 |
| BTC/ETH | 1.00 |

---

## 19. Configuration Reference

All settings in `config/settings.py`, loaded from `.env` file via Pydantic.

### Core Settings
| Variable | Default | Description |
|----------|---------|-------------|
| `APP_NAME` | ForexAISystem | Application name |
| `APP_VERSION` | 1.0.0 | Version string |
| `ENVIRONMENT` | development | development / staging / production |
| `DEBUG` | false | Debug mode |
| `SECRET_KEY` | (required) | 32+ char random string |
| `API_V1_PREFIX` | /api/v1 | API base path |

### Database
| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_URL` | postgresql+asyncpg://... | Async PostgreSQL URL |
| `DATABASE_URL_SYNC` | postgresql+psycopg2://... | Sync URL for Alembic |
| `DB_POOL_SIZE` | 20 | Connection pool size |
| `DB_MAX_OVERFLOW` | 40 | Max overflow connections |

### Trading
| Variable | Default | Description |
|----------|---------|-------------|
| `DEFAULT_RISK_PER_TRADE` | 1.0 | Default risk % per trade |
| `MAX_RISK_PER_TRADE` | 3.0 | Maximum risk % per trade |
| `MAX_DAILY_RISK` | 10.0 | Maximum daily risk % |
| `MAX_DRAWDOWN_PERCENT` | 20.0 | Maximum drawdown % |
| `MAX_OPEN_TRADES` | 10 | Maximum concurrent trades |
| `DEFAULT_STOP_LOSS_PIPS` | 30 | Default SL in pips |
| `DEFAULT_TAKE_PROFIT_PIPS` | 60 | Default TP in pips |
| `DEFAULT_LEVERAGE` | 30 | Account leverage |
| `POSITION_SIZING_METHOD` | fixed_percentage | Default position sizing method |
| `ALLOW_TRADING` | false | **Enable live trading** |
| `DEMO_MODE` | true | Demo/simulation mode |

### MetaTrader 5
| Variable | Default | Description |
|----------|---------|-------------|
| `MT5_ACCOUNT` | 0 | MT5 account number |
| `MT5_PASSWORD` | (required) | MT5 password |
| `MT5_SERVER` | ICMarkets-Demo | MT5 server |
| `MT5_PATH` | (path) | MT5 terminal executable |
| `MT5_TIMEOUT` | 60000 | Connection timeout ms |
| `MT5_DEMO` | true | Demo account flag |

### Telegram
| Variable | Default | Description |
|----------|---------|-------------|
| `TELEGRAM_BOT_TOKEN` | (required) | Bot token from BotFather |
| `TELEGRAM_WEBHOOK_URL` | (optional) | Webhook URL for production |
| `TELEGRAM_ADMIN_IDS` | (optional) | Comma-separated admin user IDs |
| `TELEGRAM_ALLOWED_USERS` | * | Comma-separated allowed users |

### Security
| Variable | Default | Description |
|----------|---------|-------------|
| `JWT_SECRET_KEY` | (required) | 32+ char JWT signing key |
| `JWT_ALGORITHM` | HS256 | JWT algorithm |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | 30 | Access token TTL |
| `JWT_REFRESH_TOKEN_EXPIRE_DAYS` | 7 | Refresh token TTL |
| `RATE_LIMIT_REQUESTS` | 60 | Requests per period |
| `RATE_LIMIT_PERIOD_SECONDS` | 60 | Rate limit period |
| `CORS_ORIGINS` | http://localhost:3000 | Allowed origins |

### Feature Flags
| Variable | Default | Description |
|----------|---------|-------------|
| `ENABLE_NEWS_SENTIMENT` | true | News sentiment analysis |
| `ENABLE_ML_PREDICTIONS` | true | ML model predictions |
| `ENABLE_BACKTESTING` | true | Backtesting engine |
| `ENABLE_AUTO_TRADING` | false | Automated trading |
| `ENABLE_DASHBOARD` | true | Web dashboard |

---

## 20. Tests

### Test Structure

```
tests/
├── conftest.py           # Shared fixtures (sample DataFrames, mock providers)
├── unit/
│   ├── test_indicators.py  # RSI, MACD, EMA, BB, Stochastic, ATR values
│   ├── test_patterns.py    # Doji, Hammer, Engulfing detection
│   └── test_security.py    # Password hashing, JWT creation/verification
```

### Current Coverage

- **22 tests total, all passing**
- Test duration: ~16 seconds
- Warning: `crypt` deprecation (passlib, Python 3.13+)

### Test Descriptions

**test_indicators.py**:
- `test_rsi_calculation`: RSI values match expected range (0–100)
- `test_macd_calculation`: MACD line, signal, histogram values
- `test_ema_calculation`: EMA values at specified periods
- `test_bollinger_bands`: Upper/lower band calculations
- `test_stochastic_calculation`: %K and %D values
- `test_atr_calculation`: Average True Range
- `test_calculate_all`: All indicators computed without error

**test_patterns.py**:
- `test_doji_detection`: Doji identified with small body
- `test_hammer_detection`: Hammer pattern detection
- `test_engulfing_detection`: Bullish/bearish engulfing
- `test_no_pattern`: Random data returns empty pattern list

**test_security.py**:
- `test_password_hashing`: Hash verification, mismatch detection
- `test_jwt_creation`: Token generation with correct payload
- `test_jwt_verification`: Valid token verification
- `test_jwt_expiration`: Expired token rejection
- `test_jwt_invalid_signature`: Tampered token rejection

### Running Tests

```bash
# All tests
pytest tests/ -v

# Specific test
pytest tests/unit/test_indicators.py::test_rsi_calculation -v
```

---

## 21. File Map

### Core Application (79 .py files)

```
forex_ai_system/
├── __init__.py
├── main.py                          # App entry point: uvicorn runner
├── tasks.py                         # Celery-like async tasks
├── ai_engine/
│   ├── __init__.py
│   ├── confidence_scorer.py         # Multi-factor confidence calculation
│   ├── pattern_detector.py          # 11 candlestick patterns
│   ├── regime_detector.py           # Market regime classifier
│   ├── signal_generator.py          # Signal pipeline orchestrator
│   ├── trainer.py                   # Model training orchestration
│   └── ml_models/
│       ├── __init__.py
│       ├── ensemble_classifier.py   # RF+GB+AdaBoost ensemble
│       ├── feature_engineering.py   # 121→60 feature pipeline
│       └── lstm_predictor.py        # LSTM price predictor
├── api/
│   ├── __init__.py
│   ├── app.py                       # FastAPI application factory
│   ├── dependencies.py              # Auth/DB dependency injection
│   ├── middleware.py                 # Logging, rate limit, security headers
│   └── routes.py                    # 15+ API endpoints + WebSocket
├── backtesting/
│   ├── __init__.py
│   └── engine.py                    # Backtest engine with 17 metrics
├── chatbot/
│   ├── __init__.py
│   ├── bot.py                       # Telegram bot (16 commands)
│   └── engine.py                    # Web chat engine (12 intents)
├── config/
│   ├── __init__.py
│   └── settings.py                  # Pydantic Settings (60+ vars)
├── database/
│   ├── __init__.py
│   ├── base.py                      # SQLAlchemy declarative base
│   ├── session.py                   # Async engine + session lifecycle
│   ├── migrations/
│   │   └── env.py                   # Alembic environment
│   ├── models/                      # 12 SQLAlchemy ORM models
│   │   ├── __init__.py
│   │   ├── account.py
│   │   ├── alert.py
│   │   ├── analysis.py
│   │   ├── backtest.py
│   │   ├── chat.py
│   │   ├── market_data.py
│   │   ├── risk.py
│   │   ├── signal.py
│   │   ├── strategy.py
│   │   ├── trade.py
│   │   └── user.py
│   └── repositories/
│       └── __init__.py
├── indicators/
│   ├── __init__.py
│   ├── calculator.py                # 20+ technical indicators
│   └── smc.py                       # SMC/ICT logic
├── logging/
│   ├── __init__.py
│   └── setup.py                     # Loguru JSON logger
├── market_data/
│   ├── __init__.py
│   └── providers.py                 # MT5 + YFinance + Simulated
├── monitoring/
│   └── setup.py                     # Prometheus metrics
├── news_analysis/
│   ├── __init__.py
│   ├── news_collector.py            # Multi-source news aggregation
│   └── sentiment_analyzer.py        # VADER + TextBlob
├── risk_management/
│   ├── __init__.py
│   ├── circuit_breaker.py           # Loss limits, sessions, news avoidance
│   ├── correlation_manager.py       # 15-pair correlation matrix
│   ├── manager.py                   # Risk subsystem facade
│   ├── position_sizing.py           # 4 position sizing methods
│   ├── rules.py                     # 8 risk rules
│   └── trade_audit.py              # CSV trade audit logging
├── scripts/
│   ├── __init__.py
│   └── train_models.py             # CLI model training command
├── security/
│   ├── __init__.py
│   ├── jwt.py                      # JWT create/verify/refresh
│   ├── password.py                 # bcrypt hashing
│   └── rate_limiter.py            # Token bucket rate limiter
├── strategies/
│   ├── __init__.py
│   └── ema_cross.py               # EMA crossover strategy
├── trading_engine/
│   ├── __init__.py
│   ├── execution.py               # Trade execution + simulation
│   ├── orders.py                  # Order management
│   └── positions.py               # Position tracking
├── utils/
│   ├── __init__.py
│   └── helpers.py                 # Utility functions
├── websocket/
│   └── manager.py                 # WebSocket connection manager
├── static/
│   └── chat.html                  # Web chat UI (dark theme, SSE)
└── tests/
    ├── conftest.py                # Test fixtures
    └── unit/
        ├── test_indicators.py     # Indicator tests
        ├── test_patterns.py       # Pattern detection tests
        └── test_security.py       # Security tests
```

### Deployment & Config (outside Python package)

```
forex_ai_system/
├── .env.example                       # All config variables
├── AGENTS.md                          # Dev instructions for AI agents
├── README.md                          # Project overview
├── pyproject.toml                     # Dependencies + tool config
├── alembic.ini                        # Alembic config
├── Dockerfile                         # App Docker image
├── docker-compose.yml                 # 7 services
├── deployment/
│   ├── nginx/
│   │   ├── nginx.conf
│   │   ├── locations/
│   │   └── ssl/ (certs)
│   ├── scripts/
│   │   └── deploy.sh
│   └── supervisor/
│       └── app.conf
├── .github/
│   └── workflows/
│       ├── ci.yml
│       └── cd.yml
├── docker/
│   ├── app/
│   │   └── Dockerfile
│   └── postgres/
│       └── init.sql
└── docs/
    └── SYSTEM.md                      # ← You are here
```
