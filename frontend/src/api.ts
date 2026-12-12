import {
  AuthSession,
  Me,
  ManagedUser,
  ManagedUserUpdate,
  Member,
  MealType,
  DishStatus,
  CourseType,
  SourceType,
  Tag,
  Dish,
  MealSlot,
  MealSlotAttendance,
  DefaultAbsenceEntry,
  DefaultAttendanceData,
  OverwritePreview,
  SlotDishNote,
  DishImportResult,
} from './types'
import { parseApiError } from './errorUtils'
import i18n from './i18n'

const TOKEN_KEY = 'menu_design_jwt_token'

export const getToken = (): string | null => localStorage.getItem(TOKEN_KEY)
export const setToken = (token: string): void => localStorage.setItem(TOKEN_KEY, token)
export const clearToken = (): void => localStorage.removeItem(TOKEN_KEY)

// The app registers what to do when the server rejects the stored token (revoked by a password change made
// elsewhere, user deactivated, expired): without it the UI would stay "logged in" over data that no longer loads.
let unauthorizedHandler: (() => void) | null = null
export const setUnauthorizedHandler = (handler: (() => void) | null): void => {
  unauthorizedHandler = handler
}

async function request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
  const token = getToken()
  const headers = new Headers(options.headers || {})

  if (!headers.has('Content-Type') && !(options.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json')
  }

  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }

  let response: Response
  try {
    response = await fetch(`/api/v1${endpoint}`, {
      ...options,
      headers,
    })
  } catch (netErr: unknown) {
    throw new Error(i18n.t('errors.network_error'))
  }

  if (response.status === 401) {
    clearToken()
    // Only a request that carried a token means a session ended (a wrong password at login has none).
    if (token) unauthorizedHandler?.()
  }

  if (!response.ok) {
    let errorDetail = ''
    try {
      const errorJson = await response.json()
      errorDetail = parseApiError(response.status, errorJson)
    } catch {
      errorDetail = parseApiError(response.status, null)
    }
    throw new Error(errorDetail)
  }

  if (response.status === 204) {
    return null as unknown as T
  }

  return response.json()
}

