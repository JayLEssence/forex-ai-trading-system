'use client'

import { cn } from '@/lib/utils'

interface BadgeProps {
  variant?: 'buy' | 'sell' | 'neutral' | 'success' | 'warning' | 'error'
  children: React.ReactNode
  className?: string
}

export function Badge({ variant = 'neutral', children, className }: BadgeProps) {
  const colors = {
    buy: 'bg-green-900/50 text-green-400',
    sell: 'bg-red-900/50 text-red-400',
    neutral: 'bg-gray-800 text-gray-400',
    success: 'bg-emerald-900/50 text-emerald-400',
    warning: 'bg-yellow-900/50 text-yellow-400',
    error: 'bg-red-900/50 text-red-400',
  }
  return (
    <span className={cn('inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium', colors[variant], className)}>
      {children}
    </span>
  )
}
