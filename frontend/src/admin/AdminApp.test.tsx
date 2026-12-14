import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import AdminApp from './AdminApp'
import { ADMIN_TOKEN_KEY, adminApi, getAdminToken } from './adminApi'
import { getToken } from '../api'
import type { AdminHouseholdsPage, AdminOverview, AdminSession } from '../types'

// The registered "server refused the token" handler, so a test can play a session that ends while the page is open.
const registry = vi.hoisted(() => ({ handler: null as (() => void) | null }))

vi.mock('./adminApi', async (importOriginal) => {
  const actual = await importOriginal<typeof import('./adminApi')>()
  return {
    ...actual,
    adminApi: { login: vi.fn(), me: vi.fn(), overview: vi.fn(), households: vi.fn() },
    setAdminUnauthorizedHandler: (handler: (() => void) | null) => {
      registry.handler = handler
    },
  }
})

const TYPED_PW = 'a-long-pw-1'
const admin = { id: 1, email: 'root@example.com', last_login_at: null }
const session: AdminSession = { access_token: 'admin-token', token_type: 'bearer', admin }
const overview: AdminOverview = {
  households: 2, households_inactive: 1, households_no_access_data: 1, inactive_after_days: 30, users_total: 3, owners: 2, member_users: 1,
  users_active: 3, users_inactive: 0, members: 5, dishes: 12, tags: 4, planned_meals: 7,
  first_meal_date: '2026-01-05', last_meal_date: '2026-12-10', planned_meals_last_4_weeks: 3,
  generated_at: '2026-12-14T10:00:00Z',
}
const row = (id: number, name: string) => ({
  id, name, created_at: '2026-03-01T10:00:00Z', users_total: 2, owners: 1, member_users: 1, users_active: 2,
  users_inactive: 0, members: 3, dishes: 8, tags: 2, planned_meals: 4, first_meal_date: '2026-01-05',
  last_meal_date: '2026-12-10', planned_meals_last_4_weeks: 1, last_login_at: null,
})
const page = (items = [row(1, 'Famiglia Rossi'), row(2, 'Seconda')], total = items.length): AdminHouseholdsPage => ({
  total, page: 1, page_size: 25, items,
})

beforeEach(() => {
  vi.mocked(adminApi.overview).mockResolvedValue(overview)
  vi.mocked(adminApi.households).mockResolvedValue(page())
})
afterEach(() => vi.clearAllMocks())

const signIn = () => {
  fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'root@example.com' } })
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: TYPED_PW } })
  fireEvent.click(screen.getByRole('button', { name: 'Sign In' }))
}

