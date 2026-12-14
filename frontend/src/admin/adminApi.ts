import { AdminAccount, AdminHouseholdsPage, AdminOverview, AdminSession } from '../types'
import { parseApiError } from '../errorUtils'
import i18n from '../i18n'

/** Its own key: the superadmin token is never the household one, and neither can read the other. */
export const ADMIN_TOKEN_KEY = 'menu_design_admin_token'

export const getAdminToken = (): string | null => localStorage.getItem(ADMIN_TOKEN_KEY)
export const setAdminToken = (token: string): void => localStorage.setItem(ADMIN_TOKEN_KEY, token)
export const clearAdminToken = (): void => localStorage.removeItem(ADMIN_TOKEN_KEY)

let unauthorizedHandler: (() => void) | null = null
/** The server refused the stored admin token (expired after 30 minutes, deactivated, password reset). */
export const setAdminUnauthorizedHandler = (handler: (() => void) | null): void => {
  unauthorizedHandler = handler
}

async function request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
  const token = getAdminToken()
  const headers = new Headers(options.headers || {})
  headers.set('Content-Type', 'application/json')
  if (token) headers.set('Authorization', `Bearer ${token}`)

  let response: Response
  try {
    response = await fetch(`/api/v1/admin${endpoint}`, { ...options, headers })
  } catch {
    throw new Error(i18n.t('errors.network_error'))
  }

  if (response.status === 401) {
    clearAdminToken()
    if (token) unauthorizedHandler?.() // a wrong password at login carries no token
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(parseApiError(response.status, body))
  }
  return response.json()
}

export const adminApi = {
  login: (data: { email: string; password: string }) =>
    request<AdminSession>('/auth/login', { method: 'POST', body: JSON.stringify(data) }),
  me: () => request<AdminAccount>('/auth/me'),
  overview: () => request<AdminOverview>('/overview'),
  households: (page: number, pageSize: number) =>
    request<AdminHouseholdsPage>(`/households?page=${page}&page_size=${pageSize}`),
}
