import React, { useCallback, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useModalDialog } from './useModalDialog'

export interface ConfirmOptions {
  message: string
  /** Dialog heading; default: the generic "Confirm". */
  title?: string
  /** Label of the confirming button; default: "Confirm". */
  confirmLabel?: string
  /** Destructive action: the confirming button is red. */
  danger?: boolean
}

interface Pending extends ConfirmOptions {
  resolve: (ok: boolean) => void
}

const ConfirmDialog: React.FC<{ pending: Pending; onAnswer: (ok: boolean) => void }> = ({ pending, onAnswer }) => {
  const { t } = useTranslation()
  const ref = useRef<HTMLDivElement>(null)
  const cancelRef = useRef<HTMLButtonElement>(null)
  // Focus starts on Cancel: Enter on a destructive prompt must not confirm by accident.
  useModalDialog(ref, { open: true, onClose: () => onAnswer(false), initialFocusRef: cancelRef })
  return (
    <div className="fixed inset-0 z-[60] bg-slate-900/60 flex items-center justify-center p-3 sm:p-4">
      <div ref={ref} role="dialog" aria-modal="true" aria-labelledby="confirm-dialog-title" className="bg-white rounded-xl p-5 max-w-sm w-full space-y-4 shadow-xl">
        <h3 id="confirm-dialog-title" className="font-semibold text-base text-slate-900">
          {pending.title ?? t('common.confirm')}
        </h3>
        <p className="text-xs sm:text-sm text-slate-600">{pending.message}</p>
        <div className="flex justify-end gap-2 pt-1">
          <button
            ref={cancelRef}
            type="button"
            onClick={() => onAnswer(false)}
            className="px-4 py-2 rounded-lg text-xs font-medium text-slate-600 hover:bg-slate-100"
          >
            {t('common.cancel')}
          </button>
          <button
            type="button"
            onClick={() => onAnswer(true)}
            className={`px-4 py-2 rounded-lg text-xs font-medium text-white shadow-xs ${
              pending.danger ? 'bg-rose-600 hover:bg-rose-700' : 'bg-brand-600 hover:bg-brand-700'
            }`}
          >
            {pending.confirmLabel ?? t('common.confirm')}
          </button>
        </div>
      </div>
    </div>
  )
}

/**
 * In-app replacement of `window.confirm`: `const { confirm, dialog } = useConfirm()`, render `{dialog}` once in the
 * component and `if (!(await confirm({ message }))) return` where the browser prompt used to be.
 */
export function useConfirm(): { confirm: (options: ConfirmOptions) => Promise<boolean>; dialog: React.ReactNode } {
  const [pending, setPending] = useState<Pending | null>(null)
  const confirm = useCallback(
    (options: ConfirmOptions) => new Promise<boolean>((resolve) => setPending({ ...options, resolve })),
    [],
  )
  const answer = (ok: boolean) => {
    pending?.resolve(ok)
    setPending(null)
  }
  return { confirm, dialog: pending ? <ConfirmDialog pending={pending} onAnswer={answer} /> : null }
}
