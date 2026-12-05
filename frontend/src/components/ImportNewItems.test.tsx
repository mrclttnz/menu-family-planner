import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { ImportNewItems } from './ImportNewItems'

describe('ImportNewItems', () => {
  it('renders nothing when the import created no course or source', () => {
    const { container } = render(<ImportNewItems courses={[]} sources={[]} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('lists the created courses and sources with their labels', () => {
    render(<ImportNewItems courses={['Piattino', 'Brunch']} sources={['Rivista di cucina']} />)
    expect(screen.getByText('Created during the import')).toBeInTheDocument()
    expect(screen.getByText('Courses')).toBeInTheDocument()
    expect(screen.getByText('Piattino')).toBeInTheDocument()
    expect(screen.getByText('Brunch')).toBeInTheDocument()
    expect(screen.getByText('Sources')).toBeInTheDocument()
    expect(screen.getByText('Rivista di cucina')).toBeInTheDocument()
  })

  it('omits the group that has no names', () => {
    render(<ImportNewItems courses={['Piattino']} sources={[]} />)
    expect(screen.queryByText('Sources')).not.toBeInTheDocument()
  })
})
