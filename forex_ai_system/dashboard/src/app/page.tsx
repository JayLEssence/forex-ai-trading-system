'use client'

import { useState, useCallback } from 'react'
import { Shield, AlertTriangle, Activity } from 'lucide-react'
import { Navbar } from '@/components/Layout/Navbar'
import { AccountSummary } from '@/components/Account/AccountSummary'
import { PriceChart } from '@/components/Charts/PriceChart'
import { SignalCard } from '@/components/Signals/SignalCard'
import { useSignal, useAccount, useRates, useSystemStatus, usePolling } from '@/lib/hooks'
import { api } from '@/lib/api'
import { formatCurrency } from '@/lib/utils'

const SYMBOLS = ['EURUSD', 'GBPUSD', 'USDJPY', 'USDCHF', 'USDCAD', 'AUDUSD', 'NZDUSD', 'XAUUSD', 'BTCUSD']

export default function Dashboard() {
  const [selectedPair, setSelectedPair] = useState('EURUSD')
  const [wsConnected, setWsConnected] = useState(false)
  const [allSignals, setAllSignals] = useState<Record<string, any>>({})

  const { signal, loading: signalLoading } = useSignal(selectedPair)
  const { account } = useAccount()
  const { rates, loading: ratesLoading, refetch: refetchRates } = useRates(selectedPair)
  const { status, refetch: refetchStatus } = useSystemStatus()

  const refresh = useCallback(async () => {
    await Promise.all([refetchRates(), refetchStatus()])
    for (const sym of SYMBOLS.slice(0, 4)) {
      try {
        const s = await api.getSignal(sym)
        setAllSignals(prev => ({ ...prev, [sym]: s }))
      } catch {}
    }
  }, [refetchRates, refetchStatus])

  usePolling(refresh, 30000)

  return (
    <div className="min-h-screen bg-gray-950">
      <Navbar wsConnected={wsConnected} onRefresh={refresh} />

      <main className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <AccountSummary account={account} />

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 mt-8">
          <div className="lg:col-span-2 bg-gray-900 border border-gray-800 rounded-xl p-6 shadow-lg">
            <div className="text-lg font-semibold text-gray-200 mb-4">
              Market Chart - {selectedPair}
            </div>
            <div className="flex gap-2 mb-4 flex-wrap">
              {SYMBOLS.slice(0, 6).map(pair => (
                <button
                  key={pair}
                  onClick={() => setSelectedPair(pair)}
                  className={`px-3 py-1.5 rounded-lg text-sm font-medium transition-colors ${
                    selectedPair === pair
                      ? 'bg-blue-600 text-white'
                      : 'bg-gray-800 text-gray-400 hover:text-gray-200'
                  }`}
                >
                  {pair}
                </button>
              ))}
            </div>
            <PriceChart data={rates} symbol={selectedPair} loading={ratesLoading} />
          </div>

          <SignalCard
            signal={signal}
            symbol={selectedPair}
            loading={signalLoading}
          />
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 mt-8">
          <div className="bg-gray-900 border border-gray-800 rounded-xl p-6 shadow-lg">
            <div className="text-lg font-semibold text-gray-200 mb-4">System Health</div>
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-4">
                <div className="bg-gray-800 rounded-lg p-4">
                  <div className="flex items-center gap-2 mb-2">
                    <Shield className="w-4 h-4 text-green-400" />
                    <span className="text-sm text-gray-400">Trading Mode</span>
                  </div>
                  <span className={`text-lg font-semibold ${status?.demo_mode ? 'text-green-400' : 'text-yellow-400'}`}>
                    {status?.demo_mode ? 'Demo' : 'Live'}
                  </span>
                </div>
                <div className="bg-gray-800 rounded-lg p-4">
                  <div className="flex items-center gap-2 mb-2">
                    <AlertTriangle className="w-4 h-4 text-yellow-400" />
                    <span className="text-sm text-gray-400">MT5 Status</span>
                  </div>
                  <span className={`text-lg font-semibold ${status?.mt5_connected ? 'text-green-400' : 'text-red-400'}`}>
                    {status?.mt5_connected ? 'Connected' : 'Disconnected'}
                  </span>
                </div>
              </div>
              <div className="bg-gray-800 rounded-lg p-4">
                <div className="flex items-center gap-2 mb-3">
                  <Activity className="w-4 h-4 text-blue-400" />
                  <span className="text-sm text-gray-400">Features</span>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  {status?.features && Object.entries(status.features).map(([key, val]) => (
                    <div key={key} className="flex items-center gap-2 text-sm">
                      <span className={`w-2 h-2 rounded-full ${val ? 'bg-green-400' : 'bg-gray-600'}`} />
                      <span className="text-gray-400 capitalize">{key.replace(/_/g, ' ')}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>

          <div className="bg-gray-900 border border-gray-800 rounded-xl p-6 shadow-lg">
            <div className="text-lg font-semibold text-gray-200 mb-4">Quick Signals</div>
            <div className="grid grid-cols-2 gap-3">
              {SYMBOLS.slice(0, 4).map(pair => (
                <button
                  key={pair}
                  className="bg-gray-800 hover:bg-gray-700 rounded-lg p-4 text-left transition-colors"
                  onClick={() => setSelectedPair(pair)}
                >
                  <div className="text-sm font-semibold text-gray-200">{pair}</div>
                  <div className={`text-lg font-bold mt-1 ${
                    (allSignals[pair] || signal && pair === selectedPair)?.direction === 'buy' ? 'text-green-400' :
                    (allSignals[pair] || signal && pair === selectedPair)?.direction === 'sell' ? 'text-red-400' : 'text-gray-400'
                  }`}>
                    {((allSignals[pair] || signal && pair === selectedPair)?.direction ?? '---').toUpperCase()}
                  </div>
                  <div className="text-xs text-gray-500 mt-1">
                    {((allSignals[pair] || signal && pair === selectedPair))
                      ? `${(((allSignals[pair] || signal && pair === selectedPair)).confidence * 100).toFixed(0)}%`
                      : '...'}
                  </div>
                </button>
              ))}
            </div>
          </div>
        </div>
      </main>
    </div>
  )
}
