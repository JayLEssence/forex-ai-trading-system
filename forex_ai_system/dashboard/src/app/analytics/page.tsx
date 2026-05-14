'use client'

import { useState } from 'react'
import { BarChart3, TrendingUp, TrendingDown, DollarSign, Percent } from 'lucide-react'
import { Navbar } from '@/components/Layout/Navbar'
import { api } from '@/lib/api'
import { formatCurrency } from '@/lib/utils'

const SYMBOLS = ['EURUSD', 'GBPUSD', 'USDJPY', 'USDCHF', 'USDCAD', 'AUDUSD', 'NZDUSD', 'XAUUSD']
const TIMEFRAMES = ['1h', '4h', '1d']

export default function AnalyticsPage() {
  const [config, setConfig] = useState({ symbol: 'EURUSD', timeframe: '1h', days: 30, initial_balance: 10000 })
  const [result, setResult] = useState<any>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const runBacktest = async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await api.runBacktest(config)
      setResult(res)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen bg-gray-950">
      <Navbar wsConnected={false} onRefresh={() => {}} />
      <main className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <div className="bg-gray-900 border border-gray-800 rounded-xl p-6 shadow-lg">
            <div className="text-lg font-semibold text-gray-200 mb-4">Backtest Configuration</div>
            <div className="space-y-4">
              <div>
                <label className="block text-sm text-gray-400 mb-1">Symbol</label>
                <select
                  value={config.symbol}
                  onChange={e => setConfig(f => ({ ...f, symbol: e.target.value }))}
                  className="w-full bg-gray-800 border border-gray-700 rounded-lg px-4 py-2 text-gray-100"
                >
                  {SYMBOLS.map(s => <option key={s} value={s}>{s}</option>)}
                </select>
              </div>
              <div>
                <label className="block text-sm text-gray-400 mb-1">Timeframe</label>
                <div className="grid grid-cols-3 gap-2">
                  {TIMEFRAMES.map(tf => (
                    <button
                      key={tf}
                      onClick={() => setConfig(f => ({ ...f, timeframe: tf }))}
                      className={`py-2 rounded-lg text-sm font-medium transition-colors ${
                        config.timeframe === tf
                          ? 'bg-blue-600 text-white'
                          : 'bg-gray-800 text-gray-400 hover:bg-gray-700'
                      }`}
                    >
                      {tf}
                    </button>
                  ))}
                </div>
              </div>
              <div>
                <label className="block text-sm text-gray-400 mb-1">Days</label>
                <input
                  type="number"
                  value={config.days}
                  onChange={e => setConfig(f => ({ ...f, days: parseInt(e.target.value) || 30 }))}
                  min={7}
                  max={365}
                  className="w-full bg-gray-800 border border-gray-700 rounded-lg px-4 py-2 text-gray-100"
                />
              </div>
              <div>
                <label className="block text-sm text-gray-400 mb-1">Initial Balance ($)</label>
                <input
                  type="number"
                  value={config.initial_balance}
                  onChange={e => setConfig(f => ({ ...f, initial_balance: parseInt(e.target.value) || 10000 }))}
                  min={1000}
                  step={1000}
                  className="w-full bg-gray-800 border border-gray-700 rounded-lg px-4 py-2 text-gray-100"
                />
              </div>
              <button
                onClick={runBacktest}
                disabled={loading}
                className="w-full bg-blue-600 hover:bg-blue-700 disabled:bg-gray-700 disabled:text-gray-500 text-white font-medium py-2.5 px-4 rounded-lg transition-colors"
              >
                {loading ? 'Running...' : 'Run Backtest'}
              </button>
              {error && (
                <div className="text-sm p-3 rounded-lg bg-red-900/20 text-red-400">{error}</div>
              )}
            </div>
          </div>

          <div className="lg:col-span-2 bg-gray-900 border border-gray-800 rounded-xl p-6 shadow-lg">
            <div className="text-lg font-semibold text-gray-200 mb-4">Backtest Results</div>
            {!result ? (
              <div className="flex flex-col items-center justify-center h-80 text-gray-500 gap-3">
                <BarChart3 className="w-12 h-12 text-gray-700" />
                <span>Configure and run a backtest to see results</span>
              </div>
            ) : (
              <div className="space-y-6">
                <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
                  <MetricCard icon={DollarSign} label="Initial" value={formatCurrency(result.initial_initial_balance)} />
                  <MetricCard icon={DollarSign} label="Final" value={formatCurrency(result.final_initial_balance)} />
                  <MetricCard icon={DollarSign} label="Total P&L" value={formatCurrency(result.total_profit)} valueClass={result.total_profit >= 0 ? 'text-green-400' : 'text-red-400'} />
                  <MetricCard icon={Percent} label="Win Rate" value={`${(result.win_rate * 100).toFixed(1)}%`} />
                </div>
                <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
                  <MetricCard icon={BarChart3} label="Total Trades" value={result.total_trades.toString()} />
                  <MetricCard icon={TrendingUp} label="Winners" value={result.winning_trades.toString()} valueClass="text-green-400" />
                  <MetricCard icon={TrendingDown} label="Losers" value={result.losing_trades.toString()} valueClass="text-red-400" />
                  <MetricCard icon={TrendingUp} label="Profit Factor" value={result.profit_factor.toFixed(2)} />
                </div>
                <div className="grid grid-cols-2 gap-4">
                  <MetricCard icon={TrendingDown} label="Max Drawdown" value={`${(result.max_drawdown * 100).toFixed(2)}%`} valueClass="text-red-400" />
                  <MetricCard icon={BarChart3} label="Sharpe Ratio" value={result.sharpe_ratio.toFixed(2)} />
                </div>
              </div>
            )}
          </div>
        </div>
      </main>
    </div>
  )
}

function MetricCard({ icon: Icon, label, value, valueClass }: {
  icon: any; label: string; value: string; valueClass?: string
}) {
  return (
    <div className="bg-gray-800 rounded-lg p-4">
      <div className="flex items-center gap-2 mb-1">
        <Icon className="w-4 h-4 text-blue-400" />
        <span className="text-xs text-gray-500">{label}</span>
      </div>
      <div className={`text-lg font-bold ${valueClass ?? 'text-gray-100'}`}>{value}</div>
    </div>
  )
}
