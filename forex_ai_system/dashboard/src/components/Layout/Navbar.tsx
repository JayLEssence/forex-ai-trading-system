'use client'

import { useState, useRef, useEffect } from 'react'
import { usePathname } from 'next/navigation'
import Link from 'next/link'
import { BarChart3, Bell, RefreshCw, LayoutDashboard, TrendingUp, BarChart, Settings, Shield, LogIn, LogOut, User } from 'lucide-react'
import { Badge } from '@/components/Common/Badge'
import { useAuth } from '@/lib/auth'

interface NavbarProps {
  wsConnected: boolean
  onRefresh: () => void
}

const NAV_ITEMS = [
  { href: '/', label: 'Dashboard', icon: LayoutDashboard },
  { href: '/trading', label: 'Trading', icon: TrendingUp },
  { href: '/analytics', label: 'Analytics', icon: BarChart },
  { href: '/settings', label: 'Settings', icon: Settings },
]

export function Navbar({ wsConnected, onRefresh }: NavbarProps) {
  const pathname = usePathname()
  const [showNotifications, setShowNotifications] = useState(false)
  const bellRef = useRef<HTMLDivElement>(null)
  const { user, logout } = useAuth()

  useEffect(() => {
    function handleClick(e: MouseEvent) {
      if (bellRef.current && !bellRef.current.contains(e.target as Node)) {
        setShowNotifications(false)
      }
    }
    if (showNotifications) document.addEventListener('mousedown', handleClick)
    return () => document.removeEventListener('mousedown', handleClick)
  }, [showNotifications])

  return (
    <nav className="border-b border-gray-800 bg-gray-900/50 backdrop-blur-sm sticky top-0 z-50">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="flex items-center justify-between h-16">
          <div className="flex items-center gap-6">
            <div className="flex items-center gap-3">
              <BarChart3 className="w-8 h-8 text-blue-500" />
              <h1 className="text-xl font-bold text-white">Forex AI</h1>
              <Badge variant={wsConnected ? 'success' : 'error'}>
                <span className={`w-1.5 h-1.5 rounded-full mr-1 ${wsConnected ? 'bg-green-400 animate-pulse' : 'bg-red-400'}`} />
                {wsConnected ? 'Live' : 'Offline'}
              </Badge>
            </div>
            <div className="hidden md:flex items-center gap-1">
              {NAV_ITEMS.map(item => {
                const active = pathname === item.href
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    className={`flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                      active
                        ? 'bg-blue-600/20 text-blue-400'
                        : 'text-gray-400 hover:text-gray-200 hover:bg-gray-800'
                    }`}
                  >
                    <item.icon className="w-4 h-4" />
                    {item.label}
                  </Link>
                )
              })}
            </div>
          </div>
          <div className="flex items-center gap-3 relative">
            <button
              className="bg-gray-800 hover:bg-gray-700 text-gray-200 font-medium py-2 px-4 rounded-lg transition-colors text-sm flex items-center gap-2"
              onClick={onRefresh}
            >
              <RefreshCw className="w-4 h-4" />
              Refresh
            </button>
            <div ref={bellRef}>
              <button
                onClick={() => setShowNotifications(!showNotifications)}
                className="bg-gray-800 hover:bg-gray-700 text-gray-200 p-2 rounded-lg transition-colors"
              >
                <Bell className="w-4 h-4" />
              </button>
              {showNotifications && (
                <div className="absolute right-0 top-12 w-80 bg-gray-900 border border-gray-800 rounded-xl shadow-2xl p-4">
                  <div className="text-sm font-semibold text-gray-200 mb-3">Notifications</div>
                  <div className="text-center py-8 text-gray-500 text-sm">No new notifications</div>
                </div>
              )}
            </div>
            {user ? (
              <div className="flex items-center gap-2">
                <span className="text-sm text-gray-400 hidden sm:inline">{user.username}</span>
                {user.role === 'admin' && (
                  <Link href="/admin" className="bg-gray-800 hover:bg-gray-700 text-gray-200 p-2 rounded-lg transition-colors" title="Admin">
                    <Shield className="w-4 h-4" />
                  </Link>
                )}
                <button onClick={logout} className="bg-gray-800 hover:bg-gray-700 text-gray-200 p-2 rounded-lg transition-colors" title="Logout">
                  <LogOut className="w-4 h-4" />
                </button>
              </div>
            ) : (
              <Link href="/login" className="bg-blue-600 hover:bg-blue-700 text-white p-2 rounded-lg transition-colors" title="Login">
                <LogIn className="w-4 h-4" />
              </Link>
            )}
          </div>
        </div>
      </div>
    </nav>
  )
}
