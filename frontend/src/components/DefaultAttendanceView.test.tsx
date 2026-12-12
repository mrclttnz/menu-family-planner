import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { DefaultAttendanceView } from './DefaultAttendanceView'
import { api } from '../api'
import type { DefaultAttendanceData, Member } from '../types'

vi.mock('../api', () => ({
  api: { getDefaultAttendance: vi.fn(), saveDefaultAttendance: vi.fn() },
}))

const member = (id: number, name: string): Member => ({
  id, household_id: 1, name, is_child: false, is_temporary: false, has_user: false, created_at: '', updated_at: '',
})
const members = [member(1, 'Anna'), member(2, 'Luca')]

const data = (absences: DefaultAttendanceData['absences']): DefaultAttendanceData => ({
  meal_types: [
    { id: 1, code: 'lunch', name: 'Pranzo', default_sort_order: 1, is_default_active: true },
    { id: 2, code: 'dinner', name: 'Cena', default_sort_order: 2, is_default_active: true },
  ],
  absences,
})

const get = vi.mocked(api.getDefaultAttendance)
const save = vi.mocked(api.saveDefaultAttendance)

beforeEach(() => {
  vi.clearAllMocks()
})

describe('DefaultAttendanceView', () => {
  it('renders weekdays as rows and active meal types as columns, starting from the week start day', async () => {
    get.mockResolvedValue(data([]))
    render(<DefaultAttendanceView members={members} weekStartDay={0} onSaved={vi.fn()} />)

    expect(await screen.findByRole('columnheader', { name: 'Lunch' })).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: 'Dinner' })).toBeInTheDocument()
    const rows = screen.getAllByRole('row').slice(1)
    expect(rows).toHaveLength(7)
    expect(within(rows[0]).getByRole('rowheader')).toHaveTextContent('Sunday')
    expect(within(rows[1]).getByRole('rowheader')).toHaveTextContent('Monday')
    // everybody present when nothing is saved
    screen.getAllByRole('button', { name: /Anna|Luca/ }).forEach((b) => expect(b).toHaveAttribute('aria-pressed', 'true'))
  })

  it('shows saved absences, toggles them and saves the whole grid', async () => {
    get.mockResolvedValue(data([{ member_id: 2, weekday: 0, meal_type_id: 1 }]))
    const saved = data([{ member_id: 1, weekday: 0, meal_type_id: 2 }])
    save.mockResolvedValue(saved)
    const onSaved = vi.fn()
    render(<DefaultAttendanceView members={members} weekStartDay={1} onSaved={onSaved} />)

    const mondayRow = (await screen.findAllByRole('row'))[1]
    const [annaLunch, annaDinner] = within(mondayRow).getAllByRole('button', { name: /Anna/ })
    const [lucaLunch] = within(mondayRow).getAllByRole('button', { name: /Luca/ })
    expect(lucaLunch).toHaveAttribute('aria-pressed', 'false')
    expect(screen.getByRole('button', { name: 'Save default attendance' })).toBeDisabled()

    fireEvent.click(lucaLunch) // present again
    fireEvent.click(annaDinner) // absent
    expect(annaLunch).toHaveAttribute('aria-pressed', 'true')
    expect(annaDinner).toHaveAttribute('aria-pressed', 'false')

    fireEvent.click(screen.getByRole('button', { name: 'Save default attendance' }))
    await waitFor(() => expect(save).toHaveBeenCalledWith([{ member_id: 1, weekday: 0, meal_type_id: 2 }]))
    expect(onSaved).toHaveBeenCalledWith(saved)
    expect(await screen.findByRole('status')).toHaveTextContent('Default attendance saved.')
    expect(screen.getByRole('button', { name: 'Save default attendance' })).toBeDisabled()
  })

  it('shows an error and keeps the draft when saving fails', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    get.mockResolvedValue(data([]))
    save.mockRejectedValue(new Error('x'))
    render(<DefaultAttendanceView members={members} weekStartDay={1} onSaved={vi.fn()} />)
    const [first] = await screen.findAllByRole('button', { name: /Anna/ })
    fireEvent.click(first)
    fireEvent.click(screen.getByRole('button', { name: 'Save default attendance' }))
    expect(await screen.findByRole('status')).toHaveTextContent('Could not save the default attendance.')
    expect(first).toHaveAttribute('aria-pressed', 'false')
  })

  it('explains when there are no members, and when loading fails', async () => {
    get.mockResolvedValue(data([]))
    const { unmount } = render(<DefaultAttendanceView members={[]} weekStartDay={1} onSaved={vi.fn()} />)
    expect(await screen.findByText('Add the family members first in the Family section.')).toBeInTheDocument()
    unmount()

    get.mockRejectedValue(new Error('x'))
    render(<DefaultAttendanceView members={members} weekStartDay={1} onSaved={vi.fn()} />)
    expect(await screen.findByText('Could not load the default attendance.')).toBeInTheDocument()
  })
})
