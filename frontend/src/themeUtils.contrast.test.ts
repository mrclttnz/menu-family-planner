import { describe, expect, it } from 'vitest'
import { THEME_PRESETS, generateThemeShades } from './themeUtils'

type Rgb = { r: number; g: number; b: number }

const luminance = ({ r, g, b }: Rgb) => {
  const lin = (c: number) => {
    const v = c / 255
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4
  }
  return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)
}
const contrast = (a: Rgb, b: Rgb) => {
  const [x, y] = [luminance(a), luminance(b)]
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05)
}
const white: Rgb = { r: 255, g: 255, b: 255 }
const overWhite = (base: Rgb, alpha: number): Rgb => ({
  r: base.r + (255 - base.r) * alpha,
  g: base.g + (255 - base.g) * alpha,
  b: base.b + (255 - base.b) * alpha,
})

// The navigation panel (#179) is brand-800 with brand-100 entries and captions, white hover/active text
// on a translucent white pill (bg-white/5 hover, bg-white/[0.08] active): AA (4.5) must hold for every preset.
// Known limit: a pure yellow (#ffff00) gets a brand-800 too light for white hover text (4.3): not covered, not a preset.
const CUSTOM = ['#00ffff', '#ff00ff', '#ffffff', '#000000', '#808080', '#fde047']

describe('navigation panel contrast on every theme (#179)', () => {
  const themes = [...THEME_PRESETS.map((p) => [p.id, p.hex]), ...CUSTOM.map((h) => [`custom ${h}`, h])]
  it.each(themes)('%s keeps AA on the panel', (_name, hex) => {
    const s = generateThemeShades(hex)
    const panel = s[800]
    expect(contrast(s[100], panel), 'entries and captions: brand-100 on brand-800').toBeGreaterThanOrEqual(4.5)
    expect(contrast(white, overWhite(panel, 0.05)), 'hover: white on brand-800 + 5% white').toBeGreaterThanOrEqual(4.5)
    expect(contrast(white, overWhite(panel, 0.08)), 'active: white on brand-800 + 8% white').toBeGreaterThanOrEqual(4.5)
  })
})
