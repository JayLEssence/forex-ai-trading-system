'use client'

import { useState, useEffect, useCallback } from 'react'
import { api } from './api'

const TOKEN_KEY = 'forex_auth_token'

export function useAuth() {
  const [token, setToken] = useState<string | null>(null)
  const [user, setUser] = useState<{ username: string; role: string; email?: string } | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const stored = localStorage.getItem(TOKEN_KEY)
    if (stored) {
      setToken(stored)
      api.getMe(stored).then(u => {
        const mapped = { username: u.sub, role: u.role, email: u.email }
        setUser(mapped)
      }).catch(() => {
        localStorage.removeItem(TOKEN_KEY)
        setToken(null)
      }).finally(() => setLoading(false))
    } else {
      setLoading(false)
    }
  }, [])

  const login = useCallback(async (username: string, password: string) => {
    const res = await api.login(username, password)
    localStorage.setItem(TOKEN_KEY, res.access_token)
    setToken(res.access_token)
    const me = await api.getMe(res.access_token)
    const mapped = { username: me.sub, role: me.role, email: me.email }
    setUser(mapped)
    return mapped
  }, [])

  const register = useCallback(async (username: string, email: string, password: string) => {
    return api.register(username, email, password)
  }, [])

  const logout = useCallback(() => {
    localStorage.removeItem(TOKEN_KEY)
    setToken(null)
    setUser(null)
  }, [])

  return { token, user, loading, login, register, logout }
}
