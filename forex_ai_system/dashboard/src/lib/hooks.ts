'use client'

import { useState, useEffect, useCallback, useRef } from 'react'
import { api } from '@/lib/api'
import type { Signal, AccountInfo, MarketRate, SystemStatus } from '@/types'

export function useSignal(symbol: string) {
  const [signal, setSignal] = useState<Signal | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const fetch = useCallback(async () => {
    try {
      setLoading(true)
      const data = await api.getSignal(symbol)
      setSignal(data)
      setError(null)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setLoading(false)
    }
  }, [symbol])

  useEffect(() => { fetch() }, [fetch])
  return { signal, loading, error, refetch: fetch }
}

export function useAccount() {
  const [account, setAccount] = useState<AccountInfo | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    api.getAccount()
      .then(setAccount)
      .catch(() => {})
      .finally(() => setLoading(false))
  }, [])

  return { account, loading }
}

export function useRates(symbol: string, bars = 100) {
  const [rates, setRates] = useState<MarketRate[]>([])
  const [loading, setLoading] = useState(true)

  const fetch = useCallback(async () => {
    try {
      const data = await api.getRates(symbol, '1h', bars)
      setRates(data)
    } catch {} finally {
      setLoading(false)
    }
  }, [symbol, bars])

  useEffect(() => { fetch() }, [fetch])
  return { rates, loading, refetch: fetch }
}

export function useSystemStatus() {
  const [status, setStatus] = useState<SystemStatus | null>(null)
  const [loading, setLoading] = useState(true)

  const fetch = useCallback(async () => {
    try {
      const data = await api.getSystemStatus()
      setStatus(data)
    } catch {} finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { fetch() }, [fetch])
  return { status, loading, refetch: fetch }
}

export function usePolling(callback: () => Promise<void>, intervalMs: number) {
  const savedCallback = useRef(callback)
  savedCallback.current = callback

  useEffect(() => {
    savedCallback.current()
    const id = setInterval(() => savedCallback.current(), intervalMs)
    return () => clearInterval(id)
  }, [intervalMs])
}
