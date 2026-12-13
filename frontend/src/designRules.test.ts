/// <reference types="vite/client" />
import { describe, expect, it } from 'vitest'
import en from './locales/en.json'
import it_ from './locales/it.json'

// Guard for the UI design rules (docs/UI_DESIGN.md): regressions of the unslop polish (S43) fail here.
// Every non-test .tsx under src (components and helpers such as App.tsx, main.tsx) plus index.css (#79).
const sources = import.meta.glob(['./**/*.tsx', '!./**/*.test.tsx'], {
  query: '?raw',
  import: 'default',
  eager: true,
}) as Record<string, string>
const indexCss = (import.meta.glob('./index.css', { query: '?raw', import: 'default', eager: true }) as Record<string, string>)[
  './index.css'
]

// Pictographs and flags (U+1F000-1FAFF), technical symbols such as ⏳ (U+2300-23FF), dingbats, misc symbols and
// arrows (U+2600-27BF, U+2B00-2BFF), and the emoji variation selector (#129).
const EMOJI = /[\u{1F000}-\u{1FAFF}\u{2300}-\u{23FF}\u{2600}-\u{27BF}\u{2B00}-\u{2BFF}]|\u{FE0F}/u

/**
 * Tailwind class tokens of a source, split into variants and utility: `md:print:hover:p-1.5` gives
 * variants ['md', 'print', 'hover'] and utility 'p-1.5'. A token is a print token when any of its variants
 * is `print`, whatever the order (#79: `md:print:...`, `print:hover:...`).
 */
interface ClassToken {
  token: string
  utility: string
  variants: string[]
  print: boolean
}

