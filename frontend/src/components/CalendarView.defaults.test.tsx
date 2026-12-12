import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { CalendarView } from './CalendarView'
import type { MealSlot, MealType, Member } from '../types'

// S33 / #11: apply default attendance from the meal planner (week button, confirmation modal, single meal).

const lunch: MealType = { id: 1, code: 'lunch', name: 'Pranzo', default_sort_order: 1, is_default_active: true }
const brunch: MealType = { id: 9, code: 'brunch', name: 'Brunch', default_sort_order: 2, is_default_active: false }

const member = (id: number, name: string): Member => ({
  id, household_id: 1, name, is_child: false, is_temporary: false, has_user: false, created_at: '', updated_at: '',
})
const members = [member(1, 'Anna'), member(2, 'Luca')]

const slot = (id: number, date: string, mt: MealType): MealSlot => ({
  id, household_id: 1, date, meal_type: mt, sort_order: mt.default_sort_order,
  dishes: [], attendee_count: 2, absent_member_ids: [],
})

// 2026-11-23 is a Monday (backend weekday 0)
const preview = {
  has_existing_absences: true,
  rows: [
    {
      date: '2026-11-23',
      meal_type_id: 1,
      meal_type_name: 'Pranzo',
      current_absent: [{ member_id: 1, member_name: 'Anna' }],
      default_absent: [{ member_id: 2, member_name: 'Luca' }],
    },
    {
      date: '2026-11-24',
      meal_type_id: 1,
      meal_type_name: 'Pranzo',
      current_absent: [],
      default_absent: [{ member_id: 1, member_name: 'Anna' }],
    },
  ],
}

const monday = slot(1, '2026-11-23', lunch)
const mondayBrunch = slot(2, '2026-11-23', brunch)

const noop = vi.fn()
const baseProps = {
  householdName: 'Casa Rossi',
  slots: [monday, mondayBrunch],
  members,
  dishes: [],
  mealTypes: [lunch, brunch],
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
  defaultAbsences: [{ member_id: 2, weekday: 0, meal_type_id: 1 }],
}

beforeEach(() => {
  window.localStorage.setItem('menu_design_view_mode', 'compact_v')
})

