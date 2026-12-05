import { beforeEach, describe, expect, it } from 'vitest'
import {
  DEFAULT_THEME_HEX,
  THEME_PRESETS,
  THEME_STORAGE_KEY,
  applyTheme,
  generateThemeShades,
  getSavedTheme,
  hexToRgb,
  hslToRgb,
  initTheme,
  normalizeHex,
  rgbToCssChannels,
  rgbToHex,
  rgbToHsl,
} from './themeUtils'

beforeEach(() => {
  document.documentElement.removeAttribute('style')
})

describe('normalizeHex', () => {
  it('accepts 6 and 3 digit forms with or without #, lowercasing', () => {
    expect(normalizeHex('#16A34A')).toBe('#16a34a')
    expect(normalizeHex('16a34a')).toBe('#16a34a')
    expect(normalizeHex('  #abc ')).toBe('#aabbcc')
  })

  it('falls back to the default for invalid input', () => {
    for (const bad of ['', 'red', '#12345', '#1234567', '#gggggg', '#12']) {
      expect(normalizeHex(bad)).toBe(DEFAULT_THEME_HEX)
    }
  })
})

describe('color conversions', () => {
  it('hexToRgb / rgbToHex round-trip', () => {
    expect(hexToRgb('#16a34a')).toEqual({ r: 22, g: 163, b: 74 })
    expect(rgbToHex({ r: 22, g: 163, b: 74 })).toBe('#16a34a')
    expect(hexToRgb('nope')).toEqual(hexToRgb(DEFAULT_THEME_HEX))
  })

  it('rgbToHsl handles primaries, gray and white', () => {
    expect(rgbToHsl(255, 0, 0)).toEqual({ h: 0, s: 100, l: 50 })
    expect(rgbToHsl(0, 255, 0)).toEqual({ h: 120, s: 100, l: 50 })
    expect(rgbToHsl(0, 0, 255)).toEqual({ h: 240, s: 100, l: 50 })
    expect(rgbToHsl(128, 128, 128)).toEqual({ h: 0, s: 0, l: 50 })
    expect(rgbToHsl(255, 255, 255)).toEqual({ h: 0, s: 0, l: 100 })
  })

  it('hslToRgb wraps hue and clamps saturation/lightness', () => {
    expect(hslToRgb(0, 100, 50)).toEqual({ r: 255, g: 0, b: 0 })
    expect(hslToRgb(360, 100, 50)).toEqual({ r: 255, g: 0, b: 0 })
    expect(hslToRgb(-120, 100, 50)).toEqual({ r: 0, g: 0, b: 255 })
    expect(hslToRgb(10, 500, 200)).toEqual({ r: 255, g: 255, b: 255 })
    expect(hslToRgb(10, -5, 50)).toEqual({ r: 128, g: 128, b: 128 })
  })

  it('rgbToCssChannels emits space separated channels', () => {
    expect(rgbToCssChannels({ r: 1, g: 2, b: 3 })).toBe('1 2 3')
  })
})

describe('generateThemeShades', () => {
  it('anchors the chosen base color at 600', () => {
    for (const p of THEME_PRESETS) {
      expect(generateThemeShades(p.hex)[600]).toEqual(hexToRgb(p.hex))
    }
  })

  it('gets darker from 50 to 400 and from 700 to 900 for every preset', () => {
    const lightness = (shades: ReturnType<typeof generateThemeShades>, k: 50 | 100 | 200 | 300 | 400 | 500 | 600 | 700 | 800 | 900) =>
      rgbToHsl(shades[k].r, shades[k].g, shades[k].b).l
    for (const p of THEME_PRESETS) {
      const s = generateThemeShades(p.hex)
      const light = ([50, 100, 200, 300, 400] as const).map((k) => lightness(s, k))
      const dark = ([700, 800, 900] as const).map((k) => lightness(s, k))
      for (let i = 1; i < light.length; i++) expect(light[i]).toBeLessThan(light[i - 1])
      for (let i = 1; i < dark.length; i++) expect(dark[i]).toBeLessThan(dark[i - 1])
    }
  })

  it('documents a quirk: 600 is the user color, so a light base is lighter than shade 500', () => {
    // Default preset (#4884e5, L=59) sits above shade 500 (L=48): the ramp is not monotonic there.
    const s = generateThemeShades(DEFAULT_THEME_HEX)
    expect(rgbToHsl(s[600].r, s[600].g, s[600].b).l).toBeGreaterThan(rgbToHsl(s[500].r, s[500].g, s[500].b).l)
  })

  it('uses the default color for invalid input', () => {
    expect(generateThemeShades('garbage')).toEqual(generateThemeShades(DEFAULT_THEME_HEX))
  })

  it('has unique preset ids and valid hex values', () => {
    expect(new Set(THEME_PRESETS.map((p) => p.id)).size).toBe(THEME_PRESETS.length)
    for (const p of THEME_PRESETS) expect(normalizeHex(p.hex)).toBe(p.hex)
  })
})

describe('theme persistence', () => {
  it('applyTheme sets the 10 CSS variables and stores the normalized hex', () => {
    applyTheme('#16A34A')
    const style = document.documentElement.style
    for (const k of [50, 100, 200, 300, 400, 500, 600, 700, 800, 900]) {
      expect(style.getPropertyValue(`--color-brand-${k}`)).toMatch(/^\d+ \d+ \d+$/)
    }
    expect(style.getPropertyValue('--color-brand-600')).toBe('22 163 74')
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe('#16a34a')
  })

  it('applyTheme with an invalid color stores the default', () => {
    applyTheme('zzz')
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe(DEFAULT_THEME_HEX)
  })

  it('getSavedTheme returns the default when nothing (or garbage) is stored', () => {
    expect(getSavedTheme()).toBe(DEFAULT_THEME_HEX)
    window.localStorage.setItem(THEME_STORAGE_KEY, 'not a color')
    expect(getSavedTheme()).toBe(DEFAULT_THEME_HEX)
    window.localStorage.setItem(THEME_STORAGE_KEY, '#ABC')
    expect(getSavedTheme()).toBe('#aabbcc')
  })

  it('initTheme applies and returns the saved theme', () => {
    window.localStorage.setItem(THEME_STORAGE_KEY, '#7c3aed')
    expect(initTheme()).toBe('#7c3aed')
    expect(document.documentElement.style.getPropertyValue('--color-brand-600')).toBe('124 58 237')
  })
})
