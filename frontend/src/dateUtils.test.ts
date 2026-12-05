import { describe, expect, it } from 'vitest'
import { formatDate, formatDayShort, formatDayTitle, formatMonthShort, getLocale, getWeekRangeContaining, parseDate } from './dateUtils'

describe('dateUtils', () => {
  it('formatDate zero-pads month and day', () => {
    expect(formatDate(new Date(2026, 0, 5))).toBe('2026-01-05')
  })

  it('parseDate round-trips with formatDate (local time)', () => {
    expect(formatDate(parseDate('2026-11-22'))).toBe('2026-11-22')
  })

  it('getWeekRangeContaining aligns to Monday', () => {
    // 2026-11-22 is a Sunday; the Monday-based week containing it is 16..22.
    expect(getWeekRangeContaining(parseDate('2026-11-22'), 1)).toEqual({
      startDate: '2026-11-16',
      endDate: '2026-11-22',
    })
  })

  it('getWeekRangeContaining with -1 starts on the reference date', () => {
    expect(getWeekRangeContaining(parseDate('2026-11-22'), -1)).toEqual({
      startDate: '2026-11-22',
      endDate: '2026-11-28',
    })
  })
})

describe('dateUtils edges', () => {
  it('getWeekRangeContaining supports Sunday and Saturday starts', () => {
    // 2026-11-25 is a Wednesday.
    expect(getWeekRangeContaining(parseDate('2026-11-25'), 0)).toEqual({ startDate: '2026-11-22', endDate: '2026-11-28' })
    expect(getWeekRangeContaining(parseDate('2026-11-25'), 6)).toEqual({ startDate: '2026-11-21', endDate: '2026-11-27' })
  })

  it('a reference date that is already the start day stays in place', () => {
    expect(getWeekRangeContaining(parseDate('2026-11-23'), 1)).toEqual({ startDate: '2026-11-23', endDate: '2026-11-29' })
  })

  it('crosses month and year boundaries', () => {
    expect(getWeekRangeContaining(parseDate('2026-12-31'), 1)).toEqual({ startDate: '2026-12-28', endDate: '2027-01-03' })
    expect(getWeekRangeContaining(parseDate('2028-03-01'), 1)).toEqual({ startDate: '2028-02-28', endDate: '2028-03-05' })
  })

  it('stays on calendar days across the DST change (last Sunday of March 2026)', () => {
    expect(getWeekRangeContaining(parseDate('2026-03-29'), 1)).toEqual({ startDate: '2026-03-23', endDate: '2026-03-29' })
    expect(getWeekRangeContaining(parseDate('2026-03-25'), -1)).toEqual({ startDate: '2026-03-25', endDate: '2026-03-31' })
  })

  it('getLocale maps the language, falling back to localStorage then it-IT', () => {
    expect(getLocale('en-GB')).toBe('en-US')
    expect(getLocale('it')).toBe('it-IT')
    expect(getLocale('fr')).toBe('it-IT')
    expect(getLocale()).toBe('it-IT')
    window.localStorage.setItem('menu_design_language', 'en')
    expect(getLocale()).toBe('en-US')
  })

  it('formats day titles with the requested locale', () => {
    const d = parseDate('2026-11-25')
    expect(formatDayTitle(d, 'en-US')).toBe('Wednesday, November 25')
    expect(formatDayTitle(d, 'it-IT')).toBe('mercoledì 25 novembre')
    expect(formatDayShort(d, 'en-US')).toBe('Wed')
    expect(formatMonthShort(d, 'en-US')).toBe('Nov')
  })
})
