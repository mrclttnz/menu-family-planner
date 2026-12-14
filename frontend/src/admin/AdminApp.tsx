import React, { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { AdminAccount } from '../types'
import { adminApi, clearAdminToken, getAdminToken, setAdminUnauthorizedHandler } from './adminApi'
import { AdminDashboard } from './AdminDashboard'
import { AdminLogin } from './AdminLogin'

/** Root of `/admin` (S80, GH#186): independent from the household app, with its own token and no shared state. */
const AdminApp: React.FC = () => {
  const { t } = useTranslation()
  const [admin, setAdmin] = useState<AdminAccount | null>(null)
  const [checking, setChecking] = useState(() => getAdminToken() !== null)

  useEffect(() => {
    setAdminUnauthorizedHandler(() => setAdmin(null))
    return () => setAdminUnauthorizedHandler(null)
  }, [])

  useEffect(() => {
    if (!getAdminToken()) return
    let cancelled = false
    adminApi
      .me()
      .then((me) => !cancelled && setAdmin(me))
      .catch(() => undefined) // a 401 already cleared the token; any other error shows the login
      .finally(() => !cancelled && setChecking(false))
    return () => {
      cancelled = true
    }
  }, [])

  const logout = () => {
    clearAdminToken()
    setAdmin(null)
  }

  if (checking) {
    return <div className="min-h-screen flex items-center justify-center text-sm text-slate-500">{t('admin.checking')}</div>
  }
  return admin ? <AdminDashboard admin={admin} onLogout={logout} /> : <AdminLogin onSuccess={setAdmin} />
}

export default AdminApp
