import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { PasswordInput } from './PasswordInput'

describe('PasswordInput', () => {
  it('hides the text by default and toggles it with the eye button', () => {
    render(<PasswordInput aria-label="pwd" defaultValue="segreto123" />)
    const input = screen.getByLabelText('pwd') as HTMLInputElement
    expect(input.type).toBe('password')
    const button = screen.getByRole('button', { name: 'Show password' })
    expect(button).toHaveAttribute('aria-pressed', 'false')

    fireEvent.click(button)
    expect(input.type).toBe('text')
    expect(input.value).toBe('segreto123')
    expect(screen.getByRole('button', { name: 'Hide password' })).toHaveAttribute('aria-pressed', 'true')

    fireEvent.click(screen.getByRole('button', { name: 'Hide password' }))
    expect(input.type).toBe('password')
  })

  it('keeps the state of each field separate and does not submit the form', () => {
    render(
      <form onSubmit={() => { throw new Error('submitted') }}>
        <PasswordInput aria-label="a" />
        <PasswordInput aria-label="b" />
      </form>,
    )
    fireEvent.click(screen.getAllByRole('button', { name: 'Show password' })[0])
    expect((screen.getByLabelText('a') as HTMLInputElement).type).toBe('text')
    expect((screen.getByLabelText('b') as HTMLInputElement).type).toBe('password')
  })
})
