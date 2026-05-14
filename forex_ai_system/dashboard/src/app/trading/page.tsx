'use client'

import { useState, useEffect, useCallback } from 'react'
import { ArrowUpRight, ArrowDownRight, X } from 'lucide-react'
import { Navbar } from '@/components/Layout/Navbar'
import { AccountSummary } from '@/components/Account/AccountSummary'
import { useAccount, usePolling } from '@/lib/hooks'
import { api } from '@/lib/api'
import type { Position, RiskValidation } from '@/types'
import { formatCurrency, formatPrice } from '@/lib/utils'

const SYMBOLS = ['EURUSD', 'GBPUSD', 'USDJPY', 'USDCHF', 'USDCAD', 'AUDUSD', 'NZDUSD', 'XAUUSD']

export default function TradingPage() {
  const [positions, setPositions] = useState<Position[]>([])
  const [risk, setRisk] = useState<RiskValidation | null>(null)
  const [executing, setExecuting] = useState(false)
  const [result, setResult] = useState<string | null>(null)
  const { account } = useAccount()

  const [form, setForm] = useState({
    symbol: 'EURUSD',
    type: 'buy' as 'buy' | 'sell',
    volume: 0.1,
    stopLoss: 0,
    takeProfit: 0,
  })

  const fetchData = useCallback(async () => {
    try {
      const [posData, riskData] = await Promise.all([
        api.getPositions().catch(() => []),
        api.validateRisk({
          symbol: form.symbol,
          direction: form.type,
          volume: form.volume,
          price: 0,
          account_balance: account?.balance ?? 10000,
        }).catch(() => null),
      ])
      setPositions(posData)
      setRisk(riskData)
    } catch {}
  }, [form.symbol, form.type, form.volume, account?.balance])

  useEffect(() => { fetchData() }, [fetchData])
  usePolling(fetchData, 15000)

  const executeTrade = async () => {
    setExecuting(true)
    setResult(null)
    try {
      const res = await api.openTrade({
        symbol: form.symbol,
        type: form.type,
        volume: form.volume,
        stop_loss: form.stopLoss || undefined,
        take_profit: form.takeProfit || undefined,
      })
      setResult(`Trade executed: Ticket #${res.ticket}`)
      fetchData()
    } catch (e) {
      setResult(`Failed: ${(e as Error).message}`)
    } finally {
      setExecuting(false)
    }
  }

  const closeTrade = async (ticket: number) => {
    try {
      await api.closeTrade(ticket)
      fetchData()
    } catch {}
  }

  const pass = (check: string) => risk?.checks.find(c => c.check === check)?.passed

  return (
    <div className="min-h-screen bg-gray-950">
      <Navbar wsConnected={false} onRefresh={fetchData} />
      <main className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <AccountSummary account={account} />

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 mt-8">
          <div className="bg-gray-900 border border-gray-800 rounded-xl p-6 shadow-lg">
            <div className="text-lg font-semibold text-gray-200 mb-4">New Trade</div>
            <div className="space-y-4">
              <div>
                <label className="block text-sm text-gray-400 mb-1">Symbol</label>
                <select
                  value={form.symbol}
                  onChange={e => setForm(f => ({ ...f, symbol: e.target.value }))}
                  className="w-full bg-gray-800 border border-gray-700 rounded-lg px-4 py-2 text-gray-100"
                >
                  {SYMBOLS.map(s => <option key={s} value={s}>{s}</option>)}
                </select>
              </div>
              <div>
                <label className="block text-sm text-gray-400 mb-1">Direction</label>
                <div className="grid grid-cols-2 gap-2">
                  <button
                    onClick={() => setForm(f => ({ ...f, type: 'buy' }))}
                    className={`py-2 rounded-lg font-medium transition-colors ${
                      form.type === 'buy'
                        ? 'bg-green-600 text-white'
                        : 'bg-gray-800 text-gray-400 hover:bg-gray-700'
                    }`}
                  >
                    <ArrowUpRight className="w-4 h-4 inline mr-1" /> Buy
                  </button>
                  <button
                    onClick={() => setForm(f => ({ ...f, type: 'sell' }))}
                    className={`py-2 rounded-lg font-medium transition-colors ${
                      form.type === 'sell'
                        ? 'bg-red-600 text-white'
                        : 'bg-gray-800 text-gray-400 hover:bg-gray-700'
                    }`}
                  >
                    <ArrowDownRight className="w-4 h-4 inline mr-1" /> Sell
                  </button>
                </div>
              </div>
              <div>
                <label className="block text-sm text-gray-400 mb-1">Volume (lots)</label>
                <input
                  type="number"
                  value={form.volume}
                  onChange={e => setForm(f => ({ ...f, volume: parseFloat(e.target.value) || 0 }))}
                  step={0.01}
                  min={0.01}
                  max={10}
                  className="w-full bg-gray-800 border border-gray-700 rounded-lg px-4 py-2 text-gray-100"
                />
              </div>
              <div>
                <label className="block text-sm text-gray-400 mb-1">Stop Loss (optional)</label>
                <input
                  type="number"
                  value={form.stopLoss || ''}
                  onChange={e => setForm(f => ({ ...f, stopLoss: parseFloat(e.target.value) || 0 }))}
                  step={0.0001}
                  className="w-full bg-gray-800 border border-gray-700 rounded-lg px-4 py-2 text-gray-100"
                />
              </div>
              <div>
                <label className="block text-sm text-gray-400 mb-1">Take Profit (optional)</label>
                <input
                  type="number"
                  value={form.takeProfit || ''}
                  onChange={e => setForm(f => ({ ...f, takeProfit: parseFloat(e.target.value) || 0 }))}
                  step={0.0001}
                  className="w-full bg-gray-800 border border-gray-700 rounded-lg px-4 py-2 text-gray-100"
                />
              </div>

              {risk && (
                <div className="space-y-1">
                  <div className="text-xs text-gray-500">Risk Checks:</div>
                  {risk.checks.slice(0, 5).map(c => (
                    <div key={c.check} className={`flex items-center gap-2 text-xs ${c.passed ? 'text-green-400' : 'text-red-400'}`}>
                      <span className={`w-1.5 h-1.5 rounded-full ${c.passed ? 'bg-green-400' : 'bg-red-400'}`} />
                      {c.check.replace(/_/g, ' ')}
                    </div>
                  ))}
                </div>
              )}

              <button
                onClick={executeTrade}
                disabled={executing || !risk?.allowed}
                className="w-full bg-blue-600 hover:bg-blue-700 disabled:bg-gray-700 disabled:text-gray-500 text-white font-medium py-2.5 px-4 rounded-lg transition-colors"
              >
                {executing ? 'Executing...' : 'Execute Trade'}
              </button>
              {result && (
                <div className={`text-sm p-3 rounded-lg ${result.startsWith('Failed') ? 'bg-red-900/20 text-red-400' : 'bg-green-900/20 text-green-400'}`}>
                  {result}
                </div>
              )}
            </div>
          </div>

          <div className="lg:col-span-2 bg-gray-900 border border-gray-800 rounded-xl p-6 shadow-lg">
            <div className="text-lg font-semibold text-gray-200 mb-4">Open Positions ({positions.length})</div>
            {positions.length === 0 ? (
              <div className="text-center py-16 text-gray-500">No open positions</div>
            ) : (
              <div className="space-y-3">
                {positions.map(pos => (
                  <div key={pos.ticket} className="bg-gray-800 rounded-lg p-4">
                    <div className="flex items-center justify-between mb-2">
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-gray-200">{pos.symbol}</span>
                        <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${
                          pos.type === 'buy' ? 'bg-green-900/50 text-green-400' : 'bg-red-900/50 text-red-400'
                        }`}>
                          {pos.type.toUpperCase()}
                        </span>
                      </div>
                      <button onClick={() => closeTrade(pos.ticket)} className="text-gray-500 hover:text-red-400 transition-colors">
                        <X className="w-4 h-4" />
                      </button>
                    </div>
                    <div className="grid grid-cols-4 gap-4 text-sm">
                      <div>
                        <div className="text-gray-500">Volume</div>
                        <div className="text-gray-200">{pos.volume}</div>
                      </div>
                      <div>
                        <div className="text-gray-500">Open</div>
                        <div className="text-gray-200">{formatPrice(pos.price_open)}</div>
                      </div>
                      <div>
                        <div className="text-gray-500">Current</div>
                        <div className="text-gray-200">{formatPrice(pos.price_current)}</div>
                      </div>
                      <div>
                        <div className="text-gray-500">Profit</div>
                        <div className={`font-mono ${pos.profit >= 0 ? 'text-green-400' : 'text-red-400'}`}>
                          {formatCurrency(pos.profit)}
                        </div>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </main>
    </div>
  )
}
