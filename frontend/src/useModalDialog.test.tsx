import React, { useRef, useState } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { useModalDialog } from './useModalDialog'

const Dialog: React.FC<{
  name: string
  onClose?: () => void
  closeDisabled?: boolean
  children?: React.ReactNode
}> = ({ name, onClose, closeDisabled, children }) => {
  const ref = useRef<HTMLDivElement>(null)
  useModalDialog(ref, { open: true, onClose, closeDisabled })
  return (
    <div ref={ref} role="dialog" aria-modal="true" aria-label={name}>
      <input aria-label={`${name} field`} />
      <button type="button">{`${name} first`}</button>
      <button type="button">{`${name} last`}</button>
      {children}
    </div>
  )
}

/** An opener button and a dialog it toggles, as the views do. */
const Harness: React.FC<{ closeDisabled?: boolean; onClose?: () => void }> = ({ closeDisabled, onClose }) => {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button type="button" onClick={() => setOpen(true)}>
        open
      </button>
      {open && (
        <Dialog
          name="outer"
          closeDisabled={closeDisabled}
          onClose={() => {
            onClose?.()
            setOpen(false)
          }}
        />
      )}
    </>
  )
}

const openDialog = () => {
  const opener = screen.getByRole('button', { name: 'open' })
  opener.focus()
  fireEvent.click(opener)
  return opener
}

describe('useModalDialog', () => {
  it('moves focus to the first field on open', () => {
    render(<Harness />)
    openDialog()
    expect(screen.getByRole('textbox', { name: 'outer field' })).toHaveFocus()
  })

  it('skips controls that are not rendered (display: none) when the browser has a layout', () => {
    // Simulate a layout engine: the dialog field has no boxes (hidden), everything else has one.
    const rects = vi.spyOn(Element.prototype, 'getClientRects').mockImplementation(function (this: Element) {
      const hidden = this.getAttribute('aria-label') === 'outer field'
      return (hidden ? [] : [new DOMRect(0, 0, 10, 10)]) as unknown as DOMRectList
    })
    try {
      render(<Harness />)
      openDialog()
      expect(screen.getByRole('button', { name: 'outer first' })).toHaveFocus()
      const last = screen.getByRole('button', { name: 'outer last' })
      last.focus()
      fireEvent.keyDown(document, { key: 'Tab' })
      expect(screen.getByRole('button', { name: 'outer first' })).toHaveFocus()
    } finally {
      rects.mockRestore()
    }
  })

  it('keeps Tab and Shift+Tab inside the dialog', () => {
    render(<Harness />)
    openDialog()
    const field = screen.getByRole('textbox', { name: 'outer field' })
    const last = screen.getByRole('button', { name: 'outer last' })
    last.focus()
    fireEvent.keyDown(document, { key: 'Tab' })
    expect(field).toHaveFocus()
    fireEvent.keyDown(document, { key: 'Tab', shiftKey: true })
    expect(last).toHaveFocus()
  })

  it('closes on Esc and gives focus back to the opener', () => {
    const onClose = vi.fn()
    render(<Harness onClose={onClose} />)
    const opener = openDialog()
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(opener).toHaveFocus()
  })

  it('ignores Esc while closing is disabled', () => {
    const onClose = vi.fn()
    render(<Harness onClose={onClose} closeDisabled />)
    openDialog()
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(onClose).not.toHaveBeenCalled()
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })

  it('follows closeDisabled while the dialog stays open (a save starts and ends)', () => {
    const onClose = vi.fn()
    const { rerender } = render(<Harness onClose={onClose} />)
    openDialog()
    rerender(<Harness onClose={onClose} closeDisabled />)
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(onClose).not.toHaveBeenCalled()
    rerender(<Harness onClose={onClose} closeDisabled={false} />)
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('ignores Esc already handled by a control inside the dialog', () => {
    const onClose = vi.fn()
    render(<Harness onClose={onClose} />)
    openDialog()
    const field = screen.getByRole('textbox', { name: 'outer field' })
    field.addEventListener('keydown', (e) => e.preventDefault())
    fireEvent.keyDown(field, { key: 'Escape' })
    expect(onClose).not.toHaveBeenCalled()
  })

  it('has no Esc close without onClose (a dialog that cannot be dismissed)', () => {
    render(<Dialog name="gate" />)
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(screen.getByRole('dialog', { name: 'gate' })).toBeInTheDocument()
  })

  it('lets only the top dialog handle Esc and Tab when two are open', () => {
    const outerClose = vi.fn()
    // The inner dialog opens from the outer one, after it, as the tag color picker does from the dish modal.
    const Nested = () => {
      const [inner, setInner] = useState(false)
      return (
        <Dialog name="outer" onClose={outerClose}>
          <button type="button" onClick={() => setInner(true)}>
            pick
          </button>
          {inner && <Dialog name="inner" onClose={() => setInner(false)} />}
        </Dialog>
      )
    }
    render(<Nested />)
    const pick = screen.getByRole('button', { name: 'pick' })
    pick.focus()
    fireEvent.click(pick)
    const innerLast = screen.getByRole('button', { name: 'inner last' })
    innerLast.focus()
    fireEvent.keyDown(document, { key: 'Tab' })
    expect(screen.getByRole('textbox', { name: 'inner field' })).toHaveFocus()
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(screen.queryByRole('dialog', { name: 'inner' })).not.toBeInTheDocument()
    expect(outerClose).not.toHaveBeenCalled()
    expect(pick).toHaveFocus()
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(outerClose).toHaveBeenCalledTimes(1)
  })
})
