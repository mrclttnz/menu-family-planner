import { describe, expect, it, vi } from 'vitest'
import { act, renderHook } from '@testing-library/react'
import { NAV_OPEN_KEY, useNavPanel } from './useNavPanel'

describe('useNavPanel (#179)', () => {
  it('starts open on desktop and closed on mobile', () => {
    const { result } = renderHook(() => useNavPanel())
    expect(result.current.desktopOpen).toBe(true)
    expect(result.current.mobileOpen).toBe(false)
  })

  it('remembers the desktop choice across loads', () => {
    const first = renderHook(() => useNavPanel())
    act(() => first.result.current.toggleDesktop())
    expect(first.result.current.desktopOpen).toBe(false)
    expect(localStorage.getItem(NAV_OPEN_KEY)).toBe('0')

    const reloaded = renderHook(() => useNavPanel())
    expect(reloaded.result.current.desktopOpen).toBe(false)
    act(() => reloaded.result.current.toggleDesktop())
    expect(localStorage.getItem(NAV_OPEN_KEY)).toBe('1')
  })

  it('collapseDesktop closes the panel and remembers it, for the next load too', () => {
    const { result } = renderHook(() => useNavPanel())
    act(() => result.current.collapseDesktop())
    expect(result.current.desktopOpen).toBe(false)
    act(() => result.current.collapseDesktop())
    expect(result.current.desktopOpen).toBe(false)
    expect(renderHook(() => useNavPanel()).result.current.desktopOpen).toBe(false)
  })

  it('does not remember the mobile overlay', () => {
    const { result } = renderHook(() => useNavPanel())
    act(() => result.current.toggleMobile())
    expect(result.current.mobileOpen).toBe(true)
    expect(localStorage.getItem(NAV_OPEN_KEY)).toBeNull()
    act(() => result.current.closeMobile())
    expect(result.current.mobileOpen).toBe(false)
  })

  describe('Ctrl+B', () => {
    const press = (init: KeyboardEventInit = {}) => {
      const e = new KeyboardEvent('keydown', { key: 'b', ctrlKey: true, bubbles: true, cancelable: true, ...init })
      act(() => {
        document.dispatchEvent(e)
      })
      return e
    }

    it('toggles the desktop panel and swallows the browser shortcut', () => {
      const { result } = renderHook(() => useNavPanel())
      const e = press()
      expect(result.current.desktopOpen).toBe(false)
      expect(e.defaultPrevented).toBe(true)
      press({ key: 'B' })
      expect(result.current.desktopOpen).toBe(true)
      press({ ctrlKey: false, metaKey: true })
      expect(result.current.desktopOpen).toBe(false)
    })

    it('ignores other combinations', () => {
      const { result } = renderHook(() => useNavPanel())
      press({ ctrlKey: false })
      press({ shiftKey: true })
      press({ altKey: true })
      press({ key: 'n' })
      expect(result.current.desktopOpen).toBe(true)
    })

    it('does nothing while a dialog is open', () => {
      const dialog = document.createElement('div')
      dialog.setAttribute('role', 'dialog')
      dialog.setAttribute('aria-modal', 'true')
      document.body.appendChild(dialog)
      const { result } = renderHook(() => useNavPanel())
      const e = press()
      expect(result.current.desktopOpen).toBe(true)
      expect(e.defaultPrevented).toBe(false)
      dialog.remove()
    })

    it('does nothing on a narrow screen, where the panel is the overlay', () => {
      const original = window.matchMedia
      window.matchMedia = vi.fn().mockReturnValue({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() })
      const { result } = renderHook(() => useNavPanel())
      press()
      expect(result.current.desktopOpen).toBe(true)
      window.matchMedia = original
    })

    it('stops listening on unmount', () => {
      const { result, unmount } = renderHook(() => useNavPanel())
      unmount()
      press()
      expect(result.current.desktopOpen).toBe(true)
    })
  })
})
