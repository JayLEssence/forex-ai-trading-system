'use client'

import { useState, useCallback } from 'react'
import { Save, RefreshCw } from 'lucide-react'
import { Navbar } from '@/components/Layout/Navbar'

export default function SettingsPage() {
  const [settings, setSettings] = useState({
    apiUrl: process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000',
    wsUrl: process.env.NEXT_PUBLIC_WS_URL || 'ws://localhost:8000',
    refreshInterval: 30,
    defaultPair: 'EURUSD',
    defaultTimeframe: '1h',
    theme: 'dark',
  })

  const [saved, setSaved] = useState(false)

  const save = useCallback(() => {
    setSaved(true)
    setTimeout(() => setSaved(false), 2000)
  }, [])

  const update = (key: string, value: string | number) => {
    setSettings(s => ({ ...s, [key]: value }))
  }

  return (
    <div className="min-h-screen bg-gray-950">
      <Navbar wsConnected={false} onRefresh={() => {}} />
      <main className="max-w-3xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <div className="bg-gray-900 border border-gray-800 rounded-xl p-6 shadow-lg">
          <div className="flex items-center justify-between mb-6">
            <div className="text-lg font-semibold text-gray-200">Dashboard Settings</div>
            <button
              onClick={save}
              className="bg-blue-600 hover:bg-blue-700 text-white font-medium py-2 px-4 rounded-lg transition-colors flex items-center gap-2 text-sm"
            >
              <Save className="w-4 h-4" />
              {saved ? 'Saved!' : 'Save'}
            </button>
          </div>

          <div className="space-y-6">
            <Section title="API Configuration">
              <Field label="API URL" value={settings.apiUrl} onChange={v => update('apiUrl', v)} />
              <Field label="WebSocket URL" value={settings.wsUrl} onChange={v => update('wsUrl', v)} />
              <Field label="Refresh Interval (s)" value={settings.refreshInterval} onChange={v => update('refreshInterval', parseInt(v) || 30)} type="number" />
            </Section>

            <Section title="Trading Defaults">
              <div>
                <label className="block text-sm text-gray-400 mb-1">Default Pair</label>
                <select
                  value={settings.defaultPair}
                  onChange={e => update('defaultPair', e.target.value)}
                  className="w-full bg-gray-800 border border-gray-700 rounded-lg px-4 py-2 text-gray-100"
                >
                  {['EURUSD', 'GBPUSD', 'USDJPY', 'USDCHF', 'USDCAD', 'AUDUSD', 'NZDUSD', 'XAUUSD'].map(s => (
                    <option key={s} value={s}>{s}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-sm text-gray-400 mb-1">Default Timeframe</label>
                <div className="grid grid-cols-3 gap-2">
                  {['1h', '4h', '1d'].map(tf => (
                    <button
                      key={tf}
                      onClick={() => update('defaultTimeframe', tf)}
                      className={`py-2 rounded-lg text-sm font-medium transition-colors ${
                        settings.defaultTimeframe === tf
                          ? 'bg-blue-600 text-white'
                          : 'bg-gray-800 text-gray-400 hover:bg-gray-700'
                      }`}
                    >
                      {tf}
                    </button>
                  ))}
                </div>
              </div>
            </Section>

            <Section title="Display">
              <div>
                <label className="block text-sm text-gray-400 mb-1">Theme</label>
                <div className="grid grid-cols-2 gap-2">
                  {['dark', 'system'].map(t => (
                    <button
                      key={t}
                      onClick={() => update('theme', t)}
                      className={`py-2 rounded-lg text-sm font-medium capitalize transition-colors ${
                        settings.theme === t
                          ? 'bg-blue-600 text-white'
                          : 'bg-gray-800 text-gray-400 hover:bg-gray-700'
                      }`}
                    >
                      {t}
                    </button>
                  ))}
                </div>
              </div>
            </Section>
          </div>
        </div>
      </main>
    </div>
  )
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div>
      <h3 className="text-sm font-medium text-gray-400 mb-3 uppercase tracking-wider">{title}</h3>
      <div className="space-y-3">{children}</div>
    </div>
  )
}

function Field({ label, value, onChange, type = 'text' }: {
  label: string; value: string | number; onChange: (v: string) => void; type?: string
}) {
  return (
    <div>
      <label className="block text-sm text-gray-400 mb-1">{label}</label>
      <input
        type={type}
        value={value}
        onChange={e => onChange(e.target.value)}
        className="w-full bg-gray-800 border border-gray-700 rounded-lg px-4 py-2 text-gray-100"
      />
    </div>
  )
}
