'use client'

import { Activity } from 'lucide-react'
import type { Signal } from '@/types'
import { formatPrice } from '@/lib/utils'

interface SignalCardProps {
  signal: Signal | null
  symbol: string
  loading?: boolean
  onExecute?: () => void
}

export function SignalCard({ signal, symbol, loading, onExecute }: SignalCardProps) {
  if (loading) {
    return (
      <div className="bg-gray-900 border border-gray-800 rounded-xl p-6 shadow-lg">
        <div className="text-lg font-semibold text-gray-200 mb-4">AI Signal - {symbol}</div>
        <div className="flex items-center justify-center h-64 text-gray-500">Loading...</div>
      </div>
    )
  }

  if (!signal) {
    return (
      <div className="bg-gray-900 border border-gray-800 rounded-xl p-6 shadow-lg">
        <div className="text-lg font-semibold text-gray-200 mb-4">AI Signal - {symbol}</div>
        <div className="flex items-center justify-center h-64 text-gray-500">No signal available</div>
      </div>
    )
  }

  const dirColor = signal.direction === 'buy' ? 'bg-green-900/20 text-green-400' :
    signal.direction === 'sell' ? 'bg-red-900/20 text-red-400' :
    'bg-gray-800 text-gray-400'

  return (
    <div className="bg-gray-900 border border-gray-800 rounded-xl p-6 shadow-lg">
      <div className="text-lg font-semibold text-gray-200 mb-4">AI Signal - {symbol}</div>
      <div className="space-y-4">
        <div className={`text-center p-4 rounded-lg ${dirColor}`}>
          <div className="text-3xl font-bold mb-1">{signal.direction.toUpperCase()}</div>
          <div className="text-sm">Confidence: {(signal.confidence * 100).toFixed(0)}%</div>
        </div>

        <div className="space-y-2.5 text-sm">
          <Row label="Entry" value={formatPrice(signal.entry_price)} />
          <Row label="Stop Loss" value={formatPrice(signal.stop_loss)} valueClass="text-red-400" />
          <Row label="Take Profit" value={formatPrice(signal.take_profit)} valueClass="text-green-400" />
          <Row label="R/R Ratio" value={`1:${signal.risk_reward_ratio.toFixed(2)}`} />
          <Row label="Market Regime" value={signal.market_regime} />
          <Row label="Volatility" value={signal.volatility_state} />
        </div>

        {onExecute && (
          <button
            onClick={onExecute}
            className="w-full bg-blue-600 hover:bg-blue-700 text-white font-medium py-2.5 px-4 rounded-lg transition-colors flex items-center justify-center gap-2 mt-4"
          >
            <Activity className="w-4 h-4" />
            Execute Trade
          </button>
        )}
      </div>
    </div>
  )
}

function Row({ label, value, valueClass }: { label: string; value: string; valueClass?: string }) {
  return (
    <div className="flex justify-between">
      <span className="text-gray-400">{label}</span>
      <span className={`font-mono ${valueClass ?? 'text-gray-200'}`}>{value}</span>
    </div>
  )
}
