'use client'

import { useState, FormEvent } from 'react'
import { useRouter } from 'next/navigation'
import Link from 'next/link'
import { BarChart3 } from 'lucide-react'
import { useAuth } from '@/lib/auth'

export default function RegisterPage() {
  const [username, setUsername] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [done, setDone] = useState(false)
  const { register, login } = useAuth()
  const router = useRouter()

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    try {
      await register(username, email, password)
      await login(username, password)
      router.push('/')
    } catch (err: any) {
      setError(err.message || 'Registration failed')
    }
  }

  return (
    <div className="min-h-screen bg-gray-950 flex items-center justify-center">
      <div className="bg-gray-900 border border-gray-800 rounded-xl p-8 w-full max-w-md shadow-2xl">
        <div className="flex items-center justify-center gap-3 mb-8">
          <BarChart3 className="w-8 h-8 text-blue-500" />
          <h1 className="text-2xl font-bold text-white">Create Account</h1>
        </div>
        {done ? (
          <div className="text-center text-green-400 py-4">Registered! Redirecting...</div>
        ) : (
          <form onSubmit={submit} className="space-y-4">
            <div>
              <label className="block text-sm text-gray-400 mb-1">Username</label>
              <input value={username} onChange={e => setUsername(e.target.value)} required
                className="w-full bg-gray-800 border border-gray-700 rounded-lg px-4 py-2 text-gray-100" />
            </div>
            <div>
              <label className="block text-sm text-gray-400 mb-1">Email</label>
              <input type="email" value={email} onChange={e => setEmail(e.target.value)} required
                className="w-full bg-gray-800 border border-gray-700 rounded-lg px-4 py-2 text-gray-100" />
            </div>
            <div>
              <label className="block text-sm text-gray-400 mb-1">Password</label>
              <input type="password" value={password} onChange={e => setPassword(e.target.value)} required
                className="w-full bg-gray-800 border border-gray-700 rounded-lg px-4 py-2 text-gray-100" />
            </div>
            {error && <div className="text-red-400 text-sm">{error}</div>}
            <button type="submit"
              className="w-full bg-blue-600 hover:bg-blue-700 text-white font-medium py-2.5 px-4 rounded-lg transition-colors">
              Create Account
            </button>
          </form>
        )}
        <p className="text-center text-gray-500 text-sm mt-6">
          Already have an account? <Link href="/login" className="text-blue-400 hover:text-blue-300">Sign in</Link>
        </p>
      </div>
    </div>
  )
}
