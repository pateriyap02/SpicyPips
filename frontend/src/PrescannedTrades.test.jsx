import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import userEvent from '@testing-library/user-event'
import PrescannedTrades from './PrescannedTrades.jsx'

describe('Prescanned latest trading-day list', () => {
  it('shows the shared list immediately without asking the user to run a scan', async () => {
    const request = vi.fn().mockResolvedValue({ state: 'ready', report: {
      through: '2026-11-13', completed_at: '2026-11-14', analyzed_count: 501,
      universe: { constituents: 501 }, run_status: 'complete',
      signals: [{ symbol: 'AAA', company_name: 'Alpha', signal_date: '2026-11-13', signal_price: 100,
        stop_loss: 95, target: 110, win_rate_pct: 40, profit_factor: 51, reward_risk: 2, closed_trades: 10, average_holding_sessions: 4, history_years_used: 5 }],
    } })
    render(<PrescannedTrades request={request} />)
    expect(await screen.findByText('AAA')).toBeInTheDocument()
    expect(screen.getByText(/Signals from 13 Nov 2026/)).toBeInTheDocument()
    expect(screen.getByText('40%')).toBeInTheDocument()
    expect(screen.getByText('4 sessions')).toBeInTheDocument()
    expect(screen.getByText('5y history')).toBeInTheDocument()
    expect(request).toHaveBeenCalledWith('/api/backtests/high-probability/prescanned', expect.not.objectContaining({ method: 'POST' }))
  })
  it('distinguishes a completed empty list from a pending scan', async () => {
    const request = vi.fn().mockResolvedValue({ state: 'waiting', report: null, message: 'Preparing latest scan.' })
    const { unmount } = render(<PrescannedTrades request={request} />)
    expect(await screen.findByText('Preparing latest scan.')).toBeInTheDocument()
    expect(screen.queryByText(/No signals met/)).not.toBeInTheDocument()
    unmount()
    render(<PrescannedTrades request={vi.fn().mockResolvedValue({ state: 'ready', report: { through: '2026-11-13', analyzed_count: 501, universe: { constituents: 501 }, signals: [] } })} />)
    expect(await screen.findByText('No signals met the default filters on 13 Nov 2026.')).toBeInTheDocument()
  })
  it('opens a shared signal log from the displayed snapshot using the authenticated request', async () => {
    const report = { snapshot_id: 'shared-snapshot', through: '2026-11-13', completed_at: '2026-11-14', analyzed_count: 501, universe: { constituents: 501 }, run_status: 'complete', signals: [{ symbol: 'AAA', company_name: 'Alpha', signal_date: '2026-11-13', signal_price: 100, stop_loss: 95, target: 110, win_rate_pct: 40, profit_factor: 51, reward_risk: 2, closed_trades: 10 }] }
    const request = vi.fn((path, init = {}) => Promise.resolve(init.method === 'POST' ? { job: { id: 'shared-stock-log', state: 'complete' } } : { state: 'ready', report }))
    const onOpenAnalysis = vi.fn()
    render(<PrescannedTrades request={request} onOpenAnalysis={onOpenAnalysis} />)
    await userEvent.click(await screen.findByRole('button', { name: 'View historical trade logs for AAA on 2026-11-13' }))
    await waitFor(() => expect(onOpenAnalysis).toHaveBeenCalledWith('shared-stock-log'))
    const posts = request.mock.calls.filter(([, init]) => init?.method === 'POST')
    expect(posts).toHaveLength(1)
    expect(posts[0][0]).toBe('/api/backtests/high-probability/prescanned/shared-snapshot/stocks/AAA/analysis?signal_date=2026-11-13')
    expect(posts[0][1].body).toBeUndefined()
  })

  it('does not request an arbitrary stock log when the displayed snapshot is unavailable', async () => {
    const request = vi.fn().mockResolvedValue({ state: 'ready', report: { through: '2026-11-13', completed_at: '2026-11-14', analyzed_count: 501, universe: { constituents: 501 }, run_status: 'complete', signals: [{ symbol: 'AAA', company_name: 'Alpha', signal_date: '2026-11-13', signal_price: 100, stop_loss: 95, target: 110, win_rate_pct: 40, profit_factor: 51, reward_risk: 2, closed_trades: 10 }] } })
    render(<PrescannedTrades request={request} onOpenAnalysis={vi.fn()} />)
    const button = await screen.findByRole('button', { name: 'View historical trade logs for AAA on 2026-11-13' })
    expect(button).toBeDisabled()
    await userEvent.click(button)
    expect(request.mock.calls.every(([, init]) => init?.method !== 'POST')).toBe(true)
  })

  it('labels the current weekly selection and its actual shorter history', async () => {
    render(<PrescannedTrades request={vi.fn().mockResolvedValue({ state: 'ready', report: {
      selection_policy: 'weekly_top5_win_rate_v2', win_rate_basis: 'profit_or_net_breakeven', from_date: '2026-11-09', through: '2026-11-13',
      settings: { years: 5, win_rate_above: 30, profit_factor_above: 50, reward_risk: 2 },
      universe: { index: 'Nifty Total Market', constituents: 753 }, analyzed_count: 751,
      signals: [{ symbol: 'NEW', signal_date: '2026-11-12', average_holding_sessions: 6.5,
        history_years_used: 1, history_fallback: true, history_from: '2025-11-12', history_through: '2026-11-11' }],
    } })} />)
    expect(await screen.findByRole('heading', { name: 'This week’s top five 1' })).toBeInTheDocument()
    expect(screen.getByText('Week of 9 Nov 2026 · Checked through 13 Nov 2026')).toBeInTheDocument()
    expect(screen.getByText('6.5 sessions')).toBeInTheDocument()
    expect(screen.getByText('1y history · shorter')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Explain Avg. hold / history' }))
    expect(screen.getByRole('dialog', { name: 'Avg. hold / history' })).toHaveTextContent('Open trades and outcomes after the signal are excluded')
    await userEvent.click(screen.getByRole('button', { name: 'Close information' }))
    await userEvent.click(screen.getByRole('button', { name: 'Explain Prior win rate' }))
    expect(screen.getByRole('dialog', { name: 'Prior win rate' })).toHaveTextContent('Profitable plus net break-even')
    expect(screen.getByRole('dialog', { name: 'Prior win rate' })).toHaveTextContent('still counts as a loss')
  })

})
