import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { Navbar } from './Navbar'
import type { AuthUser } from '../types'

const household = { id: 1, name: 'Famiglia Rossi', created_at: '' }
const user: AuthUser = { id: 7, email: 'anna@example.com', role: 'owner', member_id: 3, is_active: true, must_change_password: false }

const renderBar = (props: Partial<Parameters<typeof Navbar>[0]> = {}) =>
  render(<Navbar household={household} user={user} userName="Anna" activeTab="today" onSelectTab={vi.fn()} onLogout={vi.fn()} onChangePassword={vi.fn()} {...props} />)

describe('Navbar identity', () => {
  it('shows the household name and the name of the signed-in user', () => {
    renderBar()
    expect(screen.getAllByText('Famiglia Rossi').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Anna').length).toBeGreaterThan(0)
    expect(screen.getAllByTitle('anna@example.com (Owner)').length).toBeGreaterThan(0)
  })

  it('falls back to the start of the email until the members are loaded', () => {
    renderBar({ userName: null })
    expect(screen.getAllByText('anna').length).toBeGreaterThan(0)
  })

  it('shows no user when nobody is known', () => {
    renderBar({ user: null, userName: null })
    expect(screen.queryByText('Anna')).not.toBeInTheDocument()
  })
})

describe('Navbar mobile tabs (#157)', () => {
  it('lists all five tabs in one row that scrolls sideways instead of clipping', () => {
    const { container } = renderBar({ activeTab: 'calendar' })
    const mobile = container.querySelectorAll('nav')[1]
    expect(mobile).toHaveClass('overflow-x-auto')
    const labels = Array.from(mobile.querySelectorAll('button')).map((b) => b.textContent)
    expect(labels).toEqual(['Today\'s Table', 'Meal Plan', 'Recipe Catalog', 'Family', 'Default Attendance'])
    expect(mobile.querySelector('[aria-current="page"]')).toHaveTextContent('Meal Plan')
    for (const b of mobile.querySelectorAll('button')) expect(b).toHaveClass('flex-shrink-0')
  })
})
