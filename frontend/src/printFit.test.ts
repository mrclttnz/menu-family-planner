import { describe, expect, it } from 'vitest'
import { maxPrintLines } from './printFit'
import type { MealSlot } from './types'

const slot = (dishes: number, notes?: string): MealSlot =>
  ({
    id: 1,
    household_id: 1,
    date: '2026-12-01',
    meal_type: { id: 3 },
    sort_order: 1,
    notes,
    dishes: Array.from({ length: dishes }, (_, i) => ({ id: i })),
    attendee_count: 4,
    absent_member_ids: [],
  }) as unknown as MealSlot

describe('maxPrintLines', () => {
  it('never goes below 3 lines (typical row)', () => {
    expect(maxPrintLines([])).toBe(3)
    expect(maxPrintLines([slot(0), slot(1)])).toBe(3)
  })

  it('counts dishes plus the attendance line', () => {
    expect(maxPrintLines([slot(2), slot(4)])).toBe(5)
  })

  it('counts the slot note as one more line', () => {
    expect(maxPrintLines([slot(4, 'Ospiti a cena')])).toBe(6)
  })
})
