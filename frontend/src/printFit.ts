import type { MealSlot } from './types'

/**
 * Number of text lines the tallest row of the vertical print grid needs: for every day, the busiest
 * cell counts its dishes (an empty cell counts one), the attendance line and the optional slot note.
 * The print CSS (`--print-lines`, CalendarView) shrinks dish text so that the 7 rows always fit on one A4 page.
 */
export function maxPrintLines(slots: MealSlot[]): number {
  const lines = slots.map((slot) => Math.max(slot.dishes?.length ?? 0, 1) + 1 + (slot.notes ? 1 : 0))
  return Math.max(3, ...lines)
}
