import React, { useCallback, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Edit2, KeyRound, ShieldCheck, Trash2, UserPlus, X } from 'lucide-react'
import { api } from '../api'
import { useModalDialog } from '../useModalDialog'
import { PasswordInput } from './PasswordInput'
import { useConfirm } from '../useConfirm'
import type { AuthUser, ManagedUser, Member } from '../types'

interface UsersSectionProps {
  currentUser: AuthUser
  members: Member[]
  /** Reload the members of the household (a user can create or free a member). */
  onMembersChanged: () => Promise<void>
  onDeleteMember: (id: number) => Promise<void>
  /** The owner edited their own user (role): reload who is logged in, so the section hides if they lost the role. */
  onCurrentUserChanged: () => Promise<void>
}

const inputClass =
  'w-full px-3 py-2 rounded-lg border border-slate-300 focus:outline-none focus:ring-2 focus:ring-brand-500 text-xs sm:text-sm'
const secondaryButton = 'px-4 py-2 rounded-lg text-xs font-medium text-slate-600 hover:bg-slate-100 disabled:opacity-50'
const primaryButton = 'px-4 py-2 rounded-lg text-xs font-medium bg-brand-600 text-white hover:bg-brand-700 disabled:opacity-50 shadow-xs'

const errorText = (err: unknown, fallback: string) => (err instanceof Error ? err.message : fallback)

// One dialog is open at a time, so a single title id serves the three of them.
interface DialogProps {
  title: string
  busy: boolean
  onClose: () => void
  children: React.ReactNode
}

const Dialog: React.FC<DialogProps> = ({ title, busy, onClose, children }) => {
  const { t } = useTranslation()
  const ref = useRef<HTMLDivElement>(null)
  useModalDialog(ref, { open: true, onClose, closeDisabled: busy })
  return (
    <div className="fixed inset-0 z-50 bg-slate-900/60 flex items-center justify-center p-3 sm:p-4">
      <div ref={ref} role="dialog" aria-modal="true" aria-labelledby="users-dialog-title" className="bg-white rounded-xl p-5 max-w-md w-full space-y-4 shadow-xl">
        <div className="flex items-center justify-between pb-2 border-b border-slate-100">
          <h3 id="users-dialog-title" className="font-semibold text-base text-slate-900">{title}</h3>
          <button type="button" aria-label={t('common.close')} onClick={onClose} disabled={busy} className="text-slate-400 hover:text-slate-600 p-1 disabled:opacity-50">
            <X className="w-4 h-4" />
          </button>
        </div>
        {children}
      </div>
    </div>
  )
}

const ErrorBox: React.FC<{ message: string | null }> = ({ message }) =>
  message ? (
    <div role="alert" className="p-3 bg-rose-50 text-rose-700 rounded-lg text-xs font-medium">
      {message}
    </div>
  ) : null

// --- create ---------------------------------------------------------------------------------------------

interface CreateDialogProps {
  freeMembers: Member[]
  onClose: () => void
  onDone: () => Promise<void>
}

