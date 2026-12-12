import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { ChangePasswordModal } from './ChangePasswordModal'
import { api, getToken } from '../api'
import type { AuthSession } from '../types'

vi.mock('../api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api')>()
  return { ...actual, api: { changePassword: vi.fn() } }
})

const session: AuthSession = {
  access_token: 'fresh-token',
  household: { id: 1, name: 'Casa', created_at: '2026-01-01T00:00:00Z' },
  user: { id: 7, email: 'a@example.com', role: 'owner', member_id: 3, is_active: true, must_change_password: false },
}

const fill = (current: string, next: string, confirm: string) => {
  fireEvent.change(screen.getByLabelText('Current password'), { target: { value: current } })
  fireEvent.change(screen.getByLabelText('New password'), { target: { value: next } })
  fireEvent.change(screen.getByLabelText('Repeat the new password'), { target: { value: confirm } })
  fireEvent.click(screen.getByRole('button', { name: 'Save password' }))
}

afterEach(() => vi.clearAllMocks())

describe('ChangePasswordModal', () => {
  it('sends the passwords, stores the fresh token and reports the user', async () => {
    vi.mocked(api.changePassword).mockResolvedValue(session)
    const onSuccess = vi.fn()
    render(<ChangePasswordModal onSuccess={onSuccess} onClose={vi.fn()} />)

    fill('OldPassword1', 'NewPassword2', 'NewPassword2')

    await waitFor(() => expect(onSuccess).toHaveBeenCalledWith(session.user))
    expect(api.changePassword).toHaveBeenCalledWith({ current_password: 'OldPassword1', new_password: 'NewPassword2' })
    expect(getToken()).toBe('fresh-token')
  })

  it('does not call the server when the two new passwords differ', () => {
    render(<ChangePasswordModal onSuccess={vi.fn()} onClose={vi.fn()} />)
    fill('OldPassword1', 'NewPassword2', 'NewPassword3')
    expect(screen.getByRole('alert')).toHaveTextContent('The two passwords do not match.')
    expect(api.changePassword).not.toHaveBeenCalled()
  })

  it('shows the server error and keeps the dialog open', async () => {
    vi.mocked(api.changePassword).mockRejectedValue(new Error('The current password is not correct.'))
    const onSuccess = vi.fn()
    render(<ChangePasswordModal onSuccess={onSuccess} onClose={vi.fn()} />)
    fill('wrong-password', 'NewPassword2', 'NewPassword2')
    expect(await screen.findByRole('alert')).toHaveTextContent('The current password is not correct.')
    expect(onSuccess).not.toHaveBeenCalled()
  })

  it('can be cancelled when voluntary and closed with Esc', () => {
    const onClose = vi.fn()
    render(<ChangePasswordModal onSuccess={vi.fn()} onClose={onClose} />)
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(2)
  })

  it('cannot be dismissed when the password is temporary, only completed or logged out of', () => {
    const onClose = vi.fn()
    const onLogout = vi.fn()
    render(<ChangePasswordModal forced onSuccess={vi.fn()} onClose={onClose} onLogout={onLogout} />)
    expect(screen.getByRole('heading', { name: 'Choose a new password' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cancel' })).not.toBeInTheDocument()
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(onClose).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Log out' }))
    expect(onLogout).toHaveBeenCalledTimes(1)
  })
})
