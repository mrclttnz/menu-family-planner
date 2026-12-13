import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { LanguageSelector, SUPPORTED_LANGUAGES, currentLanguage } from './LanguageSelector'

describe('LanguageSelector (#179)', () => {
  it('renders nothing while closed', () => {
    render(<LanguageSelector isOpen={false} onClose={vi.fn()} />)
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('lists every supported language by its own name and marks the current one', () => {
    render(<LanguageSelector isOpen onClose={vi.fn()} />)
    const buttons = screen.getAllByRole('button', { pressed: undefined }).filter((b) => b.hasAttribute('lang'))
    expect(buttons.map((b) => b.textContent)).toEqual(SUPPORTED_LANGUAGES.map((l) => l.label))
    expect(screen.getByRole('button', { name: 'English' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'Italiano' })).toHaveAttribute('aria-pressed', 'false')
  })

  it('closes with Esc, the close button and a click outside', () => {
    const onClose = vi.fn()
    const { baseElement } = render(<LanguageSelector isOpen onClose={onClose} />)
    fireEvent.keyDown(document, { key: 'Escape' })
    fireEvent.click(screen.getByRole('button', { name: 'Close' }))
    fireEvent.mouseDown(baseElement.querySelector('.fixed')!)
    expect(onClose).toHaveBeenCalledTimes(3)
  })

  it('falls back to the first language for an unsupported one', () => {
    expect(currentLanguage('fr-FR').code).toBe('it')
    expect(currentLanguage('en-GB').code).toBe('en')
    expect(currentLanguage(undefined).code).toBe('it')
  })
})
