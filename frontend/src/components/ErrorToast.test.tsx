import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen } from '@testing-library/react'
import { ErrorToast } from './ErrorToast'
import { clearReportedError, reportError } from '../notify'

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe('failed action report (#156)', () => {
  it('shows the message of the error, keeps it in the console, and closes on request', () => {
    const log = vi.spyOn(console, 'error').mockImplementation(() => {})
    render(<ErrorToast />)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()

    act(() => reportError('Failed to delete note:', new Error('Meal slot not found.')))
    expect(screen.getByRole('alert')).toHaveTextContent('The action did not go through: Meal slot not found.')
    expect(log).toHaveBeenCalled()

    fireEvent.click(screen.getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('uses a generic message when the error has no text, hides after a while and on sign-out', () => {
    vi.useFakeTimers()
    vi.spyOn(console, 'error').mockImplementation(() => {})
    render(<ErrorToast />)
    act(() => reportError('x', 'boom'))
    expect(screen.getByRole('alert')).toHaveTextContent('The action did not go through. Try again.')
    act(() => { vi.advanceTimersByTime(10001) })
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()

    act(() => reportError('x', new Error('again')))
    act(() => clearReportedError())
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
})
