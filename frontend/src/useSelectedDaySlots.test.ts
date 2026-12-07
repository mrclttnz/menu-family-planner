import { describe, expect, it, vi } from 'vitest'
import { act, renderHook, waitFor } from '@testing-library/react'
import type { MealSlot } from './types'
import { OUTSIDE_DAY_CACHE_SIZE, useSelectedDaySlots } from './useSelectedDaySlots'

const slot = (id: number, date: string) => ({ id, date }) as MealSlot

const WEEK = { startDate: '2026-11-23', endDate: '2026-11-29' }

function deferred<T>() {
  let resolve!: (v: T) => void
  const promise = new Promise<T>((r) => (resolve = r))
  return { promise, resolve }
}

type Props = { selectedDate: string; calendarVersion: number; calendarSlots: MealSlot[]; scope: string | null }

function setup(fetchDay: (d: string) => Promise<MealSlot[]>, initial: Partial<Props> = {}) {
  const props: Props = { selectedDate: '2026-11-26', calendarVersion: 0, calendarSlots: [], scope: '0:1', ...initial }
  return renderHook((p: Props) => useSelectedDaySlots({ ...WEEK, ...p, fetchDay }), { initialProps: props })
}

describe('useSelectedDaySlots', () => {
  it('uses the loaded week without fetching for a day inside it', () => {
    const fetchDay = vi.fn()
    const { result } = setup(fetchDay, { calendarSlots: [slot(1, '2026-11-26'), slot(2, '2026-11-27')] })
    expect(result.current).toEqual([slot(1, '2026-11-26')])
    expect(fetchDay).not.toHaveBeenCalled()
  })

  it('fetches nothing while disabled (signed out)', () => {
    const fetchDay = vi.fn()
    const { result } = setup(fetchDay, { selectedDate: '2026-12-10', scope: null })
    expect(result.current).toBeNull()
    expect(fetchDay).not.toHaveBeenCalled()
  })

  it('fetches a day outside the week once: loading (null) first, never an empty list', async () => {
    const fetchDay = vi.fn().mockResolvedValue([slot(9, '2026-12-10')])
    const { result } = setup(fetchDay, { selectedDate: '2026-12-10' })
    expect(result.current).toBeNull()
    await waitFor(() => expect(result.current).toEqual([slot(9, '2026-12-10')]))
    expect(fetchDay).toHaveBeenCalledTimes(1)
    expect(fetchDay).toHaveBeenCalledWith('2026-12-10')
  })

  it('does not refetch when the loaded week changes but meal data did not (no double fetch)', async () => {
    const fetchDay = vi.fn().mockResolvedValue([slot(9, '2026-12-10')])
    const { result, rerender } = setup(fetchDay, { selectedDate: '2026-12-10' })
    await waitFor(() => expect(result.current).not.toBeNull())
    // Initial load of the week assigns a new array: before #76 this alone triggered a second request.
    rerender({ selectedDate: '2026-12-10', calendarVersion: 0, calendarSlots: [slot(1, '2026-11-26')], scope: '0:1' })
    expect(fetchDay).toHaveBeenCalledTimes(1)
  })

  it('shows a day already seen at once, without a request and without a flash of another day', async () => {
    const fetchDay = vi.fn((d: string) => Promise.resolve([slot(d === '2026-12-10' ? 10 : 11, d)]))
    const { result, rerender } = setup(fetchDay, { selectedDate: '2026-12-10' })
    await waitFor(() => expect(result.current).toEqual([slot(10, '2026-12-10')]))

    rerender({ selectedDate: '2026-12-11', calendarVersion: 0, calendarSlots: [], scope: '0:1' })
    expect(result.current).toBeNull() // loading, not the previous day's slots
    await waitFor(() => expect(result.current).toEqual([slot(11, '2026-12-11')]))

    rerender({ selectedDate: '2026-12-10', calendarVersion: 0, calendarSlots: [], scope: '0:1' })
    expect(result.current).toEqual([slot(10, '2026-12-10')])
    expect(fetchDay).toHaveBeenCalledTimes(2)
  })

  it('refetches after a change to meal data (explicit version), hiding the stale copy meanwhile', async () => {
    let n = 0
    const fetchDay = vi.fn((d: string) => Promise.resolve([slot(++n, d)]))
    const { result, rerender } = setup(fetchDay, { selectedDate: '2026-12-10' })
    await waitFor(() => expect(result.current).toEqual([slot(1, '2026-12-10')]))

    rerender({ selectedDate: '2026-12-10', calendarVersion: 1, calendarSlots: [], scope: '0:1' })
    expect(result.current).toBeNull()
    await waitFor(() => expect(result.current).toEqual([slot(2, '2026-12-10')]))
    expect(fetchDay).toHaveBeenCalledTimes(2)
  })

  it('never shows a late answer for a day that is no longer selected', async () => {
    const slow = deferred<MealSlot[]>()
    const fetchDay = vi.fn((d: string) => (d === '2026-12-10' ? slow.promise : Promise.resolve([slot(11, d)])))
    const { result, rerender } = setup(fetchDay, { selectedDate: '2026-12-10' })
    rerender({ selectedDate: '2026-12-11', calendarVersion: 0, calendarSlots: [], scope: '0:1' })
    await waitFor(() => expect(result.current).toEqual([slot(11, '2026-12-11')]))

    await act(async () => slow.resolve([slot(10, '2026-12-10')]))
    expect(result.current).toEqual([slot(11, '2026-12-11')])
    // ...but it was cached: going back shows it with no new request.
    rerender({ selectedDate: '2026-12-10', calendarVersion: 0, calendarSlots: [], scope: '0:1' })
    expect(result.current).toEqual([slot(10, '2026-12-10')])
    expect(fetchDay).toHaveBeenCalledTimes(2)
  })

  it('keeps at most OUTSIDE_DAY_CACHE_SIZE days, evicting the least recently fetched', async () => {
    const fetchDay = vi.fn((d: string) => Promise.resolve([slot(1, d)]))
    const day = (i: number) => `2027-01-${String(i).padStart(2, '0')}`
    const { result, rerender } = setup(fetchDay, { selectedDate: day(1) })
    await waitFor(() => expect(result.current).not.toBeNull())
    for (let i = 2; i <= OUTSIDE_DAY_CACHE_SIZE + 1; i++) {
      rerender({ selectedDate: day(i), calendarVersion: 0, calendarSlots: [], scope: '0:1' })
      await waitFor(() => expect(result.current).not.toBeNull())
    }
    expect(fetchDay).toHaveBeenCalledTimes(OUTSIDE_DAY_CACHE_SIZE + 1)
    rerender({ selectedDate: day(2), calendarVersion: 0, calendarSlots: [], scope: '0:1' })
    expect(result.current).not.toBeNull() // still cached
    rerender({ selectedDate: day(1), calendarVersion: 0, calendarSlots: [], scope: '0:1' })
    expect(result.current).toBeNull() // evicted: fetched again
    await waitFor(() => expect(result.current).not.toBeNull())
    expect(fetchDay).toHaveBeenCalledTimes(OUTSIDE_DAY_CACHE_SIZE + 2)
  })

  it('drops every cached day when the scope changes: no data across sign-out and sign-in (#76 review)', async () => {
    const fetchDay = vi.fn((d: string) => Promise.resolve([slot(fetchDay.mock.calls.length, d)]))
    const props = { selectedDate: '2026-12-10', calendarVersion: 0, calendarSlots: [] }
    const { result, rerender } = setup(fetchDay, { ...props, scope: '0:1' })
    await waitFor(() => expect(result.current).toEqual([slot(1, '2026-12-10')]))

    rerender({ ...props, scope: null }) // signed out
    expect(result.current).toBeNull()
    rerender({ ...props, scope: '1:2' }) // another household signs in, same day and version
    expect(result.current).toBeNull() // never household 1's slots
    await waitFor(() => expect(result.current).toEqual([slot(2, '2026-12-10')]))
    expect(fetchDay).toHaveBeenCalledTimes(2)
  })

  it('drops a late answer of a previous session instead of resetting the new cache', async () => {
    const old = deferred<MealSlot[]>()
    const fetchDay = vi
      .fn()
      .mockReturnValueOnce(old.promise)
      .mockResolvedValueOnce([slot(2, '2026-12-10')])
    const props = { selectedDate: '2026-12-10', calendarVersion: 0, calendarSlots: [] }
    const { result, rerender } = setup(fetchDay, { ...props, scope: '0:1' })
    rerender({ ...props, scope: '1:2' })
    await waitFor(() => expect(result.current).toEqual([slot(2, '2026-12-10')]))

    await act(async () => old.resolve([slot(1, '2026-12-10')]))
    expect(result.current).toEqual([slot(2, '2026-12-10')])
    expect(fetchDay).toHaveBeenCalledTimes(2)
  })

  it('shows a day whose fetch failed as empty, and retries at the next version', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const fetchDay = vi.fn().mockRejectedValueOnce(new Error('offline')).mockResolvedValue([slot(5, '2026-12-10')])
    const { result, rerender } = setup(fetchDay, { selectedDate: '2026-12-10' })
    await waitFor(() => expect(result.current).toEqual([]))
    expect(fetchDay).toHaveBeenCalledTimes(1)

    rerender({ selectedDate: '2026-12-10', calendarVersion: 1, calendarSlots: [], scope: '0:1' })
    await waitFor(() => expect(result.current).toEqual([slot(5, '2026-12-10')]))
    expect(fetchDay).toHaveBeenCalledTimes(2)
  })

  it('keeps the newer answer when an older request for the same day finishes last', async () => {
    const old = deferred<MealSlot[]>()
    const fetchDay = vi.fn().mockReturnValueOnce(old.promise).mockResolvedValueOnce([slot(2, '2026-12-10')])
    const { result, rerender } = setup(fetchDay, { selectedDate: '2026-12-10' })
    rerender({ selectedDate: '2026-12-10', calendarVersion: 1, calendarSlots: [], scope: '0:1' })
    await waitFor(() => expect(result.current).toEqual([slot(2, '2026-12-10')]))

    await act(async () => old.resolve([slot(1, '2026-12-10')]))
    expect(result.current).toEqual([slot(2, '2026-12-10')])
    expect(fetchDay).toHaveBeenCalledTimes(2)
  })

  it('sends one request per day and version even when effects run twice (StrictMode)', async () => {
    const fetchDay = vi.fn().mockResolvedValue([slot(9, '2026-12-10')])
    const { result } = renderHook(
      () => useSelectedDaySlots({ ...WEEK, selectedDate: '2026-12-10', calendarVersion: 0, calendarSlots: [], scope: '0:1', fetchDay }),
      { reactStrictMode: true }
    )
    await waitFor(() => expect(result.current).toEqual([slot(9, '2026-12-10')]))
    expect(fetchDay).toHaveBeenCalledTimes(1)
  })
})
