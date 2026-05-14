'use client'

import { clsx } from 'clsx'
import { twMerge } from 'tailwind-merge'

export function cn(...inputs: (string | undefined | null | false)[]) {
  return twMerge(clsx(inputs))
}

export function formatPrice(price: number, decimals = 5) {
  return price.toFixed(decimals)
}

export function formatCurrency(value: number, currency = 'USD') {
  return new Intl.NumberFormat('en-US', { style: 'currency', currency }).format(value)
}

export function formatPercent(value: number) {
  return `${(value * 100).toFixed(1)}%`
}

export function formatTime(ts: string) {
  return new Date(ts).toLocaleString()
}
