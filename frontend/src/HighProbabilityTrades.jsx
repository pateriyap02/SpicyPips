import InfoDisclosure from './InfoDisclosure.jsx'
import DismissibleNotice from './DismissibleNotice.jsx'
import TradeStatus from './TradeStatus.jsx'
import { useCallback, useEffect, useState } from 'react'
import PrescannedTrades from './PrescannedTrades.jsx'
import InfoHelp from './InfoHelp.jsx'
import { isWeeklySelection, includesBreakEven, priorWinRateHelp } from './weeklySelection.js'
import StockName from './StockName.jsx'
import WeeklyBenchmarks from './WeeklyBenchmarks.jsx'
import SignalHistoryCell, { signalHistoryHelp } from './SignalHistoryCell.jsx'

const filterHelp = {"days": "How far back to look for signals, in calendar days. Seven days includes weekends and holidays; it does not mean seven trading sessions.", "win_rate_above": "The share of earlier completed trades that were profitable or net break-even after costs. A threshold of 30 means the past win rate must be more than 30%. This is not the chance that the next trade will win.", "profit_factor_above": "Earlier total winning money divided by total losing money after costs. For example, 2 means ₹2 gained for every ₹1 lost. A threshold of 50 is a ratio, not 50%. A sample with no losses has no defined ratio and is excluded.", "reward_risk": "The minimum planned gain compared with initial risk. A value of 2R means aiming for ₹2 of gain for each ₹1 of planned risk. The simulated next-session entry must meet this minimum. A target is not a promised return.", "min_closed_trades": "The minimum number of earlier finished trades needed to judge a stock. For example, five requires at least five completed trades before the signal. More history can give a fuller picture, but does not guarantee success.", "fee_bps": "Estimated charges on both buying and selling. One basis point is 0.01%, so 10 bps is 0.1% on each side. These estimates are not a complete broker tax calculation.", "slippage_bps": "An estimate of getting a worse price than the reference price: paying slightly more to buy and receiving slightly less to sell. One basis point is 0.01%."}
const columnHelp = {"Avg. hold / history": signalHistoryHelp, "Stock / signal date": "The company and completed trading day on which the rules found this signal. A signal is a possible setup; it is not an order.", "Entry / signal price": "If a simulated trade entered, this is its buy price and date. Otherwise this is the signal day’s closing-price reference. The next trading day may open at a different price.", "Stop / target": "The stop is the planned lower exit if price falls; the target is the planned higher exit for a gain. Sudden price jumps can make a fill worse, and the target may never be reached.", "Prior win rate": "The percentage of earlier completed trades that made a net profit, using only results known before this signal. Break-even trades count in the total but are not wins.", "Prior profit factor": "Total earlier winning money divided by total earlier losing money after costs. A value of 2 means ₹2 gained per ₹1 lost. This uses trades closed before the signal, not its later outcome.", "Reward / risk": "The planned target distance divided by the initial stop distance. A value of 2R means planned gain is twice the initial risk. This measures price distance, not the probability of winning.", "Prior closed trades": "The number of earlier finished trades used for this signal’s win rate and profit factor. A small count makes the percentage less informative.", "Status": "Pending means there is no later session for an entry yet. Open means entered but not finished by the saved scan date. Closed means finished; skipped means entry rules were not met.", "Trade logs": "Opens this stock’s historical trades using the settings and prices saved with this scan. The selected signal is highlighted. Changing the filters above does not rewrite these saved logs."}

