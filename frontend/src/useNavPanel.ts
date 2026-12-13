import { useCallback, useEffect, useState } from 'react'

/** Label of the panel shortcut for the current platform (tooltip of the header toggle). */
export const navShortcutLabel = (): string =>
  typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform) ? 'Cmd+B' : 'Ctrl+B'

export const NAV_OPEN_KEY = 'menu_design_nav_open'

const DESKTOP_QUERY = '(min-width: 768px)'

/**
 * Open state of the navigation panel (#179). On desktop the panel is open or collapsed and the choice is
 * remembered in the browser, except that every login closes it; on mobile it is an overlay, closed on every page load.
 */
export function useNavPanel() {
  const [desktopOpen, setDesktopOpen] = useState(() => {
    try {
      return window.localStorage.getItem(NAV_OPEN_KEY) !== '0'
    } catch {
      return true
    }
  })
  const [mobileOpen, setMobileOpen] = useState(false)

  const toggleDesktop = useCallback(() => {
    setDesktopOpen((open) => {
      try {
        window.localStorage.setItem(NAV_OPEN_KEY, open ? '0' : '1')
      } catch {
        // storage unavailable: the choice only lasts until the next load
      }
      return !open
    })
  }, [])

  // After a login the panel starts closed on desktop, whatever it was before: the user reopens it if wanted.
  const collapseDesktop = useCallback(() => {
    try {
      window.localStorage.setItem(NAV_OPEN_KEY, '0')
    } catch {
      // storage unavailable: the choice only lasts until the next load
    }
    setDesktopOpen(false)
  }, [])

  const toggleMobile = useCallback(() => setMobileOpen((open) => !open), [])
  const closeMobile = useCallback(() => setMobileOpen(false), [])

  // Ctrl+B (Cmd+B on Mac) opens or closes the desktop panel, like the header button (#179). Esc stays with the dialogs:
  // the shortcut does nothing while one is open (that includes the mobile overlay, which is itself a dialog), and on a
  // narrow screen, where the panel is that overlay and the desktop state is not visible.
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.altKey || e.shiftKey || !(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== 'b') return
      if (document.querySelector('[role="dialog"][aria-modal="true"]')) return
      if (typeof window.matchMedia === 'function' && !window.matchMedia(DESKTOP_QUERY).matches) return
      e.preventDefault()
      toggleDesktop()
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [toggleDesktop])

  // Growing past the mobile breakpoint with the overlay open would leave it stuck (scroll lock included).
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return
    const query = window.matchMedia(DESKTOP_QUERY)
    const onChange = (e: MediaQueryListEvent) => {
      if (e.matches) setMobileOpen(false)
    }
    query.addEventListener('change', onChange)
    return () => query.removeEventListener('change', onChange)
  }, [])

  return { desktopOpen, mobileOpen, toggleDesktop, collapseDesktop, toggleMobile, closeMobile }
}
