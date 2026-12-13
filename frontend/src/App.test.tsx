import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import App from './App'
import { api, setUnauthorizedHandler } from './api'
import type { AuthSession, Me } from './types'

vi.mock('./api', () => {
  const none = () => vi.fn().mockResolvedValue([])
  return {
    getToken: () => 'stored-token',
    setToken: vi.fn(),
    clearToken: vi.fn(),
    setUnauthorizedHandler: vi.fn(),
    api: {
      getMe: vi.fn(),
      changePassword: vi.fn(),
      getMembers: none(), getMealTypes: none(), getStatuses: none(), getCourses: none(), getSources: none(),
      getTags: none(), getDishes: none(), getUsers: none(), login: vi.fn(), getCalendar: none(), getDefaultAttendance: none(),
    },
  }
})

const user = { id: 7, email: 'a@example.com', role: 'owner' as const, member_id: 3, is_active: true }
const me = (mustChange: boolean): Me => ({
  id: 1, name: 'Casa', created_at: '2026-01-01T00:00:00Z', user: { ...user, must_change_password: mustChange },
})

afterEach(() => vi.clearAllMocks())

describe('App with a temporary password', () => {
  it('shows only the forced password change, loads no data, then loads it after the change', async () => {
    vi.mocked(api.getMe).mockResolvedValue(me(true))
    const done: AuthSession = {
      access_token: 'fresh', household: { id: 1, name: 'Casa', created_at: '2026-01-01T00:00:00Z' },
      user: { ...user, must_change_password: false },
    }
    vi.mocked(api.changePassword).mockResolvedValue(done)
    render(<App />)

    expect(await screen.findByRole('heading', { name: 'Choose a new password' })).toBeInTheDocument()
    expect(api.getMembers).not.toHaveBeenCalled()

    fireEvent.change(screen.getByLabelText('Current password'), { target: { value: 'Temporary1' } })
    fireEvent.change(screen.getByLabelText('New password'), { target: { value: 'NewPassword2' } })
    fireEvent.change(screen.getByLabelText('Repeat the new password'), { target: { value: 'NewPassword2' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save password' }))

    await waitFor(() => expect(api.getMembers).toHaveBeenCalled())
    expect(screen.queryByRole('heading', { name: 'Choose a new password' })).not.toBeInTheDocument()
  })

  it('loads the data at once when the password is not temporary', async () => {
    vi.mocked(api.getMe).mockResolvedValue(me(false))
    render(<App />)
    await waitFor(() => expect(api.getMembers).toHaveBeenCalled())
  })
})

describe('App when the server ends the session', () => {
  it('goes back to the login screen instead of staying logged in over empty data', async () => {
    vi.mocked(api.getMe).mockResolvedValue(me(false))
    render(<App />)
    await waitFor(() => expect(api.getMembers).toHaveBeenCalled())
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()

    const registered = vi.mocked(setUnauthorizedHandler).mock.calls.map((c) => c[0]).filter(Boolean)
    act(() => registered[registered.length - 1]!())

    expect(await screen.findByRole('dialog', { name: 'Welcome to Menu Design' })).toBeInTheDocument()
  })
})

describe('App when the data cannot be loaded (#156)', () => {
  it('shows an alert instead of empty pages, and Try again loads the data', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    vi.mocked(api.getMe).mockResolvedValue(me(false))
    vi.mocked(api.getMembers).mockRejectedValueOnce(new Error('Internal Server Error'))
    render(<App />)

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Could not load your data')
    expect(screen.getByRole('main', { hidden: true })).not.toBeVisible() // no "no data" pages behind it

    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument())
    expect(screen.getByRole('main')).toBeVisible()
  })
})

describe('App when an action fails (#156)', () => {
  it('tells the user when the default attendance of the planner cannot be loaded', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    vi.mocked(api.getMe).mockResolvedValue(me(false))
    vi.mocked(api.getDefaultAttendance).mockRejectedValueOnce(new Error('Internal server error.'))
    render(<App />)
    await waitFor(() => expect(api.getMembers).toHaveBeenCalled())
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()

    fireEvent.click(screen.getAllByRole('button', { name: /Meal Plan/ })[0])
    expect(await screen.findByRole('alert')).toHaveTextContent('The action did not go through: Internal server error.')
  })
})

