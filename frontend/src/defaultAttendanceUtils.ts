import { DefaultAbsenceEntry } from './types'

// Backend weekday convention (S33): Monday = 0 ... Sunday = 6. JS Date.getDay() is Sunday = 0.
export function weekdayIndex(date: Date): number {
  return (date.getDay() + 6) % 7
}

/**
 * The seven weekdays (Monday = 0) in display order, starting from the planner's week start day.
 * `weekStartDay` uses the JS convention of the planner (0 = Sunday ... 6 = Saturday, -1 = rolling from today).
 */
export function orderedWeekdays(weekStartDay: number, today: Date = new Date()): number[] {
  const startJs = weekStartDay === -1 ? today.getDay() : weekStartDay
  return Array.from({ length: 7 }, (_, i) => (((startJs + i) % 7) + 6) % 7)
}

export function absenceKey(memberId: number, weekday: number, mealTypeId: number): string {
  return `${memberId}:${weekday}:${mealTypeId}`
}

export function absencesToKeys(absences: DefaultAbsenceEntry[]): Set<string> {
  return new Set(absences.map((a) => absenceKey(a.member_id, a.weekday, a.meal_type_id)))
}

export function keysToAbsences(keys: Set<string>): DefaultAbsenceEntry[] {
  return Array.from(keys, (k) => {
    const [member_id, weekday, meal_type_id] = k.split(':').map(Number)
    return { member_id, weekday, meal_type_id }
  })
}

/** Member ids that are absent by default for one weekday and meal type. */
export function defaultAbsentIdsFor(
  absences: DefaultAbsenceEntry[],
  weekday: number,
  mealTypeId: number
): number[] {
  return absences.filter((a) => a.weekday === weekday && a.meal_type_id === mealTypeId).map((a) => a.member_id)
}

/** Localized weekday name for a backend weekday (2026-11-02 is a Monday). */
export function weekdayLabel(weekday: number, locale: string): string {
  return new Intl.DateTimeFormat(locale, { weekday: 'long' }).format(new Date(2026, 10, 2 + weekday))
}
