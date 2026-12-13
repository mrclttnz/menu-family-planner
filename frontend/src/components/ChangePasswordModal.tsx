import React, { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { AlertCircle, KeyRound } from 'lucide-react'
import { api, setToken } from '../api'
import { AuthUser } from '../types'
import { useModalDialog } from '../useModalDialog'
import { PasswordInput } from './PasswordInput'

interface ChangePasswordModalProps {
  /** The user has a temporary password: the dialog cannot be dismissed, only completed or logged out of. */
  forced?: boolean
  onSuccess: (user: AuthUser) => void
  onClose?: () => void
  onLogout?: () => void
}

export const ChangePasswordModal: React.FC<ChangePasswordModalProps> = ({ forced = false, onSuccess, onClose, onLogout }) => {
  const { t } = useTranslation()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const dialogRef = useRef<HTMLDivElement>(null)
  useModalDialog(dialogRef, { open: true, onClose: forced ? undefined : onClose, closeDisabled: saving })

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    if (next !== confirm) {
      setError(t('password.mismatch'))
      return
    }
    setSaving(true)
    try {
      // The server revokes every older token and answers with a fresh one for this session.
      const res = await api.changePassword({ current_password: current, new_password: next })
      setToken(res.access_token)
      onSuccess(res.user)
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t('errors.default'))
    } finally {
      setSaving(false)
    }
  }

  const inputClass = 'w-full px-4 py-3 rounded-xl border border-slate-300 focus:outline-none focus:ring-2 focus:ring-brand-500 text-sm'

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/60 flex items-center justify-center p-4">
      <div ref={dialogRef} role="dialog" aria-modal="true" aria-labelledby="change-password-title" className="bg-white rounded-2xl shadow-xl max-w-md w-full p-6 sm:p-8">
        <div className="text-center mb-6">
          <div className="inline-flex w-14 h-14 rounded-xl bg-brand-600 items-center justify-center text-white mb-3">
            <KeyRound className="w-7 h-7" />
          </div>
          <h2 id="change-password-title" className="text-xl font-semibold text-slate-900">
            {forced ? t('password.forced_title') : t('password.title')}
          </h2>
          {forced && <p className="text-sm text-slate-500 mt-1">{t('password.forced_subtitle')}</p>}
        </div>

        {error && (
          <div role="alert" className="mb-4 p-3 bg-rose-50 border border-rose-200 rounded-xl flex items-center space-x-2 text-rose-700 text-sm">
            <AlertCircle className="w-5 h-5 flex-shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="cp-current" className="block text-xs font-medium text-slate-700 mb-1">{t('password.current')}</label>
            <PasswordInput id="cp-current" required autoComplete="current-password" value={current}
              onChange={(e) => setCurrent(e.target.value)} className={inputClass} />
          </div>
          <div>
            <label htmlFor="cp-new" className="block text-xs font-medium text-slate-700 mb-1">{t('password.new')}</label>
            <PasswordInput id="cp-new" required minLength={8} autoComplete="new-password" value={next}
              placeholder={t('password.new_placeholder')} onChange={(e) => setNext(e.target.value)} className={inputClass} />
          </div>
          <div>
            <label htmlFor="cp-confirm" className="block text-xs font-medium text-slate-700 mb-1">{t('password.confirm')}</label>
            <PasswordInput id="cp-confirm" required minLength={8} autoComplete="new-password" value={confirm}
              onChange={(e) => setConfirm(e.target.value)} className={inputClass} />
          </div>

          <div className="flex items-center justify-end gap-2 pt-2">
            {forced ? (
              <button type="button" onClick={onLogout} disabled={saving}
                className="px-4 py-2 text-sm font-medium text-slate-600 hover:bg-slate-100 rounded-xl transition-colors">
                {t('password.btn_logout')}
              </button>
            ) : (
              <button type="button" onClick={onClose} disabled={saving}
                className="px-4 py-2 text-sm font-medium text-slate-600 hover:bg-slate-100 rounded-xl transition-colors">
                {t('password.btn_cancel')}
              </button>
            )}
            <button type="submit" disabled={saving}
              className="px-4 py-2 bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white text-sm font-medium rounded-xl shadow-sm transition-colors">
              {saving ? t('password.btn_saving') : t('password.btn_save')}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
