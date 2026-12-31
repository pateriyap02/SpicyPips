import { describe, expect, it } from 'vitest'
import { holdingDays, totalHoldingDays } from './holdingDays.js'

describe('calendar holding days', () => {
  it('counts weekends, handles same-day exits and uses the saved date for open trades', () => {
    expect(holdingDays({ status: 'closed', entry_date: '2026-11-13', exit_date: '2026-11-16' })).toBe(3)
    expect(holdingDays({ status: 'closed', holding_days: 0 })).toBe(0)
    expect(holdingDays({ status: 'open', entry_date: '2026-11-10', mark_date: '2026-11-15' })).toBe(5)
  })
  it('sums entered trades separately, including overlaps, and excludes unentered signals', () => {
    expect(totalHoldingDays([{ status: 'closed', holding_days: 3 }, { status: 'open', holding_days: 5 },
      { status: 'pending' }, { status: 'skipped', holding_days: 100 }])).toBe(8)
    expect(totalHoldingDays([])).toBe(0)
    expect(totalHoldingDays([{ status: 'open' }])).toBeNull()
    expect(holdingDays({ status: 'closed', entry_date: 'invalid', exit_date: '2026-11-15' })).toBeNull()
  })
})
