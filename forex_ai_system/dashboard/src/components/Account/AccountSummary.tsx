'use client'

import { DollarSign, Activity, TrendingUp, TrendingDown, Wallet } from 'lucide-react'
import type { AccountInfo } from '@/types'
import { formatCurrency } from '@/lib/utils'

interface AccountSummaryProps {
  account: AccountInfo | null
}

export function AccountSummary({ account }: AccountSummaryProps) {
  const profit = account?.profit ?? 0
  const isProfitable = profit >= 0

  const cards = [
    {
      label: 'Balance',
      value: formatCurrency(account?.balance ?? 0, account?.currency),
      icon: DollarSign,
      color: 'text-blue-500',
    },
    {
      label: 'Equity',
      value: formatCurrency(account?.equity ?? 0, account?.currency),
      icon: Activity,
      color: 'text-blue-500',
    },
    {
      label: 'Profit/Loss',
      value: formatCurrency(profit, account?.currency),
      icon: isProfitable ? TrendingUp : TrendingDown,
      color: isProfitable ? 'text-green-500' : 'text-red-500',
      valueClass: isProfitable ? 'text-green-400' : 'text-red-400',
    },
    {
      label: 'Free Margin',
      value: formatCurrency(account?.free_margin ?? 0, account?.currency),
      icon: Wallet,
      color: 'text-blue-500',
    },
  ]

  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
      {cards.map(card => (
        <div key={card.label} className="bg-gray-900 border border-gray-800 rounded-xl p-5 shadow-lg">
          <div className="flex items-center justify-between mb-2">
            <span className="text-sm text-gray-400">{card.label}</span>
            <card.icon className={`w-5 h-5 ${card.color}`} />
          </div>
          <div className={`text-2xl font-bold ${card.valueClass ?? 'text-gray-100'}`}>
            {card.value}
          </div>
        </div>
      ))}
    </div>
  )
}
