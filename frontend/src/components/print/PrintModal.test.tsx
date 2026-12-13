import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import i18n from '../../i18n'
import { PrintModal } from './PrintModal'

const renderModal = () =>
  render(
    <PrintModal
      viewMode="compact_h"
      printLayout="fridge"
      setPrintLayout={vi.fn()}
      printFontSize="normal"
      setPrintFontSize={vi.fn()}
      printMono={false}
      setPrintMono={vi.fn()}
      onClose={vi.fn()}
      onConfirm={vi.fn()}
    />,
  )

// Issue #175: the option rows must wrap as whole blocks instead of cutting the format label or
// breaking the title on several lines. jsdom does no layout, so we check labels and wrap classes.
describe.each(['en', 'it'])('PrintModal option rows (%s)', (lang) => {
  it('shows every label in full and lets the row wrap', async () => {
    await i18n.changeLanguage(lang)
    renderModal()
    const fridgeTitle = screen.getByText(i18n.t('calendar.print_layout_fridge'))
    expect(fridgeTitle).toHaveClass('whitespace-nowrap')
    expect(screen.getByText(i18n.t('calendar.print_badge_recommended'))).toBeInTheDocument()
    // Fridge row always shows the landscape label; the current view (horizontal) shows it too.
    expect(screen.getAllByText(i18n.t('calendar.print_orientation_landscape'))).toHaveLength(2)
    for (const label of screen.getAllByText(i18n.t('calendar.print_orientation_landscape'))) {
      expect(label).toHaveClass('whitespace-nowrap')
      expect(label.parentElement).toHaveClass('flex-wrap')
    }
    expect(fridgeTitle.closest('.flex-wrap')).not.toBeNull()
  })
})
