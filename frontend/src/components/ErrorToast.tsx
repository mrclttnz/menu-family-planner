import React, { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { X } from 'lucide-react'
import { subscribeToErrors } from '../notify'

const AUTO_HIDE_MS = 10000

/** Shows the last failed action reported through `reportError` (#156); closes by itself after a while. */
export const ErrorToast: React.FC = () => {
  const { t } = useTranslation()
  const [message, setMessage] = useState<string | null>(null)

  useEffect(() => subscribeToErrors(setMessage), [])
  useEffect(() => {
    if (!message) return
    const timer = setTimeout(() => setMessage(null), AUTO_HIDE_MS)
    return () => clearTimeout(timer)
  }, [message])

  if (!message) return null
  return (
    <div className="fixed bottom-20 md:bottom-4 inset-x-0 z-[70] flex justify-center px-3 print:hidden pointer-events-none">
      <div role="alert" className="pointer-events-auto max-w-md w-full flex items-start justify-between gap-3 p-3 bg-rose-50 border border-rose-200 rounded-lg shadow-lg text-rose-700 text-xs font-medium">
        <span>{message}</span>
        <button type="button" aria-label={t('common.close')} onClick={() => setMessage(null)} className="text-rose-500 hover:text-rose-700 flex-shrink-0">
          <X className="w-4 h-4" />
        </button>
      </div>
    </div>
  )
}
