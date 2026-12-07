import React, { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { MealSlot, Member, Dish, CourseType, DishStatus, SourceType, Tag, DishPayload } from '../types'
import { CompatibilityStatus } from './CompatibilityStatus'
import {
  getLocalizedMealTypeName,
  getLocalizedCompatibilityMessage,
  getLocalizedCourseName,
  getLocalizedStatusName,
  getLocalizedSourceName,
} from '../taxonomyUtils'
import { formatDate, parseDate } from '../dateUtils'
import { DatePickerModal } from './DatePickerModal'
import { DishModal } from './DishModal'
import { EditSlotDishModal } from './EditSlotDishModal'
import {
  Plus,
  Users,
  UserX,
  Clock,
  MessageSquare,
  X,
  Meh,
  ThumbsUp,
  ThumbsDown,
  Pencil,
  ChevronLeft,
  ChevronRight,
  CalendarDays,
  FileText,
  Trash2,
  Book,
  ExternalLink,
} from 'lucide-react'

interface TodayViewProps {
  slots: MealSlot[]
  /** True while the selected day (outside the loaded week) is being fetched: no empty-day message yet. */
  loadingDay?: boolean
  selectedDate: string // YYYY-MM-DD
  todayStr: string
  onSelectedDateChange: (date: string) => void
  members: Member[]
  dishes?: Dish[]
  statuses?: DishStatus[]
  courses?: CourseType[]
  sources?: SourceType[]
  availableTags?: Tag[]
  onToggleAttendance: (slotId: number, memberId: number, isAttending: boolean) => void
  onAssignDish: (slotId: number) => void
  onUpdateSlotDish?: (slotId: number, dishId: number, assignedMemberIds?: number[]) => Promise<void>
  onUpdateDish?: (dishId: number, payload: DishPayload) => Promise<void>
  onSetPreference?: (dishId: number, memberId: number, rating: 'favorite' | 'neutral' | 'dislike') => Promise<void>
  onRemoveDish: (slotId: number, dishId: number) => void
  onAddSlotDishNote: (slotId: number, dishId: number, note: string) => void
  onDeleteSlotDishNote: (slotId: number, dishId: number, noteId: number) => void
  onSetSlotDishRating: (slotId: number, dishId: number, memberId: number, rating: 'thumbs_up' | 'neutral' | 'thumbs_down') => Promise<void>
  onDeleteSlotDishRating: (slotId: number, dishId: number, memberId: number) => Promise<void>
  onUpdateSlotNotes?: (slotId: number, notes: string | null) => Promise<void>
}

export const TodayView: React.FC<TodayViewProps> = ({
  slots,
  loadingDay = false,
  selectedDate,
  todayStr,
  onSelectedDateChange,
  members,
  dishes = [],
  statuses = [],
  courses = [],
  sources = [],
  availableTags = [],
  onToggleAttendance,
  onAssignDish,
  onUpdateSlotDish,
  onUpdateDish,
  onSetPreference,
  onRemoveDish,
  onAddSlotDishNote,
  onDeleteSlotDishNote,
  onSetSlotDishRating,
  onDeleteSlotDishRating,
  onUpdateSlotNotes,
}) => {
  const { t, i18n } = useTranslation()
  const [activeNoteDishId, setActiveNoteDishId] = useState<{ slotId: number; dishId: number } | null>(null)
  const [noteText, setNoteText] = useState('')
  const [pickerOpen, setPickerOpen] = useState(false)

  // Slot notes edit state
  const [editingSlotId, setEditingSlotId] = useState<number | null>(null)
  const [slotNoteText, setSlotNoteText] = useState('')

  // Edit Slot Dish Diners State
  const [editingSlotDish, setEditingSlotDish] = useState<{
    slotId: number
    slotDate: string
    mealTypeName: string
    dishId: number
    dishTitle: string
    assignedMemberIds: number[]
  } | null>(null)

  // View & Edit Dish Info Modal
  const [editingDishForDetail, setEditingDishForDetail] = useState<Dish | null>(null)

  const handleStartEditSlotNote = (slotId: number, currentNote?: string) => {
    setEditingSlotId(slotId)
    setSlotNoteText(currentNote || '')
  }

  const handleSaveSlotNote = async (slotId: number) => {
    if (onUpdateSlotNotes) {
      await onUpdateSlotNotes(slotId, slotNoteText.trim() ? slotNoteText.trim() : null)
    }
    setEditingSlotId(null)
    setSlotNoteText('')
  }

  const handleDeleteSlotNote = async (slotId: number) => {
    if (onUpdateSlotNotes) {
      await onUpdateSlotNotes(slotId, null)
    }
    if (editingSlotId === slotId) {
      setEditingSlotId(null)
      setSlotNoteText('')
    }
  }

  const handleOpenDishDetail = (dishId: number) => {
    const found = dishes?.find((d) => d.id === dishId)
    if (found) {
      setEditingDishForDetail(found)
    }
  }

  const handleOpenEditSlotDishModal = (
    slot: MealSlot,
    dish: { dish_id: number; dish_title: string; assigned_member_ids?: number[] }
  ) => {
    setEditingSlotDish({
      slotId: slot.id,
      slotDate: slot.date,
      mealTypeName: getLocalizedMealTypeName(slot.meal_type, t),
      dishId: dish.dish_id,
      dishTitle: dish.dish_title,
      assignedMemberIds: dish.assigned_member_ids || [],
    })
  }

  const currentLocale = i18n.language && i18n.language.startsWith('en') ? 'en-US' : 'it-IT'
  const todayFormatted = new Intl.DateTimeFormat(currentLocale, {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
  }).format(parseDate(selectedDate))
  const isToday = selectedDate === todayStr
  const pickerLabel = new Intl.DateTimeFormat(currentLocale, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  }).format(parseDate(selectedDate))

  const shiftDay = (delta: number) => {
    const d = parseDate(selectedDate)
    d.setDate(d.getDate() + delta)
    onSelectedDateChange(formatDate(d))
  }

  const handleSaveNote = (slotId: number, dishId: number) => {
    if (!noteText.trim()) return
    onAddSlotDishNote(slotId, dishId, noteText.trim())
    setNoteText('')
    setActiveNoteDishId(null)
  }

  return (
    <div className="space-y-2 pb-6 md:pb-3">
      {/* Header Banner (G002: super compact) */}
      <div className="bg-white border border-slate-200 rounded-lg px-4 py-3 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-1">
        <div>
          <div className="flex items-center space-x-1 text-slate-500 text-xs">
            <Clock className="w-3 h-3" />
            <span>{t('today.banner_title')}</span>
          </div>
          <h1 className="text-base sm:text-lg font-semibold text-slate-900 capitalize leading-tight">
            {todayFormatted}
          </h1>
        </div>
        <p className="text-xs text-slate-500">
          {t('today.banner_subtitle')}
        </p>
      </div>

      {/* Day navigation: previous, next, date picker, today */}
      <div className="flex items-center gap-1">
        <button
          type="button"
          onClick={() => shiftDay(-1)}
          aria-label={t('today.prev_day')}
          className="flex items-center px-2 py-1 rounded-md border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
        >
          <ChevronLeft className="w-4 h-4" />
        </button>
        <button
          type="button"
          onClick={() => shiftDay(1)}
          aria-label={t('today.next_day')}
          className="flex items-center px-2 py-1 rounded-md border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
        >
          <ChevronRight className="w-4 h-4" />
        </button>
        <button
          type="button"
          onClick={() => setPickerOpen(true)}
          aria-label={t('today.pick_date_current', { date: pickerLabel })}
          aria-haspopup="dialog"
          aria-expanded={pickerOpen}
          className="flex items-center gap-1 px-2 py-1 rounded-md border border-slate-200 bg-white text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          <CalendarDays className="w-4 h-4" />
          <span>{pickerLabel}</span>
        </button>
        <button
          type="button"
          onClick={() => onSelectedDateChange(todayStr)}
          disabled={isToday}
          className="px-2 py-1 rounded-md border border-brand-200 bg-white text-xs font-medium text-brand-700 hover:bg-brand-50 disabled:opacity-40 disabled:cursor-not-allowed"
        >
          {t('today.go_today')}
        </button>
      </div>
      {pickerOpen && (
        <DatePickerModal
          value={selectedDate}
          todayStr={todayStr}
          onSelect={(d) => {
            onSelectedDateChange(d)
            setPickerOpen(false)
          }}
          onClose={() => setPickerOpen(false)}
        />
      )}

      {/* Meals Grid */}
      {loadingDay ? (
        <div className="bg-white rounded-lg p-5 text-center border border-slate-200" role="status">
          <p className="text-slate-500 text-xs">{t('common.loading')}</p>
        </div>
      ) : slots.length === 0 ? (
        <div className="bg-white rounded-lg p-5 text-center border border-slate-200">
          <p className="text-slate-500 text-xs">{isToday ? t('today.no_meals') : t('today.no_meals_day')}</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-2">
          {slots.map((slot) => {
            const absentSet = new Set(slot.absent_member_ids)
            return (
              <div
                key={slot.id}
                className="bg-white rounded-lg border border-slate-200 shadow-2xs overflow-hidden flex flex-col justify-between"
              >
                {/* Slot Header */}
                <div className="px-3 py-2 border-b border-slate-100 bg-slate-50/70 flex items-center justify-between">
                  <div className="flex items-center space-x-2">
                    <span className="px-2 py-0.5 rounded-full text-xs font-semibold bg-brand-100 text-brand-800">
                      {getLocalizedMealTypeName(slot.meal_type, t)}
                    </span>
                    <span className="flex items-center text-xs font-medium text-slate-500">
                      <Users className="w-3 h-3 mr-1" />
                      {slot.attendee_count} {t('today.at_table')}
                    </span>
                  </div>

                  <button
                    onClick={() => onAssignDish(slot.id)}
                    className="flex items-center space-x-1 text-xs font-medium text-brand-600 hover:text-brand-700 bg-white border border-brand-200 hover:border-brand-300 px-2 py-0.5 rounded-md shadow-2xs transition-colors"
                  >
                    <Plus className="w-3 h-3" />
                    <span>{t('today.add_dish')}</span>
                  </button>
                </div>

                {/* Diners Attendance Pills (Exception-based) & Slot Note Trigger */}
                <div className="px-3 py-2 bg-slate-50/40 border-b border-slate-100 flex items-center justify-between flex-wrap gap-2">
                  <div className="flex items-center space-x-2 flex-wrap gap-y-1">
                    <span className="text-xs font-medium text-slate-400 flex-shrink-0">
                      {t('today.attendance')}
                    </span>
                    <div className="flex flex-wrap gap-1">
                      {members.map((m) => {
                        const isAbsent = absentSet.has(m.id)
                        return (
                          <button
                            key={m.id}
                            onClick={() => onToggleAttendance(slot.id, m.id, isAbsent)}
                            className={`flex items-center space-x-1 px-2 py-0.5 rounded-full text-xs font-medium transition-colors ${
                              !isAbsent
                                ? 'bg-brand-50 text-brand-800 border border-brand-200 hover:bg-brand-100'
                                : 'bg-slate-100 text-slate-400 line-through border border-dashed border-slate-300'
                            }`}
                          >
                            <span
                              className="w-2 h-2 rounded-full"
                              style={{ backgroundColor: m.avatar_color || '#3B82F6' }}
                            />
                            <span>{m.name}</span>
                            {isAbsent ? (
                              <UserX className="w-3 h-3 text-slate-400" />
                            ) : null}
                          </button>
                        )
                      })}
                    </div>
                  </div>

                  {!slot.notes && editingSlotId !== slot.id && onUpdateSlotNotes && (
                    <button
                      type="button"
                      onClick={() => handleStartEditSlotNote(slot.id, '')}
                      className="flex items-center space-x-1 text-xs font-medium text-amber-700 hover:text-amber-800 bg-amber-50 hover:bg-amber-100 border border-amber-200/80 px-2 py-0.5 rounded-md transition-colors cursor-pointer"
                      title={t('today.slot_notes_placeholder')}
                    >
                      <FileText className="w-3 h-3" />
                      <span>{t('today.add_slot_note')}</span>
                    </button>
                  )}
                </div>

                {/* Meal Slot Note Editor or Display */}
                {editingSlotId === slot.id ? (
                  <div className="px-3 py-2 bg-amber-50/80 border-b border-amber-200 flex items-center space-x-2 text-xs">
                    <FileText className="w-4 h-4 text-amber-600 shrink-0" />
                    <input
                      type="text"
                      autoFocus
                      value={slotNoteText}
                      onChange={(e) => setSlotNoteText(e.target.value)}
                      placeholder={t('today.slot_notes_placeholder')}
                      className="flex-1 px-2 py-0.5 text-xs rounded-md border border-amber-300 focus:outline-none focus:ring-1 focus:ring-brand-500 bg-white"
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') {
                          e.preventDefault()
                          handleSaveSlotNote(slot.id)
                        } else if (e.key === 'Escape') {
                          setEditingSlotId(null)
                        }
                      }}
                    />
                    <button
                      type="button"
                      onClick={() => handleSaveSlotNote(slot.id)}
                      className="px-2 py-0.5 bg-amber-600 hover:bg-amber-700 text-white font-medium text-xs rounded-md transition-colors cursor-pointer"
                    >
                      {t('today.save')}
                    </button>
                    <button aria-label={t('common.close')}
                      type="button"
                      onClick={() => setEditingSlotId(null)}
                      className="px-2 py-0.5 text-slate-500 hover:bg-slate-200/60 text-xs rounded-md cursor-pointer"
                    >
                      <X className="w-4 h-4" />
                    </button>
                  </div>
                ) : slot.notes ? (
                  <div className="px-3 py-2 bg-amber-50/70 border-b border-amber-200/70 flex items-start justify-between text-xs text-amber-950">
                    <div className="flex items-start space-x-2 flex-1 min-w-0">
                      <FileText className="w-4 h-4 text-amber-600 mt-0.5 shrink-0" />
                      <div className="text-xs leading-snug break-words">
                        <span className="font-medium text-amber-900 mr-1">{t('today.slot_notes_title')}:</span>
                        <span className="">{slot.notes}</span>
                      </div>
                    </div>
                    {onUpdateSlotNotes && (
                      <div className="flex items-center space-x-1 ml-2 shrink-0">
                        <button
                          type="button"
                          onClick={() => handleStartEditSlotNote(slot.id, slot.notes)}
                          title={t('today.edit_slot_note')}
                          className="p-1 text-amber-700 hover:text-amber-900 hover:bg-amber-100 rounded-md transition-colors cursor-pointer"
                        >
                          <Pencil className="w-3 h-3" />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDeleteSlotNote(slot.id)}
                          title={t('today.delete_slot_note')}
                          className="p-1 text-amber-700 hover:text-rose-600 hover:bg-rose-50 rounded-md transition-colors cursor-pointer"
                        >
                          <Trash2 className="w-3 h-3" />
                        </button>
                      </div>
                    )}
                  </div>
                ) : null}

                {/* Dishes in this Slot */}
                <div className="p-3 space-y-2 flex-1">
                  {slot.dishes.length === 0 ? (
                    <div className="text-center py-4 text-slate-400 text-xs">
                      {t('today.no_dishes')}
                    </div>
                  ) : (
                    slot.dishes.map((dishAssign) => {
                      const fullDish = dishes?.find((d) => d.id === dishAssign.dish_id)
                      const comp = dishAssign.compatibility
                      const hasAssignedMembers =
                        dishAssign.assigned_member_ids && dishAssign.assigned_member_ids.length > 0
                      const assignedMembersList = hasAssignedMembers
                        ? members.filter((m) => dishAssign.assigned_member_ids?.includes(m.id))
                        : []

                      const isAddingNote =
                        activeNoteDishId?.slotId === slot.id && activeNoteDishId?.dishId === dishAssign.dish_id

                      return (
                        <div
                          key={dishAssign.id}
                          className="p-3 rounded-md border border-slate-200/80 hover:border-slate-300 bg-white transition-colors space-y-2 text-xs"
                        >
                          <div className="flex items-start justify-between">
                            <div className="space-y-1 flex-1 min-w-0 pr-1">
                              <div className="flex items-center space-x-2 flex-wrap">
                                <h4 className="font-medium text-slate-900 text-xs sm:text-sm">
                                  {dishAssign.dish_title}
                                </h4>
                                {/* P002: Badge for alternative dish */}
                                {hasAssignedMembers && (
                                  <span className="text-xs font-medium bg-amber-50 text-amber-800 border border-amber-200 px-2 py-0.5 rounded-md">
                                    {t('today.alternative_for')}{' '}
                                    {assignedMembersList.map((m) => m.name).join(', ')}
                                  </span>
                                )}
                              </div>
                              {dishAssign.notes && (
                                <p className="text-xs text-slate-500">
                                  {dishAssign.notes}
                                </p>
                              )}

                              {/* Course, Status & Tags Badges */}
                              <div className="flex flex-wrap items-center gap-1 pt-0.5">
                                {fullDish?.courses && fullDish.courses.map((c) => (
                                  <span
                                    key={c.id}
                                    className="text-xs font-medium bg-slate-100 text-slate-700 px-2 py-0.5 rounded-md"
                                  >
                                    {getLocalizedCourseName(c.name, t)}
                                  </span>
                                ))}
                                {fullDish?.status && (
                                  <span
                                    className="text-xs font-medium px-2 py-0.5 rounded-full border"
                                    style={{
                                      borderColor: fullDish.status.color || '#94a3b8',
                                      backgroundColor: `${fullDish.status.color || '#94a3b8'}15`,
                                      color: fullDish.status.color || '#334155',
                                    }}
                                  >
                                    {getLocalizedStatusName(fullDish.status, t)}
                                  </span>
                                )}
                                {fullDish?.tags && fullDish.tags.map((tg) => (
                                  <span
                                    key={tg.id || tg.name}
                                    className="text-xs font-medium text-white px-2 py-0.5 rounded-full shadow-2xs"
                                    style={{ backgroundColor: tg.color || '#16a34a' }}
                                  >
                                    {tg.name}
                                  </span>
                                ))}
                              </div>
                            </div>
                            <div className="flex items-center space-x-1 flex-shrink-0 ml-1">
                              {/* Pulsante 1: Modifica Assegnazione Commensali */}
                              <button
                                type="button"
                                onClick={() => handleOpenEditSlotDishModal(slot, dishAssign)}
                                title={t('calendar.edit_dish_assignment_tooltip')}
                                className="p-1 text-slate-400 hover:text-brand-600 hover:bg-slate-100 rounded-md transition-colors cursor-pointer"
                              >
                                <Users className="w-4 h-4" />
                              </button>
                              {/* Pulsante 2: Visualizza / Modifica Dettagli Piatto */}
                              <button
                                type="button"
                                onClick={() => handleOpenDishDetail(dishAssign.dish_id)}
                                title={t('calendar.view_edit_dish_tooltip')}
                                className="p-1 text-slate-400 hover:text-brand-600 hover:bg-slate-100 rounded-md transition-colors cursor-pointer"
                              >
                                <Pencil className="w-4 h-4" />
                              </button>
                              {/* Rimuovi piatto */}
                              <button aria-label={t('common.close')}
                                type="button"
                                onClick={() => onRemoveDish(slot.id, dishAssign.dish_id)}
                                className="p-1 text-slate-400 hover:text-rose-500 hover:bg-rose-50 rounded-md transition-colors cursor-pointer"
                                title={t('today.remove_dish_title')}
                              >
                                <X className="w-4 h-4" />
                              </button>
                            </div>
                          </div>

                          {/* Dish Description from Catalog */}
                          {fullDish?.description && (
                            <div className="p-2 rounded-md bg-slate-50 border border-slate-100 text-slate-700 text-xs leading-relaxed">
                              <p className="whitespace-pre-wrap">{fullDish.description}</p>
                            </div>
                          )}

                          {/* Permanent Dish Recipe Notes from Catalog */}
                          {fullDish?.notes && (
                            <div className="p-2 rounded-md bg-amber-50/50 border border-amber-200/60 text-amber-900 text-xs leading-relaxed">
                              <p className=" whitespace-pre-wrap">{fullDish.notes}</p>
                            </div>
                          )}

                          {/* Recipe Source Link / Reference */}
                          {fullDish?.source && (fullDish.source.source_reference || fullDish.source.source_url) && (
                            <div className="p-2 rounded-md bg-slate-50 border border-slate-200/70 flex items-center justify-between text-xs text-slate-600">
                              <div className="flex items-center space-x-2 truncate text-xs">
                                <Book className="w-4 h-4 text-slate-400 flex-shrink-0" />
                                <span className="font-medium text-slate-700">{t('today.recipe_source')}:</span>
                                <span className="truncate">
                                  {fullDish.source.source_reference || (fullDish.source.source_type_name ? getLocalizedSourceName(fullDish.source.source_type_name, t) : '')}
                                </span>
                              </div>
                              {fullDish.source.source_url && (
                                <a
                                  href={fullDish.source.source_url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="flex items-center space-x-0.5 text-brand-600 hover:text-brand-700 font-medium ml-2 flex-shrink-0 text-xs"
                                >
                                  <span>{t('today.recipe_link')}</span>
                                  <ExternalLink className="w-3 h-3" />
                                </a>
                              )}
                            </div>
                          )}

                          {/* Family Preferences Summary */}
                          {fullDish?.preferences && fullDish.preferences.length > 0 && (
                            <div className="flex items-center space-x-2 flex-wrap text-xs text-slate-500 pt-0.5">
                              <span className="font-medium text-slate-600 text-xs">
                                {t('today.family_preferences')}:
                              </span>
                              <div className="flex flex-wrap gap-1">
                                {fullDish.preferences.map((p) => {
                                  const isFav = p.rating === 'favorite'
                                  const isDis = p.rating === 'dislike'
                                  return (
                                    <span
                                      key={p.member_id}
                                      className={`inline-flex items-center space-x-1 px-2 py-0.5 rounded-md border text-xs ${
                                        isFav
                                          ? 'bg-sky-50 text-sky-800 border-sky-200'
                                          : isDis
                                          ? 'bg-rose-50 text-rose-800 border-rose-200'
                                          : 'bg-slate-50 text-slate-600 border-slate-200'
                                      }`}
                                    >
                                      <span
                                        className="w-2 h-2 rounded-full"
                                        style={{ backgroundColor: p.avatar_color || '#3B82F6' }}
                                      />
                                      <span>{p.member_name}</span>
                                      {isFav && <ThumbsUp className="w-3 h-3 text-sky-600" role="img" aria-label={t('dishes.legend_like')} />}
                                      {isDis && <ThumbsDown className="w-3 h-3 text-rose-600" role="img" aria-label={t('dishes.legend_dislike')} />}
                                      {!isFav && !isDis && <Meh className="w-3 h-3 text-slate-400" role="img" aria-label={t('dishes.legend_neutral')} />}
                                    </span>
                                  )
                                })}
                              </div>
                            </div>
                          )}

                          {/* Smart Compatibility Alert */}
                          {comp.status === 'warning' && (
<CompatibilityStatus status="warning" message={getLocalizedCompatibilityMessage(comp, t)} />
)}

                          {comp.status === 'hit' && (
<CompatibilityStatus status="hit" message={getLocalizedCompatibilityMessage(comp, t)} />
)}

                          {comp.status === 'ok' && !comp.is_conflict && (
<CompatibilityStatus status="ok" message={t('today.all_ok_compatibility')} />
)}

                          {/* J002 / J003: Valutazione facoltativa per questo specifico pasto */}
                          <div className="pt-2 border-t border-slate-100 space-y-1">
                            <div className="flex items-center justify-between">
                              <span className="text-xs font-semibold text-slate-700 block">
                                {t('today.meal_rating')}
                              </span>
                              <span className="text-xs text-slate-400">
                                {t('today.meal_rating_sub')}
                              </span>
                            </div>
                            <div className="flex flex-wrap gap-2">
                              {members.map((m) => {
                                const mealRatingObj = dishAssign.ratings?.find((r) => r.member_id === m.id)
                                const currentMealRating = mealRatingObj?.rating
                                const isThumbsUp = currentMealRating === 'thumbs_up'
                                const isNeutral = currentMealRating === 'neutral'
                                const isThumbsDown = currentMealRating === 'thumbs_down'

                                const handleToggleRating = (targetRating: 'thumbs_up' | 'neutral' | 'thumbs_down') => {
                                  if (currentMealRating === targetRating) {
                                    onDeleteSlotDishRating(slot.id, dishAssign.dish_id, m.id)
                                  } else {
                                    onSetSlotDishRating(slot.id, dishAssign.dish_id, m.id, targetRating)
                                  }
                                }

                                return (
                                  <div
                                    key={m.id}
                                    className={`flex items-center space-x-2 px-2 py-0.5 rounded-md text-xs border transition-colors ${
                                      isThumbsDown
                                        ? 'bg-rose-50/70 border-rose-200 ring-1 ring-rose-100'
                                        : isThumbsUp
                                        ? 'bg-sky-50/70 border-sky-200 ring-1 ring-sky-100'
                                        : isNeutral
                                        ? 'bg-emerald-50/70 border-emerald-200 ring-1 ring-emerald-100'
                                        : 'bg-slate-50 border-slate-200/80'
                                    }`}
                                  >
                                    <span
                                      className="w-2 h-2 rounded-full flex-shrink-0"
                                      style={{ backgroundColor: m.avatar_color || '#3B82F6' }}
                                    />
                                    <span className="font-medium text-slate-800 text-xs">{m.name}:</span>

                                    {/* 3 State Toggle Buttons */}
                                    <div className="flex items-center rounded-md border border-slate-200 overflow-hidden bg-white">
                                      {/* Piace (like - Blu sfumato) */}
                                      <button
                                        type="button"
                                        onClick={() => handleToggleRating('thumbs_up')}
                                        title={t('today.rating_liked_title', { name: m.name })}
                                        className={`px-2 py-0.5 flex items-center transition-colors text-xs ${
                                          isThumbsUp
                                            ? 'bg-sky-500 text-white font-semibold ring-1 ring-sky-500'
                                            : 'text-slate-400 hover:text-sky-600 hover:bg-sky-50'
                                        }`}
                                      >
                                        <ThumbsUp className="w-3 h-3" />
                                      </button>

                                      {/* Neutro (neutral - Verde) */}
                                      <button
                                        type="button"
                                        onClick={() => handleToggleRating('neutral')}
                                        title={t('today.rating_neutral_title', { name: m.name })}
                                        className={`px-2 py-0.5 flex items-center transition-colors text-xs ${
                                          isNeutral
                                            ? 'bg-emerald-600 text-white font-semibold ring-1 ring-emerald-600'
                                            : 'text-slate-400 hover:text-emerald-700 hover:bg-emerald-50'
                                        }`}
                                      >
                                        <Meh className="w-3 h-3" />
                                      </button>

                                      {/* Non piace (dislike - Rosso sfumato) */}
                                      <button
                                        type="button"
                                        onClick={() => handleToggleRating('thumbs_down')}
                                        title={t('today.rating_disliked_title', { name: m.name })}
                                        className={`px-2 py-0.5 flex items-center transition-colors text-xs ${
                                          isThumbsDown
                                            ? 'bg-rose-400 text-white font-semibold ring-1 ring-rose-400'
                                            : 'text-slate-400 hover:text-rose-500 hover:bg-rose-50'
                                        }`}
                                      >
                                        <ThumbsDown className="w-3 h-3" />
                                      </button>
                                    </div>
                                  </div>
                                )
                              })}
                            </div>
                          </div>

                          {/* Notes List for this consumption */}
                          <div className="pt-1 border-t border-slate-100 space-y-1">
                            <div className="flex items-center justify-between text-xs text-slate-400">
                              <span className="flex items-center space-x-1">
                                <MessageSquare className="w-3 h-3" />
                                <span>{t('today.notes_count', { count: dishAssign.notes_list?.length || 0 })}</span>
                              </span>
                              {!isAddingNote && (
                                <button
                                  type="button"
                                  onClick={() => {
                                    setActiveNoteDishId({ slotId: slot.id, dishId: dishAssign.dish_id })
                                    setNoteText('')
                                  }}
                                  className="text-brand-600 hover:text-brand-700 font-medium"
                                >
                                  {t('today.add_note')}
                                </button>
                              )}
                            </div>

                            {dishAssign.notes_list && dishAssign.notes_list.length > 0 && (
                              <div className="space-y-0.5">
                                {dishAssign.notes_list.map((n) => (
                                  <div
                                    key={n.id}
                                    className="p-1 rounded-md bg-slate-50 border border-slate-200/60 flex items-start justify-between text-xs"
                                  >
                                    <p className="text-slate-700 whitespace-pre-wrap flex-1">{n.note}</p>
                                    <button
                                      type="button"
                                      onClick={() => onDeleteSlotDishNote(slot.id, dishAssign.dish_id, n.id)}
                                      className="text-slate-400 hover:text-rose-500 ml-1 p-0.5"
                                      title={t('today.delete_note_title')}
                                    >
                                      <X className="w-3 h-3" />
                                    </button>
                                  </div>
                                ))}
                              </div>
                            )}

                            {/* Inline Add Note Input */}
                            {isAddingNote && (
                              <div className="flex items-center space-x-1 pt-0.5">
                                <input
                                  type="text"
                                  autoFocus
                                  value={noteText}
                                  onChange={(e) => setNoteText(e.target.value)}
                                  placeholder={t('today.note_placeholder')}
                                  className="flex-1 px-2 py-0.5 text-xs rounded-md border border-slate-300 focus:outline-none focus:ring-1 focus:ring-brand-500"
                                  onKeyDown={(e) => {
                                    if (e.key === 'Enter') {
                                      e.preventDefault()
                                      handleSaveNote(slot.id, dishAssign.dish_id)
                                    }
                                  }}
                                />
                                <button
                                  type="button"
                                  onClick={() => handleSaveNote(slot.id, dishAssign.dish_id)}
                                  className="px-2 py-0.5 bg-brand-600 text-white font-medium text-xs rounded-md hover:bg-brand-700"
                                >
                                  {t('today.save')}
                                </button>
                                <button aria-label={t('common.close')}
                                  type="button"
                                  onClick={() => setActiveNoteDishId(null)}
                                  className="px-2 py-0.5 text-slate-500 hover:bg-slate-100 text-xs rounded-md"
                                >
                                  <X className="w-4 h-4" />
                                </button>
                              </div>
                            )}
                          </div>
                        </div>
                      )
                    })
                  )}
                </div>
              </div>
            )
          })}
        </div>
      )}

      {/* Edit Slot Dish Diners Modal */}
      {editingSlotDish && (
        <EditSlotDishModal
          isOpen={true}
          onClose={() => setEditingSlotDish(null)}
          slotId={editingSlotDish.slotId}
          slotDate={editingSlotDish.slotDate}
          mealTypeName={editingSlotDish.mealTypeName}
          dishId={editingSlotDish.dishId}
          dishTitle={editingSlotDish.dishTitle}
          assignedMemberIds={editingSlotDish.assignedMemberIds}
          members={members}
          onSave={async (slotId, dishId, targetMemberIds) => {
            if (onUpdateSlotDish) {
              await onUpdateSlotDish(slotId, dishId, targetMemberIds)
            }
          }}
        />
      )}

      {/* Dish View & Edit Modal */}
      {editingDishForDetail && (
        <DishModal
          isOpen={true}
          onClose={() => setEditingDishForDetail(null)}
          dish={editingDishForDetail}
          courses={courses || []}
          statuses={statuses || []}
          sources={sources || []}
          availableTags={availableTags || []}
          dishes={dishes || []}
          onSave={async (payload, dishId) => {
            if (dishId && onUpdateDish) {
              await onUpdateDish(dishId, payload)
            }
            setEditingDishForDetail(null)
          }}
          onSetPreference={onSetPreference}
        />
      )}
    </div>
  )
}
