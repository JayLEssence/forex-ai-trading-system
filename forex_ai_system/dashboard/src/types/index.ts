export interface Signal {
  symbol: string
  direction: 'buy' | 'sell' | 'neutral'
  confidence: number
  strength: string
  entry_price: number
  stop_loss: number
  take_profit: number
  risk_reward_ratio: number
  timeframe: string
  reason: string
  market_regime: string
  volatility_state: string
  ml_prediction: number
  ml_probability: number
  sentiment_score: number | null
  multi_timeframe_alignment: Record<string, string>
  timestamp: string
}

export interface AccountInfo {
  login: number
  server: string
  balance: number
  equity: number
  margin: number
  free_margin: number
  profit: number
  leverage: number
  currency: string
}

export interface MarketRate {
  timestamp: string
  open: number
  high: number
  low: number
  close: number
  volume: number
}

export interface RiskCheck {
  passed: boolean
  check: string
  current?: number
  limit?: number
  reason?: string
}

export interface RiskValidation {
  allowed: boolean
  reason: string
  checks: RiskCheck[]
}

export interface Position {
  ticket: number
  symbol: string
  type: 'buy' | 'sell'
  volume: number
  price_open: number
  price_current: number
  stop_loss: number
  take_profit: number
  profit: number
  swap: number
  comment: string
  time: string
}

export interface SystemStatus {
  app_name: string
  version: string
  environment: string
  mt5_connected: boolean
  trading_enabled: boolean
  demo_mode: boolean
  account: AccountInfo
  features: {
    news_sentiment: boolean
    ml_predictions: boolean
    backtesting: boolean
    auto_trading: boolean
    dashboard: boolean
  }
  timestamp: string
}

export interface LearningStatus {
  running: boolean
  cycle_count: number
  last_full_retrain: string | null
  drift: {
    detected: boolean
    running_accuracy: number
    window_accuracy: number
    trend: string
    total_predictions: number
    checked: number
  }
  registry: {
    ensemble: ModelRegistryEntry
    lstm: ModelRegistryEntry
    online: ModelRegistryEntry
  }
  online_learner: {
    model_loaded: boolean
    classes_initialized: boolean
    samples_seen: number
  }
}

interface ModelRegistryEntry {
  current_version: number | null
  current_metrics: Record<string, number> | null
  version_count: number
  total_swaps: number
}

export interface ChatMessage {
  session_id: string
  message: string
  timestamp?: string
}

export interface ChatResponse {
  type: string
  text?: string
}

export interface BacktestConfig {
  symbol: string
  timeframe: string
  days: number
  initial_balance: number
}

export interface BacktestResult {
  total_trades: number
  winning_trades: number
  losing_trades: number
  win_rate: number
  profit_factor: number
  total_profit: number
  max_drawdown: number
  sharpe_ratio: number
  initial_balance: number
  final_balance: number
}

export interface ValidationStatus {
  running: boolean
  evaluation_count: number
  last_metrics_snapshot: string | null
  captured_signals: number
  engine_active: boolean
  evaluation_intervals_minutes: number[]
}

export interface ValidationEdgeBucket {
  total: number
  correct: number
  incorrect: number
  neutral: number
  win_rate: number
}

export interface ValidationSignalEntry {
  id: number
  signal_uuid: string
  symbol: string
  timeframe: string
  direction: string
  confidence: number
  edge_strength_score: number
  entry_price: number
  stop_loss: number | null
  take_profit: number | null
  reason: string | null
  generated_at: string
  outcome?: ValidationResultEntry[]
  overall_outcome?: string
}

export interface ValidationResultEntry {
  id: number
  signal_id: number
  interval: string
  evaluated_at: string
  price_at_signal: number
  price_at_evaluation: number
  price_change_pct: number
  max_favorable_excursion: number
  max_adverse_excursion: number
  actual_direction: string
  outcome: string
  is_latest: boolean
}

export interface ValidationMetrics {
  global_metrics: Record<string, unknown>
  edge_score_analysis: Record<string, ValidationEdgeBucket>
  recent_signals: Array<{
    id: number
    symbol: string
    direction: string
    confidence: number
    edge_strength_score: number
    generated_at: string
    overall_outcome: string
  }>
  total_signals_tracked: number
}

export interface InsightItem {
  type: 'positive' | 'warning' | 'negative' | 'info'
  message: string
}

export interface ValidationData {
  metrics: ValidationMetrics
  insights: InsightItem[]
}

export interface IndicatorData {
  rsi: number
  macd: {
    macd: number
    signal: number
    histogram: number
  }
  bb: {
    upper: number
    middle: number
    lower: number
  }
  atr: number
  stoch: {
    k: number
    d: number
  }
  adx: number
}
