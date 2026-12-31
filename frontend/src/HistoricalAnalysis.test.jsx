import highProbabilityDefaults from '../../backend/high_probability_defaults.json'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import HistoricalAnalysis from './HistoricalAnalysis.jsx'

const strategy = { reward_risk: 1.5, volume_multiple: 1.5, body_multiple: 1.2, breakeven_at_half_target: true, target_shift_after_first_target: false }
const execution = { quantity: 1, fee_bps: 10, slippage_bps: 5, position_mode: 'independent_signals', same_bar_policy: 'stop_first' }
const options = { stocks: [{ symbol: 'AAA', company_name: 'Alpha' }, { symbol: 'BBB', company_name: 'Beta' }], years: [1, 2, 3, 5], default_years: 2, defaults: { ...execution, years: 2 }, strategy_defaults: strategy }
const job = { id: 'saved', symbol: 'AAA', years: 2, state: 'complete', started_at: '2026-11-10T09:00:00Z' }
const stats = { signals: 2, entered_trades: 1, closed_trades: 1, open_trades: 0, pending_signals: 1, skipped_signals: 0, winning_trades: 1, losing_trades: 0, breakeven_trades: 0, net_pnl: 10, win_rate_pct: 100, profit_factor: null, average_planned_reward_risk: 1.5, maximum_realized_drawdown: 0, expectancy_net_r: 1.5, payoff_ratio: null, average_holding_sessions: 3, unrealized_gross_pnl: 0, ambiguous_closed_trades: 0 }
const report = { id: 'saved', symbol: 'AAA', company_name: 'Alpha', period: { years: 2, from: '2024-11-10', through: '2026-11-10', history_through: '2026-11-09', eligible_sessions: 495, downloaded_candles: 750, required_warmup_bars: 209 }, settings: { strategy, execution }, summary: stats, warnings: [], realized_pnl_curve: [{ date: '2025-01-05', cumulative_net_pnl: 10 }], by_setup: { '6.1 resistance breakout': stats }, by_month: { '2025-01': stats }, by_year: { '2025': stats }, trades: [
  { symbol: 'AAA', signal_date: '2025-01-01', signal_price: 100, scenario: '6.1 resistance breakout', stop_loss: 95, target: 115, entry_date: '2025-01-02', entry_price: 100, exit_date: '2025-01-05', exit_price: 110, status: 'closed', net_pnl: 10, net_r: 1.5, quantity: 1, fees: .2, holding_sessions: 3, planned_reward_risk: 1.5, risk_amount: 5, exit_reason: 'target', signal: { volume_ratio: 2 } },
  { symbol: 'AAA', signal_date: '2026-11-09', signal_price: 110, scenario: '6.2 bullish retest', stop_loss: 99, target: 120, status: 'pending', quantity: 1 },
] }
const response = (data, ok = true) => Promise.resolve({ ok, json: () => Promise.resolve(data) })

function chartFor(signalDate) {
  const signal = Date.parse(signalDate)
  return { symbol: 'AAA', signal_date: signalDate,
    candles: Array.from({ length: signalDate === '2026-11-09' ? 21 : 40 }, (_, i) => ({
      date: new Date(signal + (i - 20) * 86400000).toISOString().slice(0, 10),
      open: 100 + i % 4, high: 108, low: 98, close: 104, volume: 1000 + i,
    })) }
}

function mockApi({ jobs = [], getJob = () => job, result = report, startJob = job, startError, choices = options } = {}) {
  const fetch = vi.fn((path, init = {}) => {
    if (path === '/api/backtests/high-probability/prescanned') return response({ state: 'waiting', report: null })
    if (path === '/api/backtests/high-probability/options') return response({ defaults: highProbabilityDefaults })
    if (path === '/api/backtests/high-probability') return response({ jobs: [] })
    if (path === '/api/backtests/options') return response(choices)
    if (path === '/api/backtests' && init.method === 'POST') return startError ? response({ detail: startError }, false) : response({ job: startJob })
    if (path === '/api/backtests') return response({ jobs })
    if (path.endsWith('/result')) return response(result)
    if (path.endsWith('/chart')) return response(chartFor(path.split('/').at(-2)))
    return response({ job: getJob() })
  })
  vi.stubGlobal('fetch', fetch)
  return fetch
}

