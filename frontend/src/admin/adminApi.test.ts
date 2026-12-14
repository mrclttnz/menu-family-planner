import { afterEach, describe, expect, it, vi } from 'vitest'
import { ADMIN_TOKEN_KEY, adminApi, getAdminToken, setAdminToken, setAdminUnauthorizedHandler } from './adminApi'
import { setToken } from '../api'

afterEach(() => {
  vi.unstubAllGlobals()
  setAdminUnauthorizedHandler(null)
})

const stubFetch = (status: number, body: unknown = {}) => {
  const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status }))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

describe('adminApi', () => {
  it('sends the admin token, never the household one, to /api/v1/admin', async () => {
    setToken('household-token')
    setAdminToken('admin-token')
    const fetchMock = stubFetch(200, { households: 1 })
    await adminApi.overview()
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/v1/admin/overview')
    expect(new Headers(init.headers).get('Authorization')).toBe('Bearer admin-token')
  })

  it('asks for the page and page size', async () => {
    const fetchMock = stubFetch(200, { items: [] })
    await adminApi.households(3, 25)
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/admin/households?page=3&page_size=25')
  })

  it('a 401 with a token clears only the admin token and calls the handler', async () => {
    setToken('household-token')
    setAdminToken('admin-token')
    const handler = vi.fn()
    setAdminUnauthorizedHandler(handler)
    stubFetch(401, { detail: 'Could not validate admin credentials' })
    await expect(adminApi.me()).rejects.toThrow()
    expect(getAdminToken()).toBeNull()
    expect(window.localStorage.getItem('menu_design_jwt_token')).toBe('household-token')
    expect(handler).toHaveBeenCalledTimes(1)
  })

  it('a 401 at login (no token) does not call the handler', async () => {
    const handler = vi.fn()
    setAdminUnauthorizedHandler(handler)
    stubFetch(401, { detail: 'Incorrect email or password.' })
    await expect(adminApi.login({ email: 'a@example.com', password: 'x' })).rejects.toThrow()
    expect(handler).not.toHaveBeenCalled()
    expect(window.localStorage.getItem(ADMIN_TOKEN_KEY)).toBeNull()
  })
})
