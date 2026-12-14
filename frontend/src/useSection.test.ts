import { describe, expect, it } from 'vitest'
import { act, renderHook } from '@testing-library/react'
import {
  LEGACY_LAST_SECTION_KEY,
  dishIdFromPath,
  lastSectionKey,
  parseDateParam,
  savedSection,
  sectionFromPath,
  useSection,
} from './useSection'

describe('sectionFromPath', () => {
  it('maps each section path, with or without a trailing slash', () => {
    expect(sectionFromPath('/calendar')).toBe('calendar')
    expect(sectionFromPath('/dishes/')).toBe('dishes')
    expect(sectionFromPath('/members')).toBe('members')
  })

  it('returns null for the root and unknown paths', () => {
    expect(sectionFromPath('/')).toBeNull()
    expect(sectionFromPath('/nope')).toBeNull()
    expect(sectionFromPath('/api/v1/dishes')).toBeNull()
  })

  it('accepts a second segment only in the catalogue', () => {
    expect(sectionFromPath('/dishes/42')).toBe('dishes')
    expect(sectionFromPath('/dishes/abc')).toBe('dishes')
    expect(sectionFromPath('/dishes/42/x')).toBeNull()
    expect(sectionFromPath('/today/42')).toBeNull()
  })
})

describe('dishIdFromPath (#182)', () => {
  it('reads a positive integer id', () => {
    expect(dishIdFromPath('/dishes/42')).toBe(42)
    expect(dishIdFromPath('/dishes/42/')).toBe(42)
  })

  it('ignores anything else', () => {
    for (const p of ['/dishes', '/dishes/abc', '/dishes/0', '/dishes/-1', '/dishes/4.2', '/dishes/1e3', '/dishes/9999999999', '/today/42']) {
      expect(dishIdFromPath(p)).toBeNull()
    }
  })
})

describe('parseDateParam (#182)', () => {
  it('accepts a real day and rejects everything else', () => {
    expect(parseDateParam('2026-12-20')).toBe('2026-12-20')
    expect(parseDateParam('2028-02-29')).toBe('2028-02-29')
    for (const v of [null, '', 'garbage', '2026-1-5', '2026-02-30', '2026-13-01', '20261220', '2026-12-20T10:00']) {
      expect(parseDateParam(v)).toBeNull()
    }
  })
})

describe('savedSection (#183)', () => {
  it('falls back to today when nothing valid is stored for the user', () => {
    expect(savedSection(1)).toBe('today')
    localStorage.setItem(lastSectionKey(1), 'garbage')
    expect(savedSection(1)).toBe('today')
  })

  it('ignores the key used before #183', () => {
    localStorage.setItem(LEGACY_LAST_SECTION_KEY, 'dishes')
    expect(savedSection(1)).toBe('today')
  })
})

describe('useSection (#179)', () => {
  it('opens the section of the URL and keeps it', () => {
    window.history.replaceState(null, '', '/dishes')
    const { result } = renderHook(() => useSection(1))
    expect(result.current[0]).toBe('dishes')
    expect(window.location.pathname).toBe('/dishes')
  })

  it('on the root opens the last visited section and fixes the URL without a new history entry', () => {
    localStorage.setItem(lastSectionKey(1), 'members')
    const before = window.history.length
    const { result } = renderHook(() => useSection(1))
    expect(result.current[0]).toBe('members')
    expect(window.location.pathname).toBe('/members')
    expect(window.history.length).toBe(before)
  })

  it('on the root with nothing saved opens today; an unknown path is replaced too', () => {
    const { result } = renderHook(() => useSection(1))
    expect(result.current[0]).toBe('today')
    expect(window.location.pathname).toBe('/today')

    window.history.replaceState(null, '', '/unknown')
    const second = renderHook(() => useSection(1))
    expect(second.result.current[0]).toBe('today')
    expect(window.location.pathname).toBe('/today')
  })

  it('navigating updates the URL and remembers the section for the user', () => {
    const { result } = renderHook(() => useSection(1))
    act(() => result.current[1]('calendar'))
    expect(result.current[0]).toBe('calendar')
    expect(window.location.pathname).toBe('/calendar')
    expect(localStorage.getItem(lastSectionKey(1))).toBe('calendar')
  })

  it('follows back and forward', () => {
    const { result } = renderHook(() => useSection(1))
    act(() => result.current[1]('calendar'))
    act(() => {
      window.history.replaceState(null, '', '/dishes')
      window.dispatchEvent(new PopStateEvent('popstate'))
    })
    expect(result.current[0]).toBe('dishes')
  })
})