function classTokens(src: string): ClassToken[] {
  // Word characters, or an arbitrary value in brackets (which may hold parentheses, e.g. h-[calc(100%/8)])
  return (src.match(/(?:[!\w:.\-/%#]|\[[^\]\s]*\])+/g) ?? [])
    .filter((t) => /[a-z]/.test(t))
    .map((token) => {
      const parts = token.split(/:(?![^[]*\])/)
      const utility = parts[parts.length - 1].replace(/^!/, '')
      const variants = parts.slice(0, -1)
      return { token, utility, variants, print: variants.includes('print') }
    })
}

// [rule, utility pattern (whole utility), exempt in print]
const SPACING = '(?:-?(?:p|px|py|pt|pb|pl|pr|ps|pe|m|mx|my|mt|mb|ml|mr|ms|me|gap|gap-x|gap-y|space-x|space-y|inset|inset-x|inset-y|top|right|bottom|left|start|end|w|h|min-w|min-h|max-w|max-h|size|translate-x|translate-y))'
const forbidden: Array<[string, RegExp | ((t: ClassToken) => boolean), boolean]> = [
  // An optional line-height modifier (`text-[11px]/4`) does not hide a small size
  ['text below 12px', /^text-\[(?:[0-9]|1[01])(?:\.\d+)?px\](?:\/\S+)?$/, true],
  ['hue gradient', /^bg-gradient-/, false],
  ['transition-all', /^transition-all$/, false],
  ['backdrop blur', /^backdrop-blur/, false],
  ['uppercase tracked label', /^(?:uppercase|tracking-wide|tracking-wider|tracking-widest)$/, false],
  ['heavy weight', /^font-(?:bold|extrabold|black)$/, true],
  ['italic emphasis', /^italic$/, false],
  ['off-grid half step spacing', new RegExp(`^${SPACING}-(?:1\\.5|2\\.5|3\\.5)$`), true],
  // Arbitrary pixel values on spacing and sizing must stay on the 4px grid too (#79)
  ['off-grid arbitrary px', (t) => {
    const m = t.utility.match(new RegExp(`^${SPACING}-\\[-?(\\d+(?:\\.\\d+)?)px\\]$`))
    return m !== null && Number(m[1]) % 4 !== 0
  }, true],
  ['hover scale', (t) => t.variants.some((v) => /(?:^|-)hover$/.test(v)) && /^-?scale-/.test(t.utility), false],
]

/** Names of the rules that a source snippet breaks (used to test the rules themselves). */
function violations(src: string): string[] {
  const tokens = classTokens(src)
  return forbidden
    .filter(([, rule, printExempt]) =>
      tokens.some((t) => (typeof rule === 'function' ? rule(t) : rule.test(t.utility)) && !(printExempt && t.print))
    )
    .map(([name]) => name)
}

/** Class tokens that break a rule, as "file: token" for a readable failure. */
function offenders(rule: RegExp | ((t: ClassToken) => boolean), printExempt: boolean): string[] {
  const breaks = typeof rule === 'function' ? rule : (t: ClassToken) => rule.test(t.utility)
  return Object.entries(sources).flatMap(([file, src]) =>
    classTokens(src)
      .filter((t) => breaks(t) && !(printExempt && t.print))
      .map((t) => `${file}: ${t.token}`)
  )
}

/** index.css without its @media print blocks (print keeps its own sizes). */
function screenCss(css: string): string {
  let out = ''
  let i = 0
  while (i < css.length) {
    const at = css.indexOf('@media print', i)
    if (at === -1) return out + css.slice(i)
    out += css.slice(i, at)
    let depth = 0
    let j = css.indexOf('{', at)
    for (; j < css.length; j++) {
      if (css[j] === '{') depth++
      else if (css[j] === '}' && --depth === 0) break
    }
    i = j + 1
  }
  return out
}

describe('design rule matchers (#79)', () => {
  it('treat a token as print whatever the variant order', () => {
    expect(violations('className="md:print:text-[10px] print:hover:font-bold hover:print:p-1.5"')).toEqual([])
    expect(violations('className="md:text-[10px]"')).toEqual(['text below 12px'])
    expect(violations('className="md:text-[11px]/4"')).toEqual(['text below 12px'])
    expect(violations('className="hover:md:font-bold"')).toEqual(['heavy weight'])
  })

  it('apply the 4px grid to positions, sizes and arbitrary px values', () => {
    for (const cls of ['top-1.5', 'inset-x-2.5', 'w-3.5', 'h-1.5', 'space-y-2.5', 'md:-translate-y-1.5']) {
      expect(violations(`className="${cls}"`), cls).toEqual(['off-grid half step spacing'])
    }
    for (const cls of ['w-[30px]', 'min-h-[50px]', 'max-w-[1550px]', 'top-[3px]', 'top-[-3px]', 'gap-[10px]']) {
      expect(violations(`className="${cls}"`), cls).toEqual(['off-grid arbitrary px'])
    }
    expect(violations('className="w-[32px] min-h-[48px] max-w-[1552px] h-[calc(100%/8)] w-[50%] p-0.5"')).toEqual([])
  })

  it('flag hover scale only, not a static scale', () => {
    expect(violations('className="hover:scale-105"')).toEqual(['hover scale'])
    expect(violations('className="group-hover:scale-105 peer-hover:scale-110"')).toEqual(['hover scale'])
    expect(violations('className="scale-110"')).toEqual([])
  })
})

describe('UI design rules', () => {
  it('finds the component sources', () => {
    expect(Object.keys(sources).length).toBeGreaterThan(10)
  })

  for (const [rule, pattern, printExempt] of forbidden) {
    it(`no ${rule} in components`, () => {
      expect(offenders(pattern, printExempt)).toEqual([])
    })
  }

  it('no text glyph used as icon', () => {
    const glyph = />\s*(?:✕|✓|➔|>>|<<)\s*</
    expect(Object.entries(sources).filter(([, src]) => glyph.test(src)).map(([file]) => file)).toEqual([])
  })

  it('no t() call with an inline fallback text (every string comes from the locale files)', () => {
    const fallback = /\bt\(\s*['"`][\w.]+['"`]\s*,\s*['"`]/
    expect(Object.entries(sources).filter(([, src]) => fallback.test(src)).map(([file]) => file)).toEqual([])
  })

  it('index.css follows the same rules on screen', () => {
    const css = screenCss(indexCss)
    expect(css).not.toMatch(/font-size:\s*(?:[0-9]|1[01])(?:\.\d+)?px/)
    // rem/em below 12px (0.75rem at the 16px root)
    expect(css).not.toMatch(/font-size:\s*0?\.(?:[0-6]\d*|7(?:[0-4]\d*)?)r?em/)
    expect(css).not.toMatch(/font-weight:\s*(?:[7-9]00|bold|bolder)/)
    expect(css).not.toMatch(/text-transform:\s*uppercase|letter-spacing|backdrop-filter|transition:\s*all|font-style:\s*italic/)
    expect(css).not.toMatch(/(?:linear|radial|conic)-gradient/)
    expect(EMOJI.test(indexCss)).toBe(false)
  })

  it('every icon-only X button has an accessible name', () => {
    const iconOnly = /<button((?:[^>]|=>)*)>\s*<X\s[^>]*\/>\s*<\/button>/g
    const offenders = Object.entries(sources)
      .filter(([, src]) => [...src.matchAll(iconOnly)].some((m) => !/aria-label=|title=/.test(m[1])))
      .map(([file]) => file)
    expect(offenders).toEqual([])
  })

  it('every modal overlay holds a named modal dialog driven by useModalDialog (#124, #127)', () => {
    // A modal is a full-screen dimmed overlay: a literal className with `fixed`, `inset-0` and a `bg-slate-900/NN`
    // backdrop, in any order. The first <div> inside it (its panel) must be the dialog.
    const divTag = /<div\b(?:=>|[^>])*>/g
    const overlay = /className="(?=[^"]*\bfixed\b)(?=[^"]*\binset-0\b)(?=[^"]*\bbg-slate-900\/\d+)[^"]*"/
    const problems: string[] = []
    const labelIds: string[] = []
    for (const [file, src] of Object.entries(sources)) {
      const tags = [...src.matchAll(divTag)].map((m) => m[0])
      // Keyboard behaviour (#127): one useModalDialog call per dialog in the file.
      const dialogCount = tags.filter((tag) => /role="dialog"/.test(tag)).length
      if ((src.match(/\buseModalDialog\(/g) ?? []).length < dialogCount) problems.push(`${file}: dialog without useModalDialog`)
      tags.forEach((tag, i) => {
        if (overlay.test(tag) && !/role="dialog"/.test(tags[i + 1] ?? '')) problems.push(`${file}: overlay panel without role="dialog"`)
        if (!/role="dialog"/.test(tag)) return
        if (!/aria-modal="true"/.test(tag)) problems.push(`${file}: dialog without aria-modal`)
        if (!/\bref=\{/.test(tag)) problems.push(`${file}: dialog panel without the ref passed to useModalDialog`)
        const labelledBy = tag.match(/aria-labelledby="([^"]+)"/)
        if (!labelledBy && !/aria-label=/.test(tag)) problems.push(`${file}: dialog without a name`)
        if (labelledBy) {
          labelIds.push(labelledBy[1])
          if (!new RegExp(`\\sid="${labelledBy[1]}"`).test(src)) problems.push(`${file}: no element with id ${labelledBy[1]}`)
        }
      })
    }
    // Static title ids: two dialogs sharing one would both be named by whichever title comes first.
    const duplicated = labelIds.filter((id, i) => labelIds.indexOf(id) !== i)
    expect(problems).toEqual([])
    expect(duplicated).toEqual([])
  })

  it('no browser prompt: confirmations use the in-app dialog (`useConfirm`), never `window.confirm`', () => {
    const browserPrompt = /\bwindow\.(?:confirm|alert|prompt)\(/
    expect(Object.entries(sources).filter(([, src]) => browserPrompt.test(src)).map(([file]) => file)).toEqual([])
  })

  it('no confirm or alert with a literal text (every message comes from the locale files, #129)', () => {
    const literal = /\b(?:confirm|alert)\(\s*['"`]/
    expect(Object.entries(sources).filter(([, src]) => literal.test(src)).map(([file]) => file)).toEqual([])
  })

  it('no literal text as a fallback value (`|| \'Save failed\'`, `?? "Preview"`: it comes from the locale files, #133)', () => {
    // A fallback string that starts with a capital or holds a space reads as copy; colors such as '#3B82F6' pass
    const literal = /(?:\|\||\?\?)\s*(['"`])(?:[A-Z]|[^'"`\n]*\s)[^'"`\n]*\1/
    expect(Object.entries(sources).filter(([, src]) => literal.test(src)).map(([file]) => file)).toEqual([])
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

describe('password fields (#166)', () => {
  it('use PasswordInput (show/hide button) instead of a raw type="password" input', () => {
    const offenders = Object.entries(sources)
      .filter(([file, src]) => !file.endsWith('/PasswordInput.tsx') && /type=["']password["']/.test(src))
      .map(([file]) => file)
    expect(offenders).toEqual([])
  })
})
