import { describe, expect, it } from 'vitest'
import i18n from './i18n'
import {
  getLocalizedCompatibilityMessage,
  getLocalizedCourseName,
  getLocalizedMealTypeName,
  getLocalizedSourceName,
  getLocalizedStatusName,
} from './taxonomyUtils'
import type { MealType } from './types'

const t = i18n.t.bind(i18n)
const mt = (code: string, name: string): MealType =>
  ({ id: 1, code, name, default_sort_order: 1, is_default_active: true })

describe('taxonomyUtils', () => {
  it('translates system meal types by code, in both languages', async () => {
    expect(getLocalizedMealTypeName(mt('lunch', 'Pranzo'), t)).toBe('Lunch')
    await i18n.changeLanguage('it')
    expect(getLocalizedMealTypeName(mt('lunch', 'Lunch'), i18n.t.bind(i18n))).toBe('Pranzo')
  })

  it('keeps the stored name for unknown or missing codes', () => {
    expect(getLocalizedMealTypeName(mt('custom_xyz', 'Spuntino'), t)).toBe('Spuntino')
    expect(getLocalizedMealTypeName(mt('', 'Spuntino'), t)).toBe('Spuntino')
  })

  it('translates statuses by code and falls back to the name', () => {
    expect(getLocalizedStatusName({ code: 'nope', name: 'Mio stato' }, t)).toBe('Mio stato')
    expect(getLocalizedStatusName({ name: 'Senza codice' }, t)).toBe('Senza codice')
  })

  it('courses and sources fall back to the given name', () => {
    expect(getLocalizedCourseName('Corso inventato', t)).toBe('Corso inventato')
    expect(getLocalizedSourceName('Fonte inventata', t)).toBe('Fonte inventata')
  })

  it('compatibility message depends on the status', () => {
    expect(
      getLocalizedCompatibilityMessage(
        { status: 'warning', disliking_members: [{ member_id: 1, name: 'Anna' }, { member_id: 2, name: 'Luca' }] },
        t,
      ),
    ).toBe(t('common.compatibility_warning', { names: 'Anna, Luca' }))
    expect(getLocalizedCompatibilityMessage({ status: 'warning' }, t)).toBe(
      t('common.compatibility_warning', { names: '' }),
    )
    expect(getLocalizedCompatibilityMessage({ status: 'hit' }, t)).toBe(t('common.compatibility_hit'))
    expect(getLocalizedCompatibilityMessage({ status: 'ok' }, t)).toBe(t('common.compatibility_ok'))
    expect(getLocalizedCompatibilityMessage({ status: 'other', message: 'raw' }, t)).toBe('raw')
    expect(getLocalizedCompatibilityMessage({}, t)).toBe('')
  })
})
