import { useCallback, useEffect, useMemo, useState } from 'react'
import { formatDate, parseDate } from './dateUtils'

export type Section = 'today' | 'calendar' | 'dishes' | 'members' | 'defaults'

export const SECTIONS: Section[] = ['today', 'calendar', 'dishes', 'members', 'defaults']

/** Key used before #183: one value per browser. Never read any more; kept so the tests can prove it is ignored. */
export const LEGACY_LAST_SECTION_KEY = 'menu_design_last_section'

/** Last visited section of one user (#183): users sharing a browser do not share it. */
export function lastSectionKey(userId: number): string {
  return `${LEGACY_LAST_SECTION_KEY}:${userId}`
}

const DEFAULT_SECTION: Section = 'today'

/** A `YYYY-MM-DD` that is a real calendar day, or null (wrong format, `2026-02-30`, ...). */
export function parseDateParam(value: string | null): string | null {
  if (value === null || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return null
  return formatDate(parseDate(value)) === value ? value : null
}

function segments(pathname: string): string[] {
  return pathname.split('/').filter(Boolean)
}

/**
 * The section a pathname belongs to (`/calendar`, `/calendar/`, `/dishes/42`), or null for `/` and any unknown path.
 * Only the catalogue has a second segment (the open dish, #182).
 */
export function sectionFromPath(pathname: string): Section | null {
  const [name, ...rest] = segments(pathname)
  if (!(SECTIONS as string[]).includes(name ?? '')) return null
  if (rest.length > 1 || (rest.length === 1 && name !== 'dishes')) return null
  return name as Section
}

/** The dish id of `/dishes/<id>`; null for anything else, including non-numeric ids (`/dishes/abc`, `/dishes/0`). */
export function dishIdFromPath(pathname: string): number | null {
  const [name, id, ...rest] = segments(pathname)
  if (name !== 'dishes' || id === undefined || rest.length > 0 || !/^\d{1,9}$/.test(id)) return null
  const value = Number(id)
  return value > 0 ? value : null
}

export function pathForSection(section: Section): string {
  return `/${section}`
}

/** The last section this user visited in this browser; Today's Table when there is none or it is unreadable. */
export function savedSection(userId: number): Section {
  try {
    const saved = window.localStorage.getItem(lastSectionKey(userId))
    return (SECTIONS as string[]).includes(saved ?? '') ? (saved as Section) : DEFAULT_SECTION
  } catch {
    return DEFAULT_SECTION
  }
}

interface Location {
  pathname: string
  search: string
  /** The dish of the URL was not in the catalogue: the entry was replaced by `/dishes` carrying this flag. */
  dishNotFound: boolean
}

const currentLocation = (): Location => ({
  pathname: window.location.pathname,
  search: window.location.search,
  dishNotFound: window.history.state?.menuDesignDishNotFound === true,
})

/** Marks the history entry pushed by opening a dish, so closing it can go back instead of piling up entries. */
const DISH_ENTRY = { menuDesignDish: true }
/** Marks the entry that replaced the URL of a dish that is not in the catalogue, so the notice survives the replacement. */
const DISH_NOT_FOUND_ENTRY = { menuDesignDishNotFound: true }

export interface Route {
  /** Day shown in Today's Table, or null for "today" (`?date=`). */
  date: string | null
  /** First day of the meal plan range, or null for the current week (`?from=`). */
  from: string | null
  /** Dish open in the catalogue (`/dishes/<id>`), or null. */
  dishId: number | null
  /** Browsing days and weeks replaces the current history entry: the arrows must not fill the history. */
  setDate: (date: string | null) => void
  setFrom: (from: string | null) => void
  /** Opening a dish adds a history entry (Back closes it); closing goes back to it, or replaces it after a direct link. */
  openDish: (id: number) => void
  closeDish: () => void
  /** The dish of the URL is not in the catalogue: show the plain catalogue (replaces the entry) and raise the notice. */
  rejectDish: () => void
  /** The catalogue notice for a dish that is not available, and its dismissal. */
  dishNotFound: boolean
  dismissDishNotice: () => void
  /** Back to `/`, so the next sign-in starts from its own last section (used by the explicit log out). */
  resetToRoot: () => void
}

/**
 * The current section and its state, kept in the URL (#179, #182): one path per section, `?date=` and `?from=` for the
 * day and the week, `/dishes/<id>` for the open dish. Back/forward and refresh follow the URL. No router
 * dependency: a handful of flat routes only need the History API.
 *
 * `userId` is null until the user is known (login screen, first `me` call): then nothing is rewritten or stored, so a
 * deep link survives the sign-in. Once known, `/` and unknown paths are replaced by the user's last visited section
 * (#183), and the section is remembered under the user's own key.
 *
 * The query keeps `date` and `from` while another section is open, so the day and the week survive a visit to the
 * catalogue; invalid values are dropped.
 */
export function useSection(userId: number | null): [Section, (section: Section) => void, Route] {
  const [location, setLocation] = useState<Location>(currentLocation)
  const fromPath = sectionFromPath(location.pathname)
  const section = fromPath ?? (userId === null ? DEFAULT_SECTION : savedSection(userId))

  const params = useMemo(() => new URLSearchParams(location.search), [location.search])
  const date = parseDateParam(params.get('date'))
  const from = parseDateParam(params.get('from'))
  const dishId = fromPath === 'dishes' ? dishIdFromPath(location.pathname) : null

  const go = useCallback((url: string, mode: 'push' | 'replace', state: unknown = null) => {
    const current = window.location.pathname + window.location.search
    // A replace always runs: it may only change the entry's state (clearing the notice), not the URL
    if (mode === 'replace') window.history.replaceState(state, '', url)
    else if (url !== current) window.history.pushState(state, '', url)
    setLocation(currentLocation())
  }, [])

  useEffect(() => {
    const onPopState = () => setLocation(currentLocation())
    window.addEventListener('popstate', onPopState)
    return () => window.removeEventListener('popstate', onPopState)
  }, [])

  // Known user: `/`, unknown paths, a non-numeric dish id and invalid parameters are replaced by the canonical URL,
  // without adding a history entry.
  useEffect(() => {
    if (userId === null) return
    const canonicalParams = new URLSearchParams()
    if (date) canonicalParams.set('date', date)
    if (from) canonicalParams.set('from', from)
    const query = canonicalParams.toString()
    const path = dishId !== null ? `/dishes/${dishId}` : pathForSection(section)
    const canonical = path + (query ? `?${query}` : '')
    if (canonical !== location.pathname + location.search) {
      window.history.replaceState(window.history.state, '', canonical)
      // keeps the state aligned with the address bar that was just rewritten (external system: the History API)
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setLocation(currentLocation())
    }
  }, [userId, section, date, from, dishId, location.pathname, location.search])

  useEffect(() => {
    if (userId === null || fromPath === null) return
    try {
      window.localStorage.setItem(lastSectionKey(userId), fromPath)
    } catch {
      // storage unavailable (private mode): the URL still keeps the section across a refresh
    }
  }, [userId, fromPath])

  const withParam = useCallback(
    (name: 'date' | 'from', value: string | null) => {
      const next = new URLSearchParams(window.location.search)
      if (value === null) next.delete(name)
      else next.set(name, value)
      const query = next.toString()
      go(window.location.pathname + (query ? `?${query}` : ''), 'replace', window.history.state)
    },
    [go],
  )

  const rejectDish = useCallback(
    () => go(`/dishes${window.location.search}`, 'replace', DISH_NOT_FOUND_ENTRY),
    [go],
  )
  const dismissDishNotice = useCallback(() => go(`/dishes${window.location.search}`, 'replace'), [go])
  const closeDish = useCallback(() => {
    if (window.history.state?.menuDesignDish) window.history.back()
    else go(`/dishes${window.location.search}`, 'replace')
  }, [go])
  const resetToRoot = useCallback(() => go('/', 'replace'), [go])

  const navigate = useCallback(
    (next: Section) => go(pathForSection(next) + window.location.search, 'push'),
    [go],
  )

  const route = useMemo<Route>(
    () => ({
      date,
      from,
      dishId,
      setDate: (value) => withParam('date', value),
      setFrom: (value) => withParam('from', value),
      openDish: (id) => go(`/dishes/${id}${window.location.search}`, 'push', DISH_ENTRY),
      closeDish,
      rejectDish,
      dishNotFound: location.dishNotFound && fromPath === 'dishes',
      dismissDishNotice,
      resetToRoot,
    }),
    [date, from, dishId, go, withParam, closeDish, rejectDish, dismissDishNotice, resetToRoot, location.dishNotFound, fromPath],
  )

  return [section, navigate, route]
}
