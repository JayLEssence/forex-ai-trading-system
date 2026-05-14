'use client'

import { useState, useEffect, useRef } from 'react'
import { Navbar } from '@/components/Layout/Navbar'
import { useAuth } from '@/lib/auth'
import { Shield, Users, Activity, Settings, BarChart3, Database, Terminal, Radio, ToggleLeft, User } from 'lucide-react'

const API_BASE = process.env.NEXT_PUBLIC_API_URL || '/api/v1'

async function adminFetch(path: string, init?: RequestInit) {
  const token = localStorage.getItem('forex_auth_token')
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json', ...init?.headers },
    ...init,
  })
  if (!res.ok) throw new Error((await res.json()).detail || 'Failed')
  return res.json()
}

const CONFIG_FIELDS: { key: string; label: string; desc: string }[] = [
  { key: 'demo_mode', label: 'Demo Mode', desc: 'Run in demo/paper mode' },
  { key: 'allow_trading', label: 'Allow Trading', desc: 'Enable live order execution' },
  { key: 'enable_news_sentiment', label: 'News Sentiment', desc: 'Analyze news for trading signals' },
  { key: 'enable_ml_predictions', label: 'ML Predictions', desc: 'Enable ML model predictions' },
  { key: 'enable_backtesting', label: 'Backtesting', desc: 'Enable backtesting engine' },
  { key: 'enable_auto_trading', label: 'Auto Trading', desc: 'Enable automated trading strategies' },
  { key: 'enable_dashboard', label: 'Dashboard', desc: 'Enable web dashboard' },
]

