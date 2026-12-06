import React, { useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Check, Loader2, UserCheck, UserX } from 'lucide-react'
import { api } from '../api'
import { DefaultAttendanceData, Member } from '../types'
import { getLocale } from '../dateUtils'
import { getLocalizedMealTypeName } from '../taxonomyUtils'
import {
  absenceKey,
  absencesToKeys,
  keysToAbsences,
  orderedWeekdays,
  weekdayLabel,
} from '../defaultAttendanceUtils'

interface DefaultAttendanceViewProps {
  members: Member[]
  weekStartDay: number
  onSaved: (data: DefaultAttendanceData) => void
}

export const DefaultAttendanceView: React.FC<DefaultAttendanceViewProps> = ({ members, weekStartDay, onSaved }) => {
  const { t, i18n } = useTranslation()
  const locale = getLocale(i18n.language)
  const [data, setData] = useState<DefaultAttendanceData | null>(null)
  const [draft, setDraft] = useState<Set<string>>(new Set())
  const [saved, setSaved] = useState<Set<string>>(new Set())
  const [loadError, setLoadError] = useState(false)
  const [saving, setSaving] = useState(false)
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null)

  useEffect(() => {
    let cancelled = false
    api
      .getDefaultAttendance()
      .then((res) => {
        if (cancelled) return
        const keys = absencesToKeys(res.absences)
        setData(res)
        setDraft(keys)
        setSaved(keys)
      })
      .catch(() => {
        if (!cancelled) setLoadError(true)
      })
    return () => {
      cancelled = true
    }
  }, [])

  const weekdays = useMemo(() => orderedWeekdays(weekStartDay), [weekStartDay])
  const dirty = draft.size !== saved.size || Array.from(draft).some((k) => !saved.has(k))

  const toggle = (memberId: number, weekday: number, mealTypeId: number) => {
    const key = absenceKey(memberId, weekday, mealTypeId)
    const next = new Set(draft)
    if (next.has(key)) next.delete(key)
    else next.add(key)
    setDraft(next)
    setFeedback(null)
  }

  const handleSave = async () => {
    setSaving(true)
    setFeedback(null)
    try {
      const res = await api.saveDefaultAttendance(keysToAbsences(draft))
      const keys = absencesToKeys(res.absences)
      setData(res)
      setDraft(keys)
      setSaved(keys)
      onSaved(res)
      setFeedback({ ok: true, text: t('defaults.saved') })
    } catch (err) {
      console.error('Failed to save default attendance:', err)
      setFeedback({ ok: false, text: t('defaults.save_error') })
    } finally {
      setSaving(false)
    }
  }

  if (loadError) {
    return <p className="text-sm text-red-700">{t('defaults.load_error')}</p>
  }
  if (!data) {
    return (
      <div className="flex justify-center py-12">
        <Loader2 className="w-5 h-5 animate-spin text-slate-400" />
      </div>
    )
  }

  const mealTypes = data.meal_types

  return (
    <section className="space-y-4">
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div className="flex items-start space-x-2">
          <div className="w-8 h-8 rounded-full bg-brand-100 text-brand-700 flex items-center justify-center flex-shrink-0">
            <UserCheck className="w-4 h-4" />
          </div>
          <div>
            <h2 className="font-semibold text-base text-slate-900">{t('defaults.title')}</h2>
            <p className="text-xs text-slate-500 max-w-xl">{t('defaults.subtitle')}</p>
          </div>
        </div>
        <div className="flex items-center space-x-2">
          {dirty && <span className="text-xs text-slate-500">{t('defaults.unsaved')}</span>}
          <button
            type="button"
            disabled={saving || !dirty}
            onClick={handleSave}
            className="px-3 py-2 text-xs font-medium text-white bg-brand-600 hover:bg-brand-700 disabled:opacity-50 rounded-md transition-colors shadow-2xs cursor-pointer"
          >
            {saving ? '...' : t('defaults.save')}
          </button>
        </div>
      </div>

      {feedback && (
        <p role="status" className={`text-xs ${feedback.ok ? 'text-brand-700' : 'text-red-700'}`}>
          {feedback.text}
        </p>
      )}

      {members.length === 0 ? (
        <p className="text-sm text-slate-600">{t('defaults.no_members')}</p>
      ) : mealTypes.length === 0 ? (
        <p className="text-sm text-slate-600">{t('defaults.no_meal_types')}</p>
      ) : (
        <>
          <p className="text-xs text-slate-600">{t('defaults.hint')}</p>
          <div className="overflow-x-auto bg-white border border-slate-200 rounded-lg">
            <table className="w-full text-xs">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 text-left text-slate-600">
                  <th scope="col" className="px-3 py-2 font-medium">{t('defaults.weekday')}</th>
                  {mealTypes.map((mt) => (
                    <th key={mt.id} scope="col" className="px-3 py-2 font-medium">
                      {getLocalizedMealTypeName(mt, t)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {weekdays.map((weekday) => (
                  <tr key={weekday} className="border-b border-slate-100 last:border-b-0 align-top">
                    <th scope="row" className="px-3 py-2 font-medium text-slate-800 whitespace-nowrap capitalize">
                      {weekdayLabel(weekday, locale)}
                    </th>
                    {mealTypes.map((mt) => (
                      <td key={mt.id} className="px-3 py-2">
                        <div className="flex flex-wrap gap-2">
                          {members.map((m) => {
                            const isAbsent = draft.has(absenceKey(m.id, weekday, mt.id))
                            return (
                              <button
                                key={m.id}
                                type="button"
                                aria-pressed={!isAbsent}
                                onClick={() => toggle(m.id, weekday, mt.id)}
                                className={`flex items-center space-x-2 px-3 py-2 rounded-full text-xs font-medium transition-colors cursor-pointer ${
                                  !isAbsent
                                    ? 'bg-brand-50 text-brand-800 border border-brand-300 hover:bg-brand-100 shadow-2xs'
                                    : 'bg-slate-100 text-slate-400 line-through border border-dashed border-slate-300 hover:bg-slate-200/70'
                                }`}
                              >
                                <span
                                  className="w-2 h-2 rounded-full flex-shrink-0"
                                  style={{ backgroundColor: m.avatar_color || '#3B82F6' }}
                                />
                                <span>{m.name}</span>
                                {isAbsent ? (
                                  <UserX className="w-4 h-4 text-slate-400" />
                                ) : (
                                  <Check className="w-4 h-4 text-brand-600" />
                                )}
                              </button>
                            )
                          })}
                        </div>
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  )
}
