import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { buildMonthGrid, DatePickerModal } from './DatePickerModal'

describe('buildMonthGrid', () => {
  it('pads to full Monday-first weeks', () => {
    // November 2026 starts on a Sunday -> 6 leading blanks, 30 days
    const grid = buildMonthGrid(2026, 10)
    expect(grid.length % 7).toBe(0)
    expect(grid.slice(0, 6).every((c) => c === null)).toBe(true)
    expect(grid[6]).toBe('2026-11-01')
    expect(grid.filter(Boolean)).toHaveLength(30)
  })
})

describe('DatePickerModal', () => {
  it('selects a day and navigates months', () => {
    const onSelect = vi.fn()
    render(<DatePickerModal value="2026-11-26" todayStr="2026-11-26" onSelect={onSelect} onClose={vi.fn()} />)
    fireEvent.click(screen.getByLabelText('Next month'))
    fireEvent.click(screen.getByLabelText('Thursday, December 10, 2026'))
    expect(onSelect).toHaveBeenCalledWith('2026-12-10')
  })

  it('labels days with a localized full date, not the ISO string (#75)', () => {
    render(<DatePickerModal value="2026-11-26" todayStr="2026-11-26" onSelect={vi.fn()} onClose={vi.fn()} />)
    expect(screen.getByRole('button', { name: 'Thursday, November 26, 2026' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.queryByLabelText('2026-11-26')).not.toBeInTheDocument()
  })

  it('closes on Escape (#75)', () => {
    const onClose = vi.fn()
    render(<DatePickerModal value="2026-11-26" todayStr="2026-11-26" onSelect={vi.fn()} onClose={onClose} />)
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('focuses the selected day on open and keeps Tab inside the dialog (#75)', () => {
    render(<DatePickerModal value="2026-11-26" todayStr="2026-11-26" onSelect={vi.fn()} onClose={vi.fn()} />)
    const selected = screen.getByRole('button', { name: 'Thursday, November 26, 2026' })
    expect(selected).toHaveFocus()

    const buttons = screen.getByRole('dialog').querySelectorAll('button')
    const first = buttons[0]
    const last = buttons[buttons.length - 1]
    last.focus()
    fireEvent.keyDown(document, { key: 'Tab' })
    expect(first).toHaveFocus()
    fireEvent.keyDown(document, { key: 'Tab', shiftKey: true })
    expect(last).toHaveFocus()
  })

  it('returns focus to the button that opened it when it closes (#75)', () => {
    function Harness() {
      const [open, setOpen] = useState(false)
      return (
        <>
          <button type="button" onClick={() => setOpen(true)}>
            open picker
          </button>
          {open && (
            <DatePickerModal value="2026-11-26" todayStr="2026-11-26" onSelect={vi.fn()} onClose={() => setOpen(false)} />
          )}
        </>
      )
    }
    render(<Harness />)
    const opener = screen.getByRole('button', { name: 'open picker' })
    opener.focus()
    fireEvent.click(opener)
    expect(opener).not.toHaveFocus()
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(opener).toHaveFocus()
  })
})
