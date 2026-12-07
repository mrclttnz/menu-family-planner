import { useEffect, useRef, useState } from 'react'
import type { MealSlot } from './types'

/** Days outside the loaded week kept in memory; the one fetched longest ago is dropped first (#76). */
export const OUTSIDE_DAY_CACHE_SIZE = 31

interface CachedDay {
  slots: MealSlot[]
  version: number
}

/** Cache of one signed-in household: data of another household (or of a previous sign-in) is never shown. */
interface DayCache {
  scope: string | null
  days: ReadonlyMap<string, CachedDay>
  /** Days whose last fetch failed, with the version it was for: shown as empty until a retry succeeds. */
  failed: ReadonlyMap<string, number>
}

const EMPTY_DAYS: ReadonlyMap<string, CachedDay> = new Map()
const EMPTY_FAILED: ReadonlyMap<string, number> = new Map()

interface Options {
  /**
   * Identity of the signed-in session (e.g. the household id), `null` when signed out: nothing is fetched,
   * and changing it drops every cached day (#76, no data across sign-out / sign-in).
   */
  scope: string | null
  selectedDate: string // YYYY-MM-DD
  startDate: string
  endDate: string
  calendarSlots: MealSlot[]
  /**
   * Bumped by the app after every change to meal data (mutations, dish edits). A cached day fetched at an
   * older version is stale and is fetched again; loading another week does not bump it.
   */
  calendarVersion: number
  fetchDay: (date: string) => Promise<MealSlot[]>
}

/**
 * Slots of the day shown in "Today's Table" (#73, #76).
 *
 * Inside the loaded week they come from `calendarSlots`. Outside it the day is fetched on its own and cached
 * per date: going back to a day already seen shows it at once with no request, unless meal data changed since
 * (`calendarVersion`). While a day has no up-to-date data the result is `null` (loading), never another day's
 * slots or stale ones. A late answer for a day that is no longer selected is cached but not shown; an answer
 * older than the cached one is dropped. A failed fetch shows the day as empty (retried when meal data changes,
 * i.e. on the next version, or after a reload). One request at a time per day and version (StrictMode runs
 * effects twice in dev).
 */
export function useSelectedDaySlots({
  scope,
  selectedDate,
  startDate,
  endDate,
  calendarSlots,
  calendarVersion,
  fetchDay,
}: Options): MealSlot[] | null {
  const inRange = selectedDate >= startDate && selectedDate <= endDate
  const [cache, setCache] = useState<DayCache>({ scope, days: EMPTY_DAYS, failed: EMPTY_FAILED })
  const fetchRef = useRef(fetchDay)
  const inFlight = useRef(new Set<string>())
  const scopeRef = useRef(scope)
  useEffect(() => {
    fetchRef.current = fetchDay
    scopeRef.current = scope
  }, [fetchDay, scope])

  const sameScope = cache.scope === scope
  const days = sameScope ? cache.days : EMPTY_DAYS
  const cached = days.get(selectedDate)
  const fresh = cached !== undefined && cached.version === calendarVersion
  const failed = sameScope && cache.failed.get(selectedDate) === calendarVersion

  useEffect(() => {
    if (scope === null || inRange || fresh || failed) return
    const version = calendarVersion
    const key = `${scope}|${selectedDate}|${version}`
    if (inFlight.current.has(key)) return
    inFlight.current.add(key)

    // An answer for a session that is no longer current is dropped; the first write of a new session
    // starts its cache from scratch.
    const update = (change: (c: DayCache) => DayCache) => {
      if (scopeRef.current !== scope) return
      setCache((prev) =>
        change(prev.scope === scope ? prev : { scope, days: EMPTY_DAYS, failed: EMPTY_FAILED })
      )
    }

    fetchRef
      .current(selectedDate)
      .then((slots) => {
        update((c) => {
          const current = c.days.get(selectedDate)
          if (current && current.version > version) return c // a newer answer is already there
          const next = new Map(c.days)
          next.delete(selectedDate)
          next.set(selectedDate, { slots, version })
          while (next.size > OUTSIDE_DAY_CACHE_SIZE) next.delete(next.keys().next().value as string)
          const failedDays = new Map(c.failed)
          failedDays.delete(selectedDate)
          return { ...c, days: next, failed: failedDays }
        })
      })
      .catch((err) => {
        console.error('Failed to load selected day:', err)
        update((c) => ({ ...c, failed: new Map(c.failed).set(selectedDate, version) }))
      })
      .finally(() => inFlight.current.delete(key))
  }, [scope, inRange, fresh, failed, selectedDate, calendarVersion])

  if (inRange) return calendarSlots.filter((s) => s.date === selectedDate)
  if (fresh) return cached.slots
  return failed ? [] : null
}