const initialForm = { days: 7, years: 5, win_rate_above: 30, profit_factor_above: 1, reward_risk: 2, min_closed_trades: 5, quantity: 1, fee_bps: 0, slippage_bps: 0, position_mode: 'independent_signals', same_bar_policy: 'stop_first', strategy: {} }
const sameSettings = (left, right) => {
  const ordered = (value) => value && typeof value === 'object' && !Array.isArray(value) ? Object.fromEntries(Object.keys(value).sort().map((key) => [key, ordered(value[key])])) : value
  return JSON.stringify(ordered(left)) === JSON.stringify(ordered(right))
}
const active = (job) => ['queued', 'running'].includes(job?.state)
const num = (value) => value == null ? '—' : new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 }).format(value)
const day = (value) => value ? new Date(`${value.slice(0, 10)}T12:00:00+05:30`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Kolkata' }) : '—'
const base = '/api/backtests/high-probability'

export default function HighProbabilityTrades({ requestMarket, onOpenAnalysis }) {
  const [expanded, setExpanded] = useState(true)
  const [automatic, setAutomatic] = useState(true)
  const [fetchingWeekly, setFetchingWeekly] = useState(false)
  const [weeklyRefresh, setWeeklyRefresh] = useState(0)
  const [weeklyMessage, setWeeklyMessage] = useState('')
  const [weeklySort, setWeeklySort] = useState({ holding: false, win_rate: true })
  const [weeklyManagement, setWeeklyManagement] = useState({ breakeven_at_half_target: true, target_shift_after_first_target: true })
  const [form, setForm] = useState(initialForm)
  const [defaults, setDefaults] = useState(null)
  const [presets, setPresets] = useState([])
  const [calibration, setCalibration] = useState(null)
  const [job, setJob] = useState(null)
  const [jobs, setJobs] = useState([])
  const [report, setReport] = useState(null)
  const [error, setError] = useState('')
  const [openingLog, setOpeningLog] = useState('')
  const [logError, setLogError] = useState('')
  const [loading, setLoading] = useState(true)
  const [starting, setStarting] = useState(false)
  const [retry, setRetry] = useState(0)
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(1)
  const busy = starting || active(job)
  const sortFlags = typeof weeklySort === 'string' ? { holding: weeklySort === 'holding', win_rate: weeklySort === 'win_rate' } : weeklySort

  const api = useCallback(async (path, options = {}) => {
    if (requestMarket) return requestMarket(path, options)
    const response = await fetch(path, { cache: 'no-store', ...options })
    const data = await response.json()
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'The scan could not be loaded. Please retry.')
    return data
  }, [requestMarket])

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    Promise.all([api(`${base}/options`, { signal: controller.signal }), api(base, { signal: controller.signal })]).then(([choices, data]) => {
      if (controller.signal.aborted) return
      if (!choices.defaults) throw new Error('Default filters could not be loaded. Please retry.')
      setDefaults(choices.defaults); setForm(choices.defaults); setCalibration(choices.calibration || null); setPresets(choices.presets || [])
      if (!Array.isArray(data.jobs)) throw new Error('Saved scans could not be loaded. Please retry.')
      setJobs(data.jobs); setJob(data.jobs.find(active) || data.jobs[0] || null); setError('')
    }).catch((e) => { if (!controller.signal.aborted) setError(e.message || 'Could not load saved scans.') })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [requestMarket, retry])

  useEffect(() => {
    if (!job?.id) return
    const controller = new AbortController()
    let timer
    async function poll() {
      try {
        const { job: latest } = await api(`${base}/${job.id}`, { signal: controller.signal })
        if (controller.signal.aborted) return
        setJob(latest); setJobs((items) => [latest, ...items.filter((item) => item.id !== latest.id)].slice(0, 20))
        if (latest.state === 'complete') {
          const result = await api(`${base}/${job.id}/result`, { signal: controller.signal })
          if (!controller.signal.aborted) { setReport(result); setPage(1); setError('') }
        } else if (active(latest)) timer = setTimeout(poll, 2000)
      } catch (e) {
        if (!controller.signal.aborted) { setError(e.message || 'Could not load scan progress. Retrying…'); timer = setTimeout(poll, 4000) }
      }
    }
    poll()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [job?.id, requestMarket])

  function update(key, value) { setForm((current) => ({ ...current, [key]: value })) }
  async function start(event) {
    event.preventDefault()
    if (busy || automatic) return
    setStarting(true); setError('')
    try {
      const result = await api(base, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(form) })
      setJob(result.job)
    } catch (e) { setError(e.message || 'The scan could not start. Please retry.') }
    finally { setStarting(false) }
  }
  async function fetchWeekly() {
    if (fetchingWeekly) return
    setFetchingWeekly(true); setWeeklyMessage('')
    try {
      const useDefaultManagement = weeklyManagement.breakeven_at_half_target && weeklyManagement.target_shift_after_first_target
      const result = await api(`${base}/prescanned/refresh`, useDefaultManagement ? { method: 'POST' } : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(weeklyManagement) })
      setWeeklyMessage(result.state === 'ready' ? 'Latest weekly list fetched.' : 'The automatic weekly scan is updating. Its progress appears below.')
    } catch (error) {
      setWeeklyMessage(error.message || 'The weekly list could not be fetched. Please retry.')
    } finally {
      setWeeklyRefresh((value) => value + 1); setFetchingWeekly(false)
    }
  }
  async function openTradeLogs(row) {
    if (openingLog || !report?.id || !onOpenAnalysis) return
    const key = `${row.symbol}-${row.signal_date}`
    setOpeningLog(key); setLogError('')
    try {
      const data = await api(`${base}/${encodeURIComponent(report.id)}/stocks/${encodeURIComponent(row.symbol)}/analysis?signal_date=${encodeURIComponent(row.signal_date)}`, { method: 'POST' })
      if (!data.job?.id) throw new Error('The historical trade log could not be opened. Please retry.')
      onOpenAnalysis(data.job.id)
    } catch (err) { setLogError(err.message || 'The historical trade log could not be opened. Please retry.') }
    finally { setOpeningLog('') }
  }
  const rows = (report?.signals || []).filter((row) => `${row.symbol} ${row.company_name}`.toLowerCase().includes(query.trim().toLowerCase()))
    .sort((a, b) => (b.week_start || b.signal_date).localeCompare(a.week_start || a.signal_date) || (a.weekly_rank || 0) - (b.weekly_rank || 0) || a.symbol.localeCompare(b.symbol))
  const pages = Math.max(1, Math.ceil(rows.length / 20)), current = Math.min(page, pages)
  const changed = report && !sameSettings(form, report.settings)
  const customPresets = presets.filter((preset) => preset.id !== 'weekly_top5')
  const selectedPreset = customPresets.find((preset) => sameSettings(form, preset.settings))?.id || 'custom'

  return <section className="history-panel high-probability" aria-labelledby="high-probability-title">
    <div className="history-panel-heading"><InfoHelp title="High probability trades">Weekly Top Five is an automatic list prepared with fixed selection benchmarks. The two trade-management switches select which weekly calculation to show. It ranks by historical win rate and prioritizes more completed trades when win rates tie. Each row shows average holding time. Choose Custom analysis separately to use manual filters; those choices do not change the automatic weekly list. The name does not guarantee a profitable trade.</InfoHelp><div><span className="t-eyebrow">NIFTY 750 · RECENT SIGNALS</span><h2 id="high-probability-title">High probability trades</h2><p>Up to five qualifying signals per week across the full universe, ranked by historical win rate.</p></div><button type="button" className="t-button high-probability-toggle" aria-expanded={expanded} aria-controls="high-probability-body" onClick={() => setExpanded((value) => !value)}><span>{expanded ? 'Collapse' : 'Expand'}</span><svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true" style={{ transform: expanded ? 'rotate(180deg)' : undefined }}><path d="m5 7 5 5 5-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg></button></div>
    <div id="high-probability-body" className="high-probability-body" hidden={!expanded}>
    <div className="high-probability-mode-row"><label className="history-stock-label high-probability-note">Trade selection<select aria-label="Trade selection" title={automatic ? 'Weekly top five · automatic' : 'Custom analysis · manual filters'} value={automatic ? 'weekly_top5' : 'custom'} onChange={(event) => setAutomatic(event.target.value === 'weekly_top5')}><option value="weekly_top5">Weekly top five · automatic</option><option value="custom">Custom analysis · manual filters</option></select></label>{automatic && <button type="button" className="t-button t-primary" aria-label="Fetch weekly top five" disabled={fetchingWeekly} onClick={fetchWeekly}>{fetchingWeekly ? 'Fetching…' : 'Fetch'}</button>}</div>
    {automatic && <div className="high-probability-note weekly-controls-row"><div className="weekly-sort-controls" role="group" aria-label="Sort weekly top five"><button type="button" className="t-button" aria-pressed={sortFlags.holding} onClick={() => setWeeklySort({ ...sortFlags, holding: !sortFlags.holding })}>Shortest average hold</button><button type="button" className="t-button" aria-pressed={sortFlags.win_rate} onClick={() => setWeeklySort({ ...sortFlags, win_rate: !sortFlags.win_rate })}>Highest win rate</button><InfoHelp title="Sort weekly top five">Reorders only the five qualifying signals already selected. Shortest average hold uses historical trading sessions, with missing values last. Highest win rate includes profitable and net break-even outcomes; ties prioritize more completed trades. The two sorts toggle independently. With both on, shortest hold comes first and win rate breaks ties. With both off, the original weekly ranking is shown. Sorting keeps each signal’s saved management settings and trade logs.</InfoHelp></div><div className="weekly-management-controls" role="group" aria-label="Weekly trade management"><button type="button" className="t-button" aria-pressed={weeklyManagement.breakeven_at_half_target} onClick={() => { setWeeklyManagement((value) => ({ ...value, breakeven_at_half_target: !value.breakeven_at_half_target })); setWeeklyMessage('') }}>Move stop loss to break-even</button><button type="button" className="t-button" aria-pressed={weeklyManagement.target_shift_after_first_target} onClick={() => { setWeeklyManagement((value) => ({ ...value, target_shift_after_first_target: !value.target_shift_after_first_target })); setWeeklyMessage('') }}>Extend target</button><InfoHelp title="Weekly trade management">The highlighted buttons are on. Move the stop to entry once price reaches halfway to the target, or extend the target once to an eligible higher level at 80% of the original entry-to-target distance. Extending the target also enables a separate return-to-original-target exit; a return to that level closes the trade, even with break-even off. Both are on by default. Changing a button selects a separate weekly list. Use Fetch to prepare it if needed; its historical trade logs keep the same settings.</InfoHelp></div></div>}

    {automatic && sortFlags.holding && sortFlags.win_rate && <p className="high-probability-note weekly-sort-note">Both sorts on: shortest average hold first, then highest win rate.</p>}
    {automatic && !sortFlags.holding && !sortFlags.win_rate && <p className="high-probability-note weekly-sort-note">Both sorts off: original weekly ranking.</p>}
    {automatic && weeklyMessage && <p className="high-probability-note" role="status">{weeklyMessage}</p>}
    {automatic ? <><InfoDisclosure title="Selection details"><p className="high-probability-note">Automatic selection · fixed benchmarks with optional trade-management switches. Ranked by historical win rate including net break-even outcomes, with more completed trades taking priority when win rates tie. Average holding time is shown for each signal. Uses five years of history where available and a labelled shorter history otherwise.</p></InfoDisclosure><WeeklyBenchmarks settings={defaults && { ...defaults, strategy: { ...defaults.strategy, ...weeklyManagement } }} /><PrescannedTrades key={`${weeklyManagement.breakeven_at_half_target}-${weeklyManagement.target_shift_after_first_target}`} management={weeklyManagement} sortBy={sortFlags} request={api} onOpenAnalysis={onOpenAnalysis} refreshKey={weeklyRefresh} /></> : <>

    {calibration?.status === 'failed_validation' && <DismissibleNotice><p className="history-warning" role="note">Earlier Balanced research did not meet both profitability and weekly-frequency goals. Weekly top-five ranking is a separate selection rule; Balanced remains experimental.</p></DismissibleNotice>}
    <form className="history-form high-probability-form" aria-label="High probability trade filters" onSubmit={start}>
      {!!customPresets.length && <label className="history-stock-label">Strategy preset<select aria-label="High probability strategy preset" value={selectedPreset} disabled={busy || loading} onChange={(e) => { const selected = customPresets.find((item) => item.id === e.target.value); if (selected) setForm({ ...selected.settings, strategy: { ...selected.settings.strategy } }) }}>{selectedPreset === 'custom' && <option value="custom" disabled>Custom settings · based on {form.profile === 'balanced' ? 'Balanced' : 'Original'}</option>}{customPresets.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}</select></label>}
      <fieldset className="history-advanced-grid" disabled={busy || loading || !defaults}>
        {[
          ['days', 'Signal lookback (calendar days)', 1, 365, 1],
          ['win_rate_above', 'Win rate above (%)', 0, 100, .1],
          ['profit_factor_above', 'Profit factor above', 0, 1000000, .1],
          ['reward_risk', 'Minimum reward / risk (R)', .1, 100, .1],
          ['min_closed_trades', 'Minimum prior closed trades', 1, 10000, 1],
          ['fee_bps', 'Scan fees per side (bps)', 0, 1000, .1],
          ['slippage_bps', 'Scan slippage per fill (bps)', 0, 1000, .1],
        ].map(([key, label, min, max, step]) => <div key={key} className="info-field"><label><span>{label}</span><input type="number" required min={min} max={max} step={step} value={form[key]} onChange={(e) => update(key, e.target.value === '' ? '' : Number(e.target.value))} /></label><InfoHelp title={label}>{filterHelp[key]}</InfoHelp></div>)}
        <div className="info-field"><label><span>Historical performance period</span><select value={form.years} onChange={(e) => update('years', Number(e.target.value))}>{[1, 2, 3, 5].map((year) => <option key={year} value={year}>{year} {year === 1 ? 'year' : 'years'}</option>)}</select></label><InfoHelp title="Historical performance period">The maximum historical window used before each signal. Five years is the default. If coverage is shorter, the scan tries three, two, or one year, then the available warmed-up history. Each row shows the period actually used; daily candles remain unchanged.</InfoHelp></div>
        <div className="info-field"><label>Minimum signal volume strength<input type="number" min="0" max="100" step="0.1" required value={form.strategy.volume_multiple ?? 1.5} onChange={(e) => update('strategy', { ...form.strategy, volume_multiple: e.target.value === '' ? '' : Number(e.target.value) })} /></label><InfoHelp title="Minimum signal volume strength">Trading activity on the signal day compared with the earlier average. A value of 1.5 means one and a half times that average. Lowering it allows signals with less activity.</InfoHelp></div>
        <div className="info-field"><label>Minimum signal body strength<input type="number" min="0" max="100" step="0.1" required value={form.strategy.body_multiple ?? 1.2} onChange={(e) => update('strategy', { ...form.strategy, body_multiple: e.target.value === '' ? '' : Number(e.target.value) })} /></label><InfoHelp title="Minimum signal body strength">The candle body is the distance between a day’s opening and closing price. This setting compares it with the earlier average body size. A larger value requires a stronger price move.</InfoHelp></div>
      </fieldset>
      <fieldset className="strategy-switches history-strategy-switches" disabled={busy || loading || !defaults} aria-label="High probability trade management"><legend>Trade management</legend><InfoHelp title="High probability trade management">Break-even moves the stop to the entry price after price reaches halfway to the first target; fees can still leave a loss. Target extension activates at 80% of the original entry-to-target distance, using a resistance known at signal time or an eligible 2R fallback, and enables a separate exit on a return to the original target. After the original target is reached, a return to that level closes the trade; gaps fill at the open. Neither rule guarantees an exit price.</InfoHelp><label><input type="checkbox" checked={form.strategy.breakeven_at_half_target ?? true} onChange={(e) => update('strategy', { ...form.strategy, breakeven_at_half_target: e.target.checked })} />Move stop to break-even at halfway to target</label><label><input type="checkbox" checked={form.strategy.target_shift_after_first_target ?? false} onChange={(e) => update('strategy', { ...form.strategy, target_shift_after_first_target: e.target.checked })} />Extend target at 80% of the original target</label></fieldset>
      <p className="history-form-note">The signal window ends at the latest completed daily candle cutoff. Win rate and profit factor use only trades closed before each signal, over the selected historical period. Both thresholds are strict; reward/risk must meet the minimum. The chosen ratio also sets the strategy’s fallback target; actual entry reward/risk must pass the minimum. Undefined ratios and stale data are excluded. Shorter histories are labelled in each row.</p>
      {defaults && <p className="history-form-note">Defaults: {defaults.days} days · win rate &gt; {defaults.win_rate_above}% · profit factor &gt; {defaults.profit_factor_above} · reward/risk ≥ {defaults.reward_risk}R · at least {defaults.min_closed_trades} prior closed trades. Up to five qualifying signals per Monday–Sunday week are selected by highest win rate; ties use more closed trades, then higher profit factor, then earlier signal date and stock symbol. Partial weeks use the signals in the selected window. A full scan continues when you leave this page.</p>}
      {calibration && <details className="history-advanced"><summary>Balanced candidate comparison &amp; weekly frequency</summary><p>Separate Balanced candidate, not the Original strategy. Later-period check: {calibration.validation_from} – {calibration.through}. {num(calibration.validation.trades_per_week)} entered trades per week on average; {num(calibration.validation.weeks_at_least_four_pct)}% of weeks reached four. The quietest week had {calibration.validation.minimum_week} trades. Net profit factor (equal risk per trade): {num(calibration.validation.profit_factor_r)}. {calibration.validation.closed_trades} completed trades. Fees and slippage are included.</p><p>The four-trades-per-week goal and historical profitability are not guarantees. The calibration used the earlier Nifty 500 universe; it has not been revalidated for the expanded universe. Current universe membership is used; positions may overlap. R measures profit or loss relative to each trade’s initial risk.</p></details>}
      <div className="high-probability-actions"><button type="submit" className="t-button t-primary" disabled={busy || loading || !defaults}>{busy ? 'Scanning Nifty Total Market…' : 'Find high probability trades'}</button><button className="t-button" type="button" disabled={busy || !defaults} onClick={() => setForm(defaults)}>Reset filters</button></div>
    </form>
    {error && <DismissibleNotice><div className="t-alert" role="alert">{error}<button onClick={() => setRetry((v) => v + 1)}>Retry scan connection</button></div></DismissibleNotice>}
    {loading && <p className="high-probability-note" role="status">Loading saved high probability scans…</p>}
    {busy && <div className="scan-progress" role="status" aria-live="polite"><strong>{job?.completed || 0} / {job?.total || 750} securities checked · {job?.qualified || 0} qualifying candidates</strong><p>{job?.last_symbol && <>Checking <StockName symbol={job.last_symbol} />. </>}The scan continues in the background.</p></div>}
    {job?.state === 'failed' && <DismissibleNotice><p className="t-alert" role="alert">{job.message}</p></DismissibleNotice>}
    {!!jobs.length && <div className="history-saved high-probability-note"><label>Saved high probability scans<select value={job?.id || ''} disabled={busy} onChange={(e) => { setReport(null); setJob(jobs.find((item) => item.id === e.target.value)) }}>{jobs.map((item) => <option key={item.id} value={item.id}>{day(item.started_at)} · {item.state}</option>)}</select></label></div>}
    {report ? <>
      <div className="history-panel-heading"><div><h2>Matching signals <span className="heading-count">{report.signals.length}</span></h2><InfoHelp title="Matching signals">These signals passed the saved filters. New scans select at most five signals per Monday–Sunday week across the whole universe, ordered by historical win rate. The count is signals, not executed orders. A stock can appear more than once on different signal dates. Open a row’s trade log to check the earlier results behind its statistics.</InfoHelp><p>{day(report.from)} – {day(report.through)} · {report.universe.index || 'Saved universe'} · {report.analyzed_count} / {report.universe.constituents} securities analyzed</p><p>{report.settings.profile === 'balanced' ? 'Balanced candidate' : 'Original strategy'} · Saved filters: win rate &gt; {report.settings.win_rate_above}% · profit factor &gt; {report.settings.profit_factor_above} · reward/risk ≥ {report.settings.reward_risk}R · {report.settings.years}-year history</p></div></div>
      {changed && <DismissibleNotice><p className="history-warning">These results keep their saved filters. Run a new scan to apply the filters above.<button className="history-text-button" onClick={() => setForm(report.settings)}>Use saved filters</button></p></DismissibleNotice>}
      {report.management_update_required && <DismissibleNotice><p className="history-warning" role="note">This saved scan uses earlier exit rules. Run a new scan to recalculate statistics with an entry-capped stop and separate target-return exit.</p></DismissibleNotice>}
      {report.run_status === 'partial' && <DismissibleNotice><details className="history-warning"><summary>Incomplete coverage: {report.error_count} securities excluded</summary><ul>{report.errors.map((item) => <li key={item.symbol}><StockName symbol={item.symbol} />: {item.reason}</li>)}</ul></details></DismissibleNotice>}
      {logError && <DismissibleNotice><div className="t-alert" role="alert">{logError}</div></DismissibleNotice>}
      <p className="high-probability-note">{isWeeklySelection(report) ? 'Weekly top five by win rate · history falls back when five years are unavailable. ' : 'Earlier saved scan: run a new scan to apply weekly top-five selection and holding-period statistics. '}Historical trade logs use the saved parameters of this scan. {includesBreakEven(report) ? 'Prior win rate includes profitable and net break-even outcomes.' : 'Saved prior win rate counts profitable outcomes only.'}</p>
      <div className="screen-search"><input aria-label="Search high probability trades" placeholder="Search symbol or company" value={query} onChange={(e) => { setQuery(e.target.value); setPage(1) }} /></div>
      <div className="history-table-scroll"><table className="history-table high-probability-table"><thead><tr>{['Stock / signal date', 'Entry / signal price', 'Stop / target', 'Prior win rate', 'Prior profit factor', 'Reward / risk', 'Prior closed trades', 'Avg. hold / history', 'Status', 'Trade logs'].map((label) => <th key={label} aria-label={label}><span>{label}</span><InfoHelp title={label}>{label === 'Prior win rate' ? priorWinRateHelp(report) : columnHelp[label]}</InfoHelp></th>)}</tr></thead><tbody>{rows.slice((current - 1) * 20, current * 20).map((row) => <tr key={`${row.symbol}-${row.signal_date}`}><td><StockName buyable symbol={row.symbol} companyName={row.company_name} isin={row.isin}><small>{day(row.signal_date)}</small></StockName></td><td>₹{num(row.entry_price ?? row.signal_price)}<small>{row.entry_date ? day(row.entry_date) : 'Awaiting next-session entry'}</small></td><td><span >₹{num(row.stop_loss)}</span><small >₹{num(row.target)} target</small></td><td>{num(row.win_rate_pct)}%</td><td>{num(row.profit_factor)}</td><td>{num(row.reward_risk)}R</td><td>{row.closed_trades}</td><td><SignalHistoryCell row={row} /></td><td><TradeStatus trade={row} /></td><td><button type="button" className="history-text-button high-probability-log-button" title="View historical trade logs" aria-label={`View historical trade logs for ${row.symbol} on ${row.signal_date}`} disabled={!!openingLog || !onOpenAnalysis || !report.id} onClick={() => openTradeLogs(row)}>{openingLog === `${row.symbol}-${row.signal_date}` ? 'Opening…' : 'View logs'}</button></td></tr>)}</tbody></table></div>
      {!rows.length && <div className="t-empty"><strong>{query ? 'No signals match this search.' : 'No signals meet these filters.'}</strong><p>Adjust the thresholds or signal window and run another scan.</p></div>}
      <div className="table-pagination"><span>{rows.length} matching signals</span><div><button disabled={current <= 1} onClick={() => setPage(current - 1)}>Previous signals</button><span>{current} / {pages}</span><button disabled={current >= pages} onClick={() => setPage(current + 1)}>Next signals</button></div></div>
    </> : !busy && !loading && !job && <div className="t-empty"><strong>Ready to scan Nifty Total Market.</strong><p>Run the scan to find recent signals meeting all your filters.</p></div>}
    </>}
    </div>
  </section>
}
