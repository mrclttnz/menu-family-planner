import { parseDate } from '../dateUtils'

const HAS_ZONE = /(Z|[+-]\d{2}:?\d{2})$/

/**
 * A day for the admin tables. A plain `YYYY-MM-DD` (the first and last meal date) is a calendar day and is parsed
 * without a time zone shift; a timestamp is an instant. The server stores UTC but SQLite hands back values with no
 * zone: those are read as UTC too, instead of as local time (which could move the day).
 */
export function formatDay(value: string | null, locale: string): string {
  if (!value) return '-'
  let date: Date
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) date = parseDate(value)
  else date = new Date(HAS_ZONE.test(value) ? value : `${value}Z`)
  if (Number.isNaN(date.getTime())) return '-'
  return new Intl.DateTimeFormat(locale, { dateStyle: 'medium', timeZone: /^\d{4}-\d{2}-\d{2}$/.test(value) ? undefined : 'UTC' }).format(date)
}