describe('App routing (#179)', () => {
  const open = async (path: string) => {
    window.history.replaceState(null, '', path)
    vi.mocked(api.getMe).mockResolvedValue(me(false))
    render(<App />)
    await waitFor(() => expect(api.getMembers).toHaveBeenCalled())
  }

  it('opens the section of the URL, so a refresh stays where it was', async () => {
    await open('/members')
    expect(window.location.pathname).toBe('/members')
    expect(document.querySelector('[aria-current="page"]')).toHaveTextContent('Family Members')
  })

  it('selecting an entry changes the URL and back returns to the previous section', async () => {
    await open('/today')
    fireEvent.click(screen.getByRole('button', { name: 'Meal Plan' }))
    expect(window.location.pathname).toBe('/calendar')
    expect(document.querySelector('[aria-current="page"]')).toHaveTextContent('Meal Plan')

    // Real browser history (jsdom fires popstate asynchronously)
    act(() => window.history.back())
    await waitFor(() => expect(document.querySelector('[aria-current="page"]')).toHaveTextContent("Today's Table"))
    expect(window.location.pathname).toBe('/today')

    act(() => window.history.forward())
    await waitFor(() => expect(document.querySelector('[aria-current="page"]')).toHaveTextContent('Meal Plan'))
    expect(window.location.pathname).toBe('/calendar')
  })

  it('the root opens the last visited section; an unknown path opens Today\'s Table', async () => {
    localStorage.setItem('menu_design_last_section', 'dishes')
    await open('/')
    expect(window.location.pathname).toBe('/dishes')
  })

  it('an unknown path goes to Today\'s Table', async () => {
    await open('/nowhere')
    expect(window.location.pathname).toBe('/today')
  })

  it('a deep link survives the login screen', async () => {
    window.history.replaceState(null, '', '/dishes')
    vi.mocked(api.getMe).mockRejectedValue(new Error('401'))
    render(<App />)
    expect(await screen.findByRole('dialog', { name: 'Welcome to Menu Design' })).toBeInTheDocument()
    expect(window.location.pathname).toBe('/dishes')
  })
})

describe('App navigation panel after a login (#179)', () => {
  const panel = () => screen.getByRole('button', { name: /navigation panel/ })

  it('restores the open panel on a refresh, but a fresh login always starts with it closed', async () => {
    // Session restored from the stored token: the saved choice (open) holds
    vi.mocked(api.getMe).mockResolvedValue(me(false))
    const first = render(<App />)
    await waitFor(() => expect(api.getMembers).toHaveBeenCalled())
    expect(panel()).toHaveAccessibleName('Hide navigation panel')
    first.unmount()

    // No session: sign in, and the panel is closed
    vi.mocked(api.getMe).mockRejectedValue(new Error('401'))
    vi.mocked(api.login).mockResolvedValue({
      access_token: 't', household: { id: 1, name: 'Casa', created_at: '2026-01-01T00:00:00Z' },
      user: { ...user, must_change_password: false },
    } as AuthSession)
    render(<App />)
    await screen.findByRole('dialog', { name: 'Welcome to Menu Design' })
    fireEvent.change(document.querySelector('input[type="email"]')!, { target: { value: 'a@example.com' } })
    fireEvent.change(document.getElementById('auth-password')!, { target: { value: 'Password123!' } })
    fireEvent.submit(document.querySelector('form')!)
    await waitFor(() => expect(api.getMembers).toHaveBeenCalled())
    expect(await screen.findByRole('button', { name: 'Show navigation panel' })).toBeInTheDocument()
    expect(document.querySelector('aside')).toHaveClass('md:hidden')

    // The user reopens it explicitly
    fireEvent.click(panel())
    expect(document.querySelector('aside')).not.toHaveClass('md:hidden')
  })
})
