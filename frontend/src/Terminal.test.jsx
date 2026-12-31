import highProbabilityDefaults from '../../backend/high_probability_defaults.json'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import Terminal from './Terminal.jsx'

const signal = { symbol: 'AAA', company_name: 'Alpha company', signal_date: '2026-11-06', entry: 105,
  stop_loss: 100, target: 112.5, scenario: '6.1 resistance breakout', outcome_state: 'unresolved', volume_ratio: 2 }
const fixture = {
  stocks: [{ symbol: 'AAA', company_name: 'Alpha company', selected: true, signal, quote: { last_price: 106, change_pct: 2, source: 'daily_close' } },
    { symbol: 'BBB', company_name: 'Beta company', selected: false, signal: null, quote: { last_price: 50, change_pct: -1 } }],
  signals: [signal], summary: { selected_count: 1, universe_count: 2, scanned_count: 2, latest_session: '2026-11-06', signal_sessions: 20 },
  settings: {}, job: null,
}
const response = (data) => Promise.resolve({ ok: true, json: () => Promise.resolve(data) })
function setup() {
  const fetch = vi.fn().mockImplementation(() => response(fixture))
  vi.stubGlobal('fetch', fetch)
  render(<Terminal session={{ display_name: 'Example' }} onConnection={vi.fn()} />)
  return fetch
}
beforeEach(() => { vi.unstubAllGlobals(); localStorage.clear(); window.history.replaceState(null, '', '/') })

