import { describe, expect, it } from 'vitest'
import {
  absenceKey,
  absencesToKeys,
  defaultAbsentIdsFor,
  keysToAbsences,
  orderedWeekdays,
  weekdayIndex,
  weekdayLabel,
} from './defaultAttendanceUtils'

describe('defaultAttendanceUtils', () => {
  it('maps JS days to the backend convention (Monday = 0)', () => {
    expect(weekdayIndex(new Date(2026, 10, 2))).toBe(0) // Monday
    expect(weekdayIndex(new Date(2026, 10, 8))).toBe(6) // Sunday
  })

  it('orders weekdays from the planner week start day', () => {
    expect(orderedWeekdays(1)).toEqual([0, 1, 2, 3, 4, 5, 6])
    expect(orderedWeekdays(0)).toEqual([6, 0, 1, 2, 3, 4, 5])
    expect(orderedWeekdays(6)).toEqual([5, 6, 0, 1, 2, 3, 4])
  })

  it('rolling start (-1) begins from today', () => {
    expect(orderedWeekdays(-1, new Date(2026, 10, 4))[0]).toBe(2) // Wednesday
  })

  it('round-trips absences through keys', () => {
    const list = [
      { member_id: 3, weekday: 0, meal_type_id: 5 },
      { member_id: 4, weekday: 6, meal_type_id: 6 },
    ]
    expect(absenceKey(3, 0, 5)).toBe('3:0:5')
    expect(keysToAbsences(absencesToKeys(list))).toEqual(list)
  })

  it('finds the default absent members of a weekday and meal type', () => {
    const list = [
      { member_id: 3, weekday: 0, meal_type_id: 5 },
      { member_id: 4, weekday: 0, meal_type_id: 6 },
      { member_id: 5, weekday: 1, meal_type_id: 5 },
    ]
    expect(defaultAbsentIdsFor(list, 0, 5)).toEqual([3])
    expect(defaultAbsentIdsFor(list, 2, 5)).toEqual([])
  })

  it('labels weekdays in the given locale', () => {
    expect(weekdayLabel(0, 'en-US')).toBe('Monday')
    expect(weekdayLabel(6, 'it-IT')).toBe('domenica')
  })
})
