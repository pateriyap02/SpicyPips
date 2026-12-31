import { expect, it } from 'vitest'
import { riskStopLoss } from './tradeStops.js'

it('displays the initial risk stop or entry only when break-even has activated', () => {
  const trade = { entry_price: 100, initial_stop_loss: 95, stop_loss: 95, effective_stop_loss: 110, target_shift_activated: true }
  expect(riskStopLoss(trade)).toBe(95)
  expect(riskStopLoss({ ...trade, breakeven_activated: true })).toBe(100)
  expect(riskStopLoss({ stop_loss: 95, status: 'pending' })).toBe(95)
})
