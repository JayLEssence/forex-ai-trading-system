'use client'

import { AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts'
import type { MarketRate } from '@/types'
import { formatPrice } from '@/lib/utils'

interface PriceChartProps {
  data: MarketRate[]
  symbol: string
  loading?: boolean
}

export function PriceChart({ data, symbol, loading }: PriceChartProps) {
  if (loading) {
    return (
      <div className="h-[400px] flex items-center justify-center text-gray-500">
        Loading chart data...
      </div>
    )
  }

  if (!data.length) {
    return (
      <div className="h-[400px] flex items-center justify-center text-gray-500">
        No data available for {symbol}
      </div>
    )
  }

  const isUp = data.length > 1 && data[data.length - 1].close >= data[0].close
  const color = isUp ? '#22c55e' : '#ef4444'

  return (
    <div className="h-[400px]">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data}>
          <defs>
            <linearGradient id="priceGradient" x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor={color} stopOpacity={0.25} />
              <stop offset="95%" stopColor={color} stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" />
          <XAxis
            dataKey="timestamp"
            tick={{ fill: '#9ca3af', fontSize: 11 }}
            tickFormatter={(v: string) => {
              const d = new Date(v)
              return `${d.getMonth() + 1}/${d.getDate()}`
            }}
            minTickGap={40}
          />
          <YAxis
            domain={['auto', 'auto']}
            tick={{ fill: '#9ca3af', fontSize: 11 }}
            tickFormatter={formatPrice}
            width={80}
          />
          <Tooltip
            contentStyle={{
              backgroundColor: '#1f2937',
              border: '1px solid #374151',
              borderRadius: '8px',
              color: '#e5e7eb',
              fontSize: '13px',
            }}
            labelFormatter={(v: string) => new Date(v).toLocaleString()}
            formatter={(value: number) => [formatPrice(value), 'Price']}
          />
          <Area
            type="monotone"
            dataKey="close"
            stroke={color}
            strokeWidth={2}
            fill="url(#priceGradient)"
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  )
}
