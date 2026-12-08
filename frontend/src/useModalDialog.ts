import { RefObject, useEffect, useLayoutEffect, useRef } from 'react'

const FOCUSABLE = [
  'a[href]',
  'button:not([disabled])',
  'input:not([disabled]):not([type="hidden"])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  '[tabindex]:not([tabindex="-1"])',
].join(',')

const FIELD = 'input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled])'

/**
 * Focusable elements that are actually rendered: a `display: none` control (the import modal's file input sits
 * in a hidden label) cannot take focus. Without a layout engine (jsdom in tests) nothing has boxes, so all count.
 */
function rendered(panel: HTMLElement, selector: string): HTMLElement[] {
  const all = Array.from(panel.querySelectorAll<HTMLElement>(selector))
  if (document.documentElement.getClientRects().length === 0) return all
  return all.filter((el) => el.getClientRects().length > 0)
}

/** Open dialogs, innermost last: only the top one handles Esc and Tab (a picker opened over another modal). */
const stack: object[] = []

export interface ModalDialogOptions {
  /** The dialog is rendered (the existing open state of the modal). */
  open: boolean
  /** Close action run by Esc; omit for a dialog that cannot be dismissed (the login gate). */
  onClose?: () => void
  /** Esc is ignored while true: a save or import in progress (the modal's own saving flag). */
  closeDisabled?: boolean
  /** Element focused on open; default: focus already inside, else the pressed option, first field, first button. */
  initialFocusRef?: RefObject<HTMLElement | null>
}

/**
 * Modal dialog keyboard behaviour (#127): on open focus moves into the panel, Tab and Shift+Tab stay inside it,
 * Esc closes it, and on close focus goes back to the element that opened it. Call it unconditionally with the
 * modal's panel ref; it is keyed on `open` only, so inline `onClose` arrows do not restart it.
 *
 * Limits: the opener is read when the effect runs, so a field with `autoFocus` present at open would already hold
 * focus and nothing would be restored on close (no modal does that today: use `initialFocusRef` instead). The key
 * stack follows effect order, so a dialog must open after the one it sits on, not in the same render.
 */
export function useModalDialog(panelRef: RefObject<HTMLElement | null>, options: ModalDialogOptions): void {
  const latest = useRef(options)
  // Layout effect: the options are current before any key event of the next frame (e.g. an import result that just arrived).
  useLayoutEffect(() => {
    latest.current = options
  })
  const { open } = options

  useEffect(() => {
    if (!open) return
    const panel = panelRef.current
    if (!panel) return
    const entry = {}
    stack.push(entry)
    const active = document.activeElement
    const opener = active instanceof HTMLElement && !panel.contains(active) ? active : null

    if (!panel.contains(document.activeElement)) {
      const initial =
        latest.current.initialFocusRef?.current ??
        rendered(panel, '[aria-pressed="true"]')[0] ??
        rendered(panel, FIELD)[0] ??
        rendered(panel, FOCUSABLE)[0]
      initial?.focus()
    }

    const onKeyDown = (e: KeyboardEvent) => {
      if (stack[stack.length - 1] !== entry || e.defaultPrevented) return
      if (e.key === 'Escape') {
        const { onClose, closeDisabled } = latest.current
        if (!onClose || closeDisabled) return
        e.preventDefault()
        onClose()
        return
      }
      if (e.key !== 'Tab') return
      const focusable = rendered(panel, FOCUSABLE)
      if (focusable.length === 0) {
        e.preventDefault()
        return
      }
      const first = focusable[0]
      const last = focusable[focusable.length - 1]
      const current = document.activeElement
      if (e.shiftKey && (current === first || !panel.contains(current))) {
        e.preventDefault()
        last.focus()
      } else if (!e.shiftKey && (current === last || !panel.contains(current))) {
        e.preventDefault()
        first.focus()
      }
    }
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      const i = stack.indexOf(entry)
      if (i !== -1) stack.splice(i, 1)
      if (opener && opener.isConnected) opener.focus()
    }
  }, [open, panelRef])
}
