import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { AdminBoundary } from './AdminBoundary'

const Boom = () => {
  throw new Error('chunk failed')
}

describe('AdminBoundary', () => {
  it('renders its children when nothing fails', () => {
    render(<AdminBoundary><p>ok</p></AdminBoundary>)
    expect(screen.getByText('ok')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('shows a reload prompt instead of a white page when a child throws', () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined)
    const reload = vi.fn()
    vi.stubGlobal('location', { ...window.location, reload })
    render(<AdminBoundary><Boom /></AdminBoundary>)
    expect(screen.getByRole('alert')).toHaveTextContent('The administration area could not be loaded')
    fireEvent.click(screen.getByRole('button', { name: 'Reload' }))
    expect(reload).toHaveBeenCalledTimes(1)
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })
})
