/// <reference types="vite/client" />
import { describe, expect, it } from 'vitest'
import en from './locales/en.json'
import it_ from './locales/it.json'

// Guard for the UI design rules (docs/UI_DESIGN.md): regressions of the unslop polish (S43) fail here.
const sources = import.meta.glob(['./App.tsx', './components/**/*.tsx', '!./components/**/*.test.tsx'], {
  query: '?raw',
  import: 'default',
  eager: true,
}) as Record<string, string>

const EMOJI = /[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\u{2B50}]/u
// Utility must not be preceded by `print:` (the print layout keeps its own sizes)
const forbidden: Array<[string, RegExp]> = [
  ['text below 12px', /(?<!print:)(?<![\w-])text-\[(?:8|9|10|11)px\]/],
  ['hue gradient', /(?<![\w-])bg-gradient-/],
  ['transition-all', /(?<![\w-])transition-all(?![\w-])/],
  ['backdrop blur', /(?<![\w-])backdrop-blur/],
  ['uppercase tracked label', /(?<![\w-])(?:uppercase|tracking-wide|tracking-wider|tracking-widest)(?![\w-])/],
  ['heavy weight', /(?<!print:)(?<![\w-])font-(?:bold|extrabold|black)(?![\w-])/],
  ['italic emphasis', /(?<![\w-])italic(?![\w-])/],
  ['off-grid half step spacing', /(?<!print:)(?<![\w-])(?:p|px|py|pt|pb|pl|pr|mt|mb|ml|mr|gap|space-x|space-y)-(?:1\.5|2\.5|3\.5)(?![\w.])/],
  ['hover scale', /(?<![\w-])hover:scale-/],
  ['text glyph used as icon', />\s*(?:✕|✓|➔|>>|<<)\s*</],
]

describe('UI design rules', () => {
  it('finds the component sources', () => {
    expect(Object.keys(sources).length).toBeGreaterThan(10)
  })

  for (const [rule, pattern] of forbidden) {
    it(`no ${rule} in components`, () => {
      const offenders = Object.entries(sources)
        .filter(([, src]) => pattern.test(src))
        .map(([file]) => file)
      expect(offenders).toEqual([])
    })
  }

  it('every icon-only X button has an accessible name', () => {
    const iconOnly = /<button((?:[^>]|=>)*)>\s*<X\s[^>]*\/>\s*<\/button>/g
    const offenders = Object.entries(sources)
      .filter(([, src]) => [...src.matchAll(iconOnly)].some((m) => !/aria-label=|title=/.test(m[1])))
      .map(([file]) => file)
    expect(offenders).toEqual([])
  })

  it('no emoji in component sources', () => {
    const offenders = Object.entries(sources).filter(([, src]) => EMOJI.test(src)).map(([file]) => file)
    expect(offenders).toEqual([])
  })

  for (const [lang, dict] of [['en', en], ['it', it_]] as const) {
    it(`locale ${lang} has no emoji and no exclamation marks`, () => {
      const strings: string[] = []
      const walk = (o: unknown) => {
        if (typeof o === 'string') strings.push(o)
        else if (o && typeof o === 'object') Object.values(o).forEach(walk)
      }
      walk(dict)
      expect(strings.filter((s) => EMOJI.test(s) || s.includes('!'))).toEqual([])
    })
  }
})
