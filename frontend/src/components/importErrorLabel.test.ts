import { describe, expect, it } from 'vitest'
import i18n from '../i18n'
import { importErrorLabel } from './importErrorLabel'

describe('importErrorLabel', () => {
  const t = i18n.t.bind(i18n)

  it('labels JSON errors as items and spreadsheet errors as rows', () => {
    expect(importErrorLabel(1, 'dishes.JSON', t)).toBe('Item 1')
    expect(importErrorLabel(2, 'dishes.csv', t)).toBe('Row 2')
    expect(importErrorLabel(3, 'dishes.xlsx', t)).toBe('Row 3')
  })

  it('labels row 0 as a file-level error', () => {
    expect(importErrorLabel(0, 'dishes.json', t)).toBe('File')
    expect(importErrorLabel(0, undefined, t)).toBe('File')
  })

  it('is translated in Italian', async () => {
    await i18n.changeLanguage('it')
    try {
      expect(importErrorLabel(4, 'a.json', t)).toBe('Elemento 4')
      expect(importErrorLabel(4, 'a.csv', t)).toBe('Riga 4')
    } finally {
      await i18n.changeLanguage('en')
    }
  })
})
