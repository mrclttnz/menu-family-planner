import type { MealSlot } from './types'

/**
 * Number of text lines the tallest row of the vertical print grid needs: for every day, the busiest
 * cell counts its dishes (an empty cell counts one), the attendance line and the optional slot note.
 * The print CSS (`--print-lines`, CalendarView) shrinks dish text so that the 7 rows always fit on one A4 page.
 * One line per dish is exact, not optimistic: in the vertical grid a dish title (and the slot note) is
 * `truncate`d on a single line, never wrapped (#79, pinned by CalendarView.print.test.tsx). If cells ever wrap
 * titles, count wrapped lines here as the fridge planner does (`fridgeSlotLines`).
 */
export function maxPrintLines(slots: MealSlot[]): number {
  const lines = slots.map((slot) => Math.max(slot.dishes?.length ?? 0, 1) + 1 + (slot.notes ? 1 : 0))
  return Math.max(3, ...lines)
}

// Conservative characters per line in a fridge planner box at the largest text size: dishes (bullet and
// indent included) and the shorter meta lines. Text wraps, so a long title costs more than one line.
const FRIDGE_DISH_CHARS = 18
const FRIDGE_META_CHARS = 22

const wrapped = (text: string, chars: number) => Math.max(1, Math.ceil(text.length / chars))

/**
 * Text lines one meal needs in a fridge planner box: header, dishes (an empty meal counts one, a long
 * title wraps over several lines), attendance summary and slot note (empty text = no line).
 */
export function fridgeSlotLines(dishLines: string[], attendanceText: string, note: string): number {
  const dishes = dishLines.length === 0 ? 1 : dishLines.reduce((sum, d) => sum + wrapped(d, FRIDGE_DISH_CHARS), 0)
  return 1 + dishes + (attendanceText ? wrapped(attendanceText, FRIDGE_META_CHARS) : 0) + (note ? wrapped(note, FRIDGE_META_CHARS) : 0)
}

/** Total lines of a fridge planner day box (minimum 3, so an almost empty day does not blow up the text). */
export function fridgeDayLines(slotLines: number[]): number {
  return Math.max(3, slotLines.reduce((sum, n) => sum + n, 0))
}
