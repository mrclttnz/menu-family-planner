import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen } from '@testing-library/react'
import { CalendarView } from './CalendarView'
import type { MealSlot, MealType, Member } from '../types'

// Characterization of the weekly print output (S21 / issue #22) before the S32 refactor.
// The print markup lives in the same component as the screen views and is hidden via CSS classes,
// so these tests assert on what is in the DOM and on the generated @page CSS, not on the print preview.

const lunch: MealType = { id: 1, code: 'lunch', name: 'Pranzo', default_sort_order: 1, is_default_active: true }
const dinner: MealType = { id: 2, code: 'dinner', name: 'Cena', default_sort_order: 2, is_default_active: true }

const member = (id: number, name: string): Member => ({
  id, household_id: 1, name, is_child: false, is_temporary: false, has_user: false, created_at: '', updated_at: '',
})
const members = [member(1, 'Anna'), member(2, 'Luca'), member(3, 'Sara')]

const compat = { status: 'ok' as const, severity: 'info' as const, message: '', attendee_count: 3, is_conflict: false }

const slot = (id: number, date: string, mt: MealType, extra: Partial<MealSlot> = {}): MealSlot => ({
  id, household_id: 1, date, meal_type: mt, sort_order: mt.default_sort_order,
  dishes: [], attendee_count: 3, absent_member_ids: [], ...extra,
})

const slots: MealSlot[] = [
  slot(1, '2026-11-23', lunch, {
    notes: 'Ospiti a cena',
    dishes: [
      { id: 11, dish_id: 1, dish_title: 'Pasta al pomodoro', sort_order: 1, compatibility: compat },
      { id: 12, dish_id: 2, dish_title: 'Insalata', sort_order: 2, assigned_member_ids: [1, 3], compatibility: compat },
    ],
  }),
  slot(2, '2026-11-23', dinner, { absent_member_ids: [2] }),
  slot(3, '2026-11-24', lunch, { absent_member_ids: [1, 2] }),
  slot(4, '2026-11-25', lunch, { absent_member_ids: [1, 2, 3] }),
  slot(5, '2026-11-26', lunch, {
    dishes: [{ id: 13, dish_id: 3, dish_title: 'X'.repeat(120), sort_order: 1, compatibility: compat }],
  }),
]

const noop = vi.fn()
const baseProps = {
  householdName: 'Casa Rossi',
  slots,
  members,
  dishes: [],
  mealTypes: [lunch, dinner],
  startDate: '2026-11-23',
  endDate: '2026-11-29',
  weekStartDay: 1,
  onChangeWeekStartDay: noop,
  onResetToCurrentWeek: noop,
  onDateRangeChange: noop,
  onAddCustomSlot: noop,
  onDeleteSlot: noop,
  onAssignDish: noop,
  onRemoveDish: noop,
  onAddSlotDishNote: noop,
  onDeleteSlotDishNote: noop,
  onSetSlotDishRating: vi.fn().mockResolvedValue(undefined),
  onDeleteSlotDishRating: vi.fn().mockResolvedValue(undefined),
}

const css = (container: HTMLElement) =>
  Array.from(container.querySelectorAll('style')).map((s) => s.textContent).join('\n')

const fridge = (container: HTMLElement) =>
  container.querySelector('.grid-cols-4.grid-rows-2') as HTMLElement

