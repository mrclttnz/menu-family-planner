import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import App from './App'
import { api, setUnauthorizedHandler } from './api'
import type { AuthSession, Dish, Me } from './types'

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
    localStorage.setItem('menu_design_last_section:7', 'dishes')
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

const dish = (id: number, title: string) => ({
  id, household_id: 1, title, status: { id: 1, code: 'ok', name: 'Ok', color: '#16a34a' }, courses: [],
  source: { type: null, reference: null, url: null }, preferences: [], created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
}) as unknown as Dish

describe('App deep links (#182, #183)', () => {
  const open = async (path: string) => {
    window.history.replaceState(null, '', path)
    vi.mocked(api.getMe).mockResolvedValue(me(false))
    render(<App />)
    await waitFor(() => expect(api.getMembers).toHaveBeenCalled())
  }
  const url = () => window.location.pathname + window.location.search

  it('Today\'s Table opens the day of the URL, outside the loaded week, and browsing replaces the entry', async () => {
    await open('/today?date=2031-03-05')
    await waitFor(() => expect(api.getCalendar).toHaveBeenCalledWith('2031-03-05', '2031-03-05'))
    expect(screen.getByRole('button', { name: /Pick a date|5 Mar 2031/ })).toBeInTheDocument()

    const before = window.history.length
    fireEvent.click(screen.getByRole('button', { name: 'Next day' }))
    expect(url()).toBe('/today?date=2031-03-06')
    expect(window.history.length).toBe(before)
    await waitFor(() => expect(api.getCalendar).toHaveBeenCalledWith('2031-03-06', '2031-03-06'))

    fireEvent.click(screen.getByRole('button', { name: 'Today' }))
    expect(url()).toBe('/today') // "Today" is the form without a date
  })

  it('the meal plan opens the week starting at ?from=', async () => {
    await open('/calendar?from=2031-03-03')
    await waitFor(() => expect(api.getCalendar).toHaveBeenCalledWith('2031-03-03', '2031-03-09'))
  })

  it('invalid values fall back to the default view without console errors', async () => {
    const error = vi.spyOn(console, 'error').mockImplementation(() => {})
    await open('/today?date=nonsense&from=2026-02-30')
    expect(url()).toBe('/today')
    cleanup()
    vi.mocked(api.getDishes).mockResolvedValue([dish(42, 'Lasagne')])
    await open('/dishes/abc')
    expect(url()).toBe('/dishes')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(error).not.toHaveBeenCalled()
  })

  it('/dishes/<id> opens that dish; closing returns to /dishes', async () => {
    vi.mocked(api.getDishes).mockResolvedValue([dish(42, 'Lasagne')])
    await open('/dishes/42')
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByDisplayValue('Lasagne')).toBeInTheDocument()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Close' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(url()).toBe('/dishes')
  })

  it('opening a dish from the list adds a history entry and Back closes it', async () => {
    vi.mocked(api.getDishes).mockResolvedValue([dish(42, 'Lasagne')])
    await open('/dishes')
    fireEvent.click(await screen.findByRole('button', { name: /Edit/ }))
    expect(url()).toBe('/dishes/42')
    expect(await screen.findByRole('dialog')).toBeInTheDocument()
    act(() => window.history.back())
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(url()).toBe('/dishes')
  })

  it('an id that is not in the catalogue (missing or another household\'s) shows the catalogue and a neutral notice', async () => {
    vi.mocked(api.getDishes).mockResolvedValue([dish(42, 'Lasagne')])
    await open('/dishes/999')
    expect(await screen.findByRole('status')).toHaveTextContent('This recipe is not available.')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(url()).toBe('/dishes')
  })

  it('a deep link with a day survives the login', async () => {
    window.history.replaceState(null, '', '/today?date=2031-03-05')
    vi.mocked(api.getMe).mockRejectedValue(new Error('401'))
    vi.mocked(api.login).mockResolvedValue({
      access_token: 't', household: { id: 1, name: 'Casa', created_at: '2026-01-01T00:00:00Z' },
      user: { ...user, must_change_password: false },
    } as AuthSession)
    render(<App />)
    await screen.findByRole('dialog', { name: 'Welcome to Menu Design' })
    expect(url()).toBe('/today?date=2031-03-05')
    expect(localStorage.length).toBe(0) // nothing stored on the login screen
    fireEvent.change(document.querySelector('input[type="email"]')!, { target: { value: 'a@example.com' } })
    fireEvent.change(document.getElementById('auth-password')!, { target: { value: 'Password123!' } })
    fireEvent.submit(document.querySelector('form')!)
    await waitFor(() => expect(api.getCalendar).toHaveBeenCalledWith('2031-03-05', '2031-03-05'))
    expect(url()).toBe('/today?date=2031-03-05')
  })

  it('a session ended by the server also goes back to /', async () => {
    await open('/today?date=2031-03-05')
    const registered = vi.mocked(setUnauthorizedHandler).mock.calls.map((c) => c[0]).filter(Boolean)
    act(() => registered[registered.length - 1]!())
    await screen.findByRole('dialog', { name: 'Welcome to Menu Design' })
    expect(url()).toBe('/')
  })

  it('the not-found notice can be dismissed', async () => {
    vi.mocked(api.getDishes).mockResolvedValue([dish(42, 'Lasagne')])
    await open('/dishes/999')
    fireEvent.click(within(await screen.findByRole('status')).getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
    expect(url()).toBe('/dishes')
  })

  it('log out goes back to / so the next user starts from their own last section', async () => {
    await open('/members')
    expect(localStorage.getItem('menu_design_last_section:7')).toBe('members')
    expect(localStorage.getItem('menu_design_last_section')).toBeNull()
    fireEvent.click(screen.getAllByRole('button', { name: /Log Out/ })[0])
    await screen.findByRole('dialog', { name: 'Welcome to Menu Design' })
    expect(url()).toBe('/')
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
