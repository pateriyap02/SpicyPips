import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it } from 'vitest'
import StrategyGuide from './StrategyGuide.jsx'

it('replaces the introduction with the numbered quantitative rules and distinct weekly filters', async () => {
  render(<StrategyGuide />)
  expect(screen.queryByText('How the algo works')).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Strategy guide' }))
  const guide = screen.getByRole('region', { name: 'Strategy guide' })
  expect(within(guide).getAllByRole('heading', { level: 3 })).toHaveLength(9)
  for (const text of ['1.2 × prior 20-candle average body', '1.5 × prior 20-candle average volume',
    'entry + 50% × (first target − entry)', 'entry + 80% × (first target − entry)',
    'never above entry', 'at least 2 independent swing tests']) {
    expect(guide).toHaveTextContent(text)
  }
  expect(guide).toHaveTextContent('no fixed maximum range length')
  expect(guide).toHaveTextContent('profit factor > 1')
  expect(guide).toHaveTextContent('planned reward/risk ≥ 2R')
  expect(guide).toHaveTextContent('strictly before each signal date')
  expect(guide).toHaveTextContent('return to ₹110 closes the trade')
  await userEvent.click(screen.getByRole('button', { name: 'Close strategy guide' }))
  expect(screen.getByRole('button', { name: 'Strategy guide' })).toHaveFocus()
  expect(screen.queryByRole('region', { name: 'Strategy guide' })).not.toBeInTheDocument()
})

it('describes saved scan overrides without changing the automatic weekly defaults', async () => {
  render(<StrategyGuide settings={{ volume_multiple: 2, stop_mode: 'candle', retest_stop: 'range',
    target_mode: 'nearest', max_range_bars: 10, reward_risk: 3, target_shift_after_first_target: true }} />)
  await userEvent.click(screen.getByRole('button', { name: 'Strategy guide' }))
  const guide = screen.getByRole('region', { name: 'Strategy guide' })
  expect(guide).toHaveTextContent('2 × prior 20-candle average volume')
  expect(guide).toHaveTextContent('Maximum range length: 10 candles')
  expect(guide).toHaveTextContent('target extension On · target nearest')
  expect(guide).toHaveTextContent('signal close + 3 × (signal close − initial stop)')
  expect(guide).toHaveTextContent('Weekly targets start at 2R')
})
