import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, within } from '@testing-library/react'
import i18n from '../i18n'
import { SideNav } from './SideNav'
import type { AuthUser } from '../types'

const user: AuthUser = { id: 7, email: 'anna@example.com', role: 'owner', member_id: 3, is_active: true, must_change_password: false }

const renderNav = (props: Partial<Parameters<typeof SideNav>[0]> = {}) => {
  const fns = { onSelectSection: vi.fn(), onCloseMobile: vi.fn(), onLogout: vi.fn(), onChangePassword: vi.fn() }
  const view = render(
    <SideNav activeSection="calendar" desktopOpen mobileOpen={false} user={user} userName="Anna" {...fns} {...props} />,
  )
  return { ...view, ...fns }
}

describe('SideNav groups (#179)', () => {
  it('lists the entries in Views, Configuration and Settings, with sign out apart', () => {
    renderNav()
    const group = (name: string) => within(screen.getByRole('region', { name }))
    expect(group('Views').getAllByRole('button').map((b) => b.textContent)).toEqual(["Today's Table", 'Meal Plan'])
    expect(group('Configuration').getAllByRole('button').map((b) => b.textContent)).toEqual([
      'Recipe Catalog',
      'Family Members',
      'Default Attendance',
    ])
    expect(group('Settings').getAllByRole('button').map((b) => b.textContent)).toEqual([
      'Theme',
      'LanguageEnglish',
      'Change Password',
    ])
    expect(screen.getByRole('button', { name: 'Log Out' })).toBeInTheDocument()
  })

  it('marks the active section with aria-current', () => {
    renderNav({ activeSection: 'members' })
    const current = document.querySelectorAll('[aria-current="page"]')
    expect(current).toHaveLength(1)
    expect(current[0]).toHaveTextContent('Family Members')
  })

  it('selecting an entry navigates and closes the mobile overlay', () => {
    const { onSelectSection, onCloseMobile } = renderNav()
    fireEvent.click(screen.getByRole('button', { name: 'Recipe Catalog' }))
    expect(onSelectSection).toHaveBeenCalledWith('dishes')
    expect(onCloseMobile).toHaveBeenCalled()
  })

  it('change password and log out call their handlers', () => {
    const { onChangePassword, onLogout } = renderNav()
    fireEvent.click(screen.getByRole('button', { name: 'Change Password' }))
    fireEvent.click(screen.getByRole('button', { name: 'Log Out' }))
    expect(onChangePassword).toHaveBeenCalledTimes(1)
    expect(onLogout).toHaveBeenCalledTimes(1)
  })

  it('log out closes the mobile overlay, so it is not still open after the next login', () => {
    const { onCloseMobile } = renderNav({ mobileOpen: true })
    fireEvent.click(screen.getByRole('button', { name: 'Log Out' }))
    expect(onCloseMobile).toHaveBeenCalledTimes(1)
  })

  it('theme opens the theme dialog and closes the overlay', () => {
    const { onCloseMobile } = renderNav()
    fireEvent.click(screen.getByRole('button', { name: 'Theme' }))
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(onCloseMobile).toHaveBeenCalled()
  })

  it('the language row shows the current language and opens the picker, which closes the overlay', () => {
    const { onCloseMobile } = renderNav()
    fireEvent.click(screen.getByRole('button', { name: /^Language/ }))
    expect(screen.getByRole('dialog', { name: 'Select language' })).toBeInTheDocument()
    expect(onCloseMobile).toHaveBeenCalled()
  })

  it('picking a language changes it, remembers the choice and closes the picker', async () => {
    renderNav()
    fireEvent.click(screen.getByRole('button', { name: /^Language/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Italiano' }))
    expect(localStorage.getItem('menu_design_language')).toBe('it')
    expect(screen.queryByRole('dialog', { name: 'Select language' })).not.toBeInTheDocument()
    expect(await screen.findByRole('button', { name: /^Lingua/ })).toHaveTextContent('Italiano')
    await i18n.changeLanguage('en')
  })
})

describe('SideNav overlay (#179)', () => {
  it('is a modal dialog while open on mobile, with a backdrop that closes it', () => {
    const { onCloseMobile } = renderNav({ mobileOpen: true })
    expect(screen.getByRole('dialog', { name: 'Main navigation' })).toHaveAttribute('aria-modal', 'true')
    fireEvent.click(screen.getByTestId('side-nav-backdrop'))
    expect(onCloseMobile).toHaveBeenCalledTimes(1)
  })

  it('closes with Esc, keeps focus inside and locks the page scroll', () => {
    const { onCloseMobile, unmount } = renderNav({ mobileOpen: true })
    expect(screen.getByRole('dialog').contains(document.activeElement)).toBe(true)
    expect(document.body.style.overflow).toBe('hidden')
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(onCloseMobile).toHaveBeenCalledTimes(1)
    unmount()
    expect(document.body.style.overflow).toBe('')
  })

  it('has no dialog role and no backdrop while closed', () => {
    renderNav()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.queryByTestId('side-nav-backdrop')).not.toBeInTheDocument()
  })

  it('is hidden from print and collapses on desktop when closed', () => {
    const { container } = renderNav({ desktopOpen: false })
    const aside = container.querySelector('aside')!
    expect(aside).toHaveClass('print:hidden', 'md:hidden')
  })
})