const CreateUserDialog: React.FC<CreateDialogProps> = ({ freeMembers, onClose, onDone }) => {
  const { t } = useTranslation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState<'owner' | 'member'>('member')
  const [useExisting, setUseExisting] = useState(freeMembers.length > 0)
  const [memberId, setMemberId] = useState<number | ''>(freeMembers[0]?.id ?? '')
  const [newName, setNewName] = useState('')
  const [isChild, setIsChild] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setBusy(true)
    try {
      await api.createUser({
        email: email.trim(),
        password,
        role,
        ...(useExisting
          ? { member_id: Number(memberId) }
          : { new_member_name: newName.trim(), new_member_is_child: isChild }),
      })
      await onDone()
      onClose()
    } catch (err) {
      setError(errorText(err, t('errors.default')))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog title={t('users.create_title')} busy={busy} onClose={onClose}>
      <ErrorBox message={error} />
      <form onSubmit={submit} className="space-y-3">
        <div>
          <label htmlFor="cu-email" className="block text-xs font-medium text-slate-700 mb-1">{t('users.email')}</label>
          <input id="cu-email" type="email" required autoComplete="off" value={email} onChange={(e) => setEmail(e.target.value)} className={inputClass} />
        </div>
        <div>
          <label htmlFor="cu-password" className="block text-xs font-medium text-slate-700 mb-1">{t('users.temp_password')}</label>
          <PasswordInput id="cu-password" required minLength={8} autoComplete="new-password" value={password}
            onChange={(e) => setPassword(e.target.value)} placeholder={t('password.new_placeholder')} className={inputClass} />
          <p className="text-xs text-slate-500 mt-1">{t('users.temp_password_hint')}</p>
        </div>
        <div>
          <label htmlFor="cu-role" className="block text-xs font-medium text-slate-700 mb-1">{t('users.role')}</label>
          <select id="cu-role" value={role} onChange={(e) => setRole(e.target.value as 'owner' | 'member')} className={inputClass}>
            <option value="member">{t('users.role_member')}</option>
            <option value="owner">{t('users.role_owner')}</option>
          </select>
        </div>

        <fieldset className="space-y-2">
          <legend className="block text-xs font-medium text-slate-700 mb-1">{t('users.member_choice')}</legend>
          <label className="flex items-center space-x-2 text-xs text-slate-700">
            <input type="radio" name="member-choice" checked={useExisting} disabled={freeMembers.length === 0}
              onChange={() => setUseExisting(true)} />
            <span>{t('users.member_existing')}</span>
          </label>
          {useExisting && (
            <select aria-label={t('users.member_existing')} value={memberId} onChange={(e) => setMemberId(Number(e.target.value))} className={inputClass}>
              {freeMembers.map((m) => (
                <option key={m.id} value={m.id}>{m.name}</option>
              ))}
            </select>
          )}
          {freeMembers.length === 0 && <p className="text-xs text-slate-500">{t('users.no_free_members')}</p>}
          <label className="flex items-center space-x-2 text-xs text-slate-700">
            <input type="radio" name="member-choice" checked={!useExisting} onChange={() => setUseExisting(false)} />
            <span>{t('users.member_new')}</span>
          </label>
          {!useExisting && (
            <div className="space-y-2">
              <input type="text" required maxLength={100} aria-label={t('users.member_new_name')} placeholder={t('users.member_new_name')}
                value={newName} onChange={(e) => setNewName(e.target.value)} className={inputClass} />
              <label className="flex items-center space-x-2 text-xs text-slate-700">
                <input type="checkbox" checked={isChild} onChange={(e) => setIsChild(e.target.checked)} className="w-4 h-4 rounded-md border-slate-300" />
                <span>{t('members.is_child_short')}</span>
              </label>
            </div>
          )}
        </fieldset>

        <div className="flex justify-end space-x-2 pt-2 border-t border-slate-100">
          <button type="button" onClick={onClose} disabled={busy} className={secondaryButton}>{t('common.cancel')}</button>
          <button type="submit" disabled={busy} className={primaryButton}>{busy ? t('users.saving') : t('users.btn_create')}</button>
        </div>
      </form>
    </Dialog>
  )
}

// --- edit -----------------------------------------------------------------------------------------------

interface EditDialogProps {
  user: ManagedUser
  isSelf: boolean
  freeMembers: Member[]
  onClose: () => void
  onDone: () => Promise<void>
  onFreedTemporary: (member: { id: number; name: string }) => Promise<void>
}

