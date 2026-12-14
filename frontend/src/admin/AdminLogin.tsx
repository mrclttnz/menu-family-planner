import React, { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { AlertCircle, ShieldCheck } from 'lucide-react'
import { PasswordInput } from '../components/PasswordInput'
import { adminApi, setAdminToken } from './adminApi'
import { AdminAccount } from '../types'

interface AdminLoginProps {
  onSuccess: (admin: AdminAccount) => void
  /** Why the login is shown again (session ended, server unreachable). */
  notice?: string | null
}

/** Login page of the superadmin: a page, not a dialog, with no link to the household sign-in or sign-up. */
export const AdminLogin: React.FC<AdminLoginProps> = ({ onSuccess, notice = null }) => {
  const { t } = useTranslation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setLoading(true)
    try {
      const res = await adminApi.login({ email, password })
      setAdminToken(res.access_token)
      onSuccess(res.admin)
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t('auth.error_default'))
    } finally {
      setLoading(false)
    }
  }

  return (
    <main className="min-h-screen bg-slate-50 flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl shadow-xl max-w-md w-full p-6 sm:p-8">
        <div className="text-center mb-6">
          <div className="inline-flex w-14 h-14 rounded-xl bg-brand-600 items-center justify-center text-white mb-3">
            <ShieldCheck className="w-7 h-7" />
          </div>
          <h1 className="text-2xl font-semibold text-slate-900">{t('admin.login_title')}</h1>
          <p className="text-sm text-slate-500 mt-1">{t('admin.login_subtitle')}</p>
        </div>

        {(error ?? notice) && (
          <div role="alert" className="mb-4 p-3 bg-rose-50 border border-rose-200 rounded-xl flex items-center space-x-2 text-rose-700 text-sm">
            <AlertCircle className="w-5 h-5 flex-shrink-0" />
            <span>{error ?? notice}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="admin-email" className="block text-xs font-medium text-slate-700 mb-1">
              {t('auth.email')}
            </label>
            <input
              id="admin-email"
              type="email"
              required
              autoComplete="username"
              autoFocus
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder={t('auth.email_placeholder')}
              className="w-full px-4 py-3 rounded-xl border border-slate-300 focus:outline-none focus:ring-2 focus:ring-brand-500 text-sm"
            />
          </div>
          <div>
            <label htmlFor="admin-password" className="block text-xs font-medium text-slate-700 mb-1">
              {t('auth.password')}
            </label>
            <PasswordInput
              id="admin-password"
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full px-4 py-3 rounded-xl border border-slate-300 focus:outline-none focus:ring-2 focus:ring-brand-500 text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={loading}
            className="w-full py-3 px-4 bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white font-medium rounded-xl shadow-sm transition-colors text-sm mt-2"
          >
            {loading ? t('auth.btn_processing') : t('auth.btn_login')}
          </button>
        </form>
      </div>
    </main>
  )
}
