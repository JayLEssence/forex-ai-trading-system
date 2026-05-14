'use client'

import { useCallback, useEffect, useState } from 'react'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Activity, AlertTriangle, BarChart3, CheckCircle, RefreshCcw, Target, TrendingUp, XCircle } from 'lucide-react'

import { Navbar } from '@/components/Layout/Navbar'
import { api } from '@/lib/api'
import type { ValidationData, ValidationStatus } from '@/types'

export default function ValidationPage() {
  const [status, setStatus] = useState<ValidationStatus | null>(null)
  const [data, setData] = useState<ValidationData | null>(null)
  const [loading, setLoading] = useState(true)

  const fetchData = useCallback(async () => {
    try {
      const [s, d] = await Promise.all([
        api.getValidationStatus(),
        api.getValidationMetrics(),
      ])
      setStatus(s)
      setData(d)
    } catch {
      // silent
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    fetchData()
    const interval = setInterval(fetchData, 30000)
    return () => clearInterval(interval)
  }, [fetchData])

  const metrics = data?.metrics?.global_metrics
  const edgeAnalysis = data?.metrics?.edge_score_analysis
  const recentSignals = data?.metrics?.recent_signals ?? []
  const insights = data?.insights ?? []

  const edgeChartData = edgeAnalysis
    ? Object.entries(edgeAnalysis).map(([bucket, v]) => ({
        bucket,
        winRate: +(v.win_rate * 100).toFixed(1),
        total: v.total,
      }))
    : []

  const signalChartData = [
    { name: 'Win', value: (metrics?.win_count as number) ?? 0, color: '#22c55e' },
    { name: 'Loss', value: (metrics?.loss_count as number) ?? 0, color: '#ef4444' },
    { name: 'Partial', value: (metrics?.partial_count as number) ?? 0, color: '#eab308' },
    { name: 'Neutral', value: (metrics?.neutral_count as number) ?? 0, color: '#6b7280' },
  ].filter(d => d.value > 0)

  const sessionData = metrics?.session_accuracy
    ? Object.entries(metrics.session_accuracy as Record<string, { total: number; correct: number; win_rate: number }>).map(([k, v]) => ({
        session: k,
        winRate: +(v.win_rate * 100).toFixed(1),
        total: v.total,
      }))
    : []

  return (
    <div className="min-h-screen bg-gray-950">
      <Navbar wsConnected={false} onRefresh={() => {}} />
      <main className="max-w-7xl mx-auto px-4 py-8">
        <div className="flex items-center justify-between mb-8">
          <div className="flex items-center gap-3">
            <Activity className="w-7 h-7 text-forex-500" />
            <h1 className="text-2xl font-bold text-gray-100">Live Validation</h1>
          </div>
          <div className="flex items-center gap-4">
            {status && (
              <div className="flex items-center gap-2 text-sm">
                <span className={`w-2 h-2 rounded-full ${status.running ? 'bg-green-500' : 'bg-red-500'}`} />
                <span className="text-gray-400">{status.running ? 'Scheduler Active' : 'Scheduler Stopped'}</span>
                <span className="text-gray-600">|</span>
                <span className="text-gray-400">{status.captured_signals} captured</span>
              </div>
            )}
            <button onClick={fetchData} className="btn-secondary flex items-center gap-2 text-sm">
              <RefreshCcw className="w-4 h-4" />
              Refresh
            </button>
          </div>
        </div>

        {loading ? (
          <div className="flex items-center justify-center py-20">
            <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-forex-500" />
          </div>
        ) : (
          <div className="space-y-6">
            {insights.length > 0 && (
              <div className="card">
                <h2 className="card-header">Insights</h2>
                <div className="space-y-2">
                  {insights.map((insight, i) => (
                    <div key={i} className={`flex items-start gap-2 text-sm p-2 rounded-lg ${
                      insight.type === 'positive' ? 'bg-green-900/20 text-green-400' :
                      insight.type === 'warning' ? 'bg-yellow-900/20 text-yellow-400' :
                      insight.type === 'negative' ? 'bg-red-900/20 text-red-400' :
                      'bg-gray-800/50 text-gray-300'
                    }`}>
                      {insight.type === 'positive' ? <CheckCircle className="w-4 h-4 mt-0.5 shrink-0" /> :
                       insight.type === 'warning' ? <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" /> :
                       insight.type === 'negative' ? <XCircle className="w-4 h-4 mt-0.5 shrink-0" /> :
                       <Activity className="w-4 h-4 mt-0.5 shrink-0" />}
                      <span>{insight.message}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {metrics && (
              <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-6 gap-4">
                <MetricCard label="Win Rate" value={`${((metrics.win_rate as number) * 100).toFixed(1)}%`} icon={TrendingUp} color="text-green-500" />
                <MetricCard label="Total Signals" value={String(metrics.total_signals as number)} icon={Activity} color="text-forex-500" />
                <MetricCard label="Avg Confidence" value={`${((metrics.avg_confidence as number) * 100).toFixed(1)}%`} icon={Target} color="text-blue-500" />
                <MetricCard label="Edge Correlation" value={(metrics.edge_correlation as number).toFixed(2)} icon={BarChart3} color="text-purple-500" />
                <MetricCard label="Profit Factor" value={(metrics.profit_factor as number)?.toFixed(2) ?? 'N/A'} icon={TrendingUp} color="text-emerald-500" />
                <MetricCard label="FPR" value={`${((metrics.false_positive_rate as number) * 100).toFixed(1)}%`} icon={XCircle} color="text-red-500" />
              </div>
            )}

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              {signalChartData.length > 0 && (
                <div className="card">
                  <h2 className="card-header">Outcome Distribution</h2>
                  <div className="h-64">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={signalChartData}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#374151" />
                        <XAxis dataKey="name" stroke="#9ca3af" />
                        <YAxis stroke="#9ca3af" />
                        <Tooltip
                          contentStyle={{ background: '#1f2937', border: '1px solid #374151', borderRadius: '8px' }}
                          labelStyle={{ color: '#e5e7eb' }}
                        />
                        <Bar dataKey="value" name="Count" radius={[4, 4, 0, 0]}>
                          {signalChartData.map((entry, i) => (
                            <Cell key={i} fill={entry.color} />
                          ))}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              )}

              {edgeChartData.length > 0 && (
                <div className="card">
                  <h2 className="card-header">Edge Score vs Win Rate</h2>
                  <div className="h-64">
                    <ResponsiveContainer width="100%" height="100%">
                      <AreaChart data={edgeChartData}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#374151" />
                        <XAxis dataKey="bucket" stroke="#9ca3af" />
                        <YAxis domain={[0, 100]} stroke="#9ca3af" />
                        <Tooltip
                          contentStyle={{ background: '#1f2937', border: '1px solid #374151', borderRadius: '8px' }}
                          labelStyle={{ color: '#e5e7eb' }}
                          formatter={(value: number) => [`${value.toFixed(1)}%`, 'Win Rate']}
                        />
                        <Area type="monotone" dataKey="winRate" stroke="#6366f1" fill="#6366f1" fillOpacity={0.2} strokeWidth={2} />
                      </AreaChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              )}
            </div>

            {sessionData.length > 1 && (
              <div className="card">
                <h2 className="card-header">Session Accuracy</h2>
                <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                  {sessionData.map(s => (
                    <div key={s.session} className="bg-gray-800/50 rounded-lg p-4">
                      <div className="text-sm text-gray-400 capitalize">{s.session.replace(/_/g, ' ')}</div>
                      <div className={`text-2xl font-bold ${s.winRate >= 50 ? 'text-green-500' : 'text-red-500'}`}>
                        {s.winRate}%
                      </div>
                      <div className="text-xs text-gray-500">{s.total} signals</div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="card">
              <h2 className="card-header">Recent Signals ({recentSignals.length})</h2>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-gray-800 text-gray-400">
                      <th className="text-left py-2 px-3">Symbol</th>
                      <th className="text-left py-2 px-3">Direction</th>
                      <th className="text-left py-2 px-3">Confidence</th>
                      <th className="text-left py-2 px-3">Edge</th>
                      <th className="text-left py-2 px-3">Outcome</th>
                      <th className="text-left py-2 px-3">Time</th>
                    </tr>
                  </thead>
                  <tbody>
                    {recentSignals.map(s => (
                      <tr key={s.id} className="border-b border-gray-800/50 hover:bg-gray-800/30">
                        <td className="py-2 px-3 font-medium">{s.symbol}</td>
                        <td className="py-2 px-3">
                          <span className={`badge-${s.direction === 'buy' ? 'buy' : s.direction === 'sell' ? 'sell' : 'neutral'}`}>
                            {s.direction}
                          </span>
                        </td>
                        <td className="py-2 px-3">{(s.confidence * 100).toFixed(0)}%</td>
                        <td className="py-2 px-3">{s.edge_strength_score}</td>
                        <td className="py-2 px-3">
                          <OutcomeBadge outcome={s.overall_outcome} />
                        </td>
                        <td className="py-2 px-3 text-gray-500 text-xs">
                          {new Date(s.generated_at).toLocaleString()}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  )
}

function MetricCard({ label, value, icon: Icon, color }: {
  label: string
  value: string
  icon: React.ComponentType<{ className?: string }>
  color: string
}) {
  return (
    <div className="card">
      <div className="flex items-center justify-between mb-2">
        <span className="stat-label">{label}</span>
        <Icon className={`w-5 h-5 ${color}`} />
      </div>
      <div className="stat-value">{value}</div>
    </div>
  )
}

function OutcomeBadge({ outcome }: { outcome?: string }) {
  if (!outcome || outcome === 'pending') {
    return <span className="badge bg-gray-800 text-gray-400">pending</span>
  }
  const config: Record<string, { className: string; label: string }> = {
    correct: { className: 'badge-buy', label: 'win' },
    incorrect: { className: 'badge-sell', label: 'loss' },
    partial_success: { className: 'bg-yellow-900/50 text-yellow-400', label: 'partial' },
    neutral: { className: 'badge-neutral', label: 'neutral' },
  }
  const c = config[outcome] ?? { className: 'badge-neutral', label: outcome }
  return <span className={c.className}>{c.label}</span>
}
