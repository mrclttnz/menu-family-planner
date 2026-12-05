import { describe, expect, it } from 'vitest'
import { fridgeDayLines, fridgeSlotLines, maxPrintLines } from './printFit'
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

describe('fridge lines', () => {
  it('a meal counts header, dishes (min one), attendance and note', () => {
    expect(fridgeSlotLines([], '', '')).toBe(2)
    expect(fridgeSlotLines(['Pasta', 'Insalata', 'Pane'], 'no Luca', 'Ospiti')).toBe(1 + 3 + 1 + 1)
  })

  it('long titles and notes wrap over more lines', () => {
    expect(fridgeSlotLines(['x'.repeat(18)], '', '')).toBe(2)
    expect(fridgeSlotLines(['x'.repeat(19)], '', '')).toBe(3)
    expect(fridgeSlotLines(['x'.repeat(80)], '', '')).toBe(1 + 5)
    expect(fridgeSlotLines([], '', 'n'.repeat(45))).toBe(1 + 1 + 3)
  })

  it('a day sums its meals with a floor of 3', () => {
    expect(fridgeDayLines([])).toBe(3)
    expect(fridgeDayLines([2])).toBe(3)
    expect(fridgeDayLines([4, 3])).toBe(7)
  })
})
