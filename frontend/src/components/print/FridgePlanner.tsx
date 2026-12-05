import React from 'react'
import { useTranslation } from 'react-i18next'
import { StickyNote, Users } from 'lucide-react'
import { parseDate } from '../../dateUtils'
import { getLocalizedMealTypeName } from '../../taxonomyUtils'
import type { MealSlot, MealType, Member } from '../../types'

interface FridgePlannerProps {
  printLayout: 'current' | 'fridge'
  weekDates: string[]
  activeMealTypes: MealType[]
  slotMap: Map<string, MealSlot>
  members: Member[]
  currentLocale: string
  getAttendanceSummary: (absentMemberIds: number[]) => { text: string; isAllPresent: boolean }
}

/** Fridge planner (issue #22): 8-box landscape grid, 7 days plus a notes box. */
export const FridgePlanner: React.FC<FridgePlannerProps> = ({
  printLayout,
  weekDates,
  activeMealTypes,
  slotMap,
  members,
  currentLocale,
  getAttendanceSummary,
}) => {
  const { t } = useTranslation()
  return (
      <div className={printLayout === 'fridge' ? 'hidden print:block print:flex-1 print:min-h-0 print:overflow-hidden' : 'hidden'}>
        <div className="grid grid-cols-4 grid-rows-2 gap-2 h-full max-h-full">
          {weekDates.map((dateStr) => {
            const dateObj = parseDate(dateStr)
            const dayName = new Intl.DateTimeFormat(currentLocale, { weekday: 'long' }).format(dateObj)
            const dayNum = dateObj.getDate()
            const monthShort = new Intl.DateTimeFormat(currentLocale, { month: 'short' }).format(dateObj)
            const daySlots = activeMealTypes.map((mt) => ({
              mealType: mt,
              slot: slotMap.get(`${dateStr}_${mt.id}`),
            }))

            return (
              <div
                key={dateStr}
                className="border-2 border-slate-300 rounded-lg p-3 bg-white flex flex-col justify-start print-avoid-break overflow-hidden shadow-none"
              >
                <div>
                  <div className="flex items-center justify-between border-b border-slate-200 pb-1 mb-2">
                    <span className="font-semibold text-slate-900 print-day-header">
                      {dayName}
                    </span>
                    <span className="font-semibold px-2 py-0.5 rounded-md bg-brand-50 text-brand-700 border border-brand-200 print-badge-text">
                      {dayNum} {monthShort}
                    </span>
                  </div>

                  <div className="space-y-3">
                    {daySlots.map(({ mealType, slot }) => {
                      if (!slot) return null
                      const attSummary = getAttendanceSummary(slot.absent_member_ids)
                      const dishesList = slot.dishes || []

                      return (
                        <div key={mealType.id} className="space-y-0.5">
                          <div className="font-semibold text-slate-500 mb-0.5 print-meal-header">
                            {getLocalizedMealTypeName(mealType, t)}
                          </div>

                          {dishesList.length === 0 ? (
                            <div className="text-slate-300 pl-0.5 print-meta-text">-</div>
                          ) : (
                            <div className="space-y-0.5 pl-0.5">
                              {dishesList.map((d) => {
                                const hasAssigned = d.assigned_member_ids && d.assigned_member_ids.length > 0
                                const assignedList = hasAssigned
                                  ? members.filter((m) => d.assigned_member_ids?.includes(m.id))
                                  : []
                                const namesStr = assignedList.map((m) => m.name).join(', ')

                                return (
                                  <div key={d.id} className="text-slate-900 leading-snug">
                                    <span className="font-medium print-dish-title">• {d.dish_title}</span>
                                    {hasAssigned && (
                                      <span className=" ml-1 font-medium text-amber-800 print-meta-text">
                                        ({namesStr})
                                      </span>
                                    )}
                                  </div>
                                )
                              })}
                            </div>
                          )}

                          {!attSummary.isAllPresent && attSummary.text && (
                            <div className="text-slate-600 pl-0.5 flex items-center space-x-1 mt-0.5 print-meta-text">
                              <Users className="w-4 h-4 text-slate-400 flex-shrink-0" />
                              <span className="font-medium">{attSummary.text}</span>
                            </div>
                          )}

                          {slot.notes && (
                            <div className="text-amber-900 bg-amber-50/80 border border-amber-200/70 rounded-md px-2 py-0.5 mt-0.5 print-meta-text">
                              <StickyNote className="inline w-3 h-3 mr-1" />{slot.notes}
                            </div>
                          )}
                        </div>
                      )
                    })}
                  </div>
                </div>
              </div>
            )
          })}

          {/* Box 8: Note della Settimana / Promemoria da frigo */}
          <div className="border-2 border-slate-300 rounded-lg p-3 bg-white flex flex-col justify-start print-avoid-break overflow-hidden shadow-none">
            <div>
              <div className="flex items-center justify-between border-b border-slate-200 pb-1 mb-2">
                <span className="font-semibold text-slate-900 flex items-center space-x-2 print-day-header">
                  <StickyNote className="w-4 h-4 text-amber-600" />
                  <span>{t('calendar.print_week_notes_title')}</span>
                </span>
              </div>
              <div className="space-y-4 pt-2">
                <div className="border-b border-dashed border-slate-300 h-6"></div>
                <div className="border-b border-dashed border-slate-300 h-6"></div>
                <div className="border-b border-dashed border-slate-300 h-6"></div>
                <div className="border-b border-dashed border-slate-300 h-6"></div>
                <div className="border-b border-dashed border-slate-300 h-6"></div>
              </div>
            </div>
          </div>
        </div>
      </div>
  )
}