const EditUserDialog: React.FC<EditDialogProps> = ({ user, isSelf, freeMembers, onClose, onDone, onFreedTemporary }) => {
  const { t } = useTranslation()
  const { confirm, dialog: confirmDialog } = useConfirm()
  const [role, setRole] = useState(user.role)
  const [active, setActive] = useState(user.is_active)
  const [memberId, setMemberId] = useState(user.member_id)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    const payload: { role?: 'owner' | 'member'; is_active?: boolean; member_id?: number } = {}
    if (role !== user.role) payload.role = role
    if (active !== user.is_active) payload.is_active = active
    if (memberId !== user.member_id) payload.member_id = memberId
    if (Object.keys(payload).length === 0) {
      onClose()
      return
    }
    if (isSelf && payload.role === 'member' && !(await confirm({ message: t('users.confirm_demote_self') }))) return
    setBusy(true)
    try {
      const res = await api.updateUser(user.id, payload)
      await onDone()
      onClose()
      if (res.freed_temporary_member) await onFreedTemporary(res.freed_temporary_member)
    } catch (err) {
      setError(errorText(err, t('errors.default')))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog title={t('users.edit_title', { email: user.email })} busy={busy} onClose={onClose}>
      <ErrorBox message={error} />
      <form onSubmit={submit} className="space-y-3">
        <div>
          <label htmlFor="eu-role" className="block text-xs font-medium text-slate-700 mb-1">{t('users.role')}</label>
          <select id="eu-role" value={role} onChange={(e) => setRole(e.target.value as 'owner' | 'member')} className={inputClass}>
            <option value="member">{t('users.role_member')}</option>
            <option value="owner">{t('users.role_owner')}</option>
          </select>
        </div>
        <div>
          <label htmlFor="eu-member" className="block text-xs font-medium text-slate-700 mb-1">{t('users.linked_member')}</label>
          <select id="eu-member" value={memberId} onChange={(e) => setMemberId(Number(e.target.value))} className={inputClass}>
            <option value={user.member_id}>{user.member_name}</option>
            {freeMembers.map((m) => (
              <option key={m.id} value={m.id}>{m.name}</option>
            ))}
          </select>
          <p className="text-xs text-slate-500 mt-1">{t('users.linked_member_hint')}</p>
        </div>
        <label className="flex items-center space-x-2 text-xs text-slate-700">
          <input type="checkbox" checked={active} disabled={isSelf} onChange={(e) => setActive(e.target.checked)} className="w-4 h-4 rounded-md border-slate-300" />
          <span>{t('users.active')}</span>
        </label>
        {isSelf && <p className="text-xs text-slate-500">{t('users.self_hint')}</p>}
        <div className="flex justify-end space-x-2 pt-2 border-t border-slate-100">
          <button type="button" onClick={onClose} disabled={busy} className={secondaryButton}>{t('common.cancel')}</button>
          <button type="submit" disabled={busy} className={primaryButton}>{busy ? t('users.saving') : t('members.btn_save_changes')}</button>
        </div>
      </form>
      {confirmDialog}
    </Dialog>
  )
}

// --- reset password -------------------------------------------------------------------------------------

const ResetPasswordDialog: React.FC<{ user: ManagedUser; onClose: () => void; onDone: () => Promise<void> }> = ({ user, onClose, onDone }) => {
  const { t } = useTranslation()
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setBusy(true)
    try {
      await api.resetUserPassword(user.id, password)
      await onDone()
      onClose()
    } catch (err) {
      setError(errorText(err, t('errors.default')))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog title={t('users.reset_title', { email: user.email })} busy={busy} onClose={onClose}>
      <ErrorBox message={error} />
      <form onSubmit={submit} className="space-y-3">
        <p className="text-xs text-slate-600">{t('users.reset_hint')}</p>
        <div>
          <label htmlFor="rp-password" className="block text-xs font-medium text-slate-700 mb-1">{t('users.temp_password')}</label>
          <PasswordInput id="rp-password" required minLength={8} autoComplete="new-password" value={password}
            onChange={(e) => setPassword(e.target.value)} placeholder={t('password.new_placeholder')} className={inputClass} />
        </div>
        <div className="flex justify-end space-x-2 pt-2 border-t border-slate-100">
          <button type="button" onClick={onClose} disabled={busy} className={secondaryButton}>{t('common.cancel')}</button>
          <button type="submit" disabled={busy} className={primaryButton}>{busy ? t('users.saving') : t('users.btn_reset')}</button>
        </div>
      </form>
    </Dialog>
  )
}

// --- section --------------------------------------------------------------------------------------------

