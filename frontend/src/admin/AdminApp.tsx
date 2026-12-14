import React, { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Loader2 } from 'lucide-react'
import i18n from '../i18n'
import { AdminAccount } from '../types'
import { adminApi, clearAdminToken, getAdminToken, setAdminUnauthorizedHandler } from './adminApi'
import { AdminDashboard } from './AdminDashboard'
import { AdminLogin } from './AdminLogin'

/** Root of `/admin` (S80, GH#186): independent from the household app, with its own token and no shared state. */
const AdminApp: React.FC = () => {
  const { t } = useTranslation()
  const [admin, setAdmin] = useState<AdminAccount | null>(null)
  const [checking, setChecking] = useState(() => getAdminToken() !== null)
  // Why the login is showing instead of the dashboard (session ended, server unreachable), if it is not a fresh visit.
  const [notice, setNotice] = useState<string | null>(null)

  useEffect(() => {
    document.title = t('admin.document_title')
  }, [t])

  useEffect(() => {
    // The server refused the token (30 minutes passed, the admin was deactivated, a password reset): say so.
    setAdminUnauthorizedHandler(() => {
      setAdmin(null)
      setNotice(i18n.t('admin.session_expired'))
    })
    return () => setAdminUnauthorizedHandler(null)
  }, [])

  useEffect(() => {
    if (!getAdminToken()) return
    let cancelled = false
    adminApi
      .me()
      .then((me) => !cancelled && setAdmin(me))
      .catch((err: unknown) => {
        // A 401 already cleared the token and set the notice; a 429 or a network error keeps the token and says why
        if (!cancelled && getAdminToken() !== null) setNotice(err instanceof Error ? err.message : null)
      })
      .finally(() => !cancelled && setChecking(false))
    return () => {
      cancelled = true
    }
  }, [])

  const logout = () => {
    clearAdminToken()
    setNotice(null)
    setAdmin(null)
  }

  if (checking) {
    return (
      <div role="status" aria-label={t('admin.loading')} className="min-h-screen flex items-center justify-center">
        <Loader2 className="w-8 h-8 text-brand-600 animate-spin" />
      </div>
    )
  }
  return admin ? (
    <AdminDashboard admin={admin} onLogout={logout} />
  ) : (
    <AdminLogin
      notice={notice}
      onSuccess={(a) => {
        setNotice(null)
        setAdmin(a)
      }}
    />
  )
}

export default AdminApp
