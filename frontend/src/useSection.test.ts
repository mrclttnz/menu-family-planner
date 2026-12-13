import { describe, expect, it } from 'vitest'
import { act, renderHook } from '@testing-library/react'
import { LAST_SECTION_KEY, savedSection, sectionFromPath, useSection } from './useSection'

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
})

describe('savedSection', () => {
  it('falls back to today when nothing valid is stored', () => {
    expect(savedSection()).toBe('today')
    localStorage.setItem(LAST_SECTION_KEY, 'garbage')
    expect(savedSection()).toBe('today')
  })
})

describe('useSection (#179)', () => {
  it('opens the section of the URL and keeps it', () => {
    window.history.replaceState(null, '', '/dishes')
    const { result } = renderHook(() => useSection())
    expect(result.current[0]).toBe('dishes')
    expect(window.location.pathname).toBe('/dishes')
  })

  it('on the root opens the last visited section and fixes the URL without a new history entry', () => {
    localStorage.setItem(LAST_SECTION_KEY, 'members')
    const before = window.history.length
    const { result } = renderHook(() => useSection())
    expect(result.current[0]).toBe('members')
    expect(window.location.pathname).toBe('/members')
    expect(window.history.length).toBe(before)
  })

  it('on the root with nothing saved opens today; an unknown path is replaced too', () => {
    const { result } = renderHook(() => useSection())
    expect(result.current[0]).toBe('today')
    expect(window.location.pathname).toBe('/today')

    window.history.replaceState(null, '', '/unknown')
    const second = renderHook(() => useSection())
    expect(second.result.current[0]).toBe('today')
    expect(window.location.pathname).toBe('/today')
  })

  it('navigating updates the URL and remembers the section', () => {
    const { result } = renderHook(() => useSection())
    act(() => result.current[1]('calendar'))
    expect(result.current[0]).toBe('calendar')
    expect(window.location.pathname).toBe('/calendar')
    expect(localStorage.getItem(LAST_SECTION_KEY)).toBe('calendar')
  })

  it('follows back and forward', () => {
    const { result } = renderHook(() => useSection())
    act(() => result.current[1]('calendar'))
    act(() => {
      window.history.replaceState(null, '', '/dishes')
      window.dispatchEvent(new PopStateEvent('popstate'))
    })
    expect(result.current[0]).toBe('dishes')
  })
})
