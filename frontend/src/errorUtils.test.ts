import { describe, expect, it } from 'vitest'
import i18n from './i18n'
import { formatPydanticErrorItem, parseApiError } from './errorUtils'

const t = (k: string, o?: Record<string, unknown>) => i18n.t(k, o) as string

describe('formatPydanticErrorItem', () => {
  it('maps well-known fields regardless of the message', () => {
    expect(formatPydanticErrorItem({ loc: ['body', 'course_ids'], msg: 'x' })).toBe(t('errors.courses_required'))
    expect(formatPydanticErrorItem({ loc: ['body', 'title'], msg: 'x' })).toBe(t('errors.title_required'))
    expect(formatPydanticErrorItem({ loc: ['body', 'source_url'], msg: 'x' })).toBe(t('errors.invalid_url'))
  })

  it('strips the "Value error," prefix and maps known backend messages', () => {
    expect(
      formatPydanticErrorItem({ loc: ['body', 'x'], msg: 'Value error, end_date must be >= start_date' }),
    ).toBe(t('errors.date_range_invalid'))
  })

  it('maps the password byte limit and the hex color messages (S68)', () => {
    expect(
      formatPydanticErrorItem({ loc: ['body', 'password'], msg: 'Value error, Password must be at most 72 bytes.' }),
    ).toBe(t('errors.password_too_long'))
    expect(
      formatPydanticErrorItem({
        loc: ['body', 'avatar_color'],
        msg: 'Value error, Avatar color must be a valid hex color (e.g. #16a34a or #fff)',
      }),
    ).toBe(t('errors.invalid_color'))
  })

  it('recognises partial messages', () => {
    expect(formatPydanticErrorItem({ msg: 'source_url must start with http' })).toBe(t('errors.invalid_url'))
    expect(formatPydanticErrorItem({ msg: 'Dish title cannot be empty at all' })).toBe(t('errors.title_required'))
  })

  it('uses the field name for missing / too short values', () => {
    for (const type of ['missing', 'string_too_short', 'too_short']) {
      expect(formatPydanticErrorItem({ type, loc: ['body', 'name'], msg: 'Field required' })).toBe(
        t('errors.field_required', { field: 'name' }),
      )
    }
  })

  it('falls back to the raw message, then to the generic invalid input', () => {
    expect(formatPydanticErrorItem({ loc: ['body', 'x'], msg: 'Something odd' })).toBe('Something odd')
    expect(formatPydanticErrorItem({})).toBe(t('errors.invalid_input'))
  })

  it('does not use the field when "missing" has no location', () => {
    expect(formatPydanticErrorItem({ type: 'missing', msg: 'Field required' })).toBe('Field required')
  })
})

describe('parseApiError', () => {
  it('joins unique messages of a validation array with ". "', () => {
    const detail = [
      { loc: ['body', 'title'], msg: 'a' },
      { loc: ['body', 'title'], msg: 'b' },
      { loc: ['body', 'course_ids'], msg: 'c' },
      'plain string',
    ]
    expect(parseApiError(422, { detail })).toBe(
      [t('errors.title_required'), t('errors.courses_required'), 'plain string'].join('. '),
    )
  })

  it('translates the household quota messages (#169)', () => {
    expect(parseApiError(409, { detail: 'This household reached the maximum number of members.' })).toBe(t('errors.member_limit'))
    expect(parseApiError(409, { detail: 'This household reached the maximum number of dishes.' })).toBe(t('errors.dish_limit'))
    expect(parseApiError(409, { detail: 'This household reached the maximum number of tags.' })).toBe(t('errors.tag_limit'))
    expect(t('errors.dish_limit')).toBe('This household reached the maximum number of dishes.')
  })

  it('translates a known string detail and passes unknown ones through trimmed', () => {
    expect(parseApiError(401, { detail: 'Invalid household credentials.' })).toBe(t('errors.invalid_credentials'))
    expect(parseApiError(400, { detail: '  Custom problem  ' })).toBe('Custom problem')
  })

  it('uses message when detail is missing', () => {
    expect(parseApiError(400, { message: ' hello ' })).toBe('hello')
  })

  it('falls back to the status code mapping', () => {
    const cases: Array<[number, string]> = [
      [401, 'errors.unauthorized'],
      [403, 'errors.forbidden'],
      [404, 'errors.not_found'],
      [429, 'errors.too_many_requests'],
      [422, 'errors.invalid_input'],
      [500, 'errors.server_error'],
      [502, 'errors.server_error'],
      [503, 'errors.server_error'],
      [418, 'errors.default'],
    ]
    for (const [status, key] of cases) expect(parseApiError(status, null)).toBe(t(key))
  })

  it('ignores empty detail arrays / blank strings and uses the status fallback', () => {
    expect(parseApiError(404, { detail: [] })).toBe(t('errors.not_found'))
    expect(parseApiError(500, { detail: '   ' })).toBe(t('errors.server_error'))
    expect(parseApiError(400, 'not an object')).toBe(t('errors.default'))
  })

  it('localizes in Italian too', async () => {
    await i18n.changeLanguage('it')
    expect(parseApiError(401, { detail: 'Invalid household credentials.' })).toBe(t('errors.invalid_credentials'))
    expect(t('errors.invalid_credentials')).not.toBe(
      i18n.getFixedT('en')('errors.invalid_credentials'),
    )
  })

  it('known backend messages resolve to real copy in both languages', async () => {
    const detailMessages = [
      'Invalid household credentials.', 'Household name already registered.',
      'A dish with this name already exists in the catalog.', 'Dish not found.', 'Member not found.',
      'Meal slot not found.', 'Too many requests. Please try again later.', 'Tag with this name already exists.',
    ]
    for (const lng of ['it', 'en']) {
      await i18n.changeLanguage(lng)
      for (const m of detailMessages) {
        const out = parseApiError(400, { detail: m })
        // The EN copy of some messages is identical to the backend text, so only the key must not leak.
        expect(out.trim()).not.toBe('')
        expect(out).not.toMatch(/^errors\./)
        if (lng === 'it') expect(out).not.toBe(m)
      }
    }
  })
})
