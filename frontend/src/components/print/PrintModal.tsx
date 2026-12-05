import React from 'react'
import { useTranslation } from 'react-i18next'
import { FileText, Palette, Printer, X } from 'lucide-react'
import type { CalendarViewMode } from '../CalendarView'

export type PrintLayout = 'current' | 'fridge'
export type PrintFontSize = 'normal' | 'large' | 'xlarge'

interface PrintModalProps {
  viewMode: CalendarViewMode
  printLayout: PrintLayout
  setPrintLayout: (layout: PrintLayout) => void
  printFontSize: PrintFontSize
  setPrintFontSize: (size: PrintFontSize) => void
  printMono: boolean
  setPrintMono: (mono: boolean) => void
  onClose: () => void
  onConfirm: (layout: PrintLayout) => void
}

/** Print weekly menu modal (issue #22): layout, text size and confirm. */
export const PrintModal: React.FC<PrintModalProps> = ({
  viewMode,
  printLayout,
  setPrintLayout,
  printFontSize,
  setPrintFontSize,
  printMono,
  setPrintMono,
  onClose,
  onConfirm,
}) => {
  const { t } = useTranslation()
  return (
        <div className="fixed inset-0 bg-slate-900/40 z-50 flex items-center justify-center p-3 print:hidden">
          <div className="bg-white rounded-xl shadow-xl border border-slate-200 max-w-md w-full overflow-hidden animate-in fade-in zoom-in-95 duration-150">
            {/* Header */}
            <div className="px-4 py-3 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
              <div className="flex items-center space-x-2">
                <div className="p-2 rounded-lg bg-brand-50 text-brand-600 border border-brand-200">
                  <Printer className="w-4 h-4" />
                </div>
                <div>
                  <h3 className="text-sm font-semibold text-slate-900">
                    {t('calendar.print_modal_title')}
                  </h3>
                  <p className="text-xs text-slate-500">
                    {t('calendar.print_modal_subtitle')}
                  </p>
                </div>
              </div>
              <button aria-label={t('common.close')}
                type="button"
                onClick={() => onClose()}
                className="text-slate-400 hover:text-slate-600 p-1 rounded-lg hover:bg-slate-100 transition-colors cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Body: Format selection cards */}
            <div className="p-4 space-y-3">
              {/* Option 1: Vista corrente */}
              <label
                className={`flex items-start space-x-3 p-3 rounded-lg border-2 cursor-pointer transition-colors ${
                  printLayout === 'current'
                    ? 'border-brand-500 bg-brand-50/30 shadow-2xs'
                    : 'border-slate-200 hover:border-slate-300 bg-white'
                }`}
                onClick={() => setPrintLayout('current')}
              >
                <input
                  type="radio"
                  name="printLayoutChoice"
                  checked={printLayout === 'current'}
                  onChange={() => setPrintLayout('current')}
                  className="mt-0.5 text-brand-600 focus:ring-brand-500 cursor-pointer"
                />
                <div className="flex-1 min-w-0">
                  <div className="flex items-center justify-between gap-1">
                    <span className="text-xs font-semibold text-slate-800">
                      {t('calendar.print_layout_current', {
                        viewName:
                          viewMode === 'compact_h'
                            ? t('calendar.view_horizontal')
                            : viewMode === 'compact_v'
                            ? t('calendar.view_vertical')
                            : t('calendar.view_detailed'),
                      })}
                    </span>
                    <span className="text-xs font-medium px-2 py-0.5 rounded-md bg-slate-100 text-slate-600 border border-slate-200 whitespace-nowrap">
                      {viewMode === 'compact_h'
                        ? t('calendar.print_orientation_landscape')
                        : t('calendar.print_orientation_portrait')}
                    </span>
                  </div>
                  <p className="text-xs text-slate-500 mt-0.5 leading-snug">
                    {t('calendar.print_layout_current_desc')}
                  </p>
                </div>
              </label>

              {/* Option 2: Planner da Frigo */}
              <label
                className={`flex items-start space-x-3 p-3 rounded-lg border-2 cursor-pointer transition-colors ${
                  printLayout === 'fridge'
                    ? 'border-brand-500 bg-brand-50/30 shadow-2xs'
                    : 'border-slate-200 hover:border-slate-300 bg-white'
                }`}
                onClick={() => setPrintLayout('fridge')}
              >
                <input
                  type="radio"
                  name="printLayoutChoice"
                  checked={printLayout === 'fridge'}
                  onChange={() => setPrintLayout('fridge')}
                  className="mt-0.5 text-brand-600 focus:ring-brand-500 cursor-pointer"
                />
                <div className="flex-1 min-w-0">
                  <div className="flex items-center justify-between gap-1">
                    <span className="text-xs font-semibold text-slate-800 flex items-center space-x-2">
                      <span>{t('calendar.print_layout_fridge')}</span>
                      <span className="text-xs font-semibold px-2 py-0.5 rounded-full bg-amber-100 text-amber-800 border border-amber-200 whitespace-nowrap">
                        {t('calendar.print_badge_recommended')}
                      </span>
                    </span>
                    <span className="text-xs font-medium px-2 py-0.5 rounded-md bg-slate-100 text-slate-600 border border-slate-200 whitespace-nowrap">
                      {t('calendar.print_orientation_landscape')}
                    </span>
                  </div>
                  <p className="text-xs text-slate-500 mt-0.5 leading-snug">
                    {t('calendar.print_layout_fridge_desc')}
                  </p>
                </div>
              </label>

              {/* Dimensione Caratteri Stampa */}
              <div className="pt-2 border-t border-slate-200">
                <label className="text-xs font-semibold text-slate-700 block mb-2">
                  {t('calendar.print_font_size_label')}
                </label>
                <div className="grid grid-cols-3 gap-2">
                  <button
                    type="button"
                    onClick={() => setPrintFontSize('normal')}
                    className={`py-2 px-2 rounded-lg text-xs font-medium border transition-colors cursor-pointer text-center ${
                      printFontSize === 'normal'
                        ? 'bg-brand-50 border-brand-500 text-brand-700 shadow-2xs ring-1 ring-brand-500'
                        : 'bg-white border-slate-200 text-slate-600 hover:border-slate-300'
                    }`}
                  >
                    {t('calendar.print_font_size_normal')}
                  </button>
                  <button
                    type="button"
                    onClick={() => setPrintFontSize('large')}
                    className={`py-2 px-2 rounded-lg text-xs font-medium border transition-colors cursor-pointer text-center ${
                      printFontSize === 'large'
                        ? 'bg-brand-50 border-brand-500 text-brand-700 shadow-2xs ring-1 ring-brand-500'
                        : 'bg-white border-slate-200 text-slate-600 hover:border-slate-300'
                    }`}
                  >
                    {t('calendar.print_font_size_large')}
                  </button>
                  <button
                    type="button"
                    onClick={() => setPrintFontSize('xlarge')}
                    className={`py-2 px-2 rounded-lg text-xs font-medium border transition-colors cursor-pointer text-center ${
                      printFontSize === 'xlarge'
                        ? 'bg-brand-50 border-brand-500 text-brand-700 shadow-2xs ring-1 ring-brand-500'
                        : 'bg-white border-slate-200 text-slate-600 hover:border-slate-300'
                    }`}
                  >
                    {t('calendar.print_font_size_xlarge')}
                  </button>
                </div>
              </div>

              {/* Ink saver profile */}
              <label className="flex items-start space-x-3 pt-2 border-t border-slate-200 cursor-pointer">
                <input
                  type="checkbox"
                  checked={printMono}
                  onChange={(e) => setPrintMono(e.target.checked)}
                  className="mt-0.5 rounded-md text-brand-600 focus:ring-brand-500 cursor-pointer"
                />
                <div className="flex-1 min-w-0">
                  <span className="text-xs font-semibold text-slate-800">{t('calendar.print_mono_label')}</span>
                  <p className="text-xs text-slate-500 mt-0.5 leading-snug">{t('calendar.print_mono_desc')}</p>
                </div>
              </label>

              {/* Info Badges */}
              <div className="flex items-center space-x-2 pt-1 text-xs text-slate-500">
                <span className="inline-flex items-center space-x-1 bg-slate-100 px-2 py-0.5 rounded-md border border-slate-200 font-medium">
                  <FileText className="w-3 h-3" />
                  <span>{t('calendar.print_format_badge')}</span>
                </span>
                <span className="inline-flex items-center space-x-1 bg-slate-100 px-2 py-0.5 rounded-md border border-slate-200 font-medium">
                  <Palette className="w-3 h-3" />
                  <span>{t('calendar.print_palette_badge')}</span>
                </span>
              </div>
            </div>

            {/* Footer Actions */}
            <div className="px-4 py-3 bg-slate-50 border-t border-slate-200 flex items-center justify-end space-x-2">
              <button
                type="button"
                onClick={() => onClose()}
                className="px-3 py-2 rounded-lg border border-slate-200 text-slate-700 hover:bg-slate-100 font-medium text-xs transition-colors cursor-pointer"
              >
                {t('common.cancel')}
              </button>
              <button
                type="button"
                onClick={() => onConfirm(printLayout)}
                className="px-3 py-2 rounded-lg bg-brand-600 hover:bg-brand-700 text-white font-medium text-xs shadow-xs transition-colors flex items-center space-x-2 cursor-pointer"
              >
                <Printer className="w-4 h-4" />
                <span>{t('calendar.print_confirm_btn')}</span>
              </button>
            </div>
          </div>
        </div>
  )
}