export const api = {
  // Auth
  register: (payload: { name: string; email: string; password: string; member_name?: string; invite_code?: string }) =>
    request<AuthSession>('/auth/register', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  login: (payload: { email: string; password: string }) =>
    request<AuthSession>('/auth/login', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getMe: () => request<Me>('/auth/me'),

  changePassword: (payload: { current_password: string; new_password: string }) =>
    request<AuthSession>('/auth/change-password', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  // Users of the household (owner only)
  getUsers: () => request<ManagedUser[]>('/users'),
  createUser: (payload: {
    email: string
    password: string
    role: 'owner' | 'member'
    member_id?: number
    new_member_name?: string
    new_member_is_child?: boolean
  }) => request<ManagedUser>('/users', { method: 'POST', body: JSON.stringify(payload) }),
  updateUser: (id: number, payload: { role?: 'owner' | 'member'; is_active?: boolean; member_id?: number }) =>
    request<ManagedUserUpdate>(`/users/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  resetUserPassword: (id: number, password: string) =>
    request<null>(`/users/${id}/reset-password`, { method: 'POST', body: JSON.stringify({ password }) }),
  deleteUser: (id: number) => request<null>(`/users/${id}`, { method: 'DELETE' }),

  // Members
  getMembers: () => request<Member[]>('/members'),
  createMember: (payload: { name: string; avatar_color?: string; is_child?: boolean }) =>
    request<Member>('/members', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateMember: (id: number, payload: { name?: string; avatar_color?: string; is_child?: boolean }) =>
    request<Member>(`/members/${id}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  deleteMember: (id: number) =>
    request<void>(`/members/${id}`, {
      method: 'DELETE',
    }),

  // Taxonomies
  getMealTypes: () => request<MealType[]>('/taxonomies/meal-types'),
  getStatuses: () => request<DishStatus[]>('/taxonomies/statuses'),
  getCourses: () => request<CourseType[]>('/taxonomies/courses'),
  createCourse: (payload: { name: string; sort_order?: number }) =>
    request<CourseType>('/taxonomies/courses', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getSources: () => request<SourceType[]>('/taxonomies/sources'),

  // Tags (Issue #7)
  getTags: () => request<Tag[]>('/taxonomies/tags'),
  createTag: (payload: { name: string; color?: string }) =>
    request<Tag>('/taxonomies/tags', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateTag: (id: number, payload: { name?: string; color?: string }) =>
    request<Tag>(`/taxonomies/tags/${id}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  deleteTag: (id: number) =>
    request<void>(`/taxonomies/tags/${id}`, {
      method: 'DELETE',
    }),

  // Dishes & Preferences
  getDishes: (params?: { status_id?: number; course_id?: number; search?: string; tag_id?: number[] }) => {
    const query = new URLSearchParams()
    if (params?.status_id) query.set('status_id', params.status_id.toString())
    if (params?.course_id) query.set('course_id', params.course_id.toString())
    if (params?.search && params.search.trim()) query.set('search', params.search.trim())
    if (params?.tag_id) {
      params.tag_id.forEach((tid) => query.append('tag_id', tid.toString()))
    }
    return request<Dish[]>(`/dishes?${query.toString()}`)
  },
  createDish: (payload: {
    title: string
    description?: string
    notes?: string
    status_id: number
    course_ids: number[]
    tags?: Array<{ name: string; color?: string }>
    source_type_id?: number
    source_reference?: string
    source_url?: string
  }) =>
    request<Dish>('/dishes', {
      method: 'POST',
      body: JSON.stringify({
        ...payload,
        title: payload.title.trim(),
      }),
    }),
  updateDish: (id: number, payload: Partial<{
    title: string
    description: string
    notes: string
    status_id: number
    course_ids: number[]
    tags: Array<{ name: string; color?: string }>
    source_type_id: number
    source_reference: string
    source_url: string
  }>) =>
    request<Dish>(`/dishes/${id}`, {
      method: 'PUT',
      body: JSON.stringify({
        ...payload,
        ...(payload.title !== undefined ? { title: payload.title.trim() } : {}),
      }),
    }),
  deleteDish: (id: number) =>
    request<void>(`/dishes/${id}`, {
      method: 'DELETE',
    }),
  setPreference: (dishId: number, memberId: number, rating: 'favorite' | 'neutral' | 'dislike') =>
    request<{ dish_id: number; member_id: number; rating: string }>(`/dishes/${dishId}/preferences/${memberId}`, {
      method: 'PUT',
      body: JSON.stringify({ rating }),
    }),
  getDishNotes: (dishId: number) => request<SlotDishNote[]>(`/dishes/${dishId}/notes`),

  exportDishes: async (format: 'xlsx' | 'csv' | 'json', params?: { status_id?: number; course_id?: number; search?: string; tag_id?: number[] }) => {
    const token = getToken()
    const query = new URLSearchParams()
    query.set('format', format)
    if (params?.status_id) query.set('status_id', params.status_id.toString())
    if (params?.course_id) query.set('course_id', params.course_id.toString())
    if (params?.search && params.search.trim()) query.set('search', params.search.trim())
    if (params?.tag_id) {
      params.tag_id.forEach((tid) => query.append('tag_id', tid.toString()))
    }

    const headers: HeadersInit = {}
    if (token) headers['Authorization'] = `Bearer ${token}`

    const res = await fetch(`/api/v1/dishes/export?${query.toString()}`, { headers })
    if (!res.ok) throw new Error('Errore durante l\'esportazione dei piatti.')
    const blob = await res.blob()
    const url = window.URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    const dateStr = new Date().toISOString().slice(0, 10).replace(/-/g, '')
    a.download = `piatti_${dateStr}.${format}`
    document.body.appendChild(a)
    a.click()
    a.remove()
    window.URL.revokeObjectURL(url)
  },

  downloadImportTemplate: async (format: 'xlsx' | 'csv' | 'json') => {
    const token = getToken()
    const headers: HeadersInit = {}
    if (token) headers['Authorization'] = `Bearer ${token}`

    const res = await fetch(`/api/v1/dishes/import-template?format=${format}`, { headers })
    if (!res.ok) throw new Error('Errore durante il download del template.')
    const blob = await res.blob()
    const url = window.URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `template_import_piatti.${format}`
    document.body.appendChild(a)
    a.click()
    a.remove()
    window.URL.revokeObjectURL(url)
  },

  importDishes: async (file: File, mode: 'skip' | 'update'): Promise<DishImportResult> => {
    const formData = new FormData()
    formData.append('file', file)
    formData.append('mode', mode)
    return request<DishImportResult>('/dishes/import', {
      method: 'POST',
      body: formData,
    })
  },

  // Calendar
  getCalendar: (startDate: string, endDate: string) =>
    request<MealSlot[]>(`/calendar?start_date=${startDate}&end_date=${endDate}`),
  createCustomSlot: (payload: { date: string; meal_type_id: number; notes?: string }) =>
    request<MealSlot>('/calendar/slots', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  deleteSlot: (slotId: number) =>
    request<void>(`/calendar/slots/${slotId}`, {
      method: 'DELETE',
    }),
  updateSlotNotes: (slotId: number, notes: string | null) =>
    request<MealSlot>(`/calendar/slots/${slotId}/notes`, {
      method: 'PATCH',
      body: JSON.stringify({ notes }),
    }),
  deleteSlotsByMealType: (mealTypeId: number, startDate: string, endDate: string) =>
    request<void>(`/calendar/slots/by-meal-type?meal_type_id=${mealTypeId}&start_date=${startDate}&end_date=${endDate}`, {
      method: 'DELETE',
    }),
  assignDishToSlot: (
    slotId: number,
    payload: { dish_id: number; sort_order?: number; notes?: string; assigned_member_ids?: number[] }
  ) =>
    request<MealSlot>(`/calendar/slots/${slotId}/dishes`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateSlotDish: (
    slotId: number,
    dishId: number,
    payload: { sort_order?: number; notes?: string; assigned_member_ids?: number[] }
  ) =>
    request<MealSlot>(`/calendar/slots/${slotId}/dishes/${dishId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  removeDishFromSlot: (slotId: number, dishId: number) =>
    request<MealSlot>(`/calendar/slots/${slotId}/dishes/${dishId}`, {
      method: 'DELETE',
    }),
  addSlotDishNote: (slotId: number, dishId: number, note: string) =>
    request<MealSlot>(`/calendar/slots/${slotId}/dishes/${dishId}/notes`, {
      method: 'POST',
      body: JSON.stringify({ note }),
    }),
  deleteSlotDishNote: (slotId: number, dishId: number, noteId: number) =>
    request<MealSlot>(`/calendar/slots/${slotId}/dishes/${dishId}/notes/${noteId}`, {
      method: 'DELETE',
    }),
  setSlotDishRating: (
    slotId: number,
    dishId: number,
    memberId: number,
    rating: 'thumbs_up' | 'neutral' | 'thumbs_down'
  ) =>
    request<MealSlot>(`/calendar/slots/${slotId}/dishes/${dishId}/ratings`, {
      method: 'POST',
      body: JSON.stringify({ member_id: memberId, rating }),
    }),
  deleteSlotDishRating: (slotId: number, dishId: number, memberId: number) =>
    request<MealSlot>(`/calendar/slots/${slotId}/dishes/${dishId}/ratings/${memberId}`, {
      method: 'DELETE',
    }),

  // Attendance (Exception-based)
  getAttendance: (startDate: string, endDate: string) =>
    request<MealSlotAttendance[]>(`/attendance?start_date=${startDate}&end_date=${endDate}`),
  toggleAttendance: (slotId: number, memberId: number, isAttending: boolean) =>
    request<MealSlotAttendance>(`/attendance/${slotId}/members/${memberId}`, {
      method: 'PUT',
      body: JSON.stringify({ is_attending: isAttending }),
    }),

  // Weekly default attendance (S33)
  getDefaultAttendance: () => request<DefaultAttendanceData>('/attendance/defaults'),
  saveDefaultAttendance: (absences: DefaultAbsenceEntry[]) =>
    request<DefaultAttendanceData>('/attendance/defaults', {
      method: 'PUT',
      body: JSON.stringify({ absences }),
    }),
  previewDefaultOverwrite: (startDate: string, endDate: string) =>
    request<OverwritePreview>(`/attendance/defaults/preview?start_date=${startDate}&end_date=${endDate}`),
  applyDefaultAttendance: (startDate: string, endDate: string) =>
    request<MealSlotAttendance[]>('/attendance/apply-defaults', {
      method: 'POST',
      body: JSON.stringify({ start_date: startDate, end_date: endDate }),
    }),
}