describe('AdminApp', () => {
  it('shows only the login without a token, with no sign-up and no household app', () => {
    render(<AdminApp />)
    expect(screen.getByRole('heading', { name: 'Superadmin' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Sign Up' })).toBeNull()
    expect(adminApi.overview).not.toHaveBeenCalled()
  })

  it('logs in, keeps the token under its own key and never touches the household token', async () => {
    vi.mocked(adminApi.login).mockResolvedValue(session)
    render(<AdminApp />)
    signIn()
    await screen.findByRole('heading', { name: 'Overview' })
    expect(adminApi.login).toHaveBeenCalledWith({ email: 'root@example.com', password: TYPED_PW })
    expect(window.localStorage.getItem(ADMIN_TOKEN_KEY)).toBe('admin-token')
    expect(getToken()).toBeNull()
  })

  it('shows the server error on a wrong password and stays on the login', async () => {
    vi.mocked(adminApi.login).mockRejectedValue(new Error('Incorrect email or password.'))
    render(<AdminApp />)
    signIn()
    expect(await screen.findByRole('alert')).toHaveTextContent('Incorrect email or password.')
    expect(getAdminToken()).toBeNull()
  })

  it('restores the session from a stored token and renders the overview and the households table', async () => {
    window.localStorage.setItem(ADMIN_TOKEN_KEY, 'admin-token')
    vi.mocked(adminApi.me).mockResolvedValue(admin)
    render(<AdminApp />)
    await screen.findByRole('heading', { name: 'Overview' })
    expect(screen.getByText('root@example.com')).toBeInTheDocument()
    expect(screen.getByText('Famiglia Rossi')).toBeInTheDocument()
    expect(screen.getByText('Seconda')).toBeInTheDocument()
    expect(screen.getByText('Households', { selector: 'dt' })).toBeInTheDocument()
    expect(screen.getByText('12')).toBeInTheDocument() // dishes total
    expect(screen.getByText('3 in the last 4 weeks')).toBeInTheDocument()
    expect(within(screen.getByRole('row', { name: /Famiglia Rossi/ })).getByText('No data')).toBeInTheDocument()
    expect(within(screen.getByRole('row', { name: /Seconda/ })).getByText('No data')).toBeInTheDocument()
    expect(screen.getByText('Last access over 30 days ago. 1 without data yet')).toBeInTheDocument()
  })

  it('falls back to the login when the stored token is refused', async () => {
    window.localStorage.setItem(ADMIN_TOKEN_KEY, 'old')
    vi.mocked(adminApi.me).mockRejectedValue(new Error('refused'))
    render(<AdminApp />)
    await screen.findByLabelText('Email')
    expect(adminApi.overview).not.toHaveBeenCalled()
  })

  it('keeps the stored token and says why when the server cannot be reached while restoring the session', async () => {
    window.localStorage.setItem(ADMIN_TOKEN_KEY, 'admin-token')
    vi.mocked(adminApi.me).mockRejectedValue(new Error('Too many requests. Please try again later.'))
    render(<AdminApp />)
    expect(await screen.findByRole('alert')).toHaveTextContent('Too many requests')
    expect(getAdminToken()).toBe('admin-token')
  })

  it('goes back to the login with a notice when the session ends while the dashboard is open', async () => {
    window.localStorage.setItem(ADMIN_TOKEN_KEY, 'admin-token')
    vi.mocked(adminApi.me).mockResolvedValue(admin)
    render(<AdminApp />)
    await screen.findByRole('heading', { name: 'Overview' })
    act(() => registry.handler?.())
    expect(await screen.findByLabelText('Email')).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('Your session has ended. Sign in again.')
  })

  it('focuses the email field on the login and the title on the dashboard, and sets the page title', async () => {
    const { unmount } = render(<AdminApp />)
    expect(screen.getByLabelText('Email')).toHaveFocus()
    expect(document.title).toBe('Superadmin')
    unmount()
    window.localStorage.setItem(ADMIN_TOKEN_KEY, 'admin-token')
    vi.mocked(adminApi.me).mockResolvedValue(admin)
    render(<AdminApp />)
    await screen.findByRole('heading', { name: 'Overview' })
    expect(screen.getByRole('heading', { name: 'Superadmin' })).toHaveFocus()
  })

  it('logs out: token removed and the login is back', async () => {
    window.localStorage.setItem(ADMIN_TOKEN_KEY, 'admin-token')
    vi.mocked(adminApi.me).mockResolvedValue(admin)
    render(<AdminApp />)
    await screen.findByRole('heading', { name: 'Overview' })
    fireEvent.click(screen.getByRole('button', { name: 'Log out' }))
    expect(await screen.findByLabelText('Email')).toBeInTheDocument()
    expect(getAdminToken()).toBeNull()
  })

  it('pages through the households', async () => {
    window.localStorage.setItem(ADMIN_TOKEN_KEY, 'admin-token')
    vi.mocked(adminApi.me).mockResolvedValue(admin)
    vi.mocked(adminApi.households).mockResolvedValue(page([row(1, 'Famiglia Rossi')], 60))
    render(<AdminApp />)
    await screen.findByText('Page 1 of 3')
    expect(screen.getByRole('button', { name: 'Previous page' })).toBeDisabled()
    vi.mocked(adminApi.households).mockResolvedValue({ ...page([row(2, 'Seconda')], 60), page: 2 })
    fireEvent.click(screen.getByRole('button', { name: 'Next page' }))
    await screen.findByText('Page 2 of 3')
    expect(adminApi.households).toHaveBeenLastCalledWith(2, 25)
    expect(adminApi.overview).toHaveBeenCalledTimes(1) // the totals are not fetched again for a page change
    vi.mocked(adminApi.households).mockResolvedValue(page([row(1, 'Famiglia Rossi')], 60))
    fireEvent.click(screen.getByRole('button', { name: 'Previous page' }))
    await screen.findByText('Page 1 of 3')
    expect(adminApi.households).toHaveBeenLastCalledWith(1, 25)
  })

  it('shows a loading state between pages and blocks the arrows while it lasts', async () => {
    window.localStorage.setItem(ADMIN_TOKEN_KEY, 'admin-token')
    vi.mocked(adminApi.me).mockResolvedValue(admin)
    vi.mocked(adminApi.households).mockResolvedValue(page([row(1, 'Famiglia Rossi')], 60))
    render(<AdminApp />)
    await screen.findByText('Page 1 of 3')
    let release: (value: AdminHouseholdsPage) => void = () => undefined
    vi.mocked(adminApi.households).mockReturnValue(new Promise((resolve) => { release = resolve }))
    fireEvent.click(screen.getByRole('button', { name: 'Next page' }))
    expect(await screen.findByRole('status')).toHaveTextContent('Loading the households...')
    expect(screen.getByRole('button', { name: 'Next page' })).toBeDisabled()
    await act(async () => release({ ...page([row(2, 'Seconda')], 60), page: 2 }))
    await screen.findByText('Page 2 of 3')
    expect(screen.queryByRole('status')).toBeNull()
  })

  it('goes back to the page on screen when the next page fails to load', async () => {
    window.localStorage.setItem(ADMIN_TOKEN_KEY, 'admin-token')
    vi.mocked(adminApi.me).mockResolvedValue(admin)
    vi.mocked(adminApi.households).mockResolvedValue(page([row(1, 'Famiglia Rossi')], 60))
    render(<AdminApp />)
    await screen.findByText('Page 1 of 3')
    vi.mocked(adminApi.households).mockRejectedValue(new Error('Server error'))
    fireEvent.click(screen.getByRole('button', { name: 'Next page' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Server error')
    expect(screen.getByText('Page 1 of 3')).toBeInTheDocument()
    expect(screen.getByText('Famiglia Rossi')).toBeInTheDocument()
  })

  it('moves back to the last page that exists when the list shrank under the reader', async () => {
    window.localStorage.setItem(ADMIN_TOKEN_KEY, 'admin-token')
    vi.mocked(adminApi.me).mockResolvedValue(admin)
    vi.mocked(adminApi.households).mockResolvedValue(page([row(1, 'Famiglia Rossi')], 60))
    render(<AdminApp />)
    await screen.findByText('Page 1 of 3')
    vi.mocked(adminApi.households).mockImplementation(async (p) =>
      p === 2 ? { total: 25, page: 2, page_size: 25, items: [] } : { ...page([row(1, 'Famiglia Rossi')], 25), page: 1 },
    )
    fireEvent.click(screen.getByRole('button', { name: 'Next page' }))
    await waitFor(() => expect(adminApi.households).toHaveBeenLastCalledWith(1, 25))
    expect(screen.queryByText(/Page 2/)).toBeNull()
  })

  it('shows an error when the statistics cannot be loaded', async () => {
    window.localStorage.setItem(ADMIN_TOKEN_KEY, 'admin-token')
    vi.mocked(adminApi.me).mockResolvedValue(admin)
    vi.mocked(adminApi.overview).mockRejectedValue(new Error('Server error'))
    render(<AdminApp />)
    expect(await screen.findByRole('alert')).toHaveTextContent('Server error')
  })

  it('drops an older answer that arrives after a newer one (the page effect runs twice under StrictMode)', async () => {
    window.localStorage.setItem(ADMIN_TOKEN_KEY, 'admin-token')
    vi.mocked(adminApi.me).mockResolvedValue(admin)
    let releaseOld: (value: AdminHouseholdsPage) => void = () => undefined
    vi.mocked(adminApi.households)
      .mockReturnValueOnce(new Promise((resolve) => { releaseOld = resolve }))
      .mockResolvedValue(page([row(2, 'Newest answer')]))
    render(<React.StrictMode><AdminApp /></React.StrictMode>)
    await screen.findByText('Newest answer')
    await act(async () => releaseOld(page([row(1, 'Stale answer')])))
    expect(screen.getByText('Newest answer')).toBeInTheDocument()
    expect(screen.queryByText('Stale answer')).toBeNull()
  })
})
