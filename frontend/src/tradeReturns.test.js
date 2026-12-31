import { describe, expect, it } from 'vitest'
import { formatReturnPercent, returnPercent, totalEntryValue, tradeReturnPercent, sumTradeReturnPercent, realizedReturnCurve } from './tradeReturns.js'

describe('returns relative to trade entry value', () => {
  const trades = [
    { status: 'closed', entry_price: 200, quantity: 5, net_pnl: 90 },
    { status: 'closed', entry_price: 100, quantity: 2, net_pnl: -20 },
    { status: 'open', entry_price: 80, quantity: 10, unrealized_gross_pnl: -40 },
    { status: 'pending', quantity: 1 },
    { status: 'skipped', entry_price: 100, quantity: 1 },
  ]

  it('includes quantity in the entry basis and retains after-cost gains and losses', () => {
    expect(tradeReturnPercent(trades[0])).toBe(9)
    expect(tradeReturnPercent(trades[1])).toBe(-10)
    expect(tradeReturnPercent({ ...trades[0], quantity: 1, net_pnl: 18 })).toBe(9)
    expect(tradeReturnPercent(trades[2], 'unrealized_gross_pnl')).toBe(-5)
  })

  it('weights group returns by completed entry value and separates open positions', () => {
    expect(totalEntryValue(trades)).toBe(1200)
    expect(returnPercent(70, totalEntryValue(trades))).toBeCloseTo(5.833333)
    expect(totalEntryValue(trades, 'open')).toBe(800)
    expect(returnPercent(0, totalEntryValue(trades))).toBe(0)
  })

  it('shows unavailable results safely for unentered or invalid trades', () => {
    for (const value of [null, undefined, 0, -1, Infinity, NaN]) {
      expect(tradeReturnPercent({ entry_price: value, quantity: 1, net_pnl: 10 })).toBeNull()
      expect(tradeReturnPercent({ entry_price: 100, quantity: value, net_pnl: 10 })).toBeNull()
    }
    expect(totalEntryValue([{ status: 'closed', quantity: 1 }])).toBeNull()
    expect(returnPercent(0, totalEntryValue([]))).toBeNull()
    expect(tradeReturnPercent(trades[3])).toBeNull()
    expect(returnPercent(null, 100)).toBeNull()
    expect(returnPercent(Infinity, 100)).toBeNull()
    expect(formatReturnPercent(null)).toBe('—')
  })

  it('formats positive, negative and zero returns as percentages', () => {
    expect(formatReturnPercent(9)).toBe('+9.00%')
    expect(formatReturnPercent(-5)).toBe('−5.00%')
    expect(formatReturnPercent(0)).toBe('0.00%')
  })

  it('adds percentage gains and losses algebraically regardless of position size', () => {
    expect(sumTradeReturnPercent(trades)).toBe(-1) // +9% − 10%; excludes the open trade.
    expect(sumTradeReturnPercent([])).toBe(0)
    expect(sumTradeReturnPercent([{ status: 'closed', net_pnl: 10 }])).toBeNull()
    const closed = trades.filter((trade) => trade.status === 'closed').map((trade, i) => ({ ...trade, exit_date: `2025-01-0${i + 1}` }))
    expect(realizedReturnCurve(closed)).toEqual([
      { date: '2025-01-01', cumulative_return_pct: 9, drawdown_pct: 0 },
      { date: '2025-01-02', cumulative_return_pct: -1, drawdown_pct: 10 },
    ])
  })
})