export default function AdminPage() {
  const { user } = useAuth()
  const [tab, setTab] = useState<'users' | 'events' | 'config' | 'performance' | 'profile'>('users')
  const [users, setUsers] = useState<any[]>([])
  const [events, setEvents] = useState<string[]>([])
  const [config, setConfig] = useState<any>(null)
  const [perf, setPerf] = useState<any>(null)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const [savedMsg, setSavedMsg] = useState('')
  const [liveEvents, setLiveEvents] = useState<string[]>([])
  const [streamActive, setStreamActive] = useState(false)
  const [profileUsername, setProfileUsername] = useState('')
  const [profileEmail, setProfileEmail] = useState('')
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const eventRef = useRef<HTMLDivElement>(null)
  const streamRef = useRef<EventSource | null>(null)

  useEffect(() => {
    if (!user || user.role !== 'admin') return
    setError('')
    if (tab === 'users') adminFetch('/admin/users').then(setUsers).catch(e => setError(e.message))
    if (tab === 'events') {
      adminFetch('/admin/events').then(r => setEvents(r.events)).catch(e => setError(e.message))
    }
    if (tab === 'config') adminFetch('/admin/config').then(setConfig).catch(e => setError(e.message))
    if (tab === 'performance') adminFetch('/admin/performance').then(setPerf).catch(e => setError(e.message))
    if (tab === 'profile') {
      setProfileUsername(user.username || '')
      setProfileEmail(user.email || '')
    }
  }, [user, tab])

  useEffect(() => {
    if (tab === 'events' && streamActive) {
      const es = new EventSource(`${API_BASE}/admin/events/stream`)
      streamRef.current = es
      es.onmessage = (e) => {
        try {
          const d = JSON.parse(e.data)
          setLiveEvents(prev => [...prev.slice(-99), d.line])
        } catch {}
      }
      es.onerror = () => {}
      return () => { es.close(); streamRef.current = null }
    } else {
      if (streamRef.current) { streamRef.current.close(); streamRef.current = null }
      setLiveEvents([])
    }
  }, [tab, streamActive])

  useEffect(() => {
    if (eventRef.current) eventRef.current.scrollTop = eventRef.current.scrollHeight
  }, [liveEvents, events])

  const toggleConfig = async (key: string) => {
    setSaving(true); setSavedMsg('')
    try {
      const val = !config[key]
      await adminFetch('/admin/config', {
        method: 'PUT', body: JSON.stringify({ [key]: val }),
      })
      setConfig((prev: any) => ({ ...prev, [key]: val }))
      setSavedMsg(`${key} → ${val}`)
      setTimeout(() => setSavedMsg(''), 2000)
    } catch (e: any) { setError(e.message) }
    finally { setSaving(false) }
  }

  const deleteUser = async (id: number) => {
    if (!confirm('Delete user?')) return
    try { await adminFetch(`/admin/users/${id}`); setUsers(users.filter(u => u.id !== id)) }
    catch (e: any) { setError(e.message) }
  }

  if (!user) return (
    <div className="min-h-screen bg-gray-950 flex items-center justify-center">
      <div className="text-gray-500"><a href="/login" className="text-blue-400">Login</a> as admin</div>
    </div>
  )
  if (user.role !== 'admin') return (
    <div className="min-h-screen bg-gray-950 flex items-center justify-center">
      <div className="text-gray-500">Admin access required</div>
    </div>
  )

  const tabs = [
    { key: 'users', label: 'Users', icon: Users },
    { key: 'events', label: 'Events', icon: Radio },
    { key: 'config', label: 'Config', icon: ToggleLeft },
    { key: 'performance', label: 'Performance', icon: BarChart3 },
    { key: 'profile', label: 'Account', icon: User },
  ]

  return (
    <div className="min-h-screen bg-gray-950">
      <Navbar wsConnected={false} onRefresh={() => {}} />
      <main className="max-w-7xl mx-auto px-4 py-8">
        <div className="flex items-center gap-3 mb-6">
          <Shield className="w-6 h-6 text-blue-500" />
          <h1 className="text-2xl font-bold text-white">Admin Panel</h1>
        </div>
        {error && <div className="bg-red-900/20 text-red-400 p-3 rounded-lg mb-4 text-sm">{error}</div>}
        {savedMsg && <div className="bg-green-900/20 text-green-400 p-3 rounded-lg mb-4 text-sm">{savedMsg}</div>}

        <div className="flex gap-2 mb-6 flex-wrap">
          {tabs.map(t => (
            <button key={t.key} onClick={() => setTab(t.key as any)}
              className={`flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-colors ${
                tab === t.key ? 'bg-blue-600 text-white' : 'bg-gray-800 text-gray-400 hover:bg-gray-700'
              }`}>
              <t.icon className="w-4 h-4" /> {t.label}
            </button>
          ))}
        </div>

        {tab === 'users' && (
          <div className="bg-gray-900 border border-gray-800 rounded-xl overflow-hidden">
            <table className="w-full text-sm">
              <thead><tr className="border-b border-gray-800 text-gray-400">
                <th className="text-left p-4">ID</th>
                <th className="text-left p-4">Username</th>
                <th className="text-left p-4">Email</th>
                <th className="text-left p-4">Role</th>
                <th className="text-left p-4">Active</th>
                <th className="text-left p-4">Actions</th>
              </tr></thead>
              <tbody>
                {users.map(u => (
                  <tr key={u.id} className="border-b border-gray-800 text-gray-200">
                    <td className="p-4">{u.id}</td>
                    <td className="p-4">{u.username}</td>
                    <td className="p-4">{u.email}</td>
                    <td className="p-4"><span className="text-blue-400">{u.role}</span></td>
                    <td className="p-4">{u.is_active ? '✅' : '❌'}</td>
                    <td className="p-4">
                      {u.username !== 'admin' && (
                        <button onClick={() => deleteUser(u.id)} className="text-red-400 hover:text-red-300 text-xs">Delete</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {tab === 'events' && (
          <div>
            <div className="flex items-center gap-3 mb-3">
              <button onClick={() => setStreamActive(!streamActive)}
                className={`flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-colors ${
                  streamActive ? 'bg-green-600 text-white' : 'bg-gray-800 text-gray-400 hover:bg-gray-700'
                }`}>
                <Radio className={`w-4 h-4 ${streamActive ? 'animate-pulse' : ''}`} />
                {streamActive ? 'Live' : 'Paused'}
              </button>
              <span className="text-sm text-gray-500">Click to {streamActive ? 'pause' : 'start'} live stream</span>
            </div>
            <div ref={eventRef} className="bg-gray-900 border border-gray-800 rounded-xl p-4 h-[600px] overflow-y-auto">
              <div className="font-mono text-xs space-y-1">
                {(streamActive ? liveEvents : events).map((e, i) => (
                  <div key={i} className="text-gray-400 hover:text-gray-200">{e}</div>
                ))}
              </div>
            </div>
          </div>
        )}

        {tab === 'config' && config && (
          <div>
            <div className="bg-gray-900 border border-gray-800 rounded-xl p-6">
              <div className="text-sm text-gray-400 mb-4">Toggle features on/off. Changes are saved to .env and applied immediately.</div>
              <div className="space-y-3">
                {CONFIG_FIELDS.map(field => (
                  <div key={field.key} className="flex items-center justify-between bg-gray-800 rounded-lg p-4">
                    <div>
                      <div className="text-sm font-medium text-gray-200">{field.label}</div>
                      <div className="text-xs text-gray-500">{field.desc}</div>
                    </div>
                    <button
                      onClick={() => toggleConfig(field.key)}
                      disabled={saving}
                      className={`relative w-12 h-6 rounded-full transition-colors ${
                        config[field.key] ? 'bg-blue-600' : 'bg-gray-600'
                      }`}
                    >
                      <span className={`absolute top-0.5 w-5 h-5 bg-white rounded-full transition-transform ${
                        config[field.key] ? 'translate-x-6' : 'translate-x-0.5'
                      }`} />
                    </button>
                  </div>
                ))}
              </div>
            </div>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mt-4">
              <div className="bg-gray-900 border border-gray-800 rounded-xl p-4">
                <div className="text-xs text-gray-500 uppercase">Data Provider</div>
                <div className="text-lg font-semibold text-gray-200">{config.data_provider}</div>
              </div>
              <div className="bg-gray-900 border border-gray-800 rounded-xl p-4">
                <div className="text-xs text-gray-500 uppercase">Environment</div>
                <div className="text-lg font-semibold text-gray-200">{config.environment}</div>
              </div>
            </div>
          </div>
        )}

        {tab === 'performance' && perf && (
          <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
            <div className="bg-gray-900 border border-gray-800 rounded-xl p-5">
              <div className="text-sm text-gray-400">MT5 Connected</div>
              <div className={`text-2xl font-bold ${perf.mt5_connected ? 'text-green-400' : 'text-red-400'}`}>
                {perf.mt5_connected ? 'Yes' : 'No'}
              </div>
            </div>
            <div className="bg-gray-900 border border-gray-800 rounded-xl p-5">
              <div className="text-sm text-gray-400">Account Balance</div>
              <div className="text-2xl font-bold text-gray-200">${perf.account_balance?.toFixed(2)}</div>
            </div>
            <div className="bg-gray-900 border border-gray-800 rounded-xl p-5">
              <div className="text-sm text-gray-400">Open Positions</div>
              <div className="text-2xl font-bold text-gray-200">{perf.open_positions}</div>
            </div>
            <div className="bg-gray-900 border border-gray-800 rounded-xl p-5">
              <div className="text-sm text-gray-400">Uptime</div>
              <div className="text-2xl font-bold text-gray-200">{perf.uptime_seconds}s</div>
            </div>
          </div>
        )}

        {tab === 'profile' && (
          <div className="max-w-lg">
            <div className="bg-gray-900 border border-gray-800 rounded-xl p-6">
              <h2 className="text-lg font-semibold text-gray-200 mb-4">Account Settings</h2>
              <div className="space-y-4">
                <div>
                  <label className="block text-sm text-gray-400 mb-1">Username</label>
                  <input type="text" value={profileUsername} onChange={e => setProfileUsername(e.target.value)}
                    className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-gray-200 text-sm focus:outline-none focus:border-blue-500" />
                </div>
                <div>
                  <label className="block text-sm text-gray-400 mb-1">Email</label>
                  <input type="email" value={profileEmail} onChange={e => setProfileEmail(e.target.value)}
                    className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-gray-200 text-sm focus:outline-none focus:border-blue-500" />
                </div>
                <hr className="border-gray-800" />
                <div>
                  <label className="block text-sm text-gray-400 mb-1">Current Password</label>
                  <input type="password" value={currentPassword} onChange={e => setCurrentPassword(e.target.value)}
                    className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-gray-200 text-sm focus:outline-none focus:border-blue-500" />
                </div>
                <div>
                  <label className="block text-sm text-gray-400 mb-1">New Password</label>
                  <input type="password" value={newPassword} onChange={e => setNewPassword(e.target.value)}
                    className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-gray-200 text-sm focus:outline-none focus:border-blue-500" />
                </div>
                <button onClick={async () => {
                  setSaving(true); setSavedMsg(''); setError('')
                  try {
                    const body: any = {}
                    if (profileUsername) body.username = profileUsername
                    if (profileEmail) body.email = profileEmail
                    if (currentPassword) body.current_password = currentPassword
                    if (newPassword) body.password = newPassword
                    const res = await adminFetch('/admin/profile', { method: 'PUT', body: JSON.stringify(body) })
                    setSavedMsg('Profile updated')
                    if (res.username) setProfileUsername(res.username)
                    if (res.email) setProfileEmail(res.email)
                    setCurrentPassword(''); setNewPassword('')
                    setTimeout(() => setSavedMsg(''), 3000)
                  } catch (e: any) { setError(e.message) }
                  finally { setSaving(false) }
                }} disabled={saving}
                  className="bg-blue-600 text-white px-4 py-2 rounded-lg text-sm font-medium hover:bg-blue-700 disabled:opacity-50">
                  {saving ? 'Saving...' : 'Save Changes'}
                </button>
              </div>
            </div>
          </div>
        )}

        <div className="mt-8 bg-gray-900 border border-gray-800 rounded-xl p-6">
          <div className="flex items-center gap-2 mb-4">
            <Database className="w-5 h-5 text-green-400" />
            <h2 className="text-lg font-semibold text-gray-200">Database Access</h2>
          </div>
          <div className="bg-gray-950 rounded-lg p-4 font-mono text-sm text-gray-300 space-y-2">
            <div><span className="text-green-400">$</span> podman exec -it forex-postgres psql -U forex_user -d forex_ai_db</div>
            <div className="text-gray-500"># Then run SQL queries:</div>
            <div><span className="text-blue-400">forex_ai_db=#</span> <span className="text-gray-300">\dt</span></div>
            <div><span className="text-blue-400">forex_ai_db=#</span> <span className="text-gray-300">SELECT * FROM users;</span></div>
            <div><span className="text-blue-400">forex_ai_db=#</span> <span className="text-gray-300">SELECT * FROM trades LIMIT 10;</span></div>
            <div><span className="text-blue-400">forex_ai_db=#</span> <span className="text-gray-300">SELECT COUNT(*) FROM signals;</span></div>
          </div>
          <div className="mt-3 text-gray-500 text-sm space-y-2">
            <div><Terminal className="w-4 h-4 inline mr-1" />
              Connection: <code className="text-gray-300">postgresql://forex_user:forex_pass@localhost:5432/forex_ai_db</code>
            </div>
            <div>
              <a href="http://192.168.100.172:8080" target="_blank" className="text-blue-400 hover:text-blue-300 flex items-center gap-1.5">
                <Database className="w-4 h-4" /> Adminer Web GUI &rarr;
              </a>
              <span className="text-gray-600 text-xs ml-6">Server: <code className="text-gray-400">192.168.100.172</code> | User: <code className="text-gray-400">forex_user</code> | Pass: <code className="text-gray-400">forex_pass</code> | DB: <code className="text-gray-400">forex_ai_db</code></span>
            </div>
          </div>
        </div>
      </main>
    </div>
  )
}