describe('Market terminal', () => {
  it('makes the private demo portfolio available to customer accounts', async () => {
    const requestMarket = vi.fn(async (path) => path.startsWith('/api/demo-portfolio')
      ? { starting_balance: 100000, available_cash: 100000, portfolio_value: 100000, reserved_cash: 0, orders: [] }
      : fixture)
    render(<Terminal session={{ display_name: 'Customer' }} customer requestMarket={requestMarket}
      privateWorkspace={{ watchlist: [], preferences: {} }} onSaveWorkspace={vi.fn()} />)
    await userEvent.click(screen.getByRole('button', { name: 'Demo portfolio', exact: true }))
    expect(await screen.findByRole('heading', { name: 'Demo portfolio.' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '＋ Buy' })).toBeInTheDocument()
    expect(requestMarket).toHaveBeenCalledWith('/api/demo-portfolio', expect.objectContaining({ headers: { 'X-MyAlgo-Account-Scope': 'user' } }))
  })

  it('offers Demo portfolio and removes Performance screen from the workspace', async () => {
    setup()
    const navigation = screen.getByRole('navigation', { name: 'Terminal navigation' })
    expect(within(navigation).getByRole('button', { name: 'Demo portfolio' })).toBeInTheDocument()
    expect(within(navigation).queryByRole('button', { name: /Performance screen/ })).not.toBeInTheDocument()
    await userEvent.click(await screen.findByRole('button', { name: 'Buy AAA in demo' }))
    const dialog = await screen.findByRole('dialog', { name: 'Buy a stock' })
    expect(within(dialog).getByRole('combobox', { name: 'Stock to buy' })).toHaveValue('AAA')
    expect(within(dialog).getByRole('radio', { name: 'Market', exact: true })).toBeChecked()
    expect(within(dialog).getByRole('radio', { name: 'Limit', exact: true })).not.toBeChecked()
  })

  it('keeps the About Us link with terminal branding above the administrator workspace', () => {
    setup()
    const shell = document.querySelector('.terminal-shell')
    const pageHeader = document.querySelector('.terminal-site-header')
    expect(shell.firstElementChild).toBe(pageHeader)
    expect(shell.children[1]).toHaveClass('terminal-sidebar')
    expect(shell.children[2]).toHaveClass('terminal-main')
    expect(shell.querySelector('.market-ticker')).not.toBeInTheDocument()
    expect(within(pageHeader).getByRole('link', { name: 'Spicy Pips home' })).toBeInTheDocument()
    const aboutLink = within(pageHeader).getByRole('link', { name: 'About Us' })
    expect(aboutLink).toHaveAttribute('href', '/about')
    expect(aboutLink).toHaveClass('about-link')
    expect(pageHeader).not.toHaveTextContent('Workspace')
    expect(pageHeader).not.toHaveTextContent('Stock terminal')
    expect(within(pageHeader).getByRole('button', { name: 'Example account menu' })).toHaveAttribute('aria-expanded', 'false')
    expect(shell.querySelector('.sidebar-account')).not.toBeInTheDocument()
  })

  it('puts administrator account, theme, and sign out actions in the header menu', async () => {
    const connect = vi.fn()
    const signOut = vi.fn()
    render(<Terminal session={{ display_name: 'Owner' }} onConnection={connect} onSignOut={signOut} />)
    const trigger = screen.getByRole('button', { name: 'Owner account menu' })
    expect(trigger.querySelector('.account-avatar')).toHaveTextContent('O')
    expect(document.querySelector('.sidebar-account')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Switch to dark mode' })).not.toBeInTheDocument()

    await userEvent.click(trigger)
    const menu = screen.getByRole('menu', { name: 'Account menu' })
    expect(trigger).toHaveAttribute('aria-expanded', 'true')
    const manageConnection = within(menu).getByRole('menuitem', { name: 'Manage Kite connection' })
    expect(manageConnection).toBeInTheDocument()
    expect(manageConnection).toHaveFocus()
    await userEvent.keyboard('{ArrowDown}')
    expect(within(menu).getByRole('menuitem', { name: 'Dark mode' })).toHaveFocus()
    await userEvent.keyboard('{ArrowUp}')
    expect(manageConnection).toHaveFocus()
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
    expect(trigger).toHaveFocus()

    await userEvent.click(trigger)
    await userEvent.click(document.body)
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
    await userEvent.click(trigger)
    await userEvent.click(screen.getByRole('menuitem', { name: 'Manage Kite connection' }))
    expect(connect).toHaveBeenCalledOnce()
    await userEvent.click(trigger)
    await userEvent.click(screen.getByRole('menuitem', { name: 'Dark mode' }))
    expect(document.querySelector('.terminal-shell')).toHaveAttribute('data-theme', 'dark')
    expect(localStorage.getItem('myalgo-theme')).toBe('dark')
    await userEvent.click(trigger)
    await userEvent.click(screen.getByRole('menuitem', { name: 'Sign out' }))
    expect(signOut).toHaveBeenCalledOnce()
  })

  it('loads selected stocks and their entry, stop and target', async () => {
    setup()
    expect(await screen.findByRole('button', { name: /AAA Alpha company/ })).toBeInTheDocument()
    expect(screen.getByText('112.50')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /BBB Beta/ })).not.toBeInTheDocument()
  })

  it('omits setup and observation columns from both stock table views', async () => {
    setup()
    await screen.findByRole('button', { name: /AAA Alpha company/ })

    const mainTable = screen.getByRole('table')
    expect(within(mainTable).queryByRole('columnheader', { name: 'SETUP' })).not.toBeInTheDocument()
    expect(within(mainTable).queryByRole('columnheader', { name: 'OBSERVATION' })).not.toBeInTheDocument()
    expect(within(mainTable).getAllByRole('columnheader')).toHaveLength(9)
    expect(within(mainTable).getAllByRole('row')[1].querySelectorAll('td')).toHaveLength(9)
    expect(mainTable.querySelector('time.signal-date')).toHaveAttribute('dateTime', '2026-11-06')
    expect(mainTable.querySelector('time.signal-date').textContent).toContain('6 Nov')
    expect(mainTable.querySelector('.mobile-signal-date')).toHaveTextContent('Signal 6 Nov')
    expect(within(mainTable).getByRole('columnheader', { name: 'POTENTIAL LEFT %' })).toHaveAttribute('title', expect.stringContaining('Entry-to-target distance is 100%'))
    expect(within(mainTable).getAllByRole('row')[1].querySelectorAll('td')[8]).toHaveTextContent('+86.67%')

    await userEvent.click(screen.getByRole('button', { name: 'View full list of selected stocks' }))
    const fullList = within(screen.getByRole('region', { name: 'Selected stocks full list' })).getByRole('table')
    expect(within(fullList).queryByRole('columnheader', { name: 'SETUP' })).not.toBeInTheDocument()
    expect(within(fullList).queryByRole('columnheader', { name: 'OBSERVATION' })).not.toBeInTheDocument()
    expect(within(fullList).getAllByRole('columnheader')).toHaveLength(9)
    expect(within(fullList).getAllByRole('row')[1].querySelectorAll('td')).toHaveLength(9)
    expect(fullList.querySelector('time.signal-date')).toHaveAttribute('dateTime', '2026-11-06')
    expect(within(fullList).getAllByRole('row')[1].querySelectorAll('td')[8]).toHaveTextContent('+86.67%')
  })

  it('shows remaining entry-to-target potential without clamping and dashes for invalid inputs', async () => {
    const forPrice = (symbol, lastPrice, entry = 100, target = 120) => ({
      ...fixture.stocks[0], symbol, company_name: symbol,
      signal: { ...signal, entry, target }, quote: { last_price: lastPrice },
    })
    const stocks = [
      forPrice('ATENTRY', 100),
      forPrice('HALF', 110),
      forPrice('ATTARGET', 120),
      forPrice('BELOW', 90),
      forPrice('ABOVE', 130),
      forPrice('ZERO-RANGE', 100, 100, 100),
      forPrice('NO-ENTRY', 100, null, 120),
      forPrice('NO-TARGET', 100, 100, null),
      forPrice('ZERO-PRICE', 0),
      forPrice('INFINITE-PRICE', Infinity),
      forPrice('NO-PRICE', null),
    ]
    vi.stubGlobal('fetch', vi.fn().mockImplementation(() => response({ ...fixture, stocks })))
    render(<Terminal session={{ display_name: 'Example' }} onConnection={vi.fn()} />)
    const table = await screen.findByRole('table')
    const rowCells = (symbol) => within(table).getAllByRole('row').find((row) => row.textContent.includes(symbol)).querySelectorAll('td')
    expect(rowCells('ATENTRY')[8]).toHaveTextContent('+100.00%')
    expect(rowCells('HALF')[8]).toHaveTextContent('+50.00%')
    expect(rowCells('ATTARGET')[8]).toHaveTextContent('+0.00%')
    expect(rowCells('BELOW')[8]).toHaveTextContent('+150.00%')
    expect(rowCells('ABOVE')[8]).toHaveTextContent('-50.00%')
    for (const symbol of ['ZERO-RANGE', 'NO-ENTRY', 'NO-TARGET', 'ZERO-PRICE', 'INFINITE-PRICE', 'NO-PRICE']) {
      expect(rowCells(symbol)[8]).toHaveTextContent('—')
    }
  })

  it('shows potential left in stock details using the latest quote', async () => {
    const detail = {
      company_name: 'Alpha company',
      candles: [{ date: '2026-11-06', open: 101, high: 108, low: 100, close: 105, volume: 1200 }],
      signal,
      quote: { last_price: 120, as_of: '2026-11-12T09:30:00+05:30', source: 'kite_quote' },
    }
    vi.stubGlobal('fetch', vi.fn().mockImplementation((path) => response(String(path).includes('/stocks/AAA') ? detail : fixture)))
    render(<Terminal session={{ display_name: 'Example' }} onConnection={vi.fn()} />)
    await userEvent.click(await screen.findByRole('button', { name: /AAA Alpha company/ }))
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText('Potential left')).toBeInTheDocument()
    expect(dialog.querySelector('.detail-signal-heading time.signal-date')).toHaveAttribute('dateTime', '2026-11-06')
    expect(dialog.querySelector('.detail-signal-heading time.signal-date')).toHaveTextContent('6 Nov')
    expect(within(dialog).getByText('-100.00%')).toBeInTheDocument()
    expect(within(dialog).getByText(/Latest market snapshot/)).toBeInTheDocument()
  })

  it('removes the all-stocks section from workspace navigation', async () => {
    setup()
    await screen.findByText('Ranked breakout signals')
    expect(screen.queryByRole('button', { name: /All stocks/ })).not.toBeInTheDocument()
    expect(within(screen.getByRole('navigation', { name: 'Terminal navigation' })).getByRole('button', { name: /Selected stocks/ })).toHaveClass('active')
    expect(screen.getByRole('button', { name: /Watchlist/ })).toBeInTheDocument()
  })

  it('expands stock search, filters companies and symbols, and retains the query when collapsed', async () => {
    setup()
    await screen.findByText('Ranked breakout signals')
    const trigger = screen.getByRole('button', { name: 'Open stock search' })
    expect(screen.queryByRole('searchbox', { name: 'Search stocks' })).not.toBeInTheDocument()
    await userEvent.click(trigger)
    const input = screen.getByRole('searchbox', { name: 'Search stocks' })
    await waitFor(() => expect(input).toHaveFocus())
    await userEvent.type(input, 'nomatch')
    expect(screen.getByText('No stocks match these filters.')).toBeInTheDocument()
    await userEvent.keyboard('{Escape}')
    expect(trigger).toHaveFocus()
    expect(trigger).toHaveAccessibleName('Open stock search, filter active')
    await userEvent.click(trigger)
    expect(screen.getByRole('searchbox', { name: 'Search stocks' })).toHaveValue('nomatch')
  })

  it('saves watchlist symbols without credentials', async () => {
    setup()
    await userEvent.click(await screen.findByRole('button', { name: 'Watch AAA' }))
    expect(JSON.parse(localStorage.getItem('myalgo-watchlist'))).toEqual(['AAA'])
    await userEvent.click(screen.getByRole('button', { name: /Watchlist/ }))
    expect(screen.getByRole('button', { name: /AAA Alpha/ })).toBeInTheDocument()
  })

  it('places the watchlist under the terminal heading without the scan cards or strategy guide', async () => {
    setup()
    await screen.findByText('Ranked breakout signals')
    await userEvent.click(screen.getByRole('button', { name: /Watchlist/ }))
    const watchlistHeading = await screen.findByRole('heading', { name: /Your watchlist/ })
    const titleRow = document.querySelector('.terminal-title-row')
    expect(titleRow.nextElementSibling).toBe(watchlistHeading.closest('.stock-table-panel'))
    expect(screen.queryByRole('region', { name: 'Scan overview' })).not.toBeInTheDocument()
    expect(document.querySelector('.strategy-guide')).toBeNull()
  })

  it('omits incomplete coverage notices and keeps saved-universe notices dismissible', async () => {
    const noticesFixture = {
      ...fixture,
      summary: { ...fixture.summary, run_status: 'partial', scanned_count: 480, source_constituent_count: 500,
        unmapped_count: 3, error_count: 17, needs_universe_refresh: true, universe: 'Nifty 200', completed_at: '2026-11-11T10:00:00Z' },
    }
    vi.stubGlobal('fetch', vi.fn().mockImplementation(() => response(noticesFixture)))
    render(<Terminal session={{ display_name: 'Example' }} onConnection={vi.fn()} />)

    const universeNotice = await screen.findByRole('status', { name: 'Saved universe notification' })
    expect(screen.queryByRole('status', { name: 'Incomplete coverage notification' })).not.toBeInTheDocument()
    expect(universeNotice).toBeInTheDocument()

    await userEvent.click(within(universeNotice).getByRole('button', { name: 'Dismiss saved universe notice' }))
    expect(screen.queryByRole('status', { name: 'Saved universe notification' })).not.toBeInTheDocument()
  })

  it('provides the same dismiss control for failed and completed refresh notices', async () => {
    const noticeCases = [
      { state: 'failed', role: 'alert', label: 'Failed refresh notification', close: 'Dismiss failed refresh notification' },
      { state: 'complete', role: 'status', label: 'Completed refresh notification', close: 'Dismiss completed refresh notification' },
    ]
    for (const item of noticeCases) {
      vi.stubGlobal('fetch', vi.fn().mockImplementation(() => response({ ...fixture, job: { id: `${item.state}-job`, state: item.state, message: `${item.state} scan message` } })))
      const { unmount } = render(<Terminal session={{ display_name: 'Example' }} onConnection={vi.fn()} />)
      const notice = await screen.findByRole(item.role, { name: item.label })
      const dismiss = within(notice).getByRole('button', { name: item.close })
      expect(dismiss).toBeVisible()
      expect(dismiss).toHaveClass('terminal-notice-dismiss')
      await userEvent.click(dismiss)
      expect(screen.queryByRole(item.role, { name: item.label })).not.toBeInTheDocument()
      unmount()
    }
  })

  it('recovers from an HTML hosting response with Retry instead of showing a JSON parser error', async () => {
    const fetch = vi.fn().mockImplementation(() => Promise.resolve({
      ok: false, status: 502,
      json: async () => JSON.parse('<!doctype html><title>Temporarily unavailable</title>'),
    }))
    vi.stubGlobal('fetch', fetch)
    render(<Terminal session={{ display_name: 'Example' }} onConnection={vi.fn()} />)
    const notice = await screen.findByRole('alert', { name: 'Market terminal error' })
    expect(notice).toHaveTextContent('Spicy Pips is temporarily unavailable. Please retry in a moment.')
    expect(notice).not.toHaveTextContent('Unexpected token')
    expect(notice).not.toHaveTextContent('doctype')
    fetch.mockImplementation(() => response(fixture))
    await userEvent.click(within(notice).getByRole('button', { name: 'Retry', exact: true }))
    expect(await screen.findByRole('button', { name: 'AAA Alpha company' })).toBeInTheDocument()
    expect(screen.queryByRole('alert', { name: 'Market terminal error' })).not.toBeInTheDocument()
  })

  it('shows a new error notification after the current one is dismissed', async () => {
    const failRequest = () => Promise.resolve({ ok: false, json: () => Promise.resolve({ detail: 'Market service unavailable' }) })
    const fetch = vi.fn().mockImplementation(failRequest)
    vi.stubGlobal('fetch', fetch)
    render(<Terminal session={{ display_name: 'Example' }} onConnection={vi.fn()} />)
    let notice = await screen.findByRole('alert', { name: 'Market terminal error' })
    expect(within(notice).getByRole('button', { name: 'Dismiss error notification' })).toBeVisible()
    await userEvent.click(within(notice).getByRole('button', { name: 'Dismiss error notification' }))
    expect(screen.queryByRole('alert', { name: 'Market terminal error' })).not.toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Refresh data & run algo' }))
    notice = await screen.findByRole('alert', { name: 'Market terminal error' })
    expect(notice).toHaveTextContent('Market service unavailable')
  })

  it('opens the strategy guide from the terminal actions and closes it with Escape', async () => {
    setup()
    await screen.findByText('Ranked breakout signals')
    const actions = document.querySelector('.terminal-actions')
    const guideButton = within(actions).getByRole('button', { name: 'Strategy guide' })
    const exportLink = within(actions).getByRole('link', { name: 'Export signals' })
    expect(exportLink).toHaveClass('strategy-help-export')
    expect(exportLink).not.toHaveClass('t-button')
    expect(exportLink).toHaveAttribute('href', '/api/terminal/export')
    expect(exportLink).toHaveAttribute('download')
    expect(within(actions).getByRole('button', { name: 'Refresh data & run algo' })).toBeInTheDocument()
    expect(guideButton).toHaveAttribute('aria-expanded', 'false')

    await userEvent.click(guideButton)
    expect(guideButton).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByRole('region', { name: 'Strategy guide' })).toHaveTextContent('How the algo works')

    fireEvent.keyDown(document, { key: 'Escape' })
    await waitFor(() => expect(guideButton).toHaveAttribute('aria-expanded', 'false'))
    expect(guideButton).toHaveFocus()
  })

  it('reveals compact controls on first touch before activating them on the next tap', async () => {
    vi.stubGlobal('matchMedia', vi.fn().mockReturnValue({ matches: true }))
    setup()
    await screen.findByText('Ranked breakout signals')
    const actions = document.querySelector('.terminal-actions')
    const guideButton = within(actions).getByRole('button', { name: 'Strategy guide' })
    const exportLink = within(actions).getByRole('link', { name: 'Export signals' })

    fireEvent.click(guideButton, { detail: 1 })
    expect(guideButton).toHaveClass('strategy-help-toggle')
    expect(guideButton.closest('.strategy-help')).toHaveClass('label-revealed')
    expect(guideButton).toHaveAttribute('aria-expanded', 'false')
    fireEvent.pointerDown(document.body)
    expect(guideButton.closest('.strategy-help')).not.toHaveClass('label-revealed')

    fireEvent.click(guideButton, { detail: 1 })
    await userEvent.click(guideButton)
    expect(guideButton).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByRole('region', { name: 'Strategy guide' })).toBeInTheDocument()

    expect(fireEvent.click(exportLink, { detail: 1 })).toBe(false)
    expect(exportLink).toHaveClass('label-revealed')
    expect(exportLink).toHaveAttribute('href', '/api/terminal/export')
    exportLink.setAttribute('href', '#download-test')
    expect(fireEvent.click(exportLink, { detail: 1 })).toBe(true)
    exportLink.setAttribute('href', '/api/terminal/export')
    fireEvent.click(guideButton, { detail: 0 })
    expect(guideButton).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(guideButton, { detail: 0 })
    expect(guideButton).toHaveAttribute('aria-expanded', 'true')
  })

  it('starts a fresh scan and disables duplicate refresh clicks', async () => {
    const fetch = setup()
    await screen.findByText('Ranked breakout signals')
    fetch.mockImplementationOnce(() => response({ job: { id: 'test', state: 'running', phase: 'fetching', completed: 10, total: 250 } }))
    await userEvent.click(screen.getByRole('button', { name: 'Refresh data & run algo' }))
    expect(fetch.mock.calls.at(-1)[0]).toBe('/api/terminal/refresh?signal_days=20')
    expect(fetch.mock.calls.at(-1)[1].method).toBe('POST')
    expect(screen.getByRole('button', { name: 'Refreshing…' })).toBeDisabled()
    expect(screen.getByText('10 / 250 stocks')).toBeInTheDocument()
  })

  it('restores active scan progress when reopening the page', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation(() => response({ ...fixture, job: { id: 'active', state: 'running', phase: 'fetching', completed: 80, total: 250 } })))
    render(<Terminal session={{ display_name: 'Example' }} onConnection={() => {}} />)
    expect(await screen.findByText('80 / 250 stocks')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Refreshing…' })).toBeDisabled()
  })

  it('opens a stock chart and closes the detail panel with Escape', async () => {
    const fetch = setup()
    await screen.findByText('Ranked breakout signals')
    fetch.mockImplementationOnce(() => response({ symbol: 'AAA', company_name: 'Alpha company', signal,
      candles: [{ date: '2026-11-06', open: 100, high: 108, low: 99, close: 105, volume: 1000 }] }))
    await userEvent.click(screen.getByRole('button', { name: /AAA Alpha company/ }))
    const dialog = screen.getByRole('dialog')
    expect(await within(dialog).findByRole('img', { name: /Completed daily candle chart/ })).toBeInTheDocument()
    fireEvent.keyDown(document, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  })

  it('opens historical analysis directly from a shortlisted stock detail', async () => {
    const fetch = setup()
    await screen.findByText('Ranked breakout signals')
    fetch.mockImplementation((path) => {
      if (path.includes('/stocks/')) return response({ symbol: 'AAA', company_name: 'Alpha company', signal, candles: [] })
      if (path === '/api/backtests/high-probability/options') return response({ defaults: highProbabilityDefaults })
    if (path === '/api/backtests/high-probability') return response({ jobs: [] })
      if (path === '/api/backtests/options') return response({ stocks: [{ symbol: 'AAA', company_name: 'Alpha company' }], years: [1, 2, 3, 5], default_years: 2, defaults: { quantity: 1, fee_bps: 0, slippage_bps: 0, position_mode: 'independent_signals', same_bar_policy: 'stop_first' }, strategy_defaults: {} })
      if (path === '/api/backtests') return response({ jobs: [] })
      return response(fixture)
    })
    await userEvent.click(screen.getByRole('button', { name: /AAA Alpha company/ }))
    await userEvent.click(await screen.findByRole('button', { name: 'Analyze this stock’s history' }))
    expect(await screen.findByRole('combobox', { name: 'Stock to analyze' })).toHaveValue('AAA')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(window.location.hash).toBe('#history')
    await userEvent.click(within(screen.getByRole('navigation', { name: 'Terminal navigation' })).getByRole('button', { name: /Selected stocks/ }))
    expect(await screen.findByText('Ranked breakout signals')).toBeInTheDocument()
    expect(window.location.hash).toBe('')
  })
})