describe('Single-stock historical analysis', () => {
  it('shows holding days per entered trade and sums them in the stock report card', async () => {
    const closed = { ...report.trades[0], holding_days: 3 }
    const open = { ...closed, status: 'open', signal_date: '2025-01-03', entry_date: '2025-01-04', exit_date: null, mark_date: '2025-01-09', holding_days: 5 }
    mockApi({ jobs: [job], result: { ...report, trades: [closed, open, report.trades[1]] } })
    render(<HistoricalAnalysis />)
    await screen.findByRole('img', { name: 'Cumulative realized return percentage' })
    const card = screen.getByText('Total holding days', { selector: '.history-metrics span span' }).closest('article')
    expect(within(card).getByText('8 days')).toBeInTheDocument()
    const ledger = screen.getByRole('region', { name: /Trade history/ })
    expect(within(ledger).getByRole('columnheader', { name: 'Holding days' })).toBeInTheDocument()
    expect(within(ledger).getByText('3 days')).toBeInTheDocument()
    expect(within(ledger).getByText('5 days')).toBeInTheDocument()
    expect(within(ledger).getByText('Through saved price date')).toBeInTheDocument()
    expect(ledger.querySelectorAll('tbody tr')[2].cells[6]).toHaveTextContent('—')
  })

  it('sums trade percentages in the summary, breakdown and curve even when rupee profit is positive', async () => {
    const gain = { ...report.trades[0], entry_price: 200, quantity: 5, net_pnl: 90 }
    const loss = { ...report.trades[0], signal_date: '2025-01-03', exit_date: '2025-01-06', entry_price: 100, quantity: 2, net_pnl: -20 }
    mockApi({ jobs: [job], result: { ...report, trades: [gain, loss], summary: { ...stats, net_pnl: 70 } } })
    render(<HistoricalAnalysis />)
    const chart = await screen.findByRole('img', { name: 'Cumulative realized return percentage' })
    const card = screen.getByText('Net return %', { selector: '.history-metrics span span' }).closest('article')
    expect(within(card).getByText('−1.00%')).toHaveClass('negative')
    expect(chart.querySelectorAll('circle title')[1]).toHaveTextContent('−1.00%')
    const breakdown = screen.getByRole('heading', { name: 'Performance breakdown' }).closest('section')
    expect(within(breakdown).getByText('−1.00%')).toHaveClass('negative')
  })

  it('shows entry-relative returns across the report and removes Net R from the ledger', async () => {
    const closed = { ...report.trades[0], entry_price: 200, quantity: 5, net_pnl: 90, exit_price: 220 }
    const open = { ...closed, signal_date: '2025-02-01', status: 'open', exit_date: null, exit_price: null, net_pnl: null, unrealized_gross_pnl: -50 }
    const summary = { ...stats, net_pnl: 90, maximum_realized_drawdown: 20, unrealized_gross_pnl: -50 }
    mockApi({ jobs: [job], result: { ...report, summary, trades: [closed, open, report.trades[1]], realized_pnl_curve: [{ date: closed.exit_date, cumulative_net_pnl: 90 }], by_setup: { [closed.scenario]: summary }, by_month: { '2025-01': summary }, by_year: { '2025': summary } } })
    render(<HistoricalAnalysis />)
    const chart = await screen.findByRole('img', { name: 'Cumulative realized return percentage' })
    const ledger = screen.getByRole('region', { name: /Trade history/ })
    expect(within(ledger).getByRole('columnheader', { name: 'Net return %' })).toBeInTheDocument()
    expect(within(ledger).queryByRole('columnheader', { name: 'Net R' })).not.toBeInTheDocument()
    expect(within(ledger).getByText('+9.00%')).toBeInTheDocument()
    expect(within(ledger).getByText('−5.00% unrealized')).toHaveClass('negative')
    expect(chart.querySelector('circle title')).toHaveTextContent('+9.00%')
    const card = screen.getByText('Net return %', { selector: '.history-metrics span span' }).closest('article')
    expect(within(card).getByText('+9.00%')).toBeInTheDocument()
    expect(screen.getByText('Realized drawdown %', { selector: 'dt span' }).closest('div')).toHaveTextContent('0.00%')
    expect(screen.getByText('Open unrealized return %', { selector: 'dt span' }).closest('div')).toHaveTextContent('−5.00%')
    const breakdown = screen.getByRole('heading', { name: 'Performance breakdown' }).closest('section')
    for (const group of ['Monthly', 'Yearly', 'By setup']) {
      await userEvent.click(within(breakdown).getByRole('button', { name: group }))
      expect(within(breakdown).getByText('+9.00%')).toBeInTheDocument()
    }
    await userEvent.click(within(ledger).getAllByRole('button', { name: /Details for signal/ })[0])
    expect(ledger.querySelector('.history-expanded td')).toHaveAttribute('colspan', '8')
  })

  it('searches manually by company name and selects the stock without downloading history', async () => {
    const fetch = mockApi()
    render(<HistoricalAnalysis />)
    const search = await screen.findByRole('searchbox', { name: 'Search stocks manually' })
    await userEvent.type(search, 'bEtA')
    expect(screen.getByText('1 matching stock')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Run historical analysis' })).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: /BBB.*Beta.*Select/ }))
    expect(screen.getByRole('combobox', { name: 'Stock to analyze' })).toHaveValue('BBB')
    expect(search).toHaveValue('')
    expect(screen.getByRole('button', { name: 'Run historical analysis' })).toBeEnabled()
    expect(fetch.mock.calls.some(([, init]) => init?.method === 'POST')).toBe(false)
  })

  it('accepts an exact symbol with Enter and clears unmatched searches safely', async () => {
    mockApi()
    render(<HistoricalAnalysis />)
    const search = await screen.findByRole('searchbox', { name: 'Search stocks manually' })
    await userEvent.type(search, 'bbb{Enter}')
    expect(screen.getByRole('combobox', { name: 'Stock to analyze' })).toHaveValue('BBB')
    await userEvent.type(search, 'does-not-exist')
    expect(screen.getByText(/No matching stocks/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Run historical analysis' })).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Clear stock search' }))
    expect(search).toHaveValue('')
    expect(screen.getByRole('combobox', { name: 'Stock to analyze' })).toHaveValue('BBB')
  })

  it('offers only shortlisted stocks, three periods, and defaults to two years', async () => {
    mockApi()
    render(<HistoricalAnalysis />)
    const stock = await screen.findByRole('combobox', { name: 'Stock to analyze' })
    expect(within(stock).getAllByRole('option')).toHaveLength(3)
    expect(screen.getByRole('radio', { name: '2 years' })).toBeChecked()
    expect(screen.getByRole('radio', { name: '1 year' })).not.toBeChecked()
    expect(screen.getByRole('radio', { name: '3 years' })).not.toBeChecked()
    expect(screen.getByRole('button', { name: 'Run historical analysis' })).toBeEnabled()
  })

  it.each([1, 2, 3, 5])('submits one selected stock with a %i-year period and renders its report', async (years) => {
    const fetch = mockApi({ startJob: { ...job, symbol: 'BBB', years }, getJob: () => ({ ...job, symbol: 'BBB', years }), result: { ...report, symbol: 'BBB', company_name: 'Beta', period: { ...report.period, years } } })
    render(<HistoricalAnalysis />)
    await userEvent.selectOptions(await screen.findByRole('combobox', { name: 'Stock to analyze' }), 'BBB')
    await userEvent.click(screen.getByRole('radio', { name: years === 1 ? '1 year' : `${years} years` }))
    await userEvent.click(screen.getByRole('button', { name: 'Run historical analysis' }))
    expect(await screen.findByRole('img', { name: 'Cumulative realized return percentage' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'BBB Beta' })).toBeInTheDocument()
    const call = fetch.mock.calls.find(([, init]) => init?.method === 'POST')
    expect(JSON.parse(call[1].body)).toEqual({ ...execution, symbol: 'BBB', years, strategy })
    expect(fetch.mock.calls.every(([path]) => path.startsWith('/api/backtests'))).toBe(true)
  })

  it('restores a saved report with its execution settings and CSV link', async () => {
    mockApi({ jobs: [job], result: { ...report, settings: { strategy, execution: { ...execution, quantity: 5 } } } })
    render(<HistoricalAnalysis />)
    expect(await screen.findByRole('link', { name: /Download trades CSV/ })).toHaveAttribute('href', '/api/backtests/saved/trades.csv')
    expect(screen.getByLabelText('Shares per trade')).toHaveValue(5)
    expect(screen.getByText('Undefined until a losing trade exists')).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Trade history 2' })).toBeInTheDocument()
  })

  it('uses the signed-in request path for private analysis data and trade downloads', async () => {
    const requestMarket = vi.fn((path, init = {}) => {
      if (path === '/api/backtests/high-probability/prescanned') return Promise.resolve({ state: 'waiting', report: null })
      if (path === '/api/backtests/high-probability/options') return Promise.resolve({ defaults: highProbabilityDefaults })
      if (path === '/api/backtests/high-probability') return Promise.resolve({ jobs: [] })
      if (path === '/api/backtests/options') return Promise.resolve(options)
      if (path === '/api/backtests') return Promise.resolve({ jobs: [job] })
      if (path.endsWith('/result')) return Promise.resolve(report)
      return Promise.resolve({ job })
    })
    const downloadPrivate = vi.fn().mockResolvedValue(new Blob(['trade ledger'], { type: 'text/csv' }))
    const createObjectURL = vi.fn(() => 'blob:private-trades')
    const revokeObjectURL = vi.fn()
    Object.defineProperty(URL, 'createObjectURL', { configurable: true, value: createObjectURL })
    Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, value: revokeObjectURL })
    render(<HistoricalAnalysis requestMarket={requestMarket} downloadPrivate={downloadPrivate} />)
    expect(await screen.findByRole('button', { name: /Download trades CSV/ })).toBeInTheDocument()
    expect(requestMarket.mock.calls.map(([path]) => path)).toEqual(expect.arrayContaining([
      '/api/backtests/options', '/api/backtests', '/api/backtests/saved', '/api/backtests/saved/result',
    ]))
    await userEvent.click(screen.getByRole('button', { name: /Download trades CSV/ }))
    expect(downloadPrivate).toHaveBeenCalledWith('/api/backtests/saved/trades.csv')
    expect(createObjectURL).toHaveBeenCalledOnce()
  })

  it('filters pending signals and expands completed trade details without changing summary metrics', async () => {
    mockApi({ jobs: [job] })
    render(<HistoricalAnalysis />)
    const ledger = await screen.findByRole('region', { name: 'Trade history 2' })
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Filter historical trades' }), 'pending')
    expect(within(ledger).getByText('Bullish retest')).toBeInTheDocument()
    expect(within(ledger).queryByText('Resistance breakout')).not.toBeInTheDocument()
    expect(screen.getByText('100.0%', { selector: 'strong' })).toBeInTheDocument()
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Filter historical trades' }), 'closed')
    await userEvent.click(within(ledger).getByRole('button', { name: /Details for signal/ }))
    expect(within(ledger).getByText('Target reached')).toBeInTheDocument()
    expect(within(ledger).getByText('Initial risk')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Monthly' }))
    expect(screen.getByText('2025-01')).toBeInTheDocument()
  })

  it('restores a running job, disables duplicate submissions, and polls to completion', async () => {
    let polls = 0
    mockApi({ jobs: [{ ...job, state: 'running', phase: 'downloading' }], getJob: () => ++polls === 1 ? { ...job, state: 'running', phase: 'analyzing' } : job })
    render(<HistoricalAnalysis />)
    expect(await screen.findByRole('button', { name: 'Analyzing…' })).toBeDisabled()
    expect(screen.getByRole('radio', { name: '1 year' })).toBeDisabled()
    expect(screen.getByRole('combobox', { name: 'Stock to analyze' })).toBeDisabled()
    expect(await screen.findByRole('img', { name: 'Cumulative realized return percentage' }, { timeout: 3000 })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Run historical analysis' })).toBeEnabled()
  })

  it('passes edited costs and strategy settings to the analysis', async () => {
    const fetch = mockApi()
    render(<HistoricalAnalysis />)
    await screen.findByRole('combobox', { name: 'Stock to analyze' })
    await userEvent.click(screen.getByText('Execution & strategy settings'))
    fireEvent.change(screen.getByLabelText('Fees per side (bps)'), { target: { value: '15' } })
    fireEvent.change(screen.getByLabelText('Slippage per fill (bps)'), { target: { value: '7' } })
    fireEvent.change(screen.getByLabelText('Target reward / risk'), { target: { value: '2' } })
    await userEvent.click(screen.getByRole('checkbox', { name: 'Move stop to break-even at 50% of target' }))
    await userEvent.click(screen.getByRole('checkbox', { name: 'Extend target at 80% of the original target (next resistance or 2R)' }))
    await userEvent.selectOptions(screen.getByLabelText('Overlapping signals'), 'one_position')
    await userEvent.click(screen.getByRole('button', { name: 'Run historical analysis' }))
    await waitFor(() => expect(fetch.mock.calls.some(([, init]) => init?.method === 'POST')).toBe(true))
    const body = JSON.parse(fetch.mock.calls.find(([, init]) => init?.method === 'POST')[1].body)
    expect(body).toMatchObject({ fee_bps: 15, slippage_bps: 7, position_mode: 'one_position', strategy: { reward_risk: 2, breakeven_at_half_target: false, target_shift_after_first_target: true } })
  })

  it('shows backend failures and keeps the retry controls available', async () => {
    mockApi({ startError: 'Connect to Kite before starting historical analysis.' })
    const connection = vi.fn()
    render(<HistoricalAnalysis onConnection={connection} />)
    await screen.findByRole('combobox', { name: 'Stock to analyze' })
    await userEvent.click(screen.getByRole('button', { name: 'Run historical analysis' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Connect to Kite')
    expect(screen.getByRole('button', { name: 'Run historical analysis' })).toBeEnabled()
    await userEvent.click(screen.getByRole('button', { name: 'Manage connection' }))
    expect(connection).toHaveBeenCalledOnce()
  })

  it('handles an empty shortlist without making any analysis request', async () => {
    const fetch = mockApi({ choices: { ...options, stocks: [] } })
    render(<HistoricalAnalysis />)
    expect(await screen.findByText(/No stocks are available yet/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Run historical analysis' })).toBeDisabled()
    expect(fetch.mock.calls.some(([, init]) => init?.method === 'POST')).toBe(false)
  })

  it('preselects a stock opened from details without replacing it with a different saved report', async () => {
    mockApi({ jobs: [job] })
    render(<HistoricalAnalysis initialSymbol="BBB" />)
    expect(await screen.findByRole('combobox', { name: 'Stock to analyze' })).toHaveValue('BBB')
    expect(screen.queryByRole('img')).not.toBeInTheDocument()
  })

  it('shows a loading error with a working retry', async () => {
    const fetch = mockApi()
    fetch.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    render(<HistoricalAnalysis />)
    expect(await screen.findByRole('alert')).toHaveTextContent('cannot be reached')
    await userEvent.click(screen.getByRole('button', { name: 'Retry loading' }))
    expect(await screen.findByRole('combobox', { name: 'Stock to analyze' })).toBeEnabled()
  })

  it('loads the expanded trade chart only, marks fills and levels, and reuses saved candles on reopening', async () => {
    const fetch = mockApi({ jobs: [job] })
    render(<HistoricalAnalysis />)
    const ledger = await screen.findByRole('region', { name: 'Trade history 2' })
    expect(fetch.mock.calls.some(([path]) => path.endsWith('/chart'))).toBe(false)
    const toggle = within(ledger).getByRole('button', { name: 'Details for signal on 1 Jan 2025' })
    await userEvent.click(toggle)
    const chart = await screen.findByRole('img', { name: 'Candlestick chart for AAA, signal 1 Jan 2025' })
    expect(within(chart).getByText('Signal')).toBeInTheDocument()
    expect(within(chart).getByText('Entry')).toBeInTheDocument()
    expect(within(chart).getByText('Exit')).toBeInTheDocument()
    expect(within(chart).getByText('Stop ₹95.00')).toBeInTheDocument()
    expect(within(chart).getByText('Target ₹115.00')).toBeInTheDocument()
    expect(fetch.mock.calls.filter(([path]) => path.endsWith('/chart')).map(([path]) => path)).toEqual(['/api/backtests/saved/trades/2025-01-01/chart'])
    fireEvent.change(screen.getByRole('slider', { name: 'Inspect trade candle' }), { target: { value: '0' } })
    expect(screen.getByRole('status', { name: 'Inspected candle' })).toHaveTextContent('12 Dec 2024')
    await userEvent.click(screen.getByRole('button', { name: 'Exit context' }))
    expect(screen.getByRole('button', { name: 'Exit context' })).toHaveAttribute('aria-pressed', 'true')
    await userEvent.click(toggle)
    expect(screen.queryByRole('img', { name: /Candlestick chart for AAA/ })).not.toBeInTheDocument()
    await userEvent.click(toggle)
    expect(await screen.findByRole('img', { name: /Candlestick chart for AAA/ })).toBeInTheDocument()
    expect(fetch.mock.calls.filter(([path]) => path.endsWith('/chart'))).toHaveLength(1)
  })

  it('shows pending signal context without inventing entry or exit fills', async () => {
    mockApi({ jobs: [job] })
    render(<HistoricalAnalysis />)
    const ledger = await screen.findByRole('region', { name: 'Trade history 2' })
    await userEvent.click(within(ledger).getByRole('button', { name: 'Details for signal on 9 Nov 2026' }))
    const chart = await screen.findByRole('img', { name: 'Candlestick chart for AAA, signal 9 Nov 2026' })
    expect(within(chart).getByText('Signal')).toBeInTheDocument()
    expect(within(chart).queryByText('Entry')).not.toBeInTheDocument()
    expect(within(chart).queryByText('Exit')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Exit context' })).toBeDisabled()
    expect(screen.getByText(/This signal has no entry yet/)).toBeInTheDocument()
  })

  it('recovers a chart failure without losing the trade details or report', async () => {
    const fetch = mockApi({ jobs: [job] })
    const normal = fetch.getMockImplementation()
    let attempts = 0
    fetch.mockImplementation((path, init) => path.endsWith('/chart') && attempts++ === 0
      ? response({ detail: 'Saved candles could not be loaded.' }, false) : normal(path, init))
    render(<HistoricalAnalysis />)
    const ledger = await screen.findByRole('region', { name: 'Trade history 2' })
    await userEvent.click(within(ledger).getByRole('button', { name: 'Details for signal on 1 Jan 2025' }))
    expect(await within(ledger).findByRole('alert')).toHaveTextContent('Saved candles could not be loaded')
    expect(within(ledger).getByText('Target reached')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Retry chart' }))
    expect(await screen.findByRole('img', { name: /Candlestick chart for AAA/ })).toBeInTheDocument()
  })
  it('opens a high-probability signal history in the existing report workspace without a fresh stock analysis', async () => {
    const scanJob = { id: 'scan-result', state: 'complete', started_at: '2026-11-14' }
    const childJob = { ...job, id: 'selected-stock-log' }
    const scanReport = { id: scanJob.id, settings: highProbabilityDefaults, from: '2026-11-08', through: '2026-11-14', universe: { constituents: 501 }, analyzed_count: 501, run_status: 'complete', error_count: 0, errors: [], signals: [{ symbol: 'AAA', company_name: 'Alpha', signal_date: '2026-11-10', status: 'pending', signal_price: 100, stop_loss: 95, target: 110, win_rate_pct: 60, profit_factor: 51, reward_risk: 2, closed_trades: 10 }] }
    const fetch = vi.fn((path, init = {}) => {
      if (path === '/api/backtests/high-probability/options') return response({ defaults: highProbabilityDefaults })
      if (path === '/api/backtests/high-probability/prescanned') return response({ state: 'waiting', report: null })
      if (path === '/api/backtests/high-probability') return response({ jobs: [scanJob] })
      if (path === '/api/backtests/high-probability/scan-result') return response({ job: scanJob })
      if (path === '/api/backtests/high-probability/scan-result/result') return response(scanReport)
      if (path === '/api/backtests/high-probability/scan-result/stocks/AAA/analysis?signal_date=2026-11-10') return response({ job: childJob })
      if (path === '/api/backtests/options') return response(options)
      if (path === '/api/backtests') return response({ jobs: [] })
      if (path === '/api/backtests/selected-stock-log') return response({ job: childJob })
      if (path === '/api/backtests/selected-stock-log/result') return response({ ...report, id: childJob.id })
      throw new Error(`Unexpected request: ${path}`)
    })
    vi.stubGlobal('fetch', fetch)
    render(<HistoricalAnalysis />)
    await userEvent.selectOptions(await screen.findByRole('combobox', { name: 'Stock to analyze' }), 'BBB')
    fireEvent.change(screen.getByLabelText('Target reward / risk'), { target: { value: '3' } })
    await userEvent.selectOptions(await screen.findByRole('combobox', { name: 'Trade selection' }), 'custom')
    await userEvent.click(await screen.findByRole('button', { name: 'View historical trade logs for AAA on 2026-11-10' }))
    expect(await screen.findByRole('region', { name: 'Trade history 2' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'AAA Alpha' })).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Stock to analyze' })).toHaveValue('BBB')
    expect(screen.getByLabelText('Target reward / risk')).toHaveValue(3)
    expect(within(screen.getByRole('region', { name: 'Historical trade logs' })).queryByRole('region', { name: 'Trade history 2' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'View historical trade logs for AAA on 2026-11-10' }))
    await waitFor(() => expect(fetch.mock.calls.filter(([path]) => path === '/api/backtests/selected-stock-log/result')).toHaveLength(2))
    expect(await screen.findByRole('region', { name: 'Trade history 2' })).toBeInTheDocument()
    expect(screen.queryByText('Loading the completed report…')).not.toBeInTheDocument()
    expect(fetch.mock.calls.filter(([, init]) => init?.method === 'POST').map(([path]) => path)).toEqual([
      '/api/backtests/high-probability/scan-result/stocks/AAA/analysis?signal_date=2026-11-10',
      '/api/backtests/high-probability/scan-result/stocks/AAA/analysis?signal_date=2026-11-10',
    ])
  })

  it('shows the saved qualifying parameters and automatically opens the matched signal chart', async () => {
    mockApi({ jobs: [job], result: { ...report, source_context: {
      matched_signal_date: '2026-11-09', scan_settings: highProbabilityDefaults, profile: 'original',
      signal_plan: { signal_price: 100, stop_loss: 95, target: 110 },
      prior_statistics: { win_rate_pct: 60, profit_factor: 51, closed_trades: 10, average_holding_sessions: 8.5, history_from: '2023-11-09', history_through: '2026-11-08', history_fallback: true },
    } } })
    render(<HistoricalAnalysis />)
    const banner = await screen.findByRole('region', { name: 'High probability scan parameters' })
    expect(within(banner).getByRole('heading', { name: 'Trade log from High probability trades' })).toBeInTheDocument()
    expect(banner).toHaveTextContent('Selected signal: 9 Nov 2026')
    expect(banner).toHaveTextContent('Original strategy')
    expect(banner).toHaveTextContent('Signal price ₹100.00 · initial stop ₹95.00 · first target ₹110.00')
    expect(banner).toHaveTextContent('5-year history')
    expect(banner).toHaveTextContent('win rate > 30%')
    expect(banner).toHaveTextContent('profit factor > 1')
    expect(banner).toHaveTextContent('60.0% win rate')
    expect(banner).toHaveTextContent('51.00 profit factor')
    expect(banner).toHaveTextContent('10 earlier closed trades')
    expect(banner).toHaveTextContent('shorter history used')
    expect(banner).toHaveTextContent('Average hold: 8.5 trading sessions')
    const ledger = screen.getByRole('region', { name: 'Trade history 2' })
    expect(within(ledger).getByText('Selected high probability signal')).toBeInTheDocument()
    expect(within(ledger).getByRole('button', { name: 'Details for signal on 9 Nov 2026' })).toHaveAttribute('aria-expanded', 'true')
    expect(await within(ledger).findByRole('img', { name: 'Candlestick chart for AAA, signal 9 Nov 2026' })).toBeInTheDocument()
  })

})
