import highProbabilityDefaults from '../../backend/high_probability_defaults.json'
import balancedProfile from '../../backend/strategy_profiles/balanced.json'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import HighProbabilityTrades from './HighProbabilityTrades.jsx'

const base = '/api/backtests/high-probability'
const response = (data) => Promise.resolve({ ok: true, json: () => Promise.resolve(data) })
describe('High probability trades', () => {
  it('shows adjustable defaults and starts the whole universe scan only on request', async () => {
    const fetch = vi.fn((path, init) => response(path.endsWith('/options') ? { defaults: highProbabilityDefaults } : path.endsWith('/prescanned') ? { state: 'waiting', report: null } : init?.method === 'POST' ? { job: { id: 'scan', state: 'queued' } } : path === base ? { jobs: [] } : { job: { id: 'scan', state: 'running' } }))
    vi.stubGlobal('fetch', fetch)
    render(<HighProbabilityTrades />)
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Trade selection' }), 'custom')
    const button = await screen.findByRole('button', { name: 'Find high probability trades' })
    await waitFor(() => expect(button).toBeEnabled())
    expect(screen.getByLabelText('Signal lookback (calendar days)')).toHaveValue(7)
    expect(screen.getByLabelText('Historical performance period')).toHaveValue('5')
    expect(screen.getByLabelText('Win rate above (%)')).toHaveValue(30)
    expect(screen.getByLabelText('Profit factor above')).toHaveValue(1)
    expect(screen.getByLabelText('Minimum reward / risk (R)')).toHaveValue(2)
    expect(fetch.mock.calls.every(([, init]) => init?.method !== 'POST')).toBe(true)
    await userEvent.clear(screen.getByLabelText('Profit factor above'))
    await userEvent.type(screen.getByLabelText('Profit factor above'), '3')
    await userEvent.click(button)
    const payload = JSON.parse(fetch.mock.calls.find(([, init]) => init?.method === 'POST')[1].body)
    expect(payload).toMatchObject({ days: 7, win_rate_above: 30, profit_factor_above: 3, reward_risk: 2, years: 5 })
    expect(payload.symbol).toBeUndefined()
    expect(await screen.findByText(/securities checked/)).toBeInTheDocument()
  })

  it('restores saved results through the authenticated market client and discloses partial coverage', async () => {
    const job = { id: 'saved', state: 'complete', started_at: '2026-11-14' }
    const settings = { days: 7, years: 2, win_rate_above: 30, profit_factor_above: 50, reward_risk: 2 }
    const report = { settings, from: '2026-11-08', through: '2026-11-14', universe: { constituents: 501 }, analyzed_count: 500, run_status: 'partial', error_count: 1, errors: [{ symbol: 'BBB', reason: 'Missing history' }], signals: [{ symbol: 'AAA', company_name: 'Alpha', signal_date: '2026-11-10', status: 'pending', signal_price: 100, stop_loss: 95, target: 110, win_rate_pct: 60, profit_factor: 51, reward_risk: 2, closed_trades: 10, average_holding_sessions: 7.5, history_years_used: 3, history_fallback: true }] }
    const requestMarket = vi.fn((path) => Promise.resolve(path.endsWith('/options') ? { defaults: highProbabilityDefaults } : path === base ? { jobs: [job] } : path.endsWith('/result') ? report : { job }))
    render(<HighProbabilityTrades requestMarket={requestMarket} />)
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Trade selection' }), 'custom')
    expect(await screen.findByText('AAA')).toBeInTheDocument()
    expect(screen.getByText(/Incomplete coverage/)).toBeInTheDocument()
    const table = screen.getByRole('table')
    expect(within(table).getByText('60%')).toBeInTheDocument()
    expect(within(table).getByText('51')).toBeInTheDocument()
    expect(within(table).getByText('7.5 sessions')).toBeInTheDocument()
    expect(within(table).getByText('3y history · shorter')).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Search high probability trades'), 'ZZZ')
    expect(screen.getByText('No signals match this search.')).toBeInTheDocument()
    expect(requestMarket.mock.calls.every(([path]) => path.startsWith(base))).toBe(true)
  })
  it('keeps Original and Balanced separate and records custom changes without overwriting either preset', async () => {
    const requestMarket = vi.fn((path) => Promise.resolve(path.endsWith('/options')
      ? { defaults: highProbabilityDefaults, presets: [{ id: 'original', label: 'Original strategy', settings: highProbabilityDefaults }, balancedProfile] }
      : path.endsWith('/prescanned') ? { state: 'waiting', report: null } : { jobs: [] }))
    render(<HighProbabilityTrades requestMarket={requestMarket} />)
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Trade selection' }), 'custom')
    const preset = await screen.findByRole('combobox', { name: 'High probability strategy preset' })
    expect(preset).toHaveValue('original')
    await userEvent.selectOptions(preset, 'balanced')
    expect(screen.getByLabelText('Profit factor above')).toHaveValue(balancedProfile.settings.profit_factor_above)
    await userEvent.clear(screen.getByLabelText('Profit factor above'))
    await userEvent.type(screen.getByLabelText('Profit factor above'), '9')
    expect(preset).toHaveValue('custom')
    await userEvent.selectOptions(preset, 'original')
    expect(screen.getByLabelText('Profit factor above')).toHaveValue(highProbabilityDefaults.profit_factor_above)
    expect(requestMarket.mock.calls.every(([, init]) => init?.method !== 'POST')).toBe(true)
  })

  it('opens the selected stock log from saved scan settings even after the filter form changes', async () => {
    const job = { id: 'saved-scan', state: 'complete', started_at: '2026-11-14' }
    const report = { id: job.id, settings: { ...highProbabilityDefaults, fee_bps: 10 }, from: '2026-11-08', through: '2026-11-14', universe: { constituents: 501 }, analyzed_count: 501, run_status: 'complete', error_count: 0, errors: [], signals: [{ symbol: 'AAA', company_name: 'Alpha', signal_date: '2026-11-10', status: 'pending', signal_price: 100, stop_loss: 95, target: 110, win_rate_pct: 60, profit_factor: 51, reward_risk: 2, closed_trades: 10 }] }
    const requestMarket = vi.fn((path, init = {}) => Promise.resolve(
      init.method === 'POST' ? { job: { id: 'private-trade-log', state: 'complete' } }
        : path.endsWith('/options') ? { defaults: highProbabilityDefaults }
          : path.endsWith('/prescanned') ? { state: 'waiting', report: null }
            : path === base ? { jobs: [job] } : path.endsWith('/result') ? report : { job }))
    const onOpenAnalysis = vi.fn()
    render(<HighProbabilityTrades requestMarket={requestMarket} onOpenAnalysis={onOpenAnalysis} />)
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Trade selection' }), 'custom')
    const button = await screen.findByRole('button', { name: 'View historical trade logs for AAA on 2026-11-10' })
    await userEvent.clear(screen.getByLabelText('Scan fees per side (bps)'))
    await userEvent.type(screen.getByLabelText('Scan fees per side (bps)'), '99')
    await userEvent.click(button)
    await waitFor(() => expect(onOpenAnalysis).toHaveBeenCalledWith('private-trade-log'))
    const posts = requestMarket.mock.calls.filter(([, init]) => init?.method === 'POST')
    expect(posts).toHaveLength(1)
    expect(posts[0][0]).toBe(`${base}/saved-scan/stocks/AAA/analysis?signal_date=2026-11-10`)
    expect(posts[0][1].body).toBeUndefined()
    expect(screen.getByLabelText('Scan fees per side (bps)')).toHaveValue(99)
  })

  it('keeps the trade log action retryable when its saved history cannot be opened', async () => {
    const job = { id: 'saved-scan', state: 'complete', started_at: '2026-11-14' }
    const report = { id: job.id, settings: highProbabilityDefaults, from: '2026-11-08', through: '2026-11-14', universe: { constituents: 501 }, analyzed_count: 501, run_status: 'complete', error_count: 0, errors: [], signals: [{ symbol: 'AAA', company_name: 'Alpha', signal_date: '2026-11-10', status: 'pending', signal_price: 100, stop_loss: 95, target: 110, win_rate_pct: 60, profit_factor: 51, reward_risk: 2, closed_trades: 10 }] }
    let attempts = 0
    const requestMarket = vi.fn((path, init = {}) => {
      if (init.method === 'POST') return ++attempts === 1 ? Promise.reject(new Error('Saved history is unavailable. Please retry.')) : Promise.resolve({ job: { id: 'retried-log', state: 'complete' } })
      return Promise.resolve(path.endsWith('/options') ? { defaults: highProbabilityDefaults }
        : path.endsWith('/prescanned') ? { state: 'waiting', report: null }
          : path === base ? { jobs: [job] } : path.endsWith('/result') ? report : { job })
    })
    const onOpenAnalysis = vi.fn()
    render(<HighProbabilityTrades requestMarket={requestMarket} onOpenAnalysis={onOpenAnalysis} />)
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Trade selection' }), 'custom')
    const button = await screen.findByRole('button', { name: 'View historical trade logs for AAA on 2026-11-10' })
    await userEvent.click(button)
    expect(await screen.findByText('Saved history is unavailable. Please retry.')).toBeInTheDocument()
    expect(onOpenAnalysis).not.toHaveBeenCalled()
    await waitFor(() => expect(button).toBeEnabled())
    await userEvent.click(button)
    await waitFor(() => expect(onOpenAnalysis).toHaveBeenCalledWith('retried-log'))
    expect(attempts).toBe(2)
  })

  it('defaults to automatic weekly selection and closes manual controls when switched back', async () => {
    const requestMarket = vi.fn((path) => Promise.resolve(path.endsWith('/options')
      ? { defaults: highProbabilityDefaults }
      : path.endsWith('/prescanned') ? { state: 'ready', report: {
        strategy: highProbabilityDefaults.strategy, selection_policy: 'weekly_top5_win_rate_v1', from_date: '2026-11-09', through: '2026-11-13',
        universe: { index: 'Nifty Total Market', constituents: 753 }, analyzed_count: 751, signals: [],
      } } : { jobs: [] }))
    render(<HighProbabilityTrades requestMarket={requestMarket} />)
    const selection = screen.getByRole('combobox', { name: 'Trade selection' })
    expect(selection).toHaveValue('weekly_top5')
    expect(await screen.findByRole('heading', { name: 'This week’s top five 0' })).toBeInTheDocument()
    expect(screen.queryByRole('spinbutton')).not.toBeInTheDocument()
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
    expect(screen.getByRole('button',{name:'Move stop loss to break-even'})).toHaveAttribute('aria-pressed','true')
    expect(screen.getByRole('button',{name:'Extend target'})).toHaveAttribute('aria-pressed','true')
    expect(screen.queryByRole('button', { name: 'Find high probability trades' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Reset filters' })).not.toBeInTheDocument()
    await userEvent.selectOptions(selection, 'custom')
    const winRate = await screen.findByLabelText('Win rate above (%)')
    await waitFor(() => expect(winRate).toBeEnabled())
    await userEvent.clear(winRate)
    await userEvent.type(winRate, '80')
    await userEvent.selectOptions(selection, 'weekly_top5')
    expect(selection).toHaveValue('weekly_top5')
    expect(screen.queryByRole('spinbutton')).not.toBeInTheDocument()
    expect(screen.queryByRole('form', { name: 'High probability trade filters' })).not.toBeInTheDocument()
    expect(await screen.findByRole('heading', { name: 'This week’s top five 0' })).toBeInTheDocument()
    expect(requestMarket.mock.calls.every(([, init]) => init?.method !== 'POST')).toBe(true)
  })

  it('fetches the automatic list without sending manual parameters and keeps Fetch exclusive to automatic mode', async () => {
    let fetched = false
    const report = { strategy: highProbabilityDefaults.strategy, selection_policy: 'weekly_top5_win_rate_v1', from_date: '2026-11-09', through: '2026-11-13',
      universe: { constituents: 753 }, analyzed_count: 732, signals: [] }
    const requestMarket = vi.fn((path, init = {}) => {
      if (path.endsWith('/prescanned/refresh')) { fetched = true; return Promise.resolve({ state: 'ready' }) }
      return Promise.resolve(path.endsWith('/options') ? { defaults: highProbabilityDefaults }
        : path.endsWith('/prescanned') ? { state: fetched ? 'ready' : 'waiting', report: fetched ? report : null }
          : { jobs: [] })
    })
    render(<HighProbabilityTrades requestMarket={requestMarket} />)
    await userEvent.click(screen.getByRole('button', { name: 'Fetch weekly top five' }))
    expect(await screen.findByText('Latest weekly list fetched.')).toBeInTheDocument()
    expect(await screen.findByRole('heading', { name: 'This week’s top five 0' })).toBeInTheDocument()
    const posts = requestMarket.mock.calls.filter(([, init]) => init?.method === 'POST')
    expect(posts).toHaveLength(1)
    expect(posts[0][0]).toBe(`${base}/prescanned/refresh`)
    expect(posts[0][1].body).toBeUndefined()
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Trade selection' }), 'custom')
    expect(screen.queryByRole('button', { name: 'Fetch weekly top five' })).not.toBeInTheDocument()
    expect(screen.getByRole('form', { name: 'High probability trade filters' })).toBeInTheDocument()
  })

  it('keeps Fetch retryable and explains a failed refresh', async () => {
    const requestMarket = vi.fn((path, init = {}) => init.method === 'POST'
      ? Promise.reject(new Error('A market scan is already running. Please retry after it finishes.'))
      : Promise.resolve(path.endsWith('/options') ? { defaults: highProbabilityDefaults }
        : path.endsWith('/prescanned') ? { state: 'waiting', report: null } : { jobs: [] }))
    render(<HighProbabilityTrades requestMarket={requestMarket} />)
    const button = screen.getByRole('button', { name: 'Fetch weekly top five' })
    await userEvent.click(button)
    expect(await screen.findByText('A market scan is already running. Please retry after it finishes.')).toBeInTheDocument()
    expect(button).toBeEnabled()
    expect(screen.queryByRole('spinbutton')).not.toBeInTheDocument()
  })

  it('shows the fixed selection benchmarks as read-only information', async () => {
    const requestMarket = vi.fn((path) => Promise.resolve(path.endsWith('/options')
      ? { defaults: highProbabilityDefaults } : path.endsWith('/prescanned') ? { state: 'waiting', report: null } : { jobs: [] }))
    render(<HighProbabilityTrades requestMarket={requestMarket} />)
    await userEvent.click(await screen.findByText('Selection benchmarks'))
    const table = screen.getByRole('table')
    expect(within(table).getByText('More than 30%')).toBeInTheDocument()
    expect(within(table).getByText('More than 1')).toBeInTheDocument()
    expect(within(table).getByText('At least 5, closed before the signal')).toBeInTheDocument()
    expect(within(table).getByText('At least 2R')).toBeInTheDocument()
    expect(within(table).getByText('Shown in trading sessions; no holding-time cutoff')).toBeInTheDocument()
    expect(screen.queryByRole('spinbutton')).not.toBeInTheDocument()
  })

  it('keeps weekly switches independent and fetches only their selected combination', async () => {
    const requestMarket = vi.fn((path) => Promise.resolve(path.endsWith('/options')
      ? { defaults: highProbabilityDefaults } : path.endsWith('/refresh') ? { state: 'waiting' }
        : path.includes('/prescanned') ? { state: 'waiting', report: null } : { jobs: [] }))
    render(<HighProbabilityTrades requestMarket={requestMarket} />)
    const management=screen.getByRole('group',{name:'Weekly trade management'})
    const stop=within(management).getByRole('button',{name:'Move stop loss to break-even'})
    const target=within(management).getByRole('button',{name:'Extend target'})
    expect(stop).toHaveAttribute('aria-pressed','true');expect(target).toHaveAttribute('aria-pressed','true')
    await userEvent.click(stop)
    expect(stop).toHaveAttribute('aria-pressed','false');expect(target).toHaveAttribute('aria-pressed','true')
    await userEvent.click(screen.getByRole('button',{name:'Fetch weekly top five'}))
    const post=requestMarket.mock.calls.find(([,init])=>init?.method==='POST')
    expect(JSON.parse(post[1].body)).toEqual({breakeven_at_half_target:false,target_shift_after_first_target:true})
    expect(requestMarket.mock.calls.some(([path])=>path.includes('breakeven_at_half_target=false&target_shift_after_first_target=true'))).toBe(true)
    expect(screen.queryByRole('spinbutton')).not.toBeInTheDocument()
  })

  it('sorts the displayed five by holding time or win rate without rescanning', async () => {
    const signals=[{symbol:'SLOW',signal_date:'2026-11-13',win_rate_pct:90,closed_trades:10,profit_factor:2,average_holding_sessions:20},
      {symbol:'FAST',signal_date:'2026-11-13',win_rate_pct:70,closed_trades:15,profit_factor:2,average_holding_sessions:4}]
    const requestMarket=vi.fn((path)=>Promise.resolve(path.endsWith('/options')?{defaults:highProbabilityDefaults}
      :path.endsWith('/prescanned')?{state:'ready',report:{selection_policy:'weekly_top5_win_rate_v2',strategy:highProbabilityDefaults.strategy,
        universe:{constituents:753},signals,from_date:'2026-11-09',through:'2026-11-13'}}:{jobs:[]}))
    render(<HighProbabilityTrades requestMarket={requestMarket} />)
    await screen.findByText('SLOW')
    const table=within(screen.getByRole('region',{name:'Prescanned weekly high probability trades'})).getByRole('table')
    const stocks=()=>within(table).getAllByRole('row').slice(1).map((row)=>within(row).getAllByRole('cell')[0].textContent)
    expect(stocks()[0]).toContain('SLOW')
    await userEvent.click(screen.getByRole('button',{name:'Shortest average hold'}))
    expect(stocks()[0]).toContain('FAST')
    expect(screen.getByRole('button',{name:'Shortest average hold'})).toHaveAttribute('aria-pressed','true')
    expect(screen.getByRole('button',{name:'Highest win rate'})).toHaveAttribute('aria-pressed','true')
    await userEvent.click(screen.getByRole('button',{name:'Highest win rate'}))
    expect(stocks()[0]).toContain('FAST')
    expect(screen.getByRole('button',{name:'Shortest average hold'})).toHaveAttribute('aria-pressed','true')
    await userEvent.click(screen.getByRole('button',{name:'Shortest average hold'}))
    expect(screen.getByRole('button',{name:'Shortest average hold'})).toHaveAttribute('aria-pressed','false')
    expect(screen.getByRole('button',{name:'Highest win rate'})).toHaveAttribute('aria-pressed','false')
    expect(stocks()[0]).toContain('SLOW')
    await userEvent.click(screen.getByRole('button',{name:'Highest win rate'}))
    expect(stocks()[0]).toContain('SLOW')
    expect(requestMarket.mock.calls.every(([,init])=>init?.method!=='POST')).toBe(true)
    expect(signals[0].symbol).toBe('SLOW')
    const controls=screen.getByRole('group',{name:'Weekly trade management'})
    expect(within(controls).getAllByRole('button').slice(0,2).map((button)=>button.textContent)).toEqual(['Move stop loss to break-even','Extend target'])
  })

})
