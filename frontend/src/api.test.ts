import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, getToken, setToken, setUnauthorizedHandler } from './api'

const respond = (status: number, body: unknown = { detail: 'x' }) =>
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status })))

afterEach(() => {
  setUnauthorizedHandler(null)
  vi.unstubAllGlobals()
})

describe('401 handling', () => {
  it('clears the token and tells the app when a request that carried a token is refused', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    setToken('revoked')
    respond(401)
    await expect(api.getMembers()).rejects.toThrow()
    expect(getToken()).toBeNull()
    expect(handler).toHaveBeenCalledTimes(1)
  })

  it('does not treat a wrong password at login (no token sent) as an ended session', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    respond(401)
    await expect(api.login({ email: 'a@example.com', password: 'wrong-password' })).rejects.toThrow()
    expect(handler).not.toHaveBeenCalled()
  })

  it('keeps the token on a wrong current password (400) when changing it', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    setToken('valid')
    respond(400, { detail: 'Current password is incorrect.' })
    await expect(api.changePassword({ current_password: 'x', new_password: 'NewPassword2' })).rejects.toThrow()
    expect(getToken()).toBe('valid')
    expect(handler).not.toHaveBeenCalled()
  })
})