describe('apply default attendance to the week', () => {
  it('applies immediately when the week has no recorded absence', async () => {
    const onPreviewDefaults = vi.fn().mockResolvedValue({ has_existing_absences: false, rows: [] })
    const onApplyDefaults = vi.fn().mockResolvedValue(undefined)
    render(<CalendarView {...baseProps} onPreviewDefaults={onPreviewDefaults} onApplyDefaults={onApplyDefaults} />)

    fireEvent.click(screen.getByRole('button', { name: 'Assign default attendance to the week' }))

    await waitFor(() => expect(onApplyDefaults).toHaveBeenCalledTimes(1))
    expect(onPreviewDefaults).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('asks for confirmation listing existing absences, and applies only after confirming', async () => {
    const existing = preview
    const onApplyDefaults = vi.fn().mockResolvedValue(undefined)
    render(
      <CalendarView {...baseProps} onPreviewDefaults={vi.fn().mockResolvedValue(existing)} onApplyDefaults={onApplyDefaults} />
    )

    fireEvent.click(screen.getByRole('button', { name: 'Assign default attendance to the week' }))
    const dialog = await screen.findByRole('dialog')
    expect(dialog).toHaveTextContent('Overwrite this week attendance?')
    const rows = within(dialog).getAllByRole('row').slice(1) // skip the visually hidden header
    expect(rows).toHaveLength(2)
    const cells = (row: HTMLElement) => within(row).getAllByRole('cell').map((c) => c.textContent)
    // one row per meal: "day - meal | recorded now | -> | after defaults"
    expect(within(rows[0]).getByRole('rowheader')).toHaveTextContent('Mon, Nov 23 - Lunch')
    expect(cells(rows[0])[0]).toBe('Anna')
    expect(cells(rows[0])[2]).toBe('Luca')
    expect(within(rows[1]).getByRole('rowheader')).toHaveTextContent('Tue, Nov 24 - Lunch')
    expect(cells(rows[1])[0]).toBe('No absences')
    expect(cells(rows[1])[2]).toBe('Anna')
    expect(onApplyDefaults).not.toHaveBeenCalled()

    fireEvent.click(screen.getByRole('button', { name: 'Overwrite' }))
    await waitFor(() => expect(onApplyDefaults).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })

  it('cancelling the confirmation changes nothing', async () => {
    const existing = preview
    const onApplyDefaults = vi.fn().mockResolvedValue(undefined)
    render(
      <CalendarView {...baseProps} onPreviewDefaults={vi.fn().mockResolvedValue(existing)} onApplyDefaults={onApplyDefaults} />
    )
    fireEvent.click(screen.getByRole('button', { name: 'Assign default attendance to the week' }))
    await screen.findByRole('dialog')
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(onApplyDefaults).not.toHaveBeenCalled()
  })

  it('applies directly when recorded absences already equal the defaults (nothing would change)', async () => {
    const onApplyDefaults = vi.fn().mockResolvedValue(undefined)
    render(
      <CalendarView
        {...baseProps}
        onPreviewDefaults={vi.fn().mockResolvedValue({ has_existing_absences: true, rows: [] })}
        onApplyDefaults={onApplyDefaults}
      />
    )
    fireEvent.click(screen.getByRole('button', { name: 'Assign default attendance to the week' }))
    await waitFor(() => expect(onApplyDefaults).toHaveBeenCalledTimes(1))
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('is a modal dialog: focuses Cancel and closes on Escape without applying', async () => {
    const existing = preview
    const onApplyDefaults = vi.fn().mockResolvedValue(undefined)
    render(
      <CalendarView {...baseProps} onPreviewDefaults={vi.fn().mockResolvedValue(existing)} onApplyDefaults={onApplyDefaults} />
    )
    fireEvent.click(screen.getByRole('button', { name: 'Assign default attendance to the week' }))
    const dialog = await screen.findByRole('dialog')
    expect(dialog).toHaveAttribute('aria-modal', 'true')
    expect(screen.getByRole('button', { name: 'Cancel' })).toHaveFocus()

    fireEvent.keyDown(document, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(onApplyDefaults).not.toHaveBeenCalled()
  })

  it('shows an error and applies nothing when the preview fails', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const onApplyDefaults = vi.fn()
    render(
      <CalendarView {...baseProps} onPreviewDefaults={vi.fn().mockRejectedValue(new Error('x'))} onApplyDefaults={onApplyDefaults} />
    )
    fireEvent.click(screen.getByRole('button', { name: 'Assign default attendance to the week' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not assign the default attendance.')
    expect(onApplyDefaults).not.toHaveBeenCalled()
  })
})

describe('apply default attendance to a single meal', () => {
  const openModalOf = (index: number) => {
    fireEvent.click(screen.getAllByTitle('All present')[index])
  }

  it('loads the defaults of that weekday and meal into the draft, without saving', () => {
    const onSaveSlotAttendance = vi.fn().mockResolvedValue(undefined)
    render(<CalendarView {...baseProps} onSaveSlotAttendance={onSaveSlotAttendance} />)
    openModalOf(0) // Monday lunch
    const luca = () => screen.getByRole('button', { name: /Luca/ })
    expect(luca().className).not.toContain('line-through')

    fireEvent.click(screen.getByRole('button', { name: 'Assign default attendance to this meal' }))
    expect(luca().className).toContain('line-through')
    expect(onSaveSlotAttendance).not.toHaveBeenCalled()

    fireEvent.click(screen.getByRole('button', { name: 'Save attendance' }))
    expect(onSaveSlotAttendance).toHaveBeenCalledWith(1, [2])
  })

  it('replaces manual draft changes with the defaults', () => {
    render(<CalendarView {...baseProps} onSaveSlotAttendance={vi.fn().mockResolvedValue(undefined)} />)
    openModalOf(0)
    fireEvent.click(screen.getByRole('button', { name: /Anna/ })) // Anna absent manually
    expect(screen.getByRole('button', { name: /Anna/ }).className).toContain('line-through')
    fireEvent.click(screen.getByRole('button', { name: 'Assign default attendance to this meal' }))
    expect(screen.getByRole('button', { name: /Anna/ }).className).not.toContain('line-through')
    expect(screen.getByRole('button', { name: /Luca/ }).className).toContain('line-through')
  })

  it('disables the button until the defaults are loaded', () => {
    render(<CalendarView {...baseProps} defaultAbsences={undefined} onSaveSlotAttendance={vi.fn()} />)
    openModalOf(0)
    expect(screen.getByRole('button', { name: 'Assign default attendance to this meal' })).toBeDisabled()
  })

  it('hides the button for meal types that are not default-active', () => {
    render(<CalendarView {...baseProps} onSaveSlotAttendance={vi.fn()} />)
    openModalOf(1) // Monday brunch
    expect(screen.queryByRole('button', { name: 'Assign default attendance to this meal' })).toBeNull()
  })
})
