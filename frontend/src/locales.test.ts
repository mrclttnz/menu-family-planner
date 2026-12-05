import { describe, expect, it } from 'vitest'
import it_ from './locales/it.json'
import en from './locales/en.json'
import i18n from './i18n'

function flatten(obj: unknown, prefix = '', out: Record<string, string> = {}): Record<string, string> {
  if (obj && typeof obj === 'object') {
    for (const [k, v] of Object.entries(obj)) flatten(v, prefix ? `${prefix}.${k}` : k, out)
  } else {
    out[prefix] = String(obj)
  }
  return out
}

const IT = flatten(it_)
const EN = flatten(en)
const placeholders = (s: string) => Array.from(s.matchAll(/\{\{\s*(\w+)\s*\}\}/g), (m) => m[1]).sort()

describe('locale resources', () => {
  it('IT and EN have exactly the same keys', () => {
    expect(Object.keys(IT).filter((k) => !(k in EN))).toEqual([])
    expect(Object.keys(EN).filter((k) => !(k in IT))).toEqual([])
  })

  it('no value is empty', () => {
    for (const [k, v] of Object.entries(IT)) expect(v.trim(), `it:${k}`).not.toBe('')
    for (const [k, v] of Object.entries(EN)) expect(v.trim(), `en:${k}`).not.toBe('')
  })

  it('interpolation placeholders match between languages', () => {
    for (const k of Object.keys(IT)) {
      expect(placeholders(IT[k]), k).toEqual(placeholders(EN[k]))
    }
  })

  it('print keys exist in both languages', () => {
    const itPrint = Object.keys(IT).filter((k) => k.includes('print'))
    expect(itPrint.length).toBeGreaterThanOrEqual(20)
    expect(Object.keys(EN).filter((k) => k.includes('print'))).toEqual(itPrint)
  })
})

describe('i18n setup', () => {
  it('registers it and en with it as fallback and no escaping', () => {
    expect(i18n.options.fallbackLng).toEqual(['it'])
    expect(Object.keys(i18n.options.resources ?? {}).sort()).toEqual(['en', 'it'])
    expect(i18n.options.interpolation?.escapeValue).toBe(false)
  })

  it('falls back to Italian for a key missing in the active language', () => {
    i18n.addResource('it', 'translation', '__only_it', 'solo italiano')
    try {
      expect(i18n.t('__only_it')).toBe('solo italiano')
      expect(i18n.t('__missing_everywhere')).toBe('__missing_everywhere')
    } finally {
      i18n.removeResourceBundle('it', 'translation')
      i18n.addResourceBundle('it', 'translation', it_)
    }
  })
})