export const UsersSection: React.FC<UsersSectionProps> = ({ currentUser, members, onMembersChanged, onDeleteMember, onCurrentUserChanged }) => {
  const { t } = useTranslation()
  const { confirm, dialog: confirmDialog } = useConfirm()
  const [users, setUsers] = useState<ManagedUser[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const [editing, setEditing] = useState<ManagedUser | null>(null)
  const [resetting, setResetting] = useState<ManagedUser | null>(null)

  const load = useCallback(async () => {
    try {
      setUsers(await api.getUsers())
      setError(null)
    } catch (err) {
      setError(errorText(err, t('errors.default')))
    }
  }, [t])

  // First load. State is set from the promise callbacks, not synchronously in the effect body.
  useEffect(() => {
    let cancelled = false
    api
      .getUsers()
      .then((list) => {
        if (!cancelled) setUsers(list)
      })
      .catch((err) => {
        if (!cancelled) setError(errorText(err, t('errors.default')))
      })
    return () => {
      cancelled = true
    }
  }, [t])

  // After any change: the user list and the members (a member can be created, linked or freed).
  const refreshAll = async () => {
    await Promise.all([load(), onMembersChanged()])
  }

  const freeMembers = members.filter((m) => !m.has_user)

  const handleDelete = async (user: ManagedUser) => {
    if (!(await confirm({ message: t('users.confirm_delete', { email: user.email, member: user.member_name }), confirmLabel: t('common.delete'), danger: true }))) return
    try {
      await api.deleteUser(user.id)
      await refreshAll()
    } catch (err) {
      setError(errorText(err, t('errors.default')))
    }
  }

  // The owner moved off a temporary member: ask before deleting it (its preferences and attendance go with it).
  const handleFreedTemporary = async (member: { id: number; name: string }) => {
    if (!(await confirm({ message: t('users.confirm_delete_temporary', { name: member.name }), confirmLabel: t('common.delete'), danger: true }))) return
    try {
      await onDeleteMember(member.id)
      await refreshAll()
    } catch (err) {
      setError(errorText(err, t('errors.default')))
    }
  }

  return (
    <section aria-labelledby="users-title" className="bg-white rounded-xl p-4 sm:p-5 border border-slate-200 shadow-2xs space-y-3">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 id="users-title" className="font-medium text-slate-800 text-sm flex items-center space-x-2">
            <ShieldCheck className="w-4 h-4 text-brand-600" />
            <span>{t('users.title')}</span>
          </h3>
          <p className="text-xs text-slate-500 mt-0.5">{t('users.subtitle')}</p>
        </div>
        <button type="button" onClick={() => setCreating(true)} className={`${primaryButton} flex items-center space-x-1 flex-shrink-0`}>
          <UserPlus className="w-4 h-4" />
          <span>{t('users.btn_add')}</span>
        </button>
      </div>

      <ErrorBox message={error} />

      {users && (
        <ul className="divide-y divide-slate-100">
          {users.map((u) => {
            const isSelf = u.id === currentUser.id
            return (
              <li key={u.id} className="py-3 flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="text-xs sm:text-sm font-medium text-slate-900 truncate">
                    {u.email}
                    {isSelf && <span className="ml-2 text-xs font-normal text-slate-500">{t('users.you')}</span>}
                  </div>
                  <div className="flex flex-wrap items-center gap-2 mt-1 text-xs">
                    <span className="text-slate-600">{u.member_name}</span>
                    <span className={`px-2 py-0.5 rounded-md font-medium ${u.role === 'owner' ? 'bg-brand-50 text-brand-700' : 'bg-slate-100 text-slate-600'}`}>
                      {u.role === 'owner' ? t('users.role_owner') : t('users.role_member')}
                    </span>
                    {!u.is_active && <span className="px-2 py-0.5 rounded-md bg-rose-50 text-rose-700 font-medium">{t('users.inactive')}</span>}
                    {u.must_change_password && <span className="px-2 py-0.5 rounded-md bg-amber-50 text-amber-700 font-medium">{t('users.must_change')}</span>}
                  </div>
                </div>
                <div className="flex items-center space-x-1 flex-shrink-0">
                  <button type="button" onClick={() => setEditing(u)} title={t('users.edit_tooltip')} aria-label={t('users.edit_tooltip')}
                    className="text-slate-400 hover:text-brand-600 p-2 rounded-lg transition-colors">
                    <Edit2 className="w-4 h-4" />
                  </button>
                  <button type="button" onClick={() => setResetting(u)} disabled={isSelf} title={t('users.reset_tooltip')} aria-label={t('users.reset_tooltip')}
                    className="text-slate-400 hover:text-brand-600 p-2 rounded-lg transition-colors disabled:opacity-30 disabled:hover:text-slate-400">
                    <KeyRound className="w-4 h-4" />
                  </button>
                  <button type="button" onClick={() => handleDelete(u)} disabled={isSelf} title={t('users.delete_tooltip')} aria-label={t('users.delete_tooltip')}
                    className="text-slate-300 hover:text-rose-500 p-2 rounded-lg transition-colors disabled:opacity-30 disabled:hover:text-slate-300">
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </li>
            )
          })}
        </ul>
      )}

      {creating && <CreateUserDialog freeMembers={freeMembers} onClose={() => setCreating(false)} onDone={refreshAll} />}
      {editing && (
        <EditUserDialog
          user={editing}
          isSelf={editing.id === currentUser.id}
          freeMembers={freeMembers}
          onClose={() => setEditing(null)}
          onDone={async () => {
            await refreshAll()
            if (editing.id === currentUser.id) await onCurrentUserChanged()
          }}
          onFreedTemporary={handleFreedTemporary}
        />
      )}
      {resetting && <ResetPasswordDialog user={resetting} onClose={() => setResetting(null)} onDone={refreshAll} />}
      {confirmDialog}
    </section>
  )
}
