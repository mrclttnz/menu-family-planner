import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { formatDay } from './format'

// A time zone west of UTC, so reading a zone-less timestamp as local time would move it to the next UTC day.
const originalTz = process.env.TZ
beforeAll(() => {
  process.env.TZ = 'America/Los_Angeles'
})
afterAll(() => {
  if (originalTz === undefined) delete process.env.TZ
  else process.env.TZ = originalTz
})

describe('formatDay', () => {
  it('shows a plain date as that calendar day, whatever the time zone', () => {
    expect(formatDay('2026-12-10', 'en')).toBe('Dec 10, 2026')
    expect(formatDay('2026-01-01', 'en')).toBe('Jan 1, 2026')
  })

  it('shows an instant as its UTC day', () => {
    expect(formatDay('2026-03-01T23:30:00Z', 'en')).toBe('Mar 1, 2026')
    expect(formatDay('2026-03-01T23:30:00+00:00', 'en')).toBe('Mar 1, 2026')
  })

  it('reads a timestamp without a zone (SQLite) as UTC, not as local time', () => {
    expect(formatDay('2026-03-01T23:30:00', 'en')).toBe('Mar 1, 2026')
    expect(formatDay('2026-03-01T23:30:00.123456', 'en')).toBe('Mar 1, 2026')
  })

  it('uses the language of the interface', () => {
    expect(formatDay('2026-12-10', 'it')).toBe('10 dic 2026')
  })

  it('shows a dash for nothing or for text that is not a date', () => {
    expect(formatDay(null, 'en')).toBe('-')
    expect(formatDay('', 'en')).toBe('-')
    expect(formatDay('not a date', 'en')).toBe('-')
  })
})
