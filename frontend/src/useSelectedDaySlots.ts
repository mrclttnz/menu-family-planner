import { useEffect, useRef, useState } from 'react'
import type { MealSlot } from './types'

/** Days outside the loaded week kept in memory; the one fetched longest ago is dropped first (#76). */
export const OUTSIDE_DAY_CACHE_SIZE = 31

interface CachedDay {
  slots: MealSlot[]
  version: number
}

interface Options {
  /** False until the user is signed in: nothing is fetched. */
  enabled: boolean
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
 * slots or stale ones. A late answer for a day that is no longer selected is cached but not shown.
 * An answer fetched before a version bump is stored with its old version, so it is treated as stale.
 */
export function useSelectedDaySlots({
  enabled,
  selectedDate,
  startDate,
  endDate,
  calendarSlots,
  calendarVersion,
  fetchDay,
}: Options): MealSlot[] | null {
  const inRange = selectedDate >= startDate && selectedDate <= endDate
  const [cache, setCache] = useState<ReadonlyMap<string, CachedDay>>(() => new Map())
  const fetchRef = useRef(fetchDay)
  useEffect(() => {
    fetchRef.current = fetchDay
  }, [fetchDay])

  const cached = cache.get(selectedDate)
  const fresh = cached !== undefined && cached.version === calendarVersion

  useEffect(() => {
    if (!enabled || inRange || fresh) return
    const version = calendarVersion
    fetchRef
      .current(selectedDate)
      .then((slots) => {
        // Cached even if the user has moved on (an answer for another day is never shown: the cache is keyed
        // by date), so going back to this day needs no new request.
        setCache((prev) => {
          const days = new Map(prev)
          days.delete(selectedDate)
          days.set(selectedDate, { slots, version })
          while (days.size > OUTSIDE_DAY_CACHE_SIZE) days.delete(days.keys().next().value as string)
          return days
        })
      })
      .catch((err) => console.error('Failed to load selected day:', err))
  }, [enabled, inRange, fresh, selectedDate, calendarVersion])

  if (inRange) return calendarSlots.filter((s) => s.date === selectedDate)
  return fresh ? cached.slots : null
}