const originalPrint = window.print
beforeEach(() => {
  window.localStorage.setItem('menu_design_view_mode', 'compact_v')
})
afterEach(() => {
  window.print = originalPrint
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe('print header', () => {
  it('shows the title, household and week range (always in the DOM, hidden on screen)', () => {
    const { container } = render(<CalendarView {...baseProps} />)
    const header = container.querySelector('.hidden.print\\:flex') as HTMLElement
    expect(header).toHaveTextContent('Weekly Menu • Casa Rossi')
    expect(header).toHaveTextContent('2026-11-23')
    expect(header).toHaveTextContent('2026-11-29')
  })

  it('omits the household suffix when there is no name', () => {
    const { container } = render(<CalendarView {...baseProps} householdName={undefined} />)
    const header = container.querySelector('.hidden.print\\:flex') as HTMLElement
    expect(header.querySelector('h1')?.textContent).toBe('Weekly Menu')
  })

  it.each([
    ['compact_v', 'Vertical'],
    ['compact_h', 'Horizontal'],
    ['detailed', 'Detailed'],
  ])('badge reflects the %s view', (mode, label) => {
    window.localStorage.setItem('menu_design_view_mode', mode)
    const { container } = render(<CalendarView {...baseProps} />)
    const badge = container.querySelector('.hidden.print\\:flex span.inline-block') as HTMLElement
    expect(badge.textContent?.toLowerCase()).toContain(label.toLowerCase())
  })
})

describe('@page CSS and font scale', () => {
  it('defaults to A4 portrait, 285mm page box and the "large" scale in the vertical view', () => {
    const { container } = render(<CalendarView {...baseProps} />)
    expect(css(container)).toMatch(/size: A4 portrait/)
    expect(css(container)).toMatch(/height: 285mm !important/)
    const box = container.querySelector('.print-page-box') as HTMLElement
    expect(box).toHaveClass('print-scale-large', 'print-fit-v')
  })

  it('the horizontal view prints in A4 landscape (198mm) without the vertical fit class', () => {
    window.localStorage.setItem('menu_design_view_mode', 'compact_h')
    const { container } = render(<CalendarView {...baseProps} />)
    expect(css(container)).toMatch(/size: A4 landscape/)
    expect(css(container)).toMatch(/height: 198mm !important/)
    expect(container.querySelector('.print-page-box')).not.toHaveClass('print-fit-v')
  })

  it('--print-lines follows the busiest cell of the week (2 dishes + attendance + note = 4, min 3)', () => {
    const { container } = render(<CalendarView {...baseProps} />)
    expect((container.querySelector('.print-page-box') as HTMLElement).style.getPropertyValue('--print-lines')).toBe('4')
  })

  it('a long dish title is truncated on one line in the vertical grid, so it counts as one line (#79)', () => {
    // maxPrintLines counts one line per dish: valid only while the vertical cell never wraps a title.
    const { container } = render(<CalendarView {...baseProps} />)
    const longTitle = Array.from(container.querySelectorAll('.print-fit-v table .print-dish-title')).find((el) =>
      el.textContent?.includes('X'.repeat(120))
    )
    expect(longTitle).toBeDefined()
    expect(longTitle).toHaveClass('truncate')
    expect(longTitle?.parentElement).toHaveClass('truncate')
    expect(longTitle?.className).not.toMatch(/print:whitespace-normal|print:break|print:line-clamp/)
    // The slot note is counted as one line too: its container truncates as well
    const note = Array.from(container.querySelectorAll('.print-fit-v table span')).find(
      (el) => el.textContent === 'Ospiti a cena'
    )
    expect(note).toBeDefined()
    expect(note?.closest('.truncate')).not.toBeNull()
  })

  it('names the vertical fit constants as CSS variables (#79)', () => {
    const { container } = render(<CalendarView {...baseProps} />)
    const styles = css(container)
    expect(styles).toMatch(/--print-v-chrome: 110px;/)
    expect(styles).toMatch(/100cqh - var\(--print-v-chrome\)/)
  })

  it('defines the three text scales', () => {
    const { container } = render(<CalendarView {...baseProps} />)
    for (const s of ['normal', 'large', 'xlarge']) expect(css(container)).toContain(`.print-scale-${s}`)
  })
})

describe('print modal', () => {
  const open = () => {
    const utils = render(<CalendarView {...baseProps} />)
    fireEvent.click(screen.getByTitle('Print or export weekly menu to PDF'))
    return utils
  }

  it('opens from the toolbar and closes with Cancel', () => {
    open()
    expect(screen.getByText('Print Weekly Menu')).toBeInTheDocument()
    fireEvent.click(screen.getByText('Cancel'))
    expect(screen.queryByText('Print Weekly Menu')).not.toBeInTheDocument()
  })

  it('text size buttons switch the scale class', () => {
    const { container } = open()
    fireEvent.click(screen.getByText('Extra Large'))
    expect(container.querySelector('.print-page-box')).toHaveClass('print-scale-xlarge')
    fireEvent.click(screen.getByText('Normal'))
    expect(container.querySelector('.print-page-box')).toHaveClass('print-scale-normal')
  })

  it('choosing the fridge layout switches to landscape and drops the vertical fit', () => {
    const { container } = open()
    fireEvent.click(screen.getByText('Fridge Planner'))
    expect(css(container)).toMatch(/size: A4 landscape/)
    expect(container.querySelector('.print-page-box')).not.toHaveClass('print-fit-v')
  })

  it('confirming closes the modal and calls window.print after 150 ms', () => {
    vi.useFakeTimers()
    const print = vi.fn()
    window.print = print
    open()
    fireEvent.click(screen.getByText('Print / Save as PDF'))
    expect(screen.queryByText('Print Weekly Menu')).not.toBeInTheDocument()
    expect(print).not.toHaveBeenCalled()
    act(() => { vi.advanceTimersByTime(150) })
    expect(print).toHaveBeenCalledTimes(1)
  })
})

describe('fridge planner data shaping', () => {
  it('renders 7 day boxes plus the notes box with a ruled handwriting area', () => {
    const { container } = render(<CalendarView {...baseProps} />)
    const grid = fridge(container)
    expect(grid.children).toHaveLength(8)
    const notesBox = grid.children[7] as HTMLElement
    expect(notesBox).toHaveTextContent('Notes & Reminders')
    expect(notesBox.querySelector('.print-writing-lines')).not.toBeNull()
  })

  it('titles each day with weekday and "day month" in the active locale', () => {
    const { container } = render(<CalendarView {...baseProps} />)
    const first = fridge(container).children[0] as HTMLElement
    expect(first).toHaveTextContent('Monday')
    expect(first).toHaveTextContent('23 Nov')
    expect(fridge(container).children[6]).toHaveTextContent('29 Nov')
  })

  it('lists dishes with a bullet, assigned members and the slot note', () => {
    const { container } = render(<CalendarView {...baseProps} />)
    const monday = fridge(container).children[0] as HTMLElement
    expect(monday).toHaveTextContent('• Pasta al pomodoro')
    expect(monday).toHaveTextContent('• Insalata')
    expect(monday).toHaveTextContent('(Anna, Sara)')
    expect(monday).toHaveTextContent('Ospiti a cena')
  })

  it('orders meals by default_sort_order and shows a dash for a slot without dishes', () => {
    const { container } = render(<CalendarView {...baseProps} />)
    const monday = fridge(container).children[0] as HTMLElement
    const text = monday.textContent ?? ''
    expect(text.indexOf('Lunch')).toBeGreaterThan(-1)
    expect(text.indexOf('Lunch')).toBeLessThan(text.indexOf('Dinner'))
    expect(Array.from(monday.querySelectorAll('.print-meta-text')).some((n) => n.textContent === '-')).toBe(true)
  })

  it('summarizes attendance: no X / only X / nobody, and nothing when everyone is present', () => {
    const { container } = render(<CalendarView {...baseProps} />)
    const days = Array.from(fridge(container).children) as HTMLElement[]
    expect(days[0]).toHaveTextContent('no Luca') // dinner: 1 absent of 3
    expect(days[1]).toHaveTextContent('only Sara') // 2 absent, 1 present
    expect(days[2]).toHaveTextContent('Nobody present') // all absent
    // Monday lunch has everyone present: only the dinner line is present
    expect(days[0].textContent?.match(/no Luca/g)).toHaveLength(1)
  })

  it('days without slots only show the header, and long titles are kept whole', () => {
    const { container } = render(<CalendarView {...baseProps} />)
    const days = Array.from(fridge(container).children) as HTMLElement[]
    expect(days[5]).not.toHaveTextContent('Lunch') // 2026-11-28 has no slot
    expect(days[3]).toHaveTextContent('X'.repeat(120))
  })

  it('only meal types that have at least one slot in the week are rendered', () => {
    const { container } = render(
      <CalendarView {...baseProps} slots={slots.filter((s) => s.meal_type.id === 1)} />,
    )
    expect(fridge(container)).not.toHaveTextContent('Dinner')
  })
})

describe('S32: fridge fit and ink saver', () => {
  it('each day box carries its own line and meal counts for the CSS fit', () => {
    const { container } = render(<CalendarView {...baseProps} />)
    const [monday, tuesday, , thursday, , saturday] = Array.from(fridge(container).children) as HTMLElement[]
    // Monday: lunch (header + 1 + 2 lines for "Insalata (Anna, Sara)" + note = 5) + dinner (header + empty + "no Luca" = 3)
    expect(monday.style.getPropertyValue('--print-box-lines')).toBe('8')
    expect(monday.style.getPropertyValue('--print-box-meals')).toBe('2')
    // Tuesday: lunch with 2 absent = header + empty + attendance = 3
    expect(tuesday.style.getPropertyValue('--print-box-lines')).toBe('3')
    // Thursday: one 120 character title wraps over 7 lines at 18 characters per line, plus the header
    expect(thursday.style.getPropertyValue('--print-box-lines')).toBe('8')
    // Saturday has no slot: floor of 3 lines, 0 meals
    expect(saturday.style.getPropertyValue('--print-box-lines')).toBe('3')
    expect(saturday.style.getPropertyValue('--print-box-meals')).toBe('0')
  })

  it('every meal is a card', () => {
    const { container } = render(<CalendarView {...baseProps} />)
    expect((fridge(container).children[0] as HTMLElement).querySelectorAll('.print-meal-card')).toHaveLength(2)
  })

  it('enables the fridge fit only for the fridge layout', () => {
    const { container } = render(<CalendarView {...baseProps} />)
    const box = container.querySelector('.print-page-box') as HTMLElement
    expect(box).not.toHaveClass('print-fit-f')
    fireEvent.click(screen.getByTitle('Print or export weekly menu to PDF'))
    fireEvent.click(screen.getByText('Fridge Planner'))
    expect(box).toHaveClass('print-fit-f')
  })

  it('the ink saver option toggles the print-mono class and is off by default', () => {
    const { container } = render(<CalendarView {...baseProps} />)
    const box = container.querySelector('.print-page-box') as HTMLElement
    expect(box).not.toHaveClass('print-mono')
    fireEvent.click(screen.getByTitle('Print or export weekly menu to PDF'))
    fireEvent.click(screen.getByLabelText(/Ink saver/))
    expect(box).toHaveClass('print-mono')
    fireEvent.click(screen.getByLabelText(/Ink saver/))
    expect(box).not.toHaveClass('print-mono')
  })

  it('the monochrome rules forbid colors and fills in print', () => {
    const { container } = render(<CalendarView {...baseProps} />)
    expect(css(container)).toMatch(/\.print-mono, \.print-mono \* \{[^}]*color: #000 !important[^}]*background-color: #fff !important/)
  })
})
