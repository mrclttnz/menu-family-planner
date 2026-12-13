import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { Navbar } from './Navbar'
import type { AuthUser } from '../types'

const household = { id: 1, name: 'Famiglia Rossi', created_at: '' }
const user: AuthUser = { id: 7, email: 'anna@example.com', role: 'owner', member_id: 3, is_active: true, must_change_password: false }

const renderBar = (props: Partial<Parameters<typeof Navbar>[0]> = {}) =>
  render(
    <Navbar
      household={household}
      user={user}
      userName="Anna"
      desktopOpen
      mobileOpen={false}
      onToggleDesktop={vi.fn()}
      onToggleMobile={vi.fn()}
      onGoHome={vi.fn()}
      {...props}
    />,
  )

describe('Navbar identity', () => {
  it('shows the household name and the name of the signed-in user', () => {
    renderBar()
    expect(screen.getByText('Famiglia Rossi')).toBeInTheDocument()
    expect(screen.getByText('Anna')).toBeInTheDocument()
    expect(screen.getByTitle('anna@example.com (Owner)')).toBeInTheDocument()
  })

  it('falls back to the start of the email until the members are loaded', () => {
    renderBar({ userName: null })
    expect(screen.getByText('anna')).toBeInTheDocument()
  })

  it('shows no user when nobody is known', () => {
    renderBar({ user: null, userName: null })
    expect(screen.queryByText('Anna')).not.toBeInTheDocument()
  })
})

describe('Navbar (#179)', () => {
  it('holds no navigation links: only the panel toggles and the brand', () => {
    const { container } = renderBar()
    expect(container.querySelector('nav')).toBeNull()
    expect(screen.getAllByRole('button').map((b) => b.getAttribute('aria-label') ?? b.textContent)).toEqual([
      'Open menu',
      'Hide navigation panel',
      'Menu Design',
    ])
  })

  it('the hamburger toggles the mobile overlay and reports its state', () => {
    const onToggleMobile = vi.fn()
    renderBar({ onToggleMobile, mobileOpen: true })
    const burger = screen.getByRole('button', { name: 'Open menu' })
    expect(burger).toHaveAttribute('aria-expanded', 'true')
    expect(burger).toHaveAttribute('aria-controls', 'side-nav')
    fireEvent.click(burger)
    expect(onToggleMobile).toHaveBeenCalledTimes(1)
  })

  it('the desktop toggle names its action by the panel state', () => {
    const onToggleDesktop = vi.fn()
    renderBar({ onToggleDesktop, desktopOpen: false })
    fireEvent.click(screen.getByRole('button', { name: 'Show navigation panel' }))
    expect(onToggleDesktop).toHaveBeenCalledTimes(1)
  })

  it('the desktop toggle announces its keyboard shortcut', () => {
    renderBar()
    const toggle = screen.getByRole('button', { name: 'Hide navigation panel' })
    expect(toggle).toHaveAttribute('aria-keyshortcuts', 'Control+B Meta+B')
    expect(toggle.title).toMatch(/\((Ctrl|Cmd)\+B\)$/)
  })

  it('is hidden from print', () => {
    const { container } = renderBar()
    expect(container.querySelector('header')).toHaveClass('print:hidden')
  })

  it('the brand goes home', () => {
    const onGoHome = vi.fn()
    renderBar({ onGoHome })
    fireEvent.click(screen.getByRole('button', { name: 'Menu Design' }))
    expect(onGoHome).toHaveBeenCalledTimes(1)
  })
})
