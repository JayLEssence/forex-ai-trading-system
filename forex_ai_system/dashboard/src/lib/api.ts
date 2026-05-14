import type {
  Signal, AccountInfo, MarketRate, RiskValidation, Position,
  SystemStatus, LearningStatus, BacktestResult, IndicatorData,
  ValidationStatus, ValidationData, ValidationSignalEntry,
} from '@/types'

const API_BASE = process.env.NEXT_PUBLIC_API_URL || '/api/v1'

async function fetchJSON<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${url}`, {
    headers: { 'Content-Type': 'application/json', ...init?.headers },
    ...init,
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export const api = {
  getSignal: (symbol: string, timeframe = '1h') =>
    fetchJSON<Signal>(`/analysis/signal/${symbol}?timeframe=${timeframe}`),

  getIndicators: (symbol: string) =>
    fetchJSON<IndicatorData>(`/analysis/indicators/${symbol}`),

  getRates: (symbol: string, timeframe = '1h', bars = 100) =>
    fetchJSON<{ data: MarketRate[] }>(`/market/rates/${symbol}?timeframe=${timeframe}&bars=${bars}`)
      .then(r => r.data),

  getQuote: (symbol: string) =>
    fetchJSON<{ symbol: string; bid: number; ask: number; spread: number }>(`/market/quote/${symbol}`),

  getAccount: () =>
    fetchJSON<AccountInfo>('/trading/account'),

  getPositions: () =>
    fetchJSON<{ positions: Position[] }>('/trading/positions').then(r => r.positions),

  openTrade: (data: { symbol: string; type: 'buy' | 'sell'; volume: number; stop_loss?: number; take_profit?: number }) =>
    fetchJSON<{ ticket: number }>('/trading/open', {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  closeTrade: (ticket: number) =>
    fetchJSON<{ success: boolean }>(`/trading/close/${ticket}`, { method: 'POST' }),

  validateRisk: (data: { symbol: string; direction: string; volume: number; price: number; account_balance: number }) =>
    fetchJSON<RiskValidation>('/risk/validate', {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  getRiskSummary: () =>
    fetchJSON<{
      max_daily_risk: number
      current_daily_risk: number
      max_open_trades: number
      current_open_trades: number
      max_leverage: number
      current_leverage: number
      daily_loss_count: number
      max_consecutive_losses: number
      consecutive_losses: number
    }>('/risk/summary'),

  getSystemStatus: () =>
    fetchJSON<SystemStatus>('/system/status'),

  getLearningStatus: () =>
    fetchJSON<LearningStatus>('/learning/status'),

  runBacktest: (config: {
    symbol: string
    timeframe: string
    days: number
    initial_balance: number
  }) =>
    fetchJSON<BacktestResult>('/backtest/run', {
      method: 'POST',
      body: JSON.stringify(config),
    }),

  sendChatMessage: (message: string, sessionId = 'default') =>
    fetchJSON<{ response: string }>('/chat/message', {
      method: 'POST',
      body: JSON.stringify({ message, session_id: sessionId }),
    }),

  getValidationStatus: () =>
    fetchJSON<{ status: string; data: ValidationStatus }>('/validation/status').then(r => r.data),

  getValidationMetrics: () =>
    fetchJSON<{ status: string; data: ValidationData }>('/validation/metrics').then(r => r.data),

  getValidationSignals: (params?: { symbol?: string; direction?: string; outcome?: string; limit?: number; offset?: number }) => {
    const q = new URLSearchParams()
    if (params?.symbol) q.set('symbol', params.symbol)
    if (params?.direction) q.set('direction', params.direction)
    if (params?.outcome) q.set('outcome', params.outcome)
    if (params?.limit) q.set('limit', String(params.limit))
    if (params?.offset) q.set('offset', String(params.offset))
    return fetchJSON<{ status: string; data: { signals: ValidationSignalEntry[]; total: number } }>(
      `/validation/signals?${q.toString()}`
    ).then(r => r.data)
  },

  getSymbolPerformance: (symbol: string) =>
    fetchJSON<{ status: string; data: Record<string, unknown> }>(`/validation/performance/${symbol}`).then(r => r.data),

  getEdgeAnalysis: () =>
    fetchJSON<{ status: string; data: Record<string, { total: number; correct: number; incorrect: number; neutral: number; win_rate: number }> }>('/validation/edge-analysis').then(r => r.data),

  login: (username: string, password: string) =>
    fetchJSON<{ access_token: string; refresh_token: string; token_type: string }>('/auth/login', {
      method: 'POST', body: JSON.stringify({ username, password }),
    }),

  register: (username: string, email: string, password: string) =>
    fetchJSON<{ id: number; username: string; role: string }>('/auth/register', {
      method: 'POST', body: JSON.stringify({ username, email, password }),
    }),

  getMe: (token: string) =>
    fetchJSON<{ sub: string; role: string; email?: string }>('/auth/me', {
      headers: { Authorization: `Bearer ${token}` },
    }),
}
