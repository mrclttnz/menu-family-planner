import React from 'react'
import { useTranslation } from 'react-i18next'
import { Info } from 'lucide-react'

interface ImportNewItemsProps {
  courses: string[]
  sources: string[]
}

/** Courses and sources created by a dish import (a typo in the file creates a new entry): shown so it is noticed. */
export const ImportNewItems: React.FC<ImportNewItemsProps> = ({ courses, sources }) => {
  const { t } = useTranslation()
  if (courses.length === 0 && sources.length === 0) return null

  const group = (label: string, names: string[]) =>
    names.length > 0 && (
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium text-slate-600">{label}</span>
        {names.map((name) => (
          <span key={name} className="px-2 py-0.5 rounded-md bg-white border border-slate-200 text-slate-800">
            {name}
          </span>
        ))}
      </div>
    )

  return (
    <div className="p-3 bg-slate-50 rounded-lg border border-slate-200 space-y-2 text-xs">
      <div className="flex items-start space-x-2 text-slate-700">
        <Info className="w-4 h-4 text-slate-500 shrink-0" />
        <div>
          <p className="font-semibold text-slate-800">{t('dishes.import_new_title')}</p>
          <p className="text-slate-500">{t('dishes.import_new_hint')}</p>
        </div>
      </div>
      {group(t('dishes.import_new_courses'), courses)}
      {group(t('dishes.import_new_sources'), sources)}
    </div>
  )
}
