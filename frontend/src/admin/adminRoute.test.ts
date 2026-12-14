import { describe, expect, it } from 'vitest'
import { isAdminPath } from './adminRoute'

describe('isAdminPath', () => {
  it('is true for /admin and what is under it', () => {
    for (const path of ['/admin', '/admin/', '/admin/anything', '/admin/a/b']) expect(isAdminPath(path)).toBe(true)
  })

  it('is false for the household app, whatever resembles it', () => {
    for (const path of ['/', '/dishes', '/dishes/42', '/administrator', '/adminx', '/dishes/admin', '/Admin'])
      expect(isAdminPath(path)).toBe(false)
  })
})
