import { useState, useEffect, useCallback, useMemo, type SetStateAction } from 'react'
import { useTranslation } from 'react-i18next'
import { reportError, clearReportedError } from './notify'
import { ErrorToast } from './components/ErrorToast'
import { api, getToken, clearToken, setUnauthorizedHandler } from './api'
import {
  Household,
  AuthUser,
  Member,
  MealType,
  DishStatus,
  CourseType,
  SourceType,
  Tag,
  Dish,
  MealSlot,
  DefaultAttendanceData,
  OverwritePreview,
} from './types'
import { formatDate, getWeekRangeContaining, parseDate } from './dateUtils'
import { Navbar } from './components/Navbar'
import { SideNav } from './components/SideNav'
import { useSection } from './useSection'
import { useNavPanel } from './useNavPanel'
import { AuthModal } from './components/AuthModal'
import { ChangePasswordModal } from './components/ChangePasswordModal'
import { TodayView } from './components/TodayView'
import { CalendarView } from './components/CalendarView'
import { DishesView } from './components/DishesView'
import { MembersView } from './components/MembersView'
import { DefaultAttendanceView } from './components/DefaultAttendanceView'
import { Loader2 } from 'lucide-react'
import { useSelectedDaySlots } from './useSelectedDaySlots'

export function App() {
  const { t } = useTranslation()
  const [household, setHousehold] = useState<Household | null>(null)
  const [user, setUser] = useState<AuthUser | null>(null)
  const [changePasswordOpen, setChangePasswordOpen] = useState(false)
  const [loading, setLoading] = useState(true)
  // The section, the day, the week and the open dish live in the URL (#179, #182): refresh and back/forward keep
  // them. The last visited section is remembered per user, so nothing is stored before the user is known (#183).
  const [activeTab, setActiveTab, route] = useSection(user?.id ?? null)
  const nav = useNavPanel()

  // Domain state
  const [members, setMembers] = useState<Member[]>([])
  const [mealTypes, setMealTypes] = useState<MealType[]>([])
  const [statuses, setStatuses] = useState<DishStatus[]>([])
  const [courses, setCourses] = useState<CourseType[]>([])
  const [sources, setSources] = useState<SourceType[]>([])
  const [tags, setTags] = useState<Tag[]>([])
  const [dishes, setDishes] = useState<Dish[]>([])
  const [calendarSlots, setCalendarSlots] = useState<MealSlot[]>([])
  // Bumped after every change to meal data, so "Today's Table" refetches a day outside the loaded week (#76).
  // Loading another week does not bump it (that changes what is shown, not the data).
  const [calendarVersion, setCalendarVersion] = useState(0)
  // Counts sign-outs: part of the Today's Table cache scope, so no cached day survives a sign-out (#76).
  const [signOuts, setSignOuts] = useState(0)
  // The data load failed (#156): without this the pages would read as "no data". `dataReady` = loaded at least once.
  const [loadError, setLoadError] = useState(false)
  const [dataReady, setDataReady] = useState(false)
  const [defaultAttendance, setDefaultAttendance] = useState<DefaultAttendanceData | null>(null)

  // P005: Week start day preference (1=Lunedì, 6=Sabato, 0=Domenica, -1=Oggi)
  const [weekStartDay, setWeekStartDay] = useState<number>(() => {
    const saved = localStorage.getItem('menu_design_week_start_day')
    return saved !== null ? parseInt(saved, 10) : 1
  })

  const todayStr = formatDate(new Date())

  // Calendar date range (7 days): the week starting at `?from=`, else the one containing today aligned with weekStartDay
  const { startDate, endDate } = useMemo(() => {
    if (route.from) {
      const end = parseDate(route.from)
      end.setDate(end.getDate() + 6)
      return { startDate: route.from, endDate: formatDate(end) }
    }
    return getWeekRangeContaining(new Date(), weekStartDay)
    // todayStr: the current week moves on at midnight
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [route.from, weekStartDay, todayStr])

  const handleDateRangeChange = (start: string) => {
    route.setFrom(start)
  }

  const handleChangeWeekStartDay = (newStartDay: number) => {
    setWeekStartDay(newStartDay)
    localStorage.setItem('menu_design_week_start_day', String(newStartDay))
    route.setFrom(null)
  }

  const handleResetToCurrentWeek = () => {
    route.setFrom(null)
  }

  // "Today's Table" day navigation (#73): independent from the calendar range.
  // The day is the URL's `?date=`; without it, today. "Today" removes the parameter.
  const selectedDate = route.date ?? todayStr
  const setSelectedDate = (date: string) => route.setDate(date === todayStr ? null : date)
  const fetchDay = useCallback((date: string) => api.getCalendar(date, date), [])
  const selectedDaySlots = useSelectedDaySlots({
    scope: household ? `${signOuts}:${household.id}` : null,
    selectedDate,
    startDate,
    endDate,
    calendarSlots,
    calendarVersion,
    fetchDay,
  })

  // Initial load: verify auth
  useEffect(() => {
    const token = getToken()
    if (!token) {
      setLoading(false)
      return
    }

    api
      .getMe()
      .then(({ user: me, ...data }) => {
        setHousehold(data)
        setUser(me)
      })
      .catch(() => {
        clearToken()
        setHousehold(null)
        setUser(null)
      })
      .finally(() => {
        setLoading(false)
      })
  }, [])

  // Load domain data when household authenticated
  const mustChangePassword = user?.must_change_password ?? false
  const loadDomainData = useCallback(async () => {
    // With a temporary password every data route answers 403: load once the user has chosen their own.
    if (!household || mustChangePassword) return

    try {
      const [membersData, mealTypesData, statusesData, coursesData, sourcesData, tagsData, dishesData, calendarData] =
        await Promise.all([
          api.getMembers(),
          api.getMealTypes(),
          api.getStatuses(),
          api.getCourses(),
          api.getSources(),
          api.getTags(),
          api.getDishes(),
          api.getCalendar(startDate, endDate),
        ])

      setMembers(membersData)
      setMealTypes(mealTypesData)
      setStatuses(statusesData)
      setCourses(coursesData)
      setSources(sourcesData)
      setTags(tagsData)
      setDishes(dishesData)
      setCalendarSlots(calendarData)
      setLoadError(false)
      setDataReady(true)
    } catch (err) {
      console.error('Failed to load application data:', err)
      setLoadError(true)
    }
  }, [household, mustChangePassword, startDate, endDate])

  // Calendar refresh after a change to meal data: also invalidates the days cached outside the week (#76).
  const applyCalendarSlots = (action: SetStateAction<MealSlot[]>) => {
    setCalendarSlots(action)
    setCalendarVersion((v) => v + 1)
  }

  // Full reload after dish changes made elsewhere (import, catalog edits): dish data shown in meals may change.
  const refreshDomainData = useCallback(async () => {
    await loadDomainData()
    setCalendarVersion((v) => v + 1)
  }, [loadDomainData])

  useEffect(() => {
    if (household) {
      loadDomainData()
    }
  }, [household, loadDomainData])

  // Default attendance feeds the "assign to this meal" button of the planner: refresh it whenever the planner opens
  useEffect(() => {
    if (!household || activeTab !== 'calendar') return
    let cancelled = false
    api
      .getDefaultAttendance()
      .then((data) => {
        if (!cancelled) setDefaultAttendance(data)
      })
      .catch((err) => reportError('Failed to load default attendance:', err))
    return () => {
      cancelled = true
    }
  }, [household, activeTab])

  // The server ended the session (token revoked, user deactivated): back to the login screen.
  const { resetToRoot } = route
  useEffect(() => {
    setUnauthorizedHandler(() => {
      // Like an explicit log out: whoever signs in next starts from `/`, not from this session's day, week or dish
      resetToRoot()
      setHousehold(null)
      setUser(null)
      setChangePasswordOpen(false)
      setCalendarSlots([])
      setSignOuts((n) => n + 1)
    })
    return () => setUnauthorizedHandler(null)
  }, [resetToRoot])

  const handleLogout = () => {
    clearToken()
    // The next sign-in starts from `/` (its own last section), not from this user's day, week or catalogue entry
    route.resetToRoot()
    setHousehold(null)
    setUser(null)
    setChangePasswordOpen(false)
    // Never show this household's week to the next one while its data loads (#76 review)
    setCalendarSlots([])
    setLoadError(false)
    setDataReady(false)
    clearReportedError()
    setSignOuts((n) => n + 1)
  }

  // Attendance Toggle (Exception-based)
  const handleToggleAttendance = async (slotId: number, memberId: number, isCurrentlyAbsent: boolean) => {
    try {
      // If currently absent, set is_attending to true (clear absence)
      // If currently attending, set is_attending to false (record exception)
      const targetState = isCurrentlyAbsent ? true : false
      await api.toggleAttendance(slotId, memberId, targetState)
      // Refresh calendar slots to re-evaluate real-time compatibility alerts!
      const updatedCalendar = await api.getCalendar(startDate, endDate)
      applyCalendarSlots(updatedCalendar)
    } catch (err) {
      reportError('Failed to toggle attendance:', err)
    }
  }

  // Save Slot Attendance (Batch update based on absent_member_ids diff)
  const handleSaveSlotAttendance = async (slotId: number, targetAbsentIds: number[]) => {
    try {
      const slot = calendarSlots.find((s) => s.id === slotId)
      if (!slot) return

      const prevAbsentSet = new Set(slot.absent_member_ids || [])
      const targetAbsentSet = new Set(targetAbsentIds)

      // Find members whose attendance state changed
      const changes: Promise<any>[] = []
      for (const m of members) {
        const wasAbsent = prevAbsentSet.has(m.id)
        const willBeAbsent = targetAbsentSet.has(m.id)
        if (wasAbsent !== willBeAbsent) {
          // targetState: true = clear absence, false = record absence exception
          changes.push(api.toggleAttendance(slotId, m.id, !willBeAbsent))
        }
      }

      if (changes.length > 0) {
        await Promise.all(changes)
        const updatedCalendar = await api.getCalendar(startDate, endDate)
        applyCalendarSlots(updatedCalendar)
      }
    } catch (err) {
      reportError('Failed to update slot attendance:', err)
      throw err
    }
  }

  // Weekly default attendance (S33): preview what would be overwritten, then apply to the displayed range
  const handlePreviewDefaults = (): Promise<OverwritePreview> => api.previewDefaultOverwrite(startDate, endDate)

  const handleApplyDefaults = async () => {
    await api.applyDefaultAttendance(startDate, endDate)
    const updatedCalendar = await api.getCalendar(startDate, endDate)
    applyCalendarSlots(updatedCalendar)
  }

  // Assign Dish to Slot (supports alternative dishes with assigned_member_ids)
  const handleAssignDish = async (slotId: number, dishId?: number, assignedMemberIds?: number[]) => {
    if (!dishId) {
      setActiveTab('calendar')
      return
    }
    try {
      await api.assignDishToSlot(slotId, { dish_id: dishId, assigned_member_ids: assignedMemberIds })
      const updatedCalendar = await api.getCalendar(startDate, endDate)
      applyCalendarSlots(updatedCalendar)
    } catch (err) {
      reportError('Failed to assign dish:', err)
    }
  }

  // Update Slot Dish Diners / Alternative Dish (Issue #9)
  const handleUpdateSlotDish = async (slotId: number, dishId: number, assignedMemberIds?: number[]) => {
    try {
      await api.updateSlotDish(slotId, dishId, { assigned_member_ids: assignedMemberIds })
      const updatedCalendar = await api.getCalendar(startDate, endDate)
      applyCalendarSlots(updatedCalendar)
    } catch (err) {
      reportError('Failed to update slot dish:', err)
      throw err
    }
  }

  // Reload the visible calendar; failures are logged, never thrown (used after removals).
  const refreshCalendarQuietly = async () => {
    try {
      applyCalendarSlots(await api.getCalendar(startDate, endDate))
    } catch (err) {
      reportError('Failed to reload calendar:', err)
    }
  }

  // Remove Dish from Slot
  const handleRemoveDish = async (slotId: number, dishId: number) => {
    try {
      await api.removeDishFromSlot(slotId, dishId)
    } catch (err) {
      // A 404 means it was already gone (double click, stale view): refresh anyway to realign (#86).
      reportError('Failed to remove dish:', err)
    }
    await refreshCalendarQuietly()
  }

  // Add Note to Slot Dish (J001)
  const handleAddSlotDishNote = async (slotId: number, dishId: number, note: string) => {
    try {
      await api.addSlotDishNote(slotId, dishId, note)
      const updatedCalendar = await api.getCalendar(startDate, endDate)
      applyCalendarSlots(updatedCalendar)
    } catch (err) {
      reportError('Failed to add note:', err)
    }
  }

  // Delete Note from Slot Dish (J001)
  const handleDeleteSlotDishNote = async (slotId: number, dishId: number, noteId: number) => {
    try {
      await api.deleteSlotDishNote(slotId, dishId, noteId)
    } catch (err) {
      // A 404 means it was already gone (double click, stale view): refresh anyway to realign (#86).
      reportError('Failed to delete note:', err)
    }
    await refreshCalendarQuietly()
  }

  // Set Meal Rating for a Dish in a Specific Slot (J002)
  const handleSetSlotDishRating = async (
    slotId: number,
    dishId: number,
    memberId: number,
    rating: 'thumbs_up' | 'neutral' | 'thumbs_down'
  ) => {
    try {
      await api.setSlotDishRating(slotId, dishId, memberId, rating)
      const updatedCalendar = await api.getCalendar(startDate, endDate)
      applyCalendarSlots(updatedCalendar)
    } catch (err) {
      reportError('Failed to set meal rating:', err)
    }
  }

  // Delete/Toggle Off Meal Rating for a Dish (J003)
  const handleDeleteSlotDishRating = async (slotId: number, dishId: number, memberId: number) => {
    try {
      await api.deleteSlotDishRating(slotId, dishId, memberId)
    } catch (err) {
      // A 404 means it was already gone (double click, stale view): refresh anyway to realign (#86).
      reportError('Failed to delete meal rating:', err)
    }
    await refreshCalendarQuietly()
  }

  // Add Custom Slot (e.g. Brunch, Merenda)
  const handleAddCustomSlot = async (date: string, mealTypeId: number) => {
    try {
      await api.createCustomSlot({ date, meal_type_id: mealTypeId })
      const updatedCalendar = await api.getCalendar(startDate, endDate)
      applyCalendarSlots(updatedCalendar)
    } catch (err) {
      reportError('Failed to create custom slot:', err)
    }
  }

  // Delete Slot
  const handleDeleteSlot = async (slotId: number) => {
    try {
      await api.deleteSlot(slotId)
      const updatedCalendar = await api.getCalendar(startDate, endDate)
      applyCalendarSlots(updatedCalendar)
    } catch (err) {
      reportError('Failed to delete slot:', err)
    }
  }

  // Create Dish
  const handleCreateDish = async (payload: Parameters<typeof api.createDish>[0]) => {
    const newDish = await api.createDish(payload)
    const [dishesData, calendarData, tagsData] = await Promise.all([
      api.getDishes(),
      api.getCalendar(startDate, endDate),
      api.getTags(),
    ])
    setDishes(dishesData)
    applyCalendarSlots(calendarData)
    setTags(tagsData)
    return newDish
  }

  // Delete Meal Type Slots for the current week range (P009)
  const handleDeleteMealTypeSlots = async (mealTypeId: number) => {
    try {
      await api.deleteSlotsByMealType(mealTypeId, startDate, endDate)
      const updatedCalendar = await api.getCalendar(startDate, endDate)
      applyCalendarSlots(updatedCalendar)
    } catch (err) {
      reportError('Failed to delete meal type slots:', err)
    }
  }

  // Update/Delete Meal Slot Notes (P010)
  const handleUpdateSlotNotes = async (slotId: number, notes: string | null) => {
    try {
      const updatedSlot = await api.updateSlotNotes(slotId, notes)
      applyCalendarSlots((prev) => prev.map((s) => (s.id === slotId ? updatedSlot : s)))
    } catch (err) {
      reportError('Failed to update slot notes:', err)
    }
  }

  // Update Dish (G001/D004)
  const handleUpdateDish = async (dishId: number, payload: Parameters<typeof api.updateDish>[1]) => {
    await api.updateDish(dishId, payload)
    const [dishesData, calendarData, tagsData] = await Promise.all([
      api.getDishes(),
      api.getCalendar(startDate, endDate),
      api.getTags(),
    ])
    setDishes(dishesData)
    applyCalendarSlots(calendarData)
    setTags(tagsData)
  }

  // Delete Dish
  const handleDeleteDish = async (dishId: number) => {
    await api.deleteDish(dishId)
    const [dishesData, calendarData, tagsData] = await Promise.all([
      api.getDishes(),
      api.getCalendar(startDate, endDate),
      api.getTags(),
    ])
    setDishes(dishesData)
    applyCalendarSlots(calendarData)
    setTags(tagsData)
  }

  // Set Member Preference
  const handleSetPreference = async (dishId: number, memberId: number, rating: 'favorite' | 'neutral' | 'dislike') => {
    await api.setPreference(dishId, memberId, rating)
    const [dishesData, calendarData] = await Promise.all([
      api.getDishes(),
      api.getCalendar(startDate, endDate),
    ])
    setDishes(dishesData)
    applyCalendarSlots(calendarData)
  }

  // Add Member
  const handleAddMember = async (payload: Parameters<typeof api.createMember>[0]) => {
    await api.createMember(payload)
    const [membersData, dishesData, calendarData] = await Promise.all([
      api.getMembers(),
      api.getDishes(),
      api.getCalendar(startDate, endDate),
    ])
    setMembers(membersData)
    setDishes(dishesData)
    applyCalendarSlots(calendarData)
  }

  // Update Member (G001)
  const handleUpdateMember = async (id: number, payload: Parameters<typeof api.updateMember>[1]) => {
    await api.updateMember(id, payload)
    const [membersData, dishesData, calendarData] = await Promise.all([
      api.getMembers(),
      api.getDishes(),
      api.getCalendar(startDate, endDate),
    ])
    setMembers(membersData)
    setDishes(dishesData)
    applyCalendarSlots(calendarData)
  }

  // Delete Member
  const handleDeleteMember = async (id: number) => {
    await api.deleteMember(id)
    const [membersData, dishesData, calendarData] = await Promise.all([
      api.getMembers(),
      api.getDishes(),
      api.getCalendar(startDate, endDate),
    ])
    setMembers(membersData)
    setDishes(dishesData)
    applyCalendarSlots(calendarData)
  }

  // Members changed by the user management section (a member created, linked or freed).
  const handleRefreshMembers = async () => {
    setMembers(await api.getMembers())
  }

  // The logged-in user's own role or state changed through the user management section.
  const handleRefreshCurrentUser = async () => {
    const { user: me } = await api.getMe()
    setUser(me)
  }

  const userName = members.find((m) => m.id === user?.member_id)?.name ?? null

  if (loading) {
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center">
        <Loader2 className="w-8 h-8 text-brand-600 animate-spin" />
      </div>
    )
  }

  // Unauthenticated: Show Auth Modal
  if (!household) {
    return (
      <AuthModal
        onSuccess={(h, u) => {
          setHousehold(h)
          setUser(u)
          // A fresh login always starts with the navigation panel closed (#179)
          nav.collapseDesktop()
          nav.closeMobile()
        }}
      />
    )
  }

  // Temporary password (set by an owner): nothing else is usable until the user chooses their own.
  if (user?.must_change_password) {
    return <ChangePasswordModal forced onSuccess={setUser} onLogout={handleLogout} />
  }

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 flex flex-col font-sans print:min-h-0 print:h-full print:max-h-full print:overflow-hidden print:bg-white">
      <Navbar
        household={household}
        user={user}
        userName={userName}
        desktopOpen={nav.desktopOpen}
        mobileOpen={nav.mobileOpen}
        onToggleDesktop={nav.toggleDesktop}
        onToggleMobile={nav.toggleMobile}
        onGoHome={() => setActiveTab('today')}
      />

      <div className="flex flex-1 min-w-0 print:block print:h-full print:overflow-hidden">
      <SideNav
        activeSection={activeTab}
        onSelectSection={setActiveTab}
        desktopOpen={nav.desktopOpen}
        mobileOpen={nav.mobileOpen}
        onCloseMobile={nav.closeMobile}
        user={user}
        userName={userName}
        onLogout={handleLogout}
        onChangePassword={() => setChangePasswordOpen(true)}
      />

      <div className="flex-1 min-w-0 flex flex-col print:block print:h-full">

      {changePasswordOpen && (
        <ChangePasswordModal
          onSuccess={(u) => { setUser(u); setChangePasswordOpen(false) }}
          onClose={() => setChangePasswordOpen(false)}
        />
      )}

      <ErrorToast />

      {loadError && (
        <div role="alert" className="max-w-full xl:max-w-[1552px] w-full mx-auto px-2 sm:px-3 pt-2 print:hidden">
          <div className="flex items-center justify-between gap-3 p-3 bg-rose-50 border border-rose-200 rounded-lg text-rose-700 text-xs font-medium">
            <span>{t('errors.load_failed')}</span>
            <button
              type="button"
              onClick={() => { void loadDomainData() }}
              className="px-3 py-1 rounded-lg bg-white border border-rose-200 text-rose-700 hover:bg-rose-100 text-xs font-medium flex-shrink-0"
            >
              {t('common.retry')}
            </button>
          </div>
        </div>
      )}

      {/* Until the first load succeeds, a failed load shows only the banner: empty pages would read as "no data". */}
      <main hidden={loadError && !dataReady} className="flex-1 max-w-full xl:max-w-[1552px] w-full min-w-0 mx-auto px-2 sm:px-3 pt-2 pb-6 sm:pb-4 print:p-0 print:m-0 print:max-w-none print:w-full print:h-full print:overflow-hidden">
        {activeTab === 'today' && (
          <TodayView
            slots={selectedDaySlots ?? []}
            loadingDay={selectedDaySlots === null}
            selectedDate={selectedDate}
            todayStr={todayStr}
            onSelectedDateChange={setSelectedDate}
            members={members}
            dishes={dishes}
            statuses={statuses}
            courses={courses}
            sources={sources}
            availableTags={tags}
            onToggleAttendance={handleToggleAttendance}
            onAssignDish={(slotId) => {
              setActiveTab('calendar')
              console.log(slotId)
            }}
            onUpdateSlotNotes={handleUpdateSlotNotes}
            onUpdateSlotDish={handleUpdateSlotDish}
            onUpdateDish={handleUpdateDish}
            onSetPreference={handleSetPreference}
            onRemoveDish={handleRemoveDish}
            onAddSlotDishNote={handleAddSlotDishNote}
            onDeleteSlotDishNote={handleDeleteSlotDishNote}
            onSetSlotDishRating={handleSetSlotDishRating}
            onDeleteSlotDishRating={handleDeleteSlotDishRating}
          />
        )}

        {activeTab === 'calendar' && (
          <CalendarView
            householdName={household?.name}
            slots={calendarSlots}
            members={members}
            dishes={dishes}
            mealTypes={mealTypes}
            courses={courses}
            statuses={statuses}
            startDate={startDate}
            endDate={endDate}
            weekStartDay={weekStartDay}
            onChangeWeekStartDay={handleChangeWeekStartDay}
            onResetToCurrentWeek={handleResetToCurrentWeek}
            onDateRangeChange={handleDateRangeChange}
            onAddCustomSlot={handleAddCustomSlot}
            onDeleteSlot={handleDeleteSlot}
            onDeleteMealTypeSlots={handleDeleteMealTypeSlots}
            onUpdateSlotNotes={handleUpdateSlotNotes}
            onSaveSlotAttendance={handleSaveSlotAttendance}
            defaultAbsences={defaultAttendance?.absences}
            onPreviewDefaults={handlePreviewDefaults}
            onApplyDefaults={handleApplyDefaults}
            onAssignDish={handleAssignDish}
            onUpdateSlotDish={handleUpdateSlotDish}
            onCreateDish={handleCreateDish}
            onRemoveDish={handleRemoveDish}
            onAddSlotDishNote={handleAddSlotDishNote}
            onDeleteSlotDishNote={handleDeleteSlotDishNote}
            onSetSlotDishRating={handleSetSlotDishRating}
            onDeleteSlotDishRating={handleDeleteSlotDishRating}
            onUpdateDish={handleUpdateDish}
            onSetPreference={handleSetPreference}
            sources={sources}
            availableTags={tags}
          />
        )}

        {activeTab === 'dishes' && (
          <DishesView
            dishes={dishes}
            statuses={statuses}
            courses={courses}
            sources={sources}
            availableTags={tags}
            onCreateDish={handleCreateDish}
            onUpdateDish={handleUpdateDish}
            onDeleteDish={handleDeleteDish}
            onSetPreference={handleSetPreference}
            onRefreshDishes={refreshDomainData}
            openDishId={route.dishId}
            dishesReady={dataReady}
            onOpenDish={route.openDish}
            onCloseDish={route.closeDish}
            onDishMissing={route.rejectDish}
            dishNotFound={route.dishNotFound}
            onDismissDishNotice={route.dismissDishNotice}
          />
        )}

        {activeTab === 'defaults' && (
          <DefaultAttendanceView
            members={members}
            weekStartDay={weekStartDay}
            onSaved={(data) => setDefaultAttendance(data)}
          />
        )}

        {activeTab === 'members' && (
          <MembersView
            members={members}
            onAddMember={handleAddMember}
            onUpdateMember={handleUpdateMember}
            onDeleteMember={handleDeleteMember}
            currentUser={user}
            onMembersChanged={handleRefreshMembers}
            onCurrentUserChanged={handleRefreshCurrentUser}
          />
        )}
      </main>
      </div>
      </div>
    </div>
  )
}

export default App
