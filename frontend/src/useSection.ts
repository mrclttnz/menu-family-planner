import { useCallback, useEffect, useState } from 'react'

export type Section = 'today' | 'calendar' | 'dishes' | 'members' | 'defaults'

export const SECTIONS: Section[] = ['today', 'calendar', 'dishes', 'members', 'defaults']

export const LAST_SECTION_KEY = 'menu_design_last_section'

const DEFAULT_SECTION: Section = 'today'

/** The section a pathname belongs to (`/calendar`, `/calendar/`), or null for `/` and any unknown path. */
export function sectionFromPath(pathname: string): Section | null {
  const name = pathname.replace(/\/+$/, '').replace(/^\//, '')
  return (SECTIONS as string[]).includes(name) ? (name as Section) : null
}

export function pathForSection(section: Section): string {
  return `/${section}`
}

/** The last section the user visited in this browser; Today's Table when there is none or it is unreadable. */
export function savedSection(): Section {
  try {
    const saved = window.localStorage.getItem(LAST_SECTION_KEY)
    return (SECTIONS as string[]).includes(saved ?? '') ? (saved as Section) : DEFAULT_SECTION
  } catch {
    return DEFAULT_SECTION
  }
}

/**
 * The current section, kept in the URL (#179): one path per section, back/forward follow the history, and `/` or an
 * unknown path is replaced by the last visited section. No router dependency: five flat routes only need the History API.
 */
export function useSection(): [Section, (section: Section) => void] {
  const [path, setPath] = useState(() => window.location.pathname)
  const fromPath = sectionFromPath(path)
  const section = fromPath ?? savedSection()

  useEffect(() => {
    const onPopState = () => setPath(window.location.pathname)
    window.addEventListener('popstate', onPopState)
    return () => window.removeEventListener('popstate', onPopState)
  }, [])

  // `/` and unknown paths: show the saved section and fix the address bar without adding a history entry.
  useEffect(() => {
    if (fromPath === null) {
      window.history.replaceState(null, '', pathForSection(section))
    }
  }, [fromPath, section])

  useEffect(() => {
    if (fromPath === null) return
    try {
      window.localStorage.setItem(LAST_SECTION_KEY, fromPath)
    } catch {
      // storage unavailable (private mode): the URL still keeps the section across a refresh
    }
  }, [fromPath])

  const navigate = useCallback((next: Section) => {
    const target = pathForSection(next)
    if (window.location.pathname !== target) window.history.pushState(null, '', target)
    setPath(target)
  }, [])

  return [section, navigate]
}