describe('useSection remembers the section per user (#183)', () => {
  it('two users on the same browser keep their own last section', () => {
    window.history.replaceState(null, '', '/members')
    renderHook(() => useSection(1)).unmount()
    expect(localStorage.getItem(lastSectionKey(1))).toBe('members')

    window.history.replaceState(null, '', '/')
    const second = renderHook(() => useSection(2))
    expect(second.result.current[0]).toBe('today') // not the first user's section
    expect(window.location.pathname).toBe('/today')
    second.unmount()

    window.history.replaceState(null, '', '/')
    const first = renderHook(() => useSection(1))
    expect(first.result.current[0]).toBe('members')
  })

  it('stores nothing, and does not touch the URL, until the user is known', () => {
    window.history.replaceState(null, '', '/dishes/42?date=2026-12-20')
    const { result, rerender } = renderHook(({ id }: { id: number | null }) => useSection(id), {
      initialProps: { id: null as number | null },
    })
    expect(localStorage.length).toBe(0)
    expect(window.location.pathname + window.location.search).toBe('/dishes/42?date=2026-12-20')

    rerender({ id: 5 }) // signed in: the deep link is kept and now remembered
    expect(result.current[0]).toBe('dishes')
    expect(window.location.pathname + window.location.search).toBe('/dishes/42?date=2026-12-20')
    expect(localStorage.getItem(lastSectionKey(5))).toBe('dishes')
  })

  it('on the root without a user nothing is rewritten, then the saved section opens at sign-in', () => {
    localStorage.setItem(lastSectionKey(5), 'calendar')
    window.history.replaceState(null, '', '/')
    const { rerender } = renderHook(({ id }: { id: number | null }) => useSection(id), {
      initialProps: { id: null as number | null },
    })
    expect(window.location.pathname).toBe('/')
    rerender({ id: 5 })
    expect(window.location.pathname).toBe('/calendar')
  })
})

describe('useSection day, week and dish (#182)', () => {
  const url = () => window.location.pathname + window.location.search

  it('reads a valid day and week, ignores and removes invalid ones', () => {
    window.history.replaceState(null, '', '/today?date=2026-12-20&from=2026-12-14')
    const ok = renderHook(() => useSection(1))
    expect(ok.result.current[2].date).toBe('2026-12-20')
    expect(ok.result.current[2].from).toBe('2026-12-14')
    ok.unmount()

    window.history.replaceState(null, '', '/today?date=garbage&from=2026-02-30')
    const bad = renderHook(() => useSection(1))
    expect(bad.result.current[2].date).toBeNull()
    expect(bad.result.current[2].from).toBeNull()
    expect(url()).toBe('/today')
  })

  it('changing the day or the week replaces the history entry; null removes the parameter', () => {
    window.history.replaceState(null, '', '/today')
    const { result } = renderHook(() => useSection(1))
    const before = window.history.length
    act(() => result.current[2].setDate('2026-12-20'))
    expect(url()).toBe('/today?date=2026-12-20')
    act(() => result.current[2].setDate('2026-12-21'))
    act(() => result.current[2].setFrom('2026-12-14'))
    expect(url()).toBe('/today?date=2026-12-21&from=2026-12-14')
    expect(window.history.length).toBe(before)
    act(() => result.current[2].setDate(null))
    expect(url()).toBe('/today?from=2026-12-14')
    expect(result.current[2].date).toBeNull()
  })

  it('keeps the day and the week while another section is open', () => {
    window.history.replaceState(null, '', '/today?date=2026-12-20')
    const { result } = renderHook(() => useSection(1))
    act(() => result.current[1]('calendar'))
    expect(url()).toBe('/calendar?date=2026-12-20')
  })

  it('opening a dish adds a history entry; closing goes back to it', async () => {
    window.history.replaceState(null, '', '/dishes')
    const { result } = renderHook(() => useSection(1))
    act(() => result.current[2].openDish(42))
    expect(url()).toBe('/dishes/42')
    expect(result.current[2].dishId).toBe(42)

    const length = window.history.length
    act(() => result.current[2].closeDish())
    await new Promise((resolve) => setTimeout(resolve, 20)) // jsdom fires popstate asynchronously
    expect(url()).toBe('/dishes')
    expect(result.current[2].dishId).toBeNull()
    expect(window.history.length).toBe(length) // went back, nothing added
  })

  it('closing a dish opened by a direct link replaces the entry instead of leaving the app', () => {
    window.history.replaceState(null, '', '/dishes/42')
    const { result } = renderHook(() => useSection(1))
    const length = window.history.length
    act(() => result.current[2].closeDish())
    expect(url()).toBe('/dishes')
    expect(window.history.length).toBe(length)
  })

  it('a non-numeric dish id shows the plain catalogue', () => {
    window.history.replaceState(null, '', '/dishes/abc')
    const { result } = renderHook(() => useSection(1))
    expect(result.current[0]).toBe('dishes')
    expect(result.current[2].dishId).toBeNull()
    expect(url()).toBe('/dishes')
  })

  it('resetToRoot returns to / for the next sign-in', () => {
    window.history.replaceState(null, '', '/dishes/42?date=2026-12-20')
    const { result, rerender } = renderHook(({ id }: { id: number | null }) => useSection(id), {
      initialProps: { id: 1 as number | null },
    })
    // like handleLogout: the reset and the sign-out are one batch
    act(() => {
      result.current[2].resetToRoot()
      rerender({ id: null })
    })
    expect(url()).toBe('/')
  })
})
