import React from 'react'
import { useTranslation } from 'react-i18next'
import { ArrowRight, Utensils } from 'lucide-react'
import type { CalendarViewMode } from '../CalendarView'

interface PrintHeaderProps {
  householdName?: string
  startDate: string
  endDate: string
  printLayout: 'current' | 'fridge'
  viewMode: CalendarViewMode
}

/** Clean print header (issue #22): title, household, week range and the printed view badge. */
export const PrintHeader: React.FC<PrintHeaderProps> = ({ householdName, startDate, endDate, printLayout, viewMode }) => {
  const { t } = useTranslation()
  return (
      <div className="hidden print:flex print:items-center print:justify-between print:mb-2 print:pb-1.5 border-b-2 border-brand-500 shrink-0">
        {/* Its printed height is part of --print-v-chrome (PrintStyles.tsx, vertical grid fit): keep them in step. */}
        <div className="flex items-center space-x-3">
          <Utensils className="w-5 h-5 text-slate-900" />
          <div>
            <h1 className="text-base font-semibold text-slate-900 leading-tight">
              {t('calendar.print_header_title')}
              {householdName ? ` • ${householdName}` : ''}
            </h1>
            <p className="text-xs text-slate-500 font-medium leading-none mt-0.5">
              {startDate} <ArrowRight className="inline w-3 h-3" /> {endDate}
            </p>
          </div>
        </div>
        <div className="text-right">
          <span className="inline-block text-xs font-semibold px-3 py-0.5 rounded-md bg-brand-50 text-brand-800 border border-brand-200">
            {printLayout === 'fridge'
              ? t('calendar.print_layout_fridge')
              : viewMode === 'compact_h'
              ? t('calendar.view_horizontal')
              : viewMode === 'compact_v'
              ? t('calendar.view_vertical')
              : t('calendar.view_detailed')}
          </span>
        </div>
      </div>
  )
}
