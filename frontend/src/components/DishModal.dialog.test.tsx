import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { DishModal } from './DishModal'
import type { Dish } from '../types'

const dish = {
  id: 1,
  household_id: 1,
  title: 'Lasagna',
  status: { id: 1, code: 'OK', name: 'OK', color: '#16a34a' },
  courses: [{ id: 1, name: 'Primo' }],
  tags: [{ id: 1, name: 'forno', color: '#2563eb' }],
  source: {},
  preferences: [],
  created_at: '2026-01-01',
  updated_at: '2026-01-01',
} as unknown as Dish

const renderModal = (onClose = vi.fn()) => {
  render(
    <DishModal
      isOpen
      onClose={onClose}
      dish={dish}
      courses={[{ id: 1, name: 'Primo' } as never]}
      statuses={[{ id: 1, code: 'OK', name: 'OK', color: '#16a34a' } as never]}
      dishes={[dish]}
      onSave={vi.fn()}
    />,
  )
  return onClose
}

// #127: the tag color picker opens over the dish modal; Esc must close only the picker.
describe('DishModal with the tag color picker over it', () => {
  it('Esc closes only the picker and gives focus back to its opener, a second Esc closes the dish modal', () => {
    const onClose = renderModal()
    const dishDialog = screen.getByRole('dialog')
    const opener = screen.getByTitle('Change color')
    opener.focus()
    fireEvent.click(opener)

    const dialogs = screen.getAllByRole('dialog')
    expect(dialogs).toHaveLength(2)
    const picker = dialogs.find((d) => d !== dishDialog)!
    // Portaled: a sibling of the dish modal, not inside it.
    expect(dishDialog.contains(picker)).toBe(false)
    expect(picker.contains(document.activeElement)).toBe(true)

    fireEvent.keyDown(document, { key: 'Escape' })
    expect(screen.getAllByRole('dialog')).toEqual([dishDialog])
    expect(onClose).not.toHaveBeenCalled()
    expect(opener).toHaveFocus()

    fireEvent.keyDown(document, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('moves focus into the dish modal on open', () => {
    renderModal()
    expect(screen.getByRole('dialog').contains(document.activeElement)).toBe(true)
  })
})