describe('Customer market terminal', () => {
  it('keeps the About Us link with terminal branding above the Google user workspace', () => {
    render(<Terminal customer session={{ display_name: 'Customer' }} requestMarket={vi.fn().mockResolvedValue(fixture)} privateWorkspace={{ watchlist: [], preferences: {} }} onSaveWorkspace={vi.fn()} onConnection={vi.fn()} />)
    const shell = document.querySelector('.terminal-shell')
    const pageHeader = document.querySelector('.terminal-site-header')
    expect(shell.firstElementChild).toBe(pageHeader)
    expect(shell.children[1]).toHaveClass('terminal-sidebar')
    expect(shell.children[2]).toHaveClass('terminal-main')
    expect(shell.querySelector('.market-ticker')).not.toBeInTheDocument()
    expect(within(pageHeader).getByRole('link', { name: 'Spicy Pips home' })).toBeInTheDocument()
    const aboutLink = within(pageHeader).getByRole('link', { name: 'About Us' })
    expect(aboutLink).toHaveAttribute('href', '/about')
    expect(aboutLink).toHaveClass('about-link')
    expect(pageHeader).not.toHaveTextContent('Workspace')
    expect(pageHeader).not.toHaveTextContent('Stock terminal')
  })

  it('opens account profile settings from the header menu and keeps Google email read-only', async () => {
    const accountProfile = { display_name: 'Mira Rao', email: 'mira@example.com', provider: 'Google', google_avatar_url: 'https://lh3.googleusercontent.com/avatar', avatar_data: null }
    render(<Terminal customer session={{ display_name: 'Mira Rao', email: 'mira@example.com' }} accountClient={{ auth: { getSession: vi.fn() } }} accountProfile={accountProfile} accountProfileLoading={false} accountProfileError="" onAccountProfileChange={vi.fn()} onAccountProfileReload={vi.fn()} requestMarket={vi.fn().mockResolvedValue(fixture)} privateWorkspace={{ watchlist: [], preferences: {} }} onSaveWorkspace={vi.fn()} onConnection={vi.fn()} />)
    const avatarButton = screen.getByRole('button', { name: 'Mira Rao account menu' })
    expect(avatarButton.querySelector('img')).toHaveAttribute('src', 'https://lh3.googleusercontent.com/avatar')
    fireEvent.error(avatarButton.querySelector('img'))
    expect(avatarButton.querySelector('.account-avatar')).toHaveTextContent('M')
    expect(document.querySelector('.sidebar-account')).not.toBeInTheDocument()
    await userEvent.click(avatarButton)
    await userEvent.click(screen.getByRole('menuitem', { name: 'My Profile' }))
    expect(screen.getByRole('dialog', { name: 'Profile settings' })).toBeInTheDocument()
    expect(screen.getByLabelText('Google account email')).toHaveValue('mira@example.com')
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Mira Rao account menu' })).toHaveFocus())
  })

  it('uses private stars while exposing shared scanning and private historical analysis', async () => {
    localStorage.setItem('myalgo-watchlist', JSON.stringify(['BBB']))
    window.history.replaceState(null, '', '/')
    const request = vi.fn().mockResolvedValue(fixture)
    const save = vi.fn().mockResolvedValue(true)
    const workspace = { watchlist: ['AAA'], preferences: { sort: 'az' } }
    render(<Terminal customer session={{ display_name: 'Customer' }} requestMarket={request} privateWorkspace={workspace} onSaveWorkspace={save} onConnection={vi.fn()} />)
    expect(await screen.findByRole('button', { name: 'Unwatch AAA' })).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Sort stocks' })).toHaveValue('az')
    expect(screen.getByRole('button', { name: /Refresh shared data & run scanner/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Historical analysis/ })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Performance screen/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Export/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Performance screen/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Export signals' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Unwatch AAA' }))
    expect(save).toHaveBeenCalledWith({ ...workspace, watchlist: [] })
    expect(JSON.parse(localStorage.getItem('myalgo-watchlist'))).toEqual(['BBB'])
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Sort stocks' }), 'change')
    expect(save).toHaveBeenLastCalledWith({ ...workspace, preferences: { sort: 'change' } })
  })

  it('authenticates stock charts through the same verified customer request path', async () => {
    const request = vi.fn((path) => path.includes('/stocks/')
      ? Promise.resolve({ symbol: 'AAA', company_name: 'Alpha company', signal, candles: [] })
      : Promise.resolve(fixture))
    render(<Terminal customer session={{ display_name: 'Customer' }} requestMarket={request} privateWorkspace={{ watchlist: [], preferences: {} }} onSaveWorkspace={vi.fn()} onConnection={vi.fn()} />)
    await userEvent.click(await screen.findByRole('button', { name: /AAA Alpha company/ }))
    await waitFor(() => expect(request).toHaveBeenCalledWith('/api/terminal/stocks/AAA', expect.anything()))
    expect(screen.getByRole('button', { name: 'Analyze this stock’s history' })).toBeInTheDocument()
  })

  it('opens the existing Google profile editor from the header menu and preserves sign out', async () => {
    const signOut = vi.fn()
    const accountProfile = { display_name: 'Mira Rao', email: 'mira@example.com', provider: 'Google', google_avatar_url: null, avatar_data: null }
    render(<Terminal customer session={{ display_name: 'Mira Rao', email: 'mira@example.com' }} onSignOut={signOut} accountClient={{ auth: { getSession: vi.fn() } }} accountProfile={accountProfile} accountProfileLoading={false} requestMarket={vi.fn().mockResolvedValue(fixture)} privateWorkspace={{ watchlist: [], preferences: {} }} onSaveWorkspace={vi.fn()} onConnection={vi.fn()} />)
    await screen.findByRole('heading', { name: /Market terminal/ })
    expect(screen.getByRole('link', { name: 'About Us' })).toHaveAttribute('href', '/about')
    expect(document.querySelector('.market-ticker')).not.toBeInTheDocument()
    expect(screen.queryByText('Your private workspace')).not.toBeInTheDocument()
    const trigger = screen.getByRole('button', { name: 'Mira Rao account menu' })
    expect(trigger.querySelector('.account-avatar')).toBeInTheDocument()
    expect(document.querySelector('.sidebar-account')).not.toBeInTheDocument()
    await userEvent.click(trigger)
    expect(screen.getByRole('menuitem', { name: 'My Profile' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('menuitem', { name: 'My Profile' }))
    expect(await screen.findByRole('dialog', { name: 'Profile settings' })).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: 'Sign out' })).toHaveLength(1)
    await userEvent.click(screen.getByRole('button', { name: 'Sign out' }))
    expect(signOut).toHaveBeenCalledOnce()
  })

  it('opens the existing local account editor from the header menu', async () => {
    const signOut = vi.fn()
    render(<Terminal customer session={{ display_name: 'Local account' }} onSignOut={signOut} requestMarket={vi.fn().mockResolvedValue(fixture)} privateWorkspace={{ watchlist: [], preferences: {} }} onSaveWorkspace={vi.fn()} onConnection={vi.fn()} />)
    await screen.findByRole('heading', { name: /Market terminal/ })
    await userEvent.click(screen.getByRole('button', { name: 'Local account account menu' }))
    await userEvent.click(screen.getByRole('menuitem', { name: 'My Profile' }))
    expect(await screen.findByRole('dialog', { name: 'Profile settings' })).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: 'Sign out' })).toHaveLength(1)
    await userEvent.click(screen.getByRole('button', { name: 'Sign out' }))
    expect(signOut).toHaveBeenCalledOnce()
  })
})
