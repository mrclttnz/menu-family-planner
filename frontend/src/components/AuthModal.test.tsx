import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { AuthModal } from './AuthModal'
import { api, getToken } from '../api'
import { parseApiError } from '../errorUtils'
import type { AuthSession } from '../types'

vi.mock('../api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api')>()
  return { ...actual, api: { register: vi.fn(), login: vi.fn() } }
})

const session: AuthSession = {
  access_token: 'new-token',
  household: { id: 1, name: 'Casa', created_at: '2026-01-01T00:00:00Z' },
  user: { id: 7, email: 'a@example.com', role: 'owner', member_id: 3, is_active: true, must_change_password: false },
}

const openRegister = () => fireEvent.click(screen.getByRole('button', { name: 'Sign Up' }))
const fillRegister = (code?: string) => {
  fireEvent.change(screen.getByPlaceholderText('e.g. Miller Family'), { target: { value: 'Rossi' } })
  fireEvent.change(screen.getByPlaceholderText('name@example.com'), { target: { value: 'a@example.com' } })
  fireEvent.change(screen.getByPlaceholderText('Minimum 8 characters'), { target: { value: 'Password123!' } })
  if (code !== undefined) fireEvent.change(screen.getByLabelText('Invite code'), { target: { value: code } })
}
const submit = () => fireEvent.click(screen.getByRole('button', { name: 'Create Family Workspace' }))

afterEach(() => vi.clearAllMocks())

describe('AuthModal invite code', () => {
  it('shows the invite code field only when registering', () => {
    render(<AuthModal onSuccess={vi.fn()} />)
    expect(screen.queryByLabelText('Invite code')).toBeNull()
    openRegister()
    expect(screen.getByLabelText('Invite code')).not.toBeNull()
    expect(screen.getByText(/very first account does not need one/)).not.toBeNull()
  })

  it('sends the code as typed, trimmed', async () => {
    vi.mocked(api.register).mockResolvedValue(session)
    const onSuccess = vi.fn()
    render(<AuthModal onSuccess={onSuccess} />)
    openRegister()
    fillRegister('  ABCD-EFGH-2345-JKLM ')
    submit()

    await waitFor(() => expect(onSuccess).toHaveBeenCalledWith(session.household, session.user))
    expect(api.register).toHaveBeenCalledWith({
      name: 'Rossi', email: 'a@example.com', password: 'Password123!',
      member_name: undefined, invite_code: 'ABCD-EFGH-2345-JKLM',
    })
    expect(getToken()).toBe('new-token')
  })

  it('sends no code when the field is empty (the first account of an empty database)', async () => {
    vi.mocked(api.register).mockResolvedValue(session)
    render(<AuthModal onSuccess={vi.fn()} />)
    openRegister()
    fillRegister()
    submit()
    await waitFor(() => expect(api.register).toHaveBeenCalled())
    expect(vi.mocked(api.register).mock.calls[0][0].invite_code).toBeUndefined()
  })

  it('shows the refusal and keeps what was typed', async () => {
    vi.mocked(api.register).mockRejectedValue(new Error('The invite code is missing, wrong, expired or already used.'))
    render(<AuthModal onSuccess={vi.fn()} />)
    openRegister()
    fillRegister('WRONG')
    submit()

    await screen.findByText('The invite code is missing, wrong, expired or already used.')
    expect((screen.getByLabelText('Invite code') as HTMLInputElement).value).toBe('WRONG')
    expect((screen.getByPlaceholderText('e.g. Miller Family') as HTMLInputElement).value).toBe('Rossi')
  })

  it('does not send a code when signing in', async () => {
    vi.mocked(api.login).mockResolvedValue(session)
    render(<AuthModal onSuccess={vi.fn()} />)
    fireEvent.change(screen.getByPlaceholderText('name@example.com'), { target: { value: 'a@example.com' } })
    fireEvent.change(screen.getByPlaceholderText('Minimum 8 characters'), { target: { value: 'Password123!' } })
    fireEvent.click(screen.getByRole('button', { name: 'Sign In' }))
    await waitFor(() => expect(api.login).toHaveBeenCalledWith({ email: 'a@example.com', password: 'Password123!' }))
  })
})

describe('server refusal of the invite code', () => {
  it('is mapped to the localized message', () => {
    expect(parseApiError(403, { detail: 'A valid invite code is required.' }))
      .toBe('The invite code is missing, wrong, expired or already used.')
  })
})
