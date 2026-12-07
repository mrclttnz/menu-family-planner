import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { TodayView } from './TodayView'

describe('TodayView day navigation', () => {
  const base = {
    slots: [],
    members: [],
    todayStr: '2026-11-26',
    onToggleAttendance: vi.fn(),
    onAssignDish: vi.fn(),
    onRemoveDish: vi.fn(),
    onAddSlotDishNote: vi.fn(),
    onDeleteSlotDishNote: vi.fn(),
    onSetSlotDishRating: vi.fn(),
    onDeleteSlotDishRating: vi.fn(),
  }

  it('moves to previous/next day, picker date and today', () => {
    const onChange = vi.fn()
    const { rerender } = render(<TodayView {...base} selectedDate="2026-11-26" onSelectedDateChange={onChange} />)
    expect(screen.getByRole('button', { name: 'Today' })).toBeDisabled()
    fireEvent.click(screen.getByLabelText('Previous day'))
    expect(onChange).toHaveBeenLastCalledWith('2026-11-25')
    fireEvent.click(screen.getByLabelText('Next day'))
    expect(onChange).toHaveBeenLastCalledWith('2026-11-27')

    fireEvent.click(screen.getByLabelText(/^Pick a date/))
    fireEvent.click(screen.getByLabelText('Tuesday, November 3, 2026'))
    expect(onChange).toHaveBeenLastCalledWith('2026-11-03')

    rerender(<TodayView {...base} selectedDate="2026-11-03" onSelectedDateChange={onChange} />)
    expect(screen.getByText('No meals planned for this day.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Today' }))
    expect(onChange).toHaveBeenLastCalledWith('2026-11-26')
  })

  it('shows the selected date localized on the picker button, with the visible text in its name (#75)', () => {
    render(<TodayView {...base} selectedDate="2026-11-03" onSelectedDateChange={vi.fn()} />)
    const button = screen.getByRole('button', { name: 'Pick a date, selected Nov 3, 2026' })
    expect(button).toHaveTextContent('Nov 3, 2026')
    expect(screen.queryByText('2026-11-03')).not.toBeInTheDocument()
  })

  it('returns focus to the picker button after choosing a day (#75)', () => {
    render(<TodayView {...base} selectedDate="2026-11-26" onSelectedDateChange={vi.fn()} />)
    const button = screen.getByLabelText(/^Pick a date/)
    button.focus()
    fireEvent.click(button)
    fireEvent.click(screen.getByLabelText('Tuesday, November 3, 2026'))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(button).toHaveFocus()
  })

  it('shows a loading message instead of "no meals" while the day is fetched (#76)', () => {
    render(<TodayView {...base} loadingDay selectedDate="2026-11-03" onSelectedDateChange={vi.fn()} />)
    expect(screen.getByRole('status')).toHaveTextContent('Loading...')
    expect(screen.queryByText('No meals planned for this day.')).not.toBeInTheDocument()
  })
})
