import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { CalendarView } from './CalendarView'
import type { CourseType, MealSlot, MealType } from '../types'

// #134: quick create is a second step of the slot dish picker; Esc goes back to the list, a second Esc closes.

const lunch: MealType = { id: 1, code: 'lunch', name: 'Pranzo', default_sort_order: 1, is_default_active: true }
const monday: MealSlot = {
  id: 1, household_id: 1, date: '2026-11-23', meal_type: lunch, sort_order: 1,
  dishes: [], attendee_count: 0, absent_member_ids: [],
}
const courses: CourseType[] = [
  { id: 1, name: 'Primo', sort_order: 1, is_active: true, is_custom: false },
  { id: 2, name: 'Secondo', sort_order: 2, is_active: true, is_custom: false },
]

const noop = vi.fn()
const baseProps = {
  householdName: 'Casa Rossi',
  slots: [monday],
  members: [],
  dishes: [],
  courses,
  mealTypes: [lunch],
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

beforeEach(() => {
  window.localStorage.setItem('menu_design_view_mode', 'compact_v')
})

const picker = () => screen.queryByRole('dialog', { name: /Select or search for a dish|\+ New/ })

function openQuickCreate(onCreateDish: () => Promise<unknown>) {
  render(<CalendarView {...baseProps} onCreateDish={onCreateDish as never} />)
  const opener = screen.getAllByTitle('Add dish to this meal')[0]
  opener.focus()
  fireEvent.click(opener)
  fireEvent.click(screen.getByRole('button', { name: '+ New' }))
  const title = screen.getByPlaceholderText('e.g. Porcini Mushroom Risotto')
  fireEvent.change(title, { target: { value: 'Risotto' } })
  return title
}

describe('slot dish picker quick create', () => {
  it('Esc goes back to the dish list with focus on the search field, a second Esc closes the picker', async () => {
    const title = openQuickCreate(vi.fn())
    fireEvent.keyDown(title, { key: 'Escape' })

    const search = await screen.findByPlaceholderText('Select or search for a dish...')
    expect(picker()).toBeInTheDocument()
    expect(screen.queryByPlaceholderText('e.g. Porcini Mushroom Risotto')).not.toBeInTheDocument()
    await waitFor(() => expect(search).toHaveFocus())

    fireEvent.keyDown(search, { key: 'Escape' })
    expect(picker()).not.toBeInTheDocument()
  })

  it('Cancel also goes back to the list and focuses the search field', async () => {
    openQuickCreate(vi.fn())
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    const search = await screen.findByPlaceholderText('Select or search for a dish...')
    await waitFor(() => expect(search).toHaveFocus())
  })

  it('while the new dish is saving, Esc and Cancel do nothing', async () => {
    let resolve: (v: unknown) => void = () => {}
    const onCreateDish = vi.fn(() => new Promise((r) => { resolve = r }))
    const title = openQuickCreate(onCreateDish)
    fireEvent.click(screen.getByRole('button', { name: 'Assign' }))
    await waitFor(() => expect(onCreateDish).toHaveBeenCalled())

    fireEvent.keyDown(title, { key: 'Escape' })
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeDisabled()
    expect(screen.getByPlaceholderText('e.g. Porcini Mushroom Risotto')).toBeInTheDocument()

    resolve({ id: 5 })
    await waitFor(() => expect(picker()).not.toBeInTheDocument())
    // A successful save closes the picker normally: focus goes back to the opener, not to a search field
    expect(screen.getAllByTitle('Add dish to this meal')[0]).toHaveFocus()
  })
})

describe('slot dish picker quick create draft (#138)', () => {
  const pressedCourses = () =>
    within(picker()!).getAllByRole('button', { pressed: true }).map((b) => b.textContent)
  const tagInput = 'Add tag (e.g. Quick, Winter, Fish)...'

  function fillDraft() {
    const title = openQuickCreate(vi.fn())
    fireEvent.change(screen.getByPlaceholderText('Key ingredients or cooking instructions...'), { target: { value: 'Rice and mushrooms' } })
    fireEvent.change(screen.getByPlaceholderText(/^e\.g\. Toast rice well/), { target: { value: 'Use stock' } })
    // Swap the preselected first course for the second one
    const first = screen.getByRole('button', { pressed: true })
    const second = screen.getByRole('button', { pressed: false })
    fireEvent.click(second)
    fireEvent.click(first)
    const tags = screen.getByPlaceholderText(tagInput)
    fireEvent.change(tags, { target: { value: 'Autunno' } })
    fireEvent.keyDown(tags, { key: 'Enter' })
    expect(screen.getByTitle('Remove tag')).toBeInTheDocument()
    return { title, courseName: second.textContent, firstCourseName: first.textContent }
  }

  it('Esc and then "+ New" bring back title, courses, description and notes', async () => {
    const { title, courseName } = fillDraft()
    fireEvent.keyDown(title, { key: 'Escape' })
    await screen.findByPlaceholderText('Select or search for a dish...')

    fireEvent.click(screen.getByRole('button', { name: '+ New' }))
    expect(screen.getByPlaceholderText('e.g. Porcini Mushroom Risotto')).toHaveValue('Risotto')
    expect(screen.getByPlaceholderText('Key ingredients or cooking instructions...')).toHaveValue('Rice and mushrooms')
    expect(screen.getByPlaceholderText(/^e\.g\. Toast rice well/)).toHaveValue('Use stock')
    expect(pressedCourses()).toEqual([courseName])
    expect(within(picker()!).getByText('Autunno')).toBeInTheDocument()
  })

  it('"Create as new" from the search replaces only the draft title', async () => {
    fillDraft()
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    const search = await screen.findByPlaceholderText('Select or search for a dish...')
    fireEvent.change(search, { target: { value: 'Lasagne' } })

    fireEvent.click(screen.getByRole('button', { name: 'Create "Lasagne" as new dish' }))
    expect(screen.getByPlaceholderText('e.g. Porcini Mushroom Risotto')).toHaveValue('Lasagne')
    expect(screen.getByPlaceholderText('Key ingredients or cooking instructions...')).toHaveValue('Rice and mushrooms')
  })

  it('reopening the picker starts from an empty form', async () => {
    const { title, firstCourseName } = fillDraft()
    fireEvent.keyDown(title, { key: 'Escape' })
    const search = await screen.findByPlaceholderText('Select or search for a dish...')
    fireEvent.keyDown(search, { key: 'Escape' })
    expect(picker()).not.toBeInTheDocument()

    fireEvent.click(screen.getAllByTitle('Add dish to this meal')[0])
    fireEvent.click(screen.getByRole('button', { name: '+ New' }))
    expect(screen.getByPlaceholderText('e.g. Porcini Mushroom Risotto')).toHaveValue('')
    expect(screen.getByPlaceholderText('Key ingredients or cooking instructions...')).toHaveValue('')
    // A fresh form preselects the first course again (a leftover draft flag would leave none selected)
    expect(pressedCourses()).toEqual([firstCourseName])
    expect(within(picker()!).queryByText('Autunno')).not.toBeInTheDocument()
  })

  it('an empty draft title takes the search typed meanwhile', async () => {
    const title = openQuickCreate(vi.fn())
    fireEvent.change(title, { target: { value: '' } })
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    const search = await screen.findByPlaceholderText('Select or search for a dish...')
    fireEvent.change(search, { target: { value: 'Minestrone' } })
    fireEvent.click(screen.getByRole('button', { name: '+ New' }))
    expect(screen.getByPlaceholderText('e.g. Porcini Mushroom Risotto')).toHaveValue('Minestrone')
  })

  it('after a successful save the next quick create starts from an empty form', async () => {
    const onCreateDish = vi.fn().mockResolvedValue({ id: 5 })
    const title = openQuickCreate(onCreateDish)
    fireEvent.keyDown(title, { key: 'Escape' })
    await screen.findByPlaceholderText('Select or search for a dish...')
    fireEvent.click(screen.getByRole('button', { name: '+ New' }))
    fireEvent.click(screen.getByRole('button', { name: 'Assign' }))
    await waitFor(() => expect(picker()).not.toBeInTheDocument())

    fireEvent.click(screen.getAllByTitle('Add dish to this meal')[0])
    fireEvent.click(screen.getByRole('button', { name: '+ New' }))
    expect(screen.getByPlaceholderText('e.g. Porcini Mushroom Risotto')).toHaveValue('')
    expect(pressedCourses()).toHaveLength(1)
  })
})
