import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { CompatibilityStatus } from './CompatibilityStatus'

describe('CompatibilityStatus', () => {
  it.each(['warning', 'hit', 'ok'] as const)('renders the %s state with its message and a decorative dot', (status) => {
    const { container } = render(<CompatibilityStatus status={status} message="Luca does not like this dish" />)
    const root = screen.getByTestId('compatibility-status')
    expect(root).toHaveAttribute('data-status', status)
    expect(root).toHaveTextContent('Luca does not like this dish')
    expect(container.querySelector('[aria-hidden="true"]')).not.toBeNull()
  })
})
