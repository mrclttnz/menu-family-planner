import React, { useRef } from 'react'
import { createPortal } from 'react-dom'
import { Check, Globe, X } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { useModalDialog } from '../useModalDialog'

export interface LanguageOption {
  code: string
  /** Name in the language itself, so it can be recognised whatever the interface language is. */
  label: string
}

/** Add a language here (and its `locales/<code>.json`): the selector is a scrolling list, whatever the count. */
export const SUPPORTED_LANGUAGES: LanguageOption[] = [
  { code: 'it', label: 'Italiano' },
  { code: 'en', label: 'English' },
]

export const LANGUAGE_STORAGE_KEY = 'menu_design_language'

/** The supported language the interface is in now (Italian when the detected one is not supported). */
export function currentLanguage(language: string | undefined): LanguageOption {
  const base = (language ?? '').slice(0, 2)
  return SUPPORTED_LANGUAGES.find((l) => l.code === base) ?? SUPPORTED_LANGUAGES[0]
}

interface LanguageSelectorProps {
  isOpen: boolean
  onClose: () => void
}

/** Language picker dialog (#179), the same pattern as the theme dialog: one list entry per supported language. */
export const LanguageSelector: React.FC<LanguageSelectorProps> = ({ isOpen, onClose }) => {
  const { t, i18n } = useTranslation()
  const panelRef = useRef<HTMLDivElement>(null)
  useModalDialog(panelRef, { open: isOpen, onClose })

  if (!isOpen || typeof document === 'undefined') return null

  const current = currentLanguage(i18n.language).code

  const select = (code: string) => {
    i18n.changeLanguage(code)
    localStorage.setItem(LANGUAGE_STORAGE_KEY, code)
    onClose()
  }

  return createPortal(
    <div
      className="fixed inset-0 z-[100] bg-slate-900/60 flex items-center justify-center p-3 sm:p-4 overflow-y-auto"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="language-selector-title"
        ref={panelRef}
        className="bg-white rounded-2xl shadow-2xl border border-slate-200/80 w-full max-w-sm p-4 sm:p-5 my-auto max-h-[88vh] overflow-y-auto"
      >
        <div className="flex items-center justify-between pb-3 border-b border-slate-100 mb-3">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-brand-50 border border-brand-200 flex items-center justify-center text-brand-600">
              <Globe className="w-4 h-4" />
            </div>
            <h3 id="language-selector-title" className="text-sm sm:text-base font-semibold text-slate-900">
              {t('nav.select_language')}
            </h3>
          </div>
          <button
            type="button"
            aria-label={t('common.close')}
            onClick={onClose}
            className="p-2 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-100 transition-colors cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <ul className="flex flex-col gap-1">
          {SUPPORTED_LANGUAGES.map(({ code, label }) => {
            const selected = code === current
            return (
              <li key={code}>
                <button
                  type="button"
                  lang={code}
                  aria-pressed={selected}
                  onClick={() => select(code)}
                  className={`w-full flex items-center justify-between px-3 py-2 rounded-md text-sm font-medium transition-colors cursor-pointer ${
                    selected ? 'bg-brand-50 text-brand-700' : 'text-slate-700 hover:bg-slate-100'
                  }`}
                >
                  <span>{label}</span>
                  {selected && <Check className="w-4 h-4 text-brand-600" />}
                </button>
              </li>
            )
          })}
        </ul>
      </div>
    </div>,
    document.body,
  )
}
